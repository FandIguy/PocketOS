"""Real shell sessions on pseudo-terminals.

Sessions belong to the backend, not the page: Safari can drop or reload the tab and
reattach. Output is kept in a ring buffer addressed by absolute byte offset, so a
reconnecting client asks for exactly what it missed.

Each terminal has ONE thread that both reads and writes the pseudo-terminal. This is not
a style choice. In iSH (fs/tty.c), reading or polling the master side takes the master's
lock and then the slave's, while writing input that is echoed takes them the other way
round. A read and a write that overlap can therefore deadlock, and because the reader
also holds the global process lock, all of iSH freezes. tests/hammer.py reproduces it.
"""
import base64
import errno
import fcntl
import json
import os
import pwd
import secrets
import select
import signal
import struct
import subprocess
import termios
import threading
import time

from . import ROOT, SHIM, auth, config, fs
from .web import ApiError, route

KEEP = 256 * 1024
TTY_BUFFER = 4096        # both Linux and iSH
MAX_SESSIONS = 8
_lock = threading.Lock()
TERMS = {}


def child_env(extra=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("POCKETOS_")}
    env.update(TERM="xterm-256color", COLORTERM="truecolor", HOME=config.HOME, LANG=env.get("LANG") or "C.UTF-8")
    paths = [p for p in env.get("PYTHONPATH", "").split(":") if p and p not in (SHIM, ROOT)]
    env["PYTHONPATH"] = ":".join([SHIM] + paths)
    env.update(extra or {})
    return env


def login_shell():
    try:
        sh = pwd.getpwuid(os.getuid()).pw_shell
    except KeyError:
        sh = ""
    return sh if sh and os.access(sh, os.X_OK) else "/bin/sh"


UNBURIED = set()      # terminals whose shell has not been collected yet
GRACE = [10]          # seconds without any other process in the session before it is


def exit_code(kind, status):
    """As subprocess gives it. iSH puts the raw wait status where Linux puts the code."""
    if status > 255 or status and kind not in (os.CLD_EXITED, os.CLD_KILLED, os.CLD_DUMPED):
        return os.WEXITSTATUS(status) if os.WIFEXITED(status) else -os.WTERMSIG(status)
    return -status if kind in (os.CLD_KILLED, os.CLD_DUMPED) else status


class Term:
    def __init__(self, cwd, cols, rows, title=""):
        self.id = secrets.token_hex(6)
        self.title, self.created = title, time.time()
        self.buf, self.start = bytearray(), 0
        self.cond = threading.Condition()
        self.exit = None
        self.rows, self.cols = rows, cols
        self.shell = login_shell()
        self.gone = self.buried = False
        self.io = threading.Lock()        # held while writing, and around anything else that touches the master
        self.pending = bytearray()
        self.wake_r, self.wake_w = os.pipe()
        self.master, self.slave = os.openpty()
        for fd in (self.master, self.wake_r, self.wake_w):
            os.set_blocking(fd, False)
        try:   # iSH leaves this flag uninitialised; when it happens to be set, output gets stray NUL bytes
            fcntl.ioctl(self.master, termios.TIOCPKT, struct.pack("i", 0))
        except OSError:
            pass
        self.resize(cols, rows)
        # setsid + opening the tty makes it the controlling terminal, which is what gives
        # Ctrl-C, Ctrl-Z and job control. The slave stays open here until the shell exits,
        # because reading a master with no slave fails with EIO.
        self.proc = subprocess.Popen(
            ["/bin/sh", "-c", 'exec <"$0" >"$0" 2>&1; exec "$1" -l', os.ttyname(self.slave), self.shell],
            cwd=cwd, env=child_env(), start_new_session=True, close_fds=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        UNBURIED.add(self)
        threading.Thread(target=self._pump, daemon=True).start()
        threading.Thread(target=self._reap, daemon=True).start()

    def _pump(self):
        poll = select.poll()
        poll.register(self.master, select.POLLIN)
        poll.register(self.wake_r, select.POLLIN)
        wait = None
        try:
            while True:
                for fd, _ in poll.poll(wait):
                    if fd == self.wake_r:
                        os.read(self.wake_r, 4096)
                    elif not self._read():
                        return
                wait = self._write()
        finally:
            with self.io:
                self.gone = True
                for fd in (self.master, self.wake_r, self.wake_w):
                    os.close(fd)

    def _read(self):
        try:
            data = os.read(self.master, 65536)
        except BlockingIOError:
            return True
        except OSError:
            return False          # EIO: the shell has exited and everything was read
        if not data:
            return False
        with self.cond:
            self.buf += data
            extra = len(self.buf) - KEEP
            if extra > 0:
                del self.buf[:extra]
                self.start += extra
            self.cond.notify_all()
        return True

    def _write(self):
        """Send a little of the pending input. Returns how long to poll before trying again."""
        with self.io:
            if not self.pending:
                return None
            room = TTY_BUFFER - self._queued()
            if room <= 0 and 3 in self.pending:     # Ctrl-C must get through to a program that stopped reading
                del self.pending[:self.pending.index(3)]
                room = 1
            if room <= 0:
                return 40
            chunk = bytes(self.pending[:min(room, 256)])
            try:
                n = os.write(self.master, chunk)
            except BlockingIOError:
                return 40
            except OSError as e:
                if e.errno != errno.EIO:
                    raise
                self.pending.clear()
                return None
            del self.pending[:n]
            return 0 if self.pending else None

    def _queued(self):
        """Bytes typed but not yet read by the program. iSH reports a partial write as complete, so never overfill."""
        if self.exit is not None:
            return 0
        try:
            return struct.unpack("i", fcntl.ioctl(self.slave, termios.FIONREAD, b"\0\0\0\0"))[0]
        except OSError:
            return 0

    def _members(self):
        """Other processes that still belong to this terminal's session."""
        out = []
        for n in os.listdir("/proc"):
            if n.isdigit() and int(n) != self.proc.pid:
                try:
                    with open("/proc/%s/stat" % n) as f:
                        v = f.read().rpartition(")")[2].split()
                        if int(v[3]) == self.proc.pid and v[0] != "Z":
                            out.append(int(n))
                except (OSError, ValueError, IndexError):
                    pass
        return out

    def _bury(self):
        """Clean up the ended shell, but only after everything it started has gone.

        iSH crashes as a whole when the last process of a terminal session is cleaned up after the
        shell that led the session (kernel/group.c, task_leave_session: pid_get() returns NULL).
        "sleep 60 &" and then "exit" is enough. As long as the shell is not collected, that can't happen."""
        nap, last = .1, time.monotonic()
        while True:
            if self._members():
                last = time.monotonic()
            elif time.monotonic() - last > GRACE[0]:       # ended processes that init has not collected yet are not listed in /proc
                break
            time.sleep(nap)
            nap = min(nap * 1.5, .3 if GRACE[0] < 5 else 2)
        self.proc.wait()
        self.buried = True
        UNBURIED.discard(self)

    def _reap(self):
        try:
            r = os.waitid(os.P_PID, self.proc.pid, os.WEXITED | os.WNOWAIT)
            code = exit_code(r.si_code, r.si_status)
        except (AttributeError, OSError):       # no waitid here
            code = self.proc.wait()
        threading.Thread(target=self._bury, daemon=True).start()
        with self.io:
            self.exit = code
            os.close(self.slave)      # lets the pump drain and finish
        with self.cond:
            self.cond.notify_all()

    @property
    def end(self):
        return self.start + len(self.buf)

    def read(self, offset, wait):
        """(offset, bytes, exit) from offset on, blocking up to wait seconds for something new."""
        with self.cond:
            if offset >= self.end and self.exit is None:
                self.cond.wait(wait)
            if offset > self.end or offset < self.start:
                offset = self.start
            return offset, bytes(self.buf[offset - self.start:]), self.exit

    def write(self, data):
        with self.io:
            if self.gone or self.exit is not None:
                return
            if len(self.pending) + len(data) > 4 * 1024 * 1024:
                raise ApiError(413, "too_large", "The program is not reading its input. Paste less at once.")
            self.pending += data
            try:
                os.write(self.wake_w, b"x")
            except BlockingIOError:
                pass                      # already awake

    def resize(self, cols, rows):
        self.cols, self.rows = max(2, min(cols, 500)), max(1, min(rows, 300))
        with self.io:
            if self.exit is None:
                fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", self.rows, self.cols, 0, 0))

    def foreground(self):
        with self.io:
            try:
                return 0 if self.gone else os.tcgetpgrp(self.master)
            except OSError:
                return 0

    def busy(self):
        fg = self.foreground()
        return bool(fg and fg != self.proc.pid and self.exit is None)

    def kill_foreground(self):
        fg = self.foreground()
        if self.exit is not None or not fg or fg == self.proc.pid:
            return False
        try:
            os.killpg(fg, signal.SIGTERM)
        except ProcessLookupError:
            return True

        def finish():
            time.sleep(1.5)
            if self.foreground() == fg:
                try:
                    os.killpg(fg, signal.SIGKILL)
                except OSError:
                    pass
        threading.Thread(target=finish, daemon=True).start()
        return True

    def cwd(self):
        try:
            return os.readlink("/proc/%d/cwd" % self.proc.pid)
        except OSError:
            return None

    def close(self):
        if self.exit is None:
            fg = self.foreground()
            for pg in {fg, self.proc.pid} - {0}:
                for sig in (signal.SIGHUP, signal.SIGCONT):
                    try:
                        os.killpg(pg, sig)
                    except OSError:
                        pass
            end = time.monotonic() + 1.5
            while self.exit is None and time.monotonic() < end:
                time.sleep(.05)           # not proc.wait(): see _bury()
            if self.exit is None:
                for pg in {fg, self.proc.pid} - {0}:
                    try:
                        os.killpg(pg, signal.SIGKILL)
                    except OSError:
                        pass

    def info(self):
        return {"id": self.id, "title": self.title, "cwd": self.cwd() if self.exit is None else None, "busy": self.busy(),
                "exit": self.exit, "shell": os.path.basename(self.shell), "created": self.created, "pid": self.proc.pid}


def get(tid):
    t = TERMS.get(tid)
    if not t:
        raise ApiError(404, "no_term", "That terminal session has ended.")
    return t


def number(v, default):
    return v if isinstance(v, int) and not isinstance(v, bool) else default


@route("GET", "/api/term/list")
def list_terms(req):
    return {"items": [t.info() for t in list(TERMS.values())]}


@route("POST", "/api/term/open")
def open_term(req):
    cwd = fs.resolve(req.json.get("cwd") or "~")
    if not os.path.isdir(cwd):
        raise ApiError(400, "not_dir", "That folder does not exist.")
    with _lock:
        for k in [k for k, t in TERMS.items() if t.exit is not None]:
            TERMS.pop(k)
        if len(TERMS) >= MAX_SESSIONS:
            raise ApiError(429, "too_many", "%d terminals are already running. Close one from the Terminal menu first." % MAX_SESSIONS)
        t = Term(cwd, number(req.json.get("cols"), 80), number(req.json.get("rows"), 24), str(req.json.get("title") or "")[:60])
        TERMS[t.id] = t
    cmd = req.json.get("run")
    if isinstance(cmd, str) and cmd:
        t.write(cmd.encode() + b"\n")
    return t.info()


@route("POST", "/api/term/close")
def close_term(req):
    t = TERMS.pop(req.arg("id"), None)
    if t:
        t.close()
    return {"closed": bool(t)}


@route("POST", "/api/term/kill")
def kill_term(req):
    return {"killed": get(req.arg("id")).kill_foreground()}


@route("GET", "/api/term/ws")
def ws_term(req):
    t = get(req.q("id"))
    if not auth.check_key(req.h.session, req.q("k")):
        raise ApiError(401, "unpaired", "This browser needs to be paired again.")
    raw = req.q("from", "0")
    offset = int(raw) if raw.isdigit() else 0
    ws = req.h.upgrade()

    def sender():
        pos = offset
        try:
            while ws.open:
                at, data, code = t.read(pos, 15)
                if at != pos or data:
                    # 8-byte absolute offset, then raw terminal bytes
                    ws.send(struct.pack("!Q", at) + data)
                    pos = at + len(data)
                elif code is not None:
                    ws.send(json.dumps({"exit": code}).encode(), 1)
                    break
                else:
                    ws.send(b"", 9)      # keep-alive ping, also detects a dead tab
        except OSError:
            pass
        ws.close()

    threading.Thread(target=sender, daemon=True).start()
    try:
        while True:
            msg = ws.recv()
            if msg is None:
                break
            op, data = msg
            if op == 2:
                t.write(data)
            else:
                size = json.loads(data.decode())
                t.resize(int(size["cols"]), int(size["rows"]))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    ws.close()
    return NotImplemented


# Plain-HTTP fallback, used by the client only when WebSockets fail.
@route("GET", "/api/term/poll")
def poll_term(req):
    t = get(req.q("id"))
    raw = req.q("from", "0")
    at, data, code = t.read(int(raw) if raw.isdigit() else 0, 20)
    return {"at": at, "data": base64.b64encode(data).decode(), "exit": code if not data else None}


@route("POST", "/api/term/input")
def input_term(req):
    t = get(req.arg("id"))
    if isinstance(req.json.get("data"), str):
        t.write(req.json["data"].encode())
    if req.json.get("cols"):
        t.resize(number(req.json.get("cols"), 80), number(req.json.get("rows"), 24))
    return None


def close_all():
    """End every terminal and what still runs in it, also jobs left behind by terminals that were closed earlier."""
    GRACE[0] = 1.2
    for t in list(TERMS.values()):
        t.close()
    for sig, secs in ((signal.SIGTERM, 2), (signal.SIGKILL, 3)):
        left = {t: t._members() for t in list(UNBURIED)}
        for pid in [p for ps in left.values() for p in ps]:
            try:
                os.kill(pid, sig)
            except OSError:
                pass
        end = time.monotonic() + secs
        while UNBURIED and time.monotonic() < end:
            time.sleep(.1)
