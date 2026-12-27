"""Planner: scheduling on top of the shared tasks table.

The tasks table belongs to the older app: its columns are discovered, never assumed and never
altered. Everything the planner adds is in pos_task_meta and pos_task_items, keyed by task id.
Repeats are worked out with calendar dates only, so daylight saving cannot shift them.
"The current date" always comes from the browser, because iSH often runs on UTC.
"""
import calendar
import json
import re
import time
from datetime import date, datetime, timedelta

from . import db
from .web import ApiError, route

DONE = ("done", "completed", "complete")
OPEN_LIMIT, DONE_LIMIT = 2000, 300


@db.migration("planner-1")
def tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS pos_task_meta (task_id INTEGER PRIMARY KEY, born TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', time TEXT NOT NULL DEFAULT '', project_id INTEGER, tags TEXT NOT NULL DEFAULT '[]',
        minutes INTEGER NOT NULL DEFAULT 0, repeat TEXT NOT NULL DEFAULT '', remind INTEGER NOT NULL DEFAULT 0,
        reminded TEXT NOT NULL DEFAULT '', plan_date TEXT NOT NULL DEFAULT '', plan_pos REAL NOT NULL DEFAULT 0,
        done_on TEXT NOT NULL DEFAULT '', next_id INTEGER, made TEXT NOT NULL DEFAULT '', edited INTEGER NOT NULL DEFAULT 0,
        extra TEXT NOT NULL DEFAULT '{}')""")
    c.execute("""CREATE TABLE IF NOT EXISTS pos_task_items (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL,
        title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, pos INTEGER NOT NULL DEFAULT 0)""")
    c.execute("CREATE INDEX IF NOT EXISTS pos_task_items_task ON pos_task_items(task_id)")
    c.execute("CREATE TABLE IF NOT EXISTS pos_task_trash (id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, data TEXT NOT NULL)")


# -- repeats --------------------------------------------------------------
def month_day(year, month, day):
    """The day in that month, or the month's last day when it is shorter."""
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def check_repeat(r):
    """A clean copy of a repeat rule, '' for none."""
    if not r:
        return ""
    bad = ApiError(400, "bad_value", "That repeat setting is not understood.")
    if not isinstance(r, dict):
        raise bad
    kind = r.get("kind")

    def num(k, lo, hi):
        v = r.get(k)
        if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
            raise bad
        return v
    if kind in ("daily", "weekdays"):
        return {"kind": kind}
    if kind == "weekly":
        days = r.get("days")
        if not isinstance(days, list) or not days or any(isinstance(d, bool) or d not in range(7) for d in days):
            raise ApiError(400, "bad_value", "Choose at least one day of the week.")
        return {"kind": kind, "days": sorted(set(days))}      # Monday is 0
    if kind == "monthly":
        return {"kind": kind, "day": num("day", 1, 31)}
    if kind == "every":
        return {"kind": kind, "n": num("n", 1, 3650)}
    if kind == "yearly":
        return {"kind": kind, "month": num("month", 1, 12), "day": num("day", 1, 31)}
    raise bad


def next_date(rule, due, after=None):
    """The first date the rule allows that is later than both due and after.

    "Every n days" counts from due, so finishing late does not shift the pattern.
    """
    last = max(due, after or due)
    kind = rule["kind"]
    try:
        if kind == "every":
            return due + timedelta(days=((last - due).days // rule["n"] + 1) * rule["n"])
        if kind == "monthly":
            d = month_day(last.year, last.month, rule["day"])
            return d if d > last else month_day(last.year + last.month // 12, last.month % 12 + 1, rule["day"])
        if kind == "yearly":
            d = month_day(last.year, rule["month"], rule["day"])
            return d if d > last else month_day(last.year + 1, rule["month"], rule["day"])
        days = {"daily": range(7), "weekdays": range(5)}.get(kind) or rule["days"]
        d = last + timedelta(days=1)
        while d.weekday() not in days:
            d += timedelta(days=1)
        return d
    except (OverflowError, ValueError):      # past the year 9999
        return None


def as_date(raw):
    try:
        return date.fromisoformat(raw) if re.match(r"^\d{4}-\d\d-\d\d$", raw or "") else None
    except ValueError:
        return None


def day_arg(raw, empty=True):
    if raw in (None, "") and empty:
        return ""
    if not isinstance(raw, str) or not as_date(raw):
        raise ApiError(400, "bad_value", "Dates look like 2026-12-31.")
    return raw


# -- the shared table -----------------------------------------------------
FIELD = {"title": "title", "priority": "priority", "due": "due_date", "done": "status"}


def view(row, extra):
    """One shape for a task whatever columns the table has; what a column can't hold is in extra."""
    due = str(row["due_date"] or "") if "due_date" in row else extra.get("due", "")
    pr = str((row["priority"] if "priority" in row else extra.get("priority")) or "normal").lower()
    done = str(row["status"]).lower() in DONE if "status" in row else bool(extra.get("done"))
    return {"id": row["id"], "title": str(row.get("title") or ""), "priority": pr if pr in ("low", "normal", "high") else "normal",
            "due": due if as_date(due) else "", "dueText": "" if as_date(due) else due, "done": done}


def put(c, tid, vals, meta):
    """Write title, priority, due and done to the shared table, or to extra where it has no such column."""
    cols, now = db.columns(c, "tasks"), datetime.now().isoformat(timespec="seconds")
    row, extra = {}, json.loads(meta["extra"])
    for k, v in vals.items():
        if FIELD[k] in cols:
            row[FIELD[k]] = ("done" if v else "open") if k == "done" else v
        else:
            extra[k] = v
    if row and "updated_at" in cols:
        row["updated_at"] = now
    if row:
        c.execute("UPDATE tasks SET %s WHERE id=?" % ",".join('"%s"=?' % k for k in row), list(row.values()) + [tid])
    if extra != json.loads(meta["extra"]):
        c.execute("UPDATE pos_task_meta SET extra=? WHERE task_id=?", (json.dumps(extra), tid))


def insert(c, title):
    """A bare row that satisfies whatever columns this table insists on."""
    now = datetime.now().isoformat(timespec="seconds")
    known = {"title": title, "priority": "normal", "status": "open", "due_date": "", "created_at": now, "updated_at": now}
    vals = {}
    for r in c.execute("PRAGMA table_info(tasks)"):
        if r["name"] in known:
            vals[r["name"]] = known[r["name"]]
        elif r["notnull"] and r["dflt_value"] is None and not r["pk"]:
            vals[r["name"]] = 0 if re.search("INT|REAL|NUM|BOOL", (r["type"] or "").upper()) else ""
    tid = c.execute("INSERT INTO tasks(%s) VALUES(%s)" % (",".join('"%s"' % k for k in vals), ",".join("?" * len(vals))), list(vals.values())).lastrowid
    c.execute("DELETE FROM pos_task_meta WHERE task_id=?", (tid,))       # an id can come back in tables without AUTOINCREMENT
    c.execute("DELETE FROM pos_task_items WHERE task_id=?", (tid,))
    c.execute("INSERT INTO pos_task_meta(task_id,born) VALUES(?,?)", (tid, vals.get("created_at", "")))
    return tid


def begin(c):
    c.isolation_level = None
    c.execute("BEGIN IMMEDIATE")


class Book:
    """All tasks with their extras, read in one transaction and brought up to date."""

    def __init__(self, c, today):
        self.c, self.today = c, today
        self.load()
        if self.settle():
            self.load()

    def load(self):
        c = self.c
        self.rows = {r["id"]: dict(r) for r in c.execute("SELECT * FROM tasks")}
        self.meta = {r["task_id"]: dict(r) for r in c.execute("SELECT * FROM pos_task_meta")}
        self.items = {}
        for r in c.execute("SELECT * FROM pos_task_items ORDER BY pos,id"):
            self.items.setdefault(r["task_id"], []).append({"id": r["id"], "title": r["title"], "done": bool(r["done"])})

    def core(self, tid):
        m = self.meta.get(tid)
        return view(self.rows[tid], json.loads(m["extra"]) if m else {})

    def settle(self):
        """Catch up with changes made by the older app, the dashboard or the terminal."""
        c, changed = self.c, 0
        for tid, m in list(self.meta.items()):
            row = self.rows.get(tid)
            if not row or str(row.get("created_at") or "") != m["born"]:
                c.execute("DELETE FROM pos_task_meta WHERE task_id=?", (tid,))
                c.execute("DELETE FROM pos_task_items WHERE task_id=?", (tid,))
                del self.meta[tid]
                self.items.pop(tid, None)
                changed = 1
        for tid in self.items:
            if tid not in self.meta:
                c.execute("DELETE FROM pos_task_items WHERE task_id=?", (tid,))
        for tid, row in self.rows.items():
            t, m = self.core(tid), self.meta.get(tid)
            if not m:
                if not t["done"]:
                    c.execute("INSERT INTO pos_task_meta(task_id,born) VALUES(?,?)", (tid, str(row.get("created_at") or "")))
                    changed = 1
            elif t["done"]:
                if not m["done_on"]:
                    c.execute("UPDATE pos_task_meta SET done_on=? WHERE task_id=?", (self.today, tid))
                    m["done_on"] = self.today
                    changed = 1
                if m["repeat"] and not m["made"]:
                    self.repeat(t, m)
                    changed = 1
            elif m["done_on"]:
                c.execute("UPDATE pos_task_meta SET done_on='' WHERE task_id=?", (tid,))
                self.unrepeat(m)
                changed = 1
        return changed

    def repeat(self, t, m):
        """The next occurrence. 'made' is set in the same transaction, so there is only ever one."""
        c = self.c
        today = as_date(m["done_on"]) or date.today()
        nxt = next_date(json.loads(m["repeat"]), as_date(t["due"]) or today, today)
        if not nxt:
            return
        nid = insert(c, t["title"])
        made = {"title": t["title"], "priority": t["priority"], "due": nxt.isoformat()}
        put(c, nid, dict(made), {"extra": "{}"})
        c.execute("""UPDATE pos_task_meta SET notes=?,time=?,project_id=?,tags=?,minutes=?,repeat=?,remind=? WHERE task_id=?""",
                  (m["notes"], m["time"], m["project_id"], m["tags"], m["minutes"], m["repeat"], m["remind"], nid))
        c.executemany("INSERT INTO pos_task_items(task_id,title,pos) VALUES(?,?,?)", [(nid, x["title"], n) for n, x in enumerate(self.items.get(t["id"], []))])
        c.execute("UPDATE pos_task_meta SET next_id=?, made=? WHERE task_id=?", (nid, json.dumps(made), t["id"]))

    def unrepeat(self, m):
        """Ticked by mistake: take the next occurrence away again, unless it was used."""
        if not m["made"]:
            return
        nid, made = m["next_id"], json.loads(m["made"])
        nm = self.meta.get(nid)
        if nid in self.rows and nm:
            t = self.core(nid)
            if t["done"] or nm["edited"] or nm["made"] or any(i["done"] for i in self.items.get(nid, [])) or any(t[k] != v for k, v in made.items()):
                return
            erase(self.c, nid)
        self.c.execute("UPDATE pos_task_meta SET next_id=NULL, made='' WHERE task_id=?", (m["task_id"],))

    def full(self, tid):
        t, m = self.core(tid), self.meta.get(tid) or {}
        t.update(notes=m.get("notes", ""), time=m.get("time", ""), project=m.get("project_id"), tags=json.loads(m.get("tags") or "[]"),
                 minutes=m.get("minutes", 0), repeat=json.loads(m["repeat"]) if m.get("repeat") else None, remind=m.get("remind", 0),
                 plan=m.get("plan_date", ""), pos=m.get("plan_pos", 0), doneOn=m.get("done_on", ""), items=self.items.get(tid, []))
        return t


def erase(c, tid):
    c.execute("DELETE FROM tasks WHERE id=?", (tid,))
    c.execute("DELETE FROM pos_task_meta WHERE task_id=?", (tid,))
    c.execute("DELETE FROM pos_task_items WHERE task_id=?", (tid,))


def today_of(raw):
    return raw if isinstance(raw, str) and as_date(raw) else date.today().isoformat()


@route("GET", "/api/planner")
def overview(req):
    """Open tasks, the most recent finished ones, and progress per project."""
    with db.connect() as c:
        begin(c)
        b = Book(c, today_of(req.q("today")))
        projects = [dict(r) for r in c.execute("SELECT id,name FROM pos_projects ORDER BY opened_at DESC")]
        c.execute("COMMIT")
    known = {p["id"]: p for p in projects}
    for p in projects:
        p.update(open=0, done=0)
    tasks = [b.full(i) for i in b.rows]
    for t in tasks:
        if t["project"] not in known:
            t["project"] = None
        else:
            known[t["project"]]["done" if t["done"] else "open"] += 1
    live = [t for t in tasks if not t["done"]]
    done = sorted((t for t in tasks if t["done"]), key=lambda t: (t["doneOn"], t["id"]), reverse=True)
    return {"items": live[-OPEN_LIMIT:] + done[:DONE_LIMIT], "projects": projects, "finished": len(done),
            "hidden": max(0, len(live) - OPEN_LIMIT)}


def clean(j, new):
    """Checked values from a request: (for the shared table, for the planner's table, checklist)."""
    vals, meta = {}, {}
    if new or "title" in j:
        vals["title"] = " ".join(str(j.get("title") or "").split())[:500]
        if not vals["title"]:
            raise ApiError(400, "missing", "Enter a task first.")
    if "priority" in j:
        if j["priority"] not in ("low", "normal", "high"):
            raise ApiError(400, "bad_value", "Priority must be low, normal or high.")
        vals["priority"] = j["priority"]
    if "due" in j:
        vals["due"] = day_arg(j["due"])
    if "notes" in j:
        meta["notes"] = str(j["notes"] or "")[:20000]
    if "time" in j:
        if j["time"] and not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", str(j["time"])):
            raise ApiError(400, "bad_value", "Times look like 15:30.")
        meta["time"] = j["time"] or ""
    if "project" in j:
        if j["project"] is not None and (isinstance(j["project"], bool) or not isinstance(j["project"], int)):
            raise ApiError(400, "bad_value", "Unknown project.")
        meta["project_id"] = j["project"]
    if "tags" in j:
        if not isinstance(j["tags"], list):
            raise ApiError(400, "bad_value", "Tags must be a list.")
        tags = [re.sub(r"[\s,#]+", "-", str(t).strip().lstrip("#")).strip("-")[:40] for t in j["tags"]]
        meta["tags"] = json.dumps(list(dict.fromkeys(t for t in tags if t))[:20])
    for k, lo, hi in (("minutes", 0, 100000), ("remind", -1, 40320)):
        if k in j:
            if isinstance(j[k], bool) or not isinstance(j[k], int) or not lo <= j[k] <= hi:
                raise ApiError(400, "bad_value", "That number is out of range: %s." % k)
            meta[k] = j[k]
    if "repeat" in j:
        r = check_repeat(j["repeat"])
        meta["repeat"] = json.dumps(r) if r else ""
    if "plan" in j:
        meta["plan_date"] = day_arg(j["plan"])
    items = None
    if "items" in j:
        if not isinstance(j["items"], list) or len(j["items"]) > 200:
            raise ApiError(400, "bad_value", "A checklist holds up to 200 entries.")
        items = [(str(i.get("title") or "").strip()[:300], int(bool(i.get("done")))) for i in j["items"] if isinstance(i, dict)]
        items = [i for i in items if i[0]]
    return vals, meta, items


def moment(due, clock, remind):
    """When a reminder is due, in the browser's local time, or ''. No time zone is involved."""
    if not (as_date(due) and clock) or remind < 0:
        return ""
    try:
        return (datetime.fromisoformat(due + "T" + clock) - timedelta(minutes=remind)).isoformat(timespec="minutes")
    except OverflowError:
        return ""


def find(b, tid):
    if tid not in b.rows:
        raise ApiError(404, "not_found", "That task no longer exists.")
    return b.core(tid)


@route("POST", "/api/planner/save")
def save(req):
    """Create a task, or change only the fields that are sent. now is the browser's local time."""
    j = req.json
    tid = req.arg("id", int, required=False)
    vals, meta, items = clean(j, tid is None)
    with db.connect() as c:
        begin(c)
        b = Book(c, today_of(j.get("today")))
        if tid is None:
            tid = insert(c, vals["title"])
        else:
            find(b, tid)
            if tid not in b.meta:
                c.execute("INSERT INTO pos_task_meta(task_id,born,edited) VALUES(?,?,1)", (tid, str(b.rows[tid].get("created_at") or "")))
        m = dict(c.execute("SELECT * FROM pos_task_meta WHERE task_id=?", (tid,)).fetchone())
        put(c, tid, vals, m)
        meta["edited"] = 1
        c.execute("UPDATE pos_task_meta SET %s WHERE task_id=?" % ",".join(k + "=?" for k in meta), list(meta.values()) + [tid])
        if items is not None:
            c.execute("DELETE FROM pos_task_items WHERE task_id=?", (tid,))
            c.executemany("INSERT INTO pos_task_items(task_id,title,done,pos) VALUES(?,?,?,?)", [(tid, t, d, n) for n, (t, d) in enumerate(items)])
        b.load()
        t = b.full(tid)
        if {"due", "time", "remind"} & set(j):
            # A reminder that is already in the past when it is set would only be noise.
            at = moment(t["due"], t["time"], t["remind"])
            now = j.get("now") if isinstance(j.get("now"), str) else ""
            c.execute("UPDATE pos_task_meta SET reminded=? WHERE task_id=?", (at if at and now and at <= now[:16] else "", tid))
        c.execute("COMMIT")
    return {"id": tid, "task": t}


@route("POST", "/api/planner/done")
def done(req):
    tid, flag, today = req.arg("id", int), req.arg("done", bool), today_of(req.json.get("today"))
    with db.connect() as c:
        begin(c)
        b = Book(c, today)
        find(b, tid)
        put(c, tid, {"done": flag}, b.meta.get(tid) or {"extra": "{}"})
        if tid not in b.meta:       # finished before the planner existed
            c.execute("INSERT INTO pos_task_meta(task_id,born) VALUES(?,?)", (tid, str(b.rows[tid].get("created_at") or "")))
        b = Book(c, today)
        nxt = b.meta[tid]["next_id"] if flag else None
        c.execute("COMMIT")
    return {"id": tid, "done": flag, "next": b.full(nxt) if nxt in b.rows else None}


@route("POST", "/api/planner/item")
def tick(req):
    with db.connect() as c:
        if not c.execute("UPDATE pos_task_items SET done=? WHERE id=?", (int(req.arg("done", bool)), req.arg("id", int))).rowcount:
            raise ApiError(404, "not_found", "That checklist entry no longer exists.")


@route("POST", "/api/planner/plan")
def plan(req):
    """Set a day's plan: order lists every task planned for that day. remove takes tasks off any plan."""
    d, order, remove = day_arg(req.json.get("date")), req.arg("order", list, []), req.arg("remove", list, [])
    if any(isinstance(i, bool) or not isinstance(i, int) for i in order + remove) or len(order) > 1000 or order and not d:
        raise ApiError(400, "bad_value", "That plan is not valid.")
    with db.connect() as c:
        begin(c)
        Book(c, d or today_of(None))
        for n, i in enumerate(order):
            c.execute("UPDATE pos_task_meta SET plan_date=?, plan_pos=?, edited=1 WHERE task_id=?", (d, n, i))
        for i in remove:
            c.execute("UPDATE pos_task_meta SET plan_date='', plan_pos=0 WHERE task_id=?", (i,))
        c.execute("COMMIT")


@route("POST", "/api/planner/delete")
def delete(req):
    """Delete, but keep a full copy for a month so it can be undone."""
    tid = req.arg("id", int)
    with db.connect() as c:
        begin(c)
        row = c.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
        if not row:
            raise ApiError(404, "not_found", "That task no longer exists.")
        meta = c.execute("SELECT * FROM pos_task_meta WHERE task_id=?", (tid,)).fetchone()
        items = c.execute("SELECT * FROM pos_task_items WHERE task_id=? ORDER BY pos,id", (tid,)).fetchall()
        data = {"task": dict(row), "meta": dict(meta) if meta else None, "items": [dict(i) for i in items]}
        token = c.execute("INSERT INTO pos_task_trash(at,data) VALUES(?,?)", (time.time(), json.dumps(data, default=str))).lastrowid
        c.execute("DELETE FROM pos_task_trash WHERE at<?", (time.time() - 30 * 86400,))
        erase(c, tid)
        c.execute("COMMIT")
    return {"undo": token}


@route("POST", "/api/planner/undelete")
def undelete(req):
    token = req.arg("undo", int)
    with db.connect() as c:
        begin(c)
        r = c.execute("SELECT data FROM pos_task_trash WHERE id=?", (token,)).fetchone()
        if not r:
            raise ApiError(404, "not_found", "That task can no longer be brought back.")
        d = json.loads(r["data"])
        cols = db.columns(c, "tasks")
        row = {k: v for k, v in d["task"].items() if k in cols}
        if c.execute("SELECT 1 FROM tasks WHERE id=?", (row["id"],)).fetchone():
            row.pop("id")
        tid = c.execute("INSERT INTO tasks(%s) VALUES(%s)" % (",".join('"%s"' % k for k in row), ",".join("?" * len(row))), list(row.values())).lastrowid
        if d["meta"]:
            m = dict(d["meta"], task_id=tid)
            c.execute("INSERT OR REPLACE INTO pos_task_meta(%s) VALUES(%s)" % (",".join(m), ",".join("?" * len(m))), list(m.values()))
        c.executemany("INSERT INTO pos_task_items(task_id,title,done,pos) VALUES(?,?,?,?)", [(tid, i["title"], i["done"], i["pos"]) for i in d["items"]])
        c.execute("DELETE FROM pos_task_trash WHERE id=?", (token,))
        c.execute("COMMIT")
    return {"id": tid}


def pairs(c, where):
    """(task, extras) for matching tasks. Two queries, because the older table may share column names."""
    for m in c.execute("SELECT * FROM pos_task_meta WHERE " + where).fetchall():
        row = c.execute("SELECT * FROM tasks WHERE id=?", (m["task_id"],)).fetchone()
        if row and str(dict(row).get("created_at") or "") == m["born"]:
            yield view(dict(row), json.loads(m["extra"])), m


@route("GET", "/api/planner/repeats")
def repeats(req):
    """Later dates of repeating tasks, for the calendar. They are not tasks yet."""
    start, end = as_date(req.q("from")), as_date(req.q("to"))
    if not start or not end or not 0 <= (end - start).days <= 62:
        raise ApiError(400, "bad_value", "Ask for up to two months.")
    out = []
    with db.connect() as c:
        for t, r in pairs(c, "repeat<>'' AND made=''"):
            rule, d = json.loads(r["repeat"]), as_date(t["due"])
            if t["done"] or not d:
                continue
            d = next_date(rule, d, max(d, start - timedelta(days=1)))
            while d and d <= end and len(out) < 1000:
                out.append({"id": t["id"], "date": d.isoformat()})
                d = next_date(rule, as_date(t["due"]), d)
    return {"items": out}


@route("GET", "/api/planner/reminders")
def reminders(req):
    """Tasks with a date and time that have not been announced yet, with the local time to do so."""
    out = []
    with db.connect() as c:
        for t, r in pairs(c, "time<>'' AND remind>=0"):
            at = moment(t["due"], r["time"], r["remind"])
            if at and not t["done"] and r["reminded"] != at:
                out.append({"id": t["id"], "title": t["title"], "due": t["due"], "time": r["time"], "at": at})
    return {"items": sorted(out, key=lambda x: x["at"])[:200]}


@route("POST", "/api/planner/reminded")
def reminded(req):
    """Claim reminders. Only the first window to ask gets each one, so nothing is announced twice."""
    mine = []
    with db.connect() as c:
        begin(c)
        for r in req.arg("items", list)[:200]:
            if isinstance(r, dict) and isinstance(r.get("id"), int) and isinstance(r.get("at"), str):
                if c.execute("UPDATE pos_task_meta SET reminded=? WHERE task_id=? AND reminded<>?", (r["at"][:16], r["id"], r["at"][:16])).rowcount:
                    mine.append(r["id"])
        c.execute("COMMIT")
    return {"items": mine}
