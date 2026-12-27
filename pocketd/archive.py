"""Background jobs, archives, file identification, storage usage and duplicates.

Everything here treats archives and file contents as hostile, and every walk is bounded.
Heavy modules (zipfile, tarfile, gzip) are imported where they are used: iSH starts slowly.
"""
import heapq
import json
import os
import re
import secrets
import shutil
import stat
import struct
import sys
import threading
import time
import traceback
from urllib.parse import quote

from . import config, fs
from .web import ApiError, Stream, route

MB = 1024 * 1024
CHUNK = 256 * 1024
MAX_ENTRIES = 20000           # in one archive
MAX_UNPACKED = 2048 * MB
MAX_RATIO = 200               # unpacked to packed, once past RATIO_FROM. Real data stays far below this.
RATIO_FROM = 64 * MB
MAX_INDEX = 4 * MB            # a ZIP's own table of contents
SPARE = 50 * MB               # always leave this much free


# -- jobs ------------------------------------------------------------------
class Cancelled(Exception):
    pass


JOBS = {}
_jobs_lock = threading.Lock()


class Job:
    """One piece of slow work with progress. The page polls it and may cancel it."""

    def __init__(self, kind, title):
        self.id, self.kind, self.title = secrets.token_hex(6), kind, title
        self.state, self.done, self.total, self.note = "running", 0, 0, ""
        self.result = self.error = None
        self.started, self.ended = time.time(), None
        self.stop = False
        self.cleanup = None       # frees what a finished job still holds, such as a ZIP waiting for download

    def tick(self, n=0, note=None):
        """Report progress. Raises Cancelled when the user asked to stop, so call it often."""
        if self.stop:
            raise Cancelled
        self.done += n
        if note is not None:
            self.note = note[-200:]

    def info(self):
        return {k: getattr(self, k) for k in ("id", "kind", "title", "state", "done", "total", "note", "result", "error", "started", "ended")}


def start_job(kind, title, fn):
    """Run fn(job) in the background and return the job at once. fn's return value becomes the result."""
    with _jobs_lock:
        if sum(j.state == "running" for j in JOBS.values()) >= 3:
            raise ApiError(429, "busy", "Three background jobs are already running. Wait for one to finish, or cancel it.")
        for old in sorted((j for j in JOBS.values() if j.state != "running"), key=lambda j: j.started)[:-15]:
            JOBS.pop(old.id)
            if old.cleanup:
                old.cleanup()
        job = Job(kind, title)
        JOBS[job.id] = job

    def run():
        state = "failed"
        try:
            sweep()
            job.result = fn(job)
            state = "done"
        except Cancelled:
            state, job.error = "cancelled", "Cancelled. Nothing was left behind."
        except ApiError as e:
            job.error = e.message
        except MemoryError:
            job.error = "There was not enough memory for this."
        except OSError as e:
            job.error = "%s%s" % (e.strerror or e, ": " + os.path.basename(str(e.filename)) if e.filename else "")
        except Exception:
            traceback.print_exc()
            sys.stderr.flush()
            job.error = "Something went wrong. Details are in the POCKET OS log."
        job.ended, job.state = time.time(), state       # the state last: it tells the page the rest is ready
    threading.Thread(target=run, daemon=True).start()
    return job.info()


def get_job(jid):
    job = JOBS.get(jid)
    if not job:
        raise ApiError(404, "no_job", "That job is gone. Background jobs do not survive a restart of POCKET OS.")
    return job


@route("GET", "/api/files/jobs")
def list_jobs(req):
    return {"items": [dict(j.info(), result=None) for j in sorted(JOBS.values(), key=lambda j: -j.started)]}


@route("GET", "/api/files/job")
def one_job(req):
    """wait=1 holds the answer until the job ends or three seconds have passed, so a page needs no fast polling."""
    job, end = get_job(req.q("id")), time.monotonic() + 3
    while req.q("wait") and job.state == "running" and time.monotonic() < end:
        time.sleep(0.1)
    return job.info()


@route("POST", "/api/files/cancel")
def cancel_job(req):
    get_job(req.arg("id")).stop = True


# -- unfinished work -------------------------------------------------------
# iOS can end iSH at any moment. Every partly written file or folder is listed in work.json first,
# so whatever a dead process left behind is found and removed the next time a job starts.
TOKEN = secrets.token_hex(8)
_work_lock = threading.Lock()


def _work(change):
    with _work_lock:
        items = config.read_json("work.json", [])
        items = [i for i in items if isinstance(i, dict) and isinstance(i.get("path"), str)] if isinstance(items, list) else []
        new = change(items)
        if new != items:
            config.write_json("work.json", new)


def begin_part(folder, suffix="", is_dir=False):
    """A private temporary file or folder beside where the result will go."""
    path = os.path.join(folder, ".pocket-part-%s%s" % (secrets.token_hex(6), suffix))
    _work(lambda items: items + [{"path": path, "pid": os.getpid(), "token": TOKEN}])
    if is_dir:
        os.mkdir(path, 0o700)
    else:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    return path


def end_part(path):
    """Forget a part, removing it if it is still there."""
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path, ignore_errors=True)
    elif os.path.lexists(path):
        os.unlink(path)
    _work(lambda items: [i for i in items if i["path"] != path])


def is_pocket(pid):
    """Whether this process number is another living POCKET OS process."""
    if pid == os.getpid():
        return False
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            return b"pocketd" in f.read()
    except (OSError, TypeError):
        return False


def sweep():
    """Remove what processes that no longer exist left behind. Returns how many things."""
    dead = []

    def pick(items):
        keep = []
        for i in items:
            (keep if i.get("token") == TOKEN or is_pocket(i.get("pid")) else dead).append(i)
        return keep
    _work(pick)
    for i in dead:
        p = i["path"]
        if os.path.basename(p).startswith(".pocket-part-"):
            shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) and not os.path.islink(p) else os.path.lexists(p) and os.unlink(p)
    return len(dead)


_place_lock = threading.Lock()


def place(tmp, folder, name):
    """Move a finished part to its final name, or the next free one. Never replaces anything."""
    with _place_lock:
        while True:
            dst = os.path.join(folder, fs.free_name(folder, name))
            if os.path.isdir(tmp):
                os.rename(tmp, dst)      # free_name just said nothing is there
                return dst
            try:
                os.close(os.open(dst, os.O_CREAT | os.O_EXCL))
            except FileExistsError:
                continue
            os.replace(tmp, dst)
            return dst


def need_space(folder, size):
    free = shutil.disk_usage(folder).free
    if size + SPARE > free:
        raise ApiError(507, "no_space", "This needs about %s and only %s is free." % (human(size + SPARE), human(free)))


def human(n):
    for u in ("bytes", "KB", "MB", "GB"):
        if n < 1000 or u == "GB":
            return "%d %s" % (n, u) if u == "bytes" else "%.1f %s" % (n, u)
        n /= 1000.0


# -- walking ---------------------------------------------------------------
def tree(path, job=None, skip=(), skip_dir=None):
    """Yield (full path, path relative to the parent of `path`, lstat) for everything below and including path.

    Links are reported, never followed. POCKET OS's own data is never included.
    """
    stack = [(path, os.path.basename(path))]
    while stack:
        p, rel = stack.pop()
        if fs.inside(p, config.DATA):
            continue
        try:
            st = os.lstat(p)
        except OSError:
            continue
        if skip_dir and stat.S_ISDIR(st.st_mode) and p != path and skip_dir(p):
            continue
        if job:
            job.tick()
        yield p, rel, st
        if stat.S_ISDIR(st.st_mode):
            try:
                names = sorted(os.listdir(p), reverse=True)
            except OSError:
                continue
            for n in names:
                full = os.path.join(p, n)
                if n in skip and os.path.isdir(full):
                    continue
                stack.append((full, rel + "/" + n))


def own_paths(req, name="paths", most=2000):
    """A checked list of existing things to work on, without duplicates or things inside each other."""
    raw = req.arg(name, list)
    if not raw or len(raw) > most:
        raise ApiError(400, "bad_value", "Choose between 1 and %d items." % most)
    out = []
    for r in raw:
        p = fs.target(r)
        if not os.path.lexists(p):
            raise ApiError(404, "not_found", "“%s” no longer exists." % os.path.basename(p))
        out.append(p)
    out = list(dict.fromkeys(out))
    return [p for p in out if not any(p != o and fs.inside(p, o) for o in out)]


# -- what a file really is -------------------------------------------------
SIGNS = [   # offset, bytes, id, label, extensions that fit
    (0, b"\x89PNG\r\n\x1a\n", "image", "PNG image", "png"), (0, b"\xff\xd8\xff", "image", "JPEG image", "jpg jpeg"),
    (0, b"GIF8", "image", "GIF image", "gif"), (0, b"%PDF-", "pdf", "PDF document", "pdf ai"), (0, b"BM", "image", "BMP image", "bmp"),
    (0, b"II*\0", "image", "TIFF image", "tif tiff dng"), (0, b"MM\0*", "image", "TIFF image", "tif tiff dng"), (0, b"\0\0\1\0", "image", "Icon", "ico"),
    (0, b"8BPS", "image", "Photoshop document", "psd"),
    (0, b"\x1f\x8b", "archive", "Gzip archive", "gz tgz svgz"), (0, b"BZh", "archive", "Bzip2 archive", "bz2 tbz2"), (0, b"\xfd7zXZ\0", "archive", "XZ archive", "xz txz"),
    (0, b"7z\xbc\xaf\x27\x1c", "archive", "7-Zip archive", "7z"), (0, b"Rar!\x1a\x07", "archive", "RAR archive", "rar"), (0, b"\x28\xb5\x2f\xfd", "archive", "Zstandard archive", "zst"),
    (257, b"ustar", "archive", "Tar archive", "tar"), (0, b"SQLite format 3\0", "database", "SQLite database", "db sqlite sqlite3 db3"),
    (0, b"\x7fELF", "program", "Linux program or library", "so o bin elf ko"), (0, b"MZ", "program", "Windows program", "exe dll sys scr"),
    (0, b"\xcf\xfa\xed\xfe", "program", "Apple program", "dylib"), (0, b"\0asm", "program", "WebAssembly module", "wasm"),
    (0, b"ID3", "audio", "MP3 audio", "mp3"), (0, b"fLaC", "audio", "FLAC audio", "flac"), (0, b"OggS", "audio", "Ogg audio or video", "ogg oga ogv opus"), (0, b"MThd", "audio", "MIDI music", "mid midi"),
    (0, b"\x1aE\xdf\xa3", "video", "Matroska or WebM video", "mkv webm mka"), (0, b"wOFF", "font", "Web font", "woff"), (0, b"wOF2", "font", "Web font", "woff2"),
    (0, b"\0\1\0\0\0", "font", "TrueType font", "ttf"), (0, b"OTTO", "font", "OpenType font", "otf"), (0, b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "document", "Older Microsoft Office document", "doc xls ppt msi msg"),
    (0, b"GDPC", "game", "Godot package", "pck"), (0, b"glTF", "model", "glTF 3D model", "glb"),
]
STRICT = set(" ".join(s[4] for s in SIGNS).split()) - {"bin", "o", "so", "ai", "ogg", "mp3", "db", "tar", "sys", "ko"} | {"wav", "webp", "avi", "mp4", "mov", "zip", "docx", "xlsx", "pptx", "epub"}
TEXTY = set("txt md markdown csv tsv json html htm css js mjs ts py sh xml svg yml yaml toml ini log sql c h rs go java rb php".split())


def identify(head, size):
    """(id, label, fitting extensions) from the first bytes, or None when they say nothing certain."""
    if not size:
        return "empty", "Empty file", set()
    if head[:4] == b"RIFF":
        kind = {b"WAVE": ("audio", "WAV audio", {"wav"}), b"WEBP": ("image", "WebP image", {"webp"}), b"AVI ": ("video", "AVI video", {"avi"})}.get(head[8:12])
        if kind:
            return kind
    if head[4:8] == b"ftyp":
        b = head[8:12]
        if b[:3] in (b"hei", b"hev", b"mif", b"msf"):
            return "image", "HEIC photo", {"heic", "heif"}
        if b == b"avif":
            return "image", "AVIF image", {"avif"}
        if b[:3] == b"M4A":
            return "audio", "MPEG-4 audio", {"m4a", "mp4", "m4b"}
        return ("video", "QuickTime video", {"mov", "qt"}) if b == b"qt  " else ("video", "MPEG-4 video", {"mp4", "m4v", "mov", "m4a", "3gp"})
    if head[:4] in (b"PK\3\4", b"PK\5\6"):
        first = head[30:120]
        if first.startswith(b"mimetype"):
            return ("document", "EPUB book", {"epub"}) if b"epub" in first else ("document", "OpenDocument file", {"odt", "ods", "odp"})
        if b"[Content_Types].xml" in head or first.startswith((b"_rels/", b"word/", b"xl/", b"ppt/")):
            return "document", "Microsoft Office document", {"docx", "xlsx", "pptx", "docm", "xlsm", "zip"}
        return "archive", "ZIP archive", {"zip", "jar", "apk", "docx", "xlsx", "pptx", "epub", "odt", "ods", "whl", "ipa", "cbz", "als", "gdz", "xpi", "aab"}
    for at, magic, kind, label, exts in SIGNS:
        if head[at:at + len(magic)] == magic and not (magic == b"BM" and struct.unpack("<I", head[2:6].ljust(4, b"\0"))[0] != size):
            return kind, label, set(exts.split())
    if len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0 and head[1] & 6:
        return "audio", "MP3 audio", {"mp3", "aac"}
    return None


def as_text(head, whole):
    """The text, or None when this is not text. A character cut in half at the end is dropped."""
    if b"\0" in head[:8192]:
        return None
    try:
        return head.decode("utf-8")
    except UnicodeDecodeError as e:
        if not whole and e.start > len(head) - 4:
            return head[:e.start].decode("utf-8")
    odd = sum(b < 9 or 13 < b < 32 and b != 27 for b in head[:8192])
    return head.decode("latin-1") if odd * 50 < len(head[:8192]) else None


def text_label(text, ext):
    t = text[:2000].lstrip("\ufeff \t\r\n").lower()
    if text.startswith("#!"):
        return "Script"
    if t.startswith("<?xml") or t.startswith("<svg"):
        return "SVG image" if "<svg" in t else "XML text"
    if t.startswith("<!doctype html") or t.startswith("<html"):
        return "HTML page"
    if ext == "json" or t[:1] in ("{", "[") and ext not in TEXTY:
        try:
            json.loads(text)
            return "JSON data"
        except ValueError:
            pass
    return "Text"


def image_size(head, label):
    try:
        if label.startswith("PNG"):
            return list(struct.unpack(">II", head[16:24]))
        if label.startswith("GIF"):
            return list(struct.unpack("<HH", head[6:10]))
        if label.startswith("BMP"):
            w, ht = struct.unpack("<ii", head[18:26])
            return [w, abs(ht)]
        if label.startswith("WebP"):
            if head[12:16] == b"VP8X":
                return [1 + int.from_bytes(head[24:27], "little"), 1 + int.from_bytes(head[27:30], "little")]
            if head[12:16] == b"VP8 ":
                return [v & 0x3FFF for v in struct.unpack("<HH", head[26:30])]
            if head[12:16] == b"VP8L":
                b = int.from_bytes(head[21:25], "little")
                return [(b & 0x3FFF) + 1, (b >> 14 & 0x3FFF) + 1]
        if label.startswith("JPEG"):
            at = 2
            while at + 9 < len(head):
                if head[at] != 0xFF:
                    return None
                m = head[at + 1]
                if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                    ht, w = struct.unpack(">HH", head[at + 5:at + 9])
                    return [w, ht]
                at += 2 + struct.unpack(">H", head[at + 2:at + 4])[0]
    except (struct.error, IndexError):
        pass
    return None


def pdf_info(f, size):
    """What can be read without a PDF library. Pages are None when they are inside compressed objects."""
    f.seek(0)
    data = f.read(8 * MB)
    if size > len(data):
        f.seek(max(len(data), size - MB))
        data += f.read(MB)
    out = {"version": data[5:8].decode("latin-1"), "encrypted": b"/Encrypt" in data, "pages": None, "title": None}
    counts = [int(m) for m in re.findall(rb"/Type\s*/Pages\b[^>]{0,400}?/Count\s+(\d{1,6})", data)] + \
             [int(m) for m in re.findall(rb"/Count\s+(\d{1,6})[^>]{0,400}?/Type\s*/Pages\b", data)]
    if counts:
        out["pages"] = max(counts)
    elif size <= 8 * MB:
        out["pages"] = len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", data)) or None
    m = re.search(rb"/Title\s*\(((?:[^()\\]|\\.){1,200})\)", data)
    if m and not out["encrypted"]:
        raw = re.sub(rb"\\(.)", rb"\1", m[1])
        out["title"] = raw[2:].decode("utf-16-be", "ignore") if raw[:2] == b"\xfe\xff" else raw.decode("latin-1")
    return out


def folder_info(path):
    end, files, dirs, total, kinds, newest, cut = time.monotonic() + 3, 0, 0, 0, {}, None, False
    for p, rel, st in tree(path):
        if p == path:
            continue
        if stat.S_ISDIR(st.st_mode):
            dirs += 1
            continue
        files += 1
        total += st.st_size
        ext = os.path.splitext(p)[1].lower().lstrip(".")[:12] or "none"
        kinds[ext] = kinds.get(ext, 0) + 1
        if not newest or st.st_mtime > newest[1]:
            newest = (p, st.st_mtime)
        if files % 64 == 0 and time.monotonic() > end:
            cut = True
            break
    return {"files": files, "folders": dirs, "size": total, "partial": cut, "kinds": sorted(kinds.items(), key=lambda k: -k[1])[:8],
            "newest": {"path": newest[0], "mtime": newest[1]} if newest else None}


@route("GET", "/api/files/peek")
def peek(req):
    """Everything a preview needs, decided by the content of the file and not by its name."""
    path = fs.resolve(req.q("path"))
    try:
        st = os.stat(path)
    except FileNotFoundError:       # quite normal: a preview was asked for just before the file was moved
        return {"path": path, "name": fs.clean(os.path.basename(path)), "size": 0, "mtime": 0, "note": "This file no longer exists here.", "label": "Gone", "kind": "gone"}
    out = {"path": path, "name": fs.clean(os.path.basename(path)), "size": st.st_size, "mtime": st.st_mtime, "note": None, "label": "", "kind": "other"}
    if stat.S_ISDIR(st.st_mode):
        return dict(out, kind="folder", label="Folder", folder=folder_info(path))
    if not stat.S_ISREG(st.st_mode):
        label = "Named pipe" if stat.S_ISFIFO(st.st_mode) else "Socket" if stat.S_ISSOCK(st.st_mode) else "Device"
        return dict(out, kind="special", label=label, note="Programs use this to talk to each other. It has no content to show.")
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    with fs.open_regular(path) as f:
        head = f.read(128 * 1024)
        whole = len(head) >= st.st_size
        found = identify(head, st.st_size)
        if found:
            out["kind"], out["label"], fits = found
            if ext in STRICT | TEXTY and fits and ext not in fits:
                out["note"] = "The name ends in .%s, but the content is: %s." % (ext, out["label"])
        else:
            text = as_text(head, whole)
            if text is None:
                out.update(kind="binary", label="Binary data")
                if ext in STRICT:
                    out["note"] = "The name ends in .%s, but the content is not that. The file may be damaged or renamed." % ext
                elif ext in TEXTY:
                    out["note"] = "The name ends in .%s, but this is not text." % ext
                out["hex"] = head[:256].hex()
            else:
                out.update(kind="text", label=text_label(text, ext), text=text, cut=not whole)
                if ext in STRICT:
                    out["note"] = "The name ends in .%s, but the content is text." % ext
        if out["kind"] == "image":
            out["dims"] = image_size(head, out["label"])
        if out["kind"] == "pdf":
            out["pdf"] = pdf_info(f, st.st_size)
    if out["kind"] == "archive" or out["label"] == "ZIP archive":
        try:
            out["archive"] = listing(path)
        except ApiError as e:
            out["archive"] = {"error": e.message, "items": []}
    return out


# -- reading archives ------------------------------------------------------
def damaged(why=""):
    return ApiError(400, "bad_archive", "This archive is damaged or incomplete.%s" % (" " + why if why else ""))


def bomb(text):
    return ApiError(413, "too_large", text + " Nothing was extracted.")


def open_zip(path, max_index=MAX_INDEX, max_entries=MAX_ENTRIES):
    """A ZipFile whose table of contents is known to be of a reasonable size before it is loaded."""
    import zipfile
    f = fs.open_regular(path)
    try:
        end = zipfile._EndRecData(f)      # exactly what ZipFile itself will rely on
        if not end:
            raise damaged("It has no table of contents.")
        if end[5] > max_index or end[4] > max_entries:
            raise bomb("This ZIP lists more than %d files." % max_entries)
        f.seek(0)
        z = zipfile.ZipFile(f)
        z.pocket_file = f         # closing a ZipFile does not close a file it was given
        if len(z.infolist()) > max_entries:
            raise bomb("This ZIP lists more than %d files." % max_entries)
        return z
    except (zipfile.BadZipFile, NotImplementedError, ValueError, EOFError, struct.error) as e:
        f.close()
        raise damaged(str(e)[:120])
    except BaseException:
        f.close()
        raise


class Plain:
    """The unpacked bytes of a .gz, .bz2 or .xz, safe to hand to tarfile.

    tarfile reads headers of any size it is told to, straight into memory, and steps back a little
    now and then. So single reads are limited, a short tail is kept, and nothing ever rewinds.
    """
    LIMIT = 4 * MB

    def __init__(self, f, most):
        self.f, self.pos, self.tail, self.back, self.most = f, 0, b"", 0, most

    def read(self, n=-1):
        if n < 0 or n > self.LIMIT:
            raise damaged("One of its headers is impossibly large.")
        back = b""
        if self.back:
            back = self.tail[len(self.tail) - self.back:][:n]
            self.back -= len(back)
            n -= len(back)
        data = self.f.read(n) if n else b""
        self.pos += len(data)
        if self.pos > self.most:
            raise bomb("This archive unpacks to more than %s." % human(self.most))
        self.tail = (self.tail + data)[-1024:]
        return back + data

    def tell(self):
        return self.pos - self.back

    def seek(self, to, whence=0):
        if whence:
            raise OSError("not supported")
        if to <= self.pos:
            if self.pos - to > len(self.tail):
                raise damaged()
            self.back = self.pos - to
        else:
            self.back = 0
            while self.pos < to:
                if not self.read(min(65536, to - self.pos)):
                    break
        return self.tell()


def errors():
    import gzip
    import tarfile
    import zipfile
    import zlib
    out = [gzip.BadGzipFile, tarfile.TarError, zipfile.BadZipFile, zlib.error, EOFError, struct.error, NotImplementedError, UnicodeError, ValueError, OverflowError, RuntimeError]
    try:
        import lzma
        out.append(lzma.LZMAError)
    except ImportError:
        pass
    return tuple(out)


def open_packed(f, head):
    try:
        if head[:2] == b"\x1f\x8b":
            import gzip
            return gzip.GzipFile(fileobj=f)
        if head[:3] == b"BZh":
            import bz2
            return bz2.BZ2File(f)
        if head[:6] == b"\xfd7zXZ\0":
            import lzma
            return lzma.LZMAFile(f)
    except ImportError:
        raise ApiError(501, "no_module", "This Python was built without support for that compression.")
    return f


def format_of(path):
    """zip, tar, single (one compressed file), or an explanation why not. Also returns whether it is compressed."""
    with fs.open_regular(path) as f:
        head = f.read(600)
        if head[:4] in (b"PK\3\4", b"PK\5\6", b"PK\7\x08"):
            return "zip", True
        f.seek(0)
        packed = head[:2] == b"\x1f\x8b" or head[:3] == b"BZh" or head[:6] == b"\xfd7zXZ\0"
        try:
            first = open_packed(f, head).read(512) if packed else head[:512]
        except (OSError,) + errors():
            raise damaged()
    if len(first) == 512 and tar_sum_ok(first) or first[257:262] == b"ustar" or path.lower().endswith(".tar"):
        return "tar", packed
    if packed:
        return "single", True
    import zipfile
    if zipfile.is_zipfile(path):      # a self-extracting ZIP has other data in front
        return "zip", True
    raise ApiError(415, "not_archive", "POCKET OS can open ZIP, TAR, TAR.GZ, TAR.BZ2 and TAR.XZ archives. For 7-Zip and RAR, install p7zip and use the Terminal.")


def tar_sum_ok(block):
    try:
        want = int(block[148:156].strip(b" \0") or b"x", 8)
    except ValueError:
        return False
    return want == sum(block[:148]) + sum(block[156:512]) + 256


def tar_members(path, most, limit=MAX_ENTRIES):
    """Yield (tar, member, raw file) one by one, never holding more than `limit` in memory."""
    import tarfile
    with fs.open_regular(path) as raw:
        head = raw.read(8)
        raw.seek(0)
        t = tarfile.TarFile(fileobj=Plain(open_packed(raw, head), most), mode="r", errorlevel=1)
        n = 0
        while True:
            m = t.next()
            if m is None:
                return
            n += 1
            if n > limit:
                raise bomb("This archive holds more than %d entries." % limit)
            yield t, m, raw


def safe_parts(name):
    """The parts of an archive entry's name, or an error. The whole archive is refused, because an
    archive with such a name was made to do harm or is badly broken."""
    if name.startswith("/") or "\0" in name or re.match(r"^[A-Za-z]:[\\/]", name):
        raise ApiError(400, "unsafe", "This archive contains an unsafe path, “%s”. Nothing was extracted." % name[:100])
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if ".." in parts or "..\\" in name:
        raise ApiError(400, "unsafe", "This archive contains an unsafe path, “%s”. Nothing was extracted." % name[:100])
    try:
        if len(os.fsencode(name)) > 1000 or any(len(os.fsencode(p)) > 255 for p in parts) or len(parts) > 60:
            raise ApiError(400, "unsafe", "This archive contains a name that is too long. Nothing was extracted.")
    except UnicodeEncodeError:
        raise ApiError(400, "unsafe", "This archive contains a name that is not valid. Nothing was extracted.")
    return parts


def listing(path, show=400):
    """The first names in an archive, and totals. Bounded in time: a compressed tar must be read from the start."""
    kind, _ = format_of(path)
    items, files, total, cut, end = [], 0, 0, False, time.monotonic() + 3
    if kind == "single":
        return {"format": "single", "items": [], "files": 1, "size": None, "partial": False}
    try:
        if kind == "zip":
            z = open_zip(path)
            with z.pocket_file, z:
                for i in z.infolist():
                    files += not i.is_dir()
                    total += i.file_size
                    if len(items) < show:
                        items.append({"name": fs.clean(i.filename), "dir": i.is_dir(), "size": i.file_size})
        else:
            for t, m, raw in tar_members(path, MAX_UNPACKED):
                files += m.isreg()
                total += m.size
                if len(items) < show:
                    items.append({"name": fs.clean(m.name), "dir": m.isdir(), "size": m.size, "link": m.issym() or m.islnk()})
                if time.monotonic() > end:
                    cut = True
                    break
    except errors() as e:
        raise damaged(str(e)[:120])
    return {"format": kind, "items": items, "files": files, "size": total, "partial": cut}


# -- extract ---------------------------------------------------------------
class Out:
    """Writes entries into a private folder, counting real bytes: an archive can lie about its sizes."""

    def __init__(self, job, stage, packed):
        self.job, self.stage, self.packed = job, stage, packed
        self.total = self.checked = self.files = 0
        self.links, self.skipped, self.nskipped = [], [], 0
        self.most = min(MAX_UNPACKED, max(0, shutil.disk_usage(stage).free - SPARE))

    def skip(self, name, why):
        self.nskipped += 1
        if len(self.skipped) < 50:
            self.skipped.append({"name": fs.clean(name)[:200], "why": why})

    def folder(self, parts):
        p = os.path.join(self.stage, *parts)
        os.makedirs(p, exist_ok=True)
        return p

    def write(self, parts, src, mode, mtime, on_read=None):
        self.folder(parts[:-1])
        dst = os.path.join(self.stage, *parts)
        if os.path.lexists(dst):
            if os.path.isdir(dst):
                raise damaged("It uses the same name for a file and a folder.")
            os.unlink(dst)         # a tar may hold a file twice; the later one counts
        with open(dst, "xb") as f:
            while True:
                chunk = src.read(CHUNK)
                if not chunk:
                    break
                self.count(len(chunk))
                f.write(chunk)
                self.job.tick(note="/".join(parts))
                if on_read:
                    on_read(len(chunk))
        os.chmod(dst, 0o600 | (mode or 0o644) & 0o777)      # never setuid
        try:
            os.utime(dst, (mtime, mtime))
        except (OSError, OverflowError, TypeError):
            pass
        self.files += 1

    def count(self, n):
        self.total += n
        if self.total > self.most:
            if self.most < MAX_UNPACKED:
                raise ApiError(507, "no_space", "There is not enough free space to extract this. Nothing was extracted.")
            raise bomb("This archive unpacks to more than %s." % human(MAX_UNPACKED))
        if self.total > RATIO_FROM and self.total > self.packed * MAX_RATIO:
            raise bomb("This archive unpacks to over %d times its size, which real files never do." % MAX_RATIO)
        if self.total - self.checked > 32 * MB:
            self.checked = self.total
            if shutil.disk_usage(self.stage).free < SPARE:
                raise ApiError(507, "no_space", "There is not enough free space to extract this. Nothing was extracted.")

    def finish_links(self):
        """Links are made last, so no file is ever written through one, and only if they stay inside."""
        made = []
        for parts, to in self.links:
            dst = os.path.join(self.stage, *parts)
            if to.startswith("/") or "\0" in to or os.path.lexists(dst):
                self.skip("/".join(parts), "a link that points outside the archive" if to.startswith("/") else "its name is taken")
                continue
            up = os.path.dirname(dst)
            if os.path.realpath(up) != up:       # its folder is itself a link: creating this could happen anywhere
                self.skip("/".join(parts), "a link inside another link")
                continue
            os.makedirs(up, exist_ok=True)
            os.symlink(to, dst)
            made.append(parts)
        self.links = made

    def check_links(self, root, strip=0):
        """Links can point through other links, so judge where each one really ends once all of them
        exist, and look again after removing one."""
        while True:
            bad = [p for p in self.links if not fs.inside(os.path.realpath(os.path.join(root, *p[strip:])), root)]
            if not bad:
                return len(self.links)
            for p in bad:
                os.unlink(os.path.join(root, *p[strip:]))
                self.skip("/".join(p), "a link that points outside the archive")
            self.links = [p for p in self.links if p not in bad]


def extract_zip(path, out, job):
    z = open_zip(path)
    with z.pocket_file, z:
        infos = z.infolist()
        job.total = sum(i.compress_size for i in infos) or 1
        need_space(out.stage, min(sum(i.file_size for i in infos), MAX_UNPACKED))
        for i in infos:       # look at every name before writing anything
            safe_parts(i.filename)
        for i in infos:
            parts = safe_parts(i.filename)
            job.tick()
            if parts and parts[0] == "__MACOSX":
                continue
            kind = stat.S_IFMT(i.external_attr >> 16)
            if i.is_dir() or not parts:
                out.folder(parts)
            elif kind == stat.S_IFLNK:
                if i.file_size > 1000:
                    raise damaged()
                with z.open(i) as src:
                    out.links.append((parts, os.fsdecode(src.read(1001))))
            elif kind not in (0, stat.S_IFREG):
                out.skip(i.filename, "not a file or folder")
            elif i.flag_bits & 1:
                raise ApiError(400, "encrypted", "This ZIP is protected with a password. Extract it in the Terminal with: unzip")
            else:
                try:
                    when = time.mktime(i.date_time + (0, 0, -1))
                except (ValueError, OverflowError):
                    when = time.time()
                with z.open(i) as src:
                    out.write(parts, src, i.external_attr >> 16, when)
            job.done += i.compress_size


def extract_tar(path, out, job):
    job.total = os.path.getsize(path) or 1
    for t, m, raw in tar_members(path, MAX_UNPACKED * 2):
        parts = safe_parts(m.name)
        job.done = min(raw.tell(), job.total)
        job.tick()
        if not parts or m.isdir():
            out.folder(parts)
        elif m.issym():
            out.links.append((parts, m.linkname))
        elif m.islnk():      # a hard link becomes a copy of a file that was already extracted
            src = os.path.join(out.stage, *safe_parts(m.linkname))
            if os.path.isfile(src) and not os.path.islink(src):
                if src == os.path.join(out.stage, *parts):
                    continue
                with open(src, "rb") as f:
                    out.write(parts, f, m.mode, m.mtime)
            else:
                out.skip(m.name, "a link to something that is not in the archive")
        elif m.isreg():
            out.write(parts, t.extractfile(m), m.mode, m.mtime)
        else:
            out.skip(m.name, "a device or pipe")


def extract_single(path, out, job):
    job.total = os.path.getsize(path) or 1
    name = os.path.splitext(os.path.basename(path))[0] or "file"
    with fs.open_regular(path) as raw:
        head = raw.read(8)
        raw.seek(0)

        def moved(n):
            job.done = min(raw.tell(), job.total)
        out.write([name], open_packed(raw, head), 0o644, os.path.getmtime(path), moved)


def stem_of(path):
    name = os.path.basename(path)
    return re.sub(r"(?i)\.(tar\.(gz|bz2|xz)|tgz|tbz2|txz|tar|zip|gz|bz2|xz|jar|cbz)$", "", name) or "Extracted"


def extract(job, path, folder):
    kind, _ = format_of(path)
    stage = begin_part(folder, is_dir=True)
    try:
        out = Out(job, stage, os.path.getsize(path))
        try:
            {"zip": extract_zip, "tar": extract_tar, "single": extract_single}[kind](path, out, job)
        except errors() as e:
            raise damaged(str(e)[:120] + (" " if str(e) else "") + "Nothing was extracted.")
        out.finish_links()
        out.check_links(stage)
        if not os.listdir(stage):
            raise ApiError(400, "empty", "This archive is empty.")
        job.tick()
        os.chmod(stage, 0o755)
        top, only = os.listdir(stage), None
        if len(top) == 1 and (os.path.isdir(os.path.join(stage, top[0])) or kind == "single") and not os.path.islink(os.path.join(stage, top[0])):
            only = top[0]         # do not wrap a folder in a folder
            out.check_links(os.path.join(stage, only), 1)
        dst = place(os.path.join(stage, only) if only else stage, folder, only or stem_of(path))
        # "../name/file" stays inside only while the folder keeps its name, and it may just have got another one.
        links = out.check_links(dst, 1 if only else 0) if out.links else 0
        return {"path": dst, "files": out.files, "links": links, "size": out.total, "skipped": out.skipped, "nskipped": out.nskipped}
    finally:
        end_part(stage)


@route("POST", "/api/files/extract")
def extract_route(req):
    path = fs.resolve(req.arg("path"))
    folder = fs.resolve(req.json.get("folder") or os.path.dirname(path))
    if not os.path.isfile(path):
        raise ApiError(400, "not_file", "Choose an archive.")
    if not os.path.isdir(folder):
        raise ApiError(400, "not_dir", "That is not a folder.")
    format_of(path)
    return start_job("extract", "Extracting %s" % fs.clean(os.path.basename(path)), lambda job: extract(job, path, folder))


# -- compress --------------------------------------------------------------
PACKED = tuple(".zip .gz .tgz .bz2 .xz .7z .rar .jpg .jpeg .png .gif .webp .heic .mp3 .m4a .mp4 .mov .webm .ogg .flac .docx .xlsx .pptx .epub .woff2".split())


def zip_add(z, full, name, tick, st=None):
    """Stream one file into a ZIP. Returns (size, sha256) of what was really stored."""
    import hashlib
    import zipfile
    sha, size = hashlib.sha256(), 0
    with fs.open_regular(full) as f:
        st = os.fstat(f.fileno())
        info = zipfile.ZipInfo(fs.clean(name), max((1980, 1, 1, 0, 0, 0), min(time.localtime(st.st_mtime)[:6], (2107, 12, 31, 23, 59, 58))))
        info.external_attr = (stat.S_IFREG | stat.S_IMODE(st.st_mode) & 0o777) << 16
        info.compress_type = zipfile.ZIP_STORED if name.lower().endswith(PACKED) else zipfile.ZIP_DEFLATED
        info.file_size = st.st_size
        with z.open(info, "w", force_zip64=st.st_size > 1500 * MB) as out:
            while True:
                chunk = f.read(CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                sha.update(chunk)
                out.write(chunk)
                tick(len(chunk), name)
    return size, sha.hexdigest()


def compress(job, paths, kind, tmp):
    """Write paths into the archive at tmp. Returns what was left out."""
    import zipfile
    job.note = "Measuring"
    files, size, skipped, nskip = [], 0, [], 0
    for p in paths:
        for full, rel, st in tree(p, job):
            if fs.inside(full, tmp):
                continue
            files.append((full, rel, st))
            size += st.st_size if stat.S_ISREG(st.st_mode) else 0
            if len(files) > 200000:
                raise ApiError(413, "too_many", "That is over 200,000 files. Archive it in the Terminal, or choose fewer folders.")
    need_space(os.path.dirname(tmp), size // 20 if size > 200 * MB else size)
    job.total = size

    def skip(rel, why):
        nonlocal nskip
        nskip += 1
        if len(skipped) < 50:
            skipped.append({"name": fs.clean(rel), "why": why})

    count, room = 0, 0

    def tick(n, note):
        nonlocal room
        room += n
        if room > 16 * MB:
            room = 0
            need_space(os.path.dirname(tmp), 0)
        job.tick(n, note)
    if kind == "zip":
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            for full, rel, st in files:
                if stat.S_ISDIR(st.st_mode):
                    info = zipfile.ZipInfo(fs.clean(rel) + "/", max((1980, 1, 1, 0, 0, 0), time.localtime(st.st_mtime)[:6]))
                    info.external_attr = (stat.S_IFDIR | 0o755) << 16 | 0x10
                    z.writestr(info, b"")
                elif stat.S_ISREG(st.st_mode):
                    try:
                        zip_add(z, full, rel, tick)
                        count += 1
                    except (PermissionError, FileNotFoundError) as e:
                        skip(rel, e.strerror or "could not be read")
                else:
                    skip(rel, "a link; ZIP can't store it safely" if stat.S_ISLNK(st.st_mode) else "a device or pipe")
    else:
        import tarfile

        class Watch:
            def __init__(self, f, rel):
                self.f, self.rel = f, rel

            def read(self, n):
                d = self.f.read(n)
                tick(len(d), self.rel)
                return d
        with tarfile.open(tmp, "w:gz", compresslevel=1, format=tarfile.PAX_FORMAT) as t:
            for full, rel, st in files:
                if not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode) or stat.S_ISLNK(st.st_mode)):
                    skip(rel, "a device or pipe")
                    continue
                try:
                    f = fs.open_regular(full) if stat.S_ISREG(st.st_mode) else None
                except (PermissionError, FileNotFoundError) as e:
                    skip(rel, e.strerror or "could not be read")
                    continue
                try:
                    info = t.gettarinfo(full, rel, f)
                    info.uname = info.gname = ""
                    info.uid = info.gid = 0
                    if f:
                        info.type, info.linkname = tarfile.REGTYPE, ""       # a second hard link is stored as a full copy
                        info.size = os.fstat(f.fileno()).st_size
                        t.addfile(info, Watch(f, rel))
                        count += 1
                    else:
                        t.addfile(info)
                finally:
                    if f:
                        f.close()
    return {"files": count, "skipped": skipped, "nskipped": nskip}


@route("POST", "/api/files/compress")
def compress_route(req):
    """Make an archive in `folder`, or with download=true a temporary one to fetch from /api/files/result."""
    paths = own_paths(req)
    kind = req.json.get("format") or "zip"
    if kind not in ("zip", "tar.gz"):
        raise ApiError(400, "bad_value", "Choose ZIP or TAR.GZ.")
    name = str(req.json.get("name") or (os.path.basename(paths[0]) if len(paths) == 1 else "Archive"))
    name = fs.check_name(name if name.lower().endswith("." + kind) else name + "." + kind)
    if req.json.get("download") is True:
        def work(job):
            tmp = begin_part(config.RUN)
            try:
                out = compress(job, paths, "zip", tmp)
            except BaseException:
                end_part(tmp)
                raise
            job.cleanup = lambda: end_part(tmp)
            job.file = tmp
            return dict(out, size=os.path.getsize(tmp), name=name)
        kind = "zip"
        return start_job("download", "Preparing %s" % name, work)
    folder = fs.resolve(req.json.get("folder") or os.path.dirname(paths[0]))
    if not os.path.isdir(folder):
        raise ApiError(400, "not_dir", "That is not a folder.")

    def work2(job):
        tmp = begin_part(folder)
        try:
            out = compress(job, paths, kind, tmp)
            job.tick()
            os.chmod(tmp, 0o644)
            dst = place(tmp, folder, name)
            return dict(out, path=dst, size=os.path.getsize(dst))
        finally:
            end_part(tmp)
    return start_job("compress", "Creating %s" % name, work2)


@route("GET", "/api/files/result")
def job_result(req):
    job = get_job(req.q("id"))
    if job.state != "done" or not getattr(job, "file", None) or not os.path.exists(job.file):
        raise ApiError(404, "not_found", "That download has expired. Start it again.")
    f = open(job.file, "rb")       # kept until the job is forgotten, so an interrupted download can be repeated
    return Stream(f, os.fstat(f.fileno()).st_size, "application/zip",
                  {"Content-Disposition": "attachment; filename*=UTF-8''%s" % quote(fs.clean(job.result["name"]))})


# -- several files at once -------------------------------------------------
def recover_renames():
    """After a crash: things still under a temporary name get their old name back."""
    back = 0
    for n in os.listdir(config.RUN) if os.path.isdir(config.RUN) else []:
        if not (n.startswith("rename-") and n.endswith(".json")):
            continue
        for tmp, old in config.read_json("run/" + n, []):
            if os.path.lexists(tmp):
                to = old if not os.path.lexists(old) else os.path.join(os.path.dirname(old), fs.free_name(os.path.dirname(old), os.path.basename(old)))
                try:
                    os.rename(tmp, to)
                    back += 1
                except OSError:
                    pass
        os.unlink(os.path.join(config.RUN, n))
    return back


@route("POST", "/api/files/rename")
def batch_rename(req):
    """Rename many things, each within its own folder: all of them or none. dry=true only checks.

    Names may swap places, so everything first moves to a temporary name.
    """
    raw = req.arg("items", list)
    if not 0 < len(raw) <= 2000:
        raise ApiError(400, "bad_value", "Choose between 1 and 2,000 items.")
    pairs, problems, seen = [], [], set()
    for it in raw:
        if not isinstance(it, dict):
            raise ApiError(400, "bad_value", "Each item needs “from” and “name”.")
        src, name = fs.target(it.get("from")), it.get("name")
        why = None
        try:
            fs.check_name(name if isinstance(name, str) else "")
            dst = os.path.join(os.path.dirname(src), name)
        except ApiError as e:
            why, dst = e.message, None
        if not os.path.lexists(src):
            why = "It no longer exists."
        elif any(fs.inside(r, src) for r in config.roots()) or fs.inside(config.DATA, src):
            why = "This folder can't be renamed."
        elif dst in seen:
            why = "Two items would get this name."
        if why:
            problems.append({"from": src, "why": why})
        else:
            seen.add(dst)
        pairs.append((src, dst))
    if len({s for s, _ in pairs}) != len(pairs):
        raise ApiError(400, "bad_value", "The same item is listed twice.")
    moving = {s for s, _ in pairs}
    for s, d in pairs:
        if d and d != s and d not in moving and os.path.lexists(d) and not fs.same_file(s, d):
            problems.append({"from": s, "why": "“%s” already exists there." % os.path.basename(d)})
    if req.json.get("dry"):
        return {"problems": problems}
    if problems:
        raise ApiError(409, "conflict", "Nothing was renamed. %s: %s" % (os.path.basename(problems[0]["from"]), problems[0]["why"]), problems=problems)
    todo, done = [(s, os.path.join(os.path.dirname(s), ".pocket-ren-" + secrets.token_hex(6)), d) for s, d in pairs if s != d], []
    journal = os.path.join(config.RUN, "rename-%s.json" % secrets.token_hex(6))
    config.write_private(journal, json.dumps([[t, s] for s, t, d in todo]))      # a power cut must not lose the names
    try:
        for s, t, d in todo:
            os.rename(s, t)
            done.append((t, s))
        for s, t, d in todo:
            if os.path.lexists(d):
                raise fs.exists_error(d)
            os.rename(t, d)
            done.append((d, s))
    except BaseException:
        for now, back in reversed(done):      # undo in reverse, so names are free again when needed
            try:
                if os.path.lexists(now) and not os.path.lexists(back):
                    os.rename(now, back)
            except OSError:
                pass
        raise
    finally:
        os.unlink(journal)
    return {"renamed": len(todo), "items": [{"from": s, "to": d} for s, d in pairs]}


# -- what takes up space ---------------------------------------------------
def usage(job, path):
    end = time.monotonic() + 300
    sizes, counts, kinds, big, seen, files, why = {}, {}, {}, [], set(), 0, None
    order = []
    for p, rel, st in tree(path, job):
        if stat.S_ISDIR(st.st_mode):
            sizes[p], counts[p] = 0, 0
            order.append(p)
            if len(order) % 20 == 0:
                job.note = fs.clean(rel)
        else:
            files += 1
            if st.st_nlink > 1:        # one file with several names takes its space once
                if (st.st_dev, st.st_ino) in seen:
                    continue
                seen.add((st.st_dev, st.st_ino))
            d = os.path.dirname(p)
            sizes[d] = sizes.get(d, 0) + st.st_size
            counts[d] = counts.get(d, 0) + 1
            ext = os.path.splitext(p)[1].lower().lstrip(".")[:12] or "none"
            k = kinds.setdefault(ext, [0, 0])
            k[0] += st.st_size
            k[1] += 1
            item = (st.st_size, p, st.st_mtime)
            heapq.heappush(big, item) if len(big) < 60 else heapq.heappushpop(big, item)
        job.done = files
        if files + len(order) > 400000:
            why = "limit"
            break
        if time.monotonic() > end:
            why = "time"
            break
    kids = {}
    for d in reversed(order):          # children always come after their parent
        if d != path:
            up = os.path.dirname(d)
            sizes[up] += sizes[d]
            counts[up] += counts[d]
            kids.setdefault(up, []).append(d)

    def node(d, depth):
        sub = sorted(kids.get(d, []), key=lambda k: -sizes[k])
        out = {"path": d, "name": fs.clean(os.path.basename(d)), "size": sizes[d], "files": counts[d], "more": len(sub)}
        if depth and sub:
            out["items"] = [node(k, depth - 1) for k in sub[:15] if sizes[k]]
        return out
    return {"tree": node(path, 4), "files": files, "partial": why,
            "largest": [{"path": p, "size": s, "mtime": m} for s, p, m in sorted(big, reverse=True)],
            "types": [{"ext": k, "size": v[0], "files": v[1]} for k, v in sorted(kinds.items(), key=lambda kv: -kv[1][0])[:25]]}


@route("POST", "/api/files/usage")
def usage_route(req):
    path = fs.resolve(req.arg("path"))
    if not os.path.isdir(path):
        raise ApiError(400, "not_dir", "Choose a folder.")
    return start_job("usage", "Measuring %s" % (fs.clean(os.path.basename(path)) if path != config.HOME else "Home"), lambda job: usage(job, path))


# -- duplicates ------------------------------------------------------------
def digest(path, part=None, tick=None):
    """SHA-256 of a file, or of its first and last `part` bytes."""
    import hashlib
    sha = hashlib.sha256()
    with fs.open_regular(path) as f:
        if part:
            sha.update(f.read(part))
            size = os.fstat(f.fileno()).st_size
            if size > part:
                f.seek(max(part, size - part))
                sha.update(f.read(part))
        else:
            while True:
                chunk = f.read(CHUNK)
                if not chunk:
                    break
                sha.update(chunk)
                if tick:
                    tick(len(chunk))
    return sha.hexdigest()


def duplicates(job, path, smallest):
    end, why, by_size, seen, n = time.monotonic() + 600, None, {}, set(), 0
    job.note = "Listing files"
    for p, rel, st in tree(path, job, skip=fs.SKIP_DIRS):
        if not stat.S_ISREG(st.st_mode) or st.st_size < smallest:       # links are not copies
            continue
        if st.st_nlink > 1:
            if (st.st_dev, st.st_ino) in seen:       # another name for a file already listed: no space to win
                continue
            seen.add((st.st_dev, st.st_ino))
        by_size.setdefault(st.st_size, []).append(p)
        n += 1
        if n >= 200000 or time.monotonic() > end:
            why = "limit" if n >= 200000 else "time"
            break
    groups, unread = [], 0
    sizes = sorted((s for s, ps in by_size.items() if len(ps) > 1), reverse=True)      # the biggest wins first
    job.total = sum(s * len(by_size[s]) for s in sizes)
    for size in sizes:
        first = {}
        for p in by_size[size]:
            job.tick(note=fs.clean(os.path.basename(p)))
            try:
                first.setdefault(digest(p, 16384), []).append(p)
            except (OSError, ApiError):
                unread += 1
        full = {}
        for ps in first.values():
            if len(ps) < 2:
                continue
            for p in ps:
                try:
                    full.setdefault(digest(p, tick=lambda k: job.tick()), []).append(p)
                except (OSError, ApiError):
                    unread += 1
        for sha, ps in full.items():
            if len(ps) > 1:
                rows = []
                for p in ps:
                    try:
                        rows.append({"path": p, "mtime": os.lstat(p).st_mtime})
                    except OSError:
                        pass
                groups.append({"sha256": sha, "size": size, "files": sorted(rows, key=lambda r: r["mtime"])})
        job.done += size * len(by_size[size])
        if time.monotonic() > end or len(groups) >= 1000:
            why = "time" if len(groups) < 1000 else "limit"
            break
    groups.sort(key=lambda g: -g["size"] * (len(g["files"]) - 1))
    return {"groups": groups, "partial": why, "scanned": n, "unread": unread, "wasted": sum(g["size"] * (len(g["files"]) - 1) for g in groups)}


@route("POST", "/api/files/duplicates")
def duplicates_route(req):
    path = fs.resolve(req.arg("path"))
    if not os.path.isdir(path):
        raise ApiError(400, "not_dir", "Choose a folder.")
    smallest = max(1, req.arg("min", int, 1024, False))
    return start_job("duplicates", "Looking for duplicates", lambda job: duplicates(job, path, smallest))


@route("POST", "/api/files/trash-duplicates")
def trash_duplicates(req):
    """Move chosen copies to the trash. For every group, a kept copy is read again first and must still be identical."""
    groups = req.arg("groups", list)
    if not groups or len(groups) > 1000 or not all(isinstance(g, dict) and isinstance(g.get("remove"), list) and isinstance(g.get("keep"), list) for g in groups):
        raise ApiError(400, "bad_value", "Choose which copies to remove.")
    work = []
    for g in groups:
        keep, remove = ([fs.target(p) for p in g[k]] for k in ("keep", "remove"))
        keep = [k for k in keep if k not in remove]
        if remove and not keep:
            raise ApiError(400, "keep_one", "At least one copy of “%s” has to stay." % os.path.basename(remove[0]))
        if remove:
            work.append((str(g.get("sha256")), keep, remove))

    def run(job):
        job.total = sum(len(r) for _, _, r in work)
        moved, refused = [], []
        for sha, keep, remove in work:
            safe = None
            for k in keep:
                try:
                    if stat.S_ISREG(os.lstat(k).st_mode) and digest(k, tick=lambda n: job.tick()) == sha:
                        safe = os.lstat(k)
                        break
                except (OSError, ApiError):
                    continue
            for p in remove:
                try:
                    st = os.lstat(p)
                    if not safe:
                        refused.append({"path": p, "why": "The copy to keep has changed or is gone."})
                    elif stat.S_ISREG(st.st_mode) and digest(p, tick=lambda n: job.tick()) == sha:
                        moved.append({"path": p, "id": fs.trash(p)["id"]})
                    else:
                        refused.append({"path": p, "why": "It changed since the search."})
                except (OSError, ApiError) as e:
                    refused.append({"path": p, "why": getattr(e, "message", None) or e.strerror or "It could not be moved."})
                job.tick(1)
        return {"moved": moved, "refused": refused}
    return start_job("trash", "Moving copies to the trash", run)
