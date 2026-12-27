"""Browser steps for Security Lab, Investigations and Learning Lab. Offline: the servers run in this process."""
import base64
import re
import time

from e2e_lib import *  # noqa: F403
from t_security import CERT, KEY, Dns, Web, ssl

OVER = """() => { const w = document.querySelector('.win.on'), R = w.getBoundingClientRect(), bad = []; for (const e of w.querySelectorAll('button,input,select,textarea,h2,h3,p,pre,td,b,small')) { const r = e.getBoundingClientRect(); if (!r.width || r.right <= R.right + 1 && r.left >= R.left - 1) continue; let p = e.parentElement, ok = false; while (p && p !== w) { const o = getComputedStyle(p).overflowX; if ((o === 'auto' || o === 'scroll') && !p.classList.contains('page')) { ok = true; break; } p = p.parentElement; } if (!ok) bad.push(e.tagName + '.' + e.className + ':' + (e.title || e.textContent).slice(0, 30)); } const pg = w.querySelector('.page'); if (pg && pg.scrollWidth > pg.clientWidth + 1) bad.push('page scrolls sideways by ' + (pg.scrollWidth - pg.clientWidth)); return bad; }"""
SMALL = """() => [...document.querySelectorAll('.win.on .page button')].filter(b => { const r = b.getBoundingClientRect(); return r.width && r.height < 34 && !b.closest('.seg'); }).map(b => b.textContent.slice(0, 20) + ' ' + b.getBoundingClientRect().height)"""
web = Web({"/": b"HTTP/1.1 200 OK\r\nServer: toy/1.0.1\r\nX-Html: <img src=x onerror=alert(1)>\r\nContent-Length: 0\r\n\r\n", "/go": b"HTTP/1.1 301 Moved\r\nLocation: /\r\nContent-Length: 0\r\n\r\n"})
dns = Dns()


def shot(n):
    if SHOTS:
        g.screenshot(path="%s/%s-sec-%s.png" % (SHOTS, MODE, n))


def look(n):
    over = g.evaluate(OVER)
    small = g.evaluate(SMALL)
    shot(n)
    assert not over, (n, over[:5])
    assert not small, (n, small[:5])


def tool(name, **p):
    app("seclab", dict(p, tool=name))
    g.wait_for_selector(".win.on .lab .tool")


def text():
    return g.inner_text(".win.on .page")


def press(label):
    click(".win.on .page .btn:has-text('%s') >> nth=0" % label)


def fld(label, value):
    g.fill(".win.on .page .field:has(> span:text-is('%s')) :is(input,textarea)" % label, value)


def pick(folder, name):
    """Use the file chooser the way a person does."""
    g.wait_for_selector("dialog[open] .pick button")
    for part in folder:
        click("dialog[open] .pick button:text-is('%s')" % part)
        g.wait_for_timeout(300)
    click("dialog[open] .pick button:text-is('%s')" % name)


@step("security lab: menu, every tool opens and fits")
def _():
    app("seclab")
    g.wait_for_selector(".win.on .act:has-text('DNS lookup')")
    assert g.eval_on_selector_all(".win.on .act", "x => x.length") == 18
    look("menu")
    for t in ("device", "dns", "domain", "connection", "ports", "headers", "cert", "url", "password", "generate", "hash", "encode", "jwt", "encrypt", "file", "log", "check", "activity"):
        tool(t)
        g.wait_for_timeout(500)
        look("tool-" + t)


@step("network tools against local servers")
def _():
    tool("dns")
    click(".win.on summary")
    fld("Ask this server", "127.0.0.1:%d" % dns.port)
    fld("Name or address", "www.pocket.test")
    press("Look up")
    wait(lambda: "192.0.2.7" in text() and "web.pocket.test" in text(), what="records")
    g.select_option(".win.on .page select", "TXT")
    press("Look up")
    wait(lambda: "v=spf1 -all<b>" in text(), what="TXT shown as text")
    look("dns-result")
    fld("Ask this server", "")
    press("Look up")
    tool("ports")
    fld("Host", "127.0.0.1")
    fld("Ports", "%d, 1" % web.port)
    press("Check ports")
    wait(lambda: "Open" in text() and "Closed" in text(), what="ports")
    look("ports-result")
    fld("Host", "1.1.1.1")
    press("Check ports")
    g.wait_for_selector("dialog[open] >> text=Is this your own server")
    shot("ports-ask")
    dlg(None, "Cancel")
    wait(lambda: "Nothing was checked" in text(), what="declined")
    errors.clear()      # the refusal and the unreachable resolver log errors, as they should
    tool("connection")
    fld("Host", "127.0.0.1")
    fld("Port", str(web.port))
    press("Test")
    wait(lambda: "ms on average" in text(), what="timing")
    look("connection-result")
    tool("headers")
    fld("Web address", "http://127.0.0.1:%d/go" % web.port)
    press("Inspect")
    wait(lambda: "Redirects: 1" in text() and "Content-Security-Policy" in text(), what="headers")
    click(".win.on summary:has-text('headers')")
    assert "<img src=x" in text() and not g.query_selector(".win.on .page img")
    look("headers-result")
    tool("activity")
    wait(lambda: "Port check: 127.0.0.1" in text(), what="activity")
    look("activity-result")


@step("certificate: pasted, and from a self-signed server")
def _():
    tool("cert")
    click(".win.on summary")
    fld("Certificate", CERT)
    press("Read it")
    wait(lambda: "*.pocket.test" in text() and "P-256" in text(), what="certificate")
    look("cert-pasted")
    if ssl:
        import os
        import tempfile
        d = tempfile.mkdtemp()
        for n, t in (("c", CERT), ("k", KEY)):
            with open(os.path.join(d, n), "w") as f:
                f.write(t)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(os.path.join(d, "c"), os.path.join(d, "k"))
        s = Web({}, ctx)
        fld("Host", "localhost")
        fld("Port", str(s.port))
        press("Inspect")
        wait(lambda: "no ssl module" in text() or "Not trusted" in text() and "self-signed" in text(), what="explanation")      # a Python without it says so
        g.evaluate("document.querySelector('.win.on .page').scrollTop = 0")
        look("cert-server")
        s.close()
        errors.clear()        # a Python without ssl answers 501


@step("analyse a suspicious link and keep it in a new case")
def _():
    global case
    tool("url")
    fld("Web address", "http://paypal.com@xn--pypal-4ve.example:8080/login.exe?utm_source=x&next=https://evil.example&token=abc")
    press("Analyse")
    wait(lambda: "Text before an @ sign" in text() and "Mixed alphabets" in text() and "Looks like paypal" in text(), what="findings")
    look("url-result")
    press("Add to case")
    g.wait_for_selector("dialog[open]")
    dlg("Odd message " + run, "Create case")
    g.wait_for_selector("dialog[open] >> text=Saved as collected automatically by URL analysis")
    g.fill("dialog[open] textarea", "arrived by email")
    shot("add-to-case")
    dlg(None, "Add")
    click(".toast button:text-is('Open case')")
    wait(lambda: "Collected by URL analysis" in text(), what="entry in the case")
    case = [c for c in api("GET", "/api/cases")["items"] if run in c["title"]][0]
    look("case-with-result")


@step("passwords and generator stay in the browser")
def _():
    sent = []
    g.on("request", lambda r: sent.append((r.url, r.post_data or "")))
    tool("password")
    for pw, word in (("P@ssw0rd", "Very weak"), ("Christopher1987!", "eak"), ("elizabeth1990!", "eak"), ("Minnesota2024!", "eak"), ("Wobbegong1987!", "eak"), ("quiet-Otter-81-lamp-Vtq", "strong")):
        fld("Password", pw)
        wait(lambda: word.lower() in text().lower(), what=pw)
    look("password-result")
    assert not any("ssw0rd" in x[0] + x[1] or "Otter" in x[0] + x[1] for x in sent)
    tool("generate")
    a = g.inner_text(".win.on .gen")
    press("New one")
    assert len(a.split("-")) == 6 and g.inner_text(".win.on .gen") != a
    click(".win.on .seg button:has-text('Characters')")
    wait(lambda: len(g.inner_text(".win.on .gen")) == 20, what="characters")
    look("generator-result")


@step("hashes, encoding, tokens, encryption")
def _():
    tool("hash")
    fld("Text", "abc")
    press("Hash text")
    wait(lambda: "ba7816bf" in text(), what="hash")
    fld("Compare with", "BA7816BF8F01CFEA414140DE5DAE2223B00361A396177A9CB410FF61F20015AD  abc.txt")
    wait(lambda: "Matches SHA-256" in text(), what="match")
    look("hash-result")
    tool("encode")
    fld("Input", "grüß <b>")
    press("Encode")
    v = g.input_value(".win.on .page .field:has(> span:text-is('Result')) textarea")
    assert base64.b64decode(v).decode() == "grüß <b>"
    press("Use result as input")
    press("Decode")
    assert g.input_value(".win.on .page .field:has(> span:text-is('Result')) textarea") == "grüß <b>"
    tool("jwt")
    fld("Token", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIiwiZXhwIjoxMDAwfQ.xxxx")
    wait(lambda: "Expired" in text(), what="decoded")
    fld("Secret", "k")
    press("Check signature")
    wait(lambda: "does not fit" in text(), what="signature")
    look("jwt-result")
    tool("encrypt")
    fld("Text, or text encrypted here", "meet at noon")
    fld("Password", "pw")
    press("Encrypt")
    r = ".win.on .page .field:has(> span:text-is('Result')) textarea >> nth=0"
    wait(lambda: g.input_value(r).startswith("pos1."), what="encrypted")
    fld("Text, or text encrypted here", g.input_value(r))
    press("Decrypt")
    wait(lambda: g.input_value(r) == "meet at noon", what="decrypted")
    look("encrypt-result")


@step("file inspector and log analyser")
def _():
    api("POST", "/api/fs/write", {"path": W + "/invoice.pdf", "text": "#!/bin/sh\necho hi\n", "create": True})
    rows = ['203.0.113.9 - - [07/Mar/2026:10:%02d:%02d +0000] "GET /old%d HTTP/1.1" 404 10 "-" "zgrab"' % (i % 60, i, i) for i in range(30)] + ['192.0.2.%d - - [07/Mar/2026:1%d:00:00 +0000] "GET / HTTP/1.1" 200 10 "-" "Safari"' % (i % 5, i % 8) for i in range(60)] + ['203.0.113.9 - - [07/Mar/2026:10:59:00 +0000] "GET /?q=<script>alert(1)</script> HTTP/1.1" 200 10 "-" "zgrab"']
    api("POST", "/api/fs/write", {"path": W + "/access.log", "text": "\n".join(rows) + "\n", "create": True})
    tool("file")
    press("Choose a file")
    pick([run], "invoice.pdf")
    wait(lambda: "script for /bin/sh" in text(), what="inspection")
    look("file-result")
    tool("log")
    g.select_option(".win.on .page select", "file")
    pick([run], "access.log")
    wait(lambda: "Guessing addresses" in text() and "Timeline" in text(), what="analysis")
    look("log-result")
    assert not g.query_selector(".win.on .page script")
    g.evaluate("document.querySelector('.win.on .tl').scrollIntoView()")
    shot("log-timeline")
    click(".win.on .finding:has-text('Guessing addresses') .btn")
    wait(lambda: "30 matching lines" in text(), what="filtered lines")
    look("log-filtered")


@step("system check explains and links")
def _():
    tool("check")
    wait(lambda: "POCKET OS data is private" in text(), what="check")
    look("check-result")


@step("case: note, correction, indicator, event, evidence")
def _():
    app("cases", {"id": case["id"]})
    g.wait_for_selector(".win.on .ctabs")

    def add(kind):
        click(".win.on .case-h .btn:has-text('Add')")
        menu(kind)
        g.wait_for_selector("dialog[open]")
    add("Note")
    g.fill("dialog[open] textarea", "The link <b>looks</b> wrong.")
    dlg(None, "Add")
    wait(lambda: "looks</b> wrong" in text(), what="note as text")
    click(".win.on .entry:has-text('wrong') [aria-label='Entry menu']")
    menu("Correct")
    g.wait_for_selector("dialog[open]")
    g.fill("dialog[open] textarea", "The link copies a known name.")
    g.fill("dialog[open] .field:has-text('Reason') input", "clearer")
    dlg(None, "Save correction")
    wait(lambda: "1 earlier version" in text(), what="history")
    click(".win.on .entry summary")
    look("case-history")
    add("Indicator")
    g.fill("dialog[open] input", "hxxps://Evil[.]example/a")
    dlg(None, "Add")
    wait(lambda: "https://evil.example/a" in text(), what="normalised")
    add("Timeline event")
    g.fill("dialog[open] textarea", "Message arrived")
    g.fill("dialog[open] input[type=datetime-local]", "2026-07-07T10:00")
    g.fill("dialog[open] .field:has-text('Time zone') input", "America/Chicago")
    shot("event-dialog")
    dlg(None, "Add")
    wait(lambda: "2026-07-07 15:00:00 UTC" in text(), what="summer time offset")
    click(".win.on .case-h .btn:has-text('Add')")
    menu("Evidence file")
    pick([run], "invoice.pdf")
    g.wait_for_selector("dialog[open] >> text=A copy goes into the case folder")
    dlg(None, "Copy into the case")
    wait(lambda: "SHA-256" in text(), what="evidence")
    click(".win.on .ctabs button:has-text('Overview')")
    click(".win.on .act:has-text('Verify integrity')")
    wait(lambda: "Unchanged since it was collected" in text(), what="verified")
    look("case-evidence")
    for t in ("Timeline", "Indicators", "Notes", "Tool results", "Activity", "Overview"):
        click(".win.on .ctabs button:has-text('%s')" % t)
        g.wait_for_timeout(150)
        look("case-" + t.replace(" ", "-"))


@step("case: reports and ZIP")
def _():
    app("cases", {"id": case["id"]})
    for label, end in (("Report to print", ".html"), ("Report as Markdown", ".md"), ("ZIP of everything", ".zip")):
        click(".win.on .act:has-text('%s')" % label)
        wait(lambda: g.query_selector(".win.on .pitem .fn:has-text('%s')" % end), what=end)
    look("case-exports")
    ex = api("GET", "/api/cases/get?id=%d" % case["id"])["exports"]
    name = next(e["name"] for e in ex if e["name"].endswith(".html"))
    p = c.new_page()
    p.goto(URL + "/api/cases/view?id=%d&name=%s" % (case["id"], name))
    body = p.inner_text("body")
    assert "Entered by you" in body and "Collected automatically by URL analysis" in body and "Matches the recorded SHA-256" in body
    if SHOTS:
        p.screenshot(path="%s/%s-sec-report.png" % (SHOTS, MODE), full_page=True)
    p.close()
    app("cases")
    click(".win.on [aria-label='All cases']")
    g.wait_for_selector(".win.on .pitem:has-text('Odd message')")
    look("case-list")


@step("learning lab: lessons fit, a question gives a hint and an explanation")
def _():
    app("learn")
    g.wait_for_selector(".win.on .page-h")
    look("learn-home")
    ids = g.evaluate("async () => (await import(document.querySelector('script[src*=\"main.js\"]').src.replace('main.js', 'lab/lessons.js'))).LESSONS.map(l => l.id)")
    assert 14 <= len(ids) <= 20, len(ids)
    for i in ids:
        app("learn", {"lesson": i})
        g.wait_for_selector(".win.on .lesson-end")
        g.wait_for_timeout(350)
        look("lesson-" + i)
    app("learn", {"lesson": "ports"})
    g.wait_for_selector(".win.on .opt")
    click(".win.on .opt:has-text('switched off')")
    wait(lambda: "Hint:" in text(), what="hint")
    click(".win.on .opt:has-text('is reachable, but nothing')")
    wait(lambda: "Silence would mean" in text(), what="explanation")
    wait(lambda: api("GET", "/api/learn/progress")["items"].get("ports/refused", {}).get("solved"), what="saved")
    wait(lambda: "1 exercise left" in text(), what="counter")
    g.evaluate("document.querySelector('.win.on .opt.yes').scrollIntoView({block: 'center'})")
    look("lesson-answered")


@step("learning lab: a terminal exercise in a real shell")
def _():
    app("learn", {"lesson": "files"})
    press("Start the exercise")
    wait(lambda: g.query_selector(".win.on .app-terminal .xterm-rows"), what="terminal")
    g.wait_for_timeout(1200)
    g.focus(".win.on .xterm-helper-textarea")
    g.keyboard.type("mkdir reports; cp $(find . -name '.*.txt') reports/found.txt; ls reports\n")
    wait(lambda: "\nfound.txt" in term_text(), what="command ran")
    shot("exercise-terminal")
    app("learn")
    press("Check my work")
    wait(lambda: "Exercise solved" in text(), what="solved")
    look("exercise-solved")


@step("learning lab: a log challenge with the analyser")
def _():
    app("learn", {"lesson": "weblog"})
    press("Start the challenge")
    g.wait_for_selector(".win.on .q")
    log = g.inner_text(".win.on .log")
    ip = re.search(r"^(\S+) .*zgrab", log, re.M).group(1)
    press("Open in Log analyser")
    wait(lambda: "Security scanners" in text() and ip in text(), what="analyser")
    app("learn")
    mine = [x for x in log.splitlines() if x.startswith(ip + " ")]
    leak = next(x.split('"')[1].split()[1] for x in mine if '" 200 ' in x)
    for q, v in (("looking for weak spots", ip), ("answered with 404", str(len(mine) - 1)), ("status 200", "wrong")):
        g.fill(".win.on .q:has-text('%s') input" % q, v)
    press("Check answers")
    wait(lambda: "Not yet" in text() and text().count("Correct") == 2, what="partly right")
    g.fill(".win.on .q:has-text('status 200') input", leak)
    press("Check answers")
    wait(lambda: text().count("Correct") == 3, what="all right")
    look("log-challenge")


@step("learning lab: the simulations show the hole and the repair")
def _():
    app("learn", {"lesson": "sqli"})
    press("Hint")
    press("Sign in")
    wait(lambda: "Signed in as admin" in text(), what="bypass")
    look("sim-sql")
    click(".win.on .seg button:has-text('Repaired')")
    press("Sign in")
    wait(lambda: "Refused" in text(), what="repaired")
    app("learn", {"lesson": "xss"})
    press("Hint")
    press("Post the comment")
    wait(lambda: "onerror attribute runs script" in text(), what="explained")
    assert not g.query_selector(".win.on .page img[src=x]")
    look("sim-xss")
    app("learn", {"lesson": "access"})
    fld("Order number", "103")
    press("Send request")
    wait(lambda: "That is not your order" in text(), what="leak")
    look("sim-idor")
    app("learn", {"lesson": "passwords"})
    fld("Guess", "sunshine")
    press("Compare the guess")
    wait(lambda: "One guess, 2 accounts" in text(), what="shared hash")
    look("sim-hash")


if not touch:
    @step("light theme has readable colours")
    def _():
        g.evaluate("document.documentElement.dataset.theme = 'light'")
        tool("url")
        fld("Web address", "http://paypa1.com/?utm_source=x")
        press("Analyse")
        wait(lambda: "Looks like paypal" in text(), what="findings")
        look("light-url")
        app("learn", {"lesson": "sqli"})
        g.wait_for_timeout(400)
        look("light-learn")
        g.evaluate("delete document.documentElement.dataset.theme")

web.close()
dns.close()
time.sleep(0)
