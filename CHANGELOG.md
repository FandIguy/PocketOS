# Changelog

## 1.1.0, 27 December 2026

**Added.** App platform with SDK, catalog and App Manager. New apps: Notes, Planner, Dashboard, Compare, Connections, Security Lab, Investigations, Learning Lab, Media Library, Music Workspace, Game Workspace, System Monitor, Backups. Large additions to Code Studio, Git, Documents, Files, Packages, Projects, Utilities and the desktop. The full list is in FEATURES.md. New commands: `pos app`, `pos backup`, `pos autostart`, `pos status --json`, `pos version`, `pos selftest AREA`.

**Changed.**
- The Tasks app became Planner. It uses the same table, so your tasks are there.
- The database changes itself in named steps. Each step happens completely or not at all, after a copy of the database is made.
- `pos stop` also ends jobs left behind by terminals you had closed.
- Saving HTTP requests leaves out bodies and headers with password-like names.

**Fixed.**
- iSH crashed as a whole when the last program of a terminal ended after its shell. The shell is now kept until everything it started has gone. Affects 1.0.0 and 1.0.1.
- Documents and Code Studio's autosave did not resume after iSH had been away.
- Formatting JSON changed key order, repeated names and some numbers.
- Discarding a file in Git could delete an untracked file that had taken its folder's place.
- Settings saved from two places at once could lose one of the changes.
- 29 findings from two independent reviews of the new code. See SECURITY_AUDIT.md.

**Kept.** Every 1.0 command, address, file location and app. The Python backend, with no packages to install. Listening on this iPhone only.

## 1.0.1, 26 December 2026

`pos start` waits until iOS really delivers a location before saying you can switch to Safari. New: `pos awake`.

## 1.0.0, 26 December 2026

First desktop in Safari: terminal, files, code, documents, projects, servers, preview, Git, tasks, utilities.

## 0.2.0

The original text interface. Still available as `pos tui`.
