"""Media Library, Music Workspace and Game Workspace.

Music projects and game design files are plain files, read and written through fs.py.
What lives here is only what the browser cannot do: bounded folder scans, reading
metadata out of media files, the thumbnail cache, and byte-exact edits of settings files.
"""
import base64
import binascii
import hashlib
import json
import os
import re
import stat
import struct
import threading
import time
import zlib

from urllib.parse import unquote

from . import config, db, fs
from .web import ApiError, route

THUMBS = os.path.join(config.DATA, "thumbs")
THUMB_MAX, THUMB_TOTAL, THUMB_SIDE = 200 * 1024, 60 * 1024 * 1024, 640
MAX_FILES = 30000
IMAGE = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp", "bmp": "image/bmp",
         "svg": "image/svg+xml", "avif": "image/avif", "heic": "image/heic", "heif": "image/heif"}
AUDIO = {"mp3": "audio/mpeg", "wav": "audio/wav", "m4a": "audio/mp4", "aac": "audio/aac", "ogg": "audio/ogg", "oga": "audio/ogg", "opus": "audio/ogg",
         "flac": "audio/flac", "aif": "audio/aiff", "aiff": "audio/aiff"}
VIDEO = {"mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/quicktime", "webm": "video/webm"}
TYPES = dict(IMAGE, **dict(AUDIO, **VIDEO))
SKIP = fs.SKIP_DIRS | {".godot", ".import", "design"}


def ext(name):
    return os.path.splitext(name)[1][1:].lower()


def kind_of(name):
    e = ext(name)
    return "image" if e in IMAGE else "audio" if e in AUDIO else "video" if e in VIDEO else None


@db.migration("creative-1")
def tables(c):
    c.execute("CREATE TABLE pos_media (path TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, size INTEGER NOT NULL,"
              " mtime_ns INTEGER NOT NULL, meta TEXT, seen INTEGER NOT NULL)")
    c.execute("CREATE TABLE pos_media_fav (path TEXT PRIMARY KEY, at REAL NOT NULL)")
    c.execute("CREATE TABLE pos_media_albums (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, created_at REAL NOT NULL)")
    c.execute("CREATE TABLE pos_media_items (album INTEGER NOT NULL, path TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY(album, path))")


# -- long scans, in short requests ----------------------------------------
_jobs, _jobs_lock = {}, threading.Lock()


def run_job(name, jid, make, seconds=2.5):
    """Work through a generator a few seconds at a time, so no request takes long in iSH.

    Call with jid None to start, then with the returned id until "done". One job of each name is kept.
    """
    with _jobs_lock:
        job = _jobs.get(name)
        if not jid:
            job = _jobs[name] = {"id": os.urandom(6).hex(), "gen": make(), "lock": threading.Lock(), "count": 0}
        elif not job or job["id"] != jid:
            raise ApiError(409, "restarted", "Another scan replaced this one. Start it again.")
    with job["lock"]:
        end = time.monotonic() + seconds
        try:
            while time.monotonic() < end:
                job["count"] = next(job["gen"])
        except StopIteration as e:
            with _jobs_lock:
                if _jobs.get(name) is job:
                    del _jobs[name]
            if e.value is None:     # an earlier request for this job failed part way
                raise ApiError(409, "restarted", "The scan stopped. Start it again.")
            return dict(e.value, done=True)
    return {"done": False, "job": job["id"], "count": job["count"]}


def walk(roots, skip=SKIP):
    """(folder, entry) for every regular file. Links are not followed."""
    stack = list(reversed(roots))
    while stack:
        folder = stack.pop()
        try:
            with os.scandir(folder) as it:
                items = sorted(it, key=lambda e: e.name)
        except OSError:
            continue
        subs = []
        for e in items:
            try:
                if e.is_symlink():
                    continue
                if e.is_dir():
                    if e.name not in skip and not e.name.startswith(".") and not fs.inside(e.path, config.DATA):
                        subs.append(e.path)
                elif e.is_file() and not e.name.startswith("."):
                    yield folder, e
            except OSError:
                continue
        yield folder, None      # lets the caller check the clock in empty folders
        stack.extend(reversed(subs))


# -- media: index ---------------------------------------------------------
def default_folders():
    out = [os.path.join(config.HOME, n) for n in ("Pictures", "Music", "Documents")]
    with db.connect() as c:
        return out + [r["path"] for r in c.execute("SELECT path FROM pos_projects ORDER BY opened_at DESC LIMIT 100")]


def media_folders():
    """The chosen folders that exist, without folders already covered by another."""
    chosen = config.read_json("media.json", {})
    chosen = chosen.get("folders") if isinstance(chosen, dict) else None
    raw = chosen if isinstance(chosen, list) else default_folders()
    good, missing = [], []
    for p in raw:
        try:
            real = fs.resolve(p)
        except ApiError:
            continue
        (good if os.path.isdir(real) else missing).append(real)
    good = [p for i, p in enumerate(good) if p not in good[:i] and not any(q != p and fs.inside(p, q) for q in good)]
    return good, missing, chosen is None


@route("GET", "/api/media/info")
def media_info(req):
    good, missing, default = media_folders()
    with db.connect() as c:
        counts = {r[0]: r[1] for r in c.execute("SELECT kind, COUNT(*) FROM pos_media GROUP BY kind")}
        albums = [dict(r) for r in c.execute(
            "SELECT a.id, a.name, COUNT(m.path) AS n, COUNT(i.path) - COUNT(m.path) AS missing FROM pos_media_albums a"
            " LEFT JOIN pos_media_items i ON i.album=a.id LEFT JOIN pos_media m ON m.path=i.path GROUP BY a.id ORDER BY a.name COLLATE NOCASE")]
        favs = c.execute("SELECT COUNT(*) FROM pos_media_fav f JOIN pos_media m ON m.path=f.path").fetchone()[0]
    last = config.read_json("media.json", {})
    return {"folders": good, "missing": missing, "default": default, "counts": counts, "albums": albums, "favs": favs, "home": config.HOME,
            "scanned": last.get("scanned") if isinstance(last, dict) else None, "partial": bool(isinstance(last, dict) and last.get("partial"))}


def save_media(**vals):
    cur = config.read_json("media.json", {})
    config.write_json("media.json", dict(cur if isinstance(cur, dict) else {}, **vals))


@route("POST", "/api/media/folders")
def set_folders(req):
    """folders: a list of paths, or null to go back to the defaults."""
    want = req.json.get("folders")
    if want is not None:
        if not isinstance(want, list) or len(want) > 60:
            raise ApiError(400, "bad_value", "Send a list of up to 60 folders.")
        want = [fs.resolve(p) for p in want]
        for p in want:
            if not os.path.isdir(p):
                raise ApiError(400, "not_dir", "“%s” is not a folder." % os.path.basename(p))
    save_media(folders=want)
    return media_info(req)


def scan_media():
    sid = time.time_ns() // 1000
    roots, missing, _ = media_folders()
    n, rows, full = 0, [], True

    def flush():
        with db.connect() as c:
            c.executemany(
                "INSERT INTO pos_media(path,name,kind,size,mtime_ns,seen) VALUES(?,?,?,?,?,?) ON CONFLICT(path) DO UPDATE SET"
                " meta=CASE WHEN mtime_ns=excluded.mtime_ns AND size=excluded.size THEN meta END,"
                " size=excluded.size, mtime_ns=excluded.mtime_ns, seen=excluded.seen", rows)
        del rows[:]
    looked = 0
    for folder, e in walk(roots):
        looked += 1
        if looked > MAX_FILES * 3 or n >= MAX_FILES:
            full = False
            break
        kind = e and kind_of(e.name)
        if kind:
            st = e.stat(follow_symlinks=False)
            try:
                e.path.encode("utf-8")
            except UnicodeEncodeError:
                continue        # not a valid name; it cannot be sent to the browser and back
            rows.append((e.path, e.name, kind, st.st_size, st.st_mtime_ns, sid))
            n += 1
        if len(rows) >= 200 or (rows and looked % 500 == 0):
            flush()
        yield n
    flush()
    if full:
        with db.connect() as c:
            c.execute("DELETE FROM pos_media WHERE seen<>?", (sid,))
    save_media(scanned=time.time(), partial=not full)
    return {"count": n, "partial": not full, "limit": MAX_FILES, "missing": missing}


@route("POST", "/api/media/scan")
def media_scan(req):
    return run_job("media", req.json.get("job"), scan_media)


SORTS = {"new": "m.mtime_ns DESC", "old": "m.mtime_ns", "name": "m.name COLLATE NOCASE", "size": "m.size DESC"}


@route("GET", "/api/media/list")
def media_list(req):
    where, args, join = [], [], ""
    if req.q("kind") in ("image", "audio", "video"):
        where.append("m.kind=?")
        args.append(req.q("kind"))
    if req.q("fav") == "1":
        where.append("f.path IS NOT NULL")
    if (req.q("album") or "").isdigit():
        join = " JOIN pos_media_items i ON i.path=m.path AND i.album=%d" % int(req.q("album"))
    if req.q("folder"):
        where.append("substr(m.path,1,?)=?")
        pre = fs.resolve(req.q("folder")).rstrip("/") + "/"
        args += [len(pre), pre]
    for word in (req.q("q") or "").split()[:6]:
        where.append("m.path LIKE ? ESCAPE '\\'")
        args.append("%" + re.sub(r"([%_\\])", r"\\\1", word) + "%")
    base = " FROM pos_media m LEFT JOIN pos_media_fav f ON f.path=m.path" + join + (" WHERE " + " AND ".join(where) if where else "")
    num = lambda n, d, top: min(int(req.q(n)), top) if (req.q(n) or "").isdigit() else d     # noqa: E731
    with db.connect() as c:
        total = c.execute("SELECT COUNT(*)" + base, args).fetchone()[0]
        rows = c.execute("SELECT m.*, f.path IS NOT NULL AS fav" + base + " ORDER BY %s, m.path LIMIT ? OFFSET ?" % SORTS.get(req.q("sort"), SORTS["new"]),
                         args + [num("limit", 120, 500), num("offset", 0, MAX_FILES)]).fetchall()
    return {"total": total, "items": [{"path": r["path"], "name": r["name"], "kind": r["kind"], "size": r["size"], "mtime": r["mtime_ns"] / 1e9,
                                       "fav": bool(r["fav"]), "meta": json.loads(r["meta"]) if r["meta"] else None,
                                       "thumb": thumb_file(r["path"], r["mtime_ns"], r["size"], True)} for r in rows]}


def media_path(raw):
    path = fs.resolve(raw)
    if not kind_of(path):
        raise ApiError(415, "not_media", "That is not an image, audio or video file this app knows.")
    if not os.path.isfile(path):
        raise ApiError(404, "not_found", "“%s” no longer exists." % os.path.basename(path))
    return path


@route("GET", "/api/media/file")
def media_file(req):
    """Like /api/fs/raw, with the types that Safari needs to play .m4a, .flac and .heic files."""
    path = media_path(req.q("path"))
    s = fs.raw(req)
    if req.q("dl") != "1":
        s.ctype = TYPES[ext(path)]
        s.headers["Content-Disposition"] = s.headers["Content-Disposition"].replace("attachment;", "inline;", 1)
    return s


@route("GET", "/api/media/meta")
def media_meta(req):
    path = media_path(req.q("path"))
    st = os.stat(path)
    meta = probe(path)
    with db.connect() as c:
        c.execute("UPDATE pos_media SET meta=? WHERE path=? AND mtime_ns=? AND size=?", (json.dumps(meta), path, st.st_mtime_ns, st.st_size))
    return {"path": path, "name": os.path.basename(path), "size": st.st_size, "mtime": st.st_mtime, "etag": fs.etag(st), "meta": meta}


# -- media: organise ------------------------------------------------------
def paths_arg(req):
    ps = req.arg("paths", list)
    if not ps or len(ps) > 1000 or not all(isinstance(p, str) for p in ps):
        raise ApiError(400, "bad_value", "Choose between 1 and 1000 files.")
    return [fs.resolve(p, follow=False) for p in ps]


@route("POST", "/api/media/fav")
def media_fav(req):
    ps = paths_arg(req)
    with db.connect() as c:
        if req.json.get("on"):
            c.executemany("INSERT OR IGNORE INTO pos_media_fav VALUES(?,?)", [(p, time.time()) for p in ps])
        else:
            c.executemany("DELETE FROM pos_media_fav WHERE path=?", [(p,) for p in ps])


@route("POST", "/api/media/album")
def media_album(req):
    """op: create, rename, delete, add, remove, tidy. Albums are lists of paths; files never move."""
    op = req.arg("op")
    with db.connect() as c:
        if op in ("create", "rename"):
            name = " ".join(req.arg("name").split())[:80]
            if not name:
                raise ApiError(400, "missing", "Give the album a name.")
            if c.execute("SELECT 1 FROM pos_media_albums WHERE name=? AND id<>?", (name, req.json.get("id") or 0)).fetchone():
                raise ApiError(409, "exists", "There is already an album called “%s”." % name)
            if op == "create":
                return {"id": c.execute("INSERT INTO pos_media_albums(name,created_at) VALUES(?,?)", (name, time.time())).lastrowid, "name": name}
            c.execute("UPDATE pos_media_albums SET name=? WHERE id=?", (name, req.arg("id", int)))
            return None
        aid = req.arg("id", int)
        if not c.execute("SELECT 1 FROM pos_media_albums WHERE id=?", (aid,)).fetchone():
            raise ApiError(404, "not_found", "That album no longer exists.")
        if op == "delete":
            c.execute("DELETE FROM pos_media_items WHERE album=?", (aid,))
            c.execute("DELETE FROM pos_media_albums WHERE id=?", (aid,))
        elif op == "tidy":
            c.execute("DELETE FROM pos_media_items WHERE album=? AND path NOT IN (SELECT path FROM pos_media)", (aid,))
        elif op == "add":
            c.executemany("INSERT OR IGNORE INTO pos_media_items VALUES(?,?,?)", [(aid, p, time.time()) for p in paths_arg(req)])
        elif op == "remove":
            c.executemany("DELETE FROM pos_media_items WHERE album=? AND path=?", [(aid, p) for p in paths_arg(req)])
        else:
            raise ApiError(400, "bad_value", "Unknown album action.")


def index_one(c, path):
    st = os.stat(path)
    c.execute("INSERT OR REPLACE INTO pos_media(path,name,kind,size,mtime_ns,seen) VALUES(?,?,?,?,?,0)",
              (path, os.path.basename(path), kind_of(path), st.st_size, st.st_mtime_ns))


@route("POST", "/api/media/move")
def media_move(req):
    """Rename or move one file. Its favourite mark and albums follow."""
    src = fs.target(req.arg("from"))
    if not kind_of(req.arg("to")):
        raise ApiError(400, "bad_name", "Keep the file ending, such as .%s, so the file still opens." % (ext(src) or "jpg"))
    r = fs.move(req)
    with db.connect() as c:
        for t in ("pos_media", "pos_media_fav", "pos_media_items"):
            c.execute("UPDATE OR REPLACE %s SET path=? WHERE path=?" % t, (r["path"], src))
        c.execute("UPDATE pos_media SET name=? WHERE path=?", (r["name"], r["path"]))
    return r


@route("POST", "/api/media/trash")
def media_trash(req):
    r = fs.to_trash(req)
    with db.connect() as c:     # favourites and albums keep the path, so restoring the file restores them
        c.execute("DELETE FROM pos_media WHERE path=?", (r["path"],))
    return r


@route("POST", "/api/media/added")
def media_added(req):
    """Index files that were just created or restored, without a full scan."""
    with db.connect() as c:
        for p in paths_arg(req):
            if kind_of(p) and os.path.isfile(p) and not os.path.islink(p):
                index_one(c, p)


@route("POST", "/api/media/replace")
def media_replace(req):
    """Swap an edited copy in for the original, which goes to the trash first."""
    path, new = media_path(req.arg("path")), media_path(req.arg("with"))
    if path == new or os.path.dirname(path) != os.path.dirname(new):
        raise ApiError(400, "bad_value", "The edited copy must be a different file in the same folder.")
    final = fs.target(os.path.splitext(path)[0] + os.path.splitext(new)[1])
    with fs._write_lock:
        if fs.etag(os.stat(path)) != req.arg("etag"):
            raise ApiError(409, "changed", "The original changed on disk after you opened it. Your edit is saved as “%s”." % os.path.basename(new))
        if final != path and os.path.lexists(final):
            raise fs.exists_error(final)
        t = fs.to_trash(req)
        os.rename(new, final)
    with db.connect() as c:
        c.execute("DELETE FROM pos_media WHERE path IN (?,?)", (path, new))
        for tb in ("pos_media_fav", "pos_media_items"):
            c.execute("UPDATE OR REPLACE %s SET path=? WHERE path=?" % tb, (final, path))
        index_one(c, final)
    return {"path": final, "trash": t["id"]}


# -- media: thumbnails ----------------------------------------------------
def thumb_file(path, mtime_ns, size, check=False):
    name = os.path.join(THUMBS, hashlib.sha1(("%s\0%d\0%d" % (path, mtime_ns, size)).encode("utf-8", "surrogateescape")).hexdigest())
    return os.path.exists(name) if check else name


def picture_size(b):
    """(type, width, height) if the bytes are a complete JPEG, PNG or WebP, else None."""
    try:
        if b[:8] == b"\x89PNG\r\n\x1a\n":
            i, dims = 8, None
            while i + 12 <= len(b):
                n, tag = struct.unpack(">I4s", b[i:i + 8])
                body = b[i + 8:i + 8 + n]
                if len(body) != n or struct.unpack(">I", b[i + 8 + n:i + 12 + n])[0] != binascii.crc32(tag + body) & 0xffffffff:
                    return None
                if dims is None:
                    if tag != b"IHDR":
                        return None
                    dims = struct.unpack(">II", body[:8])
                i += 12 + n
                if tag == b"IEND":
                    return ("image/png",) + dims if i == len(b) else None
            return None
        if b[:2] == b"\xff\xd8":
            i, dims = 2, None
            while i + 4 <= len(b):
                if b[i] != 0xff:
                    return None
                m, n = b[i + 1], struct.unpack(">H", b[i + 2:i + 4])[0]
                if 0xc0 <= m <= 0xcf and m not in (0xc4, 0xc8, 0xcc):
                    dims = struct.unpack(">HH", b[i + 5:i + 9])[::-1]
                if m == 0xda:
                    return ("image/jpeg",) + dims if dims and b.rstrip(b"\0")[-2:] == b"\xff\xd9" else None
                i += 2 + n
            return None
        if b[:4] == b"RIFF" and b[8:12] == b"WEBP" and struct.unpack("<I", b[4:8])[0] + 8 in (len(b), len(b) + 1):
            d = webp_size(b)
            return ("image/webp",) + d if d else None
    except (struct.error, IndexError):
        pass
    return None


def webp_size(b):
    tag, d = b[12:16], b[20:]
    if tag == b"VP8 " and d[3:6] == b"\x9d\x01\x2a":
        w, h = struct.unpack("<HH", d[6:10])
        return w & 0x3fff, h & 0x3fff
    if tag == b"VP8L" and d[:1] == b"\x2f":
        v = struct.unpack("<I", d[1:5])[0]
        return (v & 0x3fff) + 1, (v >> 14 & 0x3fff) + 1
    if tag == b"VP8X":
        return 1 + int.from_bytes(d[4:7], "little"), 1 + int.from_bytes(d[7:10], "little")
    return None


@route("GET", "/api/media/thumb")
def get_thumb(req):
    from .web import Stream
    path = media_path(req.q("path"))
    st = os.stat(path)
    try:
        f = open(thumb_file(path, st.st_mtime_ns, st.st_size), "rb")
    except FileNotFoundError:
        raise ApiError(404, "no_thumb", "There is no preview for this file yet.")
    head = f.read(12)
    f.seek(0)
    ctype = "image/png" if head[:4] == b"\x89PNG" else "image/webp" if head[:4] == b"RIFF" else "image/jpeg"
    return Stream(f, os.fstat(f.fileno()).st_size, ctype, {"Content-Security-Policy": "sandbox; default-src 'none'"})


_puts = [0]


@route("POST", "/api/media/thumb")
def put_thumb(req):
    path = media_path(req.arg("path"))
    try:
        data = base64.b64decode(req.arg("data"), validate=True)
    except (ValueError, binascii.Error):
        raise ApiError(400, "bad_image", "The preview is damaged.")
    if len(data) > THUMB_MAX:
        raise ApiError(413, "too_large", "Previews are limited to 200 KB.")
    pic = picture_size(data)
    if not pic or not (0 < pic[1] <= THUMB_SIDE and 0 < pic[2] <= THUMB_SIDE):
        raise ApiError(400, "bad_image", "A preview must be a JPEG, PNG or WebP picture of at most %d pixels a side." % THUMB_SIDE)
    st = os.stat(path)
    os.makedirs(THUMBS, mode=0o700, exist_ok=True)
    fs.atomic_write(thumb_file(path, st.st_mtime_ns, st.st_size), data, 0o600)
    _puts[0] += 1
    if _puts[0] % 50 == 1:
        prune_thumbs()
    return {"size": len(data)}


def prune_thumbs(limit=None):
    limit = THUMB_TOTAL if limit is None else limit
    files = []
    for e in os.scandir(THUMBS):
        try:
            st = e.stat()
            files.append((st.st_mtime, st.st_size, e.path))
        except OSError:
            pass
    total = sum(f[1] for f in files)
    if total <= limit:
        return total
    for _, size, p in sorted(files):
        os.unlink(p)
        total -= size
        if total <= limit * 0.8:
            break
    return total


@route("POST", "/api/media/thumbs/clear")
def clear_thumbs(req):
    before = 0
    if os.path.isdir(THUMBS):
        before = sum(e.stat().st_size for e in os.scandir(THUMBS))
        prune_thumbs(-1)
    return {"freed": before}


# -- media: metadata ------------------------------------------------------
# Files come from anywhere, so every read is bounded and any surprise just means "unknown".
def probe(path):
    kind, e, out = kind_of(path), ext(path), {}
    try:
        with open(path, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            fn = {"jpg": jpeg, "jpeg": jpeg, "png": png, "gif": gif, "webp": webp, "bmp": bmp, "heic": heif, "heif": heif, "avif": heif, "svg": None,
                  "mp3": mp3, "wav": wav, "flac": flac, "ogg": ogg, "oga": ogg, "opus": ogg, "aif": aiff, "aiff": aiff,
                  "m4a": mp4, "mp4": mp4, "m4v": mp4, "mov": mp4}.get(e)
            if fn:
                fn(f, size, out)
    except (struct.error, IndexError, ValueError, OverflowError, ZeroDivisionError, OSError, MemoryError):
        out["damaged"] = True
    if kind == "image" and e in ("heic", "heif", "avif") and "gps" not in out:
        out["gps"] = None       # not found is not the same as not there in these formats
    if out.get("dur") is not None and not 0 <= out["dur"] < 10 ** 7:
        del out["dur"]
    return out


EXIF_TAGS = {0x10f: "make", 0x110: "model", 0x131: "software", 0x9003: "taken", 0x829a: "exposure", 0x829d: "fnumber", 0x8827: "iso", 0x920a: "focal",
             0x112: "orientation", 0x13b: "artist", 0x8298: "copyright", 0xa434: "lens", 0x10e: "caption"}


def tiff(b, out):
    en = {b"II": "<", b"MM": ">"}.get(b[:2])
    if not en or struct.unpack(en + "H", b[2:4])[0] != 42:
        return
    width = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}

    def ifd(off):
        got = {}
        n = struct.unpack(en + "H", b[off:off + 2])[0]
        for i in range(min(n, 300)):
            tag, typ, cnt, raw = struct.unpack(en + "HHI4s", b[off + 2 + i * 12:off + 14 + i * 12])
            total = width.get(typ, 0) * cnt
            if not total or total > 65536:
                continue
            data = raw[:total] if total <= 4 else b[struct.unpack(en + "I", raw)[0]:][:total]
            if len(data) < total:
                continue
            if typ == 2:
                got[tag] = data.split(b"\0")[0].decode("utf-8", "replace").strip()[:300]
            elif typ in (3, 4, 9):
                v = struct.unpack(en + "%d%s" % (cnt, {3: "H", 4: "I", 9: "i"}[typ]), data)
                got[tag] = v[0] if cnt == 1 else list(v[:16])
            elif typ in (5, 10):
                v = struct.unpack(en + "%d%s" % (cnt * 2, "I" if typ == 5 else "i"), data)
                v = [v[i] / v[i + 1] if v[i + 1] else 0 for i in range(0, len(v), 2)]
                got[tag] = v[0] if cnt == 1 else v[:16]
        return got
    top = ifd(struct.unpack(en + "I", b[4:8])[0])
    ex = ifd(top[0x8769]) if isinstance(top.get(0x8769), int) else {}
    exif = {name: v for tag, name in EXIF_TAGS.items() for v in [ex.get(tag, top.get(tag))] if isinstance(v, (str, int, float)) and v != ""}
    if exif:
        out["exif"] = exif
    out.setdefault("gps", False)       # another block may have found one already
    if isinstance(top.get(0x8825), int):
        g = ifd(top[0x8825])
        lat, lon = g.get(2), g.get(4)
        if isinstance(lat, list) and isinstance(lon, list) and len(lat) >= 3 and len(lon) >= 3:
            deg = lambda v, ref, neg: round((v[0] + v[1] / 60 + v[2] / 3600) * (-1 if ref == neg else 1), 6)     # noqa: E731
            out["gps"] = [deg(lat, g.get(1), "S"), deg(lon, g.get(3), "W")]
        elif set(g) - {0}:
            out["gps"] = True


def jpeg(f, size, out):
    if f.read(2) != b"\xff\xd8":
        out["damaged"] = True
        return
    out["gps"] = False
    for _ in range(300):
        m = f.read(4)
        if len(m) < 4 or m[0] != 0xff or m[1] == 0xda:
            break
        n = struct.unpack(">H", m[2:])[0] - 2
        if 0xc0 <= m[1] <= 0xcf and m[1] not in (0xc4, 0xc8, 0xcc):
            out["h"], out["w"] = struct.unpack(">HH", f.read(5)[1:])
            f.seek(n - 5, 1)
        elif m[1] == 0xe1:
            b = f.read(n)
            if b[:6] == b"Exif\0\0":
                tiff(b[6:], out)
            elif b"GPSLatitude" in b and not out["gps"]:
                out["gps"] = True       # the same location again, in XMP form
        else:
            f.seek(n, 1)
    if out.get("exif", {}).get("orientation") in (5, 6, 7, 8) and "w" in out:
        out["w"], out["h"] = out["h"], out["w"]


def png_place(tag, b):
    """Whether a text block of a PNG names a location. None: it could not be read."""
    if b"GPSLatitude" in b:
        return True
    name, _, rest = b.partition(b"\0")
    if tag == b"tEXt" or tag == b"iTXt" and rest[:1] != b"\1":
        return None if name.lower().startswith(b"raw profile") else False       # hex text written by some converters
    try:
        packed = rest[1:] if tag == b"zTXt" else rest[2:].split(b"\0", 2)[2]
        d = zlib.decompressobj()
        text = d.decompress(packed, 4 << 20)
        if name.lower().startswith(b"raw profile"):
            return None
        return True if b"GPSLatitude" in text else None if d.unconsumed_tail else False
    except (zlib.error, IndexError):
        return None


def png(f, size, out):
    if f.read(8) != b"\x89PNG\r\n\x1a\n":
        out["damaged"] = True
        return
    out["gps"] = False
    for _ in range(2000):
        head = f.read(8)
        if len(head) < 8:
            break
        n, tag = struct.unpack(">I4s", head)
        if tag == b"IHDR":
            out["w"], out["h"] = struct.unpack(">II", f.read(n)[:8])
        elif tag == b"eXIf" and n < 1 << 20:
            tiff(f.read(n), out)
        elif tag in (b"iTXt", b"zTXt", b"tEXt"):
            if n >= 1 << 20:
                f.seek(n, 1)
                out["gps"] = out["gps"] or None         # too large to look through
            else:
                has = png_place(tag, f.read(n))
                if has or has is None and out["gps"] is False:
                    out["gps"] = out["gps"] or has
        elif tag == b"IEND":
            break
        else:
            f.seek(n, 1)
        f.seek(4, 1)


def gif(f, size, out):
    b = f.read(10)
    if b[:4] == b"GIF8":
        out["w"], out["h"] = struct.unpack("<HH", b[6:10])
        out["gps"] = False


def bmp(f, size, out):
    b = f.read(26)
    if b[:2] == b"BM":
        out["w"], out["h"] = (abs(x) for x in struct.unpack("<ii", b[18:26]))
        out["gps"] = False


def webp(f, size, out):
    b = f.read(40)
    d = webp_size(b) if b[:4] == b"RIFF" and b[8:12] == b"WEBP" else None
    if not d:
        out["damaged"] = True
        return
    out["w"], out["h"] = d
    out["gps"] = False
    f.seek(12)
    for _ in range(200):
        head = f.read(8)
        if len(head) < 8:
            break
        n = struct.unpack("<I", head[4:])[0]
        if head[:4] == b"EXIF" and n < 1 << 20:
            b = f.read(n)
            tiff(b[6:] if b[:6] == b"Exif\0\0" else b, out)
            break
        f.seek(n + (n & 1), 1)


def heif(f, size, out):
    b = f.read(1 << 20)
    best = (0, 0)
    for m in re.finditer(b"ispe\0\0\0\0", b):
        w, h = struct.unpack(">II", b[m.end():m.end() + 8])
        if w * h > best[0] * best[1] and w < 65536 and h < 65536:
            best = (w, h)
    if best[0]:
        out["w"], out["h"] = best
    for m in re.finditer(b"Exif\0\0(?=II|MM)", b):
        tiff(b[m.end():m.end() + 65536], out)
        break


def tag_text(b):
    if not b:
        return ""
    enc = {0: "latin-1", 1: "utf-16", 2: "utf-16-be", 3: "utf-8"}.get(b[0])
    return re.sub(r"\0+", ", ", (b[1:].decode(enc, "replace") if enc else "").strip("\0 ")).strip()[:300]


ID3 = {"TIT2": "title", "TT2": "title", "TPE1": "artist", "TP1": "artist", "TALB": "album", "TAL": "album", "TBPM": "bpm", "TBP": "bpm", "TKEY": "key", "TKE": "key",
       "TDRC": "year", "TYER": "year", "TYE": "year", "TRCK": "track", "TRK": "track", "TCON": "genre", "TCO": "genre"}
BITRATE = {1: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320), 2: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)}


def id3(b, out):
    ver, flags, tags = b[3], b[5], out.setdefault("tags", {})
    if flags & 0x80 and ver < 4:
        b = b[:10] + b[10:].replace(b"\xff\0", b"\xff")
    i, w = 10, 3 if ver == 2 else 4
    if flags & 0x40 and ver > 2:
        i += (syncsafe(b[10:14]) if ver == 4 else struct.unpack(">I", b[10:14])[0] + 4)
    for _ in range(500):
        fid = b[i:i + w]
        if len(fid) < w or not re.match(rb"^[A-Z0-9]+$", fid):
            break
        raw = b[i + w:i + 2 * w]
        n = int.from_bytes(raw, "big") if ver < 4 else syncsafe(raw)
        i += 6 if w == 3 else 10
        name = ID3.get(fid.decode())
        if name and n < 65536:
            v = tag_text(b[i:i + n])
            if v:
                tags.setdefault(name, v)
        elif fid in (b"APIC", b"PIC"):
            out["cover"] = True
        i += n


def syncsafe(b):
    return (b[0] & 127) << 21 | (b[1] & 127) << 14 | (b[2] & 127) << 7 | b[3] & 127


def mp3(f, size, out):
    b, start = f.read(10), 0
    if b[:3] == b"ID3":
        start = 10 + syncsafe(b[6:10])
        f.seek(0)
        id3(f.read(min(start, 1 << 21)), out)
    f.seek(start)
    b = f.read(65536)
    for m in re.finditer(rb"\xff[\xe2-\xff]", b):
        i = m.start()
        if i + 4 > len(b):
            break
        ver, layer, br, sr = b[i + 1] >> 3 & 3, b[i + 1] >> 1 & 3, b[i + 2] >> 4, b[i + 2] >> 2 & 3
        if ver == 1 or layer != 1 or br in (0, 15) or sr == 3:
            continue
        v1 = ver == 3
        rate = (44100, 48000, 32000)[sr] // {3: 1, 2: 2, 0: 4}[ver]
        kbps, mono = BITRATE[1 if v1 else 2][br], b[i + 3] >> 6 == 3
        flen = (144 if v1 else 72) * kbps * 1000 // rate + (b[i + 2] >> 1 & 1)
        nxt = b[i + flen:i + flen + 2]
        if len(nxt) == 2 and not (nxt[0] == 0xff and nxt[1] & 0xe0 == 0xe0):
            continue        # two bytes that only looked like a frame
        out.update(rate=rate, ch=1 if mono else 2, kbps=kbps)
        x = i + 4 + ((17 if mono else 32) if v1 else (9 if mono else 17))
        per = 1152 if v1 else 576
        if b[x:x + 4] in (b"Xing", b"Info") and b[x + 7] & 1:
            out["dur"] = round(struct.unpack(">I", b[x + 8:x + 12])[0] * per / rate, 2)
            if b[x:x + 4] == b"Xing":
                out["kbps"] = round((size - start) * 8 / 1000 / out["dur"]) if out["dur"] else kbps
        elif b[i + 36:i + 40] == b"VBRI":
            out["dur"] = round(struct.unpack(">I", b[i + 50:i + 54])[0] * per / rate, 2)
        else:
            out["dur"] = round((size - start - i) * 8 / (kbps * 1000), 2)
            out["guess"] = True
        break
    if size > 128 and not out.get("tags"):
        f.seek(-128, 2)
        b = f.read(128)
        if b[:3] == b"TAG":
            t = {k: b[a:z].split(b"\0")[0].decode("latin-1").strip() for k, a, z in (("title", 3, 33), ("artist", 33, 63), ("album", 63, 93), ("year", 93, 97))}
            out["tags"] = {k: v for k, v in t.items() if v}


def wav(f, size, out):
    head = f.read(12)
    if head[:4] not in (b"RIFF", b"RF64") or head[8:] != b"WAVE":
        out["damaged"] = True
        return
    rate = 0
    for _ in range(200):
        h = f.read(8)
        if len(h) < 8:
            break
        n, at = struct.unpack("<I", h[4:])[0], f.tell()
        if h[:4] == b"fmt ":
            _, ch, sr, rate, _, bits = struct.unpack("<HHIIHH", f.read(16))
            out.update(ch=ch, rate=sr, bits=bits)
        elif h[:4] == b"data":
            n = min(n, size - at)
            if rate:
                out["dur"] = round(n / rate, 3)
        elif h[:4] == b"LIST" and n < 1 << 20:
            b = f.read(n)
            i = 4
            while b[:4] == b"INFO" and i + 8 <= len(b):
                m = struct.unpack("<I", b[i + 4:i + 8])[0]
                k = {b"INAM": "title", b"IART": "artist", b"IPRD": "album", b"ICRD": "year", b"IGNR": "genre", b"ICMT": "comment"}.get(b[i:i + 4])
                if k:
                    out.setdefault("tags", {})[k] = b[i + 8:i + 8 + m].split(b"\0")[0].decode("utf-8", "replace")[:300]
                i += 8 + m + (m & 1)
        elif h[:4] in (b"id3 ", b"ID3 ") and n < 1 << 21:
            b = f.read(n)
            if b[:3] == b"ID3":
                id3(b, out)
        f.seek(at + n + (n & 1))


def aiff(f, size, out):
    if f.read(12)[:4] != b"FORM":
        out["damaged"] = True
        return
    for _ in range(200):
        h = f.read(8)
        if len(h) < 8:
            break
        n, at = struct.unpack(">I", h[4:])[0], f.tell()
        if h[:4] == b"COMM":
            ch, frames, bits, e, man = struct.unpack(">hIhHQ", f.read(18))
            rate = man * 2.0 ** ((e & 0x7fff) - 16383 - 63)
            out.update(ch=ch, bits=bits, rate=int(rate), dur=round(frames / rate, 3))
        f.seek(at + n + (n & 1))


def vorbis_comment(b, out):
    n = struct.unpack("<I", b[:4])[0]
    i = 4 + n
    count = struct.unpack("<I", b[i:i + 4])[0]
    i += 4
    tags = out.setdefault("tags", {})
    for _ in range(min(count, 500)):
        n = struct.unpack("<I", b[i:i + 4])[0]
        k, _, v = b[i + 4:i + 4 + n].decode("utf-8", "replace").partition("=")
        i += 4 + n
        name = {"title": "title", "artist": "artist", "album": "album", "date": "year", "bpm": "bpm", "key": "key", "initialkey": "key", "genre": "genre",
                "tracknumber": "track", "comment": "comment"}.get(k.lower())
        if name and v:
            tags.setdefault(name, v[:300])


def flac(f, size, out):
    if f.read(4) != b"fLaC":
        out["damaged"] = True
        return
    for _ in range(100):
        h = f.read(4)
        if len(h) < 4:
            break
        n = int.from_bytes(h[1:], "big")
        if h[0] & 127 == 0:
            v = int.from_bytes(f.read(n)[10:18], "big")
            rate = v >> 44
            out.update(rate=rate, ch=(v >> 41 & 7) + 1, bits=(v >> 36 & 31) + 1, dur=round((v & (1 << 36) - 1) / rate, 3))
        elif h[0] & 127 == 4:
            vorbis_comment(f.read(n), out)
        else:
            f.seek(n, 1)
        if h[0] & 128:
            break


def ogg(f, size, out):
    b = f.read(65536)
    if b[:4] != b"OggS":
        out["damaged"] = True
        return
    i, skip = b.find(b"\x01vorbis"), 0
    if 0 <= i < 200:
        out["ch"], out["rate"] = b[i + 11], struct.unpack("<I", b[i + 12:i + 16])[0]
        c = b.find(b"\x03vorbis") + 7
        rate = out["rate"]
    else:
        i = b.find(b"OpusHead")
        if i < 0:
            return
        out["ch"], skip, rate = b[i + 9], struct.unpack("<H", b[i + 10:i + 12])[0], 48000
        out["rate"] = 48000
        c = b.find(b"OpusTags") + 8
    if c > 8:
        try:
            vorbis_comment(b[c:], out)
        except (struct.error, IndexError):
            pass            # long comments cross a page boundary
    f.seek(max(0, size - 65536))
    b = f.read()
    j = b.rfind(b"OggS")
    if j >= 0:
        out["dur"] = round((struct.unpack("<q", b[j + 6:j + 14])[0] - skip) / rate, 3)


def mp4(f, size, out):
    at = 0
    for _ in range(200):
        f.seek(at)
        h = f.read(16)
        if len(h) < 8:
            break
        n, tag, head = struct.unpack(">I", h[:4])[0], h[4:8], 8
        if n == 1:
            n, head = struct.unpack(">Q", h[8:16])[0], 16
        if n == 0:
            n = size - at
        if n < head:
            break
        if tag == b"moov":
            f.seek(at + head)
            moov(f.read(min(n - head, 8 << 20)), out)
            break
        at += n


def moov(b, out):
    i = b.find(b"mvhd")
    if i >= 0:
        v = b[i + 4]
        ts, dur = struct.unpack(">IQ", b[i + 24:i + 36]) if v else struct.unpack(">II", b[i + 16:i + 24])
        if ts:
            out["dur"] = round(dur / ts, 3)
    for m in re.finditer(b"tkhd", b):
        i = m.end() + (88 if b[m.end()] else 76)
        w, h = (x >> 16 for x in struct.unpack(">II", b[i:i + 8]))
        mat = struct.unpack(">ii", b[i - 36:i - 28])
        if w and h:
            out["w"], out["h"] = (h, w) if mat[0] == 0 and mat[1] else (w, h)
    out["gps"] = b"\xa9xyz" in b or b"com.apple.quicktime.location.ISO6709" in b
    tags = {}
    for code, name in ((b"\xa9nam", "title"), (b"\xa9ART", "artist"), (b"\xa9alb", "album"), (b"\xa9day", "year"), (b"\xa9gen", "genre")):
        i = b.find(code)
        if i >= 0 and b[i + 8:i + 12] == b"data":
            n = struct.unpack(">I", b[i + 4:i + 8])[0]
            tags[name] = b[i + 20:i + 4 + n].decode("utf-8", "replace")[:300]
    if tags:
        out["tags"] = tags


@route("GET", "/api/creative/read")
def read_or_missing(req):
    """fs.read_file, but a file that does not exist yet is an ordinary answer."""
    path = fs.resolve(req.q("path"))
    if os.path.isdir(path):
        return {"path": path, "dir": True}
    return fs.read_file(req) if os.path.lexists(path) else {"path": path, "missing": True}


# -- music ----------------------------------------------------------------
def music_root():
    return os.path.join(config.HOME, "Music", "Projects")


@route("GET", "/api/music/projects")
def music_projects(req):
    root, items, more = music_root(), [], False
    try:
        names = sorted(e.name for e in os.scandir(root) if e.is_dir(follow_symlinks=False) and not e.name.startswith("."))
    except FileNotFoundError:
        names = []
    end = time.monotonic() + 5
    for name in names:
        if len(items) >= 300 or time.monotonic() > end:
            more = True
            break
        path = os.path.join(root, name)
        file = os.path.join(path, "project.json")
        row = {"path": path, "folder": name, "name": name, "kind": "", "tracks": 0, "done": 0, "length": 0, "mtime": 0}
        try:
            st = os.stat(file)
            if not stat.S_ISREG(st.st_mode) or st.st_size > fs.MAX_EDIT:
                raise ValueError("project.json is too large or is not a file.")
            row["mtime"] = st.st_mtime
            with open(file, encoding="utf-8-sig") as f:
                d = json.load(f)
            tr = [t for t in d.get("tracks") or [] if isinstance(t, dict)]
            row.update(name=str(d.get("name") or name), kind=str(d.get("kind") or ""), tracks=len(tr), done=sum(t.get("status") == "Finished" for t in tr),
                       length=sum(t["length"] for t in tr if isinstance(t.get("length"), (int, float))))
        except FileNotFoundError:
            continue            # an ordinary folder
        except (ValueError, AttributeError, TypeError, OSError) as e:
            row["problem"] = str(e)
        items.append(row)
    items.sort(key=lambda r: -r["mtime"])
    return {"root": root, "items": items, "partial": more}


@route("POST", "/api/music/create")
def music_create(req):
    name = " ".join(req.arg("name").split())[:80]
    kind = req.arg("kind")
    if kind not in ("single", "ep", "album"):
        raise ApiError(400, "bad_value", "Choose single, EP or album.")
    folder = re.sub(r'[/\\\0:*?"<>|\x00-\x1f]+', "-", name).strip(". ")
    if not folder:
        raise ApiError(400, "missing", "Give the project a name.")
    os.makedirs(music_root(), exist_ok=True)
    path = fs.target(os.path.join(music_root(), fs.check_name(folder)))
    try:
        os.mkdir(path)
    except FileExistsError:
        raise fs.exists_error(path)
    os.mkdir(os.path.join(path, "lyrics"))
    data = {"format": "pocket-music", "version": 1, "name": name, "kind": kind, "created": time.strftime("%Y-%m-%d"), "tracks": []}
    with open(os.path.join(path, "project.json"), "x", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    with open(os.path.join(path, "notes.md"), "x", encoding="utf-8") as f:
        f.write("# %s\n\n" % name)
    db.activity("music", "Created music project %s" % name, path)
    return {"path": path}


# -- games: assets --------------------------------------------------------
ASSET = {"image": "png jpg jpeg webp svg bmp tga exr hdr", "audio": "wav ogg mp3 flac opus", "model": "glb gltf obj fbx blend dae", "scene": "tscn scn",
         "script": "gd cs gdshader", "font": "ttf otf woff woff2 fnt", "resource": "tres res", "video": "ogv"}
ASSET = {e: k for k, es in ASSET.items() for e in es.split()}
TEXTY = {"tscn", "tres", "gd", "cs", "gdshader", "godot", "cfg", "json", "import", "uid", "txt", "csv"}
QUOTED = re.compile(r"""(["'])\*?(res://.*?)(?<!\\)\1""")
BARE = re.compile(r"""(?<!["'*])res://[\w./-]+""")
NEAR = re.compile(r"""\b(?:pre)?load\(\s*(["'])(?!\w+://|/)([^"'\n%{]{1,300})\1""")
URI = re.compile(r'"uri"\s*:\s*"(?!data:)([^"]{1,500})"')
MTL = re.compile(r"^[ \t]*(?:map_\w+|bump|disp|norm|refl)[ \t](?:[^\n]*[ \t])?([^\s]+)[ \t\r]*$", re.M)
FNT = re.compile(r'\bfile="([^"]{1,300})"')
UID = re.compile(r"uid://\w+")


def game_root(raw):
    path = fs.resolve(raw)
    if not os.path.isdir(path):
        raise ApiError(404, "not_dir", "That project folder is missing. Choose it again in Projects.")
    return path


def scan_assets(root):
    godot = os.path.isfile(os.path.join(root, "project.godot"))
    files, text, n, partial, ignored = [], [], 0, None, []
    nested, binary = [], 0        # files that name others in their own way, and scenes that can't be read as text
    for folder, e in walk([root], SKIP - {"design"}):
        n += 1
        if n > MAX_FILES:
            partial = "Only the first %d files were looked at." % MAX_FILES
            break
        yield n
        if not e:
            continue
        rel, x = os.path.relpath(e.path, root), ext(e.name)
        if rel.startswith("design" + os.sep):
            continue
        st = e.stat(follow_symlinks=False)
        if x in ASSET:
            files.append({"path": fs.clean(rel), "type": ASSET[x], "size": st.st_size, "mtime": st.st_mtime})
        if godot and x in ("scn", "res"):
            binary += 1
        if godot and x in ("gltf", "glb", "mtl", "fnt"):
            nested.append((rel, x))
        if godot and x in TEXTY and st.st_size < 2 << 20:
            text.append((rel, x))
        if os.path.lexists(os.path.join(folder, ".gdignore")) and folder not in ignored:
            ignored.append(folder)
    if not godot:
        return {"godot": False, "items": files, "missing": [], "partial": partial}
    refs, uids, uid_refs, prefixes, total = {}, {}, {}, set(), 0
    for rel, x in text:
        yield n
        try:
            with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as f:
                body = f.read()
        except OSError:
            continue
        total += len(body)
        if total > 60 << 20:
            partial = "The project has more text than could be searched, so unused files are not reported."
            break
        if x in ("import", "uid"):          # these name their own file; they are not a use of it
            m = UID.search(body)
            if m:
                uids[m.group()] = rel[:-len(x) - 1]
            continue
        first = body[:300].split("\n", 1)[0]
        if x in ("tscn", "tres") and UID.search(first):
            uids[UID.search(first).group()] = rel
            body = body[len(first):]
        where = fs.clean(rel)
        for u in set(UID.findall(body)):
            uid_refs.setdefault(u, where)
        for p in {m.group(2) for m in QUOTED.finditer(body)} | {m.group().rstrip(".") for m in BARE.finditer(body)}:
            p = p[6:].split("::")[0]
            cut = re.search(r"[%{*]", p)
            if cut or p.endswith("/") or not p:
                prefixes.add((p[:cut.start()] if cut else p).rpartition("/")[0] + "/")      # "res://enemies/%s.tscn" may load anything there
            else:
                refs.setdefault(os.path.normpath(p), where)
        if x in ("gd", "cs"):
            for m in NEAR.finditer(body):       # preload("hit.wav") means next to the script
                refs.setdefault(os.path.normpath(os.path.join(os.path.dirname(rel), m.group(2))), where)
    for rel, x in nested:
        yield n
        try:
            with open(os.path.join(root, rel), "rb") as f:
                body = f.read(8 << 20).decode("utf-8", "replace")
        except OSError:
            continue
        for m in {"mtl": MTL, "fnt": FNT}.get(x, URI).finditer(body):
            name = unquote(m.group(1)) if x in ("gltf", "glb") else m.group(1)
            refs.setdefault(os.path.normpath(os.path.join(os.path.dirname(rel), name.replace("\\", "/"))), fs.clean(rel))
    if binary and not partial:
        partial = "This project has %d binary scene%s or resource%s (.scn, .res), which can’t be searched. Files that seem unused may be used there, so none is reported." % (binary, "s"[:binary != 1], "s"[:binary != 1])
    for u, where in uid_refs.items():
        if u in uids:
            refs.setdefault(os.path.normpath(fs.clean(uids[u])), where)
    for a in files:
        full = os.path.join(root, a["path"])
        if any(fs.inside(full, g) for g in ignored):
            a["use"] = "ignored"
        elif a["path"] in refs:
            a["use"], a["by"] = "used", refs[a["path"]]
        elif any(p != "/" and a["path"].startswith(p) for p in prefixes):
            a["use"] = "maybe"
        else:
            a["use"] = "unknown" if partial else "unused"
    have = {a["path"] for a in files}
    missing = [{"path": p, "by": w} for p, w in sorted(refs.items()) if p not in have and p != "." and not os.path.lexists(os.path.join(root, p))
               and not p.startswith((".godot/", "..")) and re.search(r"\.\w+$", p)]
    return {"godot": True, "items": files, "missing": missing[:500], "partial": partial, "dynamic": sorted(p for p in prefixes if p != "/")[:50]}


@route("POST", "/api/game/assets")
def game_assets(req):
    root = game_root(req.arg("path"))
    return run_job("assets", req.json.get("job"), lambda: scan_assets(root))


# -- games: settings files ------------------------------------------------
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[\[\]{}()\n]', re.S)
OPENER = re.compile(r'[&^]?["\[{]|[A-Za-z_]\w*\(|[A-Za-z_]\w*\[')
SETTINGS = ("godot", "cfg", "ini", "conf", "properties")


def ini_parse(text, multi):
    """Entries with exact positions, so a value can be replaced without touching anything else.

    multi: Godot files, where a value in quotes or brackets may run over several lines.
    """
    out, section, pos, line = [], "", 0, 1
    while pos < len(text):
        end = text.find("\n", pos)
        end = len(text) if end < 0 else end
        raw = text[pos:end]
        s = raw.strip(" \t\r\ufeff")
        if not s or s[0] in ";#":
            pass
        elif s[0] == "[" and "]" in s:
            section = s[1:s.rindex("]")]
        elif "=" in raw and not raw.strip().startswith("="):
            key, _, val = raw.partition("=")
            a = pos + len(key) + 1 + len(val) - len(val.lstrip(" \t"))
            b = max(a, pos + len(raw.rstrip(" \t\r")))
            if multi and OPENER.match(text, a):
                depth = 0
                for m in TOKEN.finditer(text, a):
                    t = m.group()
                    if t == "\n":
                        if depth <= 0:
                            break
                    elif t in "([{":
                        depth += 1
                    elif t in ")]}":
                        depth -= 1
                    if depth <= 0 and m.end() > end and t != "\n":
                        stop = text.find("\n", m.end())
                        stop = len(text) if stop < 0 else stop
                        if not text[m.end():stop].strip():
                            b, end = m.end(), stop
                        break
            out.append({"section": section, "key": key.strip(" \t\ufeff"), "line": line, "start": a, "end": b})
        line += text.count("\n", pos, end) + 1
        pos = end + 1
    return out


def balanced(v):
    depth = 0
    for t in TOKEN.findall(v):
        depth += (t in "([{") - (t in ")]}")
        if depth < 0:
            return False
    return depth == 0 and '"' not in re.sub(r'"(?:[^"\\]|\\.)*"', "", v, flags=re.S)


def ini_load(raw):
    path = fs.resolve(raw)
    if ext(path) not in SETTINGS:
        raise ApiError(415, "not_settings", "This editor opens .godot, .cfg, .ini, .conf and .properties files.")
    with open(path, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > 2 << 20:
            raise ApiError(413, "too_large", "Settings files up to 2 MB can be edited here.")
        data = f.read()
    if b"\0" in data:
        raise ApiError(415, "binary", "This is a binary file, so it can't be edited here.")
    return path, data.decode("utf-8", "surrogateescape"), st, ext(path) in ("godot", "cfg")


@route("GET", "/api/game/settings")
def ini_read(req):
    path, text, st, multi = ini_load(req.q("path"))
    return {"path": path, "etag": fs.etag(st), "godot": multi, "writable": os.access(path, os.W_OK),
            "items": [{"section": e["section"], "key": e["key"], "line": e["line"], "value": text[e["start"]:e["end"]].replace("\r\n", "\n")} for e in ini_parse(text, multi)]}


@route("POST", "/api/game/settings")
def ini_write(req):
    """edits: [{i, key, section, value}]. Only those values change; every other byte stays."""
    edits = req.arg("edits", list)
    with fs._write_lock:
        path, text, st, multi = ini_load(req.arg("path"))
        if fs.etag(st) != req.arg("etag"):
            raise ApiError(409, "changed", "This file changed on disk after you opened it. Nothing was saved.")
        old = ini_parse(text, multi)
        want = [text[e["start"]:e["end"]] for e in old]
        eol = "\r\n" if text.count("\r\n") * 2 > text.count("\n") else "\n"
        for ed in edits:
            i, v = ed.get("i"), ed.get("value")
            if not isinstance(i, int) or not 0 <= i < len(old) or not isinstance(v, str) or (old[i]["section"], old[i]["key"]) != (ed.get("section"), ed.get("key")):
                raise ApiError(400, "bad_value", "That setting is no longer in the file.")
            if v != v.strip() or "\0" in v:
                raise ApiError(400, "bad_value", "“%s”: a value can't start or end with a space unless it is in quotes." % old[i]["key"])
            if multi and not balanced(v):
                raise ApiError(400, "breaks_file", "“%s”: check for a missing quote or bracket. Nothing was saved." % old[i]["key"])
            want[i] = v.replace("\r\n", "\n").replace("\n", eol)
        new, at = [], 0
        for e, v in zip(old, want):
            new += [text[at:e["start"]], v]
            at = e["end"]
        new = "".join(new) + text[at:]
        # Read the result back: if an edit would change how any other line is understood, refuse it.
        again = ini_parse(new, multi)
        if [(e["section"], e["key"]) for e in again] != [(e["section"], e["key"]) for e in old] or [new[e["start"]:e["end"]] for e in again] != want:
            raise ApiError(400, "breaks_file", "That value would change how the rest of the file is read. Check for a missing quote or bracket. Nothing was saved.")
        if new != text:
            if not os.access(path, os.W_OK):
                raise ApiError(403, "permission", "This file is read-only.")
            fs.atomic_write(path, new.encode("utf-8", "surrogateescape"), stat.S_IMODE(st.st_mode))
    return {"etag": fs.etag(os.stat(path))}
