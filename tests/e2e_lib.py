"""Shared browser-test helpers (developer machine only; needs Playwright and Chrome).

  python3 tests/e2e.py URL PIN_FILE [desk|portrait|landscape] [area ...]

Drives the desktop like a person would and checks the results through the API.
The backend may be anywhere, including inside iSH.
"""
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright

URL, PIN, MODE = sys.argv[1].rstrip("/"), sys.argv[2], (sys.argv[3] if len(sys.argv) > 3 else "desk")
SHOTS = os.environ.get("SHOTS")
CTX = {"desk": dict(viewport={"width": 1180, "height": 760}),
       "portrait": dict(viewport={"width": 390, "height": 760}, has_touch=True, is_mobile=True, device_scale_factor=2),
       "landscape": dict(viewport={"width": 844, "height": 370}, has_touch=True, is_mobile=True, device_scale_factor=2)}[MODE]
touch = MODE != "desk"
results, errors = [], []
run = "e2e%d" % (time.time() % 100000)

pw = sync_playwright().start()
b = pw.chromium.launch(args=["--no-sandbox", "--disable-site-isolation-trials", "--disable-features=IsolateSandboxedIframes,IsolateOrigins,site-per-process"], executable_path=os.environ.get("CHROME") or None)
c = b.new_context(**CTX, accept_downloads=True)
g = c.new_page()
g.set_default_timeout(20000)
g.on("pageerror", lambda e: errors.append("page error: %s" % e))
g.on("console", lambda m: errors.append(m.text + " " + str((m.location or {}).get("url", ""))) if m.type == "error" and not ("404" in m.text and "/api/fs/read?" in str((m.location or {}).get("url", ""))) else None)


def click(sel, **k):
    (g.tap if touch else g.click)(sel, **k)


def api(method, path, body=None):
    return g.evaluate("""async ([m,p,b]) => { const r = await fetch(p, {method:m, headers:{'X-Pocket':localStorage.getItem('pos.key'),'Content-Type':'application/json'}, body: b ? JSON.stringify(b) : undefined}); return r.json(); }""", [method, path, body])


def read(path):
    return api("GET", "/api/fs/read?path=" + path).get("text")


def app(name, params="{}"):
    g.evaluate("([a,p]) => { pocket.openApp(a, p); }", [name, eval(params) if isinstance(params, str) else params])


SLOW = float(os.environ.get("SLOW") or 1)       # 3 when the backend runs in an emulator on a busy computer
g.set_default_timeout(20000 * SLOW)


def wait(fn, secs=25, what=""):
    secs *= SLOW
    end = time.time() + secs
    while time.time() < end:
        v = fn()
        if v:
            return v
        g.wait_for_timeout(150)
    raise AssertionError("timed out: " + what)


def term_text():
    return g.evaluate("() => [...document.querySelectorAll('.win.on .xt')].filter(x => x.style.display !== 'none').map(x => [...x.querySelectorAll('.xterm-rows > div')].map(d => d.textContent).join('\\n')).join('')")


def menu(label):
    click(".menu button:has-text('%s')" % label)


def dlg(value=None, button=None):
    g.wait_for_selector("dialog[open]")
    if value is not None:
        g.fill("dialog[open] input:not([type=checkbox])", value)
    click("dialog[open] .dlg-actions button:text-is('%s')" % button)


def closeall():
    for t in api("GET", "/api/term/list").get("items", []):
        api("POST", "/api/term/close", {"id": t["id"]})
    g.evaluate("async () => { for (const w of [...pocket.wins]) await w.close(true); }")


def step(name):
    def deco(fn):
        t = time.time()
        n = len(errors)
        try:
            fn()
            new = errors[n:]
            assert not new, "console: %s" % new[:3]
            results.append(("PASS", name))
        except Exception as e:
            import traceback
            at = [f.lineno for f in traceback.extract_tb(e.__traceback__) if "e2e_" in f.filename][1:2]
            results.append(("FAIL", name + " " + str(at) + ": " + str(e).split("Call log")[0].strip()[:400]))
        if SHOTS:
            g.screenshot(path="%s/%s-%s.png" % (SHOTS, MODE, re.sub(r"\W+", "_", name)[:40]))
        print("%s  %s (%.1fs)" % (*results[-1], time.time() - t), flush=True)
        try:
            for _ in range(3):
                if g.query_selector("dialog[open]"):
                    g.keyboard.press("Escape")
            g.evaluate("document.querySelectorAll('.menu-wrap').forEach(x => x.remove())")
            closeall()
        except Exception as e:
            print("cleanup:", e)
    return deco


g.goto(URL)
g.wait_for_selector("#os, .pair input")


@step("pair with the PIN shown in iSH")
def _():
    g.fill(".pair input", "000001")
    wait(lambda: "not right" in g.inner_text(".pair-msg"), what="wrong PIN message")
    errors.clear()
    g.fill(".pair input", open(PIN).read().strip())
    g.wait_for_selector("#os")


errors.clear()
HOME = api("GET", "/api/sys")["home"]
W = HOME + "/" + run
api("POST", "/api/fs/mkdir", {"path": W})



def finish():
    api("POST", "/api/fs/trash", {"path": W})
    b.close()
    pw.stop()
    bad = [r for r in results if r[0] != "PASS"]
    print("\n%d of %d passed (%s)" % (len(results) - len(bad), len(results), MODE))
    sys.exit(bool(bad))
