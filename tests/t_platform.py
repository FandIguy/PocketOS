"""App platform: manifests, install, permissions, sandbox headers, storage, updates, migrations."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import unittest
import zipfile

from harness import T, P, call, get, post

BASE = {"id": "test.demo.app", "name": "Demo", "version": "1.0.0", "sdk": 1, "entry": "index.html"}


def make(folder, files=None, **over):
    os.makedirs(P("Apps", folder), exist_ok=True)
    m = dict(BASE, **over)
    for name, body in dict({"manifest.json": json.dumps(m), "index.html": "<h1>hi</h1>"}, **(files or {})).items():
        os.makedirs(os.path.dirname(P("Apps", folder, name)), exist_ok=True)
        with open(P("Apps", folder, name), "w") as f:
            f.write(body)
    return P("Apps", folder)


def put(path):
    code, p = post("/api/apps/install", source=path)
    assert code == 200, p
    return post("/api/apps/install", source=path, approved=[a["id"] for a in p["asks"]])


def rpc(method, app="test.demo.app", **args):
    return post("/api/apps/rpc", id=app, method=method, args=args)


class G_Platform(unittest.TestCase):
    def tearDown(self):
        post("/api/apps/remove", id="test.demo.app")
        shutil.rmtree(P("Apps"), ignore_errors=True)

    def test_bundled_catalog_apps_install(self):
        items = get("/api/apps/catalog")[1]["items"]
        self.assertGreaterEqual(len([i for i in items if i["bundled"]]), 3)
        for i in items:
            self.assertIsNone(i.get("broken"), i)
            code, r = put(i["source"])
            self.assertEqual((code, r["done"]), (200, True))
        have = {a["id"]: a for a in get("/api/apps")[1]["items"]}
        for i in items:
            a = have[i["id"]]
            for url in (a["url"], a["iconUrl"]):
                self.assertEqual(call("GET", url, raw=True, cookie=False)[0].status, 200)
            self.assertEqual(post("/api/apps/remove", id=i["id"])[0], 200)
            self.assertEqual(call("GET", a["url"], raw=True)[0].status, 404)

    def test_nothing_installs_without_approval(self):
        src = make("a", permissions=["terminal"], folders=[{"path": "~/Music", "mode": "read"}], network=["https://api.example.com"])
        p = post("/api/apps/install", source=src)[1]
        self.assertFalse(p["done"])
        self.assertEqual(len(p["asks"]), 3)
        self.assertEqual(get("/api/apps")[1]["items"], [])
        self.assertEqual(post("/api/apps/install", source=src, approved=["terminal"])[1]["error"], "changed")
        self.assertTrue(put(src)[1]["done"])

    def test_bad_manifests_are_refused(self):
        for over in ({"id": "../../etc"}, {"id": "nodots"}, {"version": "1"}, {"sdk": 2}, {"entry": "../../../etc/passwd"}, {"permissions": ["root"]},
                     {"folders": [{"path": "~", "mode": "read"}]}, {"folders": [{"path": "~/.ssh", "mode": "read"}]}, {"folders": [{"path": "~/a/../..", "mode": "read"}]},
                     {"folders": [{"path": "/etc", "mode": "read"}]}, {"network": ["*"]}, {"network": ["http://x.com"]}, {"network": ["https://x.com; script-src *"]},
                     {"minPocketOS": "99.0.0"}, {"icon": "missing.svg"}, {"opens": ["../x"]}):
            src = make("bad", **over)
            code, r = post("/api/apps/install", source=src)
            self.assertEqual((code, r.get("error")), (422, "bad_app"), over)

    def test_hostile_zips_are_refused(self):
        for name, sym in (("../../evil.txt", False), ("/abs.txt", False), ("link", True)):
            z = P("evil.zip")
            with zipfile.ZipFile(z, "w") as f:
                f.writestr("manifest.json", json.dumps(BASE))
                f.writestr("index.html", "x")
                i = zipfile.ZipInfo(name)
                if sym:
                    i.external_attr = 0o120777 << 16
                f.writestr(i, "/etc/passwd")
            self.assertEqual(post("/api/apps/install", source=z)[0], 422, name)
        self.assertFalse(os.path.exists(P("evil.txt")))
        with zipfile.ZipFile(P("ok.zip"), "w") as f:      # one wrapping folder is normal
            f.writestr("demo-main/manifest.json", json.dumps(BASE))
            f.writestr("demo-main/index.html", "x")
        self.assertEqual(put(P("ok.zip"))[0], 200)

    def test_apps_run_without_privileges(self):
        put(make("a"))
        a = [x for x in get("/api/apps")[1]["items"] if x["id"] == "test.demo.app"][0]
        r, _ = call("GET", a["url"], raw=True, cookie=False)
        csp = r.getheader("Content-Security-Policy")
        self.assertIn("sandbox allow-scripts", csp)
        self.assertNotIn("allow-same-origin", csp)
        self.assertNotIn("connect-src http://localhost:%d/api" % T["port"], csp)
        self.assertEqual(call("GET", "/apps/wrong-token/test.demo.app/index.html", raw=True)[0].status, 404)
        token = a["url"].split("/")[2]
        for rel in ("../../pocketos.db", "%2e%2e/%2e%2e/sessions.json", "..%2f..%2frun/pin"):
            self.assertEqual(call("GET", "/apps/%s/test.demo.app/%s" % (token, rel), raw=True)[0].status, 404, rel)
        # A frame without an origin sends "null"; the API must refuse it even with a cookie.
        self.assertEqual(call("GET", "/api/fs/list", headers={"Origin": "null"})[0], 403)

    def test_file_access_needs_permission(self):
        os.makedirs(P("Documents"), exist_ok=True)
        os.makedirs(P("Private"), exist_ok=True)
        for d in ("Documents", "Private"):
            open(P(d, "x.txt"), "w").write(d)
        put(make("a", permissions=["documents.read"]))
        self.assertEqual(rpc("files.read", path=P("Documents", "x.txt"))[1]["text"], "Documents")
        self.assertEqual(rpc("files.read", path=P("Private", "x.txt"))[1]["error"], "denied")
        self.assertEqual(rpc("files.read", path=P("Documents", "..", "Private", "x.txt"))[1]["error"], "denied")
        self.assertEqual(rpc("files.write", path=P("Documents", "y.txt"), text="n", create=True)[1]["error"], "denied")
        self.assertEqual(rpc("files.read", path=P(".pocketos", "sessions.json"))[0], 403)
        self.assertEqual(rpc("files.list", path=T["home"])[1]["error"], "denied")
        os.symlink(P("Private"), P("Documents", "link"))
        self.assertEqual(rpc("files.read", path=P("Documents", "link", "x.txt"))[1]["error"], "denied")
        os.unlink(P("Documents", "link"))
        post("/api/apps/grant", id="test.demo.app", path=P("Private", "x.txt"), mode="read")
        self.assertEqual(rpc("files.read", path=P("Private", "x.txt"))[0], 200)
        self.assertEqual(rpc("files.write", path=P("Private", "x.txt"), text="n", force=True)[1]["error"], "denied")
        self.assertEqual(post("/api/apps/grant", id="test.demo.app", path=T["home"], mode="read")[0], 403)
        self.assertEqual(rpc("projects.list")[1]["error"], "denied")
        self.assertEqual(rpc("terminal.open")[1]["error"], "no_method")

    def test_apps_cannot_force_an_overwrite(self):
        os.makedirs(P("Documents"), exist_ok=True)
        open(P("Documents", "keep.txt"), "w").write("keep")
        put(make("a", permissions=["documents.write"]))
        self.assertEqual(rpc("files.write", path=P("Documents", "keep.txt"), text="gone", force=True)[0], 409)
        self.assertEqual(open(P("Documents", "keep.txt")).read(), "keep")

    def test_storage_is_private_and_limited(self):
        put(make("a"))
        self.assertEqual(rpc("storage.set", key="k", value={"n": [1, "é"]})[0], 200)
        self.assertEqual(rpc("storage.get", key="k")[1]["value"], {"n": [1, "é"]})
        self.assertEqual(rpc("storage.set", key="big", value="x" * (5 * 1024 * 1024 + 10))[1]["error"], "full")
        put(make("b", id="test.demo.other"))
        self.assertIsNone(rpc("storage.get", app="test.demo.other", key="k")[1]["value"])
        post("/api/apps/remove", id="test.demo.other")

    def test_update_keeps_data_and_can_be_undone(self):
        put(make("a", settings=[{"key": "n", "label": "N", "type": "number", "default": 3}]))
        rpc("storage.set", key="k", value=1)
        self.assertEqual(rpc("config.get")[1]["values"], {"n": 3})
        self.assertEqual(post("/api/apps/update", id="test.demo.app", values={"n": 9})[0], 200)
        self.assertEqual(post("/api/apps/update", id="test.demo.app", values={"n": "x"})[0], 400)
        src = make("a", version="1.1.0", permissions=["terminal"], settings=[{"key": "n", "label": "N", "type": "number", "default": 3}])
        p = post("/api/apps/install", source=src)[1]
        self.assertEqual((p["installed"], p["asks"][0]["new"]), ("1.0.0", True))
        put(src)
        self.assertEqual((rpc("storage.get", key="k")[1]["value"], rpc("config.get")[1]["values"]), (1, {"n": 9}))
        self.assertEqual(post("/api/apps/rollback", id="test.demo.app")[0], 200)
        a = get("/api/apps/details", id="test.demo.app")[1]
        self.assertEqual((a["version"], a["granted"]), ("1.0.0", []))

    def test_disable_revoke_and_errors(self):
        put(make("a", permissions=["projects.read"]))
        self.assertEqual(rpc("projects.list")[0], 200)
        post("/api/apps/update", id="test.demo.app", revoke="projects.read")
        self.assertEqual(rpc("projects.list")[1]["error"], "denied")
        post("/api/apps/error", id="test.demo.app", text="Boom at line 3")
        self.assertIn("Boom", get("/api/apps/details", id="test.demo.app")[1]["errors"][0]["text"])
        post("/api/apps/update", id="test.demo.app", enabled=False)
        self.assertEqual(rpc("storage.keys")[1]["error"], "disabled")

    def test_starter_app_installs(self):
        path = post("/api/apps/new", name="My <b>First</b> App")[1]["path"]
        self.assertEqual(post("/api/apps/new", name="My <b>First</b> App")[0], 409)
        code, r = put(path)
        self.assertEqual(code, 200, r)
        post("/api/apps/remove", id=r["id"])

    def test_opening_files_is_a_permission_you_see(self):
        p = post("/api/apps/install", source=make("a", opens=["csv"]))[1]
        self.assertEqual([(a["id"], a["text"]) for a in p["asks"]], [("opens:csv", "Read and change .csv files that you open with it")])
        put(P("Apps", "a"))
        self.assertEqual(get("/api/apps")[1]["items"][0]["opens"], ["csv"])
        post("/api/apps/update", id="test.demo.app", revoke="opens:csv")
        self.assertEqual(get("/api/apps")[1]["items"][0]["opens"], [], "taking it back works")

    def test_ids_and_versions_match_completely(self):
        for over in ({"id": "test.demo.app\n"}, {"version": "1.0.0\n"}, {"network": ["https://a.example\n"]}, {"opens": ["csv\n"]}, {"id": ".previous"}):
            self.assertEqual(post("/api/apps/install", source=make("a", **over))[0], 422, over)

    def test_an_app_can_not_pose_as_an_earlier_version(self):
        put(make("a"))
        put(make("b", id="test.demo.app.previous", permissions=[]))
        self.assertEqual(post("/api/apps/rollback", id="test.demo.app")[0], 404)
        put(make("a", version="1.1.0"))
        self.assertIn("test.demo.app.previous", [a["id"] for a in get("/api/apps")[1]["items"]], "an update does not touch other apps")
        with open(os.path.join(T["data"], "apps", ".previous", "test.demo.app", "manifest.json"), "w") as f:
            json.dump(dict(BASE, id="test.other.app"), f)
        self.assertEqual(post("/api/apps/rollback", id="test.demo.app")[1]["error"], "wrong_app")
        post("/api/apps/remove", id="test.demo.app.previous")

    def test_zip_with_a_file_and_folder_of_one_name(self):
        os.makedirs(P("Apps"), exist_ok=True)
        with zipfile.ZipFile(P("Apps", "x.zip"), "w") as z:
            z.writestr("manifest.json", json.dumps(BASE))
            z.writestr("index.html", "x")
            z.writestr("a", "x")
            z.writestr("a/b", "x")
        self.assertEqual(post("/api/apps/install", source=P("Apps", "x.zip"))[1]["error"], "bad_app")

    def test_migrations_ran_once_and_were_backed_up(self):
        c = sqlite3.connect(os.path.join(T["data"], "pocketos.db"))
        names = [r[0] for r in c.execute("SELECT name FROM pos_migrations")]
        self.assertIn("apps-1", names)
        snap = [f for f in os.listdir(os.path.join(T["data"], "backups")) if f.startswith("db-before-update-")]
        old = sqlite3.connect(os.path.join(T["data"], "backups", snap[0]))
        self.assertEqual(old.execute("SELECT title FROM tasks").fetchone()[0], "old task")
        self.assertFalse(old.execute("SELECT 1 FROM sqlite_master WHERE name='pos_apps'").fetchone())




class G_FailedUpdate(unittest.TestCase):
    def test_a_migration_that_fails_changes_nothing(self):
        home = P("mig")
        os.makedirs(home)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        start = "from pocketd import config; config.ensure_dirs()\nfrom pocketd.__main__ import load_modules; load_modules()\nfrom pocketd import db\n"

        def run(code):
            return subprocess.run([sys.executable, "-c", start + code], cwd=root, env=dict(os.environ, HOME=home, POCKETOS_HOME=home + "/.pocketos"), capture_output=True, text=True)

        def content():
            c = sqlite3.connect(home + "/.pocketos/pocketos.db")
            try:
                return sorted(c.iterdump())
            finally:
                c.close()
        self.assertEqual(run("db.init()").returncode, 0)
        c = sqlite3.connect(home + "/.pocketos/pocketos.db")
        c.execute("INSERT INTO tasks(title,created_at) VALUES('keep me','x')")
        c.commit()
        c.close()
        before = content()
        r = run("def bad(c):\n    c.execute('CREATE TABLE pos_half(x)')\n    c.execute('DELETE FROM tasks')\n    raise RuntimeError('planned')\ndb.MIGRATIONS.append(('bad-1', bad))\ndb.init()")
        self.assertIn("planned", r.stderr)
        self.assertEqual(content(), before)
        self.assertIn("keep me", str(before))
        self.assertEqual(len([n for n in os.listdir(home + "/.pocketos/backups") if "before-update" in n]), 1)
        self.assertEqual(run("db.init()").returncode, 0)
        shutil.rmtree(home)
