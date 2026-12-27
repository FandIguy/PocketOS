# App SDK

An app is a folder with a `manifest.json` and a web page. There is no build step, no signing and nothing to compile.

## Five-minute start

1. In App Manager, open **Make your own**, type a name and press **Create it**. That makes `~/Apps/<name>/`. In a terminal, `pos app new "My app"` does the same.
2. Edit `index.html` in Code Studio.
3. Install it from App Manager, Catalog. Your own `~/Apps` folder is listed there.
4. After each change, press **Reinstall**. Raise `version` when you want it to count as an update.

To share an app, ZIP its folder. Others install the ZIP from App Manager, or with `pos app install app.zip`.

## The page

```html
<!doctype html>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<link rel="stylesheet" href="../_sdk/pocket.css">
<script src="../_sdk/pocket.js"></script>
<button id="b" class="primary">Count</button>
<script>
  pocket.ready(async launch => {
    let n = await pocket.storage.get('n') || 0;
    b.onclick = async () => { await pocket.storage.set('n', ++n); pocket.toast(`Pressed ${n} times`); };
  });
</script>
```

`pocket.css` is optional. It gives plain controls the desktop's look. Whether you use it or not, these CSS variables follow the user's theme: `--bg0` to `--bg3`, `--line`, `--line2`, `--text`, `--dim`, `--accent`, `--accent-ink`, `--ok`, `--warn`, `--bad`.

## manifest.json

```json
{
  "id": "com.example.reader",
  "name": "Reader",
  "version": "1.0.0",
  "sdk": 1,
  "description": "One sentence for the catalog.",
  "author": "You",
  "entry": "index.html",
  "icon": "icon.svg",
  "docs": "README.md",
  "permissions": ["documents.read", "notifications"],
  "folders": [{ "path": "~/Books", "mode": "read" }],
  "network": ["https://api.example.com"],
  "opens": ["epub"],
  "window": { "width": 700, "height": 520, "single": true },
  "settings": [{ "key": "size", "label": "Text size", "type": "number", "default": 16 }]
}
```

| Field | Notes |
| --- | --- |
| `id` | Required. Lower case, with dots. It identifies the app for ever; changing it makes a new app. |
| `name`, `version`, `sdk` | Required. The version is three numbers. `sdk` is 1. |
| `entry` | The page to open. Default `index.html`. |
| `icon` | An `.svg` or `.png` in the folder. |
| `docs` | A Markdown file shown in App Manager. |
| `permissions` | See below. |
| `folders` | Up to 10 folders inside home, `read` or `write`. Home itself and hidden folders are refused. |
| `network` | Up to 10 `https://` origins. Without this, `fetch`, sockets, images and scripts from other servers are blocked. The other server must also allow cross-origin requests. |
| `opens` | File extensions this app can open from Files. Shown at install as “Read and change .epub files that you open with it”. The built-in app stays the default until the user chooses yours. |
| `window` | Preferred size. `single: false` allows several windows. |
| `settings` | Shown in App Manager. Types: `text`, `number`, `boolean`, `choice` (with `options`). |
| `minPocketOS` | Refuse to install on an older version. |

## Permissions

| Permission | Allows |
| --- | --- |
| `documents.read` | Reading files in `~/Documents` |
| `documents.write` | The same, plus creating and changing them |
| `projects.read` | The project list, and reading files in those projects |
| `terminal` | Suggesting a command. The user sees it and approves each one |
| `notifications` | Notifications while POCKET OS is open |
| `clipboard.write` | Copying text |

Every app can use its own storage, show toasts, and use any file the user picks for it. Ask for as little as you can: `files.pick()` needs no permission at all.

The user approves the whole list on installation, and again if an update asks for more. They can take any of it back later, so handle errors with `code === 'denied'`.

## API

Every call returns a promise. Failures are `Error` objects with a `code`: `denied`, `cancelled`, `exists`, `changed`, `not_found`, `too_large`, `full`, `bad_value` and others.

**Start and events**

- `pocket.ready(fn)` runs `fn(launch)` once connected. `launch.path` is set when a file was opened with your app.
- `pocket.on(name, fn)` for `suspend` (hidden), `resume`, `closing` (you have 2 seconds to save), `open` (another file for a window that is already open), `config` (settings changed) and `theme`.
- `pocket.app` has `id`, `name`, `version` and `permissions`.

**Storage and settings**

- `pocket.storage.get(key)`, `.set(key, value)`, `.remove(key)`, `.keys()`. Values are JSON. 5 MB for each app. Kept across updates.
- `pocket.config.get()` returns the values of your manifest's settings.

**Files**

- `files.pick({ write })`, `files.pickFolder({ write })` let the user choose, and grant access to just that until POCKET OS restarts.
- `files.saveAs(name, text)` lets the user choose where to save a new file.
- `files.list(path)`, `files.read(path)`, `files.readBinary(path)` (up to 10 MB), `files.mkdir(path)`.
- `files.create(path, text)` makes a new file and fails with `exists` rather than replace one.
- `files.save(file, text)` saves over a file object returned by `read`. It fails with `changed` if the file changed on disk since. Keep the new `etag` it returns:

```js
const file = await pocket.files.read(path);
const r = await pocket.files.save(file, file.text + '\nmore');
file.etag = r.etag;
```

There is deliberately no way to force an overwrite.

**Desktop**

- `toast(text, kind)` with kind `good`, `warn` or `bad`. `notify(title, text)`. `confirm(title, text, label)` resolves to true or false.
- `window.title(text)`, `window.close()`, `window.open(launch)`.
- `openFile(path)` opens a file you can already read, in the built-in app for it. It never gives your app more access.
- `terminal.open(command, cwd)`. One line only. The user sees the command and the folder, and approves each one.
- `projects.list()`, `clipboard.write(text)`.
- `shortcuts.register('Mod+S', fn)`. `Mod` is ⌘ on Apple keyboards and Ctrl elsewhere. Works while your window has focus. ⌃⌥ combinations belong to the desktop.

## What the sandbox does

Your page runs in a frame with no origin of its own.

- No cookies, `localStorage` or IndexedDB. Use `pocket.storage`.
- No access to the desktop's page, other apps, or the POCKET OS backend. `fetch` reaches your own files and the origins in `network`, nothing else.
- **The network block is not complete.** Browsers have no dependable way to turn off WebRTC inside a frame, so an app written to do harm could still send out what it can read. The install dialog says this. Grant files only to apps you trust.
- No popups, no nested frames, no navigation: an app that leaves its own page is stopped.
- An app that opens more than three dialogs in 20 seconds makes the desktop offer to close it.
- Inline scripts, module scripts and WebAssembly files work. Libraries must be in your folder, because nothing loads from a CDN.

File and storage requests are checked twice: by the desktop, and by the backend against the permissions stored when the user approved them.

One limit to know: iSH has a single user, so this protects against apps, not against commands. Anything you run in the Terminal has full access.

## Errors

Uncaught errors and rejected promises are recorded and shown in App Manager under your app, last 50 kept. During development, Safari's Web Inspector also works from a Mac.

## Command line

```
pos app list
pos app install <id, folder or ZIP> [--yes]
pos app remove <id> [--keep-data]
pos app enable <id>        pos app disable <id>
pos app new "My app"
```

## Examples

In `catalog/`: **Focus Timer** (storage, settings, notifications, shortcuts), **Table Viewer** (picking, opening and saving files) and **Project Stats** (projects, suggesting a command).
