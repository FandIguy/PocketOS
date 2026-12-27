"""Notes library and document revisions.

Notes are ordinary Markdown files in ~/Documents/Notes. The files are the truth: the search
index below is a cache in its own database, keyed by path, time and size, and can be deleted
at any moment. Favourites, pins and the list of revisions live in pocketos.db; revision
contents are compressed files under ~/.pocketos/revisions.
"""
import hashlib
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import unicodedata
import zipfile
import zlib
from contextlib import contextmanager
from datetime import date
from urllib.parse import quote, unquote

from . import config, db, fs, web
from .web import ApiError, route

EXTS = (".md", ".markdown", ".txt")
MAX_INDEX = 1024 * 1024
MAX_FILES = 20000
REVS = os.path.join(config.DATA, "revisions")
REV_TOTAL = 60 * 1024 * 1024
REV_EAGER = 256 * 1024          # larger texts are only recorded once per time slot, to spare the phone
KEEP_KINDS = ("replaced", "before-restore", "outside")


@db.migration("notes-1")
def tables(c):
    c.execute("CREATE TABLE IF NOT EXISTS pos_note_marks (path TEXT PRIMARY KEY, fav INTEGER NOT NULL DEFAULT 0, pin INTEGER NOT NULL DEFAULT 0)")
    c.execute("""CREATE TABLE IF NOT EXISTS pos_revisions (id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT NOT NULL,
        at REAL NOT NULL, size INTEGER NOT NULL, stored INTEGER NOT NULL, sha TEXT NOT NULL, kind TEXT NOT NULL)""")
    c.execute("CREATE INDEX IF NOT EXISTS pos_revisions_path ON pos_revisions(path, at)")
    c.execute("CREATE INDEX IF NOT EXISTS pos_revisions_sha ON pos_revisions(sha)")


class Call(web.Request):
    """Lets this module reuse another route's checks with its own arguments."""

    def __init__(self, **values):
        self._json, self.query, self.length, self.h = values, {}, 0, None


def slurp(path):
    """Bytes and stat of a regular file, taken together, or None when it does not exist."""
    try:
        with open(path, "rb") as f:
            return f.read(), os.fstat(f.fileno())
    except FileNotFoundError:
        return None


def decode(data):
    try:
        return data.decode("utf-8-sig"), "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8"
    except UnicodeDecodeError:
        return data.decode("latin-1"), "latin-1"


def text_path(raw):
    path = fs.resolve(raw)
    if path in config.roots() or os.path.isdir(path):
        raise ApiError(400, "not_file", "That is a folder.")
    return path


# -- revisions ------------------------------------------------------------
rev_lock = threading.RLock()


def blob(sha):
    return os.path.join(REVS, sha[:2], sha + ".z")


def thin(rows, now):
    """Ids to drop from rows (newest first; dicts with id, at, kind).

    The last day keeps one per 5 minutes, the last month one per hour, then one per day.
    The newest always stays; copies made before something was replaced stay for 30 days.
    """
    drop, seen, kept = [], set(), 0
    for n, r in enumerate(rows):
        age = now - r["at"]
        if n == 0 or (r["kind"] in KEEP_KINDS and age < 30 * 86400 and kept < 60):
            kept += n > 0
            continue
        slot = ("m", r["at"] // 300) if age < 86400 else ("h", r["at"] // 3600) if age < 30 * 86400 else ("d", r["at"] // 86400)
        if slot in seen or n >= 300:
            drop.append(r["id"])
        seen.add(slot)
    return drop


def forget(c, ids):
    """Remove rows, then any stored text that nothing refers to any more."""
    shas = set()
    for i in ids:
        r = c.execute("SELECT sha FROM pos_revisions WHERE id=?", (i,)).fetchone()
        if r:
            shas.add(r["sha"])
            c.execute("DELETE FROM pos_revisions WHERE id=?", (i,))
    return [s for s in shas if not c.execute("SELECT 1 FROM pos_revisions WHERE sha=? LIMIT 1", (s,)).fetchone()]


def sweep(shas):
    for s in shas:
        try:
            os.unlink(blob(s))
        except OSError:
            pass


def tidy(c, path, now):
    rows = [dict(r) for r in c.execute("SELECT id,at,kind FROM pos_revisions WHERE path=? ORDER BY at DESC,id DESC", (path,))]
    gone = forget(c, thin(rows, now))
    for keep_newest in (True, False):       # over the cap: the oldest go first, each document's newest last
        while c.execute("SELECT TOTAL(stored) FROM (SELECT stored FROM pos_revisions GROUP BY sha)").fetchone()[0] > REV_TOTAL:
            old = c.execute("SELECT id FROM pos_revisions r WHERE %s ORDER BY at LIMIT 20" % (
                "EXISTS(SELECT 1 FROM pos_revisions n WHERE n.path=r.path AND (n.at>r.at OR (n.at=r.at AND n.id>r.id)))" if keep_newest else "path<>?"),
                () if keep_newest else (path,)).fetchall()
            if not old:
                break
            gone += forget(c, [r["id"] for r in old])
    return gone


def record(path, data, at, kind="save"):
    sha = hashlib.sha256(data).hexdigest()
    with rev_lock:
        with db.connect() as c:
            last = c.execute("SELECT sha,kind,id FROM pos_revisions WHERE path=? ORDER BY at DESC,id DESC LIMIT 1", (path,)).fetchone()
            if last and last["sha"] == sha:
                if kind in ("replaced", "before-restore") and last["kind"] not in KEEP_KINDS:
                    c.execute("UPDATE pos_revisions SET kind=? WHERE id=?", (kind, last["id"]))
                return
        dest = blob(sha)
        if os.path.exists(dest):
            stored = os.path.getsize(dest)
        else:
            os.makedirs(os.path.dirname(dest), mode=0o700, exist_ok=True)
            os.chmod(REVS, 0o700)
            packed = zlib.compress(data, 6 if len(data) < REV_EAGER else 1)
            stored = len(packed)
            fd, tmp = tempfile.mkstemp(dir=REVS, prefix=".tmp-")
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(packed)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, dest)
            except BaseException:
                os.unlink(tmp)
                raise
        with db.connect() as c:
            c.execute("INSERT INTO pos_revisions(path,at,size,stored,sha,kind) VALUES(?,?,?,?,?,?)", (path, at, len(data), stored, sha, kind))
            gone = tidy(c, path, time.time())
        sweep(gone)


def adopt(path, data):
    """A document renamed outside the desktop keeps its history: match it by its contents."""
    if not data:
        return
    sha = hashlib.sha256(data).hexdigest()
    with rev_lock, db.connect() as c:
        if c.execute("SELECT 1 FROM pos_revisions WHERE path=?", (path,)).fetchone():
            return
        for r in c.execute("SELECT DISTINCT path FROM pos_revisions WHERE sha=?", (sha,)).fetchall():
            newest = c.execute("SELECT sha FROM pos_revisions WHERE path=? ORDER BY at DESC,id DESC LIMIT 1", (r["path"],)).fetchone()
            if newest["sha"] == sha and not os.path.lexists(r["path"]):
                c.execute("UPDATE pos_revisions SET path=? WHERE path=?", (path, r["path"]))
                return


def history(path, before, after, forced):
    """Called after a successful save with (data, stat) from before and after it."""
    now = time.time()
    if before:
        data, st = before
        adopt(path, data)
        if forced:
            record(path, data, min(st.st_mtime, now), "replaced")
        else:
            with db.connect() as c:
                last = c.execute("SELECT at FROM pos_revisions WHERE path=? ORDER BY at DESC LIMIT 1", (path,)).fetchone()
            if len(data) <= REV_EAGER:      # not what was last recorded, so something else wrote it: worth keeping
                record(path, data, min(st.st_mtime, now), "outside")
            elif not last or last["at"] // 300 != st.st_mtime // 300:
                record(path, data, min(st.st_mtime, now))
    data, st = after
    with db.connect() as c:
        last = c.execute("SELECT at FROM pos_revisions WHERE path=? ORDER BY at DESC LIMIT 1", (path,)).fetchone()
    if len(data) <= REV_EAGER or not last or last["at"] // 300 != now // 300:
        record(path, data, now)


@route("POST", "/api/docs/save")
def save_doc(req):
    """The same rules as /api/fs/write, plus a revision of what was there and of what was saved."""
    path = fs.resolve(req.arg("path"))
    old = slurp(path) if os.path.isfile(path) and os.path.getsize(path) <= fs.MAX_EDIT else None
    r = fs.write_file(req)
    try:
        history(path, old, slurp(path), bool(old) and req.json.get("etag") != fs.etag(old[1]))
    except (OSError, sqlite3.Error):        # the save itself worked; say that the history did not
        r["history"] = False
    touched(path)
    return r


@route("POST", "/api/docs/move")
def move_doc(req):
    """Rename or move, keeping history, favourites and pins."""
    src, dst = fs.target(req.arg("from")), fs.target(req.arg("to"))
    e = fs.move(req)
    if src != dst:
        carry(src, dst)
        touched(src)
        touched(dst)
    return e


def carry(src, dst):
    with rev_lock, db.connect() as c:
        c.execute("UPDATE pos_revisions SET path=? WHERE path=?", (dst, src))
        c.execute("UPDATE OR REPLACE pos_note_marks SET path=? WHERE path=?", (dst, src))


@route("GET", "/api/revisions")
def revisions(req):
    path = text_path(req.q("path"))
    cur = slurp(path)
    if cur:
        adopt(path, cur[0])
    sha = hashlib.sha256(cur[0]).hexdigest() if cur else ""
    with db.connect() as c:
        rows = c.execute("SELECT id,at,size,kind,sha FROM pos_revisions WHERE path=? ORDER BY at DESC,id DESC LIMIT 400", (path,)).fetchall()
    return {"items": [{"id": r["id"], "at": r["at"], "size": r["size"], "kind": r["kind"], "current": r["sha"] == sha} for r in rows]}


def revision(path, rid):
    with rev_lock:
        with db.connect() as c:
            r = c.execute("SELECT * FROM pos_revisions WHERE id=? AND path=?", (rid, path)).fetchone()
        try:
            if not r:
                raise FileNotFoundError
            with open(blob(r["sha"]), "rb") as f:
                data = zlib.decompress(f.read())
        except (FileNotFoundError, zlib.error):
            raise ApiError(404, "not_found", "That version is no longer stored.")
    if hashlib.sha256(data).hexdigest() != r["sha"]:
        raise ApiError(500, "damaged", "That stored version is damaged, so it can't be used.")
    return r, data


@route("GET", "/api/revisions/text")
def revision_text(req):
    rid = req.q("id") or ""
    r, data = revision(text_path(req.q("path")), int(rid) if rid.isdigit() else 0)
    return {"text": decode(data)[0].replace("\r\n", "\n"), "at": r["at"]}


@route("POST", "/api/revisions/restore")
def restore(req):
    """Put an earlier version back. What is on disk now becomes a version first, or nothing happens."""
    path = text_path(req.arg("path"))
    r, data = revision(path, req.arg("id", int))
    cur = slurp(path)
    if not cur:
        raise ApiError(409, "gone", "This file was moved or deleted. Restore it from the trash in Files first.")
    if fs.etag(cur[1]) != req.json.get("etag"):
        raise ApiError(409, "changed", "This file changed on disk after you opened it.")
    record(path, cur[0], time.time(), "before-restore")
    with fs._write_lock:
        st = os.stat(path)
        if fs.etag(st) != req.json.get("etag"):
            raise ApiError(409, "changed", "This file changed on disk after you opened it.")
        fs.atomic_write(path, data, st.st_mode & 0o7777)
    record(path, data, time.time(), "restored")
    touched(path)
    return {"path": path, "etag": fs.etag(os.stat(path))}


@route("POST", "/api/revisions/clear")
def clear(req):
    path = text_path(req.arg("path"))
    with rev_lock:
        with db.connect() as c:
            ids = [r["id"] for r in c.execute("SELECT id FROM pos_revisions WHERE path=?", (path,))]
            gone = forget(c, ids)
        sweep(gone)
    return {"removed": len(ids)}


# -- reading Markdown -----------------------------------------------------
WIKI = re.compile(r"\[\[([^\[\]|#\n\\]*)(#[^\[\]|\n\\]*)?(\\?\|[^\[\]\n]*)?\]\]")
LINK = re.compile(r"(\]\([ \t]*)(<[^<>\n]+>|[^()<>\s]+)")
TAG = re.compile(r"(?<![\w&/#\[])#([^\W_][\w/-]{0,60})")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
CODE = re.compile(r"(`{1,4})(?!`)[^`\n]{1,400}\1(?!`)")
FRONT = re.compile(r"\A---[ \t]*\r?\n(.*?)^(?:---|\.\.\.)[ \t]*$", re.S | re.M)


def key(s):
    return unicodedata.normalize("NFC", s).strip().casefold()


def blank(s):
    return re.sub(r"[^\r\n]", " ", s)


def mask(text):
    """The same text with code blanked out, so that offsets still match."""
    out, fence = [], None
    for line in text.splitlines(keepends=True):
        m = FENCE.match(line)
        if fence:
            if m and m.group(1).startswith(fence) and not line.strip().strip(fence[0]):
                fence = None
            out.append(blank(line))
        elif m:
            fence = m.group(1)
            out.append(blank(line))
        else:
            out.append(line)
    return CODE.sub(lambda m: blank(m.group(0)), "".join(out))


def front(text):
    """title, tags and aliases from a simple YAML header; anything else in it is left alone."""
    m = FRONT.match(text)
    out = {"end": m.end() if m else 0}
    cur = None
    for line in m.group(1).splitlines() if m else ():
        item = re.match(r"\s*-\s+(.+)$", line)
        pair = re.match(r"([A-Za-z]+)\s*:\s*(.*)$", line)
        if pair:
            cur, val = pair.group(1).lower(), pair.group(2).strip()
            cur = {"tag": "tags", "alias": "aliases"}.get(cur, cur)
            if cur in ("tags", "aliases"):
                out[cur] = [v for v in re.split(r"\s*,\s*", val.strip("[]")) if v]
                if cur == "tags" and "," not in val and not val.startswith("["):
                    out[cur] = val.split()
            elif cur == "title":
                out[cur] = val.strip("\"'")
        elif item and cur in ("tags", "aliases"):
            out[cur].append(item.group(1).strip())
    for k in ("tags", "aliases"):
        out[k] = [v.strip("\"'# ") for v in out.get(k, []) if v.strip("\"'# ")]
    return out


def local_link(raw):
    """The file part of a Markdown link that points to a file nearby, decoded, or None."""
    raw = raw[1:-1] if raw.startswith("<") else raw
    raw = raw.split("#")[0].split("?")[0]
    return None if not raw or raw.startswith("/") or re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", raw) else unquote(raw)


def parse(path, text):
    head = front(text)
    clean = mask(text)
    body = clean[head["end"]:]
    h1 = re.search(r"^#[ \t]+(\S.*)$", body, re.M)
    title = head.get("title") or (text[head["end"]:][h1.start(1):h1.start(1) + len(h1.group(1).rstrip(" \t\r#"))] if h1 else "") or stem(path)
    tags = {}
    for t in head["tags"] + [m.group(1) for m in TAG.finditer(LINK.sub(lambda m: blank(m.group(0)), body))]:
        t = t.rstrip("/-")
        if t and not t.isdigit():
            tags.setdefault(key(t), t)
    links = {("w", key(m.group(1))) for m in WIKI.finditer(clean) if m.group(1).strip()}
    for m in LINK.finditer(clean):
        rel = local_link(m.group(2))
        if rel and rel.lower().endswith(EXTS):
            links.add(("m", os.path.normpath(os.path.join(os.path.dirname(path), rel))))
    lines = [re.sub(r"^\s*(?:[-*+>]|\d+\.|#+)\s+(?:\[[ xX]\]\s*)?", "", s).strip() for s in text[head["end"]:].splitlines()]
    preview = " ".join(s for s in lines if s and s != title and not FENCE.match(s))[:160]
    return {"title": title.strip()[:200], "tags": tags, "links": links, "preview": preview, "aliases": [key(a) for a in head["aliases"]],
            "words": len(re.findall(r"[^\W_]+", body))}


def stem(path):
    name = os.path.basename(path)
    return name[:name.rfind(".")] if name.lower().endswith(EXTS) else name


def notes_root():
    return os.path.realpath(os.path.join(config.HOME, "Documents", "Notes"))


# -- index ----------------------------------------------------------------
def has_fts():
    c = sqlite3.connect(":memory:")
    try:
        c.execute("CREATE VIRTUAL TABLE t USING fts5(a)")
        return True
    except sqlite3.Error:
        return False
    finally:
        c.close()


class Index:
    VERSION = 3

    def __init__(self, file, root, fts=None):
        self.file, self._root, self.fts, self.lock = file, root, fts, threading.RLock()

    @property
    def root(self):
        return self._root() if callable(self._root) else self._root

    @contextmanager
    def open(self):
        with self.lock:
            if self.fts is None:
                self.fts = has_fts()
            for again in (True, False):
                c = sqlite3.connect(self.file, timeout=10)
                try:
                    c.row_factory = sqlite3.Row
                    c.execute("PRAGMA synchronous=OFF")
                    self.schema(c)
                    break
                except sqlite3.DatabaseError as e:      # damaged: it is only a cache, so start again
                    c.close()
                    if not again or isinstance(e, sqlite3.OperationalError):
                        raise
                    os.unlink(self.file)
            try:
                with c:
                    yield c
            except sqlite3.DatabaseError as e:
                if "malformed" in str(e):
                    os.unlink(self.file)
                raise
            finally:
                c.close()

    def schema(self, c):
        want = self.VERSION * 2 + bool(self.fts)
        if c.execute("PRAGMA user_version").fetchone()[0] == want:
            return
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('note','tag','link','alias')").fetchall():
            c.execute("DROP TABLE " + t)
        if self.fts:
            c.execute("DROP TABLE IF EXISTS words")
            c.execute("CREATE VIRTUAL TABLE words USING fts5(title, body, tokenize='unicode61 remove_diacritics 2', prefix='2 3')")
        c.execute("""CREATE TABLE note (id INTEGER PRIMARY KEY, path TEXT UNIQUE, mtime INTEGER, size INTEGER, title TEXT, stem TEXT,
            ltitle TEXT, rel TEXT, preview TEXT, words INTEGER, body TEXT, low TEXT)""")
        for sql in ("CREATE TABLE tag (note INTEGER, tag TEXT, name TEXT)", "CREATE TABLE link (note INTEGER, kind TEXT, target TEXT)",
                    "CREATE TABLE alias (note INTEGER, name TEXT)", "CREATE INDEX i1 ON note(stem)", "CREATE INDEX i2 ON note(ltitle)",
                    "CREATE INDEX i3 ON note(rel)", "CREATE INDEX i4 ON tag(note)", "CREATE INDEX i5 ON link(note)", "CREATE INDEX i6 ON link(target)",
                    "CREATE INDEX i7 ON alias(name)", "CREATE INDEX i8 ON alias(note)", "CREATE INDEX i9 ON tag(tag)"):
            c.execute(sql)
        c.execute("PRAGMA user_version=%d" % want)
        c.commit()

    def drop(self, c, path):
        r = c.execute("SELECT id FROM note WHERE path=?", (path,)).fetchone()
        if r:
            for sql in ("DELETE FROM tag WHERE note=?", "DELETE FROM link WHERE note=?", "DELETE FROM alias WHERE note=?", "DELETE FROM note WHERE id=?"):
                c.execute(sql, (r["id"],))
            if self.fts:
                c.execute("DELETE FROM words WHERE rowid=?", (r["id"],))

    def put(self, c, path, st):
        """Read one file into the index. Unreadable files are listed by name only."""
        text = ""
        try:
            with open(path, "rb") as f:
                data = f.read(MAX_INDEX)
                st = os.fstat(f.fileno())
            if b"\0" not in data[:4096]:
                try:
                    text = data.decode("utf-8-sig")
                except UnicodeDecodeError:
                    text = data.decode("utf-8", "replace") if len(data) == MAX_INDEX else data.decode("latin-1")
        except OSError:
            pass
        self.drop(c, path)
        p = parse(path, text)
        rel = os.path.relpath(path, self.root)
        n = c.execute("INSERT INTO note(path,mtime,size,title,stem,ltitle,rel,preview,words,body,low) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      (path, st.st_mtime_ns, st.st_size, p["title"], key(stem(path)), key(p["title"]),
                       key(os.path.join(os.path.dirname(rel), stem(path))), p["preview"], p["words"], text, "" if self.fts else key(text))).lastrowid
        c.executemany("INSERT INTO tag VALUES(?,?,?)", [(n, k, v) for k, v in p["tags"].items()])
        c.executemany("INSERT INTO link VALUES(?,?,?)", [(n, k, t) for k, t in p["links"]])
        c.executemany("INSERT INTO alias VALUES(?,?)", [(n, a) for a in p["aliases"]])
        if self.fts:
            c.execute("INSERT INTO words(rowid,title,body) VALUES(?,?,?)", (n, p["title"], text))

    def walk(self, end):
        """Files with their stat, and folders. The last value says whether everything was seen."""
        files, folders, root = {}, [], self.root
        for base, dirs, names in os.walk(root):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in fs.SKIP_DIRS and not fs.inside(os.path.join(base, d), config.DATA))
            folders += [os.path.relpath(os.path.join(base, d), root) for d in dirs if not os.path.islink(os.path.join(base, d))]
            for n in names:
                if n.lower().endswith(EXTS) and not n.startswith("."):
                    p = os.path.join(base, n)
                    try:
                        st = os.lstat(p)
                    except OSError:
                        continue
                    if (st.st_mode & 0o170000) == 0o100000 and "\ufffd" not in fs.clean(p):
                        files[p] = st
            if len(files) > MAX_FILES or time.monotonic() > end:
                return files, folders, False
        return files, folders, True

    def sync(self, budget=6.0):
        """Bring the index in line with the files. Returns what is left to read, folders and renames it noticed."""
        end = time.monotonic() + budget
        with self.open() as c:
            files, folders, whole = self.walk(end)
            have = {r["path"]: (r["mtime"], r["size"]) for r in c.execute("SELECT path,mtime,size FROM note")}
            todo = [p for p, st in files.items() if have.get(p) != (st.st_mtime_ns, st.st_size)]
            gone = [p for p in have if p not in files] if whole else []
            fresh = {}
            for p in todo:
                if p not in have:
                    fresh.setdefault((files[p].st_mtime_ns, files[p].st_size), []).append(p)
            moved = [(p, fresh[have[p]][0]) for p in gone if have[p][1] and len(fresh.get(have[p], [])) == 1]
            for p in gone:
                self.drop(c, p)
            todo.sort(key=lambda p: -files[p].st_mtime)
            left = len(todo)
            for p in todo:
                if time.monotonic() > end and left < len(todo):
                    break
                self.put(c, p, files[p])
                left -= 1
            return {"left": left, "total": len(files), "folders": folders, "whole": whole, "moved": moved}

    def touch(self, path):
        """One file was written, moved or removed."""
        if not (fs.inside(path, self.root) and path.lower().endswith(EXTS)) or "/." in path[len(self.root):]:
            return
        with self.open() as c:
            try:
                st = os.lstat(path)
                if not c.execute("SELECT 1 FROM note WHERE path=? AND mtime=? AND size=?", (path, st.st_mtime_ns, st.st_size)).fetchone():
                    self.put(c, path, st)
            except FileNotFoundError:
                self.drop(c, path)

    # links are looked up the way people write them: file name first, then title, then alias
    def resolve(self, c, target, src):
        t = key(target)
        for e in EXTS:
            t = t[:-len(e)] if t.endswith(e) else t
        if not t:
            return None
        if t.startswith("/"):        # [[/Name]] means exactly the one at the top of the library
            r = c.execute("SELECT path FROM note WHERE rel=?", (t.strip("/"),)).fetchone()
            if r:
                return r["path"]
        if "/" in t:
            t = t.strip("/")
            rows = c.execute("SELECT path FROM note WHERE rel=? OR substr(rel,?)=?", (t, -len(t) - 1, "/" + t)).fetchall()
        else:
            for sql in ("SELECT path FROM note WHERE stem=?", "SELECT path FROM note WHERE ltitle=?", "SELECT path FROM note JOIN alias ON note.id=alias.note WHERE name=?"):
                rows = c.execute(sql, (t,)).fetchall()
                if rows:
                    break
        here = os.path.dirname(src)
        return min((r["path"] for r in rows), key=lambda p: (os.path.dirname(p) != here, p.count("/"), p), default=None)

    def incoming(self, c, path):
        """Every note that links to this one: [(path, title, body)]."""
        r = c.execute("SELECT * FROM note WHERE path=?", (path,)).fetchone()
        if not r:
            return []
        names = {r["stem"], r["ltitle"], r["rel"]} | {a["name"] for a in c.execute("SELECT name FROM alias WHERE note=?", (r["id"],))}
        parts = r["rel"].split("/")
        names |= {"/".join(parts[i:]) for i in range(len(parts))} | {"/" + r["rel"]}
        names |= {n + e for n in list(names) for e in EXTS}
        q = "SELECT DISTINCT note.path,note.title,note.body,link.kind,link.target FROM link JOIN note ON note.id=link.note WHERE (kind='m' AND target=?) OR (kind='w' AND target IN (%s))" % ",".join("?" * len(names))
        out = {}
        for x in c.execute(q, [path] + sorted(names)).fetchall():
            if x["path"] not in out and (x["kind"] == "m" or self.resolve(c, x["target"], x["path"]) == path):
                out[x["path"]] = (x["path"], x["title"], x["body"])
        return sorted(out.values(), key=lambda v: key(v[1]))

    def search(self, c, q, limit=100):
        words = [w for w in re.findall(r"\S+", key(q))][:8]
        if not words:
            return []
        rows = []
        tags = [w[1:] for w in words if w.startswith("#") and len(w) > 1]
        words = [w for w in words if not (w.startswith("#") and len(w) > 1)]
        where = "".join(" AND note.id IN (SELECT note FROM tag WHERE tag=? OR substr(tag,1,?)=?)" for _ in tags)
        args = [a for t in tags for a in (t, len(t) + 1, t + "/")]
        plain = [w for w in words if re.search(r"\w", w)]
        if self.fts and plain:
            match = " AND ".join('"%s"*' % w.replace('"', '""') for w in plain)
            try:
                rows = c.execute("SELECT note.* FROM words JOIN note ON note.id=words.rowid WHERE words MATCH ?" + where +
                                 " ORDER BY bm25(words, 8.0, 1.0) LIMIT ?", [match] + args + [limit]).fetchall()
            except sqlite3.OperationalError:
                rows = []
        if not rows:        # no FTS5 here, or a part of a word, or a script without spaces
            cond = "".join(" AND (instr(note.ltitle,?) OR instr(note.stem,?) OR %s)" % ("instr(note.low,?)" if not self.fts else "note.body LIKE ? ESCAPE '!'") for _ in words)
            for w in words:
                args2 = [w, w, w if not self.fts else "%" + re.sub(r"([!%_])", r"!\1", w) + "%"]
                args = args + args2
            rows = c.execute("SELECT note.* FROM note WHERE 1" + where + cond + " ORDER BY " + ("instr(note.ltitle,?)=0," if words else "") + " mtime DESC LIMIT ?",
                             args + ([words[0]] if words else []) + [limit]).fetchall()
        return [dict(r, snippet=snippet(r["body"], words) or r["preview"]) for r in rows]


def snippet(body, words, width=150):
    low = body.lower()
    at = min((i for i in (low.find(w) for w in words) if i >= 0), default=-1)
    if at < 0:
        return ""
    start = max(0, at - 50)
    if start:
        space = body.find(" ", start, at)
        start = space + 1 if space > 0 else start
    return ("… " if start else "") + " ".join(body[start:start + width].split())


index = Index(os.path.join(config.DATA, "notes-index.sqlite"), notes_root)


def touched(path):
    try:
        index.touch(path)
    except (OSError, sqlite3.Error):
        pass    # the next refresh repairs the index


def ready(budget=6.0):
    r = index.sync(budget)
    for a, b in r["moved"]:
        carry(a, b)
    return r


def card(r, marks, tags):
    f, p = marks.get(r["path"], (0, 0))
    return {"path": r["path"], "title": r["title"], "rel": os.path.relpath(r["path"], index.root), "mtime": r["mtime"] / 1e9, "size": r["size"],
            "words": r["words"], "preview": r["preview"], "tags": tags.get(r["id"], []), "fav": bool(f), "pin": bool(p)}


def cards(c, rows):
    with db.connect() as d:
        marks = {m["path"]: (m["fav"], m["pin"]) for m in d.execute("SELECT * FROM pos_note_marks")}
    tags = {}
    for t in c.execute("SELECT note,name FROM tag ORDER BY rowid"):
        tags.setdefault(t["note"], []).append(t["name"])
    return [card(r, marks, tags) for r in rows]


@route("GET", "/api/notes")
def list_notes(req):
    s = ready()
    with index.open() as c:
        rows = c.execute("SELECT id,path,title,mtime,size,words,preview FROM note ORDER BY mtime DESC LIMIT 5000").fetchall()
        items = cards(c, rows)
        tags = [{"tag": r["name"], "count": r["n"]} for r in c.execute("SELECT MIN(name) AS name, COUNT(*) AS n FROM tag GROUP BY tag ORDER BY n DESC, tag LIMIT 500")]
    return {"root": index.root, "items": items, "tags": tags, "folders": s["folders"], "left": s["left"], "total": s["total"],
            "partial": not s["whole"], "engine": "fts5" if index.fts else "plain"}


@route("GET", "/api/notes/search")
def search_notes(req):
    with index.open() as c:
        rows = index.search(c, req.q("q") or "")
        return {"items": [dict(card, snippet=r["snippet"]) for card, r in zip(cards(c, rows), rows)]}


def in_library(raw):
    path = text_path(raw)
    if not fs.inside(path, index.root):
        raise ApiError(400, "outside", "That file is not in your Notes folder.")
    return path


def context(body, target_line):
    return " ".join(body[body.rfind("\n", 0, target_line) + 1:].split("\n", 1)[0].split())[:200]


def points_at(c, body, src, path):
    """(match, is_wiki) for every link in body that leads to path."""
    clean = mask(body)
    for m in WIKI.finditer(clean):
        if m.group(1).strip() and index.resolve(c, m.group(1), src) == path:
            yield m, True
    for m in LINK.finditer(clean):
        rel = local_link(m.group(2))
        if rel and os.path.normpath(os.path.join(os.path.dirname(src), rel)) == path:
            yield m, False


@route("GET", "/api/notes/info")
def note_info(req):
    """Tags, links out with where they lead, and links in with the line they are on."""
    path = in_library(req.q("path"))
    index.touch(path)
    with index.open() as c:
        r = c.execute("SELECT * FROM note WHERE path=?", (path,)).fetchone()
        if not r:
            raise ApiError(404, "not_found", "This note is no longer there.")
        out = {}
        for m in WIKI.finditer(mask(r["body"])):
            t = m.group(1).strip()
            if t and key(t) not in out:
                out[key(t)] = {"target": t, "path": index.resolve(c, t, path)}
        back = []
        for p, title, body in index.incoming(c, path):
            if p != path:
                hits = [context(body, m.start()) for m, _ in points_at(c, body, p, path)]
                back.append({"path": p, "title": title, "count": len(hits), "text": hits[0] if hits else ""})
        return {"card": cards(c, [r])[0], "links": list(out.values()), "backlinks": back}


@route("GET", "/api/notes/resolve")
def resolve_link(req):
    with index.open() as c:
        return {"path": index.resolve(c, req.q("target") or "", fs.resolve(req.q("from") or index.root))}


@route("POST", "/api/notes/mark")
def mark(req):
    path = in_library(req.arg("path"))
    with db.connect() as c:
        c.execute("INSERT OR IGNORE INTO pos_note_marks(path) VALUES(?)", (path,))
        for k in ("fav", "pin"):
            if k in req.json:
                c.execute("UPDATE pos_note_marks SET %s=? WHERE path=?" % k, (int(req.arg(k, bool)), path))
        c.execute("DELETE FROM pos_note_marks WHERE fav=0 AND pin=0")


def encode_link(rel):
    return quote(rel, safe="/!$&'*+,;=:@-._~")


def edit_file(path, change):
    """Rewrite one file through change(text). None: nothing to do. False: it changed meanwhile, so it was left alone."""
    got = slurp(path)
    if not got or got[1].st_size > fs.MAX_EDIT:
        return False
    data, st = got
    text, enc = decode(data)
    new = change(text)
    if new == text:
        return None
    try:
        out = new.encode(enc)
    except UnicodeEncodeError:
        return False
    with fs._write_lock:
        try:
            if fs.etag(os.stat(path)) != fs.etag(st) or not os.access(path, os.W_OK):
                return False
            fs.atomic_write(path, out, st.st_mode & 0o7777)
        except FileNotFoundError:
            return False
    try:
        history(path, got, slurp(path), False)
    except (OSError, sqlite3.Error):
        pass
    touched(path)
    return True


def replace_spans(text, spans):
    for a, b, new in sorted(spans, reverse=True):
        text = text[:a] + new + text[b:]
    return text


@route("GET", "/api/notes/incoming")
def incoming_links(req):
    s = ready(20)
    path = in_library(req.q("path"))
    with index.open() as c:
        rows = [(p, t, sum(1 for _ in points_at(c, b, p, path))) for p, t, b in index.incoming(c, path)]
    return {"items": [{"path": p, "title": t, "count": n} for p, t, n in rows if n], "links": sum(r[2] for r in rows), "left": s["left"]}


@route("POST", "/api/notes/rename")
def rename_note(req):
    """Rename or move a note. With update=true, links that led to it are rewritten, file by file,
    and only in files that did not change while this ran. Each changed file gets a revision."""
    src = in_library(req.arg("path"))
    dst = fs.target(req.arg("to"))
    if not dst.lower().endswith(EXTS):
        raise ApiError(400, "bad_name", "Notes end in .md or .txt.")
    left = ready(20)["left"] if req.json.get("update") else 0
    plans, kept = {}, {}      # kept: links to another note that already has the new name must go on leading there
    if req.json.get("update"):
        with index.open() as c:
            new = key(stem(dst))
            for r in c.execute("SELECT DISTINCT note.path FROM link JOIN note ON note.id=link.note WHERE kind='w' AND target IN (?,?,?)", (new, new + ".md", new + ".txt")).fetchall():
                to = index.resolve(c, new, r["path"])
                if to and to != src:
                    kept[r["path"]] = to
            for p, _, body in index.incoming(c, src):
                plans[p] = [m.group(1).strip() for m, wiki in points_at(c, body, p, src) if wiki]
    fs.move(Call(**{"from": src, "to": dst}))
    carry(src, dst)
    touched(src)
    touched(dst)
    out = {"path": dst, "files": 0, "links": 0, "skipped": [], "left": left}
    if req.json.get("title"):       # the heading was the old name, so it follows
        def retitle(text):
            m = re.search(r"^#[ \t]+(\S.*)$", mask(text), re.M)
            end = m.start(1) + len(m.group(1).rstrip(" \t\r")) if m else 0
            return text[:m.start(1)] + stem(dst) + text[end:] if m and text[m.start(1):end] == stem(src) else text
        edit_file(dst, retitle)
    if not req.json.get("update"):
        return out
    with index.open() as c:
        inside = fs.inside(dst, index.root)
        def exact(path):
            r = os.path.splitext(os.path.relpath(path, index.root))[0]
            return r if "/" in r else "/" + r
        name, rel = stem(dst), exact(dst)
        for p in [dst] + [x for x in dict.fromkeys(list(plans) + list(kept)) if x != src]:
            me, old_dir = p == dst, os.path.dirname(src if p == dst else p)
            wikis = {key(t) for t in plans.get(src if me else p, [])}
            short = inside and index.resolve(c, name, p) == dst
            count = [0]

            def change(text):
                clean, spans, count[0] = mask(text), [], 0
                for m in WIKI.finditer(clean):
                    t = m.group(1).strip()
                    other = kept.get(src if me else p)
                    if other and key(re.sub(r"\.(md|txt)$", "", t, flags=re.I)) == key(name):
                        if index.resolve(c, t, p) != other:
                            spans.append((m.start(1), m.end(1), exact(other)))
                        continue
                    if key(t) not in wikis or key(t) == key(name) and short:
                        continue
                    if key(re.sub(r"\.(md|markdown|txt)$", "", t.split("/")[-1], flags=re.I)) != key(stem(src)):
                        if index.resolve(c, t, p) == dst:
                            continue        # written as the title or an alias, and still leads there
                    spans.append((m.start(1), m.end(1), name if short else rel))
                for m in LINK.finditer(clean):
                    r = local_link(m.group(2))
                    if not r:
                        continue
                    full = os.path.normpath(os.path.join(old_dir, r))
                    if full != src and (not me or old_dir == os.path.dirname(dst)):
                        continue            # only a note that moved needs its own links re-aimed
                    raw = m.group(2).strip("<>")
                    tail = raw[len(re.split(r"[#?]", raw)[0]):]
                    to = os.path.relpath(dst if full == src else full, os.path.dirname(p))
                    if to != os.path.normpath(r):
                        spans.append((m.start(2), m.end(2), encode_link(to) + tail))
                count[0] = len(spans)
                return replace_spans(text, spans)
            done = edit_file(p, change)
            if done:
                out["files"] += 1
                out["links"] += count[0]
            elif done is False:
                out["skipped"].append(p)
    return out


def safe_name(title):
    s = re.sub(r'[/\\\0-\x1f:*?"<>|#^\[\]]+', "-", unicodedata.normalize("NFC", title)).strip(". -")
    while len(s.encode()) > 180:
        s = s[:-1]
    return s or "Untitled"


def create(folder, title, text):
    os.makedirs(folder, exist_ok=True)
    n = 1
    while True:
        path = os.path.join(folder, safe_name(title) + ("" if n == 1 else " %d" % n) + ".md")
        try:
            with open(path, "x", encoding="utf-8") as f:
                f.write(text)
            touched(path)
            return path
        except FileExistsError:
            n += 1


@route("POST", "/api/notes/create")
def create_note(req):
    """A new note with a free name. The folder is inside the library and is made when needed."""
    title = " ".join(req.arg("title").split())[:200] or "Untitled"
    folder = fs.resolve(os.path.join(index.root, str(req.json.get("folder") or "")))
    if not fs.inside(folder, index.root):
        raise ApiError(400, "outside", "Notes are kept in Documents/Notes.")
    text = req.json.get("text")
    return {"path": create(folder, title, text if isinstance(text, str) else "# %s\n\n" % title)}


@route("POST", "/api/notes/folder")
def new_folder(req):
    path = fs.resolve(os.path.join(index.root, req.arg("name").strip().strip("/")))
    if not fs.inside(path, index.root) or path == index.root or "/." in path[len(index.root):]:
        raise ApiError(400, "bad_name", "Choose a folder name without dots or slashes at the start.")
    os.makedirs(path, exist_ok=True)
    return {"rel": os.path.relpath(path, index.root)}


def day(raw):
    """The date comes from the browser: iSH often runs on UTC."""
    try:
        return date.fromisoformat(str(raw)).isoformat()
    except ValueError:
        raise ApiError(400, "bad_value", "Dates look like 2026-12-31.")


def daily_path(d):
    path = os.path.join(index.root, "Daily", d + ".md")
    if not os.path.lexists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            with open(path, "x", encoding="utf-8") as f:
                f.write("# %s\n\n" % d)
        except FileExistsError:
            pass
        touched(path)
    return fs.resolve(path)


@route("POST", "/api/notes/daily")
def daily(req):
    return {"path": daily_path(day(req.arg("date")))}


@route("POST", "/api/notes/capture")
def capture(req):
    """Save a thought: as its own note, or at the end of the inbox or today's note."""
    text = req.arg("text").replace("\r\n", "\n").strip()
    if not text:
        raise ApiError(400, "missing", "Write something first.")
    d, to = day(req.arg("date")), req.json.get("to") or "inbox"
    clock = req.json.get("time") or ""
    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", clock):
        clock = ""
    if to == "new":
        first = text.split("\n")[0].lstrip("# ").strip() or "Untitled"
        return {"path": create(index.root, first[:60], text + "\n")}
    if to == "daily":
        path = daily_path(d)
    else:
        path = os.path.join(index.root, "Inbox.md")
        os.makedirs(index.root, exist_ok=True)
        if not os.path.lexists(path):
            try:
                with open(path, "x", encoding="utf-8") as f:
                    f.write("# Inbox\n")
            except FileExistsError:
                pass
        path = fs.resolve(path)
    head = "## %s\n\n" % " ".join(x for x in (d if to != "daily" else "", clock) if x) if clock or to != "daily" else ""
    for _ in range(5):          # the file may be written by something else at the same moment
        done = edit_file(path, lambda old: old + ("" if not old or old.endswith("\n\n") else "\n" if old.endswith("\n") else "\n\n") + head + text + "\n")
        if done:
            return {"path": path}
    raise ApiError(409, "changed", "The note could not be added to. Your text is still here; try again.")


@route("PUT", "/api/notes/import")
def import_zip(req):
    """Unpack a ZIP of notes into a new folder. Nothing existing is touched."""
    name = safe_name(stem(re.sub(r"\.zip$", "", req.q("name") or "Imported", flags=re.I)))
    if req.length > 200 * 1024 * 1024:
        raise ApiError(413, "too_large", "Imports are limited to 200 MB.")
    fd, tmp = tempfile.mkstemp(dir=config.RUN, prefix="zip-")
    made, skipped, total = 0, 0, 0
    folder = None
    try:
        with os.fdopen(fd, "wb") as f:
            left = req.length
            while left:
                chunk = req.h.read_body(min(65536, left))
                if not chunk:
                    raise ApiError(400, "incomplete", "The upload was interrupted. Nothing was imported.")
                f.write(chunk)
                left -= len(chunk)
        try:
            z = zipfile.ZipFile(tmp)
        except zipfile.BadZipFile:
            raise ApiError(400, "bad_zip", "That is not a readable ZIP file.")
        with z:
            infos = z.infolist()
            if len(infos) > 5000:
                raise ApiError(413, "too_large", "That ZIP has more than 5,000 entries. Unpack it in the Terminal instead.")
            good = []
            for i in infos:
                parts = [p for p in i.filename.replace("\\", "/").split("/") if p not in ("", ".")]
                if i.is_dir():
                    continue
                bad = i.filename.startswith("/") or not parts or any(p == ".." or p.startswith(".") or "\0" in p or len(p.encode("utf-8", "replace")) > 200 for p in parts) or parts[0] == "__MACOSX"
                kind = os.path.splitext(parts[-1])[1].lower() if parts else ""
                ok = kind in EXTS and i.file_size <= fs.MAX_EDIT or kind in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".pdf", ".csv") and i.file_size <= 25 * 1024 * 1024
                if bad or not ok or (i.external_attr >> 28) == 0o12 or i.flag_bits & 1:     # link, or encrypted
                    skipped += 1
                    continue
                good.append((i, parts))
                total += i.file_size
            if total > 300 * 1024 * 1024 or total > shutil.disk_usage(config.DATA).free:
                raise ApiError(413, "too_large", "The unpacked files would not fit.")
            if not any(p[-1].lower().endswith(EXTS) for _, p in good):
                raise ApiError(400, "nothing", "There are no Markdown or text files in that ZIP.")
            top = {p[0] for _, p in good}
            if len(top) == 1 and all(len(p) > 1 for _, p in good):
                name, good = safe_name(top.pop()), [(i, p[1:]) for i, p in good]
            os.makedirs(index.root, exist_ok=True)
            folder = os.path.join(index.root, fs.free_name(index.root, name))
            os.mkdir(folder)
            for i, parts in good:
                dst = os.path.join(folder, *parts)
                try:
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    with z.open(i) as a, open(dst, "xb") as b:
                        size = 0
                        for chunk in iter(lambda: a.read(65536), b""):
                            size += len(chunk)
                            if size > i.file_size:
                                raise ApiError(400, "bad_zip", "That ZIP does not match its own contents list.")
                            b.write(chunk)
                    made += 1
                except (FileExistsError, NotADirectoryError, zipfile.BadZipFile, zlib.error, NotImplementedError):
                    skipped += 1
    except BaseException:
        if folder:
            shutil.rmtree(folder, ignore_errors=True)
        raise
    finally:
        os.unlink(tmp)
    return {"made": made, "skipped": skipped, "folder": folder, "rel": os.path.relpath(folder, index.root)}


@route("GET", "/api/notes/bundle")
def bundle(req):
    """Texts for a one-file export, about 1 MB at a time. Pass the last rel back as after."""
    after, under = req.q("after") or "", key(req.q("folder") or "")
    out, size, more = [], 0, False
    if not after:
        ready(20)
    with index.open() as c:
        for r in c.execute("SELECT path,title,body,size FROM note WHERE path>? ORDER BY path", (after and os.path.join(index.root, after),)):
            rel = os.path.relpath(r["path"], index.root)
            if under and not key(rel).startswith(under + "/"):
                continue
            if size > MAX_INDEX:
                more = True
                break
            out.append({"path": r["path"], "rel": rel, "title": r["title"], "text": r["body"], "cut": r["size"] > MAX_INDEX})
            size += len(r["body"])
    return {"items": out, "more": more}
