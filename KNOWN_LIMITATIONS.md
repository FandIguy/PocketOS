# Known limitations

## Set by iOS and iSH

- iOS can close iSH when memory is short. Running programs are lost; files and drafts are not.
- iSH emulates an older processor, so heavy work is slow. Scans and searches run in small steps and say when they stopped early.
- No notifications while Safari or iSH is closed. Reminders appear only while the desktop is open.
- No Docker, no real Linux kernel, no raw network access. Ping is a TCP connection test, and iSH can't list network connections, so System Monitor says so.
- iPhone pointer support sends taps, so there is no hover or right-click. Touch and hold opens menus.
- Safari keeps ⌘T, ⌘W, ⌘N and ⌘L for itself.
- Godot, VS Code (code-server) and most large Node.js tools can't run usefully here. See docs/CODE_SERVER.md.

## In POCKET OS

- **Installed apps are not fully cut off from the network.** Ordinary requests to other servers are blocked, but browsers offer no dependable way to block WebRTC. Give files only to apps you trust.
- **Commands are not restricted.** An app needs your approval for each command, but the command then has full access to iSH.
- **`localhost` shares cookies between ports.** A server you open yourself at `http://localhost:PORT` receives the desktop's cookie. It could read files with it, but not change them or open a terminal. Use `127.0.0.1`, as Preview does.
- A job you leave running with `nohup` survives closing its terminal, but not `pos stop`.
- A program that opens terminals of its own, such as `tmux`, can still run into the iSH bugs described in docs/ARCHITECTURE.md.
- Formatting covers JSON. Other languages offer re-indenting of selected lines.
- Search in projects skips very large files and folders such as `node_modules`.
- Backups are not encrypted. They leave out pairing keys, but your documents are readable in them.
- Investigations is a careful notebook, not certified forensic software.
- The password estimate knows common words, names and places, not leaked password lists.
- Location in a photo: JPEG and PNG are checked. HEIC and some others say "could not be fully checked".
- The Game Workspace reads Godot's text files. In projects with binary scenes it reports no file as unused.
- The interface is in English only.
