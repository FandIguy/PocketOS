"""Browser steps for Documents, Notes and Planner."""
import re
import time

from e2e_lib import *  # noqa: F403

N = HOME + "/Documents/Notes"
ED = ".win.on .cm-content"


def mod(name, expr, arg=None):
    """Evaluate expr with M = the app's own module (the same instance the desktop uses)."""
    return g.evaluate("async ([n, a]) => { const base = document.querySelector('script[type=module]').src.replace('main.js', ''); const M = await import(base + 'apps/' + n + '.js'); return (" + expr + "); }", [name, arg])


def write(path, text, **k):
    r = api("POST", "/api/fs/write", dict(path=path, text=text, **(k or {"force": True})))
    assert "etag" in r, r


def terminal_write(path, text):
    """What an editor in iSH would do: no etag, no question."""
    write(path, text)


def note(name, text):
    api("POST", "/api/fs/mkdir", {"path": N, "parents": True})
    write("%s/%s.md" % (N, name), text)
    return "%s/%s.md" % (N, name)


def ed_text():
    return g.inner_text(ED) if g.query_selector(ED) else ""


def list_open():
    g.wait_for_timeout(400)       # a new window first settles into its size
    """On a phone the list covers the editor; show it."""
    if not g.is_visible(".win.on .docs-side"):
        click(".win.on .bar button >> nth=0")
        g.wait_for_selector(".win.on .docs-side", state="visible")


def shot(name):
    if SHOTS:
        g.wait_for_timeout(350)
        g.screenshot(path="%s/%s-p-%s.png" % (SHOTS, MODE, name))


def overflow(where):
    over = g.evaluate("""() => { const w = document.querySelector('dialog[open]') || document.querySelector('.win.on'), R = w.getBoundingClientRect(), bad = []; for (const e of w.querySelectorAll('button,input,select,textarea,h2,h3,p,small')) { const r = e.getBoundingClientRect(); if (!r.width || r.right <= R.right + 1 && r.left >= R.left - 1) continue; let p = e.parentElement, ok = false; while (p && p !== w) { const o = getComputedStyle(p).overflowX; if (o === 'auto' || o === 'scroll') { ok = true; break; } p = p.parentElement; } if (!ok) bad.push(e.className + ':' + (e.title || e.textContent).slice(0, 20)); } return bad; }""")
    assert not over, (where, over[:4])


def tasks():
    return api("GET", "/api/planner")["items"]


def clear_tasks():
    for t in tasks():
        api("POST", "/api/planner/delete", {"id": t["id"]})


# -- text helpers
@step("helpers: table, outline, diff and paths")
def _():
    t = mod("mdedit", "M.formatTable(M.parseTable(['a|b', ':-|-:', 'x \\\\| y|2|extra', '|only']))")
    assert t == ["| a      | b   |", "| :----- | --: |", "| x \\| y | 2   |", "| only   |     |"], t
    assert mod("mdedit", "M.headings('---\\ntitle: x\\n---\\n# A\\n```\\n# no\\n```\\nB\\n===\\n- x\\n---\\n### C ##').map(x => [x.level, x.text, x.line])") == [[1, "A", 4], [1, "B", 8], [3, "C", 12]]
    assert mod("mdedit", "M.diffLines('a\\nb\\nc', 'a\\nx\\nc\\nd').map(x => x[0]).join('')") == " -+ +"
    assert mod("mdedit", "[M.relPath('/r/a', '/r/b/c d(1).png'), M.linkPath('../b/c d(1)#.png')]") == ["../b/c d(1).png", "../b/c%20d%281%29%23.png"]
    p = mod("mdedit", "M.plainText('<h1>T</h1><p>a <b>b</b><br>c</p><ul><li>x<ol><li>y</li></ol></li></ul><pre><code>k  k\\n</code></pre>')")
    assert p == "T\n\na b\nc\n\n- x\n  1. y\n\n    k  k\n", repr(p)


@step("quick add understands days, times, tags and repeats")
def _():
    def q(text, **o):
        r = mod("planner", "M.parseQuick(a[0], {today: '2026-12-27', now: '12:00', projects: [{id: 7, name: 'Pocket OS'}], skip: new Set(a[1] || [])})", [text, o.get("skip")])
        return r["title"], r["fields"]
    for text, want in {
        "Call Sam tomorrow 3pm !high #home": ("Call Sam", {"due": "2026-12-28", "time": "15:00", "priority": "high", "tags": ["home"]}),
        "Pay rent every month on the 31st #pocketos": ("Pay rent", {"repeat": {"kind": "monthly", "day": 31}, "due": "2026-12-31", "project": 7}),
        "Gym every mon, wed and fri 18:30 for 1h30": ("Gym", {"repeat": {"kind": "weekly", "days": [0, 2, 4]}, "due": "2026-12-28", "time": "18:30", "minutes": 90}),
        "Water plants every 3 days": ("Water plants", {"repeat": {"kind": "every", "n": 3}, "due": "2026-12-27"}),
        "Read 11am": ("Read", {"time": "11:00", "due": "2026-12-28"}),
        "Report 29 feb 20 min": ("Report", {"due": "2028-02-29", "minutes": 20}),
        "Trip next friday": ("Trip", {"due": "2027-01-01"}),
        "Tax in 2 weeks": ("Tax", {"due": "2027-01-10"}),
        "Stand up every weekday at 9": ("Stand up", {"repeat": {"kind": "weekdays"}, "due": "2026-12-28", "time": "09:00"}),
        "The cat sat on a mat": ("The cat sat on a mat", {}),
        "Buy 3 apples and 25 pears": ("Buy 3 apples and 25 pears", {}),
        "x 2027-02-30 45:99": ("x 2027-02-30 45:99", {}),
        "Birthday 5 may yearly": ("Birthday", {"due": "2027-05-05", "repeat": {"kind": "yearly", "month": 5, "day": 5}}),
        "Café #école": ("Café", {"tags": ["école"]}),
    }.items():
        assert q(text) == want, (text, q(text))
    assert q("Read Sunday Times sunday", skip=["sunday"]) == ("Read Sunday Times sunday", {})
    assert mod("planner", "[M.addDays('2027-03-13', 1), M.addDays('2027-03-14', 1), M.addDays('2027-11-07', 1), M.addDays('2028-02-28', 1), M.firstDay({kind: 'monthly', day: 31}, '2027-02-10')]") == ["2027-03-14", "2027-03-15", "2027-11-08", "2028-02-29", "2027-02-28"]


# -- documents
@step("documents: versions, compare and restore")
def _():
    p = W + "/versions.md"
    write(p, "# Plan\n\nfirst line\n")
    app("docs", {"path": p, "view": "edit"})
    wait(lambda: "first line" in ed_text(), what="text")
    click(ED)
    g.keyboard.press("Control+End")
    g.keyboard.type("second line")
    wait(lambda: "second line" in read(p), what="autosave")
    wait(lambda: g.inner_text(".win.on .ed-state") == "Saved", what="saved state")
    click(".win.on [aria-label='Document menu']")
    menu("Versions")
    g.wait_for_selector(".win.on .rv")
    assert len(g.query_selector_all(".win.on .rv")) == 2
    shot("versions")
    overflow("versions panel")
    click(".win.on .rv >> nth=1")
    g.wait_for_selector("dialog[open] .rv-diff .now:has-text('second line')")
    shot("version-diff")
    overflow("version dialog")
    dlg(None, "Restore this version")
    wait(lambda: read(p) == "# Plan\n\nfirst line\n", what="restored file")
    wait(lambda: "second line" not in ed_text(), what="restored editor")
    revs = api("GET", "/api/revisions?path=" + p)["items"]
    texts = [api("GET", "/api/revisions/text?path=%s&id=%d" % (p, r["id"]))["text"] for r in revs]
    assert "# Plan\n\nfirst line\nsecond line" in texts, texts


@step("documents: a change from the terminal is never overwritten")
def _():
    p = W + "/clash.md"
    write(p, "original\n")
    app("docs", {"path": p, "view": "edit"})
    wait(lambda: "original" in ed_text(), what="text")
    terminal_write(p, "from the terminal\n")
    click(ED)
    g.keyboard.press("Control+End")
    g.keyboard.type("typed here")
    wait(lambda: "Changed on disk" in g.inner_text(".win.on .foot") or "from the terminal" in ed_text(), what="noticed")
    g.wait_for_timeout(1500)
    errors.clear()     # the refused save is an expected 409
    assert read(p) == "from the terminal\n"
    if "typed here" in ed_text():
        g.keyboard.press("Control+s")
        g.wait_for_selector("dialog[open] >> text=changed on disk")
        errors.clear()
        click("dialog[open] button:text-is('Compare')")
        g.wait_for_selector("dialog[open] .rv-diff .now:has-text('typed here')")
        shot("compare")
        click("dialog[open] button:text-is('Back')")
        click("dialog[open] button:text-is('Keep mine')")
        wait(lambda: "typed here" in read(p), what="mine kept")
        revs = api("GET", "/api/revisions?path=" + p)["items"]
        assert "from the terminal\n" in [api("GET", "/api/revisions/text?path=%s&id=%d" % (p, r["id"]))["text"] for r in revs], "the terminal's text is still there"
    errors.clear()


@step("documents: outline, tables, find and replace, picture, print, export")
def _():
    p = W + "/studio.md"
    api("POST", "/api/fs/mkdir", {"path": W + "/pics"})
    g.evaluate("""async f => { const s = atob('iVBORw0KGgoAAAANSUhEUgAAAAoAAAAKCAYAAACNMs+9AAAAFUlEQVR42mNk+M9Qz0AEYBxVSF+FABJADveWkH6oAAAAAElFTkSuQmCC'), b = Uint8Array.from(s, c => c.charCodeAt(0)); await fetch('/api/fs/upload?folder=' + encodeURIComponent(f) + '&name=red%20dot.png', {method: 'PUT', body: b, headers: {'X-Pocket': localStorage.getItem('pos.key')}}); }""", W + "/pics")
    write(p, "# One\n\ntext apple\n\n## Two\n\napple again\n" + "\nline\n" * 60 + "\n## Far away\n\nend\n")
    app("docs", {"path": p, "view": "edit"})
    wait(lambda: "apple" in ed_text(), what="text")
    click(".win.on [aria-label='Outline and versions']")
    click(".win.on .ed-panel .ol:has-text('Far away')")
    wait(lambda: "Far away" in ed_text(), what="scrolled to the heading")
    if g.is_visible(".win.on .ed-panel"):
        click(".win.on [aria-label='Close panel']")
    click(ED)
    g.keyboard.press("Control+End")
    click(".win.on .fmt [aria-label='Table']")
    dlg(None, "Insert")
    wait(lambda: "Column 3" in read(p), what="table saved")
    g.keyboard.type("A1")
    click(".win.on .fmt [aria-label='Table']")
    menu("Add column to the right")
    click(".win.on .fmt [aria-label='Table']")
    shot("table-menu")
    menu("Add row below")
    wait(lambda: re.search(r"\| A1Column 1 +\|     \| Column 2|\| A1Column 1 \| +\| Column 2", read(p)), what="new column")
    assert read(p).count("\n|") == 6, read(p)[-400:]
    click(".win.on .fmt [aria-label='Insert picture']")
    menu("From Files")
    click("dialog[open] .pick button:has-text('pics')")
    click("dialog[open] .pick button:has-text('red dot.png')")
    wait(lambda: "![red dot](pics/red%20dot.png)" in read(p), what="relative picture link")
    click(".win.on .fmt [aria-label='Find and replace']")
    g.fill(".win.on .cm-search [name=search]", "apple")
    g.fill(".win.on .cm-search [name=replace]", "pear")
    shot("find")
    click(".win.on .cm-search [name=replaceAll]")
    wait(lambda: "pear again" in read(p) and "apple" not in read(p), what="replaced")
    # print: only the document, on white
    g.evaluate("window.print = () => { window.printed = document.title; }")
    click(".win.on [aria-label='Document menu']")
    menu("Export or print")
    menu("Print or save as PDF")
    wait(lambda: g.evaluate("window.printed") == "studio", what="print call")
    g.emulate_media(media="print")
    st = g.evaluate("""() => { const r = document.getElementById('print-root'), i = r.querySelector('img'); return [getComputedStyle(r).display, getComputedStyle(document.getElementById('root')).display, r.offsetHeight > 900, i.naturalWidth, getComputedStyle(document.body).overflow, r.querySelectorAll('script,style').length]; }""")
    if SHOTS:
        g.pdf(path="%s/%s-print.pdf" % (SHOTS, MODE))
    g.emulate_media(media="screen")
    assert st == ["block", "none", True, 10, "visible", 0], st
    g.evaluate("dispatchEvent(new Event('afterprint'))")
    assert g.evaluate("document.body.classList.contains('printing')") is False
    for label, ext, want in (("Web page (HTML)", ".html", "data:image/png"), ("Plain text", ".txt", "pear again"), ("Markdown", ".md", "## Far away")):
        click(".win.on [aria-label='Document menu']")
        menu("Export or print")
        with g.expect_download() as d:
            menu(label)
        assert d.value.suggested_filename == "studio" + ext, d.value.suggested_filename
        assert want in open(d.value.path(), encoding="utf-8").read(), label


@step("documents: front matter stays out of the preview, templates open")
def _():
    p = W + "/fm.md"
    write(p, "---\ntitle: secret meta\n---\n\n# Shown\n")
    app("docs", {"path": p, "view": "preview"})
    g.wait_for_selector(".win.on .md h1:has-text('Shown')")
    assert "secret meta" not in g.inner_text(".win.on .md")
    app("docs", {"create": True})
    g.wait_for_selector("dialog[open]")
    g.select_option("dialog[open] select", "meeting")
    dlg("Sync " + run, "Create")
    q = HOME + "/Documents/Meetings/Sync %s.md" % run
    wait(lambda: "## Decisions" in (read(q) or ""), what="template")
    errors.clear()
    wait(lambda: "Sync" in g.inner_text(".win.on .doc-name"), what="opened")
    api("POST", "/api/fs/trash", {"path": q})


# -- notes
@step("notes: link two notes with completion, backlinks, create from a link")
def _():
    a, b = note("Alpha " + run, "# Alpha %s\n\nstart #proj%s\n" % (run, run)), note("Beta " + run, "# Beta\n\nplain\n")
    app("notes", {"path": a, "view": "edit"})
    wait(lambda: "start" in ed_text(), what="note text")
    click(ED)
    g.keyboard.press("Control+End")
    g.keyboard.type("see [[Beta")
    g.wait_for_selector(".cm-tooltip-autocomplete li:has-text('Beta %s')" % run)
    shot("complete")
    g.wait_for_timeout(200)
    g.keyboard.press("Enter")
    g.keyboard.type(" and [[Gamma %s" % run)
    g.keyboard.press("Escape")
    wait(lambda: "[[Beta %s]] and [[Gamma %s]]" % (run, run) in read(a), what="links saved")
    click(".win.on [aria-label='Outline and versions']")
    g.wait_for_selector(".win.on .ed-panel .bk:has-text('Gamma')")
    shot("links")
    overflow("links panel")
    click(".win.on .ed-panel .bk:has-text('Beta')")
    wait(lambda: "plain" in ed_text(), what="followed link")
    if not g.is_visible(".win.on .ed-panel"):
        click(".win.on [aria-label='Outline and versions']")
    click(".win.on .ed-panel .bk:has-text('Alpha')")
    wait(lambda: "start" in ed_text(), what="followed backlink")
    if g.is_visible(".win.on .ed-panel"):
        click(".win.on [aria-label='Close panel']")
    click(".win.on [aria-label='Notes menu']")
    menu("Preview")
    g.wait_for_selector(".win.on .md a.wiki.new:has-text('Gamma')")
    shot("note-preview")
    click(".win.on .md a.wiki.new:has-text('Gamma')")
    dlg(None, "Create note")
    wait(lambda: "# Gamma" in (read("%s/Gamma %s.md" % (N, run)) or ""), what="created note")
    errors.clear()
    assert api("GET", "/api/notes/info?path=%s/Gamma %s.md" % (N, run))["backlinks"][0]["count"] == 1
    assert read(b) == "# Beta\n\nplain\n"


@step("notes: rename updates links, also in the open note")
def _():
    a = "%s/Alpha %s.md" % (N, run)
    app("notes", {"path": a, "view": "edit"})
    wait(lambda: "[[Beta" in ed_text(), what="note")
    late = note("Late " + run, "[[beta %s|the b note]]\n" % run)      # written in the terminal meanwhile
    list_open()
    g.fill(".win.on .docs-side input", "beta " + run)
    g.wait_for_selector(".win.on .nt:has-text('Beta')")
    g.evaluate("""() => { const b = [...document.querySelectorAll('.win.on .nt')].find(x => x.querySelector('span').textContent.trim() === 'Beta'); const r = b.getBoundingClientRect(); b.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: r.x + 30, clientY: r.y + 10})); }""")
    menu("Rename")
    g.wait_for_selector("dialog[open] >> text=Update all 2 links")
    shot("rename")
    overflow("rename dialog")
    dlg("Bravo " + run, "Rename")
    wait(lambda: "[[Bravo %s]]" % run in read(a), what="link updated")
    wait(lambda: read(late) == "[[Bravo %s|the b note]]\n" % run, what="the other note updated")
    wait(lambda: "[[Bravo" in g.evaluate("document.querySelector('.win.on .cm-content').textContent"), what="open note shows it")
    assert "[[Gamma" in read(a), "the rest is untouched"
    if g.is_visible(".win.on .docs-side") and g.query_selector(".win.narrow"):
        click(".win.on .bar button >> nth=0")
    click(ED)
    g.keyboard.press("Control+End")
    g.keyboard.type(" still saves")
    wait(lambda: "still saves" in read(a), what="saving goes on")


@step("notes: search, tags, favourite, daily note and quick capture")
def _():
    app("notes")
    list_open()
    g.fill(".win.on .docs-side input", "#proj" + run)
    g.wait_for_selector(".win.on .nt:has-text('Alpha')")
    g.fill(".win.on .docs-side input", "")
    click(".win.on .docs-side .seg button:text-is('Tags')")
    click(".win.on .chip:has-text('proj%s')" % run)
    click(".win.on .nt:has-text('Alpha')")
    wait(lambda: "Alpha" in ed_text(), what="opened from tag")
    click(".win.on [aria-label='Favourite']")
    wait(lambda: any(i["fav"] for i in api("GET", "/api/notes")["items"]), what="favourite saved")
    list_open()
    shot("notes-list")
    overflow("notes list")
    if g.query_selector(".win.narrow"):
        click(".win.on .bar button >> nth=0")
    click(".win.on [aria-label='Quick capture']")
    g.fill("dialog[open] textarea", "remember " + run)
    shot("capture")
    dlg(None, "Save")
    wait(lambda: run in (read(N + "/Inbox.md") or ""), what="captured")
    click(".win.on [aria-label='Notes menu']")
    menu("Today’s note")
    today = g.evaluate("(() => { const d = new Date(); return [d.getFullYear(), String(d.getMonth() + 1).padStart(2, '0'), String(d.getDate()).padStart(2, '0')].join('-'); })()")
    wait(lambda: today in (read("%s/Daily/%s.md" % (N, today)) or ""), what="daily note")
    errors.clear()


@step("notes: hostile text stays text")
def _():
    p = note("Bad " + run, "# <img src=x onerror=window.bad=1>\n\n[[<img src=x onerror=window.bad=1>]] #<b [[a|<script>window.bad=1</script>]]\n\n[x](javascript:window.bad=1)\n")
    app("notes", {"path": p, "view": "preview"})
    g.wait_for_selector(".win.on .md")
    click(".win.on [aria-label='Outline and versions']")
    g.wait_for_timeout(800)
    assert not g.evaluate("!!window.bad || !!document.querySelector('.md script, .md [onerror], .ed-panel img')")
    errors.clear()
    api("POST", "/api/fs/trash", {"path": p})


@step("notes: one-file export links the notes together")
def _():
    app("notes")
    wait(lambda: g.query_selector(".win.on .docs-side .nt") or g.query_selector(".win.on .doc-name"), what="list")
    g.wait_for_timeout(500)
    click(".win.on [aria-label='Notes menu']")
    menu("Export all notes")
    with g.expect_download() as d:
        menu("One web page")
    s = open(d.value.path(), encoding="utf-8").read()
    assert re.search(r'<a href="#n\d+">Bravo %s</a>' % run, s), s[:300]
    for n in ("Alpha", "Bravo", "Gamma", "Late"):
        api("POST", "/api/fs/trash", {"path": "%s/%s %s.md" % (N, n, run)})


# -- planner
@step("planner: quick add with preview, finish, undo")
def _():
    clear_tasks()
    app("tasks")
    g.fill(".win.on input[aria-label='New task']", "Call Sam %s tomorrow 3pm !high #home" % run)
    g.wait_for_selector(".win.on .pl-chip:has-text('High priority')")
    shot("quick-add")
    click(".win.on [aria-label='Keep “#home” as text']")
    click(".win.on .btn:text-is('Add')")
    t = wait(lambda: tasks(), what="task")[0]
    assert (t["title"], t["time"], t["priority"], t["tags"]) == ("Call Sam %s #home" % run, "15:00", "high", []), t
    g.fill(".win.on input[aria-label='New task']", "Read")
    click(".win.on .btn:text-is('Add')")
    click(".win.on [aria-label='Done: Read']")
    wait(lambda: [x for x in tasks() if x["title"] == "Read" and x["done"]], what="done")
    g.wait_for_selector(".win.on .pl-top:has-text('1 of 1 done')")
    click(".win.on [aria-label='Done: Read']")
    g.wait_for_selector(".win.on .pl-top:has-text('0 of 1 done')")


@step("planner: edit every field, steps, repeat makes one next task")
def _():
    clear_tasks()
    pid = api("POST", "/api/projects/create", {"name": "Garden " + run, "template": "general"})["id"]
    api("POST", "/api/tasks/save", {"title": "Rent " + run})      # as the dashboard or the terminal would
    app("tasks")
    click(".win.on [aria-label='Edit: Rent %s']" % run)
    g.wait_for_selector("dialog[open]")
    f = "dialog[open] .field:has(> span:text-is('%s')) "
    g.fill(f % "Due" + "input", "2027-01-31")
    g.fill(f % "Time" + "input", "09:30")
    g.fill(f % "Estimate" + "input", "20")
    g.fill(f % "Tags" + "input", "money #flat")
    g.select_option(f % "Project" + "select", label="Garden " + run)
    g.select_option(f % "Repeats" + "select", "monthly")
    assert g.input_value(f % "Day of the month" + "input") == "31"
    g.fill("dialog[open] [aria-label='Add a step']", "transfer")
    g.keyboard.press("Enter")
    g.fill("dialog[open] [aria-label='Add a step']", "file receipt")
    g.fill(f % "Notes" + "textarea", "iban is in the folder")
    shot("edit")
    overflow("task dialog")
    dlg(None, "Save")
    t = wait(lambda: [x for x in tasks() if x["due"]], what="saved")[0]
    assert (t["due"], t["time"], t["minutes"], t["tags"], t["project"], [i["title"] for i in t["items"]], t["repeat"]) == ("2027-01-31", "09:30", 20, ["money", "flat"], pid, ["transfer", "file receipt"], {"kind": "monthly", "day": 31}), t
    click(".win.on .side button:has-text('Upcoming')")
    click(".win.on [aria-label='Done: Rent %s']" % run)
    g.wait_for_selector(".win.on .task:not(.done):has-text('Rent')")
    live = [x for x in tasks() if not x["done"]]
    assert [x["due"] for x in live] == ["2027-02-28"], live
    click(".win.on .side button:has-text('All')")
    g.wait_for_selector(".win.on .pl-proj button:has-text('1 of 2 done')")
    shot("all")
    click(".win.on .side button:has-text('Finished')")
    g.wait_for_selector(".win.on .task.done")
    click(".win.on [aria-label='Done: Rent %s']" % run)
    wait(lambda: len(tasks()) == 1 and tasks()[0]["due"] == "2027-01-31", what="unticking removes the unused copy")
    api("POST", "/api/projects/remove", {"id": pid})


@step("planner: calendar, tap a day to add")
def _():
    clear_tasks()
    api("POST", "/api/planner/save", {"title": "Bins " + run, "due": "2027-01-31", "repeat": {"kind": "monthly", "day": 31}})
    app("tasks", {"view": "calendar"})
    g.wait_for_selector(".win.on .pl-g")
    for _ in range(240):
        if g.query_selector(".win.on [data-day='2027-02-14']:not(.out)"):
            break
        cur = g.inner_text(".win.on .pl-cb h2")
        y = int(re.search(r"\d{4}", cur).group())
        m = time.strptime(cur.split()[0][:3], "%b").tm_mon
        click(".win.on [aria-label='%s month']" % ("Next" if (y, m) < (2027, 2) else "Previous"))
        wait(lambda: g.inner_text(".win.on .pl-cb h2") != cur, what="month change")
    click(".win.on [data-day='2027-02-14']")
    g.fill(".win.on input[aria-label='New task']", "Flowers " + run)
    g.wait_for_selector(".win.on .pl-chip")
    click(".win.on .btn:text-is('Add')")
    wait(lambda: any(t["due"] == "2027-02-14" for t in tasks()), what="added on that day")
    g.wait_for_selector(".win.on .pl-day .task:has-text('Flowers')")
    shot("month")
    overflow("month")
    click(".win.on [data-day='2027-02-28']")
    g.wait_for_selector(".win.on .pl-later:has-text('Bins')")
    click(".win.on .pl-cb .seg button:text-is('Week')")
    g.wait_for_selector(".win.on .pl-cal.week")
    shot("week")
    overflow("week")


@step("planner: plan the day with buttons and by dragging")
def _():
    clear_tasks()
    ids = [api("POST", "/api/planner/save", {"title": "Job %s" % x, "minutes": 30, "due": "2020-01-01" if x == "A" else ""})["id"] for x in "ABCD"]
    app("tasks", {"view": "today"})
    click(".win.on .task:has-text('Job B') [aria-label='Plan for today']")
    g.wait_for_selector(".win.on [data-zone=plan] .task:has-text('Job B')")
    click(".win.on .task:has-text('Job C') [aria-label='Plan for today']")
    g.wait_for_selector(".win.on [data-zone=plan] .task:has-text('Job C')")
    shot("today")
    overflow("today")

    def drag(title, to):
        g.evaluate("t => [...document.querySelectorAll('.win.on .task')].find(x => x.textContent.includes(t)).scrollIntoView({block: 'nearest'})", title)
        a = g.query_selector(".win.on .task:has-text('%s') .pl-grab" % title).bounding_box()
        b = g.query_selector(to).bounding_box()
        g.mouse.move(a["x"] + 12, a["y"] + 20)
        g.mouse.down()
        g.mouse.move(b["x"] + 40, b["y"] + 3, steps=6)
        g.mouse.move(b["x"] + 40, b["y"] + 4)
        g.mouse.up()
    order = lambda: [t["title"][-1] for t in sorted((t for t in tasks() if t["plan"]), key=lambda t: t["pos"])]     # noqa: E731
    assert order() == ["B", "C"], order()
    drag("Job C", ".win.on [data-zone=plan] .task:has-text('Job B')")
    wait(lambda: order() == ["C", "B"], what="reordered")
    if MODE != "landscape":       # there the two parts are not on screen together; the button does it
        g.wait_for_timeout(300)
        drag("Job A", ".win.on [data-zone=plan] .task:has-text('Job B')")
        wait(lambda: order() == ["C", "A", "B"], what="dragged into the plan")
    click(".win.on [data-zone=plan] .task:has-text('Job B') [aria-label='Task menu']")
    menu("Take off today’s plan")
    wait(lambda: "B" not in order(), what="taken off")
    assert ids


@step("planner: a reminder appears once, also with two windows open")
def _():
    clear_tasks()
    api("POST", "/api/planner/save", {"title": "Ring " + run, "due": "2026-01-01", "time": "08:00", "now": "2025-12-31T08:00"})
    p2 = c.new_page()
    p2.goto(URL)
    p2.wait_for_selector("#os")
    js = """async () => { const base = document.querySelector('script[type=module]').src.replace('main.js', ''); (await import(base + 'apps/planner.js')).startReminders(); await new Promise(r => setTimeout(r, 1500)); return document.querySelectorAll('.toast').length; }"""
    g.evaluate("document.querySelectorAll('.toast').forEach(x => x.remove())")
    n = p2.evaluate(js)
    p2.close()
    g.reload()
    g.wait_for_selector("#os")
    m = g.evaluate(js)
    assert (n, m) == (1, 0), (n, m)
    assert api("GET", "/api/planner/reminders")["items"] == []
    clear_tasks()


@step("planner: text typed while the last task is still saving stays, and Add tapped twice adds once")
def _():
    clear_tasks()
    app("tasks")
    box = ".win.on input[aria-label='New task']"
    g.route("**/api/tasks/save", lambda r: (__import__("time").sleep(1), r.continue_()))
    g.fill(box, "First")
    g.evaluate("() => { const b = [...document.querySelectorAll('.win.on .btn')].find(x => x.textContent.trim() === 'Add'); b.click(); b.click(); }")
    g.fill(box, "Second")
    g.wait_for_timeout(1800)
    assert g.input_value(box) == "Second"
    g.unroute("**/api/tasks/save")
    click(".win.on .btn:text-is('Add')")
    wait(lambda: sorted(t["title"] for t in tasks()) == ["First", "Second"], what="both, once")
