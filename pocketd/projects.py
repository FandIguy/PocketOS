"""Projects are real folders. A database row only stores a name, description and path."""
import os
import re
import time

from . import config, db, fs
from .templates import TEMPLATES
from .web import ApiError, route

EXAMPLES = [("POCKET OS", ("pocketos", "pocketosgui")), ("Hollowmere", ("hollowmere",)), ("LotLaunch", ("lotlaunch", "lotlauncher"))]
SKIP = fs.SKIP_DIRS | {"pocketos-backups"}


def key(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def detect(path):
    """What a project folder contains, by looking at it."""
    try:
        names = set(os.listdir(path))
    except OSError:
        return {"exists": False}
    kinds = []
    if "index.html" in names:
        kinds.append("web")
    if any(n in names for n in ("app.py", "wsgi.py")) and "requirements.txt" in names and wants_flask(path):
        kinds.append("flask")
    if any(n.endswith(".py") for n in names) or names & {"pyproject.toml", "requirements.txt"}:
        kinds.append("python")
    if "package.json" in names:
        kinds.append("node")
    if "project.godot" in names:
        kinds.append("godot")
    if not kinds and any(n.lower().endswith(".md") for n in names):
        kinds.append("docs")
    return {"exists": True, "kinds": kinds, "git": ".git" in names, "items": len(names),
            "readme": next((n for n in sorted(names) if n.lower() in ("readme.md", "readme.txt", "readme")), None),
            "main": next((n for n in ("main.py", "app.py", "run.py") if n in names), None)}


def wants_flask(path):
    try:
        with open(os.path.join(path, "requirements.txt"), encoding="utf-8", errors="replace") as f:
            return bool(re.search(r"^flask\b", f.read(20000), re.I | re.M))
    except OSError:
        return False


def folders(limit_s=2.0):
    end = time.monotonic() + limit_s
    for root in config.roots():
        for base, dirs, _ in os.walk(root):
            depth = base[len(root):].count("/")
            dirs[:] = [d for d in dirs if d not in SKIP and not d.startswith(".")] if depth < 3 else []
            for d in dirs:
                yield os.path.join(base, d)
            if time.monotonic() > end:
                return


@route("GET", "/api/projects")
def list_projects(req):
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM pos_projects ORDER BY opened_at DESC")]
        legacy = []
        if db.columns(c, "projects"):
            legacy = [str(r["name"]) for r in c.execute("SELECT name FROM projects")]
        commands = {r["path"]: r["command"] for r in c.execute("SELECT path,command FROM pos_run")}
    have = {key(r["name"]) for r in rows}
    for r in rows:
        r.update(detect(r["path"]), command=commands.get(r["path"], ""))
    wanted = list(EXAMPLES) + [(n, (key(n),)) for n in legacy if key(n) and key(n) not in [key(e[0]) for e in EXAMPLES]]
    missing = [(n, ks) for n, ks in wanted if key(n) not in have]
    found = {}
    if missing:
        taken = {r["path"] for r in rows}
        for path in folders():
            k = key(re.sub(r"[-_. ]?v?\d+([._]\d+)*$", "", os.path.basename(path)))
            for n, ks in missing:
                if k in ks and n not in found and path not in taken:
                    found[n] = path
    return {"items": rows, "suggested": [{"name": n, "path": found.get(n)} for n, _ in missing], "home": config.HOME}


def add(name, desc, path):
    name = (name or os.path.basename(path)).strip()[:80]
    now = time.time()
    with db.connect() as c:
        if c.execute("SELECT 1 FROM pos_projects WHERE path=?", (path,)).fetchone():
            raise ApiError(409, "exists", "That folder is already a project.")
        pid = c.execute("INSERT INTO pos_projects(name,description,path,created_at,opened_at) VALUES(?,?,?,?,?)",
                        (name, desc[:500], path, now, now)).lastrowid
    db.activity("project", "Added project %s" % name, path)
    return dict(id=pid, name=name, description=desc, path=path, **detect(path))


@route("POST", "/api/projects/add")
def add_existing(req):
    path = fs.resolve(req.arg("path"))
    if not os.path.isdir(path):
        raise ApiError(400, "not_dir", "That folder does not exist.")
    return add(str(req.json.get("name") or ""), str(req.json.get("description") or ""), path)


@route("POST", "/api/projects/create")
def create(req):
    name = " ".join(req.arg("name").split())
    tpl = TEMPLATES.get(req.arg("template"))
    if not name or not tpl:
        raise ApiError(400, "missing", "A project needs a name and a template.")
    folder = fs.check_name(str(req.json.get("folder") or "").strip() or re.sub(r"[^\w.-]+", "-", name.lower()).strip("-."))
    parent = fs.resolve(req.json.get("parent") or "~/Projects")
    path = os.path.join(parent, folder)
    if os.path.lexists(path):
        raise fs.exists_error(path)
    os.makedirs(path)
    desc = str(req.json.get("description") or "")
    for rel, body in tpl.items():
        full = os.path.join(path, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "x", encoding="utf-8") as f:
            esc = name.replace("&", "&amp;").replace("<", "&lt;").replace("{", "&#123;") if rel.endswith(".html") else name
            if rel.endswith(".py"):       # it goes inside a docstring
                esc = name.replace("\\", "/").replace('"', "'")
            f.write(body.replace("{{name}}", esc).replace("{{desc}}", desc or "Describe the project here."))
    command = {"flask": "python3 app.py", "scripting": "sh run.sh"}.get(req.json["template"])
    if command:
        from . import dev
        dev.set_command(path, command)
    return add(name, desc, path)


@route("POST", "/api/projects/update")
def update(req):
    pid = req.arg("id", int)
    with db.connect() as c:
        if req.json.get("touch"):
            c.execute("UPDATE pos_projects SET opened_at=? WHERE id=?", (time.time(), pid))
        if "name" in req.json or "description" in req.json:
            name = req.arg("name").strip()[:80]
            if not name:
                raise ApiError(400, "missing", "A project needs a name.")
            c.execute("UPDATE pos_projects SET name=?, description=? WHERE id=?", (name, str(req.json.get("description") or "")[:500], pid))


@route("POST", "/api/projects/remove")
def remove(req):
    """Forget the project. Its folder is not touched."""
    with db.connect() as c:
        c.execute("DELETE FROM pos_projects WHERE id=?", (req.arg("id", int),))


@route("GET", "/api/projects/activity")
def recent(req):
    path = fs.resolve(req.q("path"))
    end = time.monotonic() + 3
    files = []
    for base, dirs, names in os.walk(path):
        dirs[:] = [d for d in dirs if d not in fs.SKIP_DIRS]
        for n in names:
            try:
                files.append((os.lstat(os.path.join(base, n)).st_mtime, os.path.join(base, n)))
            except OSError:
                pass
        if time.monotonic() > end or len(files) > 20000:
            break
    files.sort(reverse=True)
    with db.connect() as c:
        rows = c.execute("SELECT at,text FROM pos_activity WHERE path=? OR substr(path,1,?)=? ORDER BY id DESC LIMIT 10",
                         (path, len(path) + 1, path + "/")).fetchall()
    return {"files": [{"path": p, "name": os.path.relpath(p, path), "mtime": m} for m, p in files[:10]],
            "events": [dict(r) for r in rows]}
