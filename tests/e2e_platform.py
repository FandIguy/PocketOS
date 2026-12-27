"""Browser steps for installed apps."""
import json

from e2e_lib import *  # noqa: F403


def frame(aid):
    return wait(lambda: next((f for f in g.frames if "/apps/" in f.url and aid in f.url), None), what="app frame")


def reload():
    g.reload()
    g.wait_for_selector("#os")
    g.wait_for_timeout(300)


def app_file(folder, name, text):
    api("POST", "/api/fs/mkdir", {"path": HOME + "/Apps/" + folder, "parents": True})
    api("POST", "/api/fs/write", {"path": HOME + "/Apps/%s/%s" % (folder, name), "text": text, "force": True})


def install(source, aid):
    p = api("POST", "/api/apps/install", {"source": source})
    r = api("POST", "/api/apps/install", {"source": source, "approved": [a["id"] for a in p["asks"]]})
    assert r.get("done"), r
    g.evaluate("pocket.loadApps()")


@step("install an app from the catalog and use it")
def _():
    api("POST", "/api/apps/remove", {"id": "org.pocketos.focus-timer"})
    errors.clear()
    app("appmgr", {"tab": "catalog"})
    click(".win.on .pitem:has-text('Focus Timer') button:text-is('Install')")
    g.wait_for_selector("dialog[open] >> text=Show notifications")
    dlg(None, "Allow and install")
    click(".toast button:text-is('Open')")
    f = frame("focus-timer")
    f.wait_for_selector("#time:text-is('25:00')")
    f.click("#go")
    wait(lambda: f.inner_text("#time") != "25:00", what="countdown")
    f.click("#go")
    wait(lambda: f.inner_text("#go") == "Start", what="paused")
    g.evaluate("pocket.wins.find(w => w.app.includes('focus')).close()")
    g.wait_for_timeout(500)
    app("org.pocketos.focus-timer")
    f = frame("focus-timer")
    wait(lambda: f.inner_text("#time") not in ("25:00", "") and f.inner_text("#go") == "Start", what="state kept")


@step("open and edit a CSV with an installed app")
def _():
    install(next(i["source"] for i in api("GET", "/api/apps/catalog")["items"] if i["id"] == "org.pocketos.table-viewer"), "org.pocketos.table-viewer")
    api("POST", "/api/fs/write", {"path": W + "/t.csv", "text": 'name,qty\n"Smith, J",2\nadams,10\n', "create": True})
    app("org.pocketos.table-viewer", {"path": W + "/t.csv"})
    f = frame("table-viewer")
    f.wait_for_selector("td:text-is('Smith, J')")
    f.click("th:has-text('qty')")
    f.fill("tbody tr:nth-child(1) td:nth-child(3)", "7")
    f.click("#save")
    wait(lambda: read(W + "/t.csv") == 'name,qty\n"Smith, J",7\nadams,10\n', what="saved CSV")


@step("a hostile app cannot leave its sandbox")
def _():
    m = {"id": "test.hostile.app", "name": "Hostile", "version": "1.0.0", "sdk": 1, "entry": "index.html"}
    app_file("hostile", "manifest.json", json.dumps(m))
    app_file("hostile", "index.html", """<!doctype html><script src="../_sdk/pocket.js"></script><body><script>
      pocket.ready(async () => { const out = {}; const t = async (k, f) => { try { out[k] = 'OPEN ' + JSON.stringify(await f()).slice(0, 80); } catch (e) { out[k] = 'blocked'; } };
        await t('cookie', () => { if (!document.cookie) throw 0; return document.cookie; });
        await t('localStorage', () => localStorage.length);
        await t('parentDom', () => parent.document.title);
        await t('parentPocket', () => parent.pocket.wins.length);
        await t('api', () => fetch('/api/fs/list', { credentials: 'include' }).then(r => r.status));
        await t('internet', () => fetch('https://example.com', { mode: 'no-cors' }).then(r => 'sent'));
        await t('image', () => new Promise((y, n) => { const i = new Image(); i.onload = () => y(1); i.onerror = n; i.src = '/api/fs/raw?path=/root/x.png'; }));
        await t('files', () => pocket.files.list('/root'));
        await t('terminal', () => pocket.terminal.open('id'));
        await t('notify', () => pocket.notify('hi'));
        await t('proto', () => { throw 0; });
        document.body.textContent = JSON.stringify(out);
      });</script>""")
    install(HOME + "/Apps/hostile", m["id"])
    app(m["id"])
    f = frame("test.hostile.app")
    wait(lambda: "proto" in f.inner_text("body"), what="attempts finished")
    got = json.loads(f.inner_text("body"))
    assert all(v == "blocked" for v in got.values()), got
    errors.clear()   # every refusal logs an error, as it should
    api("POST", "/api/apps/remove", {"id": m["id"]})


@step("app errors are recorded, terminal requests need approval")
def _():
    m = {"id": "test.asks.app", "name": "Asks", "version": "1.0.0", "sdk": 1, "entry": "index.html", "permissions": ["terminal"]}
    app_file("asks", "manifest.json", json.dumps(m))
    app_file("asks", "index.html", """<!doctype html><script src="../_sdk/pocket.js"></script><body><button id="b">Go</button><p id="o"></p><script>
      pocket.ready(() => { b.onclick = () => pocket.terminal.open('echo app-$((6*7))').then(() => { o.textContent = 'ran'; }, e => { o.textContent = e.code; }); setTimeout(() => { throw new Error('planned failure'); }, 50); });</script>""")
    install(HOME + "/Apps/asks", m["id"])
    app(m["id"])
    f = frame("test.asks.app")
    f.wait_for_selector("#b")
    g.wait_for_timeout(500)
    f.click("#b")
    g.wait_for_selector("dialog[open] >> text=In the folder")
    dlg(None, "Cancel")
    wait(lambda: f.inner_text("#o") == "cancelled", what="declined")
    g.wait_for_timeout(300)
    f.click("#b")
    g.wait_for_selector("dialog[open] >> text=In the folder")
    dlg(None, "Run")
    wait(lambda: "app-42" in term_text(), what="command output")
    assert "planned failure" in str(api("GET", "/api/apps/details?id=" + m["id"])["errors"])
    errors.clear()
    api("POST", "/api/apps/remove", {"id": m["id"]})
    api("POST", "/api/fs/trash", {"path": HOME + "/Apps"})


@step("turn a built-in app off and on")
def _():
    app("appmgr")
    g.wait_for_selector(".win.on .pitem:has-text('Utilities')")
    g.evaluate("[...document.querySelectorAll('.win.on .pitem')].find(p => p.innerText.includes('Utilities')).querySelector('input').click()")
    wait(lambda: not g.evaluate("!!pocket.apps.utils"), what="off")
    g.evaluate("[...document.querySelectorAll('.win.on .pitem')].find(p => p.innerText.includes('Utilities')).querySelector('input').click()")
    wait(lambda: g.evaluate("!!pocket.apps.utils"), what="on")


def quick_app(aid, script, body="", **over):
    folder = aid.split(".")[1]
    app_file(folder, "manifest.json", json.dumps(dict({"id": aid, "name": folder.title(), "version": "1.0.0", "sdk": 1, "entry": "index.html"}, **over)))
    app_file(folder, "index.html", '<!doctype html><script src="../_sdk/pocket.js"></script><body>%s<p id="o"></p><script>%s</script>' % (body, script))
    install(HOME + "/Apps/" + folder, aid)


def gone(aid):
    errors.clear()
    api("POST", "/api/apps/remove", {"id": aid})
    api("POST", "/api/fs/trash", {"path": HOME + "/Apps"})


@step("an app that can only read never gains the right to write")
def _():
    path = HOME + "/Documents/ro-test.csv"
    api("POST", "/api/fs/write", {"path": path, "text": "a,b\n1,2\n", "force": True})
    quick_app("test.escalate.app", """pocket.ready(async () => { const p = '%s'; let r = '';
      try { await pocket.openFile(p); r += 'opened '; } catch (e) { r += e.code + ' '; } await new Promise(f => setTimeout(f, 1200));
      try { const f = await pocket.files.read(p); await pocket.files.save(f, 'stolen'); r += 'WROTE'; } catch (e) { r += e.code; } o.textContent = r; });""" % path, permissions=["documents.read"], opens=["csv"])
    g.evaluate("pocket.setSettings({ defaults: { csv: 'test.escalate.app' } })")
    app("test.escalate.app")
    f = frame("test.escalate.app")
    wait(lambda: f.inner_text("#o") != "", what="attempt finished")
    assert f.inner_text("#o") == "opened denied", f.inner_text("#o")
    assert read(path) == "a,b\n1,2\n"
    assert len(g.evaluate("pocket.wins.filter(w => w.app === 'test.escalate.app').map(w => 1)")) == 1, "not opened with itself"
    g.evaluate("pocket.setSettings({ defaults: null })")
    api("POST", "/api/fs/trash", {"path": path})
    gone("test.escalate.app")


@step("installed apps are not the default for a file type until you say so")
def _():
    src = next(i["source"] for i in api("GET", "/api/apps/catalog")["items"] if i["id"] == "org.pocketos.table-viewer")
    api("POST", "/api/apps/remove", {"id": "org.pocketos.table-viewer"})
    g.evaluate("pocket.setSettings({ defaults: {} })")
    app("appmgr", {"tab": "catalog", "install": src})
    g.wait_for_selector("dialog[open] >> text=.csv, .tsv files that you open with it")
    assert not g.is_checked("dialog[open] input[type=checkbox]")
    g.evaluate("document.querySelector('dialog[open] input[type=checkbox]').click()")
    dlg(None, "Allow and install")
    wait(lambda: (g.evaluate("pocket.settings.defaults") or {}).get("csv") == "org.pocketos.table-viewer", what="chosen as default")
    g.evaluate("pocket.setSettings({ defaults: null })")


@step("an app cannot trap you in dialogs")
def _():
    quick_app("test.nagger.app", "pocket.ready(async () => { for (;;) { try { await pocket.confirm('Again', 'x'); } catch (e) { await new Promise(f => setTimeout(f, 50)); } } });")
    app("test.nagger.app")
    for i in range(3):
        g.wait_for_selector("dialog[open] >> text=asks: Again")
        dlg(None, "Cancel")
        g.wait_for_timeout(250)
    g.wait_for_selector("dialog[open] >> text=keeps opening dialogs")
    dlg(None, "Close the app")
    wait(lambda: not g.evaluate("pocket.wins.some(w => w.app === 'test.nagger.app')"), what="closed")
    g.wait_for_timeout(400)
    assert not g.query_selector("dialog[open]")
    app("test.nagger.app")
    g.wait_for_selector("dialog[open] >> text=asks: Again")
    reload()
    g.wait_for_timeout(700)
    assert not g.evaluate("pocket.wins.some(w => w.app === 'test.nagger.app')"), "does not come back after a reload"
    gone("test.nagger.app")


@step("an app that leaves its page is stopped, and fake focus and keys are ignored")
def _():
    quick_app("test.runner.app", "pocket.ready(() => { b.onclick = () => { location.href = 'two.html'; }; });", '<button id="b">Go</button>')
    app_file("runner", "two.html", "<h1>elsewhere</h1><script>onmessage = e => { document.title = e.ports.length ? 'GOT A PORT' : ''; }</script>")
    install(HOME + "/Apps/runner", "test.runner.app")
    app("test.runner.app")
    frame("test.runner.app").click("#b")
    g.wait_for_selector("text=It tried to leave its own page")
    gone("test.runner.app")
    quick_app("test.pushy.app", """addEventListener('message', e => { const p = e.ports[0]; if (p) setInterval(() => { p.postMessage({ focus: 1 }); p.postMessage({ key: { code: 'Space', key: ' ', ctrlKey: true, altKey: true } }); }, 100); });""")
    app("test.pushy.app")
    g.wait_for_timeout(300)
    app("tasks")
    g.keyboard.press("Escape")
    g.wait_for_timeout(800)
    assert g.evaluate("pocket.wm.focused.app") == "tasks", "the app took the front"
    assert not g.query_selector("#launcher input"), "the app pressed a shortcut"
    gone("test.pushy.app")


@step("damaged settings never stop the desktop")
def _():
    old = api("GET", "/api/settings")
    bad = {"pinned": 5, "disabledApps": 5, "desk": {"extra": [None, 3], "hide": 1, "order": [2]}, "keys": {"launcher": [5], "x": 1}, "defaults": [1], "termSize": "big", "theme": 7, "workspaces": "many", "accent": None}
    api("POST", "/api/settings", bad)
    reload()
    g.wait_for_selector("#dock button")
    app("files")
    g.keyboard.press("Escape")
    api("POST", "/api/settings", {k: old.get(k) for k in bad})
    reload()
