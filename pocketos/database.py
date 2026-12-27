from pathlib import Path
import sqlite3
from datetime import datetime

DATA_DIR = Path.home() / ".pocketos"
DB_PATH = DATA_DIR / "pocketos.db"

def now():
    return datetime.now().isoformat(timespec="seconds")

def connection():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def initialize():
    with connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'normal',
            status TEXT NOT NULL DEFAULT 'open',
            due_date TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """)
        if not db.execute("SELECT 1 FROM projects LIMIT 1").fetchone():
            db.execute(
                "INSERT INTO projects(name,description,status,created_at) VALUES(?,?,?,?)",
                ("POCKET OS", "Your personal operating environment", "active", now())
            )

def counts():
    with connection() as db:
        return (
            db.execute("SELECT COUNT(*) FROM projects WHERE status='active'").fetchone()[0],
            db.execute("SELECT COUNT(*) FROM tasks WHERE status='open'").fetchone()[0],
            db.execute("SELECT COUNT(*) FROM notes").fetchone()[0],
        )

def list_projects():
    with connection() as db:
        return db.execute("SELECT * FROM projects ORDER BY id DESC").fetchall()

def add_project(name, description=""):
    with connection() as db:
        db.execute("INSERT INTO projects(name,description,created_at) VALUES(?,?,?)",
                   (name, description, now()))

def list_tasks():
    with connection() as db:
        return db.execute("SELECT * FROM tasks ORDER BY CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, id DESC").fetchall()

def add_task(title, priority="normal", due_date=""):
    with connection() as db:
        db.execute("INSERT INTO tasks(title,priority,due_date,created_at) VALUES(?,?,?,?)",
                   (title, priority, due_date, now()))

def complete_task(task_id):
    with connection() as db:
        db.execute("UPDATE tasks SET status='done' WHERE id=?", (task_id,))

def list_notes():
    with connection() as db:
        return db.execute("SELECT * FROM notes ORDER BY id DESC").fetchall()

def add_note(title, body):
    stamp = now()
    with connection() as db:
        db.execute("INSERT INTO notes(title,body,created_at,updated_at) VALUES(?,?,?,?)",
                   (title, body, stamp, stamp))
