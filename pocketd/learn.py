"""Learning lab: progress, real terminal exercises, log challenges and simulated weak programs.

The lesson texts are data in web/js/lab/lessons.js. What needs a fresh puzzle or a trustworthy
answer lives here. The simulations use throwaway data in memory. They never touch your files or
database and never listen on a port.
"""
import hashlib
import html
import json
import os
import random
import re
import secrets
import stat
import threading
import time
from collections import Counter, deque

from . import config, db, fs
from .web import ApiError, route


@db.migration("learn-1")
def _tables(c):
    c.execute("CREATE TABLE IF NOT EXISTS pos_learn_progress (item TEXT PRIMARY KEY, tries INTEGER NOT NULL DEFAULT 0, solved_at REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS pos_learn_state (name TEXT PRIMARY KEY, at REAL NOT NULL, folder TEXT NOT NULL, answers TEXT NOT NULL)")


def home():
    return os.path.join(config.HOME, "LearningLab")


def mark(item, solved):
    with db.connect() as c:
        c.execute("INSERT OR IGNORE INTO pos_learn_progress(item) VALUES(?)", (item,))
        c.execute("UPDATE pos_learn_progress SET tries=tries+1, solved_at=CASE WHEN ? THEN COALESCE(solved_at, ?) ELSE solved_at END WHERE item=?", (int(solved), time.time(), item))


@route("GET", "/api/learn/progress")
def progress(req):
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM pos_learn_progress")]
        active = {r["name"]: {"folder": r["folder"], "at": r["at"], "exists": os.path.isdir(r["folder"])} for r in c.execute("SELECT * FROM pos_learn_state")}
    return {"items": {r["item"]: {"tries": r["tries"], "solved": bool(r["solved_at"])} for r in rows}, "active": active}


@route("POST", "/api/learn/answer")
def answer(req):
    """Progress for questions that are checked in the browser."""
    item = req.arg("item")
    if not re.match(r"^[a-z0-9-]{1,60}/[a-z0-9-]{1,30}$", item) or item.startswith(("term/", "log/")):
        raise ApiError(400, "bad_value", "Unknown exercise.")
    mark(item, req.arg("solved", bool))


@route("POST", "/api/learn/reset")
def reset(req):
    if req.json.get("confirm") is not True:
        raise ApiError(400, "confirm", "Clearing your progress needs confirmation.")
    with db.connect() as c:
        c.execute("DELETE FROM pos_learn_progress")


# -- terminal exercises ---------------------------------------------------
WORDS = "amber basil cedar delta ember fjord grove harbor indigo juniper kestrel lantern meadow nectar orchid pebble quartz raven saffron tundra umber violet willow".split()
PEOPLE = "ana ben carla dev elif finn gita hugo ines jonas kira leo mona nils olga pablo".split()


def put(folder, name, text, mode=0o644):
    path = os.path.join(folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "x", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, mode)
    return path


def read(folder, name, limit=200000):
    """A file the learner made. Links are not followed out of the exercise."""
    path = os.path.join(folder, name)
    try:
        if not fs.inside(os.path.realpath(path), os.path.realpath(folder)) or not stat.S_ISREG(os.stat(path).st_mode):
            return None
        with open(path, "rb") as f:
            return f.read(limit).decode("utf-8", "replace")
    except OSError:
        return None


def mode(folder, name):
    try:
        return stat.S_IMODE(os.stat(os.path.join(folder, name)).st_mode)
    except OSError:
        return None


def find_setup(d, r):
    code = "%s-%d" % (r.choice(WORDS), r.randrange(1000, 9999))
    rooms = r.sample(WORDS, 6)
    spot = r.randrange(6)
    for i, a in enumerate(rooms):
        put(d, "%s/readme.txt" % a, "Nothing here.\n")
        if i == spot:
            put(d, "%s/%s/.note.txt" % (a, r.choice(WORDS)), code + "\n")
    return {"code": code}


def find_check(d, a):
    got = read(d, "reports/found.txt")
    return [("A folder called reports exists", os.path.isdir(os.path.join(d, "reports")), "mkdir makes a folder: mkdir reports"),
            ("reports/found.txt exists", got is not None, "Look for hidden files with find . -name '.*' and copy with cp"),
            ("It holds the text of the hidden note", (got or "").strip() == a["code"], "Copy the whole hidden file: cp path/to/.note.txt reports/found.txt")]


def perm_setup(d, r):
    code = "%s-%d" % (r.choice(WORDS), r.randrange(1000, 9999))
    put(d, "secret.txt", "The code is %s\n" % code, 0o666)
    put(d, "run.sh", "#!/bin/sh\n# Copies the code out of secret.txt\nsed 's/The code is //' secret.txt > output.txt\n", 0o644)
    return {"code": code}


def perm_check(d, a):
    s, x = mode(d, "secret.txt"), mode(d, "run.sh")
    return [("Only you can read and write secret.txt (600)", s == 0o600, "chmod 600 secret.txt. Now it is %s." % ("%o" % s if s is not None else "missing")),
            ("You may run run.sh, and only you may change it", x is not None and x & 0o100 and not x & 0o022, "chmod 755 run.sh or chmod u+x run.sh"),
            ("run.sh was run and made output.txt", (read(d, "output.txt") or "").strip() == a["code"], "Start it with ./run.sh")]


def count_setup(d, r):
    people = r.sample(PEOPLE, r.randrange(5, 9))
    lines, errors = [], []
    for i in range(400):
        level = r.choices(["INFO", "WARN", "ERROR"], [80, 12, 8])[0]
        line = "2026-03-%02d %02d:%02d:%02d %s user=%s action=%s" % (1 + i // 40, i % 24, r.randrange(60), r.randrange(60), level, people[i % len(people)] if i < 20 else r.choice(people), r.choice(["login", "logout", "upload", "delete", "search"]))
        lines.append(line)
        if level == "ERROR":
            errors.append(line)
    put(d, "events.log", "\n".join(lines) + "\n")
    return {"errors": errors, "users": sorted(people)}


def count_check(d, a):
    e, u = read(d, "errors.txt"), read(d, "users.txt")
    users = [x.strip().replace("user=", "") for x in (u or "").splitlines() if x.strip()]
    return [("errors.txt has every ERROR line and nothing else", e is not None and e.splitlines() == a["errors"], "grep ERROR events.log > errors.txt. It should have %d lines." % len(a["errors"])),
            ("users.txt lists each user once", sorted(users) == a["users"], "grep -o 'user=[a-z]*' events.log | sort -u > users.txt")]


def hash_setup(d, r):
    names, sums = r.sample(WORDS, 5), []
    bad = r.choice(names)
    for n in names:
        text = "".join("%s %d\n" % (r.choice(WORDS), r.randrange(10 ** 6)) for _ in range(40))
        sums.append("%s  downloads/%s.txt" % (hashlib.sha256(text.encode()).hexdigest(), n))
        if n == bad:
            k = r.randrange(200, 400)
            text = text[:k] + ("x" if text[k] != "x" else "y") + text[k + 1:]
        put(d, "downloads/%s.txt" % n, text)
    put(d, "SHA256SUMS", "\n".join(sums) + "\n")
    return {"bad": bad}


def hash_check(d, a):
    got = (read(d, "changed.txt") or "").strip()
    return [("changed.txt exists", bool(got), "echo name.txt > changed.txt"),
            ("It names the file that was changed", os.path.basename(got.split(":")[0]).replace(".txt", "") == a["bad"], "sha256sum -c SHA256SUMS prints OK or FAILED for each file"),
            ("The downloads are still there", len(os.listdir(os.path.join(d, "downloads"))) >= 5 if os.path.isdir(os.path.join(d, "downloads")) else False, "Start again to get the files back")]


TERM = {"find-the-note": (find_setup, find_check), "file-permissions": (perm_setup, perm_check), "search-a-log": (count_setup, count_check), "check-downloads": (hash_setup, hash_check)}


def fresh_folder(name):
    if os.path.islink(home()):
        raise ApiError(400, "bad_folder", "~/LearningLab is a link. The exercises need a real folder there.")
    os.makedirs(home(), exist_ok=True)
    path = os.path.join(home(), name)
    if os.path.lexists(path):           # an earlier attempt goes to the trash, never straight away
        class Req:
            @staticmethod
            def arg(_):
                return path
        fs.to_trash(Req)
    os.mkdir(path, 0o755)
    return path


def save_state(name, folder, answers):
    with db.connect() as c:
        c.execute("INSERT OR REPLACE INTO pos_learn_state VALUES(?,?,?,?)", (name, time.time(), folder, json.dumps(answers)))


def state(name):
    with db.connect() as c:
        r = c.execute("SELECT * FROM pos_learn_state WHERE name=?", (name,)).fetchone()
    if not r or not os.path.isdir(r["folder"]):
        raise ApiError(409, "not_started", "Start this exercise first.")
    return r["folder"], json.loads(r["answers"])


@route("POST", "/api/learn/term/start")
def term_start(req):
    name = req.arg("name")
    if name not in TERM:
        raise ApiError(404, "not_found", "Unknown exercise.")
    folder = fresh_folder(name)
    save_state(name, folder, TERM[name][0](folder, random.Random(secrets.token_hex(8))))
    return {"folder": folder}


@route("POST", "/api/learn/term/check")
def term_check(req):
    """Looks at the files you made. It never runs them."""
    name = req.arg("name")
    if name not in TERM:
        raise ApiError(404, "not_found", "Unknown exercise.")
    folder, answers = state(name)
    steps = [{"text": t, "ok": bool(ok), "hint": "" if ok else hint} for t, ok, hint in TERM[name][1](folder, answers)]
    solved = all(s["ok"] for s in steps)
    mark("term/" + name, solved)
    return {"steps": steps, "solved": solved}


# -- log challenges -------------------------------------------------------
def address(r, taken):
    """Only addresses reserved for documentation, so no sample ever points at a real machine."""
    while True:
        ip = "%s.%d" % (r.choice(["192.0.2", "198.51.100", "203.0.113"]), r.randrange(1, 255))
        if ip not in taken:
            taken.add(ip)
            return ip


def web_log(r):
    taken, day = set(), r.randrange(1, 28)
    visitors, bad = [address(r, taken) for _ in range(7)], address(r, taken)
    pages = ["/", "/about", "/products", "/contact", "/css/site.css", "/js/app.js", "/img/logo.png", "/search?q=lamp"]
    agent = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X)"
    leak = r.choice(["/backup.sql", "/.env", "/old/config.bak", "/.git/config"])
    probes = ["/wp-login.php", "/phpmyadmin/", "/.env", "/admin", "/.git/config", "/backup.sql", "/old/config.bak", "/../../etc/passwd", "/cgi-bin/test", "/server-status", "/db.sql", "/id_rsa"]
    ev = []
    for _ in range(150):
        ev.append((r.randrange(86400), r.choice(visitors), r.choices(pages, [30, 8, 14, 6, 14, 14, 10, 4])[0], r.choices([200, 304, 404], [88, 9, 3])[0], r.randrange(300, 9000), agent))
    t = r.randrange(3600, 80000)
    for p in r.sample(probes, len(probes)):
        t += r.randrange(1, 4)
        ev.append((t, bad, p, 200 if p == leak else 404, r.randrange(2000, 90000) if p == leak else 162, "Mozilla/5.0 zgrab/0.x"))
    ev.sort(key=lambda e: e[0])
    lines = ['%s - - [%02d/Mar/2026:%02d:%02d:%02d +0000] "GET %s HTTP/1.1" %d %d "-" "%s"' % (ip, day, t // 3600, t // 60 % 60, t % 60, p, st, size, ua) for t, ip, p, st, size, ua in ev]
    n404 = sum(e[1] == bad and e[3] == 404 for e in ev)
    return "access.log", lines, [
        ("ip", "Which address was looking for weak spots?", bad, "Look at the addresses with many 404 answers, or at the user agent.", "One visitor asked for a dozen odd files within a minute. Normal visitors follow links to pages that exist."),
        ("count", "How many of its requests were answered with 404?", str(n404), "Filter on that address and status 404, then count.", "Failed guesses are noise. What matters is which guess did not fail."),
        ("leak", "Which file did it really get (status 200)?", leak, "Filter on that address and status 200.", "Status 200 means the server sent the file. Take it offline, and treat any password in it as known to others.")]


def auth_log(r):
    taken, day, host = set(), r.randrange(1, 28), "web01"
    ok_users, bad = r.sample(PEOPLE, 4), address(r, taken)
    victim, names = ok_users[0], ["admin", "test", "oracle", "pi", "guest", "postgres", "ftp"]
    ev, pid = [], 900
    homes = {u: address(r, taken) for u in ok_users}
    for _ in range(26):
        u, t, pid = r.choice(ok_users), r.randrange(80000), pid + 7
        if r.random() < 0.25:
            ev.append((t, pid, "Failed password for %s from %s port %d ssh2" % (u, homes[u], r.randrange(30000, 60000))))
        ev.append((t + 5, pid, "Accepted publickey for %s from %s port %d ssh2" % (u, homes[u], r.randrange(30000, 60000))))
        ev.append((t + 6, pid, "pam_unix(sshd:session): session opened for user %s" % u))
    t = r.randrange(10000, 60000)
    fails = 0
    for i in range(r.randrange(28, 45)):
        t += r.randrange(2, 9)
        pid += 1
        n = r.choice(names + [victim, victim, "root"])
        ev.append((t, pid, "Failed password for %s%s from %s port %d ssh2" % ("invalid user " if n in names else "", n, bad, r.randrange(30000, 60000))))
        fails += 1
    t += 4
    ev.append((t, pid + 1, "Accepted password for %s from %s port %d ssh2" % (victim, bad, r.randrange(30000, 60000))))
    ev.append((t + 1, pid + 1, "pam_unix(sshd:session): session opened for user %s" % victim))
    ev.sort(key=lambda e: e[0])
    lines = ["Mar %2d %02d:%02d:%02d %s sshd[%d]: %s" % (day, x // 3600, x // 60 % 60, x % 60, host, p, m) for x, p, m in ev]
    return "auth.log", lines, [
        ("ip", "Which address was guessing passwords?", bad, "Count failed sign-ins for each address: grep Failed auth.log", "Dozens of failures with different names from one address are not typing mistakes."),
        ("user", "Which account did it get into?", victim, "Look for “Accepted password” from that address.", "The other sign-ins used keys from the usual addresses. This one used a password, right after the failures."),
        ("time", "At what time did it get in (HH:MM)?", "%02d:%02d" % (t // 3600, t // 60 % 60), "The time stands at the start of the line with “Accepted password”.", "Everything that account did after this moment needs checking. Change the password and close its open sessions.")]


def dns_log(r):
    day = r.randrange(1, 28)
    hosts = ["192.168.1.%d" % n for n in r.sample(range(20, 200), 6)]
    bad, zone = hosts[0], "%s-cdn.example" % r.choice(WORDS)
    normal = ["www.example.com", "mail.example.com", "time.example.net", "news.example.org", "updates.example.com", "maps.example.net", "img.example.org"]
    ev = []
    for _ in range(140):
        ev.append((r.randrange(86400), r.choice(hosts), "A", r.choice(normal)))
    n = r.randrange(18, 34)
    t = r.randrange(5000, 40000)
    for _ in range(n):
        ev.append((t, bad, "TXT", "%s.%s" % ("".join(r.choice("abcdefghijklmnopqrstuvwxyz234567") for _ in range(40)), zone)))
        t += 60
    ev.sort(key=lambda e: e[0])
    lines = ["Mar %2d %02d:%02d:%02d router dnsmasq[411]: query[%s] %s from %s" % (day, x // 3600, x // 60 % 60, x % 60, k, name, ip) for x, ip, k, name in ev]
    return "dns.log", lines, [
        ("ip", "Which device behaves differently from the others?", bad, "Look for record types or names that only one device asks for.", "One device asks for TXT records with long random names. Data can be smuggled out inside such names."),
        ("zone", "Which domain do the odd names belong to (the last two parts)?", zone, "Ignore the random first part of the name.", "Whoever runs this domain's name server receives every one of those questions, and so the hidden data."),
        ("count", "How many of these odd questions are there?", str(n), "grep -c 'query\\[TXT\\]' dns.log", "They come at exactly one-minute steps. People are irregular; programs keep time.")]


LOGS = {"scanner-in-the-web-log": web_log, "break-in-over-ssh": auth_log, "odd-dns-questions": dns_log}


@route("POST", "/api/learn/log/start")
def log_start(req):
    name = req.arg("name")
    if name not in LOGS:
        raise ApiError(404, "not_found", "Unknown challenge.")
    fname, lines, qs = LOGS[name](random.Random(secrets.token_hex(8)))
    folder = fresh_folder(name)
    put(folder, fname, "\n".join(lines) + "\n")
    save_state(name, folder, {"file": fname, "q": qs})
    return challenge(name)


def challenge(name):
    folder, st = state(name)
    text = read(folder, st["file"])
    return {"folder": folder, "path": os.path.join(folder, st["file"]), "text": text or "", "questions": [{"id": q[0], "text": q[1]} for q in st["q"]]}


@route("GET", "/api/learn/log/get")
def log_get(req):
    if req.q("name") not in LOGS:
        raise ApiError(404, "not_found", "Unknown challenge.")
    return challenge(req.q("name"))


@route("POST", "/api/learn/log/check")
def log_check(req):
    name, given = req.arg("name"), req.arg("answers", dict)
    if name not in LOGS:
        raise ApiError(404, "not_found", "Unknown challenge.")
    _, st = state(name)
    out = []
    for qid, _, right, hint, why in st["q"]:
        got = str(given.get(qid) or "").strip().lower().strip(".")
        ok = got == right.lower() or qid == "leak" and "/" + got == right
        out.append({"id": qid, "ok": ok, "hint": "" if ok else hint, "why": why if ok else ""})
    solved = all(o["ok"] for o in out)
    mark("log/" + name, solved)
    return {"items": out, "solved": solved}


# -- simulation: SQL injection --------------------------------------------
TOY_USERS = [("ana", "sunflower-toy", "customer"), ("ben", "bicycle-toy", "customer"), ("admin", "only-a-simulation", "administrator")]
SQL_FUNCTIONS = {"count", "lower", "upper", "length", "substr", "like", "ifnull", "coalesce", "max", "min"}


def sql_run(query, args=()):
    """Runs a query against a table that exists only for this call, with reading as the only right."""
    import sqlite3
    c = sqlite3.connect(":memory:")
    try:
        c.execute("CREATE TABLE users(name TEXT, password TEXT, role TEXT)")
        c.executemany("INSERT INTO users VALUES(?,?,?)", TOY_USERS)
        c.commit()
        if hasattr(c, "setlimit"):         # Python 3.11 and newer
            c.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 100000)
            c.setlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 5)

        def allow(action, a, b, dbname, source):
            if action == sqlite3.SQLITE_SELECT or action == sqlite3.SQLITE_READ and a == "users" and dbname in ("main", None):
                return sqlite3.SQLITE_OK
            if action == getattr(sqlite3, "SQLITE_FUNCTION", 31) and (b or "").lower() in SQL_FUNCTIONS:
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        c.set_authorizer(allow)
        end = time.monotonic() + 1.0
        c.set_progress_handler(lambda: time.monotonic() > end, 1000)
        try:
            return [[str(v)[:200] for v in r] for r in c.execute(query, args).fetchmany(10)], ""
        except (sqlite3.Error, sqlite3.Warning, ValueError) as e:
            return [], str(e)[:200]
    finally:
        c.close()


@route("POST", "/api/learn/sim/sql")
def sim_sql(req):
    name, pw, fixed = req.arg("name"), req.arg("password"), req.json.get("fixed") is True
    if len(name) > 200 or len(pw) > 200:
        raise ApiError(413, "too_large", "The simulation accepts up to 200 characters.")
    if fixed:
        query, args = "SELECT name, role FROM users WHERE name = ? AND password = ?", (name, pw)
    else:
        query, args = "SELECT name, role FROM users WHERE name = '%s' AND password = '%s'" % (name, pw), ()
    rows, err = sql_run(query, args)
    honest = any((name, pw) == u[:2] for u in TOY_USERS)
    bypass = bool(rows) and not honest and not fixed
    if bypass:
        mark("sim/sql", True)
    return {"query": query, "values": list(args), "rows": rows, "error": err, "signed_in": rows[0][0] if rows else None, "bypass": bypass}


# -- simulation: stored script --------------------------------------------
_comments = deque(maxlen=12)
_lock = threading.Lock()


def would_run(s):
    """Explains what a browser would execute if this text became part of a page."""
    out = []
    if re.search(r"<script\b", s, re.I):
        out.append("The <script> element runs as soon as anyone opens the page.")
    m = re.search(r"<[a-z][^>]*[\s/\"'](on[a-z]+)\s*=", s, re.I)
    if m:
        out.append("The %s attribute runs script when that event happens, without any click for events like onerror and onload." % m.group(1).lower())
    if re.search(r"(?:href|src|action)\s*=\s*[\"']?\s*javascript:", s, re.I):
        out.append("The javascript: address runs script when it is opened.")
    if re.search(r"<(iframe|object|embed)\b", s, re.I):
        out.append("The <%s> element loads another page inside this one." % re.search(r"<(iframe|object|embed)\b", s, re.I).group(1).lower())
    if not out and re.search(r"<[a-z]", s, re.I):
        out.append("This would change how the page looks. No script runs, but it could still fake a sign-in form.")
    return out


@route("POST", "/api/learn/sim/xss")
def sim_xss(req):
    if req.json.get("clear"):
        with _lock:
            _comments.clear()
    if "comment" in req.json:
        t = req.arg("comment").strip()
        if not t or len(t) > 500:
            raise ApiError(400, "bad_value", "Write a comment of up to 500 characters.")
        with _lock:
            _comments.append(t)
        if any("runs" in w for w in would_run(t)):
            mark("sim/xss", True)
    with _lock:
        items = list(_comments)
    return {"items": [{"stored": t, "unsafe": "<li>%s</li>" % t, "safe": "<li>%s</li>" % html.escape(t), "runs": would_run(t)} for t in items]}


# -- simulation: broken access control ------------------------------------
TOY_ORDERS = {101: {"id": 101, "owner": "sam", "item": "Desk lamp", "address": "1 Example Street"}, 102: {"id": 102, "owner": "sam", "item": "Tea pot", "address": "1 Example Street"},
              103: {"id": 103, "owner": "riley", "item": "Birthday present", "address": "7 Sample Road"}, 104: {"id": 104, "owner": "kim", "item": "Medicine", "address": "22 Placeholder Lane"}}


@route("POST", "/api/learn/sim/idor")
def sim_idor(req):
    oid, fixed = req.arg("id", int), req.json.get("fixed") is True
    o = TOY_ORDERS.get(oid)
    if not o or fixed and o["owner"] != "sam":
        return {"status": 404, "body": {"error": "not found"}, "leak": False}        # the same answer for both cases, so it reveals nothing
    leak = o["owner"] != "sam"
    if leak:
        mark("sim/idor", True)
    return {"status": 200, "body": o, "leak": leak}


# -- simulation: weak password storage ------------------------------------
TOY_PASSWORDS = {"ana": "sunshine", "ben": "dragon", "carla": "sunshine", "dev": "Kx7-quiet-otter-41", "elif": "dragon"}


@route("POST", "/api/learn/sim/hash")
def sim_hash(req):
    """You type one guess at a time for made-up accounts, to see what the way of storing gives away."""
    guess, fixed = str(req.json.get("guess") or "")[:100], req.json.get("fixed") is True
    rows, t = [], time.perf_counter()
    if fixed:
        n = 4000          # small, because iSH is slow; real systems use 600,000 or more
        for u, p in TOY_PASSWORDS.items():
            salt = hashlib.sha256(b"toy-salt-" + u.encode()).digest()[:8]
            stored = hashlib.pbkdf2_hmac("sha256", p.encode(), salt, n, 16)
            rows.append({"user": u, "salt": salt.hex(), "stored": stored.hex(), "match": bool(guess) and hashlib.pbkdf2_hmac("sha256", guess.encode(), salt, n, 16) == stored})
    else:
        g = hashlib.md5(guess.encode()).hexdigest()
        for u, p in TOY_PASSWORDS.items():
            stored = hashlib.md5(p.encode()).hexdigest()
            rows.append({"user": u, "salt": "", "stored": stored, "match": bool(guess) and stored == g})
    ms = (time.perf_counter() - t) * 1000
    same = [k for k, n in Counter(r["stored"] for r in rows).items() if n > 1]
    for r in rows:
        r["shared"] = r["stored"] in same
    if not fixed and sum(r["match"] for r in rows) > 1:
        mark("sim/hash", True)
    return {"rows": rows, "ms": round(ms, 2), "guess": hashlib.md5(guess.encode()).hexdigest() if guess and not fixed else ""}
