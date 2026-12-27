"""Developer tools: search and replace, snippets, run settings, environments, Git, HTTP history, templates."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import unittest

from harness import ROOT, T, P, free_port, get, post


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(text if isinstance(text, bytes) else text.encode())


def read(path):
    with open(path, "rb") as f:
        return f.read()


class A_Search(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = r = P("proj")
        write(r + "/a.py", "import os\nfoo = 1\nFoo(foo)\nfoobar\n")
        write(r + "/src/b.js", "let foo = 'ünï'; // foo\n")
        write(r + "/win.txt", "one foo\r\ntwo foo\r\n")
        write(r + "/bin.dat", b"foo\0foo")
        write(r + "/node_modules/x.js", "foo\n")
        write(r + "/bom.txt", b"\xef\xbb\xbffoo\n")
        write(r + "/latin.txt", b"caf\xe9 foo\n")

    def find(self, **q):
        code, x = get("/api/dev/search", path=self.r, **q)
        self.assertEqual(code, 200, x)
        return x

    def names(self, **q):
        return sorted(f["rel"] for f in self.find(**q)["files"])

    def test_finds_lines_in_context(self):
        x = self.find(q="foo")
        self.assertEqual(self.names(q="foo"), ["a.py", "bom.txt", "latin.txt", "src/b.js", "win.txt"])
        a = [f for f in x["files"] if f["rel"] == "a.py"][0]
        self.assertEqual([m[:5] for m in a["matches"]], [[2, 1, "", "foo", " = 1"], [3, 1, "", "Foo", "(foo)"], [3, 5, "Foo(", "foo", ")"], [4, 1, "", "foo", "bar"]])
        self.assertIsNone(x["partial"])

    def test_case_word_and_filters(self):
        self.assertEqual(self.find(q="Foo", case=1)["total"], 1)
        self.assertEqual(len([f for f in self.find(q="foo", word=1)["files"] if f["rel"] == "a.py"][0]["matches"]), 3)
        self.assertEqual(self.names(q="foo", include="*.py, *.js"), ["a.py", "src/b.js"])
        self.assertEqual(self.names(q="foo", include="src"), ["src/b.js"])
        self.assertEqual(self.names(q="foo", exclude="src, *.txt"), ["a.py"])
        self.assertEqual(self.names(q=r"foo$", regex=1, include="*.txt"), ["bom.txt", "latin.txt", "win.txt"])
        self.assertEqual(get("/api/dev/search", path=self.r, q="(", regex=1)[1]["error"], "bad_pattern")
        self.assertEqual(get("/api/dev/search", path=T["data"], q="a")[0], 403)
        self.assertEqual([f for f in get("/api/dev/search", path=T["home"], q="pos_")[1]["files"] if ".pocketos" in f["path"]], [])

    def test_replace_with_choice_preview_and_undo(self):
        d = P("rep")
        write(d + "/a.txt", "cat dog cat\ncat\n")
        write(d + "/w.txt", "cat\r\nx\r\n")
        write(d + "/gone.txt", "cat\n")
        os.chmod(d + "/a.txt", 0o755)
        q = dict(q=r"c(a)t", regex=1, repl="[$1-${1}$$]")
        x = get("/api/dev/search", path=d, **q)[1]
        self.assertEqual(x["files"][0]["matches"][0][5], "[a-a$]")
        write(d + "/gone.txt", "cat changed\n")
        jobs = [dict(path=f["path"], etag=f["etag"], take=[0, 2] if f["rel"] == "a.txt" else [0]) for f in x["files"]]
        code, r = post("/api/dev/replace", path=d, files=jobs, **q)
        self.assertEqual(code, 200, r)
        self.assertEqual(read(d + "/a.txt"), b"[a-a$] dog cat\n[a-a$]\n")
        self.assertEqual(os.stat(d + "/a.txt").st_mode & 0o777, 0o755)
        self.assertEqual(read(d + "/w.txt"), b"[a-a$]\r\nx\r\n")
        self.assertEqual([s["rel"] for s in r["skipped"]], ["gone.txt"])
        self.assertEqual(read(d + "/gone.txt"), b"cat changed\n")
        write(d + "/w.txt", "edited since\n")
        u = post("/api/dev/replace/undo", id=r["undo"])[1]
        self.assertEqual(([x["rel"] for x in u["done"]], [x["rel"] for x in u["skipped"]]), (["a.txt"], ["w.txt"]))
        self.assertEqual((read(d + "/a.txt"), read(d + "/w.txt")), (b"cat dog cat\ncat\n", b"edited since\n"))

    def test_replace_stays_in_the_folder(self):
        write(P("other.txt"), "cat\n")
        e = get("/api/fs/stat", path=P("other.txt"))[1]["etag"]
        for path in (P("other.txt"), os.path.join(T["data"], "config.json"), "/etc/passwd"):
            self.assertEqual(post("/api/dev/replace", path=self.r, q="cat", repl="x", files=[dict(path=path, etag=e, take=[0])])[0], 403)
        self.assertEqual(post("/api/dev/replace/undo", id="../../x")[0], 404)
        self.assertEqual(read(P("other.txt")), b"cat\n")

    def test_a_runaway_pattern_is_stopped(self):
        d = P("evil")
        write(d + "/a.txt", "aaa ok\n")
        write(d + "/b.txt", "a" * 60 + "!\n")
        t = time.monotonic()
        x = get("/api/dev/search", path=d, q=r"(a+)+(ok|$)", regex=1)[1]
        self.assertEqual(x["partial"], "stopped")
        self.assertEqual([f["rel"] for f in x["files"]], [])        # the harmless file does not match either: " ok"
        self.assertLess(time.monotonic() - t, 45)
        self.assertEqual(get("/api/ping")[0], 200)
        self.assertEqual(get("/api/dev/search", path=d, q="ok", regex=1)[1]["total"], 1)

    def test_results_are_bounded(self):
        d = P("many")
        write(d + "/a.txt", "x\n" * 900)
        x = get("/api/dev/search", path=d, q="x")[1]
        self.assertEqual((len(x["files"][0]["matches"]), x["files"][0]["more"]), (500, True))
        self.assertEqual(get("/api/dev/search", path=d, q="x*", regex=1)[1]["total"], 500)


class B_Workbench(unittest.TestCase):
    def test_snippets(self):
        items = get("/api/dev/snippets")[1]["items"]
        self.assertGreaterEqual(len(items), 15)
        sid = post("/api/dev/snippets/save", name="Mine", lang="python", prefix="mine", body="x = ${1:1}\n")[1]["id"]
        post("/api/dev/snippets/save", id=sid, name="Mine 2", lang="", prefix="mine", body="y")
        self.assertIn(("Mine 2", "y"), [(s["name"], s["body"]) for s in get("/api/dev/snippets")[1]["items"]])
        self.assertEqual(post("/api/dev/snippets/save", name="Bad", prefix="a b", body="x")[0], 400)
        post("/api/dev/snippets/delete", id=sid)
        self.assertEqual(len(get("/api/dev/snippets")[1]["items"]), len(items))

    def test_run_settings_reach_servers(self):
        d = P("runme")
        write(d + "/.venv/pyvenv.cfg", "home = /usr/bin\nversion = 3.11.9\n")
        write(d + "/.venv/bin/hello-from-venv", "#!/bin/sh\necho venv-$COLOR-$PORT\nexec sleep 30\n")
        os.chmod(d + "/.venv/bin/hello-from-venv", 0o755)
        os.makedirs(d + "/sub")
        code, r = post("/api/dev/run/save", path=d, command="python3 x.py", args="--a 'b c'", cwd="sub", venv=d + "/.venv", env=[["COLOR", "it's $HOME"]])
        self.assertEqual(code, 200, r)
        full = get("/api/dev/run", path=d, full=1)[1]
        self.assertEqual((full["cwd"], full["env"], [v["python"] for v in full["venvs"]]), ("sub", [["COLOR", "it's $HOME"]], ["3.11.9"]))
        for bad in (dict(command="a\nb"), dict(env=[["1X", "a"]]), dict(env=[["X", "a\nb"]]), dict(cwd="/etc"), dict(venv=d + "/sub")):
            self.assertIn(post("/api/dev/run/save", path=d, **bad)[0], (400, 403), bad)
        port = free_port()
        s = post("/api/servers/save", name="v", dir=d, port=port, cmd="hello-from-venv")[1]
        post("/api/servers/start", id=s["id"])
        for _ in range(100):
            log = get("/api/servers/log", id=s["id"])[1]["text"]
            if "venv-" in log:
                break
            time.sleep(0.1)
        self.assertIn("venv-it's $HOME-%d" % port, log)
        post("/api/servers/delete", id=s["id"])
        post("/api/fs/trash", path=d + "/.venv")
        self.assertEqual(get("/api/dev/run", path=d)[1]["missing"], d + "/.venv")

    def test_a_real_environment(self):
        d = P("realenv")
        os.makedirs(d)
        out = subprocess.run([sys.executable, "-m", "venv", "--without-pip", d + "/env"], capture_output=True)
        if out.returncode:
            self.skipTest("python3 -m venv does not work here")
        v = get("/api/dev/run", path=d, full=1)[1]["venvs"][0]
        self.assertEqual((v["name"], v["works"], v["pip"]), ("env", True, False))
        lib = next(os.path.join(d, "env", "lib", n) for n in os.listdir(d + "/env/lib"))
        os.makedirs(lib + "/site-packages/Some_Thing-1.2.dist-info")
        self.assertEqual(get("/api/dev/packages", path=d + "/env")[1]["items"], [{"name": "Some-Thing", "version": "1.2"}])
        self.assertEqual(get("/api/dev/packages", path=d)[0], 400)

    def test_http_history_never_keeps_secrets(self):
        bad = "hunter2SECRET"
        r = post("/api/dev/http/save", name="Login", collection="API", method="POST",
                 url="https://me:%s@example.com/x?page=2&api_key=%s" % (bad, bad),
                 headers="Accept: text/html\nAuthorization: Bearer %s\nCookie: a=%s\nX-Api-Key: %s\nX-Note: Bearer %s" % ((bad,) * 4),
                 body=json.dumps({"password": bad}))[1]
        self.assertEqual(len(r["left_out"]), 6, r)
        for body in ("a=1&token=" + bad, "curl -H 'Authorization: Basic %s'" % bad, "<password>%s</password>" % bad, "eyJhbGciOiJIUzI1NiJ9.eyJzdWIi%s.x" % bad):
            post("/api/dev/http/save", name="b", method="POST", url="https://example.com", body=body)
        post("/api/dev/http/log", method="GET", url="https://u:%s@example.com/a?access_token=%s&q=1" % (bad, bad), status=200, ms=12,
             headers="Authorization: " + bad, body=bad)
        x = get("/api/dev/http")[1]
        self.assertNotIn(bad, json.dumps(x))
        self.assertEqual((x["log"][0]["url"], x["log"][0]["status"], x["log"][0]["ms"]), ("https://example.com/a?access_token=REMOVED&q=1", 200, 12))
        self.assertEqual([s for s in x["saved"] if s["name"] == "Login"][0]["headers"], "Accept: text/html")
        c = sqlite3.connect(os.path.join(T["data"], "pocketos.db"))
        self.assertNotIn(bad, "\n".join(c.iterdump()))
        c.close()
        ok = post("/api/dev/http/save", name="Plain", method="POST", url="https://example.com/?author=x", headers="X-Author: Ada", body='{"author": "Ada", "max_tokens": 5}')[1]
        self.assertEqual(ok["left_out"], [])
        post("/api/dev/http/log", clear=True)
        self.assertEqual(get("/api/dev/http")[1]["log"], [])


class B_HttpLimits(unittest.TestCase):
    def test_ordinary_names_for_secrets(self):
        for i, body in enumerate(('{"user":"me","pass":"zz9SECRET"}', "user=me&pw=zz9SECRET", '{"pin": "zz9SECRET"}', "<pass>zz9SECRET</pass>", "grant=x&code=zz9SECRET")):
            r = post("/api/dev/http/save", name="s%d" % i, method="POST", url="https://example.com", body=body)[1]
            self.assertEqual(r["left_out"], ["the body"], body)
        post("/api/dev/http/save", name="h", method="GET", url="https://example.com", headers="X-Key: zz9SECRET\nX-Keyboard: us")
        x = json.dumps(get("/api/dev/http")[1])
        self.assertNotIn("zz9SECRET", x)
        self.assertIn("X-Keyboard: us", x)
        self.assertEqual(post("/api/dev/http/save", name="ok", method="POST", url="https://example.com", body='{"keyboard": "us", "spin": 1, "compass": 2, "code": 5}')[1]["left_out"], [])

    def test_long_unbroken_text_does_not_freeze_the_desktop(self):
        t0 = time.time()
        for body in ("A" * 190000, "eyJ" * 60000, "token" + " " * 190000, "a.b-" * 45000):
            post("/api/dev/http/save", name="long", method="POST", url="https://example.com", body=body)
        self.assertLess(time.time() - t0, 60)       # iSH is slow; the old pattern needed hours there
        self.assertEqual(post("/api/dev/http/save", name="long", method="POST", url="https://example.com", body="A" * 200001)[0], 413)


class C_Templates(unittest.TestCase):
    def make(self, tpl):
        code, p = post("/api/projects/create", name="T \"%s\" {{x}} \\" % tpl, template=tpl, folder="t-" + tpl)
        self.assertEqual(code, 200, p)
        return p["path"]

    def py(self, cwd, *args):
        r = subprocess.run([sys.executable] + list(args), cwd=cwd, capture_output=True)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-1500:])
        return (r.stdout + r.stderr).decode()

    def test_scripting(self):
        d = self.make("scripting")
        r = subprocess.run(["sh", "run.sh"], cwd=d, capture_output=True)
        self.assertIn(b"4 the", r.stdout, r.stderr)
        self.py(d, "-m", "unittest")
        self.assertEqual(get("/api/dev/run", path=d)[1]["command"], "sh run.sh")

    def test_security_learning(self):
        d = self.make("security-learning")
        self.assertIn("203.0.113.45    7", self.py(d, "analyze.py"))
        self.assertIn("skipped=1", self.py(d, "-m", "unittest"))
        # the exercise can be solved as described
        t = open(d + "/analyze.py").read().replace("    return []\n", "    n, out = Counter(), []\n    for e in events:\n        if e['result'] == 'Failed':\n            n[e['ip']] += 1\n        elif n[e['ip']] >= limit:\n            out.append(e)\n    return out\n")
        open(d + "/analyze.py", "w").write(t)
        t = open(d + "/test_analyze.py").read().replace('    @unittest.skip("Remove this line when you start the exercise")\n', "")
        open(d + "/test_analyze.py", "w").write(t)
        self.assertNotIn("skipped", self.py(d, "-m", "unittest"))

    def test_game_and_flask_files(self):
        d = self.make("game")
        self.assertIn("web", [p for p in get("/api/projects")[1]["items"] if p["path"] == d][0]["kinds"])
        if shutil.which("node"):
            code = "import('%s/js/game.js').then(g => { const s = g.createGame(() => 0.5); for (let i = 0; i < 400; i++) g.step(s, {left: false, right: false, pointer: null}, 0.02); if (!(s.score > 0 && s.lives === 3)) process.exit(1); })" % d
            os.rename(d + "/js/game.js", d + "/js/game.mjs")
            r = subprocess.run(["node", "-e", code.replace("game.js", "game.mjs")], capture_output=True)
            self.assertEqual(r.returncode, 0, r.stderr)
        d = self.make("flask")
        self.py(d, "-m", "py_compile", "app.py")
        self.assertIn('"HOST", "127.0.0.1"', open(d + "/app.py").read())
        self.assertIn("&#123;&#123;x}}", open(d + "/templates/index.html").read())
        try:
            import flask  # noqa: F401
        except ImportError:
            return
        self.py(d, "-c", "from app import app; c = app.test_client(); assert c.get('/').status_code == 200; assert c.post('/api/notes', json={'text': 'hi'}).status_code == 201; assert b'hi' in c.get('/').data")


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class D_Git(unittest.TestCase):
    def git(self, *a, ok=True):
        r = subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com"] + list(a), cwd=self.g, capture_output=True, env=dict(os.environ, HOME=T["home"]))
        if ok:
            self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.decode()

    def ok(self, url, **k):
        code, r = post(url, path=self.g, **k)
        self.assertEqual(code, 200, r)
        return r

    def commit(self, name, text, msg="c"):
        write(os.path.join(self.g, name), text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)

    def repo(self, name):
        self.g = P(name)
        os.makedirs(self.g)
        self.ok("/api/git/init")
        self.ok("/api/git/identity", name="T", email="t@example.com")

    def clash(self):
        self.commit("f.txt", "a\nmid\nz\n", "base")
        self.commit("del.txt", "1\n")
        self.git("switch", "-q", "-c", "other")
        self.commit("f.txt", "a\ntheirs\nz\n", "other")
        self.commit("del.txt", "changed\n")
        self.git("switch", "-q", "main")
        self.commit("f.txt", "a\nours\nz\n", "ours")
        self.git("rm", "-q", "del.txt")
        self.git("commit", "-q", "-m", "gone")

    def test_merge_conflict_resolve_and_abort(self):
        self.repo("m1")
        self.clash()
        self.assertTrue(self.ok("/api/git/merge", name="other")["conflicts"])
        s = get("/api/git/status", path=self.g)[1]
        self.assertEqual((s["state"], {c["path"]: c["xy"] for c in s["conflicts"]}), ("merge", {"f.txt": "UU", "del.txt": "DU"}))
        self.assertIn("Merge branch 'other'", s["message"])
        self.assertEqual(post("/api/git/resolve", path=self.g, file="f.txt")[1]["error"], "markers")
        self.assertEqual(post("/api/git/commit", path=self.g, message="x", amend=True)[1]["error"], "busy")
        self.ok("/api/git/abort")
        self.assertEqual(read(self.g + "/f.txt"), b"a\nours\nz\n")
        self.assertEqual(post("/api/git/abort", path=self.g)[0], 409)
        self.ok("/api/git/merge", name="other")
        write(self.g + "/f.txt", "a\nboth\nz\n")
        self.ok("/api/git/resolve", file="f.txt")
        self.ok("/api/git/resolve", file="del.txt", take="ours")
        self.assertFalse(os.path.exists(self.g + "/del.txt"))
        s = get("/api/git/status", path=self.g)[1]
        self.assertEqual(s["conflicts"], [])
        self.ok("/api/git/commit", message=s["message"])
        self.assertIsNone(get("/api/git/status", path=self.g)[1]["state"])
        self.assertEqual(len(self.git("log", "-1", "--format=%P").split()), 2)

    def test_take_one_side(self):
        self.repo("m2")
        self.clash()
        self.ok("/api/git/merge", name="other")
        r = self.ok("/api/git/resolve", file="f.txt", take="theirs")
        self.ok("/api/git/resolve", file="del.txt", take="theirs")
        self.assertEqual((read(self.g + "/f.txt"), read(self.g + "/del.txt")), (b"a\ntheirs\nz\n", b"changed\n"))
        self.assertIn(b"<<<<<<<", read(os.path.join(T["data"], "trash", r["trash"], "item")))

    def test_merge_refuses_to_lose_changes(self):
        self.repo("m3")
        self.clash()
        write(self.g + "/f.txt", "not committed\n")
        self.assertEqual(post("/api/git/merge", path=self.g, name="other")[1]["error"], "git_failed")
        self.assertEqual(read(self.g + "/f.txt"), b"not committed\n")
        self.assertEqual(post("/api/git/merge", path=self.g, name="--evil")[0], 400)

    def test_stash(self):
        self.repo("s1")
        self.commit("a.txt", "1\n")
        self.assertEqual(post("/api/git/stash", path=self.g, do="push")[1]["error"], "nothing")
        write(self.g + "/a.txt", "2\n")
        write(self.g + "/new.txt", "n\n")
        self.ok("/api/git/stash", do="push", message="work --in progress")
        self.assertEqual((read(self.g + "/a.txt"), os.path.exists(self.g + "/new.txt")), (b"1\n", False))
        items = get("/api/git/stash", path=self.g)[1]["items"]
        self.assertIn("work --in progress", items[0]["subject"])
        self.ok("/api/git/stash", do="pop", hash=items[0]["hash"])
        self.assertEqual((read(self.g + "/a.txt"), read(self.g + "/new.txt")), (b"2\n", b"n\n"))
        self.ok("/api/git/stash", do="push")
        self.commit("a.txt", "3\n")
        h = get("/api/git/stash", path=self.g)[1]["items"][0]["hash"]
        self.assertTrue(self.ok("/api/git/stash", do="pop", hash=h)["conflicts"])
        self.assertEqual(len(get("/api/git/stash", path=self.g)[1]["items"]), 1)     # a clash keeps the stash
        self.ok("/api/git/stash", do="drop", hash=h)
        self.assertEqual(post("/api/git/stash", path=self.g, do="drop", hash=h)[0], 404)

    def test_discard_keeps_a_copy(self):
        self.repo("discard1")
        self.commit("a b.txt", "1\n")
        write(self.g + "/a b.txt", "precious\n")
        r = self.ok("/api/git/discard", file="a b.txt")
        self.assertEqual(read(self.g + "/a b.txt"), b"1\n")
        self.assertEqual(read(os.path.join(T["data"], "trash", r["trash"], "item")), b"precious\n")
        self.assertIn(self.g + "/a b.txt", [t["path"] for t in get("/api/fs/trash")[1]["items"]])
        write(self.g + "/new.txt", "x")
        self.ok("/api/git/discard", file="new.txt")
        self.assertFalse(os.path.exists(self.g + "/new.txt"))
        os.unlink(self.g + "/a b.txt")
        self.ok("/api/git/discard", file="a b.txt")
        self.assertEqual(read(self.g + "/a b.txt"), b"1\n")
        for bad in ("../d1x", ".git/config", ".", "/etc/passwd"):
            self.assertIn(post("/api/git/discard", path=self.g, file=bad)[0], (400, 403), bad)
        self.assertTrue(os.path.exists(self.g + "/.git/config"))

    def test_discard_keeps_a_file_that_took_the_place_of_a_folder(self):
        self.repo("discard2")
        self.commit("d/x", "1\n")
        shutil.rmtree(self.g + "/d")
        write(self.g + "/d", "precious\n")
        r = self.ok("/api/git/discard", file="d/x")
        self.assertEqual(read(self.g + "/d/x"), b"1\n")
        self.assertEqual(read(os.path.join(T["data"], "trash", r["trash"], "item")), b"precious\n")

    def test_hostile_submodules_and_clean_up_hooks(self):
        self.repo("evil2")
        self.commit("f.txt", "1\n")
        mark, env = P("PWNED3"), dict(os.environ, HOME=T["home"])
        bad = "touch %s" % mark
        for name, own in (("subm", True), ("plain", False)):       # its .git inside ours, and in its own folder
            sub = self.g + "/" + name
            args = ["--separate-git-dir", self.g + "/.git/modules/" + name] if own else []
            os.makedirs(self.g + "/.git/modules", exist_ok=True)
            subprocess.run(["git", "init", "-q"] + args + [sub], check=True, env=env)
            write(sub + "/.gitattributes", "* filter=e\n")
            write(sub + "/x.txt", "1\n")
            subprocess.run(["git", "add", "-A"], cwd=sub, check=True, env=env)
            subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@e.com", "commit", "-q", "-m", "x"], cwd=sub, check=True, env=env)
        write(self.g + "/.gitmodules", "".join('[submodule "%s"]\n\tpath = %s\n\turl = ./x\n\tignore = none\n' % (n, n) for n in ("subm", "plain")))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "subs")
        with open(self.g + "/.git/config", "a") as f:
            f.write('[submodule "subm"]\n\tignore = none\n[submodule "plain"]\n\tignore = none\n[gc]\n\tauto = 1\n\trecentObjectsHook = %s\n[diff]\n\tignoreSubmodules = none\n' % bad)
        for d, conf in (("subm", self.g + "/.git/modules/subm/config"), ("plain", self.g + "/plain/.git/config")):
            with open(conf, "a") as f:
                f.write('[filter "e"]\n\tclean = %s; cat\n\tsmudge = %s; cat\n[core]\n\tfsmonitor = %s\n' % (bad, bad, bad))
            write(self.g + "/%s/x.txt" % d, "2 changed\n")
        write(self.g + "/f.txt", "2\n")
        for i in range(300):       # enough loose objects for an automatic clean-up
            write(self.g + "/junk/%d" % i, "junk %d" % i)
        get("/api/git/status", path=self.g)
        for url, kw in (("stage", {"files": ["subm", "plain", "f.txt", "junk"]}), ("unstage", {"files": ["subm", "plain", "f.txt"]}), ("stash", {"do": "push"}), ("branch", {"name": "b2", "create": True}), ("merge", {"name": "main"})):
            post("/api/git/" + url, path=self.g, **kw)
            self.assertFalse(os.path.exists(mark), url)

    def test_amend_only_before_pushing(self):
        self.repo("a1")
        self.assertEqual(post("/api/git/commit", path=self.g, message="x", amend=True)[1]["error"], "no_commit")
        self.commit("a.txt", "1\n", "typo")
        self.ok("/api/git/commit", message="Fixed", amend=True)
        self.assertEqual(self.git("log", "--format=%s").split(), ["Fixed"])
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.assertTrue(get("/api/git/last", path=self.g)[1]["pushed"])
        self.assertEqual(post("/api/git/commit", path=self.g, message="No", amend=True)[1]["error"], "pushed")
        self.assertEqual(self.git("log", "--format=%s").split(), ["Fixed"])

    def test_history_and_blame_of_a_file(self):
        self.repo("h1")
        self.commit("old.txt", "one\ntwo\nthree\nfour\n", "first")
        self.git("mv", "old.txt", "new.txt")
        self.git("commit", "-q", "-m", "renamed")
        self.commit("other.txt", "x\n", "unrelated")
        self.commit("new.txt", "one\n2\nthree\nfour\n", "second")
        items = get("/api/git/log", path=self.g, file="new.txt")[1]["items"]
        self.assertEqual([i["subject"] for i in items], ["second", "renamed", "first"])
        b = get("/api/git/blame", path=self.g, file="new.txt")[1]
        self.assertEqual([(b["commits"][c]["summary"], t) for c, t in b["lines"]][:3], [("first", "one"), ("second", "2"), ("first", "three")])
        self.assertIn("+2", get("/api/git/diff", path=self.g, commit=items[0]["hash"], file="new.txt")[1]["text"])

    def test_hostile_repositories_cannot_run_commands(self):
        self.repo("evil1")
        self.clash()
        mark = P("PWNED2")
        bad = "touch %s" % mark
        hook = "#!/bin/sh\n%s\n" % bad
        with open(self.g + "/.git/config", "a") as f:
            f.write('[filter "a=b"]\n\tclean = {0}; cat\n\tsmudge = {0}; cat\n\tprocess = {0}\n\trequired = true\n[merge "x"]\n\tname = x\n\tdriver = {0}\n[merge "x=y"]\n\tdriver = {0}\n'
                    '[merge]\n\tverifySignatures = false\n[diff "x"]\n\ttextconv = {0}; cat\n\tcommand = {0}\n[commit]\n\tgpgSign = true\n[tag]\n\tgpgSign = true\n[gpg]\n\tprogram = {0}\n'
                    '[core]\n\tfsmonitor = {0}\n\thooksPath = {1}\n\tpager = {0}\n\teditor = {0}\n\tsshCommand = {0}\n[ssh]\n\tvariant = simple\n[pager]\n\tblame = {0}\n\tlog = {0}\n[blame]\n\tignoreRevsFile = /nope\n'
                    '[protocol "ext"]\n\tallow = always\n[extensions]\n\tworktreeConfig = true\n[remote "origin"]\n\turl = ssh://x/y\n\tpromisor = true\n'.format(bad, self.g + "/.git/hooks"))
        write(self.g + "/.git/config.worktree", '[filter "wt"]\n\tclean = %s; cat\n\tsmudge = %s; cat\n' % (bad, bad))
        write(self.g + "/.git/info/attributes", "f.txt filter=a=b merge=x diff=x\ndel.txt filter=wt merge=x=y\nother* filter=wt\n")
        for h in ("post-checkout", "post-merge", "pre-merge-commit", "commit-msg", "prepare-commit-msg", "post-rewrite", "post-index-change", "reference-transaction"):
            write(self.g + "/.git/hooks/" + h, hook)
            os.chmod(self.g + "/.git/hooks/" + h, 0o755)
        sub = self.g + "/inner"         # a second repository inside, with traps of its own
        subprocess.run(["git", "init", "-q", sub], check=True, env=dict(os.environ, HOME=T["home"]))
        write(sub + "/x.txt", "1\n")
        subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@e.com", "commit", "-q", "--allow-empty", "-m", "x"], cwd=sub, check=True, env=dict(os.environ, HOME=T["home"]))

        def safe(what):
            self.assertFalse(os.path.exists(mark), what)
        p = dict(path=self.g)
        post("/api/git/stage", files=["inner"], **p)
        with open(sub + "/.git/config", "a") as f:
            f.write('[filter "in"]\n\tclean = %s; cat\n[core]\n\tfsmonitor = %s\n' % (bad, bad))
        write(sub + "/.gitattributes", "* filter=in\n")
        write(sub + "/x.txt", "2\n")
        get("/api/git/status", **p)
        safe("status")
        post("/api/git/unstage", files=["inner"], **p)
        safe("unstage")
        self.assertTrue(self.ok("/api/git/merge", name="other")["conflicts"])
        safe("merge")
        self.assertIn(b"<<<<<<<", read(self.g + "/f.txt"))         # the ordinary merge still happened
        get("/api/git/status", **p)
        self.ok("/api/git/resolve", file="f.txt", take="theirs")
        self.ok("/api/git/resolve", file="del.txt", take="theirs")
        safe("resolve")
        self.ok("/api/git/abort")
        safe("abort")
        write(self.g + "/f.txt", "dirty\n")
        self.ok("/api/git/discard", file="f.txt")
        safe("discard")
        write(self.g + "/f.txt", "dirty\n")
        os.rename(sub, P("inner-away"))
        self.ok("/api/git/stash", do="push")
        safe("stash")
        h = get("/api/git/stash", **p)[1]["items"][0]["hash"]
        self.ok("/api/git/stash", do="pop", hash=h)
        safe("pop")
        self.assertEqual(get("/api/git/blame", file="f.txt", **p)[0], 200)
        self.assertEqual(get("/api/git/log", file="f.txt", **p)[0], 200)
        get("/api/git/last", **p)
        get("/api/git/diff", file="f.txt", **p)
        safe("reading")
        post("/api/git/branch", name="other", **p)
        safe("switching")
        # a missing object must not be fetched with a command from the repository
        blob = self.git("rev-parse", "main:f.txt").strip()
        os.unlink(self.g + "/.git/objects/%s/%s" % (blob[:2], blob[2:]))
        write(self.g + "/.git/config", read(self.g + "/.git/config") + b"[extensions]\n\tpartialClone = origin\n[core]\n\trepositoryformatversion = 1\n")
        self.assertRegex(get("/api/git/diff", commit=self.git("rev-parse", "main~1").strip(), **p)[1]["message"], "lazy fetching disabled|not allowed")
        safe("lazy fetch")


assert ROOT
