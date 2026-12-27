# Working on POCKET OS

## Hard limits

- Python 3.8+ standard library only. JavaScript is plain ES modules for Safari 16: no build step, no new libraries, no CDN.
- Runs inside iSH, a slow x86 emulator (roughly 20 to 100 times slower than a computer). Import heavy modules inside functions. Bound every walk by time and count, and say when a result is partial. No polling faster than 3 seconds, and only while the window is visible and `link.state === 'online'`.
- iSH has no inotify, no `/proc/net/*`, few `/proc/<pid>` files, no raw sockets, no real kernel modules. Check for things; never assume them.
- Never read and write a pseudo-terminal from two threads (see `term.py`). Interactive or long commands go to the Terminal app: `openApp('terminal', { cwd, run, title })`. Quote arguments with `shq()`.
- Never collect (`wait`, `poll`) the leader of a terminal session while other processes are in it: iSH crashes. `term.py` is the only place that starts terminals.
- No open-ended repeats at the start or end of a regular expression that sees user text. Python holds its lock while matching, so one slow pattern stops everything.
- Never claim something worked unless the tool confirmed it. Say plainly when iSH cannot provide something.

## Backend

- A route: `@route("GET" | "POST", "/api/area/name")` on `def fn(req)`. `req.q(name, default)` reads the query, `req.arg(name, type, default, required)` the JSON body. Return a dict (or `Stream`). Raise `ApiError(status, "code", "What happened and what to do.")`. Anything that changes state is POST. New modules are listed in `MODULES` in `__main__.py`.
- Paths from the browser always go through `fs.resolve()` (follow links) or `fs.target()` (create, rename, delete). Deleting means the trash (`fs.to_trash` logic). New files use exclusive create; changed files need the etag. Never overwrite silently.
- Subprocesses get a list, never a shell string, with `stdin=DEVNULL` and a timeout.
- Database: `with db.connect() as c:`. New tables via `@db.migration("area-1")`, prefix `pos_`. Never alter the `projects`, `tasks` or `notes` tables: they belong to the older app and their columns vary (`db.columns(c, table)`).
- Content from files, networks and repositories is hostile.

## Desktop

- App modules are `web/js/apps/<file>.js` exporting `async function <file>(win, params)`. Registered in `web/js/registry.js`.
- `win`: `body`, `el`, `title(text)`, `close()`, and hooks you may set: `save()` returns params used to reopen after a reload, `receive(params)` when opened again, `onfocus()`, `beforeClose()` (async, false cancels), `dirty()`, `savekey(shift)` for ⌘S, `tab(±1)`, `cleanup.push(fn)`. Check `win.closed` after awaiting.
- Build DOM with `h(tag, attrs, ...kids)` and `fill(el, ...kids)` from `ui.js`. Never `innerHTML` with data; Markdown goes through `md.js` `render()`. Also there: `btn ibtn icon addIcons menu onContext dialog promptBox confirmBox field check select toast fail guard empty spinner size ago copyText shq debounce coarse`. Wrap event handlers in `guard()`.
- `get/post/upload/download/rawUrl` in `api.js`. `settings/setSettings/onSettings` in `store.js` are saved in iSH; `local` is only for throwaway state.
- `chooseFolder(title, start, { ok, name, files, run })` in `apps/files.js` picks a folder, a file (`files: true`) or a save location (`name`).
- Colours only from CSS variables: `--bg0..3 --line --line2 --text --dim --accent --accent-ink --ok --warn --bad`. There is a light theme, so never hard-code a colour or assume dark. For tints use `color-mix(in srgb, var(--accent) 20%, transparent)`.
- Existing classes to reuse: `.bar .split .side .nav-split .col .page .page-h .plist .pitem .tight .seg .foot .info .note .field .row .nowrap .grow .dim .warn .mono .val .tool .acts .act .tabs .tab .gap .pad`. Put `h('div', {class:'split nav-split'}, nav.side, div.page)` for apps with sections: it collapses to a top strip on phones.
- Design for 390 by 760 portrait first, then 844 by 370 landscape, then larger. The window gets class `narrow` below 600 px wide and `tiny` below 420. Touch targets at least 36 px. Nothing may overflow sideways (a test checks every button, input and heading). Everything works by touch, by keyboard and with a mouse.
- Writing: plain words, sentence case, no exclamation marks. Buttons say what happens. Errors say what happened and what to do. Empty screens say how to start. No all-caps labels, no middle dots or arrows as decoration.

## Tests

- Backend: `tests/t_<area>.py` with `unittest.TestCase` classes, helpers from `harness`. Run `SELFTEST_REPORT=/tmp/r.md python3 tests/run.py <area>`. These also run on the phone, so keep them fast and offline (use a local server where a network is needed).
- Browser: `tests/e2e_<area>.py` with `@step("what a person does")`, helpers from `e2e_lib`.
- Every security rule and every fixed bug gets a test that fails without the fix.
