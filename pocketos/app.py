from datetime import datetime
from pathlib import Path
import hashlib
import platform
import sys

from textual.app import App, ComposeResult
from textual.containers import Container, Horizontal, Vertical, Grid, ScrollableContainer
from textual.widgets import Header, Footer, Static, Button, Label, Input, TextArea
from textual import events

from . import database as db

APP_CSS = """
Screen {
    background: #080d13;
    color: #d8f7ef;
}
Header {
    background: #101b26;
    color: #50f5b5;
}
Footer {
    background: #101b26;
    color: #8ca9b8;
}
#statusbar {
    height: 3;
    padding: 1 2;
    background: #0d1720;
    color: #62f5c2;
    border-bottom: solid #174d4b;
}
#main {
    height: 1fr;
    padding: 1 2;
}
#page-title {
    height: 2;
    color: #61f5bd;
    text-style: bold;
    content-align: left middle;
}
#subtitle {
    height: 2;
    color: #7895a6;
}
#app-grid {
    grid-size: 2 3;
    grid-gutter: 1 2;
    grid-rows: 5 5 5;
    height: 19;
    margin: 1 0;
}
.app-tile {
    height: 5;
    border: round #1b6d68;
    background: #101c27;
    color: #c9fff0;
    content-align: center middle;
    text-style: bold;
}
.app-tile:focus {
    border: double #64ffd0;
    background: #17352f;
}
#stats {
    height: 5;
    padding: 1;
    border: round #254b59;
    background: #0d1720;
    color: #9ac7c5;
}
#dock {
    height: 3;
    padding: 0 1;
    background: #101b26;
    border-top: solid #174d4b;
    align: center middle;
}
#dock Button {
    min-width: 10;
    margin: 0 1;
    background: #142936;
    color: #78f5d0;
    border: none;
}
#dock Button.-active {
    background: #1b594f;
    color: white;
}
.section {
    height: 1fr;
    border: round #1b6d68;
    padding: 1 2;
    background: #0c151e;
}
.item {
    padding: 1;
    margin-bottom: 1;
    border-bottom: solid #1b3440;
}
.field {
    margin: 1 0;
}
.action-row {
    height: auto;
    margin: 1 0;
}
.action-row Button {
    margin-right: 1;
}
Input, TextArea {
    background: #101e29;
    border: round #276b68;
    color: #e4fff7;
}
Button {
    background: #153b3d;
    color: #bffff0;
    border: round #318c7b;
}
Button:hover {
    background: #1d6257;
}
.muted {
    color: #7895a6;
}
.good {
    color: #65f5b9;
}
.warn {
    color: #ffd477;
}
#content-scroll {
    height: 1fr;
}
"""

class PocketOS(App):
    TITLE = "POCKET OS"
    SUB_TITLE = "PERSONAL OPERATING ENVIRONMENT // iSH EDITION"
    CSS = APP_CSS
    BINDINGS = [
        ("escape", "home", "Home"),
        ("q", "quit", "Quit"),
        ("ctrl+c", "quit", "Quit"),
    ]

    def __init__(self):
        super().__init__()
        self.current_page = "home"

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("◆ SYSTEM ONLINE     POCKET OS 0.2.0     LOCAL-FIRST     " + datetime.now().strftime("%a %d %b · %H:%M"), id="statusbar")
        yield Container(id="main")
        with Horizontal(id="dock"):
            yield Button("⌂ HOME", id="dock-home")
            yield Button("▦ APPS", id="dock-apps")
            yield Button("▣ TASKS", id="dock-tasks")
            yield Button("✎ NOTES", id="dock-notes")
            yield Button("⚙ SYSTEM", id="dock-system")
        yield Footer()

    async def on_mount(self):
        db.initialize()
        await self.show_home()

    async def on_button_pressed(self, event: Button.Pressed):
        bid = event.button.id or ""
        routes = {
            "dock-home": self.show_home,
            "dock-apps": self.show_apps,
            "dock-tasks": self.show_tasks,
            "dock-notes": self.show_notes,
            "dock-system": self.show_system,
            "app-projects": self.show_projects,
            "app-tasks": self.show_tasks,
            "app-notes": self.show_notes,
            "app-cyber": self.show_cyber,
            "app-ai": self.show_ai,
            "app-files": self.show_files,
            "app-dev": self.show_developer,
            "app-auto": self.show_automotive,
            "app-creative": self.show_creative,
            "add-project": self.save_project,
            "add-task": self.save_task,
            "add-note": self.save_note,
            "complete-task": self.mark_task_done,
            "hash-file": self.hash_file,
            "back-home": self.show_home,
        }
        action = routes.get(bid)
        if action:
            await action()

    async def set_page(self, title, widgets, page):
        self.current_page = page
        main = self.query_one("#main", Container)
        await main.remove_children()
        await main.mount(Static(title, id="page-title"), *widgets)

    async def show_home(self):
        p, t, n = db.counts()
        welcome = Static("WELCOME BACK\nYour workspace is ready. Choose an application to continue.", id="subtitle")
        stats = Static(f"  ACTIVE PROJECTS     {p:>3}       OPEN TASKS     {t:>3}       NOTES     {n:>3}", id="stats")
        tiles = [
            ("▣\\nPROJECTS", "app-projects"),
            ("✓\\nTASKS", "app-tasks"),
            ("✎\\nNOTES", "app-notes"),
            ("⌘\\nCYBER LAB", "app-cyber"),
            ("✧\\nAI CORE", "app-ai"),
            ("▤\\nFILE SYSTEM", "app-files"),
        ]
        grid = Grid(*(Button(label, id=ident, classes="app-tile") for label, ident in tiles), id="app-grid")
        hint = Static("TIP  •  Use the dock to jump between your most-used applications. Press ESC for Home.", classes="muted")
        await self.set_page("POCKET OS  /  DESKTOP", [welcome, stats, grid, hint], "home")

    async def show_apps(self):
        tiles = [
            ("▣\\nPROJECTS", "app-projects"), ("✓\\nTASKS", "app-tasks"),
            ("✎\\nNOTES", "app-notes"), ("⌘\\nCYBER LAB", "app-cyber"),
            ("✧\\nAI CORE", "app-ai"), ("▤\\nFILE SYSTEM", "app-files"),
            ("⌘\\nDEVELOPER", "app-dev"), ("◇\\nAUTOMOTIVE", "app-auto"),
            ("♫\\nCREATIVE", "app-creative"), ("⚙\\nSYSTEM", "dock-system"),
        ]
        grid = Grid(*(Button(label, id=ident, classes="app-tile") for label, ident in tiles), id="app-grid")
        await self.set_page("APPLICATION LAUNCHER", [Static("Select an application. Some modules are foundations for later releases.", id="subtitle"), grid], "apps")

    async def show_projects(self):
        rows = db.list_projects()
        content = [Static("Create and track your active projects.", id="subtitle"),
                   Input(placeholder="Project name", id="project-name"),
                   Input(placeholder="Short description (optional)", id="project-desc"),
                   Horizontal(Button("＋ ADD PROJECT", id="add-project"), classes="action-row")]
        body = []
        for r in rows:
            body.append(Static(f"#{r['id']}  {r['name']}  [{r['status']}]\n    {r['description']}", classes="item"))
        if not body:
            body = [Static("No projects yet.", classes="muted")]
        await self.set_page("DEVELOPER STATION  /  PROJECTS", content + [ScrollableContainer(*body, id="content-scroll")], "projects")

    async def save_project(self):
        name = self.query_one("#project-name", Input).value.strip()
        desc = self.query_one("#project-desc", Input).value.strip()
        if not name:
            self.notify("Enter a project name first.", severity="warning")
            return
        db.add_project(name, desc)
        self.notify("Project saved.")
        await self.show_projects()

    async def show_tasks(self):
        rows = db.list_tasks()
        content = [Static("Capture tasks and keep your next steps visible.", id="subtitle"),
                   Input(placeholder="Task description", id="task-title"),
                   Input(placeholder="Priority: low / normal / high", id="task-priority", value="normal"),
                   Input(placeholder="Due date: YYYY-MM-DD (optional)", id="task-due"),
                   Horizontal(Button("＋ ADD TASK", id="add-task"), classes="action-row")]
        body = []
        for r in rows:
            due = f" · due {r['due_date']}" if r["due_date"] else ""
            body.append(Static(f"#{r['id']}  [{r['status']}] [{r['priority']}]  {r['title']}{due}", classes="item"))
        if not body:
            body = [Static("No tasks yet.", classes="muted")]
        content.append(Static("To complete a task, enter its ID below.", classes="muted"))
        content.append(Input(placeholder="Task ID to mark complete", id="task-complete-id"))
        content.append(Horizontal(Button("✓ COMPLETE TASK", id="complete-task"), classes="action-row"))
        content.append(ScrollableContainer(*body, id="content-scroll"))
        await self.set_page("LIFE MANAGEMENT  /  TASKS", content, "tasks")

    async def save_task(self):
        title = self.query_one("#task-title", Input).value.strip()
        priority = self.query_one("#task-priority", Input).value.strip().lower() or "normal"
        due = self.query_one("#task-due", Input).value.strip()
        if not title:
            self.notify("Enter a task first.", severity="warning")
            return
        if priority not in ("low", "normal", "high"):
            self.notify("Priority must be low, normal, or high.", severity="warning")
            return
        db.add_task(title, priority, due)
        self.notify("Task saved.")
        await self.show_tasks()

    async def mark_task_done(self):
        raw = self.query_one("#task-complete-id", Input).value.strip()
        if not raw.isdigit():
            self.notify("Enter a numeric task ID.", severity="warning")
            return
        db.complete_task(int(raw))
        self.notify("Task updated.")
        await self.show_tasks()

    async def show_notes(self):
        rows = db.list_notes()
        content = [Static("Save quick thoughts, research, and project notes.", id="subtitle"),
                   Input(placeholder="Note title", id="note-title"),
                   TextArea(id="note-body"),
                   Horizontal(Button("＋ SAVE NOTE", id="add-note"), classes="action-row")]
        body = []
        for r in rows:
            preview = r["body"].replace("\n", " ")[:100]
            body.append(Static(f"#{r['id']}  {r['title']}\n    {preview}", classes="item"))
        if not body:
            body = [Static("No notes saved yet.", classes="muted")]
        content.append(ScrollableContainer(*body, id="content-scroll"))
        await self.set_page("LIFE MANAGEMENT  /  NOTES", content, "notes")

    async def save_note(self):
        title = self.query_one("#note-title", Input).value.strip()
        body = self.query_one("#note-body", TextArea).text.strip()
        if not title:
            self.notify("Enter a note title.", severity="warning")
            return
        db.add_note(title, body)
        self.notify("Note saved.")
        await self.show_notes()

    async def show_cyber(self):
        widgets = [
            Static("A starter forensic utility. Hash a file to establish a repeatable integrity fingerprint.", id="subtitle"),
            Input(placeholder="Path to a file inside iSH", id="hash-path"),
            Button("CALCULATE SHA-256", id="hash-file"),
            Static("No file analyzed yet.", id="hash-result", classes="section"),
            Static("Future tools: file signatures, metadata inspection, text/log search, and case notes.", classes="muted")
        ]
        await self.set_page("CYBER LAB  /  FILE INTEGRITY", widgets, "cyber")

    async def hash_file(self):
        path = Path(self.query_one("#hash-path", Input).value.strip()).expanduser()
        result = self.query_one("#hash-result", Static)
        try:
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(65536), b""):
                    digest.update(chunk)
            result.update(f"SHA-256\n{digest.hexdigest()}\n\nFILE: {path}\nSTATUS: HASH COMPLETE")
        except Exception as exc:
            result.update(f"Could not hash file: {exc}")

    async def show_ai(self):
        await self.set_page("AI CORE  /  CONNECTION", [
            Static("AI integration is intentionally optional. No data leaves your phone in this build.", id="subtitle"),
            Static("Planned capabilities\n\n• Ask an online model to explain code or research notes\n• Summarize project and task status\n• Draft plans and structured checklists\n• Require confirmation before any file-changing action", classes="section"),
            Static("Next step: add a user-configured API provider and explicit privacy controls.", classes="muted")
        ], "ai")

    async def show_files(self):
        home = Path.home()
        entries = sorted(home.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))[:35]
        lines = [f"{'DIR ' if p.is_dir() else 'FILE'}  {p.name}" for p in entries]
        await self.set_page("FILE SYSTEM  /  HOME DIRECTORY", [
            Static(f"Browsing: {home}", id="subtitle"),
            Static("\n".join(lines) if lines else "Directory is empty.", classes="section"),
            Static("Read-only preview for safety. File operations can be added after compatibility testing.", classes="muted")
        ], "files")

    async def show_developer(self):
        await self.set_page("DEVELOPER STATION", [
            Static("Your project workspace.", id="subtitle"),
            Static("Planned integrations\n\n• Git repository status and recent commits\n• GitHub issues and pull requests\n• Website availability and response checks\n• Development journal and release checklist", classes="section"),
            Static("GitHub access will use an optional token stored locally with care; no credentials are included in this build.", classes="muted")
        ], "developer")

    async def show_automotive(self):
        await self.set_page("AUTOMOTIVE HUB", [
            Static("Vehicle research utilities.", id="subtitle"),
            Static("Planned tools\n\n• NHTSA VIN decoding\n• Vehicle specification comparisons\n• Payment and lease calculators\n• Customer-friendly comparison notes", classes="section")
        ], "automotive")

    async def show_creative(self):
        await self.set_page("CREATIVE STUDIO", [
            Static("A workspace for music and creative projects.", id="subtitle"),
            Static("Planned tools\n\n• KRECXX project tracker\n• BPM and key reference\n• Song idea notebook\n• Sample library index\n• Project backup checklist", classes="section")
        ], "creative")

    async def show_system(self):
        p, t, n = db.counts()
        await self.set_page("SYSTEM SETTINGS  /  STATUS", [
            Static("Core system information.", id="subtitle"),
            Static(f"POCKET OS       0.2.0 GUI\nPython          {sys.version.split()[0]}\nPlatform        {platform.platform()}\nDatabase        {db.DB_PATH}\nActive projects {p}\nOpen tasks      {t}\nSaved notes     {n}\n\nStorage         Local-first\nNetwork         Not required for core functions\nAI              Disabled until configured", classes="section"),
            Button("BACK TO DESKTOP", id="back-home")
        ], "system")

def main():
    db.initialize()
    PocketOS().run()
