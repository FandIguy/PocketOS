"""Shared helpers for the backend self-test (pos selftest).

Starts a second, private backend with a temporary home folder, so your files,
projects and settings are never touched. Talks to it over real HTTP and WebSocket.
"""
import base64
import http.client
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "shim"), ROOT]
import pocketd  # noqa: E402  (also repairs time.sleep in iSH)

T = {}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(method, path, body=None, headers=None, cookie=True, raw=False, port=None, host=None):
    c = http.client.HTTPConnection("127.0.0.1", port or T["port"], timeout=90)
    h = {"Host": host or "localhost:%d" % T["port"], "X-Pocket": T.get("key", "none")}
    if cookie and T.get("cookie"):
        h["Cookie"] = T["cookie"]
    h.update(headers or {})
    h = {k: v for k, v in h.items() if v is not None}
    data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    c.request(method, path, data, h)
    r = c.getresponse()
    out = r.read()
    c.close()
    if raw:
        return r, out
    return r.status, json.loads(out)


def get(url_, **q):
    from urllib.parse import urlencode
    return call("GET", url_ + ("?" + urlencode(q) if q else ""))


def post(url_, **body):
    return call("POST", url_, body)


class WS:
    def __init__(self, tid, frm=0, origin="ok", cookie=True, key=True):
        self.s = socket.create_connection(("127.0.0.1", T["port"]), 20)
        o = "http://localhost:%d" % T["port"] if origin == "ok" else origin
        req = ["GET /api/term/ws?id=%s&from=%d&k=%s HTTP/1.1" % (tid, frm, T["key"] if key else "x"), "Host: localhost:%d" % T["port"], "Upgrade: websocket",
               "Connection: Upgrade", "Sec-WebSocket-Version: 13", "Sec-WebSocket-Key: " + base64.b64encode(os.urandom(16)).decode()]
        req += ["Origin: " + o] if o else []
        req += ["Cookie: " + T["cookie"]] if cookie else []
        self.s.sendall(("\r\n".join(req) + "\r\n\r\n").encode())
        self.f = self.s.makefile("rb")
        self.status = int(self.f.readline().split()[1])
        while self.f.readline().strip():
            pass
        self.text, self.pos, self.exit = b"", frm, None

    def send(self, data, op=2):
        m = os.urandom(4)
        n = len(data)
        head = bytes([0x80 | op]) + (bytes([0x80 | n]) if n < 126 else struct.pack("!BH", 0xFE, n))
        self.s.sendall(head + m + bytes(b ^ m[i % 4] for i, b in enumerate(data)))

    def step(self):
        a, b = self.f.read(2)
        n = b & 127
        if n == 126:
            n = struct.unpack("!H", self.f.read(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", self.f.read(8))[0]
        d = self.f.read(n)
        if a & 15 == 2:
            self.pos = struct.unpack("!Q", d[:8])[0] + len(d) - 8
            self.text += d[8:]
        elif a & 15 == 1:
            self.exit = json.loads(d)["exit"]

    def until(self, want, secs=25):
        end = time.monotonic() + secs
        self.s.settimeout(secs)
        while want not in self.text:
            if time.monotonic() > end:
                raise AssertionError("waited for %r, got %r" % (want, self.text[-400:]))
            self.step()
        return self.text

    def close(self):
        self.f.close()
        self.s.close()


def start_backend():
    env = dict(os.environ, HOME=T["home"], POCKETOS_HOME=T["data"], POCKETOS_PORT=str(T["port"]), PYTHONPATH=ROOT)
    T["log"] = open(os.path.join(T["tmp"], "log"), "ab")
    T["proc"] = subprocess.Popen([sys.executable, "-m", "pocketd", "serve"], cwd=T["home"], env=env, stdout=T["log"], stderr=T["log"], stdin=subprocess.DEVNULL)
    for _ in range(300):
        try:
            if call("GET", "/api/hello")[0] == 200:
                return
        except OSError:
            pass
        if T["proc"].poll() is not None:
            break
        time.sleep(0.2)
    raise SystemExit("backend did not start:\n" + open(os.path.join(T["tmp"], "log")).read())


def begin():
    T["tmp"] = os.path.realpath(tempfile.mkdtemp(prefix="pocket-selftest-"))
    T["home"], T["data"] = os.path.join(T["tmp"], "home"), os.path.join(T["tmp"], "home", ".pocketos")
    os.makedirs(T["data"])
    T["port"] = free_port()
    import sqlite3
    c = sqlite3.connect(os.path.join(T["data"], "pocketos.db"))   # a database left by the v0.2 terminal app
    c.executescript("""CREATE TABLE projects(id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT DEFAULT '', status TEXT DEFAULT 'active', created_at TEXT NOT NULL);
      CREATE TABLE tasks(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, priority TEXT NOT NULL DEFAULT 'normal', status TEXT NOT NULL DEFAULT 'open', due_date TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
      CREATE TABLE notes(id INTEGER PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
      INSERT INTO projects(name,created_at) VALUES('POCKET OS','x'),('My Old Thing','x');
      INSERT INTO tasks(title,priority,created_at) VALUES('old task','high','x');
      INSERT INTO notes(title,body,created_at,updated_at) VALUES('Idea: a/b','hello','x','x');""")
    c.commit()
    c.close()
    os.makedirs(os.path.join(T["home"], "code", "Hollowmere"))
    start_backend()
    pin = open(os.path.join(T["data"], "run", "pin")).read().strip()
    r, body = call("POST", "/api/pair", {"pin": pin}, raw=True)
    T["key"] = json.loads(body)["key"]
    T["cookie"] = r.getheader("Set-Cookie").split(";")[0]
    T["cookie_attrs"] = r.getheader("Set-Cookie")


def end():
    if T["proc"].poll() is None:
        T["proc"].terminate()
        T["proc"].wait(30)
    shutil.rmtree(T["tmp"], ignore_errors=True)


def P(*a):
    return os.path.join(T["home"], *a)
