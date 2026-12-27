"""Browser steps for the developer tools."""
import re
import time

from e2e_lib import *  # noqa: F403

D = W + "/dev"
MID = "\n".join("middle %d" % i for i in range(9))
OVER = """() => { const w = document.querySelector('dialog[open]') || document.querySelector('.win.on'), R = w.getBoundingClientRect(), bad = []; for (const e of w.querySelectorAll('button,input,select,textarea,h2,p')) { const r = e.getBoundingClientRect(); if (!r.width || r.right <= R.right + 1 && r.left >= R.left - 1) continue; let p = e.parentElement, ok = false; while (p && p !== w) { const o = getComputedStyle(p).overflowX; if (o === 'auto' || o === 'scroll') { ok = true; break; } p = p.parentElement; } if (!ok) bad.push(e.className + ':' + (e.title || e.textContent).slice(0, 20)); } return bad; }"""


def put(path, text):
    api("POST", "/api/fs/mkdir", {"path": path.rsplit("/", 1)[0], "parents": True})
    r = api("POST", "/api/fs/write", {"path": path, "text": text, "force": True})
    assert "etag" in r, r


def look(name):
    """Nothing may stick out sideways; keep a picture."""
    g.wait_for_timeout(250)
    if SHOTS:
        g.screenshot(path="%s/%s-dev-%s.png" % (SHOTS, MODE, name))
    bad = g.evaluate(OVER)
    assert not bad, (name, bad[:4])


def hold(sel):
    if touch:
        g.evaluate("""(s) => { const e = document.querySelector(s), r = e.getBoundingClientRect(); const t = new Touch({identifier:1,target:e,clientX:r.x+20,clientY:r.y+10}); e.dispatchEvent(new TouchEvent('touchstart',{touches:[t],changedTouches:[t],bubbles:true})); setTimeout(() => e.dispatchEvent(new TouchEvent('touchend',{touches:[],changedTouches:[t],bubbles:true,cancelable:true})), 560); }""", sel)
        g.wait_for_timeout(800)
    else:
        g.click(sel, button="right")


def code_text():
    return g.evaluate("document.querySelector('.win.on .cm-content').cmTile?.view?.state.doc.toString() ?? document.querySelector('.win.on .cm-content').innerText")


def editor(label):
    click(".win.on [aria-label='Editor menu']")
    menu(label)


def end():
    click(".win.on .cm-content")
    g.keyboard.press("Control+End")


@step("search in files, replace some, undo")
def _():
    put(D + "/a.py", "colour = 1\nprint(colour)\n# colour\n")
    put(D + "/lib/b.js", "let colour = 'red';\n")
    put(D + "/notes.txt", "colour\n")
    app("code", {"root": D, "path": D + "/a.py"})
    wait(lambda: "colour" in g.inner_text(".win.on .cm-content"), what="file")
    click(".win.on .foot [aria-label='Search in files']")
    g.fill(".win.on [aria-label='Search in all files']", "colour")
    click(".win.on .fs button:text-is('Search')")
    wait(lambda: "5 matches in 3 files" in g.inner_text(".win.on .fs-s"), what="results")
    look("search")
    click(".win.on .fs button:text-is('Replace')")
    g.fill(".win.on [aria-label='Replace with']", "color")
    assert g.inner_text(".win.on .fs-m ins >> nth=0") == "color"
    click(".win.on [aria-label='Replace in notes.txt']")
    click(".win.on [aria-label='Replace on line 3']")
    look("replace")
    click(".win.on .fs button:text-is('Replace 3')")
    wait(lambda: read(D + "/lib/b.js") == "let color = 'red';\n", what="replaced")
    assert read(D + "/a.py") == "color = 1\nprint(color)\n# colour\n"
    assert read(D + "/notes.txt") == "colour\n"
    wait(lambda: "print(color)" in g.inner_text(".win.on .cm-content"), what="open tab refreshed")
    click(".win.on .fs button:text-is('Undo replace')")
    wait(lambda: read(D + "/lib/b.js") == "let colour = 'red';\n" and "print(colour)" in g.inner_text(".win.on .cm-content"), what="undone")
    g.fill(".win.on [aria-label='Search in all files']", r"let (\w+)")
    click(".win.on [aria-label='Regular expression']")
    click(".win.on .fs button:text-is('Search')")
    click(".win.on .fs-m button >> nth=0")
    wait(lambda: "red" in g.inner_text(".win.on .cm-content"), what="jumped to the other file")
    assert touch or g.query_selector(".win.on .fs:not([hidden])")


@step("suggestions, snippets, symbols, folding")
def _():
    put(D + "/words.py", "remarkable_name = 1\n\n\nclass Shape:\n    def area(self):\n        return 0\n")
    put(D + "/two.py", "")
    app("code", {"root": D, "path": D + "/words.py"})
    wait(lambda: "remarkable" in g.inner_text(".win.on .cm-content"), what="file")
    editor("Go to symbol")
    g.wait_for_selector("dialog[open] .sym button:has-text('area')")
    look("symbols")
    click("dialog[open] .sym button:has-text('area')")
    wait(lambda: "Line 5" in g.inner_text(".win.on .foot"), what="jumped")
    editor("Fold and indent")
    menu("Fold everything")
    wait(lambda: g.query_selector(".win.on .cm-foldPlaceholder"), what="folded")
    editor("Fold and indent")
    menu("Unfold everything")
    app("code", {"path": D + "/two.py"})
    wait(lambda: "two.py" in g.inner_text(".win.on .tab.on"), what="second tab")
    click(".win.on .cm-content")
    g.keyboard.type("rema")
    if touch:
        click(".win.on [aria-label='Suggest words']")
    g.wait_for_selector(".cm-tooltip-autocomplete li:has-text('remarkable_name')")
    look("suggest")
    click(".cm-tooltip-autocomplete li:has-text('remarkable_name')")
    wait(lambda: "remarkable_name" in g.inner_text(".win.on .cm-content"), what="word from the other file")
    g.keyboard.press("Enter")
    editor("Insert snippet")
    look("snippets")
    click("dialog[open] .pitem:has-text('Data class') .env-m")
    wait(lambda: "class Item:" in g.inner_text(".win.on .cm-content"), what="snippet")
    g.keyboard.type("Car")
    if touch:
        click(".win.on .keybar [aria-label=Tab]")
    else:
        g.keyboard.press("Tab")
    g.keyboard.type("wheels")
    wait(lambda: "class Car:" in g.inner_text(".win.on .cm-content") and re.search(r"\n +wheels: str", code_text()), what="placeholders filled")
    g.keyboard.press("Control+s")
    wait(lambda: "class Car:" in (read(D + "/two.py") or ""), what="saved")


@step("tab menu closes others and reopens")
def _():
    app("code", {"root": D, "files": [D + "/a.py", D + "/words.py", D + "/notes.txt"], "path": D + "/a.py"})
    wait(lambda: len(g.query_selector_all(".win.on .tab")) == 3, what="tabs")
    hold(".win.on .tab.on")
    look("tabmenu")
    menu("Close others")
    wait(lambda: len(g.query_selector_all(".win.on .tab")) == 1 and "a.py" in g.inner_text(".win.on .tab"), what="one tab")
    hold(".win.on .tab.on")
    menu("Reopen closed file")
    wait(lambda: len(g.query_selector_all(".win.on .tab")) == 2, what="reopened")


@step("compare two files, copy a change, save")
def _():
    a = ["line %d" % i for i in range(60)]
    b = list(a)
    b[5], b[40] = "line five", "line forty"
    del b[50]
    put(D + "/l.txt", "\n".join(a) + "\n")
    put(D + "/r.txt", "\n".join(b) + "\n")
    app("compare", {"left": D + "/l.txt", "right": D + "/r.txt", "fresh": True})
    wait(lambda: "3 changes" in g.inner_text(".win.on .bar"), what="changes")
    assert g.query_selector(".win.on .cmp-more") and g.query_selector(".win.on mark.x-del")
    look("compare")
    click(".win.on [aria-label='Next change']")
    click(".win.on [aria-label='Next change']")
    wait(lambda: "Change 2 of 3" in g.inner_text(".win.on .bar"), what="next")
    click(".win.on .cmp-k.on button:text-is('Copy to right')")
    wait(lambda: "2 changes" in g.inner_text(".win.on .bar"), what="copied")
    click(".win.on .cmp-f.right button:text-is('Save')")
    wait(lambda: read(D + "/r.txt") == "\n".join(b).replace("line forty", "line 40") + "\n", what="saved right side")
    assert read(D + "/l.txt") == "\n".join(a) + "\n"


@step("compare with the saved version from Code Studio")
def _():
    put(D + "/c.txt", "one\ntwo\n")
    app("code", {"root": D, "path": D + "/c.txt"})
    wait(lambda: "two" in g.inner_text(".win.on .cm-content"), what="file")
    end()
    g.keyboard.type("three")
    editor("Compare with saved")
    wait(lambda: "1 change" in (g.inner_text(".win.on .bar")), what="difference")
    click(".win.on button:text-is('Copy to right')")
    click(".win.on button:text-is('Use in editor')")
    wait(lambda: "No differences" in g.inner_text(".win.on .bar"), what="same")
    g.evaluate("pocket.wins.find(w => w.app === 'code').focus(true)")
    wait(lambda: "three" not in g.inner_text(".win.on .cm-content"), what="editor text changed back")


@step("run settings are used by Run and the terminal panel")
def _():
    put(D + "/run/main.py", "import os, sys\nprint('GOT', os.environ['MODE'], sys.argv[1:], os.path.basename(os.getcwd()))\n")
    put(D + "/run/sub/x.txt", "")
    app("code", {"root": D + "/run", "path": D + "/run/main.py"})
    wait(lambda: "GOT" in g.inner_text(".win.on .cm-content"), what="file")
    editor("Run settings")
    g.wait_for_selector("dialog[open]")
    for i, v in enumerate(["python3 ../main.py", "--x 'a b'", "sub"]):
        g.fill("dialog[open] input >> nth=%d" % i, v)
    g.fill("dialog[open] textarea", "MODE=te st")
    look("runsettings")
    dlg(None, "Save")
    click(".win.on .foot [title='Show or hide terminal']")
    g.wait_for_selector(".win.on .tp .xterm-rows")
    look("panel")
    click(".win.on [aria-label=Run]")
    wait(lambda: "GOT te st ['--x', 'a b'] sub" in term_text(), what="program output in the panel")
    n = len(api("GET", "/api/term/list")["items"])
    g.wait_for_timeout(600)      # the window layout is saved a moment after a change
    g.reload()
    wait(lambda: "GOT te st" in term_text(), what="panel after a reload")
    assert len(api("GET", "/api/term/list")["items"]) == n
    click(".win.on [aria-label='Close terminal']")
    wait(lambda: not api("GET", "/api/term/list")["items"], what="shells closed")


@step("python environment: create, choose, list, delete")
def _():
    if not api("GET", "/api/dev/run?full=1&path=" + D).get("can_make_pip"):
        print("   (no pip here: created without it)")
    put(D + "/py/main.py", "import sys\nprint('IN', 'my env' if sys.prefix != sys.base_prefix else 'system')\n")
    app("code", {"root": D + "/py", "path": D + "/py/main.py"})
    wait(lambda: "my env" in g.inner_text(".win.on .cm-content"), what="file")
    editor("Python environments")
    g.wait_for_selector("dialog[open] >> text=System Python")
    click("dialog[open] button:text-is('Create environment')")
    g.wait_for_selector("dialog[open] h2:text-is('Create a Python environment')")
    look("venv")
    g.select_option("dialog[open]:last-of-type select", "no")
    click("dialog[open] button:text-is('Create')")
    wait(lambda: (api("GET", "/api/dev/run?path=" + D + "/py") or {}).get("venv", "").endswith("/.venv"), 60, "environment created and chosen")
    g.evaluate("pocket.wins.find(w => w.app === 'code').focus(true)")
    editor("Run this file")
    wait(lambda: "IN my env" in term_text(), what="ran inside the environment")
    g.evaluate("pocket.wins.find(w => w.app === 'code').focus(true)")
    editor("Python environments")
    g.wait_for_selector("dialog[open] .env:has-text('.venv')")
    look("envs")
    click("dialog[open] [aria-label='Move .venv to the trash']")
    dlg(None, "Move to trash")
    wait(lambda: not api("GET", "/api/dev/run?full=1&path=" + D + "/py")["venvs"], what="environment removed")


def git(*steps):
    app("terminal", {"cwd": D + "/repo", "run": " && ".join(steps) + " && echo ready-$((40+2))"})
    wait(lambda: "ready-42" in term_text(), what="git commands")
    closeall()


@step("git: merge conflict solved block by block")
def _():
    if api("GET", "/api/git/status?path=" + W).get("error") == "no_git":
        return
    errors.clear()
    put(D + "/repo/f.txt", "top\nold\n%s\nold too\nend\n" % MID)
    git("git init -q -b main", "git config user.name T", "git config user.email t@example.com", "git add .", "git commit -qm base", "git switch -qc other", "sed -i 's/^old$/theirs/;s/old too/theirs too/' f.txt",
        "git commit -qam theirs", "git switch -q main", "sed -i 's/^old$/ours/;s/old too/ours too/' f.txt", "git commit -qam ours")
    app("git", {"path": D + "/repo", "fresh": True})
    g.wait_for_selector(".win.on .branch")
    click(".win.on [aria-label='Git menu']")
    menu("Merge a branch")
    menu("other")
    click(".win.on .gi button:has-text('f.txt')")
    wait(lambda: "2 places to decide" in g.inner_text(".win.on .diff"), what="conflicts")
    look("conflict")
    click(".win.on .cf button:text-is('Keep theirs') >> nth=0")
    wait(lambda: "1 place to decide" in g.inner_text(".win.on .diff"), what="one left")
    click(".win.on .cf button:text-is('Keep both')")
    click(".win.on button:text-is('Mark as resolved')")
    wait(lambda: g.query_selector(".win.on button:text-is('Finish the merge')"), what="ready to commit")
    look("merging")
    assert read(D + "/repo/f.txt") == "top\ntheirs\n%s\nours too\ntheirs too\nend\n" % MID
    click(".win.on button:text-is('Finish the merge')")
    wait(lambda: "Nothing has changed" in g.inner_text(".win.on .glist"), what="merged")
    assert api("GET", "/api/git/status?path=" + D + "/repo")["state"] is None


@step("git: discard, stash, history of a file, line authors")
def _():
    if api("GET", "/api/git/status?path=" + D + "/repo").get("error"):
        return
    put(D + "/repo/f.txt", "changed\n")
    app("git", {"path": D + "/repo", "fresh": True})
    click(".win.on [aria-label='More for f.txt']")
    menu("Discard changes")
    dlg(None, "Discard changes")
    wait(lambda: (read(D + "/repo/f.txt") or "").startswith("top"), what="old version back")
    errors.clear()   # reading it at the very moment it is replaced gives a 404
    put(D + "/repo/f.txt", "changed again\n")
    click(".win.on [aria-label='Refresh']")
    g.wait_for_selector(".win.on [aria-label='More for f.txt']")
    click(".win.on [aria-label='More for f.txt']")
    menu("Who changed each line")
    g.wait_for_selector(".win.on .blame .bl")
    look("blame")
    if g.query_selector(".win.narrow.on"):
        click(".win.on [aria-label='Back to the list']")
    click(".win.on [aria-label='More for f.txt']")
    menu("File history")
    g.wait_for_selector(".win.on .glog button:has-text('base')")
    look("filehistory")
    click(".win.on [aria-label='Git menu']")
    menu("Stash changes")
    dlg("later", "Stash")
    wait(lambda: (read(D + "/repo/f.txt") or "").startswith("top"), what="stashed")
    errors.clear()
    click(".win.on [aria-label='Git menu']")
    menu("Stashed changes")
    look("stashes")
    click("dialog[open] button:text-is('Bring back')")
    wait(lambda: read(D + "/repo/f.txt") == "changed again\n", what="back again")


@step("json: exact errors and an editable tree")
def _():
    app("utils", {"tool": "json"})
    g.fill(".win.on textarea >> nth=0", '{\n  "a": 1,\n  "big": 12345678901234567890,\n  "list": [1, 2,]\n}')
    click(".win.on .btn:text-is('Tree')")
    assert "line 4, column 16" in g.inner_text(".win.on .note"), g.inner_text(".win.on .note")
    click(".win.on button:text-is('Show the error')")
    g.fill(".win.on textarea >> nth=0", '{"a": 1, "big": 12345678901234567890, "list": [1, 2]}')
    click(".win.on .btn:text-is('Tree')")
    click(".win.on .jt-m:has(b:text-is('a'))")
    g.wait_for_selector("dialog[open]")
    g.fill("dialog[open] textarea", "2.50")
    look("jsonedit")
    dlg(None, "Change")
    click(".win.on [aria-label='Add to the top level']")
    g.fill("dialog[open] input", "new")
    g.fill("dialog[open] textarea", "héllo")
    dlg(None, "Add")
    click(".win.on .btn:text-is('Open all')")
    look("jsontree")
    out = g.input_value(".win.on textarea >> nth=0")
    assert '"a": 2.50' in out and "12345678901234567890" in out and '"new": "héllo"' in out, out


@step("http: history and saved requests without secrets")
def _():
    app("utils", {"tool": "http"})
    g.fill(".win.on input[placeholder^=https]", URL + "/?token=sesame99")
    g.fill(".win.on textarea >> nth=0", "Accept: text/html\nAuthorization: Bearer sesame99")
    click(".win.on .btn:text-is('Send request')")
    wait(lambda: "Status 200" in g.inner_text(".win.on .note"), what="response")
    click(".win.on .btn:text-is('Save')")
    g.fill("dialog[open] input >> nth=0", "Home " + run)
    g.fill("dialog[open] input >> nth=1", "Local")
    look("httpsave")
    dlg(None, "Save request")
    wait(lambda: "the Authorization header" in g.inner_text("#toasts"), what="says what was left out")
    g.wait_for_selector(".win.on .httpb .pitem:has-text('Home %s')" % run)
    click(".win.on .httpb .seg button:text-is('History')")
    wait(lambda: "token=REMOVED" in g.inner_text(".win.on .httpb"), what="history")
    look("http")
    assert "sesame99" not in str(api("GET", "/api/dev/http"))


@step("game template plays in Preview")
def _():
    app("projects", {"create": True})
    g.wait_for_selector("dialog[open] select")
    g.select_option("dialog[open] select", "game")
    dlg("Catch " + run, "Create project")
    g.wait_for_selector(".win.on .acts")
    look("project")
    click(".win.on .act:has-text('Preview')")
    fr = wait(lambda: next((f for f in g.frames if f.url.startswith("http://127.0.0.1")), None), 60, "preview frame")
    fr.wait_for_selector("canvas")
    fr.wait_for_load_state("load")
    fr.click("canvas")
    wait(lambda: "lives" in fr.inner_text("#score"), what="game running")
    look("game")
    for s in api("GET", "/api/servers")["items"]:
        if run in s["name"]:
            api("POST", "/api/servers/delete", {"id": s["id"]})


@step("projects: flask offers to set itself up")
def _():
    app("projects", {"create": True})
    g.wait_for_selector("dialog[open] select")
    g.select_option("dialog[open] select", "flask")
    dlg("Flask " + run, "Create project")
    g.wait_for_selector("dialog[open] h2:text-is('Set up Flask now?')")
    look("flask")
    dlg(None, "Later")
    g.wait_for_selector(".win.on .act:has-text('Serve')")
    look("flaskproject")
    assert re.search("Run", g.inner_text(".win.on .acts")) and time


@step("formatting JSON keeps order, repeated names and numbers")
def _():
    path = W + "/odd.json"
    put(path, '{"b":1,"a":2,"b":3,"9":1.0,"3":1e400,"n":12345678901234567890}')
    app("code", {"path": path})
    g.wait_for_selector(".win.on .cm-content")
    wait(lambda: '"b":1' in code_text(), what="file open")
    click(".win.on [aria-label='Editor menu']")
    menu("Format")
    wait(lambda: "\n" in code_text().strip(), what="formatted")
    got = "".join(code_text().split())
    assert got == '{"b":1,"a":2,"b":3,"9":1.0,"3":1e400,"n":12345678901234567890}', got


@step("a document typed while iSH is away is saved when it is back")
def _():
    path = W + "/away.md"
    put(path, "start\n")
    app("docs", {"path": path})
    g.wait_for_selector(".win.on .cm-content")
    g.route("**/api/**", lambda r: r.abort())
    g.click(".win.on .cm-content")
    g.keyboard.type("typed offline ")
    g.wait_for_timeout(2500)
    g.unroute("**/api/**")
    wait(lambda: "typed offline" in read(path), 40, "saved after reconnecting")
    errors.clear()
