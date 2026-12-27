"""Backup and restore.

A backup is one ordinary ZIP with a manifest.json that lists every file with its size and SHA-256:

  settings/desktop.json        database/pocketos.sqlite      apps/<id>/...
  data/<folder>/...            home/<path in the home folder>   outside/<absolute path>

Session keys, the PIN and everything under run/ are never read, so they cannot end up in one.
A backup that is being restored is hostile until proven otherwise: names, sizes and hashes are
checked, nothing on the phone is replaced unless the person chose it, and what is replaced goes
to the trash or into a safety copy first.
"""
import json
import os
import re
import shutil
import sqlite3
import stat
import sys
import threading
import time

from . import ROOT, VERSION, archive, config, db, fs, servers
from .archive import MB, begin_part, end_part, human, start_job
from .web import ApiError, Stream, route

FORMAT = 1
FOLDER = os.path.join(config.HOME, "Backups")
MAX_FILES = 50000
MAX_INDEX = 16 * MB
MAX_MANIFEST = 32 * MB
SETTINGS = ("desktop.json", "config.json", "servers.json", "media.json")
WORK = ("Investigations", "LearningLab", "Music/Projects", "Apps")     # what the other apps keep in the home folder
PRIVATE = {"run", "trash", "logs", "backups", "apps", "pkg", "thumbs", "undo"}          # inside ~/.pocketos
SECRET = re.compile(r"(?i)session|secret|token|password|\bpin\b|\.key$|\.pem$")
SKIP = {"node_modules", "__pycache__", ".venv", ".cache", ".mypy_cache", ".pytest_cache", ".tox"}
SECTIONS = {"settings": "Settings", "database": "Database", "apps": "Installed apps", "data": "Other POCKET OS data",
            "documents": "Documents", "notes": "Notes", "projects": "Projects", "work": "Cases, lessons, music and app projects", "files": "Files"}
KINDS = {"everything": "Everything", "settings": "Settings", "database": "Database", "projects": "Projects", "files": "Files", "safety": "Safety copy"}


def folder():
    os.makedirs(FOLDER, exist_ok=True)
    return FOLDER


# -- create ----------------------------------------------------------------
def is_env(path):
    return os.path.exists(os.path.join(path, "pyvenv.cfg"))


def zip_name(path):
    if fs.inside(path, config.HOME):
        return "home/" + os.path.relpath(path, config.HOME)
    return "outside" + path


def known_projects():
    with db.connect() as c:
        return [dict(r) for r in c.execute("SELECT name, description, path FROM pos_projects ORDER BY name")]


def collect(job, kind, projects=(), files=()):
    """[(section, real path, name in the ZIP)], and what is left out and why."""
    out, left, seen, nleft = [], [], set(), 0

    def leave(name, why):
        nonlocal nleft
        nleft += 1
        if len(left) < 100:
            left.append({"name": fs.clean(name), "why": why})

    def add(section, top, naming):
        for full, rel, st in archive.tree(top, job, skip=SKIP, skip_dir=is_env):
            if full in seen or fs.inside(full, FOLDER) or fs.inside(full, os.path.join(config.HOME, "pocketos-backups")) or os.path.basename(full).startswith(".pocket-part-"):
                continue
            if stat.S_ISREG(st.st_mode):
                seen.add(full)
                out.append((section, full, naming(full), st.st_size))
                if len(out) > MAX_FILES:
                    raise ApiError(413, "too_many", "That is over %d files. Back up fewer folders at a time." % MAX_FILES)
            elif not stat.S_ISDIR(st.st_mode):
                leave(naming(full), "a link" if stat.S_ISLNK(st.st_mode) else "a device or pipe")
    if kind in ("everything", "settings", "safety"):
        for n in SETTINGS:
            p = os.path.join(config.DATA, n)
            if os.path.isfile(p):
                out.append(("settings", p, "settings/" + n, os.path.getsize(p)))
    if kind == "everything":
        for n in sorted(os.listdir(config.APPS)):
            if not n.startswith(".") and os.path.isfile(os.path.join(config.APPS, n, "manifest.json")):
                walk_private(os.path.join(config.APPS, n), "apps/" + n, "apps", out)
        for n in sorted(os.listdir(config.DATA)):
            if n not in PRIVATE and not n.startswith(".") and not SECRET.search(n) and os.path.isdir(os.path.join(config.DATA, n)):
                walk_private(os.path.join(config.DATA, n), "data/" + n, "data", out)
        for section, name in (("documents", "Documents"), ("notes", "Notes")):
            if os.path.isdir(os.path.join(config.HOME, name)):
                add(section, os.path.join(config.HOME, name), zip_name)
        projects = [p["path"] for p in known_projects()] + [os.path.join(config.HOME, "Projects")]
    for p in projects:
        if os.path.isdir(p):
            add("projects", os.path.realpath(p), zip_name)
        elif kind != "everything":
            raise ApiError(404, "not_found", "The project folder %s no longer exists." % p)
    for name in WORK if kind == "everything" else ():
        if os.path.isdir(os.path.join(config.HOME, name)):
            add("work", os.path.join(config.HOME, name), zip_name)
    for p in files:
        add("files", p, zip_name)
    return out, left, nleft


def walk_private(top, name, section, out):
    """Files in POCKET OS's own folder, which archive.tree() refuses to enter."""
    for base, dirs, files in os.walk(top):
        dirs[:] = sorted(d for d in dirs if not SECRET.search(d) or section == "apps")
        for n in sorted(files):
            p = os.path.join(base, n)
            if stat.S_ISREG(os.lstat(p).st_mode) and (section == "apps" or not SECRET.search(n)):
                out.append((section, p, os.path.join(name, os.path.relpath(p, top)), os.path.getsize(p)))


def copy_database(dest):
    src, out = sqlite3.connect(db.PATH, timeout=30), sqlite3.connect(dest)
    try:
        src.backup(out)       # a consistent copy even while the desktop is writing
    finally:
        out.close()
        src.close()


def create(job, kind, projects=(), files=(), auto=False):
    """Write, verify, and only then give the backup its real name."""
    import zipfile
    if kind not in KINDS:
        raise ApiError(400, "bad_value", "Unknown kind of backup.")
    job.note = "Listing files"
    items, left, nleft = collect(job, kind, projects, files)
    where = folder()
    with_db = kind in ("everything", "database", "safety")
    size = sum(i[3] for i in items) + (os.path.getsize(db.PATH) if with_db else 0)
    if not items and not with_db:
        raise ApiError(400, "empty", "There is nothing to back up in that.")
    archive.need_space(where, size // 2)
    job.total = size * 2         # written once, read back once
    tmp, copy = begin_part(where), None
    entries, sections, written = [], {}, 0

    def tick(n, note=None):
        nonlocal written
        written += n
        if written > 16 * MB:
            written = 0
            archive.need_space(where, 0)
        job.tick(n, note)
    try:
        with open(tmp, "wb") as raw:
            with zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
                if with_db:
                    copy = begin_part(config.RUN)
                    copy_database(copy)
                    items.insert(0, ("database", copy, "database/pocketos.sqlite", os.path.getsize(copy)))
                names = set()
                for section, full, name, _ in items:
                    name = fs.clean(name)
                    if name in names:
                        nleft += 1
                        left.append({"name": name, "why": "its name can't be told apart from another one"})
                        continue
                    try:
                        real, sha = archive.zip_add(z, full, name, tick)
                    except (PermissionError, FileNotFoundError) as e:
                        nleft += 1
                        if len(left) < 100:
                            left.append({"name": name, "why": e.strerror or "could not be read"})
                        continue
                    names.add(name)
                    entries.append({"path": name, "size": real, "sha256": sha, "mtime": int(os.path.getmtime(full)), "section": section})
                    s = sections.setdefault(section, {"files": 0, "size": 0})
                    s["files"] += 1
                    s["size"] += real
                manifest = {"app": "pocketos", "format": FORMAT, "version": VERSION, "created": int(time.time()), "kind": kind, "auto": auto, "home": config.HOME,
                            "sections": sections, "migrations": [n for n, _ in db.MIGRATIONS] if with_db else [], "projects": [p for p in known_projects() if zip_name(p["path"]) and any(e["section"] == "projects" for e in entries)],
                            "left_out": left, "nleft": nleft, "files": entries}
                z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=True))
            raw.flush()
            os.fsync(raw.fileno())
        job.note = "Reading it back"
        res = verify(job, tmp)
        if not res["ok"]:
            raise ApiError(500, "verify", "The backup did not read back correctly, so it was not kept. The storage may be failing.")
        os.chmod(tmp, 0o600)
        name = "pocketos-%s-%s.zip" % ("auto" if auto else "before-restore" if kind == "safety" else kind, time.strftime("%Y%m%d-%H%M%S"))
        dst = archive.place(tmp, where, name)
        return {"name": os.path.basename(dst), "path": dst, "size": os.path.getsize(dst), "files": len(entries), "left_out": left, "nleft": nleft, "sections": sections}
    finally:
        end_part(tmp)
        if copy:
            end_part(copy)


# -- read and check ---------------------------------------------------------
def refuse(text):
    return ApiError(400, "bad_backup", text)


def load(path):
    """(open ZipFile, manifest). Every name and size is checked here, before anything uses them."""
    z = archive.open_zip(path, MAX_INDEX, MAX_FILES + 10)
    try:
        infos = {}
        for i in z.infolist():
            if i.filename in infos:
                raise refuse("This backup lists the same file twice, so it can't be trusted.")
            infos[i.filename] = i
        info = infos.pop("manifest.json", None)
        if not info:
            raise refuse("This ZIP is not a POCKET OS backup: it has no manifest. To unpack it, use Files.")
        if info.file_size > MAX_MANIFEST:
            raise refuse("The list of contents in this backup is impossibly large.")
        with z.open(info) as f:
            raw = f.read(MAX_MANIFEST + 1)
        try:
            m = json.loads(raw.decode("utf-8")) if len(raw) <= MAX_MANIFEST else None
        except ValueError:
            m = None
        if not isinstance(m, dict) or m.get("app") != "pocketos" or not isinstance(m.get("format"), int) or not isinstance(m.get("files"), list):
            raise refuse("This ZIP is not a POCKET OS backup, or its manifest is damaged.")
        if m["format"] > FORMAT:
            raise refuse("This backup was made by a newer version of POCKET OS (%s). Update POCKET OS first." % str(m.get("version"))[:20])
        for key, kind in (("version", str), ("created", int), ("kind", str), ("sections", dict)):
            if not isinstance(m.get(key), kind):
                raise refuse("The manifest of this backup is damaged.")
        if m["kind"] not in KINDS:
            raise refuse("This is a kind of backup that this version does not know.")
        listed = set()
        for e in m["files"]:
            ok = isinstance(e, dict) and isinstance(e.get("path"), str) and isinstance(e.get("size"), int) and e["size"] >= 0 and \
                re.match(r"^[0-9a-f]{64}$", str(e.get("sha256"))) and e.get("section") in SECTIONS and isinstance(e.get("mtime"), int) and 0 <= e["mtime"] < 2 ** 33
            if not ok or not fits(e):
                raise refuse("This backup contains an entry that is not allowed: %s" % (str(e.get("path"))[:100] if isinstance(e, dict) else "?"))
            i = infos.get(e["path"])
            if not i or e["path"] in listed or i.file_size != e["size"] or i.flag_bits & 1:
                raise refuse("The contents of this backup do not match its own list (%s)." % e["path"][:100])
            listed.add(e["path"])
        extra = [n for n in infos if n not in listed and not n.endswith("/")]
        if extra:
            raise refuse("This backup contains files that its list does not mention, such as %s." % extra[0][:100])
        return z, m
    except (archive.errors()) as e:
        z.pocket_file.close()
        raise archive.damaged(str(e)[:100])
    except BaseException:
        z.pocket_file.close()
        raise


def fits(e):
    """Whether a path is one that a backup may contain, and matches the section it claims."""
    p = e["path"]
    try:
        parts = archive.safe_parts(p)
    except ApiError:
        return False
    if "/".join(parts) != p or len(parts) < 2 or "\n" in p:
        return False
    top, s = parts[0], e["section"]
    if s == "settings":
        return top == "settings" and len(parts) == 2 and parts[1] in SETTINGS
    if s == "database":
        return p == "database/pocketos.sqlite"
    if s == "apps":
        return top == "apps" and len(parts) > 2 and re.match(r"^[a-z0-9]+(\.[a-z0-9-]+)+$", parts[1])
    if s == "data":
        return top == "data" and len(parts) > 2 and parts[1] not in PRIVATE and not any(SECRET.search(x) for x in parts)
    if s in ("documents", "notes", "work"):       # a section must not smuggle files to other places
        homes = {"documents": ("Documents",), "notes": ("Notes",), "work": WORK}[s]
        return top == "home" and any("/".join(parts[1:]).startswith(w + "/") for w in homes)
    return top in ("home", "outside")


def content(z, name, tick=None):
    with z.open(name) as f:
        while True:
            chunk = f.read(archive.CHUNK)
            if not chunk:
                return
            if tick:
                tick(len(chunk))
            yield chunk


def verify(job, path):
    """Read every byte and compare it with the manifest."""
    import hashlib
    z, m = load(path)
    bad = []
    with z.pocket_file, z:
        for e in m["files"]:
            sha, size = hashlib.sha256(), 0
            try:
                for chunk in content(z, e["path"], lambda n: job.tick(n, e["path"])):
                    size += len(chunk)
                    if size > e["size"]:
                        break
                    sha.update(chunk)
                if size != e["size"] or sha.hexdigest() != e["sha256"]:
                    bad.append(e["path"])
            except archive.errors() + (OSError,):
                bad.append(e["path"])
    return {"ok": not bad, "bad": bad[:100], "nbad": len(bad), "files": len(m["files"]), "size": sum(e["size"] for e in m["files"])}


# -- list ------------------------------------------------------------------
_cache = {}


def describe(name):
    path = os.path.join(FOLDER, name)
    st = os.stat(path)
    key = (path, fs.etag(st))
    if key not in _cache:
        row = {"error": None}
        try:
            z, m = load(path)
            with z.pocket_file, z:
                row.update(kind=m["kind"], label=KINDS[m["kind"]], auto=m.get("auto") is True, created=m["created"], version=m["version"][:20], files=len(m["files"]),
                           sections=[{"id": s, "name": SECTIONS[s], "files": n, "size": b} for s, (n, b) in totals(m).items()],
                           left_out=[x for x in m.get("left_out", []) if isinstance(x, dict)][:100] if isinstance(m.get("left_out"), list) else [],
                           nleft=m["nleft"] if isinstance(m.get("nleft"), int) else 0, content=sum(e["size"] for e in m["files"]))
        except ApiError as e:
            row["error"] = e.message
        except OSError as e:
            row["error"] = e.strerror or "It could not be read."
        if len(_cache) > 100:
            _cache.clear()
        _cache[key] = row
    return dict(_cache[key], name=name, path=path, size=st.st_size, mtime=st.st_mtime)


def totals(m):
    out = {}
    for e in m["files"]:
        n, b = out.get(e["section"], (0, 0))
        out[e["section"]] = (n + 1, b + e["size"])
    return {s: out[s] for s in SECTIONS if s in out}


def list_backups():
    if not os.path.isdir(FOLDER):
        return []
    rows = [describe(n) for n in os.listdir(FOLDER) if n.lower().endswith(".zip") and not n.startswith(".") and os.path.isfile(os.path.join(FOLDER, n))]
    return sorted(rows, key=lambda r: -(r.get("created") or r["mtime"]))


def snapshots():
    out = []
    for base, where in ((config.BACKUPS, "Made automatically before an update"), (os.path.join(config.HOME, "pocketos-backups"), "Made by the installer")):
        for n in os.listdir(base) if os.path.isdir(base) else []:
            p = os.path.join(base, n)
            if n.endswith((".sqlite", ".db")) and stat.S_ISREG(os.lstat(p).st_mode):
                st = os.stat(p)
                text = "Made before a restore" if n.startswith("db-before-restore") else where
                out.append({"id": ("auto:" if base == config.BACKUPS else "installer:") + n, "name": n, "about": text, "size": st.st_size, "mtime": st.st_mtime})
    return sorted(out, key=lambda r: -r["mtime"])


def named(name):
    """The path of one backup in ~/Backups."""
    fs.check_name(name if isinstance(name, str) else "")
    p = os.path.join(FOLDER, name)
    if not os.path.lexists(p) or not stat.S_ISREG(os.lstat(p).st_mode):
        raise ApiError(404, "not_found", "That backup is no longer in ~/Backups.")
    return p


# -- restore: databases ----------------------------------------------------
def check_db(path):
    """Refuse anything that is not a healthy POCKET OS database of this version or older."""
    with open(path, "rb") as f:
        if f.read(16) != b"SQLite format 3\0":
            raise refuse("The database in it is not an SQLite database.")
    c = sqlite3.connect(path)
    try:
        c.execute("PRAGMA trusted_schema=OFF")
        if [r[0] for r in c.execute("PRAGMA integrity_check(5)")] != ["ok"]:
            raise refuse("The database in it is damaged, so it was not used.")
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not tables & {"pos_migrations", "pos_projects"} and not {"tasks", "notes"} <= tables:
            raise refuse("That database does not belong to POCKET OS.")
        done = {r[0] for r in c.execute("SELECT name FROM pos_migrations")} if "pos_migrations" in tables else set()
        strange = done - {n for n, _ in db.MIGRATIONS}
        if strange:
            raise refuse("That database was used by a newer version of POCKET OS (%s). Update POCKET OS first." % sorted(strange)[0][:40])
        rows = {}
        for t in ("pos_projects", "tasks", "notes", "pos_apps"):
            if t in tables:
                rows[t] = c.execute("SELECT COUNT(*) FROM " + t).fetchone()[0]
        return {"migrations": sorted(done), "rows": rows, "pending": [n for n, _ in db.MIGRATIONS if n not in done]}
    except sqlite3.DatabaseError:
        raise refuse("The database in it is damaged, so it was not used.")
    finally:
        c.close()


_known = None


def own_schema():
    """The triggers and views that POCKET OS itself makes: {name: SQL}."""
    global _known
    if _known is None:
        c = sqlite3.connect(":memory:")
        c.isolation_level = None
        for _, fn in db.MIGRATIONS:
            fn(c)
        _known = {r[0]: r[1] for r in c.execute("SELECT name, sql FROM sqlite_master WHERE type IN ('trigger','view')")}
        c.close()
    return _known


def drop_foreign_code(path):
    """Triggers and views are code that would run later, inside the live database. Only our own stay."""
    c = sqlite3.connect(path, timeout=30)
    try:
        c.execute("PRAGMA trusted_schema=OFF")
        bad = [(r[0], r[1]) for r in c.execute("SELECT type, name, sql FROM sqlite_master WHERE type IN ('trigger','view')") if own_schema().get(r[1]) != r[2]]
        for kind, name in bad:
            c.execute('DROP %s "%s"' % (kind.upper(), name.replace('"', '""')))
        c.commit()
        return len(bad)
    finally:
        c.close()


def migrate(path):
    """Bring a private copy of an older database up to date, exactly as db.init() would."""
    c = sqlite3.connect(path, timeout=30)
    try:
        c.execute("CREATE TABLE IF NOT EXISTS pos_migrations (name TEXT PRIMARY KEY, at REAL NOT NULL)")
        c.commit()
        c.isolation_level = None
        done = {r[0] for r in c.execute("SELECT name FROM pos_migrations")}
        for name, fn in db.MIGRATIONS:
            if name not in done:
                c.execute("BEGIN IMMEDIATE")
                try:
                    fn(c)
                    c.execute("INSERT INTO pos_migrations VALUES(?,?)", (name, time.time()))
                    c.execute("COMMIT")
                except BaseException:
                    c.execute("ROLLBACK")
                    raise
    finally:
        c.close()


def keep_apps(path):
    """A database also says which apps are installed and what they may do. That must keep describing the
    app files that are on this phone now, so those rows stay as they are. A backup can neither switch an
    app on nor give it a permission."""
    c = sqlite3.connect(path, timeout=30)
    c.row_factory = sqlite3.Row
    try:
        cols = [r["name"] for r in c.execute("PRAGMA table_info(pos_apps)")]
        if not cols:
            return
        with db.connect() as live:
            now = {r["id"]: dict(r) for r in live.execute("SELECT * FROM pos_apps")}
        old = {r["id"]: dict(r) for r in c.execute("SELECT * FROM pos_apps")}
        with c:
            c.execute("DELETE FROM pos_apps")
            for aid, row in now.items():
                if aid in old and isinstance(old[aid].get("settings"), str):
                    row["settings"] = old[aid]["settings"]
                use = [k for k in row if k in cols]
                c.execute("INSERT INTO pos_apps(%s) VALUES(%s)" % (",".join(use), ",".join("?" * len(use))), [row[k] for k in use])
    finally:
        c.close()


def use_database(part):
    """Put a checked private copy in place of the live database.

    SQLite's backup API writes it as one transaction in the same file: requests that are running
    finish first, no restart is needed, and a power cut in the middle rolls back to the old content.
    """
    info = check_db(part)
    drop_foreign_code(part)
    migrate(part)
    keep_apps(part)
    check_db(part)
    saved = db.snapshot("before-restore")
    src, out = sqlite3.connect(part), sqlite3.connect(db.PATH, timeout=30)
    try:
        src.backup(out)
    finally:
        out.close()
        src.close()
    os.chmod(db.PATH, 0o600)
    c = sqlite3.connect(db.PATH)
    try:
        if c.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
            raise ApiError(500, "verify", "The restored database did not pass its check. The one from before is %s." % saved)
    finally:
        c.close()
    db.activity("backup", "Restored the database")
    return dict(info, saved=os.path.basename(saved))


# -- restore: settings -----------------------------------------------------
def use_settings(got):
    """desktop.json is replaced. Of the backend's own settings only harmless ones are taken: a backup must not
    be able to open more folders, move the port, or put a server on the Wi-Fi."""
    notes = []
    if isinstance(got.get("desktop.json"), dict) and len(json.dumps(got["desktop.json"])) <= 100000:
        config.write_json("desktop.json", got["desktop.json"])
        notes.append("Appearance and app settings were restored.")
    if isinstance(got.get("media.json"), dict):
        config.write_json("media.json", got["media.json"])
    if isinstance(got.get("config.json"), dict):
        cfg = config.load()
        if isinstance(got["config.json"].get("awake"), bool):
            cfg["awake"] = got["config.json"]["awake"]
            config.write_json("config.json", cfg)
        if [r for r in got["config.json"].get("roots") or [] if r not in (cfg.get("roots") or [])]:
            notes.append("Extra folders that Files may open were not restored. Add them again in config.json if you need them.")
    if isinstance(got.get("servers.json"), list):
        have, added = servers.load(), 0
        for s in got["servers.json"][:100]:
            try:
                item = dict(servers.clean({k: s.get(k) for k in ("name", "dir", "port", "cmd")}), lan=False)
            except (ApiError, AttributeError):
                continue
            if re.match(r"^[0-9a-f]{8}$", str(s.get("id"))) and not any(h["id"] == s["id"] or h["port"] == item["port"] for h in have):
                have.append(dict(item, id=s["id"]))
                added += 1
        if added:
            servers.save(have)
            notes.append("%d servers were added to the list. None was started." % added)
    return notes


def read_settings(z, m):
    out = {}
    for e in m["files"]:
        if e["section"] == "settings" and e["size"] <= MB:
            raw = b"".join(content(z, e["path"]))
            try:
                out[e["path"][9:]] = json.loads(raw.decode("utf-8")) if fs.hashlib.sha256(raw).hexdigest() == e["sha256"] else None
            except ValueError:
                pass
    return out


# -- restore: files --------------------------------------------------------
def where(e):
    """(path on this phone, None), or (None, why it can't be restored)."""
    top, _, rel = e["path"].partition("/")
    try:
        if top == "data":
            p = os.path.join(config.DATA, rel)
            real = os.path.join(os.path.realpath(os.path.dirname(p)), os.path.basename(p))
            return (real, None) if fs.inside(real, config.DATA) else (None, "Its folder leads somewhere else.")
        p = fs.target(os.path.join(config.HOME, rel) if top == "home" else "/" + rel)
        if fs.inside(p, os.path.realpath(ROOT)):
            return None, "POCKET OS's own program files are never restored. Run the installer instead."
        return p, None
    except ApiError as err:
        if top == "outside" and err.code == "outside":       # that folder is not available on this phone
            return fs.target(os.path.join(config.HOME, "Restored", rel)), None
        return None, err.message


GIT_RUNS = re.compile(rb"(?i)fsmonitor|command|pager|editor|hookspath|askpass|textconv|helper|proxy|\[\s*(filter|diff|merge|alias|include|gpg|credential)")


def hidden(path, z=None):
    """Files such as ~/.profile, ~/.ssh and Git hooks can run commands or let people in, so they need a separate yes."""
    if path.startswith("home/.") or path.startswith("outside/") and "/." in path:
        return True
    if "/.git/" in path:
        if "/hooks/" in path:
            return not path.endswith(".sample")
        if path.endswith(("/config", "/config.worktree")):       # an ordinary one only names the remote
            try:
                with z.open(path) as f:
                    return bool(GIT_RUNS.search(f.read(256 * 1024)))
            except (AttributeError, KeyError, OSError, RuntimeError, ValueError):
                return True
        return False
    return any(p in (".ssh", ".vscode", ".envrc", ".direnv", ".husky") for p in path.split("/"))


def look(e, tick=None):
    """new, same, different, hidden or blocked: what restoring this file would meet."""
    dst, why = where(e)
    if why:
        return "blocked", None, why
    up = os.path.dirname(dst)
    while not os.path.lexists(up):
        up = os.path.dirname(up)
    if not os.path.isdir(up):
        return "blocked", dst, "“%s” is a file, not a folder." % os.path.basename(up)
    if not os.path.lexists(dst):
        return "new", dst, None
    st = os.lstat(dst)
    if stat.S_ISDIR(st.st_mode):
        return "blocked", dst, "A folder with this name is in the way."
    try:
        if stat.S_ISREG(st.st_mode) and st.st_size == e["size"] and archive.digest(dst, tick=tick) == e["sha256"]:
            return "same", dst, None
    except (OSError, ApiError):
        pass
    return "different", dst, None


def plan(job, path):
    """What restoring would do, without doing anything."""
    from . import apps
    z, m = load(path)
    out = {"name": os.path.basename(path), "kind": m["kind"], "created": m["created"], "version": m["version"], "sections": [], "different": [], "hidden": [], "blocked": [], "apps": []}
    with z.pocket_file, z:
        job.total = len(m["files"])
        count = {}
        for e in m["files"]:
            job.tick(1, e["path"])
            s = count.setdefault(e["section"], {"new": 0, "same": 0, "different": 0, "blocked": 0, "hidden": 0, "files": 0, "size": 0})
            s["files"] += 1
            s["size"] += e["size"]
            if e["section"] in ("settings", "database", "apps"):
                continue
            state, dst, why = look(e, lambda n: job.tick())
            if state == "new" and hidden(e["path"], z) or state == "different" and hidden(e["path"], z):
                s["hidden"] += 1
                if len(out["hidden"]) < 300:
                    out["hidden"].append({"path": e["path"], "to": dst})
                if state == "new":
                    continue
            s[state] += 1
            if state in ("different", "blocked") and len(out[state]) < 500:
                row = {"path": e["path"], "to": dst, "section": e["section"], "size": e["size"], "mtime": e["mtime"], "why": why}
                if state == "different":
                    st = os.lstat(dst)
                    row.update(now_size=st.st_size, now_mtime=st.st_mtime)
                out[state].append(row)
        out["sections"] = [dict(count[s], id=s, name=SECTIONS[s]) for s in SECTIONS if s in count]
        if "database" in count:
            part = begin_part(config.RUN)
            try:
                take(z, m, "database/pocketos.sqlite", part, job)
                out["database"] = check_db(part)
            except ApiError as err:
                out["database"] = {"error": err.message}
            finally:
                end_part(part)
        if "apps" in count:
            for aid in sorted({e["path"].split("/")[1] for e in m["files"] if e["section"] == "apps"}):
                stage = begin_part(config.RUN, is_dir=True)
                try:
                    take_app(z, m, aid, stage, job)
                    p = apps.install(stage)
                    out["apps"].append({k: p[k] for k in ("id", "name", "version", "installed", "older", "asks")})
                except (ApiError, OSError) as err:
                    out["apps"].append({"id": aid, "name": aid, "error": getattr(err, "message", None) or str(err)})
                finally:
                    end_part(stage)
    return out


def take(z, m, name, dst, job):
    """Write one entry to dst (a private part) and check it."""
    import hashlib
    e = next(x for x in m["files"] if x["path"] == name) if isinstance(name, str) else name
    sha, size = hashlib.sha256(), 0
    with open(dst, "wb") as f:
        for chunk in content(z, e["path"], lambda n: job.tick()):
            size += len(chunk)
            if size > e["size"]:
                break
            sha.update(chunk)
            f.write(chunk)
        f.flush()
        os.fsync(f.fileno())
    if size != e["size"] or sha.hexdigest() != e["sha256"]:
        raise refuse("“%s” is damaged in this backup." % e["path"][:100])


def take_app(z, m, aid, stage, job):
    n = 0
    for e in m["files"]:
        if e["section"] == "apps" and e["path"].split("/")[1] == aid:
            n += e["size"]
            if n > 60 * MB:
                raise refuse("The app %s is too large." % aid)
            dst = os.path.join(stage, *e["path"].split("/")[2:])
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            take(z, m, e, dst, job)


def beside(folder, name, sha):
    """A free name for a restored copy, or None when an identical one is already there."""
    stem, ext = os.path.splitext(name)
    n = 1
    while True:
        tail = " (restored%s)%s" % ("" if n == 1 else " %d" % n, ext)
        cand = os.path.join(folder, fs.shorten(stem, 255 - len(os.fsencode(tail))) + tail)
        if not os.path.lexists(cand):
            return cand
        try:
            if stat.S_ISREG(os.lstat(cand).st_mode) and archive.digest(cand) == sha:
                return None
        except (OSError, ApiError):
            pass
        n += 1


def settle(tmp, dst):
    """Give a finished part its name, only if nothing has that name."""
    try:
        os.link(tmp, dst)
        os.unlink(tmp)
        return
    except FileExistsError:
        raise ApiError(409, "exists", "Something appeared there while restoring.")
    except OSError:
        pass          # another file system, or one without hard links
    part = begin_part(os.path.dirname(dst))
    try:
        shutil.copyfile(tmp, part)
        shutil.copystat(tmp, part)
        try:
            os.close(os.open(dst, os.O_CREAT | os.O_EXCL))
        except FileExistsError:
            raise ApiError(409, "exists", "Something appeared there while restoring.")
        os.replace(part, dst)
        os.unlink(tmp)
    finally:
        end_part(part)


JOURNAL = "restore.json"


def interrupted():
    """The restore that was cut off, if any. Running it again is safe: finished files are identical and are skipped."""
    j = config.read_json(JOURNAL, None)
    if not isinstance(j, dict) or j.get("token") == archive.TOKEN and any(x.kind == "restore" and x.state == "running" for x in archive.JOBS.values()) or archive.is_pocket(j.get("pid")):
        return None
    return {k: j.get(k) for k in ("name", "done", "total", "at", "sections", "conflicts", "stage")}


def restore(job, path, sections, conflicts="keep", choices=None, with_hidden=False, app_ids=None):
    """Restore the chosen sections. conflicts is keep, beside or replace; choices overrides it per file."""
    from . import apps
    choices = choices or {}
    z, m = load(path)
    out = {"restored": 0, "same": 0, "kept": 0, "replaced": 0, "beside": 0, "failed": [], "nfailed": 0, "notes": [], "apps": [], "safety": None, "reload": False}

    def failed(name, why):
        out["nfailed"] += 1
        if len(out["failed"]) < 200:
            out["failed"].append({"path": name, "why": why})
    with z.pocket_file, z:
        files = [e for e in m["files"] if e["section"] in sections and e["section"] not in ("settings", "database", "apps")]
        need = sum(e["size"] for e in files)
        archive.need_space(config.HOME, need)
        job.total = max(1, len(files))
        log = {"name": os.path.basename(path), "at": time.time(), "pid": os.getpid(), "token": archive.TOKEN, "sections": sorted(sections), "conflicts": conflicts, "done": 0, "total": len(files), "stage": "starting"}
        config.write_json(JOURNAL, log)
        stage = begin_part(config.HOME, is_dir=True)
        try:
            if sections & {"settings", "database"}:
                job.note = "Making a safety copy"
                quiet = archive.Job("safety", "")
                out["safety"] = create(quiet, "safety")["name"]
            if "database" in sections:
                job.note = "Restoring the database"
                config.write_json(JOURNAL, dict(log, stage="database"))
                part = os.path.join(stage, "db")
                take(z, m, "database/pocketos.sqlite", part, job)
                res = use_database(part)
                os.unlink(part)
                out["notes"].append("The database was restored%s." % (" and updated to this version" if res["pending"] else ""))
                out["reload"] = True
            if "settings" in sections:
                config.write_json(JOURNAL, dict(log, stage="settings"))
                out["notes"] += use_settings(read_settings(z, m))
                out["reload"] = True
            if "apps" in sections:
                config.write_json(JOURNAL, dict(log, stage="apps"))
                for aid in sorted({e["path"].split("/")[1] for e in m["files"] if e["section"] == "apps"}):
                    if app_ids is not None and aid not in app_ids:
                        continue
                    d = os.path.join(stage, "app")
                    try:
                        os.mkdir(d)
                        take_app(z, m, aid, d, job)
                        with db.connect() as c:
                            was = c.execute("SELECT enabled, granted FROM pos_apps WHERE id=?", (aid,)).fetchone()
                        p = apps.install(d)
                        apps.install(d, [a["id"] for a in p["asks"]])
                        if was:         # a permission that was taken back stays taken back
                            had = json.loads(was["granted"])
                            with db.connect() as c:
                                c.execute("UPDATE pos_apps SET enabled=?, granted=? WHERE id=?", (was["enabled"], json.dumps([a["id"] for a in p["asks"] if a["id"] in had]), aid))
                        out["apps"].append("%s %s" % (p["name"], p["version"]))
                        out["reload"] = True
                    except (ApiError, OSError) as err:
                        failed("apps/" + aid, getattr(err, "message", None) or str(err))
                    finally:
                        shutil.rmtree(d, ignore_errors=True)
            log["stage"], saved = "files", time.monotonic()
            config.write_json(JOURNAL, log)
            for n, e in enumerate(files):
                job.tick(1, e["path"])
                if time.monotonic() - saved > 2:
                    saved = time.monotonic()
                    config.write_json(JOURNAL, dict(log, done=n))
                try:
                    one_file(z, m, e, stage, job, choices.get(e["path"]) or conflicts, with_hidden, out, failed)
                except ApiError as err:
                    failed(e["path"], err.message)
                except OSError as err:
                    failed(e["path"], err.strerror or str(err))
                    if err.errno == 28:
                        raise ApiError(507, "no_space", "The storage is full. %d of %d files were restored. Free some space and run it again: finished files are skipped." % (n, len(files)))
                except archive.errors():
                    failed(e["path"], "It is damaged in this backup.")
            if "projects" in sections:
                add_projects(m)
        except archive.Cancelled:
            config.write_json(JOURNAL, dict(log, done=job.done, stage="cancelled"))
            end_part(stage)
            done = out["restored"] + out["replaced"] + out["beside"]
            raise ApiError(409, "cancelled", "Stopped. %d files had already been restored and stay. Run it again to continue." % done)
        finally:
            end_part(stage)
    os.unlink(os.path.join(config.DATA, JOURNAL))
    return out


def one_file(z, m, e, stage, job, policy, with_hidden, out, failed):
    state, dst, why = look(e, lambda n: job.tick())
    if state == "blocked":
        return failed(e["path"], why)
    if state == "same":
        out["same"] += 1
        return
    if hidden(e["path"], z) and not with_hidden:
        out["kept"] += 1
        return
    if state == "different" and policy == "keep":
        out["kept"] += 1
        return
    if state == "different" and policy == "beside":
        dst = beside(os.path.dirname(dst), os.path.basename(dst), e["sha256"])
        if not dst:
            out["same"] += 1
            return
    tmp = os.path.join(stage, "file")
    take(z, m, e, tmp, job)
    os.chmod(tmp, ((z.getinfo(e["path"]).external_attr >> 16) & 0o777 or 0o644) | 0o600)
    os.utime(tmp, (e["mtime"], e["mtime"]))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if state == "different" and policy == "replace":
        if fs.inside(dst, config.DATA):       # the trash is only for your own files
            os.rename(dst, os.path.join(config.BACKUPS, "replaced-%d-%s" % (time.time_ns() // 1000, os.path.basename(dst)[-120:])))
        else:
            fs.trash(dst)
        settle(tmp, dst)
        out["replaced"] += 1
        return
    settle(tmp, dst)
    out["beside" if state == "different" else "restored"] += 1


def add_projects(m):
    """Put restored project folders back in the Projects list."""
    for p in m.get("projects") if isinstance(m.get("projects"), list) else []:
        if not isinstance(p, dict) or not isinstance(p.get("path"), str):
            continue
        try:
            path = p["path"]
            if isinstance(m.get("home"), str) and fs.inside(path, m["home"]):       # another phone may have another home folder
                path = os.path.join(config.HOME, os.path.relpath(path, m["home"]))
            path = fs.resolve(path)
        except ApiError:
            continue
        if os.path.isdir(path):
            with db.connect() as c:
                c.execute("INSERT OR IGNORE INTO pos_projects(name,description,path,created_at,opened_at) VALUES(?,?,?,?,?)",
                          (str(p.get("name"))[:200], str(p.get("description") or "")[:2000], path, time.time(), time.time()))


def restore_snapshot(job, sid):
    kind, _, name = str(sid).partition(":")
    fs.check_name(name)
    base = {"auto": config.BACKUPS, "installer": os.path.join(config.HOME, "pocketos-backups")}.get(kind)
    src = os.path.join(base, name) if base else ""
    if not base or not name.endswith((".sqlite", ".db")) or not os.path.lexists(src):
        raise ApiError(404, "not_found", "That copy no longer exists.")
    part = begin_part(config.RUN)
    try:
        with fs.open_regular(src) as f, open(part, "wb") as out:
            shutil.copyfileobj(f, out)
        res = use_database(part)
        return {"notes": ["The database was restored%s." % (" and updated to this version" if res["pending"] else "")], "safety": res["saved"], "reload": True, "rows": res["rows"]}
    finally:
        end_part(part)


# -- routes ----------------------------------------------------------------
@route("GET", "/api/backup")
def index(req):
    disk = shutil.disk_usage(config.HOME)
    return {"items": list_backups(), "folder": folder(), "snapshots": snapshots(), "interrupted": interrupted(), "free": disk.free, "sections": SECTIONS,
            "projects": [dict(p, exists=os.path.isdir(p["path"])) for p in known_projects()], "auto": config.read_json("backup-auto.json", {}),
            "jobs": [j.info() for j in list(archive.JOBS.values()) if j.kind in ("backup", "restore", "backup-check", "backup-plan") and j.state == "running"]}


@route("POST", "/api/backup/create")
def create_route(req):
    kind = req.arg("kind")
    if kind not in KINDS or kind == "safety":
        raise ApiError(400, "bad_value", "Unknown kind of backup.")
    projects = [fs.resolve(p) for p in req.arg("projects", list, [], False)] if kind == "projects" else []
    files = archive.own_paths(req, "files") if kind == "files" else []
    if kind == "projects" and not projects:
        raise ApiError(400, "missing", "Choose at least one project.")
    return start_job("backup", "Backing up: %s" % KINDS[kind].lower(), lambda job: create(job, kind, projects, files))


@route("POST", "/api/backup/verify")
def verify_route(req):
    path = named(req.arg("name"))

    def run(job):
        z, m = load(path)
        z.pocket_file.close()
        job.total = sum(e["size"] for e in m["files"])
        return verify(job, path)
    return start_job("backup-check", "Checking %s" % os.path.basename(path), run)


@route("POST", "/api/backup/plan")
def plan_route(req):
    path = named(req.arg("name"))
    return start_job("backup-plan", "Comparing with this phone", lambda job: plan(job, path))


@route("POST", "/api/backup/restore")
def restore_route(req):
    path = named(req.arg("name"))
    sections, conflicts, choices = set(req.arg("sections", list)), req.arg("conflicts"), req.arg("choices", dict, {}, False)
    if not sections or not sections <= set(SECTIONS) or conflicts not in ("keep", "beside", "replace") or not set(map(str, choices.values())) <= {"keep", "beside", "replace"}:
        raise ApiError(400, "bad_value", "Choose what to restore.")
    if req.json.get("confirm") is not True:
        raise ApiError(400, "confirm", "Restoring needs confirmation.")
    if any(j.kind == "restore" and j.state == "running" for j in list(archive.JOBS.values())):
        raise ApiError(409, "busy", "Another restore is still running.")
    ids = req.arg("apps", list, None, False)
    return start_job("restore", "Restoring %s" % os.path.basename(path), lambda job: restore(job, path, sections, conflicts, choices, req.json.get("hidden") is True, ids))


@route("POST", "/api/backup/snapshot")
def snapshot_route(req):
    if req.json.get("confirm") is not True:
        raise ApiError(400, "confirm", "Restoring needs confirmation.")
    sid = req.arg("id")
    return start_job("restore", "Restoring the database", lambda job: restore_snapshot(job, sid))


@route("POST", "/api/backup/dismiss")
def dismiss(req):
    """Forget an interrupted restore."""
    if interrupted():
        os.unlink(os.path.join(config.DATA, JOURNAL))


@route("POST", "/api/backup/delete")
def delete(req):
    path = named(req.arg("name"))
    return fs.trash(path)


@route("GET", "/api/backup/download")
def download(req):
    path = named(req.q("name"))
    f = fs.open_regular(path)
    from urllib.parse import quote
    return Stream(f, os.fstat(f.fileno()).st_size, "application/zip", {"Content-Disposition": "attachment; filename*=UTF-8''%s" % quote(fs.clean(os.path.basename(path)))})


# -- automatic backups -----------------------------------------------------
def auto_due(now=None):
    """The kind of backup that is due, or None."""
    now = now or time.time()
    s = config.read_json("desktop.json", {})
    days = s.get("backupEvery") if isinstance(s, dict) else 0
    if not isinstance(days, (int, float)) or isinstance(days, bool) or not 1 <= days <= 365:
        return None
    log = config.read_json("backup-auto.json", {})
    if now - (log.get("last") or 0) < days * 86400 or now - (log.get("tried") or 0) < 6 * 3600:
        return None
    return s.get("backupKind") if s.get("backupKind") in ("everything", "settings", "database") else "everything"


def auto_run(job, kind):
    log = config.read_json("backup-auto.json", {})
    log.update(tried=time.time(), error=None)
    config.write_json("backup-auto.json", log)
    try:
        res = create(job, kind, auto=True)
    except (ApiError, OSError, archive.Cancelled) as e:
        config.write_json("backup-auto.json", dict(log, error=getattr(e, "message", None) or str(e) or "It was cancelled."))
        raise
    keep = config.read_json("desktop.json", {}).get("backupKeep")
    keep = keep if isinstance(keep, int) and 1 <= keep <= 50 else 3
    mine = [b for b in list_backups() if b.get("auto") and b["name"].startswith("pocketos-auto-")]
    gone = []
    for b in mine[keep:]:          # only backups that were themselves made automatically
        os.unlink(b["path"])
        gone.append(b["name"])
    config.write_json("backup-auto.json", dict(log, last=time.time(), name=res["name"], error=None))
    return dict(res, removed=gone)


def auto_loop():
    time.sleep(180)          # let the desktop start in peace
    while True:
        try:
            kind = auto_due()
            if kind:
                start_job("backup", "Automatic backup", lambda job: auto_run(job, kind))
        except Exception as e:
            print("Automatic backup: %s" % e, file=sys.stderr, flush=True)
        time.sleep(600)


if sys.argv[1:2] == ["serve"]:       # only in the backend itself, never in tests or commands
    threading.Thread(target=auto_loop, daemon=True).start()


# -- pos backup ... ---------------------------------------------------------
USAGE = """usage: pos backup create [everything | settings | database | projects PATH... | files PATH...]
       pos backup list
       pos backup verify NAME
       pos backup restore NAME [--only documents,projects] [--conflicts keep|beside|replace] [--hidden] [--yes]"""


class Talk(archive.Job):
    """Progress on a terminal line."""

    def __init__(self):
        super().__init__("cli", "")
        self.shown = 0

    def tick(self, n=0, note=None):
        super().tick(n, note)
        if sys.stderr.isatty() and time.monotonic() - self.shown > 0.5:
            self.shown = time.monotonic()
            print("\r%3d%%  %-60s" % (min(100, 100 * self.done // max(1, self.total)), self.note[-60:]), end="", file=sys.stderr, flush=True)

    def end(self):
        if self.shown:
            print("\r%70s\r" % "", end="", file=sys.stderr, flush=True)


def find(name):
    return os.path.abspath(name) if os.path.isfile(name) else named(name)


def cli(args):
    cmd, rest, job = args[0] if args else "", args[1:], Talk()
    try:
        archive.sweep()
        if cmd == "create":
            kind = rest[0] if rest else "everything"
            paths = [fs.resolve(os.path.abspath(os.path.expanduser(p))) for p in rest[1:]]
            if kind not in KINDS or kind == "safety" or (kind in ("projects", "files")) != bool(paths):
                print(USAGE)
                return 2
            res = create(job, kind, paths if kind == "projects" else (), paths if kind == "files" else ())
            job.end()
            print("Created and checked: %s\n%d files, %s" % (res["path"], res["files"], human(res["size"])))
            if res["nleft"]:
                print("Left out: %d (%s)" % (res["nleft"], "; ".join("%s: %s" % (x["name"], x["why"]) for x in res["left_out"][:3])))
        elif cmd == "list":
            rows = list_backups()
            for b in rows:
                print("%-46s %10s  %s" % (b["name"], human(b["size"]), b["error"] or "%s, %d files, %s" % (b["label"], b["files"], time.strftime("%Y-%m-%d %H:%M", time.localtime(b["created"])))))
            if not rows:
                print("No backups yet. Make one with: pos backup create")
        elif cmd == "verify" and rest:
            res = verify(job, find(rest[0]))
            job.end()
            print("Good: all %d files match." % res["files"] if res["ok"] else "DAMAGED: %d of %d files do not match, such as %s" % (res["nbad"], res["files"], res["bad"][0]))
            return 0 if res["ok"] else 1
        elif cmd == "restore" and rest:
            path, opts, only, conflicts = find(rest[0]), rest[1:], None, "keep"
            while opts:
                o = opts.pop(0)
                if o == "--only" and opts:
                    only = set(opts.pop(0).split(","))
                elif o == "--conflicts" and opts:
                    conflicts = opts.pop(0)
                elif o not in ("--yes", "--hidden"):
                    print(USAGE)
                    return 2
            p = plan(job, path)
            job.end()
            have = {s["id"] for s in p["sections"]}
            only = have if only is None else only
            if not only <= have or conflicts not in ("keep", "beside", "replace"):
                print("This backup contains: %s" % ", ".join(sorted(have)))
                return 2
            print("%s from %s" % (p["name"], time.strftime("%Y-%m-%d %H:%M", time.localtime(p["created"]))))
            for s in p["sections"]:
                if s["id"] in only:
                    print("  %-22s %s" % (s["name"], "%d file%s" % (s["files"], "" if s["files"] == 1 else "s") if s["id"] in ("settings", "database", "apps") else
                                          "%(new)d new, %(same)d identical, %(different)d different, %(blocked)d can't be restored" % s))
            if (p.get("database") or {}).get("error") and "database" in only:
                print("  The database can't be used: %s" % p["database"]["error"])
                return 1
            for a in p["apps"] if "apps" in only else []:
                print("  App %s: %s" % (a["name"], a.get("error") or ("asks to: " + "; ".join(x["text"] for x in a["asks"]) if a["asks"] else "asks for no special access")))
            print("Different files: " + {"keep": "yours stay.", "beside": "the backup's version is saved beside yours.", "replace": "yours move to the trash."}[conflicts])
            if only & {"settings", "database"}:
                print("Settings and database are replaced. A safety copy is made first.")
            if "--yes" not in rest and input("Restore? [y/N] ").strip().lower() != "y":
                print("Nothing was changed.")
                return 1
            res = restore(job, path, only, conflicts, with_hidden="--hidden" in rest)
            job.end()
            print("Done: %(restored)d restored, %(replaced)d replaced, %(beside)d saved beside yours, %(same)d identical, %(kept)d of yours kept, %(nfailed)d failed." % res)
            for n in res["notes"] + ["Safety copy: %s" % res["safety"]] * bool(res["safety"]) + ["%(path)s: %(why)s" % f for f in res["failed"][:10]]:
                print("  " + n)
            return 1 if res["nfailed"] else 0
        else:
            print(USAGE)
            return 2
    except ApiError as e:
        job.end()
        print(e.message, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, archive.Cancelled):
        print("\nStopped.", file=sys.stderr)
        return 1
    except OSError as e:
        print(e.strerror or e, file=sys.stderr)
        return 1
    return 0
