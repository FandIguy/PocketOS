"""System monitor data: only what this system really reports.

iSH fills in few of Linux's numbers. A zero that means "not provided" is returned as None, so the
page can say so instead of drawing it. In iSH, looking up exe, cwd or fd of ANOTHER process can
crash the whole app if that process is just ending (fs/proc/pid.c uses its memory map without
checking), so only stat and cmdline are ever read for those.
"""
import os
import shutil
import signal
import threading
import time

from . import archive, config, db, fs, servers, system, term
from .web import ApiError, route

PROC = "/proc"


def read(path, limit=65536):
    try:
        with open(path, "rb") as f:
            return f.read(limit).decode("utf-8", "replace")
    except OSError:
        return ""


def cpu_ticks():
    """[busy, total] since start-up for the whole device, or None. iSH passes on what iOS reports."""
    parts = read(PROC + "/stat").split("\n")[0].split()
    try:
        v = [int(x) for x in parts[1:9]]
    except ValueError:
        return None
    if len(v) < 4 or not sum(v):
        return None
    idle = v[3] + (v[4] if len(v) > 4 else 0)
    return [sum(v) - idle, sum(v)]


def own_memory():
    try:
        pages = int(read(PROC + "/self/statm").split()[1])
        return pages * os.sysconf("SC_PAGE_SIZE") or None
    except (ValueError, IndexError, OSError):
        return None


def own_files():
    try:
        return len(os.listdir(PROC + "/self/fd")) - 1        # not the one used for looking
    except OSError:
        return None


@route("GET", "/api/monitor")
def overview(req):
    mem = system.meminfo()
    disk = shutil.disk_usage(config.HOME)
    try:
        load = [round(x, 2) for x in os.getloadavg()]
    except OSError:
        load = None
    up = read(PROC + "/uptime").split()
    used = {}
    if mem.get("MemTotal"):
        free = mem.get("MemAvailable") or mem.get("MemFree") or 0
        used = {"total": mem["MemTotal"], "free": free}
    return {"at": time.time(), "ish": system.is_ish(), "cpu": cpu_ticks(), "load": load, "memory": used or None,
            "disk": {"total": disk.total, "free": disk.free, "used": disk.used}, "uptime": float(up[0]) if up else None,
            "backend": {"pid": os.getpid(), "uptime": time.time() - system.STARTED, "threads": threading.active_count(), "files": own_files(), "memory": own_memory()},
            "terminals": sum(t.exit is None for t in list(term.TERMS.values())), "servers": sum(r["proc"].poll() is None for r in list(servers.PROCS.values())),
            "jobs": sum(j.state == "running" for j in list(archive.JOBS.values()))}


# -- processes -------------------------------------------------------------
def one(pid):
    raw = read("%s/%d/stat" % (PROC, pid), 4096)
    a, b = raw.find("("), raw.rfind(")")
    rest = raw[b + 2:].split()
    if a < 0 or len(rest) < 4:
        return None
    try:
        rss = int(rest[21]) * os.sysconf("SC_PAGE_SIZE")
    except (ValueError, IndexError, OSError):
        rss = 0
    cmd = " ".join(read("%s/%d/cmdline" % (PROC, pid), 2000).split("\0")).strip()
    return {"pid": pid, "name": raw[a + 1:b], "state": rest[0], "ppid": int(rest[1]), "pgid": int(rest[2]), "sid": int(rest[3]),
            "threads": int(rest[17]) if len(rest) > 17 and rest[17].isdigit() else None, "memory": rss or None, "cmd": cmd[:400]}


def processes():
    me = os.getpid()
    mine = {t.native_id for t in threading.enumerate() if getattr(t, "native_id", None)} - {me}
    pids = [int(p) for p in os.listdir(PROC) if p.isdigit()]
    rows = {}
    for p in sorted(pids)[:2000]:
        r = one(p) if p not in mine else None
        if r:
            rows[p] = r
    terms = {t.proc.pid: t for t in list(term.TERMS.values()) if t.exit is None}
    names = {s["id"]: s["name"] for s in servers.load()}
    procs = {r["proc"].pid: names.get(k, "server") for k, r in list(servers.PROCS.items())}

    def child_of_mine(r):
        for _ in range(50):
            if r["ppid"] == me or r["ppid"] in mine:      # iSH names the thread that started it as the parent
                return True
            r = rows.get(r["ppid"])
            if not r:
                return False
        return False
    for p, r in rows.items():
        r["owner"], r["child"] = None, p != me and child_of_mine(r)
        t = terms.get(r["sid"]) or terms.get(r["pgid"]) or terms.get(p)
        s = procs.get(r["sid"]) or procs.get(r["pgid"]) or procs.get(p)
        if p == me:
            r["owner"] = "POCKET OS itself"
        elif t:
            r["owner"] = "Terminal" + (": " + t.title if t.title else "")
        elif s:
            r["owner"] = "Server: " + s
        elif system._awake["proc"] and p == system._awake["proc"].pid:
            r["owner"] = "Keeps iSH awake"
        elif r["child"]:
            r["owner"] = "Started by POCKET OS"
        r["child"] = r["child"] or bool(t or s) and p != me
        r["locked"] = p == 1 or p == me
    return list(rows.values())


@route("GET", "/api/monitor/processes")
def list_processes(req):
    if not os.path.isdir(PROC + "/1") and not read(PROC + "/self/stat"):
        return {"items": [], "missing": "The /proc file system is not mounted here, so processes can't be listed."}
    return {"items": processes(), "missing": None}


def alive(pid):
    r = one(pid)
    return bool(r and r["state"] != "Z")


@route("POST", "/api/monitor/kill")
def kill(req):
    """Ask a process to stop, or force it. The caller repeats the command line it saw, because
    process numbers are reused and the number alone could by now mean something else."""
    pid = req.arg("pid", int)
    if pid <= 1 or pid == os.getpid() or pid in {t.native_id for t in threading.enumerate() if getattr(t, "native_id", None)}:
        raise ApiError(403, "protected", "Stopping that would end iSH or POCKET OS itself. Use “pos stop” in iSH, or Settings.")
    if req.json.get("confirm") is not True:
        raise ApiError(400, "confirm", "Stopping a process needs confirmation.")
    r = one(pid)
    if not r or r["state"] == "Z":
        raise ApiError(404, "gone", "That process has already ended.")
    if req.json.get("cmd") != r["cmd"]:
        raise ApiError(409, "changed", "Process %d is a different program now. Nothing was stopped." % pid)
    if system._awake["proc"] and pid == system._awake["proc"].pid:
        raise ApiError(403, "protected", "This keeps iSH awake. Switch it off in Settings, System.")
    try:
        os.kill(pid, signal.SIGKILL if req.json.get("force") is True else signal.SIGTERM)
    except ProcessLookupError:
        raise ApiError(404, "gone", "That process has already ended.")
    end = time.monotonic() + 3
    while alive(pid) and time.monotonic() < end:
        time.sleep(0.1)
    return {"stopped": not alive(pid)}


# -- database --------------------------------------------------------------
@route("GET", "/api/monitor/database")
def database(req):
    size = os.path.getsize(db.PATH)
    with db.connect() as c:
        page, pages, spare = (c.execute("PRAGMA " + p).fetchone()[0] for p in ("page_size", "page_count", "freelist_count"))
        tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        rows = {t: c.execute('SELECT COUNT(*) FROM "%s"' % t.replace('"', '""')).fetchone()[0] for t in tables[:80] if "_fts" not in t}
        done = [r[0] for r in c.execute("SELECT name FROM pos_migrations ORDER BY at")]
    return {"size": size, "unused": page * spare, "pages": pages, "tables": [{"name": t, "rows": n} for t, n in rows.items()], "migrations": done}


@route("POST", "/api/monitor/database/check")
def check_database(req):
    t = time.monotonic()
    with db.connect() as c:
        out = [r[0] for r in c.execute("PRAGMA integrity_check(20)")]
    return {"ok": out == ["ok"], "messages": out[:20], "ms": int((time.monotonic() - t) * 1000)}


# -- folders and cleaning up ----------------------------------------------
NAMED = {"trash": "Trash", "backups": "Automatic database copies", "logs": "Logs", "apps": "Installed apps", "run": "Working files", "revisions": "Earlier versions of notes"}


def measure(path, end):
    size = files = 0
    if os.path.isfile(path):
        return os.path.getsize(path), 1, False
    for base, dirs, names in os.walk(path):
        for n in names:
            files += 1
            try:
                size += os.lstat(os.path.join(base, n)).st_size
            except OSError:
                pass
            if files % 64 == 0 and time.monotonic() > end:
                return size, files, True
    return size, files, False


def old_logs():
    """Logs nobody writes to any more: the previous run, and servers that were removed."""
    live = {"server-%s.log" % s["id"] for s in servers.load()} | {"backend.log"}
    return [os.path.join(config.LOGS, n) for n in os.listdir(config.LOGS) if n not in live and os.path.isfile(os.path.join(config.LOGS, n))]


def old_copies(keep=3):
    names = sorted((n for n in os.listdir(config.BACKUPS) if n.startswith("db-") and n.endswith(".sqlite")), key=lambda n: os.path.getmtime(os.path.join(config.BACKUPS, n)))
    return [os.path.join(config.BACKUPS, n) for n in names[:-keep]]


def old_trash(days=30):
    out, limit = [], time.time() - days * 86400
    for tid in os.listdir(config.TRASH):
        meta = config.read_json("trash/%s/meta.json" % tid, {})
        if isinstance(meta, dict) and 0 < (meta.get("at") or 0) < limit:
            out.append(os.path.join(config.TRASH, tid))
    return out


def old_apps():
    return [os.path.join(config.APPS, ".previous", n) for n in os.listdir(os.path.join(config.APPS, ".previous"))] if os.path.isdir(os.path.join(config.APPS, ".previous")) else []


CLEAN = {"trash": ("Empty the trash", "Everything in the trash is deleted for good.", lambda: [os.path.join(config.TRASH, t) for t in os.listdir(config.TRASH)]),
         "trash-old": ("Delete trash older than 30 days", "Items that have been in the trash for over 30 days are deleted for good.", old_trash),
         "logs": ("Delete old logs", "The log of the previous run and of servers you removed. Logs in use stay.", old_logs),
         "copies": ("Delete old database copies", "POCKET OS copies its database before updates. The newest three stay.", old_copies),
         "previous": ("Delete earlier app versions", "Installed apps can then no longer go back to the version before.", old_apps)}


@route("GET", "/api/monitor/storage")
def storage(req):
    end, folders = time.monotonic() + 5, []
    for n in sorted(os.listdir(config.DATA)):
        full = os.path.join(config.DATA, n)
        if n.startswith(".") or not os.path.isdir(full) or os.path.islink(full):
            continue
        size, files, cut = measure(full, end)
        folders.append({"id": n, "name": NAMED.get(n, n[:1].upper() + n[1:]), "size": size, "files": files, "partial": cut})
    folders.append({"id": "db", "name": "Database", "size": os.path.getsize(db.PATH), "files": 1, "partial": False})
    for name, path in (("Backups", os.path.join(config.HOME, "Backups")), ("Copies made by the installer", os.path.join(config.HOME, "pocketos-backups"))):
        if os.path.isdir(path):
            size, files, cut = measure(path, end)
            folders.append({"id": path, "name": name, "path": path, "size": size, "files": files, "partial": cut})
    actions = []
    for key, (label, text, find) in CLEAN.items():
        got = find()
        if got:
            actions.append({"id": key, "label": label, "text": text, "count": len(got), "size": sum(measure(p, end)[0] for p in got)})
    return {"folders": sorted(folders, key=lambda f: -f["size"]), "actions": actions}


@route("POST", "/api/monitor/clean")
def clean(req):
    what = req.arg("what")
    if what not in CLEAN:
        raise ApiError(400, "bad_value", "Unknown clean-up.")
    if req.json.get("confirm") is not True:
        raise ApiError(400, "confirm", "Permanent deletion needs confirmation.")
    freed = n = 0
    for p in CLEAN[what][2]():
        size = measure(p, time.monotonic() + 5)[0]
        if os.path.isdir(p) and not os.path.islink(p):
            shutil.rmtree(p)
        else:
            os.unlink(p)
        freed, n = freed + size, n + 1
    return {"removed": n, "freed": freed}


# -- logs ------------------------------------------------------------------
@route("GET", "/api/monitor/logs")
def logs(req):
    names = {"server-%s.log" % s["id"]: "Server: " + s["name"] for s in servers.load()}
    names.update({"backend.log": "POCKET OS", "backend.log.old": "POCKET OS, previous run", "autostart.log": "Start with iSH"})
    out = []
    for n in os.listdir(config.LOGS):
        full = os.path.join(config.LOGS, n)
        if os.path.isfile(full) and not os.path.islink(full):
            st = os.stat(full)
            out.append({"id": n, "name": names.get(n, n), "size": st.st_size, "mtime": st.st_mtime})
    return {"items": sorted(out, key=lambda i: (i["id"] != "backend.log", -i["mtime"]))}


@route("GET", "/api/monitor/log")
def one_log(req):
    n = req.q("id") or ""
    if n not in os.listdir(config.LOGS):
        raise ApiError(404, "not_found", "That log no longer exists.")
    with fs.open_regular(os.path.join(config.LOGS, n)) as f:
        size = os.fstat(f.fileno()).st_size
        f.seek(max(0, size - 96 * 1024))
        text = f.read().decode("utf-8", "replace")
    if size > 96 * 1024:
        text = text.split("\n", 1)[-1]
    return {"text": text, "size": size, "cut": size > 96 * 1024}


# -- installed apps --------------------------------------------------------
@route("GET", "/api/monitor/apps")
def app_health(req):
    from . import apps
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM pos_apps ORDER BY id")]
        errs = {r[0]: {"count": r[1], "at": r[2], "text": r[3]} for r in c.execute("SELECT app, COUNT(*), MAX(at), text FROM pos_app_errors GROUP BY app")}
        data = {r[0]: r[1] for r in c.execute("SELECT app, SUM(LENGTH(CAST(value AS BLOB))) FROM pos_app_data GROUP BY app")}
    out = []
    for r in rows:
        d = apps.describe(r)
        out.append({"id": r["id"], "name": d.get("name") or r["id"], "version": r["version"], "enabled": bool(r["enabled"]), "broken": d.get("broken"),
                    "errors": errs.get(r["id"]), "data": data.get(r["id"], 0)})
    return {"items": out}
