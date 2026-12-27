"""Browser steps for the core apps."""
import re
import time

from e2e_lib import *  # noqa: F403


@step("terminal runs real commands and keeps its folder")
def _():
    app("terminal", {"cwd": W})
    g.wait_for_selector(".win.on .xterm-rows")
    wait(lambda: re.search(r"[#$] ", term_text()), what="prompt")
    click(".win.on .xterm-screen")
    g.keyboard.type("mkdir inner && cd inner && echo $((6*7))-made > t.txt && pwd\n")
    wait(lambda: W + "/inner" in term_text().replace("\n", ""), what="pwd output")
    assert read(W + "/inner/t.txt") == "42-made\n"
    g.keyboard.type("ls nothing-here\n")
    wait(lambda: "No such file" in term_text(), what="error text")
    g.keyboard.press("ArrowUp")
    wait(lambda: term_text().count("ls nothing-here") >= 2, what="history")
    g.keyboard.press("Control+c")


@step("terminal survives a page reload")
def _():
    app("terminal", {"cwd": W})
    wait(lambda: re.search(r"[#$] ", term_text()), what="prompt")
    click(".win.on .xterm-screen")
    g.keyboard.type("export KEEP=still-here\n")
    time.sleep(1)
    n = len(api("GET", "/api/term/list")["items"])
    g.reload()
    g.wait_for_selector(".win.on .xterm-rows")
    wait(lambda: "KEEP" in term_text(), what="replayed output")
    time.sleep(.5)
    click(".win.on .xterm-screen")
    g.keyboard.type("echo $KEEP\n")
    wait(lambda: "still-here" in term_text().split("echo $KEEP")[-1], what="same shell")
    assert "not found" not in term_text(), term_text()
    assert len(api("GET", "/api/term/list")["items"]) == n


@step("stop a running program from the terminal menu")
def _():
    app("terminal", {"cwd": W, "run": "sleep 500"})
    wait(lambda: any(t["busy"] for t in api("GET", "/api/term/list")["items"]), what="sleep running")
    click(".win.on [aria-label='Terminal menu']")
    menu("Stop running program")
    wait(lambda: not any(t["busy"] for t in api("GET", "/api/term/list")["items"]), what="sleep stopped")


@step("files: create, rename, copy, trash, undo")
def _():
    app("files", {"path": W, "fresh": True})
    g.wait_for_selector(".win.on [data-p$='/inner']")
    click(".win.on [aria-label=New]")
    menu("New file")
    dlg("note.txt", "Create")
    row = ".win.on [data-p$='/%s']"
    g.wait_for_selector(row % "note.txt")

    def ctx(name):
        if touch:
            el = g.query_selector(row % name).bounding_box()
            g.evaluate("""([s]) => { const e = document.querySelector(s), r = e.getBoundingClientRect(); const t = new Touch({identifier:1,target:e,clientX:r.x+40,clientY:r.y+10}); e.dispatchEvent(new TouchEvent('touchstart',{touches:[t],changedTouches:[t],bubbles:true})); setTimeout(() => e.dispatchEvent(new TouchEvent('touchend',{touches:[],changedTouches:[t],bubbles:true,cancelable:true})), 560); }""", [row % name])
            time.sleep(.8)
            assert el
        else:
            g.click(row % name, button="right")
    ctx("note.txt")
    menu("Rename")
    dlg("renamed.txt", "Rename")
    g.wait_for_selector(row % "renamed.txt")
    assert read(W + "/renamed.txt") == ""
    ctx("renamed.txt")
    menu("Copy")
    click(".win.on .foot button:text-is('Paste')")
    g.wait_for_selector(row % "renamed copy.txt")
    ctx("renamed.txt")
    menu("Move to trash")
    dlg(None, "Move to trash")
    wait(lambda: not g.query_selector(row % "renamed.txt"), what="file gone")
    click(".toast button:text-is('Undo')")
    g.wait_for_selector(row % "renamed.txt")


@step("code studio: edit, save, conflict, second tab")
def _():
    api("POST", "/api/fs/write", {"path": W + "/main.py", "text": "print('v1')\n", "create": True})
    api("POST", "/api/fs/write", {"path": W + "/style.css", "text": "a { color: red }\n", "create": True})
    app("code", {"root": W, "path": W + "/main.py"})
    g.wait_for_selector(".win.on .cm-content")
    wait(lambda: "v1" in g.inner_text(".win.on .cm-content"), what="file text")
    click(".win.on .cm-content")
    g.keyboard.press("Control+End")
    g.keyboard.type("x = {'a': 1}")
    g.wait_for_selector(".win.on .dot.dirty")
    g.keyboard.press("Control+s")
    wait(lambda: "x = {'a': 1}" in (read(W + "/main.py") or ""), what="saved file")
    assert not g.query_selector(".win.on .dot.dirty")
    api("POST", "/api/fs/write", {"path": W + "/main.py", "text": "from elsewhere\n", "force": True})
    g.keyboard.type("#")
    g.keyboard.press("Control+s")
    g.wait_for_selector("dialog[open] >> text=changed on disk")
    errors.clear()   # the refused save is an expected 409
    dlg(None, "Load disk version")
    wait(lambda: "from elsewhere" in g.inner_text(".win.on .cm-content"), what="reloaded text")
    app("code", {"path": W + "/style.css"})
    wait(lambda: len(g.query_selector_all(".win.on .tab")) == 2, what="two tabs")


@step("code studio: unsaved text is recovered after a reload")
def _():
    app("code", {"root": W, "path": W + "/style.css"})
    wait(lambda: "red" in g.inner_text(".win.on .cm-content"), what="file text")
    click(".win.on .cm-content")
    g.keyboard.type("/* draft */")
    time.sleep(1.2)
    g.on("dialog", lambda d: d.accept())
    g.reload()
    g.wait_for_selector("dialog[open] >> text=Recover")
    dlg(None, "Recover")
    wait(lambda: "draft" in g.inner_text(".win.on .cm-content"), what="recovered text")
    g.keyboard.press("Control+s")
    wait(lambda: "draft" in read(W + "/style.css"), what="saved draft")


@step("code studio: a second reload does not lose the draft")
def _():
    app("code", {"root": W, "path": W + "/style.css"})
    wait(lambda: "red" in g.inner_text(".win.on .cm-content"), what="file text")
    click(".win.on .cm-content")
    g.keyboard.type("/* twice */")
    g.wait_for_timeout(1000)
    for _ in range(2):
        g.reload()
        g.wait_for_selector("dialog[open] >> text=Recover")
        g.wait_for_timeout(1300)
    dlg(None, "Recover")
    wait(lambda: "twice" in g.inner_text(".win.on .cm-content"), what="recovered text")
    g.keyboard.press("Control+s")
    wait(lambda: "twice" in read(W + "/style.css"), what="saved")


@step("closing a window twice leaves the others alone")
def _():
    app("files", {"path": W, "fresh": True})
    app("terminal", {"cwd": W})
    wait(lambda: re.search(r"[#$] ", term_text()), what="prompt")
    g.evaluate("() => { const w = pocket.wins.find(w => w.app === 'terminal'); return Promise.all([w.close(), w.close(), w.close()]); }")
    assert g.evaluate("pocket.wins.map(w => w.app).join()") == "files"


@step("documents: typing while another one loads is kept")
def _():
    for n in "ab":
        api("POST", "/api/fs/write", {"path": W + "/%s.md" % n, "text": "doc " + n + " ![x](50%.png)\n", "create": True})
    app("docs", {"path": W + "/a.md"})
    wait(lambda: "doc a" in g.inner_text(".win.on .cm-content"), what="first document")
    errors.clear()   # the image does not exist
    g.route("**/api/fs/read*b.md", lambda r: (g.wait_for_timeout(900), r.continue_()))
    g.evaluate("p => { pocket.openApp('docs', {path: p}); }", W + "/b.md")
    click(".win.on .cm-content")
    g.keyboard.type("LATE")
    wait(lambda: "doc b" in g.inner_text(".win.on .cm-content"), what="second document")
    wait(lambda: "LATE" in read(W + "/a.md"), what="late text saved in the first document")
    assert "LATE" not in read(W + "/b.md")
    g.unroute("**/api/fs/read*b.md")
    errors.clear()


@step("code studio: run a python file in the terminal")
def _():
    api("POST", "/api/fs/write", {"path": W + "/go.py", "text": "import time\ntime.sleep(0.1)\nprint('ran', 6 * 7)\n", "create": True})
    app("code", {"root": W, "path": W + "/go.py"})
    wait(lambda: "ran" in g.inner_text(".win.on .cm-content"), what="file text")
    click(".win.on [aria-label=Run]")
    g.wait_for_selector(".win.on .xterm-rows")
    wait(lambda: "ran 42" in term_text(), what="program output")


@step("documents: create, autosave, preview is sanitised")
def _():
    app("docs", {"create": True})
    dlg("Plan " + run, "Create")
    g.wait_for_selector(".win.on .cm-content")
    p = HOME + "/Documents/Notes/Plan %s.md" % run
    wait(lambda: read(p), what="document file")
    errors.clear()
    click(".win.on .cm-content")
    g.keyboard.type("Hello **bold** <img src=x onerror=alert(1)><script>window.bad=1</script>")
    wait(lambda: "bold" in (read(p) or ""), what="autosave")
    if g.evaluate("getComputedStyle(document.querySelector('.win.on .md')).display") == "none":
        click(".win.on [aria-label='Edit, split or preview']")
    g.wait_for_selector(".win.on .md strong")
    g.wait_for_timeout(400)
    assert not g.evaluate("!!window.bad || !!document.querySelector('.md script, .md [onerror]')")
    errors.clear()   # the deliberately broken image
    api("POST", "/api/fs/trash", {"path": p})


@step("project from template, live preview, server stop")
def _():
    app("projects", {"create": True})
    g.wait_for_selector("dialog[open]")
    dlg("Site " + run, "Create project")
    g.wait_for_selector(".win.on .acts")
    click(".win.on .act:has-text('Preview')")
    g.wait_for_selector(".win.on iframe", timeout=60000)
    fr = wait(lambda: next((f for f in g.frames if f.url.startswith("http://127.0.0.1")), None), what="preview frame")
    fr.wait_for_selector("h1:has-text('Site')")
    fr.wait_for_load_state("load")
    wait(lambda: fr.click("#hello") or "Hello" in fr.inner_text("#out"), 10, "page script")
    blocked = fr.evaluate("(u) => fetch(u + '/api/fs/list', {credentials:'include'}).then(r => r.status, e => 'blocked')", URL)
    assert blocked == "blocked", blocked
    errors.clear()   # the blocked cross-origin call logs an error, as it should
    s = [x for x in api("GET", "/api/servers")["items"] if run in x["name"]][0]
    assert s["state"] == "running"
    app("servers")
    g.wait_for_selector(".win.on [aria-label='Stop %s']" % s["name"])
    click(".win.on [aria-label='Stop %s']" % s["name"])
    wait(lambda: [x for x in api("GET", "/api/servers")["items"] if x["id"] == s["id"]][0]["state"] == "stopped", what="server stopped")
    api("POST", "/api/servers/delete", {"id": s["id"]})


@step("git: init, stage, commit, branch, history")
def _():
    if "error" in api("GET", "/api/git/status?path=" + W) and api("GET", "/api/git/status?path=" + W)["error"] == "no_git":
        return
    app("git", {"path": W, "fresh": True})
    g.wait_for_selector(".win.on button:has-text('Start one here')")
    errors.clear()   # "not a repository yet" is an expected 404
    click(".win.on button:has-text('Start one here')")
    click(".win.on button:text-is('Stage all')")
    g.fill(".win.on textarea", "First commit")
    click(".win.on button:has-text('Commit ')")
    if wait(lambda: g.query_selector("dialog[open]") or "Nothing has changed" in g.inner_text(".win.on .glist"), what="commit") and g.query_selector("dialog[open]"):
        errors.clear()
        g.fill("dialog[open] input[autocomplete=name]", "Test")
        g.fill("dialog[open] input[type=email]", "t@example.com")
        dlg(None, "Save")
    wait(lambda: "Nothing has changed" in g.inner_text(".win.on .glist"), what="clean tree")
    click(".win.on .branch")
    menu("New branch")
    dlg("feature/one", "Create and switch")
    wait(lambda: "feature/one" in g.inner_text(".win.on .branch"), what="branch")
    click(".win.on .seg button:text-is('History')")
    click(".win.on .gi button:has-text('First commit')")
    wait(lambda: "+++" in g.inner_text(".win.on .diff"), what="diff")


@step("utilities all give correct answers")
def _():
    app("utils")
    g.wait_for_selector(".win.on .tool")

    def tool(name):
        click(".win.on .side button:has-text('%s')" % name)
        wait(lambda: g.inner_text(".win.on .page h2") == name, what=name)
    g.fill(".win.on textarea >> nth=0", '{"b":[1,2]}')
    click(".win.on .btn:text-is('Format')")
    assert '"b": [' in g.input_value(".win.on textarea >> nth=1")
    g.fill(".win.on textarea >> nth=0", '{"b":[1,2}')
    click(".win.on .btn:text-is('Format')")
    assert "Not valid" in g.inner_text(".win.on .note")
    tool("Base64")
    g.fill(".win.on textarea >> nth=0", "héllo")
    click(".win.on .btn:text-is('Encode')")
    assert g.input_value(".win.on textarea >> nth=1") == "aMOpbGxv"
    tool("URL encoder")
    g.fill(".win.on textarea >> nth=0", "a b&c")
    click(".win.on .btn:text-is('Encode')")
    assert g.input_value(".win.on textarea >> nth=1") == "a%20b%26c"
    tool("Hashes")
    g.fill(".win.on textarea", "abc")
    click(".win.on .btn:text-is('Hash text')")
    wait(lambda: "900150983cd24fb0d6963f7d28e17f72" in g.inner_text(".win.on .tool"), what="md5")
    tool("Regex tester")
    g.fill(".win.on input >> nth=0", r"(\w)(\d)")
    g.fill(".win.on textarea", "a1 b2 c")
    wait(lambda: "2 matches" in g.inner_text(".win.on .note"), what="regex")
    g.fill(".win.on input >> nth=0", r"(a+)+$")
    g.fill(".win.on textarea", "a" * 40 + "b")
    wait(lambda: "Stopped" in g.inner_text(".win.on .note"), 8, "runaway regex stopped")
    tool("Timestamps")
    g.fill(".win.on input", "0")
    assert "1970-01-01T00:00:00.000Z" in g.inner_text(".win.on .tool")
    tool("HTTP requests")
    g.fill(".win.on input[placeholder^=https]", URL + "/")
    click(".win.on .btn:text-is('Send request')")
    wait(lambda: "Status 200" in g.inner_text(".win.on .note"), what="http")
    tool("Colors")
    g.fill(".win.on input:not([type=color]) >> nth=0", "#fff")
    assert "rgb(255, 255, 255)" in g.inner_text(".win.on .tool")
    tool("File sizes")
    assert "250,000,000" in g.inner_text(".win.on .tool")
    tool("Markdown")
    g.wait_for_selector(".win.on .md h1")


@step("tasks: add, finish")
def _():
    app("tasks")
    g.fill(".win.on input[aria-label='New task']", "Task " + run)
    click(".win.on .btn:text-is('Add')")
    g.wait_for_selector(".win.on .task:has-text('%s')" % run)
    click(".win.on [aria-label='Done: Task %s']" % run)
    wait(lambda: [t for t in api("GET", "/api/tasks")["items"] if run in t["title"]][0]["done"], what="done in database")


@step("settings: every page loads, device check passes")
def _():
    app("settings")
    for t in ("Editing", "System", "Capabilities", "Security", "About", "Device check"):
        click(".win.on .side button:has-text('%s')" % t)
        wait(lambda: t in g.inner_text(".win.on .page h2") or t == "About", what=t)
    click(".win.on .btn:has-text('Run the check')")
    wait(lambda: "checks passed" in g.inner_text("body"), 90, "device check")
    global check
    check = read(HOME + "/Documents/Device check.md")
    bad = [r for r in check.splitlines() if r.startswith("| FAIL") and "Backend is running in iSH" not in r]
    assert not bad, bad
    errors.clear()   # the stale-save probe is an expected 409


@step("windows: snap, minimise, restore, launcher, shortcuts")
def _():
    app("files", {"path": W, "fresh": True})
    app("tasks")
    g.keyboard.press("Control+Alt+ArrowRight")
    r = g.evaluate("(() => { const w = pocket.wins.find(w => w.app === 'tasks'); return [w.state, w.el.getBoundingClientRect().width, document.getElementById('desk').clientWidth, w.el.getBoundingClientRect().height, document.getElementById('desk').clientHeight]; })()")
    assert r[0] == "right" and (abs(r[1] - r[2] / 2) < 2 or abs(r[3] - r[4] / 2) < 2), r
    g.keyboard.press("Control+Alt+KeyM")
    assert g.evaluate("pocket.wins.find(w => w.app === 'tasks').el.hidden")
    click("#dock .dk[title=Planner]")
    assert not g.evaluate("pocket.wins.find(w => w.app === 'tasks').el.hidden")
    g.keyboard.press("Control+Alt+KeyW")
    assert not g.evaluate("pocket.wins.some(w => w.app === 'tasks')")
    g.keyboard.press("Control+Alt+Space")
    g.wait_for_selector("#launcher input")
    g.keyboard.type("pack")
    time.sleep(.4)
    g.keyboard.press("Enter")
    wait(lambda: g.evaluate("pocket.wins.some(w => w.app === 'packages')"), what="launched")
    errors.clear()
    if not touch:
        app("files", {"path": W, "fresh": True})
        time.sleep(.3)
        bb = g.query_selector(".win.on .tb-title").bounding_box()
        x0 = g.evaluate("pocket.wins[pocket.wins.length-1].rect.x")
        g.mouse.move(bb["x"] + 60, bb["y"] + 8)
        g.mouse.down()
        g.mouse.move(bb["x"] + 130, bb["y"] + 40, steps=5)
        g.mouse.up()
        assert abs(g.evaluate("pocket.wins[pocket.wins.length-1].rect.x") - x0 - 70) < 3
        g.mouse.dblclick(bb["x"] + 130, bb["y"] + 40)
        assert g.evaluate("pocket.wins[pocket.wins.length-1].state") == "max"


@step("nothing overflows the screen sideways")
def _():
    for a in ("files", "terminal", "code", "docs", "projects", "servers", "preview", "git", "utils", "packages", "tasks", "settings"):
        app(a)
        time.sleep(1.2)
        over = g.evaluate("""() => { const w = document.querySelector('.win.on'), R = w.getBoundingClientRect(), bad = []; for (const e of w.querySelectorAll('button,input,select,textarea,h2,p')) { const r = e.getBoundingClientRect(); if (!r.width || r.right <= R.right + 1 && r.left >= R.left - 1) continue; let p = e.parentElement, ok = false; while (p && p !== w) { const o = getComputedStyle(p).overflowX; if (o === 'auto' || o === 'scroll') { ok = true; break; } p = p.parentElement; } if (!ok) bad.push(e.className + ':' + (e.title || e.textContent).slice(0, 20)); } return bad; }""")
        if SHOTS:
            g.screenshot(path="%s/%s-app-%s.png" % (SHOTS, MODE, a))
        assert not over, (a, over[:4])
        closeall()
    errors.clear()
