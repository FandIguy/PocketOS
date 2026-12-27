"""Developer features for Code Studio: project search, environments, snippets, request history."""
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

from . import config, db, fs
from . import search_worker as worker
from .web import ApiError, route

UNDO = os.path.join(config.DATA, "undo")
SECONDS = 8             # a search gives back what it has after this long
KILL = 5                # and a pattern that does not even notice is stopped this much later


@db.migration("dev-1")
def tables(c):
    for sql in ("CREATE TABLE pos_snippets (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, lang TEXT NOT NULL DEFAULT '', prefix TEXT NOT NULL DEFAULT '', body TEXT NOT NULL, updated_at REAL NOT NULL)",
                "CREATE TABLE pos_run (path TEXT PRIMARY KEY, command TEXT NOT NULL DEFAULT '', args TEXT NOT NULL DEFAULT '', cwd TEXT NOT NULL DEFAULT '', venv TEXT NOT NULL DEFAULT '', env TEXT NOT NULL DEFAULT '[]')",
                "CREATE TABLE pos_http_saved (id INTEGER PRIMARY KEY AUTOINCREMENT, collection TEXT NOT NULL DEFAULT '', name TEXT NOT NULL, method TEXT NOT NULL, url TEXT NOT NULL, headers TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '', updated_at REAL NOT NULL)",
                "CREATE TABLE pos_http_log (id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, method TEXT NOT NULL, url TEXT NOT NULL, status INTEGER, ms INTEGER)"):
        c.execute(sql)
    now = time.time()
    c.executemany("INSERT INTO pos_snippets(name,lang,prefix,body,updated_at) VALUES(?,?,?,?,?)", [(n, l, p, b, now) for l, p, n, b in SNIPPETS])


# -- search and replace ---------------------------------------------------
_busy = threading.Lock()
_running = []


def options(get):
    q = get("q") or ""
    if not q or len(q) > 2000 or "\0" in q:
        raise ApiError(400, "missing", "Type something to search for.")
    o = {"q": q, "case": get("case") in ("1", True), "word": get("word") in ("1", True), "regex": get("regex") in ("1", True), "repl": get("repl")}
    if o["repl"] is not None and (not isinstance(o["repl"], str) or len(o["repl"]) > 10000):
        raise ApiError(400, "bad_value", "That replacement text is too long.")
    try:
        worker.compile_query(o)
    except re.error as e:
        raise ApiError(400, "bad_pattern", "That regular expression is not valid: %s." % e)
    except (RecursionError, OverflowError):
        raise ApiError(400, "bad_pattern", "That regular expression is too complex.")
    return o


def run(o, fn, seconds):
    """Results of a worker function, and whether it had to be stopped."""
    rows = []
    if not o["regex"]:
        fn(o, rows.append)
        return rows, False
    with _busy:                      # a newer search replaces one that is still going
        for p in _running:
            p.kill()
        p = subprocess.Popen([sys.executable, "-I", "-S", worker.__file__], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        _running[:] = [p]
    killed = False
    try:
        out, err = p.communicate(json.dumps(o).encode(), timeout=seconds + KILL)
    except subprocess.TimeoutExpired:
        killed = True
        p.kill()
        out, err = p.communicate()
    for line in out.split(b"\n")[:-1]:
        rows.append(json.loads(line))
    if not killed and p.returncode:
        killed = p.returncode < 0
        if not killed:
            raise ApiError(500, "search_failed", "The search stopped: %s" % err.decode("utf-8", "replace").strip()[-300:])
    return rows, killed


def tag(numbers):
    return fs.etag(SimpleNamespace(st_mtime_ns=numbers[0], st_size=numbers[1], st_ino=numbers[2]))


@route("GET", "/api/dev/search")
def search(req):
    root = fs.resolve(req.q("path"))
    if not os.path.isdir(root):
        raise ApiError(400, "not_dir", "That folder does not exist.")
    o = dict(options(req.q), root=root, include=req.q("include"), exclude=req.q("exclude"), skip=sorted(fs.SKIP_DIRS), private=config.DATA, seconds=SECONDS)
    rows, killed = run(o, worker.scan, SECONDS)
    end = rows.pop() if rows and rows[-1].get("done") else {"files": None, "total": sum(len(r["matches"]) for r in rows), "partial": "time", "big": 0}
    for r in rows:
        r["etag"] = tag(r.pop("stat"))
        r["rel"], r["path"] = fs.clean(r["rel"]), r["path"]
    # A name that is not valid text cannot travel through JSON and back.
    return dict(files=[r for r in rows if r["rel"] == os.path.relpath(r["path"], root)], root=root, scanned=end["files"], total=end["total"],
                partial="stopped" if killed else end["partial"], big=end["big"])


@route("POST", "/api/dev/replace")
def replace(req):
    """Replace chosen matches. files: [{path, etag, take: [match numbers from the search]}]."""
    root = fs.resolve(req.arg("path"))
    if not isinstance(req.json.get("repl"), str):
        raise ApiError(400, "missing", "Missing value: repl")
    o = options(req.json.get)
    want, skipped, jobs = {}, [], req.arg("files", list)
    if not jobs or len(jobs) > worker.TOTAL:
        raise ApiError(400, "bad_value", "Choose at least one match.")
    for f in jobs:
        if not isinstance(f, dict) or not isinstance(f.get("take"), list) or not all(type(i) is int and 0 <= i < worker.PER_FILE for i in f["take"]):
            raise ApiError(400, "bad_value", "Search again, then choose what to replace.")
        path = fs.resolve(f.get("path"))
        if not fs.inside(path, root):
            raise ApiError(403, "outside", "That file is not in this folder.")
        if f["take"]:
            want[path] = (f.get("etag"), f["take"])
    o["files"] = [[p, w[1]] for p, w in want.items()]
    rows, killed = run(o, worker.plan, 40)
    plans = {r["path"]: r for r in rows if "path" in r}
    if killed or len(plans) != len(want):
        raise ApiError(408, "stopped", "This pattern takes too long. Nothing was changed.")
    uid = "%d-%s" % (time.time_ns() // 1000, secrets.token_hex(3))
    box = os.path.join(UNDO, uid)
    os.makedirs(box, mode=0o700)
    done, meta = [], []

    def note():
        config.write_private(os.path.join(box, "meta.json"), json.dumps({"root": root, "at": time.time(), "files": meta}))
    for path, (etag, take) in want.items():
        r = plans[path]
        rel = os.path.relpath(path, root)
        try:
            with fs._write_lock:
                st = os.stat(path)
                if not r["stat"] or etag != fs.etag(st) or tag(r["stat"]) != etag:
                    raise ApiError(409, "changed", "It changed after the search.")
                if not os.access(path, os.W_OK):
                    raise ApiError(403, "permission", "It is read-only.")
                with open(path, "rb") as f:
                    data = f.read()
                text, enc, eol = worker.decode(data)
                parts, at = [], 0
                for a, b, new in r["edits"]:
                    parts += [text[at:a], new]
                    at = b
                new = "".join(parts + [text[at:]])
                try:
                    raw = new.replace("\n", eol).encode(enc) if eol != "\n" else new.encode(enc)
                except UnicodeEncodeError:
                    raise ApiError(400, "encoding", "It is saved as Latin-1, which can't hold the new text.")
                if len(raw) > fs.MAX_EDIT:
                    raise ApiError(413, "too_large", "The result would be over 3 MB.")
                with open(os.path.join(box, str(len(meta))), "xb") as f:      # the undo copy exists before the file changes
                    f.write(data)
                meta.append({"path": path, "after": None})
                note()
                fs.atomic_write(path, raw, st.st_mode & 0o7777)
                now = fs.etag(os.stat(path))
                meta[-1]["after"] = now
                note()
            done.append({"path": path, "rel": rel, "count": len(r["edits"]), "etag": now})
        except ApiError as e:
            skipped.append({"path": path, "rel": rel, "why": e.message})
        except OSError as e:
            skipped.append({"path": path, "rel": rel, "why": e.strerror or str(e)})
    if not done:
        shutil.rmtree(box, ignore_errors=True)
    for old in sorted(os.listdir(UNDO))[:-5]:
        shutil.rmtree(os.path.join(UNDO, old), ignore_errors=True)
    if done:
        db.activity("replace", "Replaced text in %d file%s" % (len(done), "" if len(done) == 1 else "s"), root)
    return {"done": done, "skipped": skipped, "total": sum(d["count"] for d in done), "undo": uid if done else None}


@route("POST", "/api/dev/replace/undo")
def undo_replace(req):
    uid = req.arg("id")
    if not re.match(r"^\d+-[0-9a-f]{6}$", uid) or not os.path.isdir(os.path.join(UNDO, uid)):
        raise ApiError(404, "not_found", "The copies for that replacement are gone. Only the last five are kept.")
    box = os.path.join(UNDO, uid)
    with open(os.path.join(box, "meta.json"), encoding="utf-8") as f:
        meta = json.load(f)
    done, skipped = [], []
    for i, m in enumerate(meta["files"]):
        path = fs.resolve(m["path"])
        rel = os.path.relpath(path, meta["root"])
        with fs._write_lock:
            try:
                st = os.stat(path)
                if fs.etag(st) != m["after"]:
                    skipped.append({"path": path, "rel": rel, "why": "It was edited after the replacement."})
                    continue
                with open(os.path.join(box, str(i)), "rb") as f:
                    fs.atomic_write(path, f.read(), st.st_mode & 0o7777)
                done.append({"path": path, "rel": rel, "etag": fs.etag(os.stat(path))})
            except OSError as e:
                skipped.append({"path": path, "rel": rel, "why": e.strerror or str(e)})
    if not skipped:
        shutil.rmtree(box, ignore_errors=True)
    return {"done": done, "skipped": skipped}


# -- snippets -------------------------------------------------------------
SNIPPETS = [
    ("python", "main", "Main function", 'def main():\n\t${1:pass}\n\n\nif __name__ == "__main__":\n\tmain()\n'),
    ("python", "cli", "Command line arguments", 'import argparse\n\nparser = argparse.ArgumentParser(description="${1:What this does}")\nparser.add_argument("${2:path}")\nparser.add_argument("--${3:verbose}", action="store_true")\nargs = parser.parse_args()\n${4}'),
    ("python", "readlines", "Read a file line by line", 'with open("${1:file.txt}", encoding="utf-8") as f:\n\tfor line in f:\n\t\t${2:print(line.rstrip())}'),
    ("python", "sqlite", "SQLite query", 'import sqlite3\n\nwith sqlite3.connect("${1:data.db}") as db:\n\trows = db.execute("SELECT * FROM ${2:items} WHERE ${3:id} = ?", (${4:1},)).fetchall()'),
    ("python", "dataclass", "Data class", "from dataclasses import dataclass\n\n\n@dataclass\nclass ${1:Item}:\n\t${2:name}: ${3:str}\n"),
    ("python", "test", "Unit test", "import unittest\n\n\nclass ${1:Thing}Test(unittest.TestCase):\n\tdef test_${2:works}(self):\n\t\tself.assertEqual(${3:1 + 1}, ${4:2})\n\n\nif __name__ == \"__main__\":\n\tunittest.main()\n"),
    ("javascript", "fetchjson", "Fetch JSON with errors", "const response = await fetch(${1:url});\nif (!response.ok) throw new Error(response.status + ' ' + response.statusText);\nconst ${2:data} = await response.json();\n${3}"),
    ("javascript", "listen", "Event listener", "document.querySelector('${1:#id}').addEventListener('${2:click}', event => {\n\t${3}\n});"),
    ("javascript", "debounce", "Debounce", "function debounce(fn, ms = ${1:200}) {\n\tlet timer;\n\treturn (...args) => {\n\t\tclearTimeout(timer);\n\t\ttimer = setTimeout(() => fn(...args), ms);\n\t};\n}\n${2}"),
    ("html", "page", "HTML page", '<!doctype html>\n<html lang="en">\n<head>\n\t<meta charset="utf-8">\n\t<meta name="viewport" content="width=device-width, initial-scale=1">\n\t<title>${1:Title}</title>\n</head>\n<body>\n\t${2}\n</body>\n</html>\n'),
    ("html", "form", "Labelled form", '<form action="${1:/send}" method="post">\n\t<label>${2:Name} <input name="${3:name}" required></label>\n\t<button>${4:Send}</button>\n</form>'),
    ("css", "grid", "Responsive grid", "display: grid;\ngrid-template-columns: repeat(auto-fill, minmax(${1:240px}, 1fr));\ngap: ${2:1rem};${3}"),
    ("css", "dark", "Dark mode block", "@media (prefers-color-scheme: dark) {\n\t${1::root} {\n\t\t${2:color}: ${3:#eee};\n\t}\n}"),
    ("shell", "safe", "Careful shell script", "#!/bin/sh\n# ${1:What this does}\nset -eu\ncd \"$(dirname \"$0\")\"\n${2}\n"),
    ("shell", "forfiles", "Loop over files", 'for f in ${1:*.txt}; do\n\t[ -e "$f" ] || continue\n\t${2:echo "$f"}\ndone'),
    ("markdown", "table", "Table", "| ${1:Name} | ${2:Value} |\n| --- | --- |\n| ${3:one} | ${4:1} |\n"),
]


@route("GET", "/api/dev/snippets")
def snippets(req):
    with db.connect() as c:
        return {"items": [dict(r) for r in c.execute("SELECT id,name,lang,prefix,body FROM pos_snippets ORDER BY lang,name COLLATE NOCASE")]}


@route("POST", "/api/dev/snippets/save")
def save_snippet(req):
    name, lang = " ".join(req.arg("name").split())[:80], str(req.json.get("lang") or "")
    prefix, body = str(req.json.get("prefix") or "").strip(), req.arg("body").replace("\r\n", "\n")
    if not name or not body.strip():
        raise ApiError(400, "missing", "A snippet needs a name and some text.")
    if not re.match(r"^[\w-]{0,30}$", prefix):
        raise ApiError(400, "bad_value", "The short name can have letters, digits, _ and - only.")
    if not re.match(r"^[a-z]{0,20}$", lang) or len(body) > 20000:
        raise ApiError(400, "bad_value", "Snippets are limited to 20,000 characters.")
    vals = (name, lang, prefix, body, time.time())
    with db.connect() as c:
        sid = req.json.get("id")
        if sid:
            if not c.execute("UPDATE pos_snippets SET name=?,lang=?,prefix=?,body=?,updated_at=? WHERE id=?", vals + (sid,)).rowcount:
                raise ApiError(404, "not_found", "That snippet no longer exists.")
            return {"id": sid}
        return {"id": c.execute("INSERT INTO pos_snippets(name,lang,prefix,body,updated_at) VALUES(?,?,?,?,?)", vals).lastrowid}


@route("POST", "/api/dev/snippets/delete")
def delete_snippet(req):
    with db.connect() as c:
        c.execute("DELETE FROM pos_snippets WHERE id=?", (req.arg("id", int),))


# -- how a project runs, and its Python environment -----------------------
def venv_info(path):
    """What a virtual environment contains, from its files. None if it is not one."""
    try:
        with open(os.path.join(path, "pyvenv.cfg"), encoding="utf-8") as f:
            cfg = dict((x.strip() for x in l.split("=", 1)) for l in f if "=" in l)
    except (OSError, UnicodeDecodeError):
        return None
    binary = os.path.join(path, "bin", "python")
    return {"path": path, "name": os.path.basename(path), "python": cfg.get("version") or cfg.get("version_info") or "",
            "works": os.path.exists(binary), "pip": os.path.exists(os.path.join(path, "bin", "pip"))}


def venvs(folder):
    out = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return out
    for n in names[:500]:
        full = os.path.join(folder, n)
        if os.path.isdir(full) and not os.path.islink(full):
            v = venv_info(full)
            if v:
                out.append(v)
    return out


def can_make_pip():
    """venv installs pip from files that some distributions leave out."""
    import importlib.util
    spec = importlib.util.find_spec("ensurepip")
    if not spec or not spec.submodule_search_locations:
        return False
    try:
        return any(n.endswith(".whl") for n in os.listdir(os.path.join(list(spec.submodule_search_locations)[0], "_bundled")))
    except OSError:
        return False


def run_config(folder):
    with db.connect() as c:
        r = c.execute("SELECT * FROM pos_run WHERE path=?", (folder,)).fetchone()
    out = dict(r) if r else {"path": folder, "command": "", "args": "", "cwd": "", "venv": "", "env": "[]"}
    out["env"] = json.loads(out["env"])
    out["saved"] = bool(r)
    if out["venv"] and not venv_info(out["venv"]):
        out["missing"], out["venv"] = out["venv"], ""      # deleted or moved since
    return out


def set_command(folder, command):
    with db.connect() as c:
        c.execute("INSERT OR IGNORE INTO pos_run(path,command) VALUES(?,?)", (folder, command))


def run_env(folder):
    """The same settings as environment variables, for servers."""
    r = run_config(folder)
    env = {k: v for k, v in r["env"]}
    if r["venv"]:
        env["VIRTUAL_ENV"] = r["venv"]
        env["PATH"] = os.path.join(r["venv"], "bin") + ":" + env.get("PATH", os.environ.get("PATH", ""))
    return env


def project_folder(raw):
    path = fs.resolve(raw)
    if not os.path.isdir(path):
        raise ApiError(400, "not_dir", "That folder does not exist.")
    return path


@route("GET", "/api/dev/run")
def get_run(req):
    path = project_folder(req.q("path"))
    out = run_config(path)
    if req.q("full"):
        out.update(venvs=venvs(path), can_make_pip=can_make_pip(), system_python="%d.%d.%d" % sys.version_info[:3],
                   requirements=[n for n in sorted(os.listdir(path)) if re.match(r"^requirements[\w.-]*\.txt$", n)])
    return out


@route("POST", "/api/dev/run/save")
def save_run(req):
    path = project_folder(req.arg("path"))
    old = run_config(path)
    j = dict({k: old[k] for k in ("command", "args", "cwd", "venv", "env")}, **{k: v for k, v in req.json.items() if k != "path"})
    for k in ("command", "args", "cwd", "venv"):
        if not isinstance(j[k], str) or len(j[k]) > 2000 or re.search(r"[\x00-\x1f\x7f]", j[k]):
            raise ApiError(400, "bad_value", "Commands and folders must be a single line.")
    env = []
    for kv in j["env"] if isinstance(j["env"], list) else [None]:
        if not isinstance(kv, list) or len(kv) != 2 or not all(isinstance(x, str) for x in kv) or not re.match(r"^[A-Za-z_]\w*$", kv[0], re.A):
            raise ApiError(400, "bad_env", "Variable names use letters, digits and _, and can't start with a digit.")
        if len(kv[1]) > 4000 or re.search(r"[\x00-\x1f\x7f]", kv[1]):
            raise ApiError(400, "bad_env", "The value of %s must be a single line." % kv[0])
        env.append(kv)
    cwd = j["cwd"].strip()
    if cwd:
        full = fs.resolve(cwd if cwd.startswith(("/", "~")) else os.path.join(path, cwd))
        if not os.path.isdir(full):
            raise ApiError(400, "not_dir", "The working folder does not exist.")
        cwd = os.path.relpath(full, path) if fs.inside(full, path) else full
        cwd = "" if cwd == "." else cwd
    venv = j["venv"]
    if venv:
        venv = fs.resolve(venv)
        if not venv_info(venv):
            raise ApiError(400, "not_venv", "That folder is not a Python environment.")
    with db.connect() as c:
        c.execute("INSERT OR REPLACE INTO pos_run(path,command,args,cwd,venv,env) VALUES(?,?,?,?,?,?)",
                  (path, j["command"].strip(), j["args"].strip(), cwd, venv, json.dumps(env)))
    return run_config(path)


@route("GET", "/api/dev/packages")
def packages(req):
    """Installed packages, read from their folders: running pip for this takes many seconds in iSH."""
    path = fs.resolve(req.q("path"))
    if not venv_info(path):
        raise ApiError(400, "not_venv", "That folder is not a Python environment.")
    out = []
    lib = os.path.join(path, "lib")
    for py in sorted(os.listdir(lib)) if os.path.isdir(lib) else []:
        site = os.path.join(lib, py, "site-packages")
        for n in sorted(os.listdir(site), key=str.lower) if os.path.isdir(site) else []:
            m = re.match(r"^(.+?)-([^-]+)\.(dist-info|egg-info)$", n)
            if m:
                out.append({"name": m.group(1).replace("_", "-"), "version": m.group(2)})
    return {"items": out}


# -- saved HTTP requests --------------------------------------------------
SECRET = r"auth(?!or(?!i[sz]))|(?<!max_)(?<!max-)token|secret|passw|pwd|passphrase|cookie|session|credential|signature|api[-_]?key|access[-_]?key|private[-_]?key|client[-_]?key|subscription[-_]?key|jwt|bearer|csrf|xsrf|otp"
SECRET_NAME = re.compile(SECRET, re.I)
SECRET_VALUE = re.compile(r"\b(bearer|basic|digest|negotiate|token)\s+[\w+/=.~-]{6,}|\beyJ[\w-]{8,3000}\.[\w-]+|\b(sk|pk|ghp|gho|ghs|xox[abp]|glpat|AKIA)[-_]?\w{12,}|-----BEGIN", re.I)
# Every part has a limit: an open-ended one made a long unbroken text take minutes, with the whole desktop waiting.
SECRET_FIELD = re.compile(r"(?:%s)[\w.-]{0,60}[\"']?\s{0,20}[:=>\]]|(?<![A-Za-z0-9])(?:key|sig|pass|pin|pw)[\"']?\s{0,20}[:=>\]]|(?<![A-Za-z0-9])code=" % SECRET, re.I)
SECRET_WORD = re.compile(r"(?:^|[-_.])(?:key|sig|pass|pin|pw)(?:$|[-_.])", re.I)


def clean_url(url):
    """Without a user name and password, and with the values of secret-looking parameters blanked."""
    from urllib.parse import unquote_plus
    url = re.sub(r"^(\w+://)[^/?#]*@", r"\1", url.strip()[:4000]).split("#")[0]
    head, q, query = url.partition("?")
    parts = []
    for kv in query.split("&") if q else []:
        k, eq, v = kv.partition("=")
        if eq and (SECRET_NAME.search(unquote_plus(k)) or re.match(r"^(key|sig|code|pass|pin)$", unquote_plus(k), re.I) or SECRET_VALUE.search(unquote_plus(v))):
            v = "REMOVED"
        parts.append(k + eq + v)
    return head + q + "&".join(parts)


def clean_request(j):
    """A request that is safe to keep, and the names of what was left out."""
    left = []
    if len(str(j.get("body") or "")) > 200000 or len(str(j.get("headers") or "")) > 100000:
        raise ApiError(413, "too_large", "Bodies up to 200 KB can be saved.")
    url = clean_url(j.get("url") or "")
    if url != (j.get("url") or "").strip()[:4000].split("#")[0]:
        left.append("part of the address")
    heads = []
    for line in str(j.get("headers") or "").split("\n"):
        k, _, v = line.partition(":")
        if not line.strip():
            continue
        if SECRET_NAME.search(k) or SECRET_WORD.search(k.strip()) or SECRET_VALUE.search(v) or SECRET_FIELD.search(v):
            left.append("the %s header" % k.strip()[:60])
        else:
            heads.append(line.strip()[:2000])
    body = str(j.get("body") or "")
    if body and (SECRET_FIELD.search(body) or SECRET_VALUE.search(body)):
        left.append("the body")
        body = ""
    return url, "\n".join(heads[:60]), body, left


METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")


def method_of(j):
    if j.get("method") not in METHODS:
        raise ApiError(400, "bad_value", "Unsupported method.")
    return j["method"]


@route("GET", "/api/dev/http")
def http_list(req):
    with db.connect() as c:
        return {"saved": [dict(r) for r in c.execute("SELECT id,collection,name,method,url,headers,body FROM pos_http_saved ORDER BY collection COLLATE NOCASE,name COLLATE NOCASE")],
                "log": [dict(r) for r in c.execute("SELECT at,method,url,status,ms FROM pos_http_log ORDER BY id DESC LIMIT 100")]}


@route("POST", "/api/dev/http/save")
def http_save(req):
    name = " ".join(req.arg("name").split())[:80]
    if not name or not re.match(r"^https?://", req.arg("url").strip(), re.I):
        raise ApiError(400, "missing", "A saved request needs a name and an http:// or https:// address.")
    url, heads, body, left = clean_request(req.json)
    vals = (" ".join(str(req.json.get("collection") or "").split())[:60], name, method_of(req.json), url, heads, body, time.time())
    with db.connect() as c:
        old = req.json.get("id")
        if old and c.execute("UPDATE pos_http_saved SET collection=?,name=?,method=?,url=?,headers=?,body=?,updated_at=? WHERE id=?", vals + (old,)).rowcount:
            return {"id": old, "left_out": left}
        return {"id": c.execute("INSERT INTO pos_http_saved(collection,name,method,url,headers,body,updated_at) VALUES(?,?,?,?,?,?,?)", vals).lastrowid, "left_out": left}


@route("POST", "/api/dev/http/delete")
def http_delete(req):
    with db.connect() as c:
        c.execute("DELETE FROM pos_http_saved WHERE id=?", (req.arg("id", int),))


@route("POST", "/api/dev/http/log")
def http_log(req):
    """Remember that a request was sent: method, address, status and time. Never headers or bodies."""
    if req.json.get("clear") is True:
        with db.connect() as c:
            c.execute("DELETE FROM pos_http_log")
        return
    url = clean_url(req.arg("url"))
    st, ms = req.json.get("status"), req.json.get("ms")
    with db.connect() as c:
        c.execute("INSERT INTO pos_http_log(at,method,url,status,ms) VALUES(?,?,?,?,?)",
                  (time.time(), method_of(req.json), url, st if type(st) is int else None, ms if type(ms) is int else None))
        c.execute("DELETE FROM pos_http_log WHERE id <= (SELECT MAX(id) FROM pos_http_log) - 100")
