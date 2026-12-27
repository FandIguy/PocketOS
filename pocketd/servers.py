"""Development servers: real child processes with captured logs.

"running" is only ever reported when the process is alive AND something accepts
connections on its port.
"""
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time

from . import ROOT, config, db, fs, term
from .web import ApiError, route

_lock = threading.RLock()
PROCS = {}    # id -> {"proc", "at"}
MAX_LOG = 512 * 1024


def load():
    items = config.read_json("servers.json", [])
    return items if isinstance(items, list) else []


def save(items):
    config.write_json("servers.json", items)


def find(sid):
    for s in load():
        if s["id"] == sid:
            return s
    raise ApiError(404, "not_found", "That server is no longer in the list.")


def port_open(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def log_path(sid):
    return os.path.join(config.LOGS, "server-%s.log" % sid)


def status(s):
    rec = PROCS.get(s["id"])
    out = dict(s, state="stopped", pid=None, since=None, code=None, foreign=False)
    if rec:
        code = rec["proc"].poll()
        if code is None:
            up = port_open(s["port"])
            out.update(state="running" if up else "starting", pid=rec["proc"].pid, since=rec["at"])
            if not up and time.time() - rec["at"] > 20:
                out["state"] = "silent"     # alive, but nothing is listening on the port
            return out
        out.update(state="stopped" if rec.get("stopped") else "exited", code=code)
    out["foreign"] = port_open(s["port"])   # something else already owns this port
    return out


@route("GET", "/api/servers")
def list_servers(req):
    return {"items": [status(s) for s in load()]}


def no_secrets(folder):
    if fs.inside(config.DATA, folder):
        raise ApiError(400, "private", "Serving this folder would publish private files, including POCKET OS keys. Put the page in its own folder first.")


def clean(j, old=None):
    old = old or {}
    port = j.get("port", old.get("port"))
    if not isinstance(port, int) or isinstance(port, bool) or not 1024 <= port <= 65535:
        raise ApiError(400, "bad_port", "Use a port from 1024 to 65535.")
    if port == config.port():
        raise ApiError(400, "bad_port", "Port %d is used by POCKET OS itself." % port)
    folder = fs.resolve(j.get("dir") or old.get("dir"))
    if not os.path.isdir(folder):
        raise ApiError(400, "not_dir", "That folder does not exist.")
    cmd = j.get("cmd", old.get("cmd", ""))
    if not isinstance(cmd, str) or len(cmd) > 2000 or "\0" in cmd:
        raise ApiError(400, "bad_value", "That command is not valid.")
    if not cmd.strip():
        no_secrets(folder)
    name = str(j.get("name") or old.get("name") or os.path.basename(folder))[:60]
    return {"name": name, "dir": folder, "port": port, "cmd": cmd.strip(), "lan": j.get("lan", old.get("lan")) is True}


@route("POST", "/api/servers/save")
def save_server(req):
    with _lock:
        items = load()
        sid = req.json.get("id")
        old = find(sid) if sid else None
        if old and status(old)["pid"]:
            raise ApiError(409, "running", "Stop the server before changing it.")
        item = clean(req.json, old)
        clash = [s for s in items if s["port"] == item["port"] and s["id"] != sid]
        if clash:
            raise ApiError(409, "port_taken", "Port %d is already assigned to “%s”." % (item["port"], clash[0]["name"]))
        item["id"] = sid or secrets.token_hex(4)
        items = [s for s in items if s["id"] != item["id"]] + [item]
        save(items)
    return status(item)


@route("POST", "/api/servers/delete")
def delete_server(req):
    sid = req.arg("id")
    with _lock:
        stop(sid)
        save([s for s in load() if s["id"] != sid])
        PROCS.pop(sid, None)
        if re.match(r"^[0-9a-f]+$", sid) and os.path.exists(log_path(sid)):
            os.unlink(log_path(sid))


def run_env(folder):
    """Your own commands get the project's variables and Python environment; the built-in file server needs neither."""
    from . import dev
    return dev.run_env(folder)


def start(sid):
    with _lock:
        s = find(sid)
        rec = PROCS.get(sid)
        if rec and rec["proc"].poll() is None:
            return status(s)
        if port_open(s["port"]):
            raise ApiError(409, "port_busy", "Port %d is already in use by another program. Stop it, or choose a different port." % s["port"])
        folder = fs.resolve(s["dir"])
        if not os.path.isdir(folder):
            raise ApiError(400, "not_dir", "The folder %s no longer exists." % s["dir"])
        if not s["cmd"]:
            no_secrets(folder)
        bind = "0.0.0.0" if s.get("lan") else "127.0.0.1"
        argv = ["/bin/sh", "-c", s["cmd"]] if s["cmd"] else \
            [sys.executable, os.path.join(ROOT, "pocketd", "static_server.py"), folder, str(s["port"]), bind]
        with open(log_path(sid), "wb") as log:
            log.write(("$ %s\n" % (s["cmd"] or "static server, port %d" % s["port"])).encode())
            log.flush()
            proc = subprocess.Popen(argv, cwd=folder, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                                    env=term.child_env(dict(run_env(folder) if s["cmd"] else {}, **{"PORT": str(s["port"]), "HOST": bind, "PYTHONUNBUFFERED": "1", "TERM": "dumb"})))
        PROCS[sid] = {"proc": proc, "at": time.time()}
        db.activity("server", "Started %s on port %d" % (s["name"], s["port"]), folder)
    return status(s)


def stop(sid):
    rec = PROCS.get(sid)
    if not rec:
        return
    rec["stopped"] = True
    p = rec["proc"]
    # The group can outlive its leader (sh exits before the server it ran), so wait for the
    # whole group, giving programs time to finish cleanly before forcing them.
    for sig, wait in ((signal.SIGTERM, 4), (signal.SIGKILL, 2)):
        try:
            os.killpg(p.pid, sig)
            end = time.monotonic() + wait
            while time.monotonic() < end:
                p.poll()
                os.killpg(p.pid, 0)      # raises once nothing is left
                time.sleep(0.05)
        except OSError:
            break
    p.poll()


@route("POST", "/api/servers/start")
def start_server(req):
    return start(req.arg("id"))


@route("POST", "/api/servers/stop")
def stop_server(req):
    s = find(req.arg("id"))
    stop(s["id"])
    out = status(s)
    if out["pid"]:
        raise ApiError(500, "stop_failed", "The server did not stop. Process %d is still running." % out["pid"])
    return out


@route("POST", "/api/servers/restart")
def restart_server(req):
    s = find(req.arg("id"))
    stop(s["id"])
    for _ in range(20):
        if not port_open(s["port"]):
            break
        time.sleep(0.1)
    return start(s["id"])


@route("GET", "/api/servers/log")
def server_log(req):
    path = log_path(find(req.q("id"))["id"])
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(max(0, size - 64 * 1024))
            text = f.read().decode("utf-8", "replace")
        if size > MAX_LOG:              # O_APPEND is not set, so truncating is not safe while running
            text = "(showing the last 64 KB of %d KB)\n" % (size // 1024) + text
    except FileNotFoundError:
        text = ""
    return {"text": text}


def stop_all():
    for sid in list(PROCS):
        stop(sid)
