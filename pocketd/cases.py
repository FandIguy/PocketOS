"""Investigation cases: notes, indicators, evidence, a timeline and saved tool results.

Nothing is overwritten. An entry is a list of revisions; correcting it adds one, and the database
itself refuses to change or remove a revision or a log line. Evidence is a copy with a recorded
SHA-256, so any later change to the copy can be detected.
"""
import calendar
import datetime
import hashlib
import html
import ipaddress
import json
import os
import re
import stat
import time
import zipfile
from urllib.parse import urlsplit, urlunsplit

from . import VERSION, config, db, fs
from .web import ApiError, Stream, route

STATES = ("open", "paused", "closed", "archived")
KINDS = {"note": "Note", "indicator": "Indicator", "evidence": "Evidence file", "event": "Timeline event", "result": "Tool result"}
MAX_EVIDENCE = 300 * 1024 * 1024


@db.migration("cases-1")
def _tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS pos_cases (
        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', description TEXT NOT NULL DEFAULT '',
        tags TEXT NOT NULL DEFAULT '', folder TEXT NOT NULL UNIQUE, created_at REAL NOT NULL, updated_at REAL NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS pos_case_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT, case_id INTEGER NOT NULL, kind TEXT NOT NULL, origin TEXT NOT NULL, tool TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS pos_case_revisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, entry_id INTEGER NOT NULL, at REAL NOT NULL, data TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', withdrawn INTEGER NOT NULL DEFAULT 0)""")
    c.execute("CREATE TABLE IF NOT EXISTS pos_case_log (id INTEGER PRIMARY KEY AUTOINCREMENT, case_id INTEGER NOT NULL, at REAL NOT NULL, text TEXT NOT NULL)")
    c.execute("CREATE INDEX IF NOT EXISTS pos_case_entries_case ON pos_case_entries(case_id)")
    c.execute("CREATE INDEX IF NOT EXISTS pos_case_revisions_entry ON pos_case_revisions(entry_id)")
    for table in ("pos_case_entries", "pos_case_revisions", "pos_case_log"):
        for verb in ("UPDATE", "DELETE"):
            c.execute("CREATE TRIGGER IF NOT EXISTS %s_no_%s BEFORE %s ON %s BEGIN SELECT RAISE(ABORT, 'case records are append-only'); END" % (table, verb.lower(), verb, table))


# -- storage --------------------------------------------------------------
def root():
    return os.path.join(config.HOME, "Investigations")


def one(c, cid):
    r = c.execute("SELECT * FROM pos_cases WHERE id=?", (cid if isinstance(cid, int) else -1,)).fetchone()
    if not r:
        raise ApiError(404, "not_found", "That case does not exist.")
    return dict(r)


def log(c, cid, text):
    now = time.time()
    c.execute("INSERT INTO pos_case_log(case_id,at,text) VALUES(?,?,?)", (cid, now, text[:1000]))
    c.execute("UPDATE pos_cases SET updated_at=? WHERE id=?", (now, cid))


def entries(c, cid):
    out, by = [], {}
    for r in c.execute("SELECT * FROM pos_case_entries WHERE case_id=? ORDER BY id", (cid,)):
        e = dict(r, history=[])
        by[r["id"]] = e
        out.append(e)
    for r in c.execute("SELECT r.* FROM pos_case_revisions r JOIN pos_case_entries e ON e.id=r.entry_id WHERE e.case_id=? ORDER BY r.id", (cid,)):
        by[r["entry_id"]]["history"].append({"at": r["at"], "data": json.loads(r["data"]), "reason": r["reason"], "withdrawn": bool(r["withdrawn"])})
    for e in out:
        last = e["history"][-1]
        e.update(data=last["data"], withdrawn=last["withdrawn"], edited=len(e["history"]) > 1)
        e["history"] = e["history"][:-1]
    return out


def insert(c, cid, kind, origin, tool, data):
    now = time.time()
    eid = c.execute("INSERT INTO pos_case_entries(case_id,kind,origin,tool,created_at) VALUES(?,?,?,?,?)", (cid, kind, origin, tool, now)).lastrowid
    c.execute("INSERT INTO pos_case_revisions(entry_id,at,data) VALUES(?,?,?)", (eid, now, json.dumps(data)))
    return eid


def text(v, limit, need=None):
    v = str(v or "").replace("\r\n", "\n").replace("\0", "").strip()
    if need and not v:
        raise ApiError(400, "missing", need)
    if len(v) > limit:
        raise ApiError(413, "too_large", "That text is too long. The limit here is %d characters." % limit)
    return v


# -- indicators -----------------------------------------------------------
def refang(v):
    """Undo the usual tricks that make an address safe to paste: hxxp, [.], (dot), [at]."""
    v = re.sub(r"^\s*h(?:xx|\*\*)p", "http", v.strip(), flags=re.I)
    v = re.sub(r"\[\.\]|\(\.\)|\{\.\}|\[dot\]|\(dot\)", ".", v, flags=re.I)
    return re.sub(r"\[at\]|\(at\)|\[@\]", "@", re.sub(r"\[:\]|\[://\]", lambda m: m.group()[1:-1], v), flags=re.I)


HASHES = {32: "MD5", 40: "SHA-1", 64: "SHA-256", 96: "SHA-384", 128: "SHA-512"}


def norm_domain(v):
    try:
        v = v.rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError:
        return None
    ok = len(v) <= 253 and "." in v and all(re.match(r"^(?!-)[a-z0-9_-]{1,63}(?<!-)$", p) for p in v.split(".")) and not v.rsplit(".", 1)[1].isdigit()
    return v if ok else None


def indicator(raw, kind="auto"):
    """(type, normalised value), or an ApiError that says what is wrong."""
    v = refang(str(raw or ""))
    if not v or len(v) > 2000 or re.search(r"[\s\x00-\x1f]", v):
        raise ApiError(400, "bad_indicator", "Enter one domain, IP address, web address, email address or file hash.")
    found = None
    try:
        found = ("ip", str(ipaddress.ip_address(v.strip("[]"))))
    except ValueError:
        pass
    if not found and re.match(r"^[0-9a-f]+$", v, re.I) and len(v) in HASHES:
        found = ("hash", v.lower())
    if not found and re.match(r"^[a-z][a-z0-9+.-]*://", v, re.I):
        try:
            u = urlsplit(v)
            host, port = u.hostname or "", u.port
            try:
                host = str(ipaddress.ip_address(host))
                host = "[%s]" % host if ":" in host else host
            except ValueError:
                host = norm_domain(host) or (host if re.match(r"^[a-z0-9-]+$", host) else None)
        except ValueError:
            host = None
        if host:
            port = "" if port is None or (u.scheme.lower(), port) in (("http", 80), ("https", 443)) else ":%d" % port
            found = ("url", urlunsplit((u.scheme.lower(), host + port, u.path or "/", u.query, u.fragment)))
    if not found and v.count("@") == 1:
        user, dom = v.split("@")
        dom = norm_domain(dom)
        if dom and re.match(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}$", user):
            found = ("email", user + "@" + dom)      # only the domain part ignores upper and lower case
    if not found and norm_domain(v):
        found = ("domain", norm_domain(v))
    names = {"ip": "an IP address", "hash": "an MD5, SHA-1, SHA-256, SHA-384 or SHA-512 hash", "url": "a web address", "email": "an email address", "domain": "a domain name"}
    if kind != "auto" and (kind not in names or not found or found[0] != kind):
        raise ApiError(400, "bad_indicator", "That is not %s." % names.get(kind, "a known type"))
    if not found:
        raise ApiError(400, "bad_indicator", "That does not look like a domain, IP address, web address, email address or file hash.")
    return found


# -- validation of each kind ----------------------------------------------
def make(kind, d, old=None):
    if not isinstance(d, dict):
        raise ApiError(400, "bad_value", "Missing details.")
    old = old or {}
    if kind == "note":
        return {"text": text(d.get("text"), 50000, "Write something first.")}
    if kind == "indicator":
        t, v = indicator(d.get("value"), d.get("type") or "auto")
        return {"type": t, "value": v, "detail": HASHES[len(v)] if t == "hash" else "", "note": text(d.get("note"), 2000)}
    if kind == "event":
        # The browser knows time zones; iSH usually has no zone data. Both the time as you gave it and UTC are kept.
        local, off, zone = str(d.get("local") or ""), d.get("offset"), str(d.get("zone") or "")
        m = re.match(r"^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)(?::(\d\d))?$", local)
        try:
            dt = datetime.datetime(*[int(x or 0) for x in m.groups()])
            if isinstance(off, bool) or not isinstance(off, int) or not -14 * 60 <= off <= 14 * 60 or not re.match(r"^[A-Za-z0-9_+/-]{1,60}$", zone):
                raise ValueError
            utc = calendar.timegm(dt.timetuple()) - off * 60
        except (AttributeError, ValueError, OverflowError):
            raise ApiError(400, "bad_time", "Enter the date and time of the event, and its time zone.")
        return {"local": local, "zone": zone, "offset": off, "utc": utc, "text": text(d.get("text"), 5000, "Describe what happened.")}
    if kind == "evidence":          # only your description can be corrected; the facts about the file cannot
        return dict(old, note=text(d.get("note"), 5000))
    if kind == "result":
        if old:
            return dict(old, note=text(d.get("note"), 5000))
        return {"title": text(d.get("title"), 300, "The result has no title."), "target": text(d.get("target"), 500), "text": text(d.get("text"), 200000, "The result is empty."),
                "at": float(d["at"]) if isinstance(d.get("at"), (int, float)) and 0 < d["at"] < 1e11 else time.time(), "note": text(d.get("note"), 5000)}
    raise ApiError(400, "bad_value", "Unknown kind of entry.")


def label(kind, d):
    s = d.get("value") or d.get("name") or d.get("title") or d.get("text") or ""
    return "%s “%s”" % (KINDS[kind].lower(), s.split("\n")[0][:80])


# -- cases ----------------------------------------------------------------
def clean_case(j, old=None):
    old = old or {}
    state = j.get("status", old.get("status", "open"))
    if state not in STATES:
        raise ApiError(400, "bad_value", "Unknown status.")
    tags = j.get("tags", old.get("tags", ""))
    tags = [t.strip().lstrip("#")[:40] for t in (tags if isinstance(tags, list) else str(tags).split(","))]
    return {"title": text(j.get("title", old.get("title")), 200, "Give the case a title."), "status": state,
            "description": text(j.get("description", old.get("description")), 20000), "tags": ", ".join(list(dict.fromkeys(t for t in tags if t))[:20])}


@route("GET", "/api/cases")
def list_cases(req):
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM pos_cases ORDER BY updated_at DESC")]
        n = {}
        for r in c.execute("SELECT case_id, kind, COUNT(*) AS n FROM pos_case_entries GROUP BY case_id, kind"):
            n.setdefault(r["case_id"], {})[r["kind"]] = r["n"]
    for r in rows:
        r["counts"] = n.get(r["id"], {})
    return {"items": rows}


def make_folder(title):
    base = re.sub(r'[^\w .-]+', "-", title).strip(" .-")[:60] or "Case"
    os.makedirs(root(), exist_ok=True)
    if os.path.islink(root()):
        raise ApiError(400, "bad_folder", "~/Investigations is a link. Cases need a real folder there.")
    for n in range(1, 1000):
        path = os.path.join(root(), base if n == 1 else "%s %d" % (base, n))
        try:
            os.mkdir(path, 0o700)
            os.mkdir(os.path.join(path, "evidence"), 0o700)
            return path
        except FileExistsError:
            continue
    raise ApiError(409, "exists", "Too many cases have this title.")


@route("POST", "/api/cases/create")
def create_case(req):
    v = clean_case(dict(req.json, status="open"))
    folder = make_folder(v["title"])
    now = time.time()
    with db.connect() as c:
        cid = c.execute("INSERT INTO pos_cases(title,status,description,tags,folder,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                        (v["title"], v["status"], v["description"], v["tags"], folder, now, now)).lastrowid
        log(c, cid, "Case created")
        return one(c, cid)


@route("POST", "/api/cases/update")
def update_case(req):
    with db.connect() as c:
        old = one(c, req.arg("id", int))
        v = clean_case(req.json, old)
        changes = ["%s changed from “%s” to “%s”" % (k.capitalize(), old[k][:200] or "nothing", v[k][:200] or "nothing") for k in v if v[k] != old[k]]
        if changes:
            c.execute("UPDATE pos_cases SET title=?,status=?,description=?,tags=? WHERE id=?", (v["title"], v["status"], v["description"], v["tags"], old["id"]))
            for t in changes:
                log(c, old["id"], t)
        return one(c, old["id"])


@route("GET", "/api/cases/get")
def get_case(req):
    raw = req.q("id") or ""
    with db.connect() as c:
        case = one(c, int(raw) if re.match(r"^\d{1,12}$", raw) else -1)
        out = dict(case, entries=entries(c, case["id"]),
                   log=[dict(r) for r in c.execute("SELECT at,text FROM pos_case_log WHERE case_id=? ORDER BY id DESC LIMIT 500", (case["id"],))])
    out["exports"] = exports(case)
    return out


@route("POST", "/api/cases/add")
def add_entry(req):
    kind = req.arg("kind")
    if kind == "evidence" or kind not in KINDS:
        raise ApiError(400, "bad_value", "Unknown kind of entry.")
    tool = text(req.json.get("tool"), 100)
    data = make(kind, req.arg("data", dict))
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        case = one(c, req.arg("case", int))
        if kind == "indicator":
            for e in entries(c, case["id"]):
                if e["kind"] == kind and not e["withdrawn"] and (e["data"]["type"], e["data"]["value"]) == (data["type"], data["value"]):
                    raise ApiError(409, "duplicate", "This indicator is already in the case.")
        if kind == "result" and not tool:
            raise ApiError(400, "missing", "A tool result needs the name of the tool.")
        eid = insert(c, case["id"], kind, "tool" if tool else "user", tool, data)
        log(c, case["id"], "Added %s, %s" % (label(kind, data), "collected automatically by " + tool if tool else "entered by you"))
    return {"id": eid, "data": data}


@route("POST", "/api/cases/correct")
def correct(req):
    """Add a corrected version. The earlier one stays in the history and in the report."""
    reason = text(req.json.get("reason"), 500)
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM pos_case_entries WHERE id=?", (req.arg("id", int),)).fetchone()
        if not row:
            raise ApiError(404, "not_found", "That entry does not exist.")
        last = c.execute("SELECT data, withdrawn FROM pos_case_revisions WHERE entry_id=? ORDER BY id DESC LIMIT 1", (row["id"],)).fetchone()
        old = json.loads(last["data"])
        if "withdrawn" in req.json:
            gone = req.arg("withdrawn", bool)
            if gone and not reason:
                raise ApiError(400, "missing", "Say why this entry is withdrawn. It stays in the case, marked as withdrawn.")
            data, what = old, "Withdrew %s" % label(row["kind"], old) if gone else "Reinstated %s" % label(row["kind"], old)
        else:
            gone, data = bool(last["withdrawn"]), make(row["kind"], req.arg("data", dict), old)
            if data == old:
                return {"id": row["id"], "unchanged": True}
            what = "Corrected %s" % label(row["kind"], old)
        c.execute("INSERT INTO pos_case_revisions(entry_id,at,data,reason,withdrawn) VALUES(?,?,?,?,?)", (row["id"], time.time(), json.dumps(data), reason, int(gone)))
        log(c, row["case_id"], what + (": " + reason if reason else ""))
    return {"id": row["id"], "data": data}


# -- evidence -------------------------------------------------------------
def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(262144), b""):
            h.update(chunk)
    return h.hexdigest()


def evidence_dir(case):
    d = os.path.join(case["folder"], "evidence")
    if os.path.realpath(d) != d or not fs.inside(d, root()):
        raise ApiError(409, "moved", "The evidence folder of this case was replaced by a link. Put the real folder back at %s." % d)
    return d


def ensure_folder(case):
    try:
        os.makedirs(os.path.join(case["folder"], "evidence"), mode=0o700, exist_ok=True)
    except FileExistsError:
        raise ApiError(409, "moved", "Something else is in the place of this case's folder: %s" % case["folder"])


@route("POST", "/api/cases/evidence")
def add_evidence(req):
    src = fs.resolve(req.arg("path"))
    note = text(req.json.get("note"), 5000)
    st = os.stat(src)
    if not stat.S_ISREG(st.st_mode):
        raise ApiError(400, "not_file", "Choose a file. To keep a folder, zip it first.")
    if st.st_size > MAX_EVIDENCE:
        raise ApiError(413, "too_large", "Evidence files are limited to 300 MB.")
    with db.connect() as c:
        case = one(c, req.arg("case", int))
    ensure_folder(case)
    folder = evidence_dir(case)
    if st.st_size > fs.shutil.disk_usage(folder).free:
        raise ApiError(507, "no_space", "There is not enough free space for a copy.")
    name = re.sub(r"[\x00-\x1f/\\]", "_", fs.clean(os.path.basename(src)))
    while len(name.encode()) > 200:
        name = name[1:]
    for n in range(1, 10000):
        dst = os.path.join(folder, "%03d-%s" % (n, name))
        if [x for x in os.listdir(folder) if x.startswith("%03d-" % n)]:
            continue
        try:
            fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            break
        except FileExistsError:
            continue
    try:
        h, size = hashlib.sha256(), 0
        with open(src, "rb") as f, os.fdopen(fd, "wb") as out:
            for chunk in iter(lambda: f.read(262144), b""):
                h.update(chunk)
                size += len(chunk)
                if size > MAX_EVIDENCE:
                    raise ApiError(413, "too_large", "The file grew while it was being copied. Stop the program that writes to it.")
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        digest = h.hexdigest()
        if sha256(dst) != digest:                 # what is on disk, not what we meant to write
            raise ApiError(500, "copy_failed", "The copy does not match the original. Nothing was added.")
        after = os.stat(src)
        os.chmod(dst, 0o444)
    except BaseException:
        os.unlink(dst)
        raise
    data = {"name": os.path.basename(dst), "original": fs.clean(src), "size": size, "sha256": digest, "mtime": st.st_mtime, "copied_at": time.time(), "note": note,
            "changed_during": (after.st_mtime_ns, after.st_size) != (st.st_mtime_ns, st.st_size)}
    with db.connect() as c:
        eid = insert(c, case["id"], "evidence", "tool", "Evidence copy", data)
        log(c, case["id"], "Copied evidence from %s as %s, SHA-256 %s" % (data["original"], data["name"], digest))
    return {"id": eid, "data": data}


def verify(case, items):
    out = []
    for e in items:
        if e["kind"] != "evidence":
            continue
        d = e["data"]
        path = os.path.join(case["folder"], "evidence", d["name"])
        try:
            if os.path.islink(path) or not os.path.isfile(path):
                state, now = "missing", ""
            else:
                now = sha256(path)
                state = "ok" if now == d["sha256"] else "changed"
        except OSError as err:
            state, now = "unreadable", err.strerror or ""
        out.append({"id": e["id"], "name": d["name"], "state": state, "expected": d["sha256"], "found": now, "size": d["size"]})
    return out


@route("POST", "/api/cases/verify")
def verify_case(req):
    with db.connect() as c:
        case = one(c, req.arg("id", int))
        items = entries(c, case["id"])
    res = verify(case, items)
    bad = [r for r in res if r["state"] != "ok"]
    with db.connect() as c:
        log(c, case["id"], "Checked %d evidence file(s): %s" % (len(res), "all match their recorded SHA-256" if not bad else "; ".join("%s is %s" % (r["name"], r["state"]) for r in bad)[:800]))
    return {"items": res, "ok": not bad, "at": time.time()}


# -- reports --------------------------------------------------------------
def utc(t, secs=True):
    return time.strftime("%Y-%m-%d %H:%M:%S UTC" if secs else "%Y-%m-%d %H:%M UTC", time.gmtime(t))


def origin(e):
    return "Collected automatically by %s" % e["tool"] if e["origin"] == "tool" else "Entered by you"


def md(s):
    """Plain text inside Markdown: nothing in it may become a link, a tag or a table cell."""
    return re.sub(r"([\\`*_\[\]<>|#~!])", r"\\\1", str(s)).replace("\n", " ")


def fence(s):
    longest = max([len(m) for m in re.findall(r"`+", s)] or [0])
    f = "`" * max(3, longest + 1)
    return "%stext\n%s\n%s" % (f, s, f)


def facts(e):
    """The parts of an entry as (label, value) rows, shared by both report formats."""
    d, k = e["data"], e["kind"]
    if k == "indicator":
        rows = [("Type", {"ip": "IP address", "url": "Web address", "email": "Email address", "hash": d["detail"] + " hash", "domain": "Domain"}[d["type"]]), ("Value", d["value"])]
    elif k == "evidence":
        rows = [("File", d["name"]), ("Original location", d["original"]), ("Size", "%d bytes" % d["size"]), ("SHA-256", d["sha256"]), ("Original last changed", utc(d["mtime"])), ("Copied", utc(d["copied_at"]))]
        if d.get("changed_during"):
            rows.append(("Warning", "The original changed while it was being copied"))
    elif k == "event":
        rows = [("When", "%s (%s, UTC%s%02d:%02d)" % (d["local"].replace("T", " "), d["zone"], "-" if d["offset"] < 0 else "+", abs(d["offset"]) // 60, abs(d["offset"]) % 60)), ("In UTC", utc(d["utc"]))]
    elif k == "result":
        rows = [("Target", d["target"])] if d["target"] else []
        rows.append(("Collected", utc(d["at"])))
    else:
        rows = []
    if d.get("note"):
        rows.append(("Your remark", d["note"]))
    return rows


SECTIONS = (("event", "Timeline"), ("indicator", "Indicators"), ("evidence", "Evidence"), ("note", "Notes"), ("result", "Tool results"))


def ordered(items, kind):
    out = [e for e in items if e["kind"] == kind]
    return sorted(out, key=lambda e: e["data"]["utc"]) if kind == "event" else out


def revision_lines(e):
    out = []
    for i, h in enumerate(e["history"]):
        nxt = e["history"][i + 1] if i + 1 < len(e["history"]) else None
        d = h["data"]
        body = d.get("text") if e["kind"] != "result" else d.get("note")
        body = (d.get("value") or body or d.get("note") or "(no remark)") if e["kind"] != "event" else "%s %s: %s" % (d["local"].replace("T", " "), d["zone"], d["text"])
        out.append((utc(h["at"]), ("Withdrawn. " if h["withdrawn"] else "") + body[:2000], nxt["reason"] if nxt else e["last_reason"]))
    return out


def with_reasons(c, items):
    for e in items:
        e["last_reason"] = c.execute("SELECT reason FROM pos_case_revisions WHERE entry_id=? ORDER BY id DESC LIMIT 1", (e["id"],)).fetchone()[0]
    return items


def report_md(case, items, checks, logrows, now):
    state = {r["id"]: r["state"] for r in checks}
    out = ["# " + md(case["title"]), "", "Status: %s  " % case["status"], "Tags: %s  " % (md(case["tags"]) or "none"), "Opened: %s  " % utc(case["created_at"]),
           "Report made: %s by POCKET OS %s" % (utc(now), VERSION), "", "Each entry says whether you entered it or a tool collected it. Corrected and withdrawn entries keep their earlier versions.", ""]
    if case["description"]:
        out += ["## Summary", ""] + [md(p) if p.strip() else "" for p in case["description"].split("\n")] + [""]
    for kind, title in SECTIONS:
        rows = ordered(items, kind)
        if not rows:
            continue
        out += ["## " + title, ""]
        for e in rows:
            d = e["data"]
            head = d.get("title") or d.get("value") or d.get("name") or (utc(d["utc"], False) if kind == "event" else "Note, " + utc(e["created_at"], False))
            out += ["### %s%s" % (md(head), " (withdrawn: %s)" % md(e["last_reason"]) if e["withdrawn"] else ""), "", "*%s, recorded %s*" % (md(origin(e)), utc(e["created_at"])), ""]
            rs = facts(e)
            if kind == "evidence":
                rs.append(("Integrity", {"ok": "Matches the recorded SHA-256 at the time of this report", "changed": "CHANGED: does not match the recorded SHA-256", "missing": "MISSING from the evidence folder"}.get(state.get(e["id"]), "Could not be read")))
            if rs:
                out += ["| Detail | Value |", "| --- | --- |"] + ["| %s | %s |" % (k, md(v)) for k, v in rs] + [""]
            if d.get("text"):
                out += [fence(d["text"]) if kind == "result" else "\n".join(md(x) + "  " for x in d["text"].split("\n")), ""]
            for at, body, why in revision_lines(e):
                out += ["> Earlier version from %s: %s%s" % (at, md(body), " (reason for the change: %s)" % md(why) if why else ""), ""]
    out += ["## Activity", ""] + ["- %s: %s" % (utc(r["at"]), md(r["text"])) for r in logrows] + [""]
    return "\n".join(out)


CSS = """body{font:15px/1.5 -apple-system,"Segoe UI",sans-serif;color:#1b2430;background:#fff;max-width:820px;margin:0 auto;padding:24px 18px}h1{font-size:26px;margin:0 0 6px}h2{font-size:19px;margin:30px 0 8px;border-bottom:2px solid #d5dbe3;padding-bottom:4px}
.e{border-left:4px solid #c3cbd6;padding:2px 0 6px 12px;margin:14px 0;break-inside:avoid}.e.tool{border-color:#3178b9}.e h3{font-size:15.5px;margin:0;overflow-wrap:anywhere}.o{font-size:13px;color:#4c5a6b;margin:2px 0 6px}.o b{color:#24577f}.user .o b{color:#6a4a12}
table{border-collapse:collapse;width:100%;font-size:13.5px}td{border-top:1px solid #dfe4ea;padding:5px 10px 5px 0;vertical-align:top;overflow-wrap:anywhere}td:first-child{white-space:nowrap;color:#4c5a6b;width:1%}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f6f8;padding:10px;font:12.5px/1.45 ui-monospace,Menlo,monospace;margin:6px 0}
.x{color:#9b1c1c;font-weight:600}.ok{color:#1b6b3a}.h{font-size:13px;color:#4c5a6b;margin:6px 0;border-left:2px dashed #c3cbd6;padding-left:8px;overflow-wrap:anywhere}.w h3{text-decoration:line-through}.p{white-space:pre-wrap;overflow-wrap:anywhere;margin:6px 0}li{font-size:13px;overflow-wrap:anywhere}@media print{body{padding:0;max-width:none}pre{border:1px solid #ccc}h2{break-after:avoid}}"""


def report_html(case, items, checks, logrows, now):
    x = html.escape
    state = {r["id"]: r["state"] for r in checks}
    out = ['<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
           "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">",
           "<title>%s</title><style>%s</style></head><body><h1>%s</h1>" % (x(case["title"]), CSS, x(case["title"])),
           "<table>%s</table>" % "".join("<tr><td>%s</td><td>%s</td></tr>" % (k, x(v)) for k, v in (("Status", case["status"]), ("Tags", case["tags"] or "none"), ("Opened", utc(case["created_at"])), ("Report made", "%s by POCKET OS %s" % (utc(now), VERSION)))),
           '<p class="o">Each entry says whether you entered it or a tool collected it (blue line at the side). Corrected and withdrawn entries keep their earlier versions.</p>']
    if case["description"]:
        out.append('<h2>Summary</h2><div class="p">%s</div>' % x(case["description"]))
    for kind, title in SECTIONS:
        rows = ordered(items, kind)
        if not rows:
            continue
        out.append("<h2>%s</h2>" % title)
        for e in rows:
            d = e["data"]
            head = d.get("title") or d.get("value") or d.get("name") or (utc(d["utc"], False) if kind == "event" else "Note")
            out.append('<div class="e %s%s"><h3>%s</h3><p class="o"><b>%s</b>, recorded %s</p>' % (e["origin"], " w" if e["withdrawn"] else "", x(head), x(origin(e)), utc(e["created_at"])))
            if e["withdrawn"]:
                out.append('<p class="x">Withdrawn: %s</p>' % x(e["last_reason"]))
            rs = "".join("<tr><td>%s</td><td>%s</td></tr>" % (x(k), x(str(v))) for k, v in facts(e))
            if kind == "evidence":
                ok = state.get(e["id"])
                rs += '<tr><td>Integrity</td><td class="%s">%s</td></tr>' % ("ok" if ok == "ok" else "x", {"ok": "Matches the recorded SHA-256 at the time of this report", "changed": "Changed: does not match the recorded SHA-256", "missing": "Missing from the evidence folder"}.get(ok, "Could not be read"))
            if rs:
                out.append("<table>%s</table>" % rs)
            if d.get("text"):
                out.append(("<pre>%s</pre>" if kind == "result" else '<div class="p">%s</div>') % x(d["text"]))
            for at, body, why in revision_lines(e):
                out.append('<p class="h">Earlier version from %s: %s%s</p>' % (at, x(body), " (reason for the change: %s)" % x(why) if why else ""))
            out.append("</div>")
    out.append("<h2>Activity</h2><ul>%s</ul></body></html>" % "".join("<li>%s: %s</li>" % (utc(r["at"]), x(r["text"])) for r in logrows))
    return "\n".join(out)


EXPORT_NAME = re.compile(r"^(?:report-\d{8}-\d{6}(?:-\d+)?\.(?:md|html)|case-\d{8}-\d{6}(?:-\d+)?\.zip)$")


def exports(case):
    out = []
    try:
        for n in os.listdir(case["folder"]):
            p = os.path.join(case["folder"], n)
            if EXPORT_NAME.match(n) and not os.path.islink(p) and os.path.isfile(p):
                st = os.stat(p)
                out.append({"name": n, "path": p, "size": st.st_size, "at": st.st_mtime})
    except OSError:
        pass
    return sorted(out, key=lambda e: -e["at"])[:50]


def new_file(folder, stem, ext):
    for n in range(1, 100):
        path = os.path.join(folder, "%s%s.%s" % (stem, "" if n == 1 else "-%d" % n, ext))
        try:
            return path, os.fdopen(os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600), "w+b")
        except FileExistsError:
            continue
    raise ApiError(409, "exists", "Too many exports in one second. Try again.")


@route("POST", "/api/cases/export")
def export(req):
    fmt = req.arg("format")
    if fmt not in ("md", "html", "zip"):
        raise ApiError(400, "bad_value", "Unknown format.")
    with db.connect() as c:
        case = one(c, req.arg("id", int))
        items = with_reasons(c, entries(c, case["id"]))
        rows = [dict(r) for r in c.execute("SELECT at,text FROM pos_case_log WHERE case_id=? ORDER BY id", (case["id"],))]
    ensure_folder(case)
    evidence = evidence_dir(case)
    checks, now = verify(case, items), time.time()
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(now))
    docs = {"md": lambda: report_md(case, items, checks, rows, now).encode("utf-8", "replace"), "html": lambda: report_html(case, items, checks, rows, now).encode("utf-8", "replace")}
    if fmt != "zip":
        path, f = new_file(case["folder"], "report-" + stamp, fmt)
        with f:
            f.write(docs[fmt]())
    else:
        need = sum(r["size"] for r in checks)
        if need > fs.shutil.disk_usage(case["folder"]).free:
            raise ApiError(507, "no_space", "There is not enough free space for the ZIP file.")
        path, f = new_file(case["folder"], "case-" + stamp, "zip")
        try:
            manifest = []
            with f, zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED, compresslevel=1, strict_timestamps=False) as z:
                def put(name, data):
                    z.writestr(name, data)
                    manifest.append({"name": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
                put("report.md", docs["md"]())
                put("report.html", docs["html"]())
                put("case.json", json.dumps({"case": {k: v for k, v in case.items() if k != "folder"}, "entries": items, "activity": rows}, indent=1, ensure_ascii=False).encode("utf-8", "replace"))
                by = {r["id"]: r for r in checks}
                for e in items:
                    r = by.get(e["id"])
                    if not r or r["state"] in ("missing", "unreadable"):
                        continue
                    h, size = hashlib.sha256(), 0
                    with open(os.path.join(evidence, r["name"]), "rb") as src, z.open("evidence/" + r["name"], "w", force_zip64=True) as dst:
                        for chunk in iter(lambda: src.read(262144), b""):
                            h.update(chunk)
                            size += len(chunk)
                            dst.write(chunk)
                    manifest.append({"name": "evidence/" + r["name"], "size": size, "sha256": h.hexdigest(), "recorded_sha256": r["expected"], "matches_record": h.hexdigest() == r["expected"]})
                info = {"made": utc(now), "by": "POCKET OS " + VERSION, "files": manifest, "missing_evidence": [r["name"] for r in checks if r["state"] in ("missing", "unreadable")]}
                z.writestr("manifest.json", json.dumps(info, indent=1, ensure_ascii=False).encode("utf-8", "replace"))
                z.writestr("SHA256SUMS", "".join("%s  %s\n" % (m["sha256"], m["name"]) for m in manifest).encode("utf-8", "replace"))
        except BaseException:
            os.unlink(path)
            raise
    bad = [r["name"] for r in checks if r["state"] != "ok"]
    digest = sha256(path)
    with db.connect() as c:
        log(c, case["id"], "Exported %s, SHA-256 %s%s" % (os.path.basename(path), digest, "; evidence with problems: " + ", ".join(bad)[:400] if bad else ""))
    return {"name": os.path.basename(path), "path": path, "size": os.path.getsize(path), "sha256": digest, "problems": bad}


@route("GET", "/api/cases/view")
def view(req):
    """Show an exported HTML report in a browser tab, for printing. It cannot run script or load anything."""
    raw, name = req.q("id") or "", req.q("name") or ""
    with db.connect() as c:
        case = one(c, int(raw) if re.match(r"^\d{1,12}$", raw) else -1)
    path = os.path.join(case["folder"], name)
    if not EXPORT_NAME.match(name) or not name.endswith(".html") or not os.path.isfile(path) or os.path.realpath(path) != path:
        raise ApiError(404, "not_found", "That report is no longer in the case folder.")
    f = open(path, "rb")
    return Stream(f, os.fstat(f.fileno()).st_size, "text/html; charset=utf-8",
                  {"Content-Security-Policy": "sandbox allow-modals; default-src 'none'; style-src 'unsafe-inline'"})
