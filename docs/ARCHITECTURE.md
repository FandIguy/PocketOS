# Architecture

```
Safari  http://localhost:8787                     iSH (Alpine Linux)
┌───────────────────────────┐   HTTP + JSON    ┌─────────────────────────────┐
│ web/js/wm.js    windows   │ ───────────────> │ pocketd/web.py   checks,    │
│ web/js/shell.js dock etc. │                  │                  routes     │
│ web/js/apps/*   apps      │   WebSocket      │ fs term git apps backup ... │
│                           │ <──────────────> │ db.py  migrations           │
└───────────────────────────┘   terminal       └──────┬──────────────────────┘
        ├─ iframe, no origin: installed apps          │ real files, shells,
        │ iframe                                      │
        └────────> http://127.0.0.1:PORT  <───────────┘ processes, git, apk
                   your project's own server
```

## Decisions

- **Why a local HTTP backend.** Safari cannot open iSH files, but both apps share the phone's loopback network. The alternatives were worse: iSH's Files integration has no shell, and a native app would need Xcode and signing.
- **Python standard library only.** iSH emulates an x86 processor, so pip builds and Node.js are slow. There is no build step: edit a file in `web/` and reload.
- **iSH is the source of truth.** Files, documents, projects and settings live there. `localStorage` holds only window layout, the pairing key and recovery copies of unsaved text.
- **Desktop on `localhost`, previews on `127.0.0.1`.** Same machine, different site, so the browser keeps the desktop's cookie and storage away from pages you preview.
- **Terminals belong to the backend.** Safari often discards background tabs. Output is buffered by byte position, so a reloaded page reattaches and receives exactly what it missed.
- **Interactive commands use a real Terminal window.** Pull, push, clone and package installs can ask questions, so they run where you can answer and stop them.

## iSH problems this works around

Found by running the iSH source code (commit 35bf43d, December 2026) on a computer. The App Store version may differ.

| iSH behaviour | Effect | What POCKET OS does |
| --- | --- | --- |
| Reading and writing a pseudo-terminal at once can deadlock (`fs/tty.c`: `tty_read` locks master then slave, echo in `tty_input` locks slave then master, with `pids_lock` held) | **All of iSH freezes** | One thread per terminal does both (`pocketd/term.py`). `tests/hammer.py` reproduces the problem with a naive design. |
| `packet_mode` is never initialised for a new pseudo-terminal | Random NUL bytes in output | Switches it off explicitly |
| No `clock_nanosleep` | `time.sleep()` fails on Python 3.11 and newer | `shim/sitecustomize.py`, active only when needed |
| A partial write to a terminal is reported as complete | Long pastes lose text | Checks free space first |
| iOS pauses background apps | The desktop stops answering | Reads `/dev/location` to stay awake; detects a pause, keeps unsaved text, reconnects |

| When the last process of a terminal session is collected after the shell that led it, `task_leave_session` (`kernel/group.c`) follows a null pointer | **All of iSH crashes.** `sleep 60 &` then `exit` is enough | The ended shell is not collected until nothing else is left in its session, plus ten seconds, because ended processes are missing from `/proc` (`_bury` in `pocketd/term.py`) |
| No `inotify`, no `/proc/net`, `threading.Timer` fires at once | No change events, no connection list, broken timeouts | Checks when a window is looked at; says what is missing; sleeps in a loop |

The deadlock, the crash and the packet mode are worth reporting to the iSH project.

## How the parts fit

**Backend.** `web.py` holds the server, the checks and the `@route` table. Each area is one module with its routes, tables and tests: `fs`, `archive`, `term`, `servers`, `projects`, `templates`, `git`, `dev`, `planner`, `notes`, `security`, `cases`, `learn`, `creative`, `remote`, `monitor`, `backup`, `apps`, `system`. Long work runs in small steps that the browser asks for, or as a job that can be stopped.

**Database.** One SQLite file, `~/.pocketos/pocketos.db`, shared with the older app. A module adds tables with `@db.migration("area-1")`. Before new steps run, the database is copied to `~/.pocketos/backups`. Each step is one transaction: a failure leaves the database as it was, and the next start tries again. New tables start with `pos_`, so 1.0.1 ignores them and can still use the file. The older tables `projects`, `tasks` and `notes` are never altered.

**Files first.** Notes, documents, music projects, game designs and evidence are ordinary files. The notes index is a cache that can be deleted. The database holds only what doesn't fit in a file.

**Desktop.** `registry.js` lists the built-in apps, whose code loads when first opened. `wm.js` manages windows and workspaces, `shell.js` the dock, icons and opening files, `look.js` themes. `docs/CONTRIBUTING.md` has the rules.

**Installed apps.** The page runs in a sandboxed frame with no origin, so it has no cookie, no storage and no way to call the backend. It talks to the desktop over a message port (`sdk/pocket.js` to `web/js/apphost.js`), which passes requests on. The backend checks each one again against the permissions you approved (`pocketd/apps.py`). See docs/SDK.md.

## Security

Assumption: you trust yourself and the programs you run in iSH, but not websites, previewed pages, other phone apps, or other devices on the network.

- Listens on 127.0.0.1 only. There is no setting to change that. Individual project servers can be opened to Wi-Fi, one at a time, with a warning.
- Pairing: a 6-digit PIN, single use, 10 minutes, with a 30-second wait after five wrong tries. The browser then holds an HttpOnly, SameSite=Strict cookie and a separate key. Reading needs the cookie; any change, and the terminal, needs both, because browsers share cookies between all ports on `localhost`.
- The `Host`, `Origin` and `Sec-Fetch-Site` headers are checked on every call.
- The Files, Code and Documents apps can reach your home folder, `/mnt`, and folders listed under `roots` in `config.json`. Paths are resolved first, so symlinks and `..` cannot escape. `~/.pocketos` is always off limits.
- **The Terminal is not restricted.** It is your shell, with everything iSH allows, and iSH runs as root inside its own sandbox. It has no access to iOS itself.
- Deleting moves to the trash. Permanent deletion needs a separate confirmation. Saves are atomic and refuse to replace a file that changed on disk.
- Markdown is sanitised, and downloaded files never run in the desktop's origin.
- Git ignores commands that a repository's own config tries to run. Git hooks in a repository still run when you commit, as usual.

What was attacked, found and fixed: SECURITY_AUDIT.md.

Known limits: a server that you open yourself at `http://localhost:PORT` receives the desktop's cookie, which is enough to read files but not to change them or open a terminal. Use `127.0.0.1` for your own servers, as Preview does. Traffic on the loopback network is not encrypted, and a program running in iSH can read anything you can.
