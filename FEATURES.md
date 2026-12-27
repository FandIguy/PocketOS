# New in 1.1

1.0 had 12 apps. 1.1 has 25 built-in ones, and you can add more.

## Add your own apps

- **App Manager.** Install, update, go back a version, switch off or remove apps. Every permission is shown first and can be taken back.
- **Catalog.** Three examples come with it: Focus Timer, Table Viewer (edits CSV files) and Project Stats.
- **App SDK.** An app is a folder with a manifest and a web page. "Make your own" creates a working one to edit in Code Studio.

## Development

- **Code Studio:** search and replace across a project with a preview and undo, completion from the words in your files, snippets, an outline, a terminal panel, run settings, and Python environments per project.
- **Compare:** two files side by side, or in one column on a phone. Copy changes across.
- **Git:** resolve conflicts, stash, discard with a copy in the trash, change the last commit, file history, and who wrote each line.
- **Connections:** save SSH hosts, such as a Raspberry Pi, and open them in a terminal or copy files.
- **Utilities:** a JSON tree you can edit, and saved HTTP requests with the secrets left out.
- **Templates:** Flask, scripting, game and security-learning projects, besides the earlier ones.

## Security

- **Security Lab:** 18 tools for your own systems and for learning, among them DNS, domain registration, certificates, security headers, a suspicious-link check, file inspector, log analyser and a system check. Nothing goes out until you press a button.
- **Investigations:** cases with a timeline, evidence copies with SHA-256, notes that can be corrected but not silently changed, and reports as Markdown, HTML or ZIP.
- **Learning Lab:** 19 lessons with real terminal exercises, log challenges that change each time, and safe simulations.

## Everyday

- **Notes:** a linked library in ordinary Markdown files, with tags, links between notes, search, daily notes and quick capture. Renaming a note updates the links to it.
- **Planner:** type "Call Sam tomorrow 3pm !high #home". Repeats, steps, calendar, today's plan, reminders while the desktop is open.
- **Documents:** earlier versions with compare and restore, outline, tables, pictures, and export.
- **Dashboard:** panels for tasks, notes, projects, servers and the system, in the order you like.

## Creative

- **Media Library:** pictures, sound and video from your folders, albums, favourites, crop and rotate. Shows whether a photo contains a location. The original goes to the trash when you replace it.
- **Music Workspace:** projects with tracks, BPM, key, notes and lyrics; tap tempo, keys and scales, tunings, chord sketch, metronome, and level-matched comparison of two bounces.
- **Game Workspace:** for Godot projects: missing and unused assets, licences, characters, world notes, feature board, branching dialogue you can play through, and project settings edited without disturbing the rest of the file. Godot itself can't run in iSH.

## System

- **Files:** search by kind, size and date, open archives, batch rename, find duplicates, see what takes up space.
- **System Monitor:** memory, storage, processes, health checks and safe clean-up. It shows "not available" where iSH gives no number.
- **Packages:** says which Alpine packages run well in iSH and which can't.
- **Backups:** one ZIP of everything, checked after writing. Restore shows what would change first. Also `pos backup`, and automatic backups if you want them.

## The desktop

- Light and dark themes, five accent colours, five drawn wallpapers or your own picture, text and dock size.
- Three or four workspaces with an overview of all windows, and windows that snap to halves and quarters.
- A launcher that searches apps, files, notes, projects, settings and actions.
- A notification list, do not disturb, shortcuts you can change, desktop icons, and a short first-run setup.
- `pos autostart on` starts POCKET OS when you open iSH.

## Fixed along the way

- **iSH could crash completely** when a program outlived the terminal that started it, for example `sleep 60 &` and then `exit`. 1.0.1 had this too.
- Text typed while iSH was away now saves by itself when it is back.
