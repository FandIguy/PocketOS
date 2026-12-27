"""Browser steps for Files extras, System Monitor, Packages and Backups."""
import io
import zipfile

from e2e_lib import *  # noqa: F403

D = W + "/tools"
ROW = ".win.on [data-p$='/%s']"


def write(name, text):
    api("POST", "/api/fs/mkdir", {"path": D + "/" + name.rpartition("/")[0], "parents": True}) if "/" in name else api("POST", "/api/fs/mkdir", {"path": D, "parents": True})
    api("POST", "/api/fs/write", {"path": D + "/" + name, "text": text, "force": True})


def shot(name):
    if SHOTS:
        g.wait_for_timeout(250)
        g.screenshot(path="%s/%s-t-%s.png" % (SHOTS, MODE, name))


def fits(what):
    over = g.evaluate("""() => { const w = document.querySelector('dialog[open]') || document.querySelector('.win.on'), R = w.getBoundingClientRect(), bad = []; for (const e of w.querySelectorAll('button,input,select,textarea,h2,h3,p,b,small')) { const r = e.getBoundingClientRect(); if (!r.width || r.right <= R.right + 1 && r.left >= R.left - 1) continue; let p = e.parentElement, ok = false; while (p && p !== w) { const o = getComputedStyle(p); if (o.overflowX !== 'visible') { ok = true; break; } p = p.parentElement; } if (!ok) bad.push(e.className + ':' + (e.title || e.textContent).slice(0, 20)); } return bad; }""")
    assert not over, (what, over[:4])


def names(folder=D):
    return sorted(i["name"] for i in api("GET", "/api/fs/list?path=" + folder)["items"])


def select_all(*want):
    click(".win.on [aria-label=More]")
    menu("Select items")
    for n in want:
        click(ROW % n)
    assert str(len(want)) + " selected" in g.inner_text(".win.on .foot")


def bar(label):
    click(".win.on .selbar button:text-is('%s')" % label)


def seed():
    write("notes.md", "# Heading here\n\nSome *text*.\n")
    write("table.csv", 'name,qty\n"Smith, J",2\nAdams,10\n')
    write("data.json", '{"a": [1, 2], "b": "x"}')
    write("a.txt", "first file\n")
    write("b.txt", "second file\n")


@step("files: previews show what is inside")
def _():
    seed()
    write("fake.png", "only words")
    app("files", {"path": D, "fresh": True})
    g.wait_for_selector(ROW % "notes.md")
    if not touch:
        g.click(ROW % "notes.md")
        g.wait_for_selector(".fpane h1:text-is('Heading here')")
        g.click(ROW % "table.csv")
        g.wait_for_selector(".fpane .csv td:text-is('Smith, J')")
        shot("pane")
        g.click(ROW % "a.txt")
        g.wait_for_selector(".fpane pre:has-text('first file')")
        g.keyboard.press("Space")
        g.wait_for_selector("dialog[open] pre:has-text('first file')")
        g.keyboard.press("Escape")
    for n, want in (("table.csv", ".csv td:text-is('Smith, J')"), ("data.json", "pre:has-text('\"b\": \"x\"')"), ("fake.png", ".warn:has-text('content is text')"), ("notes.md", ".md h1")):
        g.evaluate("async p => { (await import(document.querySelector('script[type=module]').src.replace('main.js', 'apps/files.js'))).quickLook(p); }", D + "/" + n)
        g.wait_for_selector("dialog[open] " + want)
        fits(n)
        if n == "table.csv":
            shot("quicklook")
        dlg(None, "Done")
        g.wait_for_selector("dialog[open]", state="detached")


@step("files: select several, rename them with a preview, undo")
def _():
    seed()
    app("files", {"path": D, "fresh": True})
    g.wait_for_selector(ROW % "a.txt")
    select_all("a.txt", "b.txt")
    shot("select")
    fits("selection bar")
    bar("More")
    menu("Rename 2 items")
    g.select_option("dialog[open] select", "number")
    g.fill("dialog[open] .tool input >> nth=0", "Trip")
    g.wait_for_selector("dialog[open] .ren b:text-is('Trip 02.txt')")
    fits("rename dialog")
    shot("rename")
    dlg(None, "Rename")
    g.wait_for_selector(ROW % "Trip 01.txt")
    assert read(D + "/Trip 02.txt") == "second file\n"
    click(".toast button:text-is('Undo')")
    g.wait_for_selector(ROW % "b.txt")
    assert "Trip 01.txt" not in names()


@step("files: compress, extract, copy to a folder, download as ZIP")
def _():
    seed()
    write("inner/deep.txt", "deep")
    app("files", {"path": D, "fresh": True})
    g.wait_for_selector(ROW % "inner")
    select_all("inner", "a.txt")
    bar("More")
    menu("Compress")
    dlg("pack", "Compress")
    g.wait_for_selector(ROW % "pack.zip")
    if touch:
        click(ROW % "pack.zip")
        g.wait_for_selector("dialog[open] .zl:has-text('inner/deep.txt')")
        fits("zip preview")
        dlg(None, "Extract")
    else:
        g.click(ROW % "pack.zip", button="right")
        menu("Extract")
    wait(lambda: "pack" in names(), what="extracted folder")
    assert read(D + "/pack/inner/deep.txt") == "deep"
    g.wait_for_selector("dialog[open]", state="detached")
    select_all("a.txt", "b.txt")
    bar("Copy to")
    click("dialog[open] .pick button:has-text('inner')")
    wait(lambda: g.inner_text("dialog[open] .val").endswith("/inner"), what="folder opened in the chooser")
    dlg(None, "Copy here")
    wait(lambda: names(D + "/inner") == ["a.txt", "b.txt", "deep.txt"], what="copies")
    select_all("a.txt", "b.txt")
    bar("More")
    with g.expect_download() as d:
        menu("Download as ZIP")
    with open(d.value.path(), "rb") as f:
        assert sorted(zipfile.ZipFile(io.BytesIO(f.read())).namelist()) == ["a.txt", "b.txt"]


@step("files: search filters and favourites")
def _():
    seed()
    app("files", {"path": D, "fresh": True})
    g.wait_for_selector(ROW % "a.txt")
    click(".win.on [aria-label=More]")
    menu("Search filters")
    g.select_option(".win.on [aria-label=Kind]", "code")
    wait(lambda: "1 result" in g.inner_text(".win.on .foot"), what="only the JSON file")
    fits("filters")
    shot("filters")
    g.select_option(".win.on [aria-label=Kind]", "")
    click(".win.on .frow .check")
    g.fill(".win.on input[type=search]", "second")
    g.wait_for_selector(ROW % "b.txt" + ":has-text('line 1')")
    click(".win.on [aria-label='Close filters']")
    g.fill(".win.on input[type=search]", "")
    click(".win.on [aria-label=More]")
    menu("Add to favourites")
    wait(lambda: D in api("GET", "/api/settings").get("favorites", []), what="saved favourite")
    click(".win.on [aria-label=More]")
    menu("Remove from favourites")
    wait(lambda: D not in api("GET", "/api/settings").get("favorites", []), what="removed favourite")


@step("files: storage and duplicates")
def _():
    seed()
    for n in ("one.txt", "two.txt", "inner/three.txt"):
        write("dup/" + n, "the same words again\n" * 200)
    app("files", {"path": D + "/dup", "fresh": True})
    g.wait_for_selector(ROW % "one.txt")
    click(".win.on [aria-label=More]")
    menu("What takes up space")
    g.wait_for_selector(".win.on .stree .srow:has-text('inner')")
    click(".win.on .fpanel .srow:has-text('inner')")
    fits("storage")
    shot("storage")
    click(".win.on .fpanel button:text-is('Largest files')")
    g.wait_for_selector(".win.on .pitem:has-text('three.txt')")
    fits("largest files")
    click(".win.on .fpanel button:text-is('Close')")
    click(".win.on [aria-label=More]")
    menu("Find duplicates")
    g.wait_for_selector(".win.on .dgroup:has-text('3 copies')")
    fits("duplicates")
    boxes = ".win.on .dgroup input"
    for i in range(3):
        g.locator(boxes).nth(i).click()
    assert sum(g.locator(boxes).nth(i).is_checked() for i in range(3)) == 2, "the last copy can't be chosen"
    shot("duplicates")
    click(".win.on .dbar button")
    dlg(None, "Move to trash")
    wait(lambda: len(names(D + "/dup")) + len(names(D + "/dup/inner")) == 2, what="one copy left")      # the folder itself counts too
    click(".toast button:text-is('Undo')")
    wait(lambda: len(names(D + "/dup")) + len(names(D + "/dup/inner")) == 4, what="copies are back")


@step("files: upload several with progress")
def _():
    seed()
    app("files", {"path": D, "fresh": True})
    g.wait_for_selector(ROW % "a.txt")
    g.set_input_files(".win.on input[type=file]", [{"name": "up1.bin", "mimeType": "application/octet-stream", "buffer": b"1" * 300000}, {"name": "a.txt", "mimeType": "text/plain", "buffer": b"new"}])
    g.wait_for_selector(ROW % "a copy.txt")
    assert read(D + "/a.txt") == "first file\n"
    assert read(D + "/a copy.txt") == "new"
    assert "up1.bin" in names()


@step("system monitor: graphs, processes, stop one")
def _():
    app("terminal", {"cwd": W, "run": "sleep 343", "title": "napper"})
    wait(lambda: any(t["busy"] for t in api("GET", "/api/term/list")["items"]), what="sleep running")
    app("monitor")
    g.wait_for_selector(".win.on .tgraph")
    wait(lambda: g.evaluate("(document.querySelector('.win.on .g-line').getAttribute('d') || '').includes('L') || [...document.querySelectorAll('.win.on .g-line')].some(l => (l.getAttribute('d') || '').includes('L'))"), what="history")
    g.wait_for_timeout(9000)
    fits("overview")
    shot("monitor")
    for t in ("Apps", "Database", "Clean up", "Logs", "Not available", "Processes"):
        click(".win.on .side button:has-text('%s')" % t)
        g.wait_for_selector(".win.on .page h2")
        g.wait_for_timeout(500)
        assert not g.query_selector(".win.on .empty h3:text-is('This could not be read')"), t
        fits(t)
        shot("mon-" + t.replace(" ", ""))
    click(".win.on .side button:has-text('Database')")
    click(".win.on button:text-is('Check now')")
    g.wait_for_selector(".win.on .note:has-text('No problems found')")
    click(".win.on .side button:has-text('Processes')")
    stop = next(p for p in api("GET", "/api/monitor/processes")["items"] if p["cmd"] == "sleep 343")
    click(".win.on .proc:has-text('%d') button[title^='Stop']" % stop["pid"])
    dlg(None, "Stop")
    wait(lambda: not any(p["cmd"] == "sleep 343" and p["state"] != "Z" for p in api("GET", "/api/monitor/processes")["items"]), what="it ended")


@step("packages: suggestions with honest ratings, history")
def _():
    app("packages")
    g.wait_for_selector(".win.on .pitem:has-text('docker'):has-text('real Linux kernel')")
    assert not g.query_selector(".win.on .pitem:has-text('tcpdump') .btn"), "nothing to install when it can't work"
    fits("packages")
    shot("packages")
    for t in ("Installed", "Updates", "History"):
        click(".win.on .side button:has-text('%s')" % t)
        g.wait_for_timeout(700)
        fits(t)
        shot("pkg-" + t)
    errors.clear()      # apk does not exist on the test computer, and the page says so


@step("backups: make one, change a file, restore the old version")
def _():
    write("bk/doc.md", "original words")
    app("backup")
    g.wait_for_selector(".win.on h2:text-is('Backups')")
    click(".win.on button:text-is('More')")
    menu("A folder")
    g.wait_for_selector("dialog[open] .pick button")
    for part in D[len(HOME) + 1:].split("/") + ["bk"]:
        click("dialog[open] .pick button:text-is('%s')" % part)
        wait(lambda: g.inner_text("dialog[open] .val").endswith("/" + part), what=part)
    dlg(None, "Back up this folder")
    g.wait_for_selector(".win.on .bitem:has-text('1 file')")
    fits("backups")
    shot("backups")
    write("bk/doc.md", "changed since")
    click(".win.on .bitem:has-text('1 file') button:text-is('Restore')")
    g.wait_for_selector("dialog[open] h3:has-text('1 file differs')")
    fits("restore dialog")
    shot("restore")
    g.select_option("dialog[open] .field select", "beside")
    dlg(None, "Restore")
    g.wait_for_selector("dialog[open] h2:text-is('Restore now?')")
    dlg(None, "Restore")
    g.wait_for_selector("dialog[open] h2:text-is('Restored')")
    dlg(None, "Done")
    assert read(D + "/bk/doc.md") == "changed since"
    assert read(D + "/bk/doc (restored).md") == "original words"


@step("backups: settings and database come back after a reload")
def _():
    api("POST", "/api/tasks/save", {"title": "before " + run})
    app("backup")
    click(".win.on button:text-is('Back up everything')")
    g.wait_for_selector(".win.on .bitem:has-text('Everything')", timeout=60000)
    api("POST", "/api/tasks/save", {"title": "after " + run})
    click(".win.on .bitem:has-text('Everything') >> nth=0 >> button:text-is('Restore')")
    g.wait_for_selector("dialog[open] h2:has-text('Restore from')")
    fits("full restore dialog")
    shot("restore-all")
    dlg(None, "Restore")
    g.wait_for_selector("dialog[open] h2:text-is('Restore now?')")
    dlg(None, "Restore")
    g.wait_for_selector("dialog[open] h2:has-text('Restored')", timeout=60000)
    shot("restored")
    dlg(None, "Reload the desktop")
    g.wait_for_timeout(1500)
    g.wait_for_selector("#os")
    titles = [t["title"] for t in api("GET", "/api/tasks")["items"]]
    assert "before " + run in titles and "after " + run not in titles, titles[:4]
