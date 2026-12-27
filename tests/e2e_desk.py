"""Browser steps for the desktop: themes, workspaces, launcher, dock, notices, shortcuts, icons, setup, dashboard."""
import base64
import struct
import zlib

from e2e_lib import *  # noqa: F403

DEFAULT = {"theme": "dark", "wall": "contour", "wallImage": None, "accent": "cyan", "textSize": 100, "pinned": ["files", "terminal", "code", "docs", "projects"], "dockHide": False, "dockSize": "medium",
           "workspaces": 3, "desk": None, "keys": None, "defaults": None, "dnd": False, "dashboard": None, "dashStart": False}


def put(**kw):
    g.evaluate("p => { pocket.setSettings(p); }", kw)


def js(code, arg=None):
    return g.evaluate(code, arg)


def server_has(key, value):
    wait(lambda: api("GET", "/api/settings").get(key) == value, what="%s saved in iSH" % key)


def reload():
    g.wait_for_timeout(700)      # settings and layout are saved shortly after a change
    g.reload()
    g.wait_for_selector("#os")
    g.wait_for_timeout(400)


def ws():
    return js("pocket.wm.ws")


def hold(sel):
    js("""s => { const e = document.querySelector(s), r = e.getBoundingClientRect(); e.dispatchEvent(new MouseEvent('contextmenu', { clientX: r.x + 12, clientY: r.y + 12, bubbles: true, cancelable: true })); }""", sel)
    g.wait_for_selector(".menu")


def drag(a, b):
    """Drag from the middle of box a to the middle of box b with the mouse (the same pointer code serves touch)."""
    p, q = a.bounding_box(), b.bounding_box()
    g.mouse.move(p["x"] + p["width"] / 2, p["y"] + p["height"] / 2)
    g.mouse.down()
    g.mouse.move(q["x"] + q["width"] / 2, q["y"] + q["height"] / 2, steps=8)
    g.mouse.up()


# Text contrast as drawn: every visible piece of text against the backgrounds stacked behind it.
AUDIT = r"""() => {
  const cv = document.createElement('canvas'); cv.width = cv.height = 1; const x = cv.getContext('2d', { willReadFrequently: true });
  const px = c => { x.clearRect(0, 0, 1, 1); x.fillStyle = '#000'; x.fillStyle = c; x.fillRect(0, 0, 1, 1); const d = x.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const lum = c => { const v = c.slice(0, 3).map(n => (n /= 255) <= .03928 ? n / 12.92 : ((n + .055) / 1.055) ** 2.4); return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; };
  const over = (a, b) => [0, 1, 2].map(i => a[i] * a[3] + b[i] * (1 - a[3])).concat(1);
  const bad = [], seen = new Set();
  for (const root of document.querySelectorAll('#os, #launcher, #overview, #panel, #wizard, dialog[open], .menu, .toast')) {
    const t = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while (t.nextNode()) {
      const n = t.currentNode, e = n.parentElement; if (!n.data.trim() || e.closest('.xt, .cm-editor, iframe, :disabled, .editing .dw-body, .di')) continue;
      const r = document.createRange(); r.selectNodeContents(n); const b = r.getBoundingClientRect(); if (!b.width || b.top < 0 || b.left < 0 || b.bottom > innerHeight || b.right > innerWidth) continue;
      const top = document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2); if (!top || !(e.contains(top) || top.contains(e))) continue;
      const s = getComputedStyle(e); if (s.visibility !== 'visible') continue;
      const stack = []; let p = e; while (p) { const c = px(getComputedStyle(p).backgroundColor); if (c[3] > 0) stack.push(c); if (c[3] >= .999) break; p = p.parentElement; }
      let bg = px(getComputedStyle(document.documentElement).getPropertyValue('--bg0')); for (const c of stack.reverse()) bg = over(c, bg);
      const f = over(px(s.color), bg), A = lum(f), B = lum(bg), k = (Math.max(A, B) + .05) / (Math.min(A, B) + .05), big = parseFloat(s.fontSize) >= 24 || (parseFloat(s.fontSize) >= 18.66 && +s.fontWeight >= 700);
      const id = e.className + s.color + n.data.trim().slice(0, 18); if (k < (big ? 3 : 4.5) && !seen.has(id)) { seen.add(id); bad.push([n.data.trim().slice(0, 30), +k.toFixed(2), e.className]); }
    }
  }
  return bad; }"""
OVER = """() => { const R = document.querySelector('#wizard .wz-card, #launcher, #overview, #panel') || document.body, bad = []; for (const e of R.querySelectorAll('button,input,select,h2,h3,p')) { const r = e.getBoundingClientRect(); if (r.width && (r.right > innerWidth + 1 || r.left < -1)) bad.push(e.className + ':' + e.textContent.slice(0, 20)); } return bad; }"""


def shot(name):
    if SHOTS:
        g.wait_for_timeout(250)
        g.screenshot(path="%s/%s-desk-%s.png" % (SHOTS, MODE, name))


@step("themes: light, dark, match iPhone, and no flash after a reload")
def _():
    bg = "getComputedStyle(document.querySelector('.win.on')).backgroundColor"
    app("settings", {"tab": "look"})
    dark = js(bg)
    click(".win.on .seg button:text-is('Light')")
    wait(lambda: js("document.documentElement.dataset.theme") == "light", what="light")
    assert js(bg) != dark and js("document.querySelector('meta[name=theme-color]').content") == "#f3f6fa"
    server_has("theme", "light")
    g.reload()
    assert js("document.documentElement.dataset.theme") == "light"      # before the settings arrive
    g.wait_for_selector("#os")
    click(".win.on .seg button:text-is('Match iPhone')")
    for scheme in ("light", "dark"):
        g.emulate_media(color_scheme=scheme)
        wait(lambda: js("document.documentElement.dataset.theme") == scheme, what="follows iOS " + scheme)
    g.emulate_media(color_scheme=None)
    put(theme="dark")


@step("text is readable in both themes on every desktop surface")
def _():
    api("POST", "/api/tasks/save", {"title": "Contrast " + run, "due": "2020-01-01"})
    out = []
    app("settings", {"tab": "look"})
    g.wait_for_selector(".win.on h2")
    js("() => { document.querySelector('.win.on h2').style.color = 'color-mix(in srgb, var(--dim) 60%, var(--bg1))'; }")
    assert js(AUDIT), "the check itself must notice weak text"
    closeall()
    for th in ("dark", "light"):
        for accent in ("cyan", "blue", "mint", "amber", "violet"):
            put(theme=th, accent=accent)
            app("settings", {"tab": "look"})
            g.wait_for_timeout(250)
            out += [(th, accent, "look", b) for b in js(AUDIT)]
        put(accent="cyan")
        for t in ("desk", "keys", "notif", "edit", "defaults", "sys", "caps", "sec", "about"):
            app("settings", {"tab": t})
            g.wait_for_timeout(500)
            out += [(th, t, b) for b in js(AUDIT)]
        for a in ("dashboard", "files", "docs", "utils", "servers", "appmgr"):
            app(a)
            g.wait_for_timeout(700)
            out += [(th, a, b) for b in js(AUDIT)]
        js("() => pocket.wins.find(w => w.app === 'files').focus()")
        for key, name, sel in (("KeyE", "overview", "#overview"), ("Space", "launcher", "#launcher"), ("KeyP", "panel", "#panel")):
            g.keyboard.press("Control+Alt+" + key)
            g.wait_for_selector(sel)
            g.wait_for_timeout(350)
            out += [(th, name, b) for b in js(AUDIT)]
            over = js(OVER)
            assert not over, (name, over)
            shot("%s-%s" % (th, name))
            g.keyboard.press("Escape")
            g.wait_for_selector(sel, state="detached")
        closeall()
    put(theme="dark")
    errors.clear()       # apk is missing on this computer
    assert not out, out[:8]


@step("wallpapers draw quickly, a picture can be used, a missing one is reported")
def _():
    w, ht = 640, 480
    raw = b"".join(b"\0" + b"\xff\xf0\xd0" * w for _ in range(ht))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, ht, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    js("""async ([d, b]) => { const u = Uint8Array.from(atob(b), c => c.charCodeAt(0)); await fetch('/api/fs/upload?folder=' + encodeURIComponent(d) + '&name=wall.png', { method: 'PUT', headers: { 'X-Pocket': localStorage.getItem('pos.key') }, body: u }); }""", [W, base64.b64encode(png).decode()])
    pixel = "(() => { const c = document.getElementById('wall'), d = c.getContext('2d').getImageData(c.width - 5, c.height / 2, 1, 1).data; return d[0] + d[1] + d[2]; })()"
    looks = set()
    for k in ("contour", "ridges", "stars", "grid", "plain"):
        for th in ("dark", "light"):
            put(wall=k, theme=th)
            assert float(js("document.getElementById('wall').dataset.ms")) < 60
            looks.add(js("document.getElementById('wall').toDataURL().length"))
    assert len(looks) == 10, looks
    put(theme="dark", wall="contour")
    before = js(pixel)
    app("settings", {"tab": "look"})
    click(".win.on .wall:has-text('Your image')")
    g.wait_for_selector("dialog[open] .pick")
    click("dialog[open] .pick button:text-is('%s')" % run)
    click("dialog[open] .pick button:text-is('wall.png')")
    wait(lambda: js(pixel) > before + 150, what="picture on the desktop")
    assert js(pixel) < 600                                             # dimmed, so labels stay readable
    server_has("wallImage", W + "/wall.png")
    put(wallImage=W + "/gone.png")
    g.wait_for_selector(".toast:has-text('could not be loaded')")
    errors.clear()       # the missing picture
    put(wall="contour", wallImage=None)


@step("workspaces: switch by keys and swipe, move a window, survive a reload")
def _():
    app("files", {"path": W, "fresh": True})
    app("tasks")
    g.wait_for_timeout(300)
    g.keyboard.press("Control+Alt+ArrowDown")
    assert ws() == 1 and js("pocket.wins.every(w => w.el.hidden)")
    app("utils")
    g.keyboard.press("Control+Alt+ArrowUp")
    assert ws() == 0 and js("pocket.wm.focused.app") == "tasks"
    hold(".win.on .tb")
    menu("Move to workspace")
    menu("Workspace 3")
    assert js("pocket.wins.find(w => w.app === 'tasks').ws") == 2 and js("pocket.wm.focused.app") == "files"
    reload()
    assert ws() == 0 and js("pocket.wins.map(w => w.app + w.ws).sort().join()") == "files0,tasks2,utils1"
    assert not js("document.querySelector('.app-tasks').children.length")   # loads when it is first seen
    click("#dock .dk[title=Planner]") if js("!!document.querySelector('#dock .dk[title=Planner]')") else app("tasks")
    assert ws() == 2
    g.wait_for_selector(".win.on input")
    assert js("document.querySelector('.app-tasks').children.length")
    click(".win.on [aria-label='Restore size']") if js("pocket.wm.focused.state === 'max'") else None
    bb = g.query_selector("#menubar").bounding_box()
    y = bb["y"] + bb["height"] / 2
    g.mouse.move(bb["width"] * .5, y)
    g.mouse.down()
    g.mouse.move(bb["width"] * .5 + 120, y, steps=5)
    g.mouse.up()
    assert ws() == 1
    app("settings", {"tab": "desk"})
    click(".win.on .seg button:text-is('Four')")
    wait(lambda: js("document.querySelectorAll('.mb-ws .pips i').length") == 4, what="four marks")
    js("() => { const w = pocket.wins.find(w => w.app === 'utils'); w.ws = 3; w.sync(); }")
    put(workspaces=3)
    assert js("pocket.wins.find(w => w.app === 'utils').ws") == 2
    js("() => { while (pocket.wm.ws) dispatchEvent(new KeyboardEvent('keydown', { code: 'ArrowUp', key: 'ArrowUp', ctrlKey: true, altKey: true })); }")


@step("overview: focus, move and close windows")
def _():
    app("files", {"path": W, "fresh": True})
    app("tasks")
    app("utils")
    g.wait_for_timeout(300)
    click(".win.on [aria-label='Restore size']") if js("pocket.wm.focused.state === 'max'") else None
    click(".mb-ws")
    g.wait_for_selector("#overview .ov-card")
    assert js("document.querySelectorAll('.ov-card').length") == 3
    small = js("[...document.querySelectorAll('#overview button')].filter(b => b.getBoundingClientRect().height < 44).map(b => b.textContent)")
    assert not small, small
    click(".ov-card:has-text('Planner') button:text-is('Move')")
    menu("Workspace 2")
    wait(lambda: "Workspace 2" in g.inner_text(".ov-body"), what="second group")
    click(".ov-card:has-text('Utilities') button:text-is('Close')")
    wait(lambda: js("document.querySelectorAll('.ov-card').length") == 2, what="closed")
    click(".ov-card:has-text('Planner') .ov-main")
    assert ws() == 1 and js("pocket.wm.focused.app") == "tasks" and not g.query_selector("#overview")
    g.keyboard.press("Control+Alt+KeyE")
    g.keyboard.press("1")
    assert ws() == 0 and not g.query_selector("#overview")


@step("snapping: halves everywhere, quarters where there is room")
def _():
    app("tasks")
    box = "(() => { const r = pocket.wm.focused.el.getBoundingClientRect(), d = document.getElementById('desk').getBoundingClientRect(); return [(r.left - d.left) / d.width, (r.top - d.top) / d.height, r.width / d.width, r.height / d.height].map(n => +n.toFixed(2)); })()"
    g.keyboard.press("Control+Alt+KeyK")
    want = {"desk": [.5, .5, .5, .5], "portrait": [0, .5, 1, .5], "landscape": [.5, 0, .5, 1]}[MODE]
    assert all(abs(a - b_) < .02 for a, b_ in zip(js(box), want)), js(box)
    hold(".win.on .tb")
    assert ("Top left quarter" in g.inner_text(".menu")) == (MODE == "desk")
    menu("Floating")
    if not touch:
        bb, d = g.query_selector(".win.on .tb-title").bounding_box(), g.query_selector("#desk").bounding_box()
        g.mouse.move(bb["x"] + 60, bb["y"] + 8)
        g.mouse.down()
        g.mouse.move(d["x"] + d["width"] - 4, d["y"] + 40, steps=6)
        assert g.get_attribute(".snap", "data-z") == "tr"
        g.mouse.up()
        assert js("pocket.wm.focused.state") == "tr"


@step("dock: reorder by drag and by button, size, touch targets")
def _():
    app("settings", {"tab": "desk"})
    g.wait_for_selector(".win.on .sorts")
    rows = g.query_selector_all(".win.on .sorts .grip")
    drag(rows[0], rows[2])
    wait(lambda: js("pocket.settings.pinned.join()") == "terminal,code,files,docs,projects", what="dragged order")
    click(".win.on [aria-label='Move Files earlier']")
    wait(lambda: js("pocket.settings.pinned.join()") == "terminal,files,code,docs,projects", what="button order")
    server_has("pinned", ["terminal", "files", "code", "docs", "projects"])
    assert js("[...document.querySelectorAll('#dock .dk')].slice(1, 3).map(b => b.title).join()") == "Terminal,Files"
    for size in ("small", "medium", "large"):
        put(dockSize=size)
        r = js("(() => { const r = document.querySelectorAll('#dock .dk')[1].getBoundingClientRect(); return [r.width, r.height]; })()")
        assert not touch or min(r) >= 44, (size, r)
    if touch:
        r = js("[...document.querySelectorAll('.win.on .tb-btns .ibtn')].map(b => { const r = b.getBoundingClientRect(); return Math.min(r.width, r.height); })")
        assert min(r) >= 44, r
    put(dockSize="medium")


@step("dock auto-hide: hidden behind a handle, back on the bare desktop")
def _():
    put(dockHide=True)
    vis = "getComputedStyle(document.getElementById('dock')).visibility"
    assert js(vis) == "visible"
    app("tasks")
    wait(lambda: js(vis) == "hidden", what="hidden")
    click("#dockpull")
    wait(lambda: js(vis) == "visible", what="shown")
    g.wait_for_timeout(250)
    click("#dock .dk[title=Files]")
    wait(lambda: js("pocket.wm.focused.app") == "files", what="opened from the dock")
    put(dockHide=False)


@step("launcher: groups, recent apps and one search over everything")
def _():
    api("POST", "/api/projects/create", {"name": "Zebra " + run, "template": "python"})
    api("POST", "/api/fs/write", {"path": W + "/quagga-plan.md", "text": "# x\n", "create": True})
    api("POST", "/api/fs/write", {"path": W + "/term.py", "text": "x\n", "create": True})      # a file must not push the app from the first place
    app("tasks")
    app("files", {"path": W, "fresh": True})
    reload()
    g.wait_for_timeout(500)

    def find(q):
        g.keyboard.press("Control+Alt+Space")
        g.wait_for_selector("#launcher input")
        g.keyboard.type(q)
        g.wait_for_timeout(700)
        return js("[...document.querySelectorAll('.ln-row')].map(r => r.innerText.replace(/\\s+/g, ' ').trim())")
    g.keyboard.press("Control+Alt+Space")
    heads = js("[...document.querySelectorAll('.ln-group h3')].map(x => x.textContent)")
    assert heads[:4] == ["Recent", "Everyday", "Development", "Security"], heads
    assert js("[...document.querySelector('.ln-group').querySelectorAll('.ln-app')].slice(0, 2).map(b => b.title).join()") == "Files,Planner"
    g.keyboard.press("Escape")
    for q, first in (("term", "Terminal App"), ("zebra", "Zebra %s Project" % run), ("quagga", "quagga-plan File in " + run), ("wallpaper", "Appearance Settings"), ("close all", "Close all windows Action"), ("settings", "Settings App")):
        got = find(q)
        for _ in range(20):       # file search answers later on a slow machine
            if got and got[0] == first:
                break
            g.wait_for_timeout(200)
            got = js("[...document.querySelectorAll('.ln-row')].map(r => r.innerText.replace(/\\s+/g, ' ').trim())")
        assert got and got[0] == first, (q, got[:4])
        g.keyboard.press("Escape")
    find("quagga")
    g.keyboard.press("Enter")
    wait(lambda: js("pocket.wm.focused && pocket.wm.focused.app") == "docs", what="document opened")
    g.keyboard.press("Control+Alt+Space")
    g.wait_for_timeout(300)
    g.keyboard.press("ArrowDown")
    a = js("document.activeElement.title")
    g.keyboard.press("ArrowDown")
    b_ = js("[document.activeElement.title, document.activeElement.className, document.activeElement.tagName]")
    assert a and b_[0] != a and b_[1] == "ln-app", (a, b_)
    g.keyboard.press("Escape")


@step("notices: badge, day groups, kept after a reload, do not disturb")
def _():
    js("async () => { const u = await import(document.querySelector('script[type=module]').src.replace('main.js', 'ui.js')); window.T = u; u.dropNotice(); u.markSeen(); }")
    js("() => { T.toast('Backup is overdue ' + 1, 'warn'); T.toast('Copied'); T.notices.push({ text: 'From last year', kind: '', at: 1700000000 }); T.toast('Second thing', '', { keep: true }); }")
    assert g.inner_text(".mb-badge") == "2"
    reload()
    assert g.inner_text(".mb-badge") == "2"
    click(".mb-clock")
    g.wait_for_selector("#panel .cp-n")
    heads = js("[...document.querySelectorAll('#panel h4')].map(x => x.textContent)")
    assert heads[0] == "Today" and "November" in heads[1], heads
    click("#panel [data-k='Do not disturb']")
    g.keyboard.press("Escape")
    assert not g.is_visible(".mb-badge")
    js("async () => { const u = await import(document.querySelector('script[type=module]').src.replace('main.js', 'ui.js')); window.T = u; document.getElementById('toasts')?.remove(); u.toast('Quiet please', 'good'); }")
    assert not g.query_selector(".toast") and g.inner_text(".mb-badge") == "1"
    js("() => T.toast('It broke', 'bad')")
    assert g.inner_text(".toast") == "It broke"
    js("() => { for (let i = 0; i < 80; i++) T.toast('n' + i, 'good'); }")
    assert js("JSON.parse(localStorage.getItem('pos.notices')).length") == 60
    put(dnd=False)
    js("() => { T.dropNotice(); }")


@step("control panel: theme, text size, touch keys and dock hide work")
def _():
    click(".mb-clock")
    click("#panel .seg button:text-is('Light')")
    assert js("document.documentElement.dataset.theme") == "light"
    a = js("parseFloat(getComputedStyle(document.querySelector('#panel .btn')).fontSize)")
    click("#panel [aria-label='Larger text']")
    assert js("parseFloat(getComputedStyle(document.querySelector('#panel .btn')).fontSize)") > a
    click("#panel [data-k='Touch keys']")
    assert js("pocket.settings.keybar") == "on"
    click("#panel [data-k='Hide the dock']")
    assert js("pocket.settings.dockHide")
    put(theme="dark", textSize=100, keybar="auto", dockHide=False)
    g.keyboard.press("Escape")


@step("nothing overflows with the largest text")
def _():
    put(textSize=130)
    for t in ("look", "desk", "keys", "defaults", "notif"):
        app("settings", {"tab": t})
        g.wait_for_timeout(300)
        over = js("""() => { const w = document.querySelector('.win.on .page'), R = w.getBoundingClientRect(); return [...w.querySelectorAll('button,input,select,h2,p')].filter(e => { const r = e.getBoundingClientRect(); return r.width && r.right > R.right + 1; }).map(e => e.className + ':' + e.textContent.slice(0, 20)); }""")
        assert not over, (t, over)
        shot("big-" + t)
    put(textSize=100)


@step("shortcuts: rebind, conflicts, Safari warning, reset, and the list follows")
def _():
    app("settings", {"tab": "keys"})
    row = ".win.on .keylist .pitem[data-id=%s]"
    g.wait_for_selector(row % "terminal")

    def rebind(aid, keys):
        click(row % aid + " button:text-is('Change')")
        g.keyboard.press(keys)
    rebind("terminal", "Control+Alt+KeyY")
    server_has("keys", {"terminal": ["ctrl+alt+KeyY"]})
    rebind("overview", "Control+Alt+KeyY")
    g.wait_for_selector("dialog[open] >> text=New terminal")
    dlg(None, "Cancel")
    assert js("Object.keys(pocket.settings.keys).join()") == "terminal"
    rebind("overview", "Meta+KeyT")
    g.wait_for_selector("dialog[open] >> text=Safari or iOS keeps")
    dlg(None, "Cancel")
    rebind("overview", "KeyQ")
    wait(lambda: "at least one" in g.inner_text(".win.on [role=status]"), what="plain letter refused")
    g.keyboard.press("Escape")
    rebind("overview", "Control+Alt+KeyY")
    dlg(None, "Use it here")
    wait(lambda: js("JSON.stringify(pocket.settings.keys)") == '{"terminal":[],"overview":["ctrl+alt+KeyY"]}', what="taken over")
    click(".win.on .btn:text-is('Show all shortcuts')")
    g.wait_for_selector("dialog[open] table")
    line = js("[...document.querySelectorAll('dialog[open] tr')].map(r => r.innerText.trim().replace(/\\s+/g, ' ')).filter(t => /all windows|New terminal/.test(t))")
    assert "Y" in "".join(line) and any(t.startswith("None") for t in line), line
    dlg(None, "Done")
    g.keyboard.press("Control+Alt+KeyY")
    g.wait_for_selector("#overview")
    g.keyboard.press("Escape")
    n = js("pocket.wins.length")
    g.keyboard.press("Control+Alt+KeyT")
    assert js("pocket.wins.length") == n, js("pocket.wins.map(w => w.app)")
    click(".win.on .btn:text-is('Reset all shortcuts')")
    dlg(None, "Reset")
    wait(lambda: not js("pocket.settings.keys") and not g.query_selector("dialog[open]"), what="reset")
    g.keyboard.press("Control+Alt+KeyT")
    assert js("pocket.wins.length") == n + 1, (n, js("pocket.wins.map(w => w.app)"))


@step("desktop icons: add, open, arrange, remove, undo, reset")
def _():
    api("POST", "/api/fs/write", {"path": W + "/pin.md", "text": "pinned\n", "force": True})
    ids = "[...document.querySelectorAll('#icons .di')].map(b => b.dataset.id)"
    start = js(ids)
    assert start[0] == "home" and start[-1] == "trash", start
    assert js("p => pocket.addDesktopShortcut({ kind: 'file', target: p })", W + "/pin.md") is True
    assert js("p => pocket.addDesktopShortcut({ kind: 'file', target: p })", W + "/pin.md") is False
    js("() => { pocket.addDesktopShortcut({ kind: 'app', target: 'utils' }); }")
    assert js(ids)[-3:] == ["file:%s/pin.md" % W, "app:utils", "trash"]
    reload()
    sel = "#icons .di[data-id='app:utils']"
    click(sel) if touch else g.dblclick(sel)
    wait(lambda: js("pocket.wm.focused && pocket.wm.focused.app") == "utils", what="opened from the desktop")
    closeall()
    hold(sel)
    menu("Arrange icons")
    drag(g.query_selector(sel), g.query_selector("#icons .di[data-id=home]"))
    assert js(ids)[0] == "app:utils", js(ids)
    click("#arrange button")
    hold("#icons .di[data-id=home]")
    menu("Remove from desktop")
    assert "home" not in js(ids)
    click(".toast button:text-is('Undo')")
    assert "home" in js(ids)
    hold(sel)
    menu("Move later")
    assert js(ids)[1] == "app:utils"
    put(desk=None)
    assert js(ids) == start


@step("default apps: the choice is used when a file is opened")
def _():
    api("POST", "/api/fs/write", {"path": W + "/zz.txt", "text": "hello\n", "force": True})
    app("settings", {"tab": "defaults"})
    g.select_option(".win.on select[aria-label='App for .txt files']", "docs")
    server_has("defaults", {"txt": "docs"})
    app("files", {"path": W, "fresh": True})
    row = ".win.on [data-p$='/zz.txt']"
    g.wait_for_selector(row)
    click(row) if touch else g.dblclick(row)
    wait(lambda: js("pocket.wm.focused.app") == "docs", what="opens in Documents")
    wait(lambda: "hello" in g.inner_text(".win.on .cm-content"), what="its text")
    g.wait_for_timeout(300)
    put(defaults={"txt": "files"})
    js("p => { const w = pocket.wins.find(w => w.app === 'files'); w.focus(); }")
    click(row) if touch else g.dblclick(row)
    g.wait_for_selector("dialog[open] >> text=zz.txt")
    dlg(None, "Done")


@step("dashboard: edit, set up, reorder, note and tasks")
def _():
    api("POST", "/api/tasks/save", {"title": "Dash " + run, "due": "2019-01-01"})
    app("dashboard")
    g.wait_for_selector(".win.on .dw-row:has-text('Dash %s')" % run)
    kinds = "[...document.querySelectorAll('.win.on .dw')].map(e => e.dataset.kind)"
    assert js(kinds) == ["clock", "calendar", "tasks", "apps", "files", "projects", "system", "note"]
    js("document.querySelector('.win.on input[aria-label=\"Done: Dash %s\"]').click()" % run)
    wait(lambda: [t for t in api("GET", "/api/tasks")["items"] if t["title"] == "Dash " + run][0]["done"], what="finished in the database")
    g.fill(".win.on .dw textarea", "remember " + run)
    click(".win.on .page-h button:text-is('Edit')")
    click(".win.on [aria-label='Set up Clock']")
    menu("Remove")
    click(".win.on .page-h button:text-is('Add')")
    menu("Running servers")
    assert js(kinds) == ["calendar", "tasks", "apps", "files", "projects", "system", "note", "servers"]
    js("document.querySelector('.win.on .page').scrollTop = 0")
    click(".win.on [aria-label='Move Tasks earlier']")
    assert js(kinds)[:2] == ["tasks", "calendar"]
    click(".win.on [aria-label='Set up Calendar']")
    menu("Set up")
    click("dialog[open] .check")
    dlg(None, "Save")
    g.wait_for_timeout(300)
    if not touch:
        grips = g.query_selector_all(".win.on .dw .grip")
        drag(grips[0], grips[1])
        wait(lambda: js(kinds)[:2] == ["calendar", "tasks"], what="dragged")
    click(".win.on .page-h button:text-is('Done')")
    wait(lambda: run in str(api("GET", "/api/settings").get("dashboard")), what="layout saved in iSH")
    put(dashStart=True)
    g.wait_for_timeout(600)
    closeall()
    reload()
    wait(lambda: js("pocket.wins.map(w => w.app).join()") == "dashboard", what="opens at start")
    g.wait_for_selector(".win.on .dw textarea")
    assert g.input_value(".win.on .dw textarea") == "remember " + run
    assert next(x for x in js("pocket.settings.dashboard") if x["kind"] == "calendar")["o"]["monday"] is True
    put(dashStart=False, dashboard=None)


@step("setup: skipped for tests, five steps when asked for")
def _():
    assert not g.query_selector("#wizard") and not js("pocket.settings.setupDone")
    js("() => { pocket.wizard(); }")
    g.wait_for_selector("#wizard")
    click("#wizard .seg button:text-is('Light')")
    assert js("document.documentElement.dataset.theme") == "light" and js("pocket.settings.codeTheme") == "paper"
    for i in range(5):
        g.wait_for_selector("#wizard .pips i:nth-child(%d).on" % (i + 1))
        g.wait_for_selector("#wizard .loading", state="detached")
        assert not js(OVER) and not js(AUDIT), (i, js(OVER), js(AUDIT))
        shot("setup-%d" % (i + 1))
        if i == 1:
            click("#wizard .wz-app:has-text('Notes')")
            assert "notes" in js("pocket.settings.pinned")
        click("#wizard .btn.primary")
    assert not g.query_selector("#wizard")
    server_has("setupDone", "1.1")
    errors.clear()       # apk is missing on this computer
    put(theme="dark", codeTheme="midnight", termTheme="midnight", setupDone=None)


@step("someone who already has files gets a notice, not setup")
def _():
    js("localStorage.setItem('pos.forceWizard', '1')")
    reload()
    g.wait_for_selector(".toast:has-text('now version 1.1')")
    assert not g.query_selector("#wizard")
    click(".toast button:text-is('What is new')")
    g.wait_for_selector("dialog[open] >> text=Workspaces")
    dlg(None, "Done")
    reload()
    assert not g.query_selector(".toast") and not g.query_selector("#wizard")
    js("localStorage.removeItem('pos.forceWizard')")


@step("put the desktop back the way it was")
def _():
    for k, v in DEFAULT.items():
        put(**{k: v})
    put(setupDone=None)
    server_has("theme", "dark")
