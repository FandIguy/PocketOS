"""SQLite. Shares ~/.pocketos/pocketos.db with the original terminal app.

The projects/tasks/notes tables belong to that app and may come from any of its
versions, so columns are discovered, never assumed, and never altered. Everything
the desktop adds lives in its own pos_* tables.
"""
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime

from . import config, fs
from .web import ApiError, route

PATH = os.path.join(config.DATA, "pocketos.db")


@contextmanager
def connect():
    c = sqlite3.connect(PATH, timeout=10)
    c.row_factory = sqlite3.Row
    try:
        with c:
            yield c
    finally:
        c.close()


MIGRATIONS = []


def migration(name):
    """Register a one-time schema change: @migration("planner-1") def up(c): c.execute(...)

    Names are permanent. Migrations only ever add; the whole database is copied first, so
    any of them can be undone by restoring that copy.
    """
    def deco(fn):
        if name in [n for n, _ in MIGRATIONS]:
            raise ValueError("duplicate migration " + name)
        MIGRATIONS.append((name, fn))
        return fn
    return deco


@migration("core-1")
def core(c):
    for sql in ("""CREATE TABLE IF NOT EXISTS pos_projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
            path TEXT NOT NULL UNIQUE, created_at REAL NOT NULL, opened_at REAL NOT NULL)""",
                """CREATE TABLE IF NOT EXISTS pos_activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL,
            path TEXT NOT NULL DEFAULT '')""",
                """CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, priority TEXT NOT NULL DEFAULT 'normal',
            status TEXT NOT NULL DEFAULT 'open', due_date TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)"""):
        c.execute(sql)


def snapshot(label):
    """A consistent copy of the database, made with SQLite's own backup API."""
    dest = os.path.join(config.BACKUPS, "db-%s-%s.sqlite" % (label, time.strftime("%Y%m%d-%H%M%S")))
    src = sqlite3.connect(PATH, timeout=10)
    out = sqlite3.connect(dest)
    try:
        src.backup(out)
    finally:
        out.close()
        src.close()
    os.chmod(dest, 0o600)
    return dest


def init():
    existed = os.path.exists(PATH)
    c = sqlite3.connect(PATH, timeout=30)
    try:
        c.execute("CREATE TABLE IF NOT EXISTS pos_migrations (name TEXT PRIMARY KEY, at REAL NOT NULL)")
        c.commit()
        done = {r[0] for r in c.execute("SELECT name FROM pos_migrations")}
        todo = [m for m in MIGRATIONS if m[0] not in done]
        if todo and existed:
            snapshot("before-update")
        for name, fn in todo:
            c.isolation_level = None
            c.execute("BEGIN IMMEDIATE")     # each one happens completely or not at all
            try:
                fn(c)
                c.execute("INSERT INTO pos_migrations VALUES(?,?)", (name, time.time()))
                c.execute("COMMIT")
            except BaseException:
                c.execute("ROLLBACK")
                raise
    finally:
        c.close()
    os.chmod(PATH, 0o600)


def activity(kind, text, path=""):
    with connect() as c:
        c.execute("INSERT INTO pos_activity(at,kind,text,path) VALUES(?,?,?,?)", (time.time(), kind, text, path))
        c.execute("DELETE FROM pos_activity WHERE id <= (SELECT MAX(id) FROM pos_activity) - 500")


def columns(c, table):
    return [r["name"] for r in c.execute("PRAGMA table_info(%s)" % table)]


@route("GET", "/api/tasks")
def list_tasks(req):
    with connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM tasks ORDER BY id DESC LIMIT 500")]
    return {"items": [{"id": r["id"], "title": r.get("title") or "", "priority": r.get("priority") or "normal",
                       "done": str(r.get("status")).lower() in ("done", "completed", "complete"),
                       "due": r.get("due_date") or ""} for r in rows]}


@route("POST", "/api/tasks/save")
def save_task(req):
    j = req.json
    vals = {}
    if "title" in j:
        vals["title"] = str(j["title"]).strip()[:500]
        if not vals["title"]:
            raise ApiError(400, "missing", "Enter a task first.")
    if "priority" in j:
        if j["priority"] not in ("low", "normal", "high"):
            raise ApiError(400, "bad_value", "Priority must be low, normal or high.")
        vals["priority"] = j["priority"]
    if "due" in j:
        if j["due"] and not re.match(r"^\d{4}-\d\d-\d\d$", str(j["due"])):
            raise ApiError(400, "bad_value", "Dates look like 2026-12-31.")
        vals["due_date"] = j["due"] or ""
    if "done" in j:
        vals["status"] = "done" if j["done"] else "open"
    with connect() as c:
        cols = columns(c, "tasks")
        now = datetime.now().isoformat(timespec="seconds")
        if j.get("id"):
            if "updated_at" in cols:
                vals["updated_at"] = now
            vals = {k: v for k, v in vals.items() if k in cols}
            if vals:
                c.execute("UPDATE tasks SET %s WHERE id=?" % ",".join(k + "=?" for k in vals), list(vals.values()) + [j["id"]])
            return {"id": j["id"]}
        if "title" not in vals:
            raise ApiError(400, "missing", "Enter a task first.")
        vals.update(created_at=now, updated_at=now)
        vals = {k: v for k, v in vals.items() if k in cols}
        cur = c.execute("INSERT INTO tasks(%s) VALUES(%s)" % (",".join(vals), ",".join("?" * len(vals))), list(vals.values()))
        return {"id": cur.lastrowid}


@route("POST", "/api/tasks/delete")
def delete_task(req):
    with connect() as c:
        c.execute("DELETE FROM tasks WHERE id=?", (req.arg("id", int),))


@route("GET", "/api/notes/legacy")
def legacy_notes(req):
    with connect() as c:
        if not columns(c, "notes"):
            return {"count": 0}
        return {"count": c.execute("SELECT COUNT(*) FROM notes").fetchone()[0]}


@route("POST", "/api/notes/export")
def export_notes(req):
    """Copy notes from the terminal app into Markdown files. The originals stay in the database."""
    folder = fs.resolve(req.arg("folder"))
    os.makedirs(folder, exist_ok=True)
    made = 0
    with connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM notes")] if columns(c, "notes") else []
    for r in rows:
        title = str(r.get("title") or "Untitled")
        name = (re.sub(r'[/\\\0:*?"<>|\n]+', "-", title).strip(". ") or "Untitled")[:80] + ".md"
        path = os.path.join(folder, name)
        if os.path.exists(path):
            path = os.path.join(folder, "%s (note %s).md" % (name[:-3], r["id"]))
            if os.path.exists(path):
                continue
        with open(path, "x", encoding="utf-8") as f:
            f.write("# %s\n\n%s\n" % (title, r.get("body") or r.get("content") or ""))
        made += 1
    return {"made": made, "total": len(rows), "folder": folder}
