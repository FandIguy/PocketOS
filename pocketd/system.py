"""System information, capability checks, settings, sessions, packages and the HTTP workshop."""
import hashlib
import json
import os
import platform
import re
import select
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request

from . import SLEEP_PATCHED, VERSION, auth, config
from .web import ApiError, route

STARTED = time.time()
stop_event = threading.Event()


def is_ish():
    return "ish" in platform.release().lower() or os.path.isdir("/proc/ish")


@route("GET", "/api/hello", public=True)
def hello(req):
    return {"app": "pocketos", "version": VERSION, "paired": bool(req.h.session)}


@route("POST", "/api/pair", public=True)
def pair(req):
    cookie, key, wait = auth.pair(req.arg("pin"), req.h.headers.get("User-Agent"))
    if not cookie:
        raise ApiError(429 if wait else 403, "bad_pin",
                       "Too many tries. Wait %d seconds, then run “pos pin” in iSH for a new PIN." % wait if wait else
                       "That PIN is not right." if auth.read_pin() else "That PIN has expired. Run “pos pin” in iSH for a new one.")
    return {"ok": True, "key": key}, [("Set-Cookie", cookie)]


@route("GET", "/api/ping")
def ping(req):
    return {"t": time.time(), "up": int(time.time() - STARTED)}


@route("GET", "/api/sessions")
def list_sessions(req):
    return {"items": [dict(created=v["created"], agent=v["agent"], id=k[:16], current=k == req.h.session) for k, v in auth.sessions().items()]}


@route("POST", "/api/sessions/revoke")
def revoke(req):
    want = req.arg("id")
    for k in list(auth.sessions()):
        if len(want) == 16 and k.startswith(want):
            auth.revoke(k)


_settings_lock = threading.Lock()


@route("GET", "/api/settings")
def get_settings(req):
    return config.read_json("desktop.json", {})


@route("POST", "/api/settings")
def set_settings(req):
    with _settings_lock:       # two saves at once must both count
        cur = config.read_json("desktop.json", {})
        cur.update(req.json)
        cur = {k: v for k, v in cur.items() if v is not None}
        if len(json.dumps(cur)) > 100000:
            raise ApiError(413, "too_large", "Settings are too large.")
        config.write_json("desktop.json", cur)
    return cur


@route("POST", "/api/stop")
def stop(req):
    stop_event.set()


def meminfo():
    out = {}
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                m = re.match(r"(\w+):\s+(\d+)", line)
                if m:
                    out[m.group(1)] = int(m.group(2)) * 1024
    except OSError:
        pass
    return out


def first_line(path):
    try:
        with open(path) as f:
            return f.readline().strip()
    except OSError:
        return ""


@route("GET", "/api/sys")
def info(req=None):
    disk = shutil.disk_usage(config.HOME)
    try:
        load = os.getloadavg()[0]
    except OSError:
        load = None
    m = meminfo()
    return {"version": VERSION, "ish": is_ish(), "kernel": platform.release(), "machine": platform.machine(),
            "alpine": first_line("/etc/alpine-release"), "python": platform.python_version(), "home": config.HOME, "port": config.port(),
            "disk": {"total": disk.total, "free": disk.free}, "mem": {"total": m.get("MemTotal"), "free": m.get("MemFree")},
            "load": load, "uptime": int(time.time() - STARTED), "awake": awake_state(), "roots": config.roots(), "data": config.DATA,
            "user": os.environ.get("USER") or "root", "pid": os.getpid()}


# -- capability report ----------------------------------------------------
def tool(name, *args):
    exe = shutil.which(name)
    if not exe:
        return None
    try:
        p = subprocess.run([exe] + list(args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20)
        lines = p.stdout.decode("utf-8", "replace").strip().splitlines()
        return lines[0][:80] if lines else "installed"
    except (OSError, subprocess.TimeoutExpired):
        return "installed"


def check_pty():
    m, s = os.openpty()
    try:
        p = subprocess.Popen(["/bin/sh", "-c", 'exec <"$0" >"$0" 2>&1; read x; echo "got:$x"', os.ttyname(s)], start_new_session=True)
        os.write(m, b"ping\n")
        got, end = b"", time.monotonic() + 10
        while b"got:ping" not in got and time.monotonic() < end:
            if select.select([m], [], [], 0.2)[0]:
                got += os.read(m, 4096)
        p.wait(5)
        return b"got:ping" in got
    finally:
        os.close(m)
        os.close(s)


def check_loopback():
    with socket.socket() as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        with socket.create_connection(srv.getsockname(), 3) as c:
            peer, _ = srv.accept()
            with peer:
                c.sendall(b"ok")
                return peer.recv(2) == b"ok"


def check_files():
    p = os.path.join(config.RUN, "check")
    config.write_private(p, "x")
    config.write_private(p, "y")
    with open(p) as f:
        ok = f.read() == "y"
    os.unlink(p)
    return ok


def check_ssl():
    import ssl
    return ssl.OPENSSL_VERSION


def attempt(fn):
    try:
        return fn()
    except Exception as e:   # a check must report, never crash the report
        return "error: %s" % e


def capabilities():
    rows = []

    def add(level, name, detail):
        rows.append({"level": level, "name": name, "detail": detail})

    def flag(name, result, good, bad):
        add("full" if result is True or (result and not str(result).startswith("error")) else "failed", name,
            good if result is True else (result if result and not str(result).startswith("error") else "%s %s" % (bad, result or "")).strip())

    flag("Terminal (pseudo-terminal)", attempt(check_pty), "A real shell ran on a pseudo-terminal.", "Pseudo-terminals failed here.")
    flag("Local network bridge", attempt(check_loopback), "Loopback connections work.", "Loopback connections failed.")
    flag("Safe file saves", attempt(check_files), "Atomic replace works.", "Atomic replace failed.")
    add("full", "Python %s" % platform.python_version(), "Uses the standard library only.")
    if SLEEP_PATCHED:
        add("limited", "Python time.sleep()", "Not provided by this version of iSH. POCKET OS repairs it for programs started from its Terminal, "
            "Code Studio and Servers. Scripts started directly in iSH still fail unless you use the shim (see README).")
    ssl_state = attempt(check_ssl)
    add("full" if not ssl_state.startswith("error") else "limited", "HTTPS requests from Python", ssl_state)
    for name, args, pkg, use in (("git", ["--version"], "git", "Git app"), ("pip3", ["--version"], "py3-pip", "Python packages"),
                                 ("curl", ["--version"], "curl", "command-line requests"), ("node", ["--version"], "nodejs", "optional; slow in iSH"),
                                 ("ssh", ["-V"], "openssh-client", "Git over SSH"), ("nano", ["--version"], "nano", "optional terminal editor")):
        v = tool(name, *args)
        add("full" if v else "package", name, v or "apk add %s (%s)" % (pkg, use))
    add("full" if shutil.which("apk") else "failed", "Alpine packages", "apk is available." if shutil.which("apk") else "The apk command was not found.")
    aw = awake_state()
    add("limited", "Running while Safari is in front",
        {"on": "On. iSH keeps itself awake with iOS location updates; the coordinates are discarded.",
         "waiting": "NOT WORKING YET. iOS has not given iSH a location. On the iPhone: Settings, Privacy & Security, Location Services, iSH, Always.",
         "off": "Off. iOS will pause iSH shortly after you switch to Safari.",
         "unavailable": "The /dev/location device is not present here, so this cannot be switched on."}[aw])
    add("limited", "CPU speed", "iSH emulates a 32-bit x86 processor, so builds and Node.js tools run many times slower than on a computer.")
    add("bridge", "Desktop, files, terminal and Git in Safari", "Safari cannot open iSH files itself. Everything goes through this backend on localhost.")
    add("bridge", "Files app folders", "Run “mount -t ios . /mnt” in the iSH app to pick an iOS folder; it then appears in Files.")
    for name, why in (("Access to iOS itself or other apps", "iSH and Safari are both sandboxed by iOS."),
                      ("Docker, systemd, kernel modules", "iSH emulates Linux system calls; there is no real Linux kernel."),
                      ("Guaranteed background running", "iOS may still stop iSH for memory, low battery or a restart."),
                      ("Right-click and hover on iPhone", "iPhone pointer support comes from AssistiveTouch, which sends taps. Touch and hold opens menus instead.")):
        add("impossible", name, why)
    return rows


@route("GET", "/api/caps")
def caps(req):
    return {"items": capabilities(), "ish": is_ish(), "kernel": platform.release()}


# -- staying awake --------------------------------------------------------
_awake = {"proc": None, "fed": False}
AWAKE_PID = os.path.join(config.RUN, "awake")
AWAKE_OK = os.path.join(config.RUN, "awake-ok")     # exists once iOS has really delivered a location


def awake_state():
    p = _awake["proc"]
    if p and p.poll() is None:
        return "on" if _awake["fed"] else "waiting"
    if not p:    # "pos doctor" runs as a separate process from the backend
        pid = first_line(AWAKE_PID)
        if pid.isdigit() and "/dev/location" in first_line("/proc/%s/cmdline" % pid):
            return "on" if os.path.exists(AWAKE_OK) else "waiting"
    return "off" if os.path.exists("/dev/location") else "unavailable"


def awake(on):
    p = _awake["proc"]
    if on and awake_state() == "off":
        # Reading /dev/location makes iOS treat iSH as a location app and keep it running.
        # Without permission the read simply never returns, so only the first delivery proves it works.
        p = subprocess.Popen(["cat", "/dev/location"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        _awake.update(proc=p, fed=False)
        if os.path.exists(AWAKE_OK):
            os.unlink(AWAKE_OK)

        def drain():
            while os.read(p.stdout.fileno(), 4096):      # coordinates are dropped, never stored
                if not _awake["fed"] and _awake["proc"] is p:
                    _awake["fed"] = True
                    config.write_private(AWAKE_OK, "")
        threading.Thread(target=drain, daemon=True).start()
        config.write_private(AWAKE_PID, "%d\n" % _awake["proc"].pid)
    elif not on and p:
        if p.poll() is None:
            p.terminate()
            p.wait(5)
        _awake.update(proc=None, fed=False)
        if os.path.exists(AWAKE_OK):
            os.unlink(AWAKE_OK)
    return awake_state()


@route("POST", "/api/awake")
def set_awake(req):
    on = req.arg("on", bool)
    cfg = config.load()
    cfg["awake"] = on
    config.write_json("config.json", cfg)
    return {"awake": awake(on)}


# -- packages -------------------------------------------------------------
def apk(*args):
    exe = shutil.which("apk")
    if not exe:
        raise ApiError(501, "no_apk", "The apk package manager was not found. In iSH, see go.ish.app/get-apk.")
    try:
        p = subprocess.run([exe] + list(args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
    except subprocess.TimeoutExpired:
        raise ApiError(504, "apk_timeout", "apk took too long to answer.")
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def split_pkg(s):
    m = re.match(r"^(.+?)-(\d[^-]*(?:-r\d+)?)$", s)
    return (m.group(1), m.group(2)) if m else (s, "")


@route("GET", "/api/packages")
def packages(req):
    if not shutil.which("apk"):
        return {"items": [], "missing": "The apk package manager was not found, so nothing can be installed from here. In iSH, see go.ish.app/get-apk."}
    code, out, err = apk("info", "-v")
    if code and not out:
        raise ApiError(500, "apk_failed", err.strip()[:500])
    try:
        with open("/etc/apk/world") as f:
            world = {re.split(r"[=<>~@]", w)[0] for w in f.read().split()}
    except OSError:
        world = set()
    items = []
    for line in sorted(out.splitlines()):
        if line and not line.startswith("WARNING"):
            n, v = split_pkg(line.split(" ")[0])
            items.append({"name": n, "version": v, "chosen": n in world})
    return {"items": items}


@route("GET", "/api/packages/search")
def package_search(req):
    q = req.q("q", "").strip()
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._+-]{1,60}$", q):
        raise ApiError(400, "bad_value", "Search with at least two letters or digits.")
    code, out, err = apk("search", "-v", q)
    if code or (not out.strip() and "WARNING" in err):
        raise ApiError(502, "apk_failed", "The package lists are missing or out of date. Choose Update lists first. " + noise(err)[:300])
    items = []
    for line in out.splitlines()[:200]:
        left, _, desc = line.partition(" - ")
        n, v = split_pkg(left.strip())
        if v:
            items.append({"name": n, "version": v, "desc": desc})
    items.sort(key=lambda i: (i["name"] != q, not i["name"].startswith(q), len(i["name"]), i["name"]))
    return {"items": items}


PKG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,80}$")
OPS = {"add": "Install", "del": "Remove", "upgrade": "Upgrade everything", "update": "Update lists"}
ACTIONS = os.path.join(config.DATA, "pkg")      # one small folder per action, written by "pos pkg" in the terminal
_pkg_lock = threading.Lock()


def pkg_name(name):
    if not isinstance(name, str) or not PKG.match(name):
        raise ApiError(400, "bad_value", "That is not a valid package name.")
    return name


def noise(text):
    """apk repeats the same warnings about its lists before every answer."""
    return "\n".join(line for line in text.splitlines() if not re.match(r"WARNING: (opening from cache|updating and opening|Ignoring) ", line)).strip()


def lists_age():
    """When the package lists were last downloaded, or None when they never were."""
    times = []
    for folder in ("/var/cache/apk", "/etc/apk/cache"):
        try:
            times += [os.path.getmtime(os.path.join(folder, n)) for n in os.listdir(folder) if n.startswith("APKINDEX.")]
        except OSError:
            pass
    return max(times) if times else None


PROBLEMS = (
    (r"temporary error|DNS|could not resolve|network (is )?unreachable|connection (refused|timed out|reset)|I/O error.*https?:|operation timed out", "no_network",
     "iSH could not reach the package server. Check that the iPhone is online, then try again."),
    (r"no space left|disk full", "no_space", "There is not enough free space. Free some up, for example in System Monitor, then try again."),
    (r"unable to lock database|database.*lock", "locked", "Another apk command is still running. Wait for it to finish, or close its Terminal, then try again."),
    (r"unavailable repositories|stale/unavailable", "lists", "The package lists are missing or old. Choose Update lists, then try again."),
    (r"no such package", "missing", "No package with that name is in your lists. Check the name, or choose Update lists and try again."),
    (r"unable to select packages|conflicts:|breaks:|unsatisfiable", "unsatisfiable", "The packages it needs don’t fit together with what is installed. Update the lists, upgrade everything, and try again."),
    (r"UNTRUSTED signature|BAD signature|bad archive|checksum", "untrusted", "The download did not pass apk’s safety check. Update the lists and try again. If it keeps happening, the network may be changing downloads."),
    (r"certificate|TLS|SSL", "tls", "The secure connection to the package server failed. Check that the date and time in iSH are right."),
    (r"permission denied", "permission", "apk was not allowed to change the system. In iSH this normally runs as root."),
    (r"read-only file system", "readonly", "The iSH file system can’t be changed right now."),
)


def explain(text):
    """What went wrong, in plain words, from what apk printed."""
    if re.search("no such package", text) and not re.search(PROBLEMS[0][0], text, re.I):
        if re.search("opening from cache .*: No such file", text):
            return {"code": "lists", "text": "The package lists have not been downloaded yet. Choose Update lists, then try again."}
        if re.search(r"required by: (?!world)", text):
            return {"code": "unsatisfiable", "text": "It needs another package that is not in your lists. Update the lists and try again."}
    for pattern, code, words in PROBLEMS:
        if re.search(pattern, text, re.I):
            return {"code": code, "text": words}
    return None


def info_blocks(text):
    """The output of "apk info -a" as {"name-version": {"heading": "text"}}."""
    out, cur = {}, None
    heads = "description|webpage|installed size|depends on|provides|is required by|contains|triggers|has auto-install rule|affects auto-installation of|replaces|license"
    for line in text.splitlines():
        m = re.match(r"^(\S+-\d\S*) (%s):\s*$" % heads, line)
        if m:
            cur = out.setdefault(m[1], {}).setdefault(m[2], [])
        elif cur is not None and line.strip():
            cur.append(line.strip())
    return out


def installed(names):
    """Ask apk itself which of these are installed right now."""
    if not names:
        return set()
    code, out, err = apk("info", "-e", *names)
    return {n for n in out.split() if n in names}


@route("GET", "/api/packages/details")
def package_details(req):
    name = pkg_name(req.q("name"))
    code, out, err = apk("info", "-a", name)
    blocks = {k: v for k, v in info_blocks(out).items() if split_pkg(k)[0] == name}
    here = name in installed([name])
    if not blocks:
        raise ApiError(404, "no_details", "apk has no details about “%s”. %s" % (name, "Choose Update lists first." if lists_age() is None else "Check the name, or update the lists."))
    have = apk("info", "-v", "-e", name)[1].strip() if here else ""
    full = have if have in blocks else sorted(blocks)[-1]
    b = blocks[full]
    first = lambda k: " ".join(b.get(k, []))      # noqa: E731
    return {"name": name, "version": split_pkg(full)[1], "installed": here, "description": first("description"), "website": first("webpage"),
            "size": first("installed size"), "license": first("license"), "depends": b.get("depends on", []),
            "needed_by": [split_pkg(p)[0] for p in b.get("is required by", [])]}


def parse_updates(out):
    items = []
    for line in out.splitlines():
        m = re.match(r"^(\S+)\s+<\s+(\S+)", line)
        if m:
            n, v = split_pkg(m[1])
            items.append({"name": n, "version": v, "new": m[2]})
    return items


@route("GET", "/api/packages/updates")
def package_updates(req):
    code, out, err = apk("version", "-l", "<", "-v")
    return {"items": parse_updates(out), "lists": lists_age()}


def parse_plan(out):
    """The steps apk would take, from "(1/3) Installing nano (7.2-r1)"."""
    steps = []
    for verb, name, ver in re.findall(r"^\(\s*\d+/\d+\) (Installing|Upgrading|Downgrading|Reinstalling|Replacing|Purging) (\S+) \((.+?)\)\s*$", out, re.M):
        steps.append({"do": {"Installing": "install", "Purging": "remove"}.get(verb, "change"), "name": name, "version": ver})
    return steps


def kib(text):
    m = re.match(r"([\d.]+) (B|KiB|MiB|GiB)", text)
    return int(float(m[1]) * {"B": 1, "KiB": 1024, "MiB": 1048576, "GiB": 1073741824}[m[2]]) if m else None


@route("GET", "/api/packages/simulate")
def package_simulate(req):
    """What apk says it would do. Nothing is changed."""
    op = req.q("op")
    if op not in ("add", "del", "upgrade"):
        raise ApiError(400, "bad_value", "Unknown action.")
    names = [] if op == "upgrade" else [pkg_name(n) for n in (req.q("names") or "").split(",")][:40]
    code, out, err = apk(op, "--simulate", *names)
    steps, text = parse_plan(out), noise(out + "\n" + err)
    size = 0
    new = [s["name"] for s in steps if s["do"] == "install"]
    if new:
        for full, b in info_blocks(apk("info", "-s", *new[:200])[1]).items():
            n, v = split_pkg(full)
            if any(s["name"] == n and s["version"] == v for s in steps):
                size += kib(" ".join(b.get("installed size", []))) or 0
    blocked = re.findall(r"^  (\S+): (.+)$", out, re.M) if "not removed due to" in out else []
    ok = code == 0 and not blocked
    return {"ok": ok, "steps": steps, "size": size or None, "blocked": [{"name": n, "by": b.split()} for n, b in blocked], "output": text[-3000:], "problem": None if ok else explain(text + err)}


def action_state(folder):
    """What one action has come to. The exit code is only a hint; apk's own list of packages decides."""
    def text(n):
        try:
            with open(os.path.join(folder, n), errors="replace") as f:
                return f.read(20000)
        except OSError:
            return ""
    try:
        a = json.loads(text("action.json"))
        a = {k: a[k] for k in ("id", "op", "names", "at")}
    except (ValueError, KeyError, TypeError):
        return None
    saved = text("result.json")
    if saved:
        try:
            return dict(a, **json.loads(saved))
        except ValueError:
            pass
    code, pid = text("code").strip(), text("pid").strip()
    if not code:
        if pid.isdigit() and ("pkg" in first_line("/proc/%s/cmdline" % pid)):
            return dict(a, state="running", text="Still running in its Terminal.")
        if not pid and time.time() - a["at"] < 60:
            return dict(a, state="waiting", text="Waiting for the Terminal to start it.")
    err = noise(text("err"))
    have, why = installed(a["names"]), explain(text("err"))
    if a["op"] in ("add", "del"):
        want = set(a["names"]) if a["op"] == "add" else set()
        done = have == want
        if a["op"] == "add":
            words = "Installed. apk confirms it." if done else "Not installed: %s." % ", ".join(n for n in a["names"] if n not in have)
        else:
            words = "Removed. apk confirms it." if done else "Still installed: %s." % ", ".join(sorted(have))
            if not done and code == "0":
                why = {"code": "needed", "text": "Another installed package needs it, so apk kept it."}
    elif a["op"] == "update":
        done = code == "0"
        words = "The package lists are up to date." if done else "The package lists were not updated."
    else:
        left = len(parse_updates(apk("version", "-l", "<", "-v")[1]))
        done = code == "0"
        words = ("Everything is up to date." if not left else "Finished, but %d packages still have updates." % left) if done else "The upgrade did not finish."
    if not code:
        why = why or {"code": "stopped", "text": "It was stopped before it finished."}
    res = {"state": "done" if done else "failed", "text": words, "why": None if done else why, "output": None if done else err[-2000:], "ended": time.time()}
    config.write_private(os.path.join(folder, "result.json"), json.dumps(res))
    return dict(a, **res)


@route("POST", "/api/packages/start")
def package_start(req):
    """Prepare an action. The page then runs `cmd` in a Terminal window, where it can be watched and stopped."""
    from . import ROOT
    op = req.arg("op")
    if op not in OPS:
        raise ApiError(400, "bad_value", "Unknown action.")
    names = [pkg_name(n) for n in req.arg("names", list, [], False)][:40] if op in ("add", "del") else []
    if op in ("add", "del") and not names:
        raise ApiError(400, "bad_value", "Choose a package.")
    if op == "del" and set(names) & {"python3", "busybox", "alpine-baselayout", "apk-tools", "musl"}:
        raise ApiError(400, "needed", "iSH or POCKET OS can't run without that package.")
    if not shutil.which("apk"):
        raise ApiError(501, "no_apk", "The apk package manager was not found. In iSH, see go.ish.app/get-apk.")
    aid = "%d-%s" % (int(time.time()), os.urandom(3).hex())
    with _pkg_lock:
        os.makedirs(ACTIONS, exist_ok=True)
        os.chmod(ACTIONS, 0o700)
        for old in sorted(os.listdir(ACTIONS))[:-60]:
            shutil.rmtree(os.path.join(ACTIONS, old), ignore_errors=True)
        os.mkdir(os.path.join(ACTIONS, aid), 0o700)
        config.write_private(os.path.join(ACTIONS, aid, "action.json"), json.dumps({"id": aid, "op": op, "names": names, "at": time.time()}))
    import shlex
    return {"id": aid, "cmd": "%s pkg %s %s" % (shlex.quote(os.path.join(ROOT, "pos")), aid, " ".join([op] + names))}


@route("GET", "/api/packages/actions")
def package_actions(req):
    want = req.q("id")
    try:
        ids = sorted(os.listdir(ACTIONS), reverse=True)
    except OSError:
        ids = []
    with _pkg_lock:
        return {"items": [a for a in (action_state(os.path.join(ACTIONS, i)) for i in ids if not want or i == want) if a][:60]}


@route("POST", "/api/hash")
def hash_text(req):
    data = req.arg("text").encode()
    return {"hashes": {n: hashlib.new(n, data).hexdigest() for n in ("md5", "sha1", "sha256", "sha512")}}


# -- HTTP workshop --------------------------------------------------------
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


@route("POST", "/api/http")
def http_request(req):
    """Send one request from iSH, so browser CORS rules do not get in the way of testing an API."""
    url, method = req.arg("url").strip(), str(req.json.get("method") or "GET").upper()
    if not re.match(r"^https?://[^\s/]", url, re.I) or re.search(r"[\s\x00-\x1f]", url):
        raise ApiError(400, "bad_url", "Enter a full address that starts with http:// or https://")
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"):
        raise ApiError(400, "bad_value", "Unsupported method.")
    r = urllib.request.Request(url, method=method)
    for h in req.json.get("headers") or []:
        k, v = str(h[0]).strip(), str(h[1])
        if not re.match(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]+$", k) or re.search(r"[\r\n]", v):
            raise ApiError(400, "bad_header", "“%s” is not a valid header." % k)
        r.add_header(k, v)
    body = req.json.get("body")
    if body and method not in ("GET", "HEAD"):
        r.data = str(body).encode()
    handlers = [] if req.json.get("follow", True) else [NoRedirect()]
    t = time.monotonic()
    try:
        try:
            res = urllib.request.build_opener(*handlers).open(r, timeout=30)
        except urllib.error.HTTPError as e:
            res = e
        with res:
            data = res.read(2 * 1024 * 1024 + 1)
            code, headers, final = res.getcode(), list(res.headers.items()), res.geturl()
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ApiError(502, "request_failed", "The request failed: %s" % getattr(e, "reason", e))
    cut = len(data) > 2 * 1024 * 1024
    binary = b"\0" in data[:4096]
    return {"status": code, "ms": int((time.monotonic() - t) * 1000), "headers": headers, "url": final, "size": len(data), "cut": cut,
            "binary": binary, "body": "" if binary else data[:2 * 1024 * 1024].decode("utf-8", "replace")}
