"""Saved SSH connections. The desktop only builds the command; ssh runs in a Terminal window,
so passwords and passphrases go straight to it and are never seen or stored here."""
import os
import re
import shutil
import socket
import time

from . import config, db
from .web import ApiError, route


@db.migration("remote-1")
def _schema(c):
    c.execute("CREATE TABLE pos_hosts (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, host TEXT NOT NULL, user TEXT NOT NULL, "
              "port INTEGER NOT NULL DEFAULT 22, folder TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', used_at REAL NOT NULL DEFAULT 0)")


def clean(j):
    host, user = str(j.get("host") or "").strip(), str(j.get("user") or "").strip()
    port, folder = j.get("port", 22), str(j.get("folder") or "").strip()
    # These become ssh arguments, so nothing that could be read as an option is accepted.
    if not re.match(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$|^[0-9A-Fa-f:]*:[0-9A-Fa-f:.]*$", host):
        raise ApiError(400, "bad_host", "Enter a host name or address, such as raspberrypi.local or 192.168.1.20.")
    if not re.match(r"^[A-Za-z_][A-Za-z0-9._-]{0,63}$", user):
        raise ApiError(400, "bad_user", "Enter the user name you log in with, such as pi.")
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
        raise ApiError(400, "bad_port", "The port must be from 1 to 65535. SSH normally uses 22.")
    if len(folder) > 500 or re.search(r"[\x00-\x1f\x7f]", folder):
        raise ApiError(400, "bad_value", "That folder name can’t be used.")
    return {"name": (" ".join(str(j.get("name") or "").split()) or host)[:60], "host": host, "user": user, "port": port, "folder": folder, "note": str(j.get("note") or "")[:500]}


def keys():
    d = os.path.join(config.HOME, ".ssh")
    out = []
    for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if n.endswith(".pub") and os.path.isfile(os.path.join(d, n[:-4])):
            with open(os.path.join(d, n), encoding="utf-8", errors="replace") as f:
                text = f.read(5000).strip()
            if re.match(r"^(ssh-|ecdsa-|sk-)", text) and "\n" not in text:
                out.append({"name": n[:-4], "public": text, "path": os.path.join(d, n)})
    return out


@route("GET", "/api/remote")
def list_hosts(req):
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM pos_hosts ORDER BY used_at DESC, name")]
    return {"items": rows, "ssh": bool(shutil.which("ssh")), "keygen": bool(shutil.which("ssh-keygen")), "rsync": bool(shutil.which("rsync")), "keys": keys()}


@route("POST", "/api/remote/save")
def save(req):
    v = clean(req.json)
    with db.connect() as c:
        if req.json.get("id"):
            c.execute("UPDATE pos_hosts SET name=?,host=?,user=?,port=?,folder=?,note=? WHERE id=?", (*v.values(), req.arg("id", int)))
            return dict(v, id=req.json["id"])
        return dict(v, id=c.execute("INSERT INTO pos_hosts(name,host,user,port,folder,note) VALUES(?,?,?,?,?,?)", tuple(v.values())).lastrowid)


@route("POST", "/api/remote/used")
def used(req):
    with db.connect() as c:
        c.execute("UPDATE pos_hosts SET used_at=? WHERE id=?", (time.time(), req.arg("id", int)))


@route("POST", "/api/remote/delete")
def delete(req):
    with db.connect() as c:
        c.execute("DELETE FROM pos_hosts WHERE id=?", (req.arg("id", int),))


@route("POST", "/api/remote/check")
def check(req):
    """Is anything listening, and does it say it is SSH? Nothing is sent."""
    v = clean(req.json)
    t = time.monotonic()
    try:
        with socket.create_connection((v["host"], v["port"]), 6) as s:
            s.settimeout(4)
            ms = int((time.monotonic() - t) * 1000)
            banner = s.recv(255).split(b"\n")[0].decode("ascii", "replace").strip()
    except socket.gaierror:
        return {"ok": False, "text": "That name could not be found. Try the address instead; names ending in .local do not work in iSH."}
    except socket.timeout:
        return {"ok": False, "text": "No answer. Check that it is on, on the same network, and that iSH may use the local network (iPhone Settings, Privacy & Security, Local Network)."}
    except OSError as e:
        return {"ok": False, "text": "Could not connect: %s." % (e.strerror or e)}
    if not banner.startswith("SSH-"):
        return {"ok": False, "text": "Something answered on port %d, but it is not SSH." % v["port"]}
    return {"ok": True, "text": "Ready: %s, %d ms." % (re.sub(r"[^\x20-\x7e]", "", banner)[:60], ms)}
