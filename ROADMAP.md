# Roadmap

## Next

1. Work through IPHONE_CHECKLIST.md and fix what it shows. Touch scrolling, the on-screen keyboard and sound are the likeliest.
2. Report three bugs to the iSH project: the terminal deadlock, the crash when a session's last process ends, and the uninitialised packet mode. Other programs can still trigger them.
3. Test Packages, Git remotes and Connections against real servers.

## Later

- Move notes and planner items in from Apple apps through Shortcuts
- Encrypted backups
- Formatting for Python and JavaScript, if a small enough formatter exists
- A read-only SQLite browser as an installable app
- Signed apps, if people start sharing them
- More languages

## Not planned

- Access from other devices. It would expose a root shell.
- code-server, Docker and systemd. iSH can't run them usefully. See docs/CODE_SERVER.md for code-server on a Raspberry Pi instead.
- Tools that attack other people's systems.
