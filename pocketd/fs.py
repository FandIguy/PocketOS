"""File API. Every path is resolved and must stay inside config.roots()."""
import errno
import hashlib
import mimetypes
import os
import re
import shutil
import stat
import tempfile
import threading
import time
import unicodedata
import zipfile
from urllib.parse import quote

from . import config
from .web import ApiError, Stream, route

MAX_EDIT = 3 * 1024 * 1024
_write_lock = threading.Lock()
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".pocketos", ".cache"}
INLINE = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml", "image/bmp", "image/x-icon",
          "image/vnd.microsoft.icon", "application/pdf", "audio/mpeg", "audio/wav", "audio/x-wav", "audio/mp4",
          "audio/ogg", "video/mp4", "video/quicktime", "video/webm"}


# -- path safety ----------------------------------------------------------
def inside(path, root):
    return path == root or path.startswith(root.rstrip("/") + "/")


def resolve(raw, follow=True):
    """Canonical path, or an error if it lands outside the allowed folders.

    follow=False resolves only the parent, so a symlink itself can be renamed or deleted.
    """
    if not isinstance(raw, str) or not raw or "\0" in raw:
        raise ApiError(400, "bad_path", "That is not a valid path.")
    try:
        long = len(os.fsencode(raw)) > 4000
    except UnicodeEncodeError:      # half of an emoji can't be part of a file name
        raise ApiError(400, "bad_path", "That is not a valid path.")
    if long:
        raise ApiError(400, "bad_path", "That path is too long.")
    if raw == "~" or raw.startswith("~/"):
        raw = config.HOME + raw[1:]
    if not raw.startswith("/"):
        raise ApiError(400, "bad_path", "Paths must be absolute.")
    if follow:
        real = os.path.realpath(raw)
    else:
        clean = raw.rstrip("/") or "/"
        name = os.path.basename(clean)
        if name in ("", ".", ".."):
            raise ApiError(400, "bad_path", "That is not a valid path.")
        real = os.path.join(os.path.realpath(os.path.dirname(clean)), name)
    if inside(real, config.DATA):
        raise ApiError(403, "protected", "POCKET OS keeps its own settings and keys there, so this folder is off limits here.")
    if not any(inside(real, r) for r in config.roots()):
        raise ApiError(403, "outside", "That location is outside the folders POCKET OS may use. The Terminal can still reach it.")
    return real


def target(raw):
    """A path that is about to be created, renamed or removed: never a root itself."""
    p = resolve(raw, follow=False)
    if p in config.roots():
        raise ApiError(400, "is_root", "The top-level folder itself can't be changed.")
    return p


def check_name(name):
    try:
        size = len(os.fsencode(name))
    except UnicodeEncodeError:
        size = 0
    if name in (".", "..") or "/" in name or "\0" in name or not 0 < size <= 255:
        raise ApiError(400, "bad_name", "Names can't be empty, contain a slash, or be longer than 255 bytes.")
    return name


def open_regular(path):
    """Open an ordinary file for reading, and nothing else.

    Opening a named pipe waits until somebody writes to it, and a device can deliver data without
    end, so either one would hang a request forever. O_NONBLOCK makes the open return at once and
    the check is made on what was really opened, not on what the name pointed to a moment ago.
    """
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ApiError(400, "not_file", "That is not a regular file.")
        os.set_blocking(fd, True)
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def clean(name):
    """Names that are not valid UTF-8, made printable."""
    return os.fsencode(name).decode("utf-8", "replace")


def etag(st):
    return "%d-%d-%d" % (st.st_mtime_ns, st.st_size, st.st_ino)


def entry(path, name=None):
    st = os.lstat(path)
    link = stat.S_ISLNK(st.st_mode)
    broken = False
    if link:
        try:
            st = os.stat(path)
        except OSError:
            broken = True
    return {"name": name or os.path.basename(path), "path": path, "dir": stat.S_ISDIR(st.st_mode), "link": link,
            "broken": broken, "size": st.st_size, "mtime": st.st_mtime, "mode": stat.S_IMODE(st.st_mode),
            "special": not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode) or broken)}


def shorten(stem, room):
    """The start of a name that fits in this many bytes."""
    raw = os.fsencode(stem)
    return stem if len(raw) <= room else raw[:max(1, room)].decode("utf-8", "ignore")


def free_name(folder, name):
    """name, or 'name copy', 'name copy 2'... whichever is unused."""
    if not os.path.lexists(os.path.join(folder, name)):
        return name
    stem, ext = os.path.splitext(name)
    n = 1
    while True:
        tail = " copy%s%s" % ("" if n == 1 else " %d" % n, ext)
        cand = shorten(stem, 255 - len(os.fsencode(tail))) + tail
        if not os.path.lexists(os.path.join(folder, cand)):
            return cand
        n += 1


def exists_error(path):
    return ApiError(409, "exists", "“%s” already exists there. Nothing was changed." % os.path.basename(path), path=path)


# -- browse ---------------------------------------------------------------
@route("GET", "/api/fs/list")
def list_dir(req):
    path = resolve(req.q("path", "~"))
    if not os.path.isdir(path):
        raise ApiError(400, "not_dir", "That is not a folder.")
    items, names = [], []
    with os.scandir(path) as it:     # stop reading early: a folder can hold hundreds of thousands of names
        for d in it:
            names.append(d.name)
            if len(names) > 5000:
                break
    for name in names[:5000]:
        full = os.path.join(path, name)
        if inside(full, config.DATA):
            continue
        try:
            items.append(entry(full, name))
        except OSError:
            continue
    parent = os.path.dirname(path)
    ok_parent = parent if any(inside(parent, r) for r in config.roots()) else None
    return {"path": path, "parent": ok_parent, "home": config.HOME, "roots": config.roots(), "items": items,
            "truncated": len(names) > 5000, "writable": os.access(path, os.W_OK)}


@route("GET", "/api/fs/stat")
def stat_path(req):
    path = resolve(req.q("path"), follow=False)
    e = entry(path)
    st = os.lstat(path)
    e.update(uid=st.st_uid, gid=st.st_gid, etag=etag(os.stat(path)) if not e["broken"] else "",
             type=mimetypes.guess_type(path)[0] or "", target=os.readlink(path) if e["link"] else None)
    if e["dir"] and req.q("deep"):
        total = files = 0
        end = time.monotonic() + 4
        e["partial"] = False
        for base, dirs, names in os.walk(path):
            for n in names:
                files += 1
                try:
                    total += os.lstat(os.path.join(base, n)).st_size
                except OSError:
                    pass
                if files % 64 == 0 and time.monotonic() > end:
                    e["partial"] = True
                    break
            if e["partial"] or time.monotonic() > end:
                e["partial"] = True
                break
        e.update(total=total, files=files)
    return e


KINDS = {
    "image": "png jpg jpeg gif webp svg bmp ico tif tiff heic avif psd", "audio": "mp3 wav m4a ogg flac aac aif aiff opus mid",
    "video": "mp4 mov webm mkv avi m4v", "document": "md markdown txt pdf doc docx odt rtf csv xls xlsx ppt pptx epub",
    "code": "py js mjs ts tsx jsx html htm css json xml yml yaml toml ini sh c h cpp hpp rs go java kt swift rb php lua sql gd tscn",
    "archive": "zip gz tgz tar bz2 tbz2 xz txz 7z rar"}


def number(req, name):
    raw = req.q(name)
    if raw in (None, ""):
        return None
    try:
        v = float(raw)
    except ValueError:
        v = -1
    if not 0 <= v < 1e15:
        raise ApiError(400, "bad_value", "“%s” must be a number." % name)
    return v


@route("GET", "/api/fs/search")
def search(req):
    """Name search, or name+content with content=1. Bounded by time and result count.

    Filters: kind (see KINDS, or "folder"), min and max size in bytes, after and before as Unix times.
    """
    path = resolve(req.q("path", "~"))
    q = unicodedata.normalize("NFC", req.q("q", "")).lower()
    exts = tuple(e for e in (req.q("ext") or "").split(",") if e)
    content = req.q("content") == "1"
    limit = min(int(req.q("limit") or 200) if (req.q("limit") or "200").isdigit() else 200, 500)
    kind = req.q("kind") or ""
    if kind and kind != "folder" and kind not in KINDS:
        raise ApiError(400, "bad_value", "Unknown kind of file.")
    kinds = tuple("." + e for e in KINDS.get(kind, "").split())
    low, high, after, before = (number(req, n) for n in ("min", "max", "after", "before"))
    sized = low is not None or high is not None
    dated = after is not None or before is not None
    end = time.monotonic() + 8
    out, scanned, why, big = [], 0, None, []
    for base, dirs, files in os.walk(path):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not (exts and d.startswith(".")) and os.path.join(base, d) != config.DATA)
        for name, is_dir in [(n, False) for n in sorted(files)] + ([] if exts else [(d, True) for d in dirs]):
            if len(out) >= limit:
                why = "limit"
                break
            if scanned % 32 == 0 and time.monotonic() > end:
                why = "time"
                break
            full = os.path.join(base, name)
            scanned += 1
            if exts and not name.lower().endswith(exts):
                continue
            if kind and (kind == "folder") != is_dir or kinds and not name.lower().endswith(kinds) or is_dir and sized:
                continue
            hit = q in unicodedata.normalize("NFC", name).lower()
            if not hit and not (content and q and not is_dir):
                continue
            try:
                e = entry(full, name)
            except OSError:
                continue
            if sized and not (low or 0) <= e["size"] <= (high if high is not None else 1e15) or \
                    dated and not (after or 0) <= e["mtime"] <= (before if before is not None else 1e15):
                continue
            if not hit:
                if e["size"] > 1024 * 1024:
                    big.append(full)
                    continue
                line = grep(full, q)
                if not line:
                    continue
                e["line"], e["text"] = line
            out.append(e)
        if why:
            break
    if not q:
        out.sort(key=lambda e: -e["mtime"])
    return {"items": out[:limit], "partial": bool(why), "why": why, "scanned": scanned, "large": len(big)}


def grep(path, q):
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode) or os.path.getsize(path) > 1024 * 1024:
            return None
        with open_regular(path) as f:
            data = f.read()
    except (OSError, ApiError):
        return None
    if b"\0" in data[:4096]:
        return None
    for i, text in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
        if q in text.lower():
            return i, text.strip()[:200]
    return None


# -- read and write -------------------------------------------------------
@route("GET", "/api/fs/read")
def read_file(req):
    path = resolve(req.q("path"))
    st = os.stat(path)
    if not stat.S_ISREG(st.st_mode):
        raise ApiError(400, "not_file", "That is not a regular file.")
    if st.st_size > MAX_EDIT:
        raise ApiError(413, "too_large", "This file is %.1f MB. The editor opens files up to 3 MB; use the Terminal for larger ones." % (st.st_size / 1048576))
    with open_regular(path) as f:
        data = f.read(MAX_EDIT + 1)
        st = os.fstat(f.fileno())
    if b"\0" in data[:8192]:
        raise ApiError(415, "binary", "This is a binary file, so it can't be edited as text.")
    bom = data.startswith(b"\xef\xbb\xbf")
    try:
        text, enc = data.decode("utf-8-sig" if bom else "utf-8"), "utf-8-sig" if bom else "utf-8"
    except UnicodeDecodeError:
        text, enc = data.decode("latin-1"), "latin-1"
    crlf = text.count("\r\n")
    eol = "\r\n" if crlf and crlf * 2 > text.count("\n") else "\n"
    return {"path": path, "text": text.replace("\r\n", "\n"), "etag": etag(st), "encoding": enc, "eol": eol,
            "mixed": bool(crlf and crlf != text.count("\n")),
            "size": len(data), "writable": os.access(path, os.W_OK)}


def atomic_write(path, data, mode=None):
    folder = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".pocket-save-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode if mode is not None else 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


@route("POST", "/api/fs/write")
def write_file(req):
    """Save text. Needs either create=true (fails if the file exists) or the etag that was read
    (fails if the file changed on disk since), or an explicit force=true after the user confirms."""
    path = resolve(req.arg("path"))
    if path in config.roots():
        raise ApiError(400, "is_root", "That is a folder.")
    text = req.arg("text")
    enc = req.json.get("encoding") or "utf-8"
    if enc not in ("utf-8", "utf-8-sig", "latin-1"):
        raise ApiError(400, "bad_value", "Unsupported encoding.")
    text = text.replace("\r\n", "\n")
    if req.json.get("eol") == "\r\n":
        text = text.replace("\n", "\r\n")
    try:
        data = text.encode(enc)
    except UnicodeEncodeError:
        try:
            data, enc = text.encode("utf-8"), "utf-8"
        except UnicodeEncodeError:
            raise ApiError(400, "bad_text", "The text contains half of an emoji or other broken character. Remove it and save again.")
    if len(data) > MAX_EDIT:
        raise ApiError(413, "too_large", "The editor saves files up to 3 MB. Copy the text out, or split the file.")
    check_name(os.path.basename(path))
    with _write_lock:     # the etag check and the replace must be one step
        return store(req, path, data, enc)


def store(req, path, data, enc):
    if not os.path.isdir(os.path.dirname(path)):
        raise ApiError(404, "no_folder", "The folder for this file does not exist.")
    if req.json.get("create"):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            raise exists_error(path)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
    else:
        mode = None
        try:
            st = os.stat(path)
            if not stat.S_ISREG(st.st_mode):
                raise ApiError(400, "not_file", "That is not a regular file.")
            if not os.access(path, os.W_OK):
                raise ApiError(403, "permission", "This file is read-only.")
            mode = stat.S_IMODE(st.st_mode)
            if req.json.get("force") is not True and req.json.get("etag") != etag(st):
                raise ApiError(409, "changed", "This file changed on disk after you opened it.")
        except FileNotFoundError:
            if req.json.get("force") is not True:
                raise ApiError(409, "gone", "This file was moved or deleted after you opened it.")
        atomic_write(path, data, mode)
    return {"path": path, "etag": etag(os.stat(path)), "size": len(data), "encoding": enc}


@route("POST", "/api/fs/mkdir")
def mkdir(req):
    path = target(req.arg("path"))
    check_name(os.path.basename(path))
    try:
        if req.json.get("parents"):
            os.makedirs(path, exist_ok=True)
        else:
            os.mkdir(path)
    except FileExistsError:
        raise exists_error(path)
    return entry(path)


@route("POST", "/api/fs/move")
def move(req):
    src = target(req.arg("from"))
    dst = target(req.arg("to"))
    check_name(os.path.basename(dst))
    if not os.path.lexists(src):
        raise ApiError(404, "not_found", "“%s” no longer exists." % os.path.basename(src))
    if src == dst:
        return entry(dst)
    if os.path.lexists(dst) and not same_file(src, dst):
        raise exists_error(dst)
    if inside(dst, src):
        raise ApiError(400, "into_self", "A folder can't be moved into itself.")
    try:
        os.rename(src, dst)
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
        cross_move(src, dst)   # to or from a mounted iOS folder
    return entry(dst)


def same_file(a, b):
    try:   # changing only upper/lower case on a case-insensitive iOS mount
        return a.lower() == b.lower() and os.path.samefile(a, b)
    except OSError:
        return False


def copy_file(src, dst, follow_symlinks=True):
    """shutil.copy2 for ordinary files only; a pipe or device would never finish."""
    if not follow_symlinks and os.path.islink(src):
        os.symlink(os.readlink(src), dst)
        return dst
    with open_regular(src) as f, open(dst, "xb") as out:
        shutil.copyfileobj(f, out, 262144)
    shutil.copystat(src, dst)
    return dst


def copy_any(src, dst):
    """Copy a file, link or folder. What can't be copied (pipes, devices, unreadable files) is listed, not skipped silently."""
    if os.path.isdir(src) and not os.path.islink(src):
        bad = []

        def one(a, b):
            try:
                copy_file(a, b, follow_symlinks=False)
            except (OSError, ApiError) as e:
                bad.append("%s: %s" % (os.path.basename(a), getattr(e, "message", None) or e.strerror or e))
        try:
            shutil.copytree(src, dst, symlinks=True, copy_function=one)
        except shutil.Error as e:
            bad += [str(x[2]) for x in e.args[0]]
        return bad
    copy_file(src, dst, follow_symlinks=False)
    return []


def cross_move(src, dst):
    """Move between file systems: the original goes only after a complete copy."""
    bad = copy_any(src, dst)
    if bad:
        shutil.rmtree(dst, ignore_errors=True)
        raise ApiError(500, "copy_failed", "Nothing was moved, because some files can't be copied: %s" % "; ".join(bad[:3]))
    if os.path.isdir(src) and not os.path.islink(src):
        shutil.rmtree(src)
    else:
        os.unlink(src)


@route("POST", "/api/fs/copy")
def copy(req):
    src = target(req.arg("from"))
    folder = resolve(req.arg("folder"))
    if not os.path.lexists(src):
        raise ApiError(404, "not_found", "“%s” no longer exists." % os.path.basename(src))
    if inside(folder, src) and os.path.isdir(src) and not os.path.islink(src):
        raise ApiError(400, "into_self", "A folder can't be copied into itself.")
    dst = os.path.join(folder, free_name(folder, os.path.basename(src)))
    try:
        bad = copy_any(src, dst)
    except OSError as e:
        if os.path.isfile(dst) and not os.path.islink(dst) and e.errno in (errno.ENOSPC, errno.EDQUOT, errno.EIO):
            os.unlink(dst)       # half a file is worse than none
        raise
    if bad:
        raise ApiError(500, "copy_failed", "Some files could not be copied: %s" % "; ".join(bad[:3]))
    return entry(dst)


# -- trash ----------------------------------------------------------------
@route("POST", "/api/fs/trash")
def to_trash(req):
    return trash(req.arg("path"))


def trash(raw):
    path = target(raw)
    if not os.path.lexists(path):
        raise ApiError(404, "not_found", "“%s” no longer exists." % os.path.basename(path))
    if any(inside(r, path) for r in config.roots()) or inside(config.DATA, path):
        raise ApiError(400, "is_root", "That folder contains POCKET OS data and can't be deleted here.")
    tid = "%d-%s" % (time.time_ns() // 1000, os.urandom(3).hex())
    box = os.path.join(config.TRASH, tid)
    os.mkdir(box, 0o700)
    config.write_json("trash/%s/meta.json" % tid, {"path": path, "at": int(time.time())})
    try:
        item = os.path.join(box, "item")
        try:
            os.rename(path, item)
        except OSError as e:
            if e.errno != errno.EXDEV:
                raise
            cross_move(path, item)
    except BaseException:
        if not os.path.lexists(os.path.join(box, "item")):
            shutil.rmtree(box, ignore_errors=True)
        raise
    return {"id": tid, "path": path}


def trash_box(tid):
    if not isinstance(tid, str) or not tid.replace("-", "").isalnum():
        raise ApiError(400, "bad_value", "Unknown trash item.")
    box = os.path.join(config.TRASH, tid)
    if not os.path.isdir(box):
        raise ApiError(404, "not_found", "That item is no longer in the trash.")
    return box


@route("GET", "/api/fs/trash")
def list_trash(req):
    out = []
    for tid in sorted(os.listdir(config.TRASH), reverse=True):
        meta = config.read_json("trash/%s/meta.json" % tid, None)
        item = os.path.join(config.TRASH, tid, "item")
        if meta and os.path.lexists(item):
            st = os.lstat(item)
            out.append({"id": tid, "name": os.path.basename(meta["path"]), "path": meta["path"], "at": meta["at"],
                        "dir": stat.S_ISDIR(st.st_mode), "size": st.st_size})
    return {"items": out}


@route("POST", "/api/fs/restore")
def restore(req):
    tid = req.arg("id")
    box = trash_box(tid)
    dst = target(config.read_json("trash/%s/meta.json" % tid, {}).get("path"))
    folder = os.path.dirname(dst)
    os.makedirs(folder, exist_ok=True)
    dst = os.path.join(folder, free_name(folder, os.path.basename(dst)))
    item = os.path.join(box, "item")
    try:
        os.rename(item, dst)
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
        cross_move(item, dst)
    shutil.rmtree(box, ignore_errors=True)
    return entry(dst)


@route("POST", "/api/fs/purge")
def purge(req):
    if req.json.get("confirm") is not True:
        raise ApiError(400, "confirm", "Permanent deletion needs confirmation.")
    boxes = [trash_box(req.arg("id"))] if not req.json.get("all") else \
        [os.path.join(config.TRASH, t) for t in os.listdir(config.TRASH)]
    for b in boxes:
        shutil.rmtree(b)
    return {"removed": len(boxes)}


# -- transfer -------------------------------------------------------------
@route("GET", "/api/fs/raw")
def raw(req):
    path = resolve(req.q("path"))
    if not os.path.isfile(path):
        raise ApiError(400, "not_file", "That is not a file.")
    ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
    dl = req.q("dl") == "1" or ctype not in INLINE
    f = open_regular(path)
    size = os.fstat(f.fileno()).st_size
    headers = {"Accept-Ranges": "bytes",
               # A file must never run script with the desktop's privileges.
               "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:",
               "Content-Disposition": "%s; filename*=UTF-8''%s" % ("attachment" if dl else "inline", quote(clean(os.path.basename(path))))}
    if ctype == "application/pdf":
        headers.pop("Content-Security-Policy")
    status = 200
    rng = req.h.headers.get("Range") or ""      # Safari needs ranges for audio and video
    want = re.match(r"^bytes=(?:([0-9]{1,18})-([0-9]{0,18})|-([0-9]{1,18}))$", rng)     # anything else means the whole file
    if want and size and not (want[2] and int(want[2]) < int(want[1])):
        start = int(want[1]) if want[1] else max(0, size - int(want[3]))
        stop = min(int(want[2]), size - 1) if want[2] else size - 1
        if start > stop or want[3] and not int(want[3]):
            f.close()
            raise ApiError(416, "range", "Bad range.")
        f.seek(start)
        headers["Content-Range"] = "bytes %d-%d/%d" % (start, stop, size)
        size, status = stop - start + 1, 206
    return Stream(f, size, ctype if not dl else "application/octet-stream", headers, status=status)


@route("GET", "/api/fs/zip")
def zip_dir(req):
    path = resolve(req.q("path"))
    if not os.path.isdir(path):
        raise ApiError(400, "not_dir", "That is not a folder.")
    fd, tmp = tempfile.mkstemp(dir=config.RUN, prefix="zip-")
    total, room = 0, shutil.disk_usage(config.RUN).free - 20 * 1024 * 1024
    base_name = os.path.basename(path)
    try:
        with os.fdopen(fd, "wb") as out, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1, strict_timestamps=False) as z:
            for base, dirs, files in os.walk(path):
                dirs[:] = [d for d in dirs if d not in ("node_modules", "__pycache__") and not inside(os.path.join(base, d), config.DATA)]
                rel = os.path.relpath(base, path)
                if not files and not dirs:
                    z.write(base, clean(os.path.normpath(os.path.join(base_name, rel))))
                for n in files:
                    full = os.path.join(base, n)
                    if os.path.islink(full) or not os.path.isfile(full):
                        continue
                    total += os.path.getsize(full)
                    if total > 300 * 1024 * 1024:
                        raise ApiError(413, "too_large", "This folder is over 300 MB. Zip it in the Terminal.")
                    if total > room:
                        raise ApiError(507, "no_space", "There is not enough free space to build the ZIP.")
                    z.write(full, clean(os.path.normpath(os.path.join(base_name, rel, n))))
    except BaseException:
        os.unlink(tmp)
        raise
    return Stream(open(tmp, "rb"), os.path.getsize(tmp), "application/zip",
                  {"Content-Disposition": "attachment; filename*=UTF-8''%s.zip" % quote(clean(base_name))},
                  cleanup=lambda: os.unlink(tmp))


@route("PUT", "/api/fs/upload")
def upload(req):
    """Raw request body to a new file. Never overwrites: a taken name gets ' copy'."""
    folder = resolve(req.q("folder"))
    if not os.path.isdir(folder):
        raise ApiError(400, "not_dir", "That is not a folder.")
    name = check_name(req.q("name") or "")
    left = req.length
    if left > 500 * 1024 * 1024:
        raise ApiError(413, "too_large", "Uploads are limited to 500 MB.")
    if left > shutil.disk_usage(folder).free:
        raise ApiError(507, "no_space", "There is not enough free space for that file.")
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".pocket-upload-")
    try:
        with os.fdopen(fd, "wb") as f:
            while left:
                chunk = req.h.read_body(min(65536, left))
                if not chunk:
                    raise ApiError(400, "incomplete", "The upload was interrupted. Nothing was saved.")
                f.write(chunk)
                left -= len(chunk)
        os.chmod(tmp, 0o644)
        while True:
            dst = os.path.join(folder, free_name(folder, name))
            try:
                os.close(os.open(dst, os.O_CREAT | os.O_EXCL))   # claim the name, then swap in the data
                break
            except FileExistsError:
                continue
        os.replace(tmp, dst)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return entry(dst)


@route("GET", "/api/fs/hash")
def hash_file(req):
    path = resolve(req.q("path"))
    if not os.path.isfile(path):
        raise ApiError(400, "not_file", "Choose a file to hash.")
    hs = {n: hashlib.new(n) for n in ("md5", "sha1", "sha256", "sha512")}
    with open_regular(path) as f:
        for chunk in iter(lambda: f.read(262144), b""):
            for h in hs.values():
                h.update(chunk)
    return {"path": path, "size": os.path.getsize(path), "hashes": {n: h.hexdigest() for n, h in hs.items()}}
