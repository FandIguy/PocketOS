"""Installable apps.

An app is a folder with a manifest.json. It runs in a sandboxed frame with an opaque
origin: no cookies, no desktop storage, no backend and, unless its manifest lists hosts
and you approve them, no network. All it can do is send messages to the desktop, which
forwards file and data requests here. This module checks each one against what you granted.
"""
import base64
import json
import os
import re
import secrets
import shutil
import sys
import tempfile
import threading
import time
import zipfile

from . import ROOT, VERSION, config, db, fs, projects  # noqa: F401  (projects owns the table read by projects.list)
from .web import MIME, MOUNTS, ApiError, route

CATALOG = os.path.join(ROOT, "catalog")
SDK = os.path.join(ROOT, "sdk")
MAX_FILES, MAX_BYTES, MAX_STORAGE = 2000, 50 * 1024 * 1024, 5 * 1024 * 1024
TOKEN = secrets.token_urlsafe(18)    # app files are served from an address that only the paired desktop learns
PERMISSIONS = {
    "documents.read": "Read files in your Documents folder",
    "documents.write": "Create and change files in your Documents folder",
    "projects.read": "See your project list, and read files inside projects",
    "terminal": "Suggest terminal commands. You approve each one",
    "notifications": "Show notifications",
    "clipboard.write": "Copy text to the clipboard",
}
GRANTS = {}          # app id -> {path: mode}, from files you picked for it; forgotten on restart
_lock = threading.RLock()


@db.migration("apps-1")
def _schema(c):
    c.execute("CREATE TABLE pos_apps (id TEXT PRIMARY KEY, version TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, "
              "granted TEXT NOT NULL, settings TEXT NOT NULL DEFAULT '{}', installed_at REAL NOT NULL, updated_at REAL NOT NULL)")
    c.execute("CREATE TABLE pos_app_data (app TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (app, key))")
    c.execute("CREATE TABLE pos_app_errors (id INTEGER PRIMARY KEY AUTOINCREMENT, app TEXT NOT NULL, at REAL NOT NULL, text TEXT NOT NULL)")


# -- manifests ------------------------------------------------------------
def bad(msg):
    return ApiError(422, "bad_app", msg)


def version_key(v):
    return tuple(int(x) for x in v.split("."))


def text(m, key, limit, required=False):
    v = m.get(key, "")
    if not isinstance(v, str) or (required and not v.strip()):
        raise bad("manifest.json needs a “%s” (text)." % key)
    return " ".join(v.split())[:limit]


def inner(root, rel, what):
    """A file named by a manifest or URL, proven to be inside the app's folder."""
    if not isinstance(rel, str) or not rel or "\\" in rel or "\0" in rel:
        raise bad("%s is not a valid file name." % what)
    full = os.path.realpath(os.path.join(root, rel))
    if not fs.inside(full, os.path.realpath(root)) or not os.path.isfile(full):
        raise bad("%s was not found in the app: %s" % (what, rel[:100]))
    return full


def read_manifest(root):
    try:
        with open(os.path.join(root, "manifest.json"), encoding="utf-8") as f:
            m = json.load(f)
    except FileNotFoundError:
        raise bad("There is no manifest.json at the top level of this app.")
    except (OSError, ValueError) as e:
        raise bad("manifest.json could not be read: %s" % e)
    if not isinstance(m, dict):
        raise bad("manifest.json must contain an object.")
    aid = m.get("id")
    if not isinstance(aid, str) or len(aid) > 80 or not re.match(r"^[a-z][a-z0-9-]*(\.[a-z0-9][a-z0-9-]*)+\Z", aid):
        raise bad("The app id must look like com.example.name, in lower case.")
    ver = m.get("version")
    if not isinstance(ver, str) or not re.match(r"^\d{1,5}\.\d{1,5}\.\d{1,5}\Z", ver):
        raise bad("The version must look like 1.0.0.")
    if m.get("sdk") != 1:
        raise bad("This app was made for a different SDK version. This POCKET OS supports SDK 1.")
    need = m.get("minPocketOS", "1.1.0")
    if not isinstance(need, str) or not re.match(r"^\d+\.\d+\.\d+\Z", need) or version_key(need) > version_key(VERSION):
        raise bad("This app needs POCKET OS %s or newer." % str(need)[:20])
    out = {"id": aid, "version": ver, "name": text(m, "name", 40, True), "description": text(m, "description", 300),
           "author": text(m, "author", 80), "entry": m.get("entry", "index.html"), "category": text(m, "category", 30) or "Installed"}
    inner(root, out["entry"], "The entry page")
    out["icon"] = None
    if m.get("icon"):
        if not re.search(r"\.(svg|png)\Z", str(m["icon"])):
            raise bad("The icon must be an .svg or .png file.")
        inner(root, m["icon"], "The icon")
        out["icon"] = m["icon"]
    if m.get("docs"):
        inner(root, m["docs"], "The documentation file")
        out["docs"] = m["docs"]
    perms = m.get("permissions", [])
    if not isinstance(perms, list) or [p for p in perms if p not in PERMISSIONS]:
        raise bad("Unknown permission in the manifest. Known ones: %s" % ", ".join(sorted(PERMISSIONS)))
    out["permissions"] = sorted(set(perms))
    folders = m.get("folders", [])
    if not isinstance(folders, list) or len(folders) > 10:
        raise bad("“folders” must be a short list.")
    out["folders"] = []
    for f in folders:
        p = f.get("path") if isinstance(f, dict) else None
        if not isinstance(p, str) or not re.match(r"^~/[^/.][^\0]*\Z", p) or ".." in p.split("/") or f.get("mode") not in ("read", "write"):
            raise bad("Each folder needs a path such as ~/Music and a mode, read or write. Whole-home access and hidden folders are not allowed.")
        out["folders"].append({"path": p.rstrip("/"), "mode": f["mode"]})
    net = m.get("network", [])
    if not isinstance(net, list) or len(net) > 10 or [n for n in net if not isinstance(n, str) or not re.match(r"^https://[a-z0-9.-]+(:\d+)?\Z", n)]:
        raise bad("“network” must list full origins, such as https://api.example.com")
    out["network"] = net
    opens = m.get("opens", [])
    if not isinstance(opens, list) or [e for e in opens if not isinstance(e, str) or not re.match(r"^[a-z0-9]{1,12}\Z", e)]:
        raise bad("“opens” must list file extensions without dots.")
    out["opens"] = opens[:30]
    w = m.get("window") if isinstance(m.get("window"), dict) else {}
    out["window"] = {k: max(240, min(int(w[k]), 2000)) for k in ("width", "height") if isinstance(w.get(k), int)}
    out["window"]["single"] = w.get("single") is not False
    out["settings"] = []
    for s in m.get("settings", []) if isinstance(m.get("settings", []), list) else []:
        if not isinstance(s, dict) or not re.match(r"^[A-Za-z][A-Za-z0-9_]{0,40}\Z", str(s.get("key"))) or s.get("type") not in ("text", "number", "boolean", "choice"):
            raise bad("Each setting needs a key, a label and a type: text, number, boolean or choice.")
        if s["type"] == "choice" and not (isinstance(s.get("options"), list) and s["options"] and all(isinstance(o, str) for o in s["options"])):
            raise bad("A choice setting needs a list of options.")
        out["settings"].append({"key": s["key"], "label": str(s.get("label") or s["key"])[:80], "type": s["type"],
                                "default": s.get("default"), "options": s.get("options")})
    return out


def requested(m):
    """Everything the user is asked to approve, as stable strings."""
    return list(m["permissions"]) + ["folder:%s:%s" % (f["mode"], f["path"]) for f in m["folders"]] + ["network:" + n for n in m["network"]] + \
        (["opens:" + ",".join(m["opens"])] if m["opens"] else [])


def explain(p):
    if p.startswith("folder:"):
        _, mode, path = p.split(":", 2)
        return ("Read files in %s" if mode == "read" else "Read, create and change files in %s") % path
    if p.startswith("opens:"):
        return "Read and change %s files that you open with it" % ", ".join("." + e for e in p[6:].split(","))
    if p.startswith("network:"):
        return "Connect to %s over the internet" % p[8:]
    return PERMISSIONS.get(p, p)


# -- registry -------------------------------------------------------------
def app_dir(aid):
    return os.path.join(config.APPS, aid)


def prev_dir(aid):
    """The version before the last update. App ids start with a letter, so nothing installed can live here."""
    d = os.path.join(config.APPS, ".previous")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, aid)


def row(aid):
    with db.connect() as c:
        r = c.execute("SELECT * FROM pos_apps WHERE id=?", (aid,)).fetchone()
    if not r:
        raise ApiError(404, "no_app", "That app is not installed.")
    return dict(r)


def describe(r):
    out = {"id": r["id"], "enabled": bool(r["enabled"]), "installed": r["installed_at"], "updated": r["updated_at"], "broken": None}
    try:
        m = read_manifest(app_dir(r["id"]))
        out.update(m)
        out["iconUrl"] = "/apps/%s/%s/%s" % (TOKEN, m["id"], m["icon"]) if m["icon"] else None
        out["url"] = "/apps/%s/%s/%s" % (TOKEN, m["id"], m["entry"])
        granted = json.loads(r["granted"])
        out["granted"] = [{"id": p, "text": explain(p)} for p in granted]
        may = [e for p in granted if p.startswith("opens:") for e in p[6:].split(",")]
        out["opens"] = [e for e in m["opens"] if e in may]
        saved = json.loads(r["settings"])
        out["values"] = {s["key"]: saved.get(s["key"], s["default"]) for s in m["settings"]}
    except (ApiError, OSError, ValueError) as e:
        out.update(name=r["id"], version=r["version"], broken=getattr(e, "message", str(e)), granted=[], settings=[], values={}, opens=[], window={}, iconUrl=None, description="", category="Installed")
    out["rollback"] = os.path.isdir(prev_dir(r["id"]))
    return out


def catalog_entries():
    out = []
    for base in (CATALOG, os.path.join(config.HOME, "Apps")):
        for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            full = os.path.join(base, name)
            if os.path.isdir(full) and os.path.exists(os.path.join(full, "manifest.json")):
                try:
                    m = read_manifest(full)
                    out.append(dict(m, source=full, bundled=base == CATALOG, asks=[explain(p) for p in requested(m)]))
                except ApiError as e:
                    out.append({"id": None, "name": name, "source": full, "bundled": base == CATALOG, "broken": e.message})
    return out


@route("GET", "/api/apps")
def list_apps(req):
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM pos_apps ORDER BY id")]
    return {"items": [describe(r) for r in rows], "sdk": "/apps/%s/_sdk/" % TOKEN}


@route("GET", "/api/apps/catalog")
def catalog(req):
    return {"items": catalog_entries(), "folder": os.path.join(config.HOME, "Apps")}


# -- install, update, remove ----------------------------------------------
def unpack(path):
    """Copy a folder or a ZIP into a private staging folder. Nothing is trusted until it is checked."""
    stage = tempfile.mkdtemp(dir=config.RUN, prefix="app-")
    try:
        count = total = 0
        if os.path.isdir(path):
            for base, dirs, files in os.walk(path):
                dirs[:] = [d for d in dirs if d not in (".git", "node_modules", "__pycache__") and not os.path.islink(os.path.join(base, d))]
                for n in files:
                    src = os.path.join(base, n)
                    if os.path.islink(src) or not os.path.isfile(src):
                        continue
                    count, total = count + 1, total + os.path.getsize(src)
                    if count > MAX_FILES or total > MAX_BYTES:
                        raise bad("Apps can have up to %d files and 50 MB." % MAX_FILES)
                    dst = os.path.join(stage, os.path.relpath(src, path))
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copyfile(src, dst)
            return stage
        try:
            z = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, OSError):
            raise bad("That is not a ZIP file or an app folder.")
        with z:
            infos = [i for i in z.infolist() if not i.is_dir() and not i.filename.startswith("__MACOSX/")]
            tops = {i.filename.split("/")[0] for i in infos}
            strip = 0 if any(i.filename == "manifest.json" for i in infos) or len(tops) != 1 else len(next(iter(tops))) + 1
            for i in infos:
                rel = i.filename[strip:]
                if not rel or rel.startswith("/") or "\\" in rel or "\0" in rel or ".." in rel.split("/") or (i.external_attr >> 16) & 0o170000 == 0o120000:
                    raise bad("This ZIP contains an unsafe path: %s" % i.filename[:100])
                count += 1
                if count > MAX_FILES:
                    raise bad("Apps can have up to %d files." % MAX_FILES)
                dst = os.path.join(stage, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with z.open(i) as src, open(dst, "wb") as f:
                    while True:      # count real bytes; a ZIP can lie about its sizes
                        chunk = src.read(65536)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > MAX_BYTES:
                            raise bad("Apps can be up to 50 MB.")
                        f.write(chunk)
        return stage
    except (FileExistsError, IsADirectoryError, NotADirectoryError):
        shutil.rmtree(stage, ignore_errors=True)
        raise bad("This app uses the same name for a file and a folder.")
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def plan(m):
    """What installing this would do, for the user to approve."""
    with db.connect() as c:
        old = c.execute("SELECT * FROM pos_apps WHERE id=?", (m["id"],)).fetchone()
    asks = requested(m)
    had = json.loads(old["granted"]) if old else []
    return {"id": m["id"], "name": m["name"], "version": m["version"], "author": m["author"], "description": m["description"],
            "installed": old["version"] if old else None, "asks": [{"id": p, "text": explain(p), "new": p not in had} for p in asks],
            "older": bool(old and version_key(m["version"]) < version_key(old["version"]))}


def install(path, approved=None):
    """approved=None only looks. Otherwise it must be exactly the list of permissions shown."""
    stage = unpack(path)
    try:
        m = read_manifest(stage)
        p = plan(m)
        if approved is None:
            return dict(p, done=False)
        if sorted(approved) != sorted(requested(m)):
            raise ApiError(409, "changed", "This app’s permissions changed while you were looking. Review them again.")
        with _lock:
            dst, prev = app_dir(m["id"]), prev_dir(m["id"])
            if os.path.isdir(dst):
                shutil.rmtree(prev, ignore_errors=True)
                os.rename(dst, prev)
            os.chmod(stage, 0o700)
            try:
                os.rename(stage, dst)
                now = time.time()
                with db.connect() as c:
                    c.execute("INSERT INTO pos_apps(id,version,granted,installed_at,updated_at) VALUES(?,?,?,?,?) "
                              "ON CONFLICT(id) DO UPDATE SET version=excluded.version, granted=excluded.granted, updated_at=excluded.updated_at",
                              (m["id"], m["version"], json.dumps(requested(m)), now, now))
            except BaseException:
                shutil.rmtree(dst, ignore_errors=True)
                if os.path.isdir(prev):
                    os.rename(prev, dst)
                raise
        db.activity("app", "%s %s %s" % ("Updated" if p["installed"] else "Installed", m["name"], m["version"]))
        return dict(p, done=True)
    finally:
        shutil.rmtree(stage, ignore_errors=True)


@route("POST", "/api/apps/install")
def install_route(req):
    src = req.arg("source")
    real = os.path.realpath(src) if src.startswith("/") else ""
    path = real if fs.inside(real, CATALOG) and real != CATALOG else fs.resolve(src)
    return install(path, req.json.get("approved") if isinstance(req.json.get("approved"), list) else None)


def rollback(aid):
    row(aid)
    with _lock:
        cur, prev, tmp = app_dir(aid), prev_dir(aid), prev_dir(aid) + "+swap"
        if not os.path.isdir(prev):
            raise ApiError(404, "no_previous", "There is no earlier version to go back to.")
        m = read_manifest(prev)
        if m["id"] != aid:
            raise ApiError(409, "wrong_app", "The earlier version belongs to a different app, so it was not used.")
        with db.connect() as c:
            had = json.loads(c.execute("SELECT granted FROM pos_apps WHERE id=?", (aid,)).fetchone()[0])
        os.rename(cur, tmp)
        os.rename(prev, cur)
        os.rename(tmp, prev)
        with db.connect() as c:      # never gains a permission this way
            c.execute("UPDATE pos_apps SET version=?, granted=?, updated_at=? WHERE id=?",
                      (m["version"], json.dumps([p for p in requested(m) if p in had]), time.time(), aid))


def remove(aid, keep_data=False):
    row(aid)
    with _lock, db.connect() as c:
        c.execute("DELETE FROM pos_apps WHERE id=?", (aid,))
        c.execute("DELETE FROM pos_app_errors WHERE app=?", (aid,))
        if not keep_data:
            c.execute("DELETE FROM pos_app_data WHERE app=?", (aid,))
        for d in (app_dir(aid), prev_dir(aid)):
            shutil.rmtree(d, ignore_errors=True)
    GRANTS.pop(aid, None)
    db.activity("app", "Removed app %s" % aid)


@route("POST", "/api/apps/rollback")
def rollback_route(req):
    rollback(req.arg("id"))


@route("POST", "/api/apps/remove")
def remove_route(req):
    remove(req.arg("id"), req.json.get("keepData") is True)


@route("POST", "/api/apps/update")
def update_route(req):
    """Enable, disable, change settings, or take back a permission."""
    aid = req.arg("id")
    r = row(aid)
    with _lock, db.connect() as c:
        if "enabled" in req.json:
            c.execute("UPDATE pos_apps SET enabled=? WHERE id=?", (1 if req.arg("enabled", bool) else 0, aid))
            if not req.json["enabled"]:
                GRANTS.pop(aid, None)
        if "values" in req.json:
            saved = json.loads(r["settings"])
            for s in read_manifest(app_dir(aid))["settings"]:
                if s["key"] in req.arg("values", dict):
                    v = req.json["values"][s["key"]]
                    ok = {"text": isinstance(v, str) and len(v) < 5000, "number": isinstance(v, (int, float)) and not isinstance(v, bool),
                          "boolean": isinstance(v, bool), "choice": v in (s["options"] or [])}[s["type"]]
                    if not ok:
                        raise ApiError(400, "bad_value", "“%s” is not a valid value for %s." % (str(v)[:40], s["label"]))
                    saved[s["key"]] = v
            c.execute("UPDATE pos_apps SET settings=? WHERE id=?", (json.dumps(saved), aid))
        if "revoke" in req.json:
            c.execute("UPDATE pos_apps SET granted=? WHERE id=?", (json.dumps([p for p in json.loads(r["granted"]) if p != req.arg("revoke")]), aid))


@route("GET", "/api/apps/details")
def details(req):
    aid = req.q("id")
    out = describe(row(aid))
    with db.connect() as c:
        out["errors"] = [dict(r) for r in c.execute("SELECT at, text FROM pos_app_errors WHERE app=? ORDER BY id DESC LIMIT 30", (aid,))]
        out["data"] = c.execute("SELECT COALESCE(SUM(LENGTH(CAST(value AS BLOB))),0) FROM pos_app_data WHERE app=?", (aid,)).fetchone()[0]
    out["readme"] = ""
    if out.get("docs"):
        with open(inner(app_dir(aid), out["docs"], "The documentation file"), encoding="utf-8", errors="replace") as f:
            out["readme"] = f.read(200000)
    return out


@route("POST", "/api/apps/error")
def report_error(req):
    aid = row(req.arg("id"))["id"]
    with db.connect() as c:
        c.execute("INSERT INTO pos_app_errors(app,at,text) VALUES(?,?,?)", (aid, time.time(), req.arg("text")[:2000]))
        c.execute("DELETE FROM pos_app_errors WHERE app=? AND id NOT IN (SELECT id FROM pos_app_errors WHERE app=? ORDER BY id DESC LIMIT 50)", (aid, aid))


# -- what a running app may ask for ---------------------------------------
@route("POST", "/api/apps/grant")
def grant(req):
    """The desktop calls this after YOU pick a file or folder for an app. It lasts until restart."""
    aid, mode = req.arg("id"), req.arg("mode")
    if mode not in ("read", "write") or not row(aid)["enabled"]:
        raise ApiError(400, "bad_value", "Bad access mode.")
    path = fs.resolve(req.arg("path"))
    if path in config.roots():
        raise ApiError(403, "too_wide", "Apps can’t be given a whole home folder. Pick a folder inside it.")
    have = GRANTS.setdefault(aid, {})
    if have.get(path) != "write":
        have[path] = mode
    return {"path": path}


def allowed(aid, granted, path, write):
    spots = [(p, m) for p, m in GRANTS.get(aid, {}).items()]
    docs = os.path.join(config.HOME, "Documents")
    if "documents.write" in granted:
        spots.append((docs, "write"))
    elif "documents.read" in granted:
        spots.append((docs, "read"))
    for g in granted:
        if g.startswith("folder:"):
            _, mode, p = g.split(":", 2)
            spots.append((config.HOME + p[1:], mode))
    if "projects.read" in granted and not write:
        with db.connect() as c:
            spots += [(r["path"], "read") for r in c.execute("SELECT path FROM pos_projects")]
    # Realpath each spot: a granted folder that is itself a link must not widen access unnoticed.
    return any(fs.inside(path, os.path.realpath(p)) and os.path.realpath(p) not in config.roots() and (m == "write" or not write) for p, m in spots)


class Call:
    """Lets app requests reuse the checked file API."""

    def __init__(self, args):
        self.json = args

    def q(self, name, default=None):
        v = self.json.get(name, default)
        return v if v is None or isinstance(v, str) else str(v)

    def arg(self, name, kind=str, default=None, required=True):
        v = self.json.get(name, default)
        if v is None and required or v is not None and not isinstance(v, kind):
            raise ApiError(400, "bad_value", "Missing or wrong value: %s" % name)
        return v


@route("POST", "/api/apps/rpc")
def rpc(req):
    aid, method, args = req.arg("id"), req.arg("method"), req.arg("args", dict, {}, False) or {}
    r = row(aid)
    if not r["enabled"]:
        raise ApiError(403, "disabled", "This app is switched off.")
    granted = json.loads(r["granted"])
    if method.startswith("storage."):
        return storage(aid, method[8:], args)
    if method == "config.get":
        return {"values": describe(r)["values"]}
    if method == "projects.list":
        if "projects.read" not in granted:
            raise denied("projects.read")
        with db.connect() as c:
            return {"items": [{"name": p["name"], "description": p["description"], "path": p["path"]} for p in c.execute("SELECT * FROM pos_projects ORDER BY opened_at DESC")]}
    if method.startswith("files."):
        op = method[6:]
        if op not in ("list", "read", "readBinary", "write", "mkdir"):
            raise ApiError(400, "no_method", "Unknown request: %s" % method[:60])
        path = fs.resolve(args.get("path"))
        if not allowed(aid, granted, path, op in ("write", "mkdir")):
            raise ApiError(403, "denied", "This app does not have access to %s" % path)
        call = Call(dict(args, path=path))
        if op == "list":
            res = fs.list_dir(call)
            return {"path": path, "items": [{k: i[k] for k in ("name", "path", "dir", "size", "mtime")} for i in res["items"]]}
        if op == "read":
            return fs.read_file(call)
        if op == "readBinary":
            if os.path.getsize(path) > 10 * 1024 * 1024:
                raise ApiError(413, "too_large", "Apps can read binary files up to 10 MB.")
            with open(path, "rb") as f:
                return {"path": path, "base64": base64.b64encode(f.read()).decode()}
        if op == "mkdir":
            return fs.mkdir(call)
        call.json.pop("force", None)     # an app can never overwrite a file it has not just read
        return fs.write_file(call)
    raise ApiError(400, "no_method", "Unknown request: %s" % method[:60])


def denied(p):
    return ApiError(403, "denied", "This app does not have the permission “%s”." % explain(p))


def storage(aid, op, args):
    key = args.get("key")
    if op != "keys" and (not isinstance(key, str) or not 0 < len(key) <= 200):
        raise ApiError(400, "bad_value", "Storage keys are text, up to 200 characters.")
    with _lock, db.connect() as c:
        if op == "get":
            r = c.execute("SELECT value FROM pos_app_data WHERE app=? AND key=?", (aid, key)).fetchone()
            return {"value": json.loads(r[0]) if r else None}
        if op == "set":
            v = json.dumps(args.get("value"))
            used = c.execute("SELECT COALESCE(SUM(LENGTH(CAST(value AS BLOB))),0) FROM pos_app_data WHERE app=? AND key<>?", (aid, key)).fetchone()[0]
            if used + len(v) > MAX_STORAGE:
                raise ApiError(413, "full", "This app has used its 5 MB of storage.")
            c.execute("INSERT OR REPLACE INTO pos_app_data VALUES(?,?,?)", (aid, key, v))
            return {"ok": True}
        if op == "remove":
            c.execute("DELETE FROM pos_app_data WHERE app=? AND key=?", (aid, key))
            return {"ok": True}
        if op == "keys":
            return {"keys": [r[0] for r in c.execute("SELECT key FROM pos_app_data WHERE app=? ORDER BY key", (aid,))]}
    raise ApiError(400, "no_method", "Unknown storage request.")


# -- serving app files to the sandboxed frame ------------------------------
def serve(h, path):
    port = h.server.server_address[1]
    parts = path.split("/", 2)
    if len(parts) < 3 or not secrets.compare_digest(parts[0].encode(), TOKEN.encode()):
        raise ApiError(404, "not_found", "Not found.")
    from urllib.parse import unquote
    aid, rel = parts[1], unquote(parts[2])
    network = []
    if aid == "_sdk":
        root = SDK
    else:
        r = row(aid)
        if not r["enabled"]:
            raise ApiError(404, "not_found", "Not found.")
        root = app_dir(aid)
        network = [p[8:] for p in json.loads(r["granted"]) if p.startswith("network:")]
    try:
        full = inner(root, rel, "File")
    except ApiError:
        raise ApiError(404, "not_found", "Not found.")
    me = "http://localhost:%d/apps/%s/%s/" % (port, TOKEN, aid)
    sdk = "http://localhost:%d/apps/%s/_sdk/" % (port, TOKEN)
    csp = ("sandbox allow-scripts allow-forms allow-modals allow-downloads; default-src 'none'; script-src {0} {1} 'unsafe-inline' blob:; style-src {0} {1} 'unsafe-inline'; "
           "img-src {0} data: blob:; media-src {0} data: blob:; font-src {0} data:; connect-src {0} {2}; worker-src blob:; frame-src 'none'; "
           "base-uri 'none'; form-action 'none'; frame-ancestors http://localhost:{3}").format(me, sdk, " ".join(network), port)
    with open(full, "rb") as f:
        data = f.read()
    ctype = dict(MIME, **{".wasm": "application/wasm", ".jpg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp", ".mp3": "audio/mpeg",
                          ".wav": "audio/wav", ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8", ".csv": "text/csv; charset=utf-8", ".md": "text/plain; charset=utf-8",
                          ".mjs": "text/javascript; charset=utf-8"}).get(os.path.splitext(full)[1].lower(), "application/octet-stream")
    # The frame has no origin of its own, so its files must be marked readable by it. They hold no user data.
    h.reply(200, data, ctype, [("Content-Security-Policy", csp), ("Access-Control-Allow-Origin", "*"), ("Cross-Origin-Resource-Policy", "cross-origin"),
                               ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"), ("Cache-Control", "no-cache")], secure=False)


MOUNTS["/apps/"] = serve


# -- pos app ... -----------------------------------------------------------
STARTER = {
    "manifest.json": None,
    "index.html": """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<link rel="stylesheet" href="../_sdk/pocket.css">
<script src="../_sdk/pocket.js"></script>
<body>
  <h1>{{name}}</h1>
  <p>Opened <b id="n">0</b> times.</p>
  <button id="hi" class="primary">Say hello</button>
  <script>
    pocket.ready(async () => {
      const n = (await pocket.storage.get('opened') || 0) + 1;
      await pocket.storage.set('opened', n);
      document.getElementById('n').textContent = n;
      document.getElementById('hi').onclick = () => pocket.toast('Hello from {{name}}');
    });
  </script>
</body>
</html>
""",
    "README.md": "# {{name}}\n\nDescribe what the app does and what it needs its permissions for.\n",
}


def create_starter(name):
    name = " ".join(name.split())[:40]
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "app"
    dst = os.path.join(config.HOME, "Apps", slug)
    os.makedirs(dst)
    manifest = {"id": "local." + slug, "name": name, "version": "0.1.0", "sdk": 1, "description": "", "author": "", "entry": "index.html", "docs": "README.md", "permissions": []}
    for f, body in STARTER.items():
        with open(os.path.join(dst, f), "x", encoding="utf-8") as out:
            out.write(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n" if body is None else body.replace("{{name}}", re.sub(r"[<>&'\"\\]", "", name)))
    return dst


@route("POST", "/api/apps/new")
def new_route(req):
    if not req.arg("name").strip():
        raise ApiError(400, "missing", "Give the app a name.")
    try:
        return {"path": create_starter(req.arg("name"))}
    except FileExistsError:
        raise ApiError(409, "exists", "You already have an app folder with that name.")


@route("GET", "/api/apps/guide")
def guide(req):
    with open(os.path.join(ROOT, "docs", "SDK.md"), encoding="utf-8") as f:
        return {"text": f.read()}


def cli(args):
    cmd = args[0] if args else "list"
    try:
        if cmd == "list":
            with db.connect() as c:
                for r in [describe(dict(r)) for r in c.execute("SELECT * FROM pos_apps ORDER BY id")]:
                    print("%-34s %-9s %s%s" % (r["id"], r["version"], r["name"], "" if r["enabled"] else " (off)"))
            for e in catalog_entries():
                if e["id"] and not os.path.isdir(app_dir(e["id"])):
                    print("%-34s %-9s %s (available: pos app install %s)" % (e["id"], e["version"], e["name"], e["id"]))
        elif cmd == "install" and len(args) > 1:
            found = [e["source"] for e in catalog_entries() if e["id"] == args[1]]
            path = found[0] if found else os.path.abspath(args[1])
            p = install(path)
            print("%s %s by %s\n%s\n" % (p["name"], p["version"], p["author"] or "unknown", p["description"]))
            print("It asks to:" if p["asks"] else "It asks for no special access.")
            for a in p["asks"]:
                print("  - %s%s" % (a["text"], " (new)" if p["installed"] and a["new"] else ""))
            if "--yes" not in args and input("Install? [y/N] ").strip().lower() != "y":
                print("Nothing was installed.")
                return 1
            install(path, [a["id"] for a in p["asks"]])
            print("Installed. Reload POCKET OS in Safari to see it.")
        elif cmd == "remove" and len(args) > 1:
            remove(args[1], "--keep-data" in args)
            print("Removed.")
        elif cmd in ("enable", "disable") and len(args) > 1:
            row(args[1])
            with db.connect() as c:
                c.execute("UPDATE pos_apps SET enabled=? WHERE id=?", (int(cmd == "enable"), args[1]))
            print("Done.")
        elif cmd == "new" and len(args) > 1:
            dst = create_starter(" ".join(args[1:]))
            print("Created %s\nEdit it, then install it from App Manager or with: pos app install %s" % (dst, dst))
        else:
            print("usage: pos app list | install ID-OR-PATH [--yes] | remove ID [--keep-data] | enable ID | disable ID | new NAME")
            return 2
    except ApiError as e:
        print(e.message, file=sys.stderr)
        return 1
    except FileExistsError:
        print("A folder with that name already exists in ~/Apps.", file=sys.stderr)
        return 1
    return 0


