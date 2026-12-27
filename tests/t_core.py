"""Core backend: security, files, terminal, servers, workspace, lifecycle."""
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import unittest

from harness import T, WS, P, call, free_port, get, post


class A_Security(unittest.TestCase):
    def test_listens_on_loopback_only(self):
        hexport = "%04X" % T["port"]
        try:
            rows = [r.split()[1] for r in open("/proc/net/tcp").read().splitlines()[1:]]
            self.assertIn("0100007F:" + hexport, rows)
            self.assertNotIn("00000000:" + hexport, rows)
        except OSError:
            self.skipTest("/proc/net/tcp is not available here")

    def test_unpaired_browser_is_refused(self):
        for m, p in (("GET", "/api/fs/list"), ("POST", "/api/term/open"), ("POST", "/api/fs/trash"), ("GET", "/api/sys")):
            self.assertEqual(call(m, p, {} if m == "POST" else None, cookie=False)[0], 401, p)
        self.assertEqual(WS("x", cookie=False).status, 401)

    def test_cookie_flags(self):
        self.assertIn("HttpOnly", T["cookie_attrs"])
        self.assertIn("SameSite=Strict", T["cookie_attrs"])

    def test_other_sites_are_refused(self):
        self.assertEqual(call("POST", "/api/fs/mkdir", {"path": P("evil")}, {"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(call("POST", "/api/fs/mkdir", {"path": P("evil")}, {"Origin": "http://127.0.0.1:3000"})[0], 403)
        self.assertEqual(call("POST", "/api/fs/mkdir", {"path": P("evil")}, {"X-Pocket": None})[0], 403)
        self.assertEqual(call("GET", "/api/fs/list", headers={"Sec-Fetch-Site": "same-site"})[0], 403)
        self.assertFalse(os.path.exists(P("evil")))

    def test_dns_rebinding_is_refused(self):
        self.assertEqual(call("GET", "/api/fs/list", host="evil.example:%d" % T["port"])[0], 403)

    def test_websocket_needs_own_origin(self):
        t = post("/api/term/open")[1]["id"]
        self.assertEqual(WS(t, origin="http://evil.example").status, 403)
        self.assertEqual(WS(t, origin=None).status, 403)
        post("/api/term/close", id=t)

    def test_a_leaked_cookie_alone_cannot_act(self):
        # Cookies are shared by all localhost ports, so a project's server may see ours.
        self.assertEqual(call("POST", "/api/term/open", {}, {"X-Pocket": "1"})[0], 401)
        t = post("/api/term/open")[1]["id"]
        self.assertEqual(WS(t, key=False).status, 401)
        post("/api/term/close", id=t)
        junk = {"Cookie": "pocketos_session=%s; %s" % ("j" * 40, T["cookie"])}
        self.assertEqual(call("GET", "/api/ping", headers=junk)[0], 200, "a planted cookie must not lock the desktop")

    def test_old_pins_expire(self):
        p = os.path.join(T["data"], "run", "pin")
        os.utime(p, (time.time() - 700,) * 2)
        code, r = call("POST", "/api/pair", {"pin": open(p).read().strip()}, cookie=False)
        self.assertEqual(code, 403)
        self.assertIn("expired", r["message"])

    def test_path_restrictions(self):
        os.symlink("/etc", P("sneaky"))
        for p in ("/etc/passwd", P("..", "..", "..", "etc", "passwd"), P("sneaky", "passwd"), "relative", "~root/x", "", P(".pocketos", "sessions.json"), "/proc/self/environ"):
            code, r = get("/api/fs/read", path=p)
            self.assertIn(code, (400, 403), "%s -> %s" % (p, r))
        self.assertEqual(post("/api/fs/write", path=P("sneaky", "x"), text="", create=True)[0], 403)
        self.assertEqual(post("/api/fs/move", **{"from": P("sneaky"), "to": "/etc/x"})[0], 403)
        self.assertEqual(post("/api/fs/trash", path=T["home"])[0], 400)
        self.assertEqual(post("/api/fs/trash", path=T["data"])[0], 403)
        self.assertEqual(post("/api/fs/trash", path=P("sneaky"))[0], 200)
        self.assertTrue(os.path.exists("/etc/passwd"))

    def test_static_traversal(self):
        for p in ("/s/abc/../../pocketd/auth.py", "/s/abc/%2e%2e/pos", "/../pos"):
            self.assertEqual(call("GET", p, raw=True)[0].status, 404, p)

    def test_html_files_never_run_in_the_desktop(self):
        open(P("x.html"), "w").write("<script>1</script>")
        r, _ = call("GET", "/api/fs/raw?path=" + P("x.html"), raw=True)
        self.assertIn("attachment", r.getheader("Content-Disposition"))
        self.assertIn("sandbox", r.getheader("Content-Security-Policy"))

    def test_zz_pin_guessing_is_limited(self):
        codes = [call("POST", "/api/pair", {"pin": "nope"}, cookie=False)[0] for _ in range(7)]
        self.assertEqual(codes[0], 403)
        self.assertEqual(codes[-2:], [429, 429])


class B_Files(unittest.TestCase):
    def test_desktop_to_ish_and_back(self):
        code, r = post("/api/fs/write", path=P("from-desktop.txt"), text="héllo\n", create=True)
        self.assertEqual(code, 200, r)
        self.assertEqual(open(P("from-desktop.txt"), encoding="utf-8").read(), "héllo\n")
        subprocess.check_call(["sh", "-c", 'echo made in shell > "$0"', P("from-shell.txt")])
        self.assertIn("from-shell.txt", [i["name"] for i in get("/api/fs/list", path=T["home"])[1]["items"]])
        self.assertEqual(get("/api/fs/read", path=P("from-shell.txt"))[1]["text"], "made in shell\n")

    def test_never_overwrites_silently(self):
        open(P("a.txt"), "w").write("one")
        self.assertEqual(post("/api/fs/write", path=P("a.txt"), text="two", create=True)[0], 409)
        tag = get("/api/fs/read", path=P("a.txt"))[1]["etag"]
        time.sleep(0.02)
        open(P("a.txt"), "w").write("changed elsewhere")
        code, r = post("/api/fs/write", path=P("a.txt"), text="two", etag=tag)
        self.assertEqual((code, r["error"]), (409, "changed"))
        self.assertEqual(open(P("a.txt")).read(), "changed elsewhere")
        self.assertEqual(post("/api/fs/write", path=P("a.txt"), text="two", force=True)[0], 200)
        open(P("b.txt"), "w").write("b")
        self.assertEqual(post("/api/fs/move", **{"from": P("b.txt"), "to": P("a.txt")})[0], 409)
        self.assertEqual(open(P("a.txt")).read(), "two")

    def test_save_keeps_mode_and_line_endings(self):
        with open(P("run.sh"), "wb") as f:
            f.write(b"echo hi\r\necho yo\r\n")
        os.chmod(P("run.sh"), 0o755)
        r = get("/api/fs/read", path=P("run.sh"))[1]
        self.assertEqual((r["eol"], r["text"]), ("\r\n", "echo hi\necho yo\n"))
        post("/api/fs/write", path=P("run.sh"), text=r["text"] + "exit\n", etag=r["etag"], eol=r["eol"])
        self.assertEqual(open(P("run.sh"), "rb").read(), b"echo hi\r\necho yo\r\nexit\r\n")
        self.assertEqual(os.stat(P("run.sh")).st_mode & 0o777, 0o755)

    def test_folders_copy_move_trash_restore(self):
        self.assertEqual(post("/api/fs/mkdir", path=P("d1"))[0], 200)
        self.assertEqual(post("/api/fs/mkdir", path=P("d1"))[0], 409)
        open(P("d1", "f"), "w").write("x")
        self.assertEqual(post("/api/fs/copy", **{"from": P("d1"), "folder": T["home"]})[1]["name"], "d1 copy")
        self.assertEqual(post("/api/fs/copy", **{"from": P("d1"), "folder": P("d1")})[0], 400)
        self.assertEqual(post("/api/fs/move", **{"from": P("d1"), "to": P("d1", "in")})[0], 400)
        self.assertEqual(post("/api/fs/move", **{"from": P("d1 copy"), "to": P("d2")})[0], 200)
        tid = post("/api/fs/trash", path=P("d2"))[1]["id"]
        self.assertFalse(os.path.exists(P("d2")))
        self.assertEqual(post("/api/fs/restore", id=tid)[0], 200)
        self.assertEqual(open(P("d2", "f")).read(), "x")
        tid = post("/api/fs/trash", path=P("d2"))[1]["id"]
        self.assertEqual(post("/api/fs/purge", id=tid)[0], 400)
        self.assertEqual(post("/api/fs/purge", id="../..", confirm=True)[0], 400)
        self.assertEqual(post("/api/fs/purge", id=tid, confirm=True)[0], 200)

    def test_search_upload_download_zip_hash(self):
        os.makedirs(P("s", "deep"), exist_ok=True)
        open(P("s", "deep", "needle.py"), "w").write("a\nfind_me = 1\n")
        self.assertEqual(len(get("/api/fs/search", path=P("s"), q="NEEDLE")[1]["items"]), 1)
        hit = get("/api/fs/search", path=P("s"), q="find_me", content=1)[1]["items"][0]
        self.assertEqual((hit["line"], hit["name"]), (2, "needle.py"))
        blob = os.urandom(200000)
        code, r = call("PUT", "/api/fs/upload?folder=%s&name=b.bin" % P("s"), blob)
        self.assertEqual((code, r["name"]), (200, "b.bin"))
        self.assertEqual(call("PUT", "/api/fs/upload?folder=%s&name=b.bin" % P("s"), b"2")[1]["name"], "b copy.bin")
        res, got = call("GET", "/api/fs/raw?dl=1&path=" + P("s", "b.bin"), raw=True)
        self.assertEqual(got, blob)
        res, got = call("GET", "/api/fs/raw?path=" + P("s", "b.bin"), headers={"Range": "bytes=10-19"}, raw=True)
        self.assertEqual((res.status, got), (206, blob[10:20]))
        self.assertEqual(call("GET", "/api/fs/zip?path=" + P("s"), raw=True)[1][:2], b"PK")
        import hashlib
        self.assertEqual(get("/api/fs/hash", path=P("s", "b.bin"))[1]["hashes"]["sha256"], hashlib.sha256(blob).hexdigest())
        self.assertEqual(get("/api/fs/read", path=P("s", "b.bin"))[0], 415)


    def test_names_that_are_not_utf8(self):
        os.makedirs(P("odd"))
        with open(os.path.join(os.fsencode(P("odd")), b"caf\xe9.txt"), "wb"):
            pass
        code, r = get("/api/fs/list", path=P("odd"))
        self.assertEqual((code, len(r["items"])), (200, 1))
        self.assertEqual(call("GET", "/api/fs/zip?path=" + P("odd"), raw=True)[0].status, 200)
        self.assertEqual(post("/api/fs/move", **{"from": r["items"][0]["path"], "to": P("odd", "cafe.txt")})[0], 200)

    def test_two_saves_at_once(self):
        import threading
        open(P("race"), "w").write("0")
        for _ in range(6):
            tag = get("/api/fs/read", path=P("race"))[1]["etag"]
            codes = []
            ts = [threading.Thread(target=lambda n=n: codes.append(post("/api/fs/write", path=P("race"), text="v%d%s" % (n, tag), etag=tag)[0])) for n in range(3)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            self.assertEqual(sorted(codes), [200, 409, 409])


class C_Terminal(unittest.TestCase):
    def setUp(self):
        self.t = post("/api/term/open", cols=80, rows=24)[1]["id"]
        self.ws = WS(self.t)

    def tearDown(self):
        self.ws.close()
        post("/api/term/close", id=self.t)

    def run_cmd(self, cmd, want):
        self.ws.send(cmd.encode() + b"\n")
        return self.ws.until(want)

    def test_real_shell_output_errors_and_cwd(self):
        self.run_cmd("echo $((6*7))-ok", b"42-ok")
        self.run_cmd("ls /definitely-missing", b"No such file")
        self.run_cmd("mkdir -p kept && cd kept && pwd", os.path.join(T["home"], "kept").encode() + b"\r\n")
        self.run_cmd("touch made-here; echo d''one", b"done")
        self.assertTrue(os.path.exists(P("kept", "made-here")))
        info = [i for i in get("/api/term/list")[1]["items"] if i["id"] == self.t][0]
        self.assertEqual(info["cwd"], P("kept"))

    def test_resize_and_tty(self):
        self.ws.send(json.dumps({"cols": 101, "rows": 33}).encode(), 1)
        time.sleep(0.3)
        self.run_cmd("stty size", b"33 101")
        self.run_cmd("test -t 0 && echo is''tty", b"istty")

    def test_ctrl_c_stops_a_running_command(self):
        self.ws.send(b"sleep 100\n")
        time.sleep(1)
        self.assertTrue([i for i in get("/api/term/list")[1]["items"] if i["id"] == self.t][0]["busy"])
        self.ws.send(b"\x03")
        self.run_cmd("echo ba''ck", b"back")

    def test_kill_button_stops_a_stubborn_command(self):
        self.ws.send(b"sh -c 'trap \"\" INT TERM; while :; do sleep 1; done'\n")
        time.sleep(1.5)
        self.ws.send(b"\x03")
        self.assertTrue(post("/api/term/kill", id=self.t)[1]["killed"])
        self.run_cmd("echo ali''ve", b"alive")

    def test_reconnect_resumes_where_it_left_off(self):
        self.run_cmd("echo fir''st", b"first")
        pos = self.ws.pos
        self.ws.send(b"sleep 1; echo sec''ond\n")
        self.ws.close()
        time.sleep(1.5)
        self.ws = WS(self.t, pos)
        text = self.ws.until(b"second")
        self.assertNotIn(b"first", text)

    def test_big_output(self):
        self.ws.send(b"i=0; while [ $i -lt 3000 ]; do echo line-$i-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx; i=$((i+1)); done; echo EN''D\n")
        self.assertIn(b"line-2999-", self.ws.until(b"END", 60))

    def test_exit_is_reported(self):
        self.ws.send(b"exit 7\n")
        self.ws.s.settimeout(20)
        while self.ws.exit is None:
            self.ws.step()
        self.assertEqual(self.ws.exit, 7)

    def test_http_fallback(self):
        post("/api/term/input", id=self.t, data="echo pol''led\n")
        at, text = 0, b""
        for _ in range(20):
            r = get("/api/term/poll", id=self.t, **{"from": at})[1]
            chunk = base64.b64decode(r["data"])
            at, text = r["at"] + len(chunk), text + chunk
            if b"polled" in text:
                return
        self.fail(text)

    def test_the_shell_is_collected_only_after_its_jobs(self):
        """Otherwise iSH crashes as a whole (see _bury in pocketd/term.py)."""
        code = """
import os, sys, time
from pocketd import config, term
config.ensure_dirs()
def state(t):
    try:
        os.waitid(os.P_PID, t.proc.pid, os.WEXITED | os.WNOWAIT | os.WNOHANG)
        return 'waiting'
    except ChildProcessError:
        return 'collected'
t = term.Term('/tmp', 80, 24)
t.write(b'sleep 3 &\\nexit 3\\n')
end = time.monotonic() + 40
while t.exit is None and time.monotonic() < end: time.sleep(.1)
print(t.exit, state(t), t.buried)
time.sleep(4)
t2 = term.TERMS['x'] = term.Term('/tmp', 80, 24)
t2.write(b'nohup sleep 500 >/dev/null &\\n')
end = time.monotonic() + 40
while not t2._members() and time.monotonic() < end: time.sleep(.1)
term.close_all()
print(state(t), state(t2), t2._members())
""".replace('\\\\', '\\')
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        out = subprocess.run([sys.executable, "-c", code], cwd=root, env=dict(os.environ, POCKETOS_HOME=P("bury"), PYTHONPATH=os.path.join(root, "shim") + ":" + root), capture_output=True, text=True)
        self.assertEqual(out.stdout.split("\n")[:2], ["3 waiting False", "collected collected []"], out.stderr)

    def test_closed_terminals_release_everything(self):
        fds = lambda: len(os.listdir("/proc/%d/fd" % T["proc"].pid))
        before = fds()
        for _ in range(6):
            post("/api/term/close", id=post("/api/term/open")[1]["id"])
        end = time.time() + 15
        while fds() > before + 1 and time.time() < end:
            time.sleep(.3)
        self.assertLessEqual(fds(), before + 1)

    def test_python_sleep_works(self):
        self.run_cmd("python3 -c 'import time; time.sleep(0.2); print(\"sle\"+\"pt\")'", b"slept")


class D_Servers(unittest.TestCase):
    def wait_state(self, sid, state, secs=40):
        end = time.monotonic() + secs
        while time.monotonic() < end:
            s = [i for i in get("/api/servers")[1]["items"] if i["id"] == sid][0]
            if s["state"] == state:
                return s
            time.sleep(0.3)
        self.fail("%s, log: %s" % (s, get("/api/servers/log", id=sid)[1]["text"]))

    def test_static_server_lifecycle(self):
        os.makedirs(P("site"), exist_ok=True)
        open(P("site", "index.html"), "w").write("<h1>hi</h1>")
        port = free_port()
        sid = post("/api/servers/save", name="site", dir=P("site"), port=port)[1]["id"]
        self.assertEqual(self.wait_state(sid, "stopped")["pid"], None)
        self.assertEqual(post("/api/servers/start", id=sid)[0], 200)
        self.wait_state(sid, "running")
        r, body = call("GET", "/", port=port, raw=True, cookie=False)
        self.assertEqual((body, r.getheader("Cache-Control")), (b"<h1>hi</h1>", "no-store"))
        self.assertIn('"GET / HTTP/1.1" 200', get("/api/servers/log", id=sid)[1]["text"])
        first = self.wait_state(sid, "running")["pid"]
        self.assertEqual(post("/api/servers/restart", id=sid)[0], 200)
        self.assertNotEqual(self.wait_state(sid, "running")["pid"], first)
        self.assertEqual(post("/api/servers/stop", id=sid)[1]["state"], "stopped")
        with socket.socket() as s:
            self.assertNotEqual(s.connect_ex(("127.0.0.1", port)), 0)
        self.assertEqual(post("/api/servers/delete", id=sid)[0], 200)

    def test_original_http_server_command(self):
        port = free_port()
        sid = post("/api/servers/save", name="classic", dir=T["home"], port=port, cmd="python3 -m http.server $PORT --bind 0.0.0.0")[1]["id"]
        post("/api/servers/start", id=sid)
        self.wait_state(sid, "running")
        post("/api/servers/stop", id=sid)

    def test_private_files_are_never_published(self):
        port = free_port()
        self.assertEqual(post("/api/servers/save", dir=T["home"], port=port)[1]["error"], "private")
        os.makedirs(P("pub"), exist_ok=True)
        open(P("pub", ".env"), "w").write("SECRET")
        open(P("pub", "ok.txt"), "w").write("ok")
        sid = post("/api/servers/save", dir=P("pub"), port=port)[1]["id"]
        post("/api/servers/start", id=sid)
        self.wait_state(sid, "running")
        codes = [call("GET", p, port=port, raw=True, cookie=False, host=h)[0].status for p, h in
                 (("/ok.txt", "127.0.0.1:%d" % port), ("/.env", None), ("/%2eenv", None), ("/ok.txt", "evil.example"))]
        self.assertEqual(codes, [200, 404, 404, 403])
        post("/api/servers/delete", id=sid)

    def test_programs_get_time_to_finish(self):
        os.makedirs(P("grace"), exist_ok=True)
        open(P("grace", "g.py"), "w").write("import signal, sys, time, os, socket\ns = socket.socket(); s.bind(('127.0.0.1', int(os.environ['PORT']))); s.listen(5)\ndef bye(*a):\n    time.sleep(0.5); open('flushed', 'w').close(); os._exit(0)\nsignal.signal(signal.SIGTERM, bye)\nwhile True:\n    time.sleep(0.2)\n")
        sid = post("/api/servers/save", dir=P("grace"), port=free_port(), cmd="python3 g.py; true")[1]["id"]
        post("/api/servers/start", id=sid)
        self.wait_state(sid, "running")
        self.assertEqual(post("/api/servers/stop", id=sid)[1]["state"], "stopped")
        self.assertTrue(os.path.exists(P("grace", "flushed")))

    def test_failures_are_reported(self):
        port = free_port()
        sid = post("/api/servers/save", name="bad", dir=T["home"], port=port, cmd="echo boom >&2; exit 3")[1]["id"]
        post("/api/servers/start", id=sid)
        self.assertEqual(self.wait_state(sid, "exited")["code"], 3)
        self.assertIn("boom", get("/api/servers/log", id=sid)[1]["text"])
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", port))
            s.listen(1)
            self.assertEqual(post("/api/servers/start", id=sid)[1]["error"], "port_busy")
        self.assertEqual(post("/api/servers/save", dir=T["home"], port=T["port"])[0], 400)


class E_Workspace(unittest.TestCase):
    def test_projects(self):
        r = get("/api/projects")[1]
        sug = {s["name"]: s["path"] for s in r["suggested"]}
        self.assertEqual(sug["Hollowmere"], P("code", "Hollowmere"))
        self.assertIsNone(sug["LotLaunch"])
        self.assertIn("My Old Thing", sug)
        for tpl in ("web", "static", "python", "docs", "general"):
            code, p = post("/api/projects/create", name="Demo " + tpl, template=tpl)
            self.assertEqual(code, 200, p)
            self.assertTrue(os.path.isfile(os.path.join(p["path"], "README.md")))
        self.assertEqual(post("/api/projects/create", name="Demo web", template="web")[0], 409)
        out = subprocess.run([sys.executable, "-m", "unittest"], cwd=P("Projects", "demo-python"), capture_output=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        post("/api/projects/remove", id=p["id"])
        self.assertTrue(os.path.isdir(p["path"]))
        self.assertTrue(get("/api/projects/activity", path=P("Projects", "demo-web"))[1]["files"])

    def test_tasks_and_notes_from_the_old_app(self):
        old = get("/api/tasks")[1]["items"]
        self.assertIn("old task", [t["title"] for t in old])
        tid = post("/api/tasks/save", title="new", priority="low", due="2027-01-01")[1]["id"]
        post("/api/tasks/save", id=tid, done=True)
        self.assertTrue([t for t in get("/api/tasks")[1]["items"] if t["id"] == tid][0]["done"])
        post("/api/tasks/delete", id=tid)
        self.assertEqual(post("/api/notes/export", folder=P("Documents", "Notes"))[1]["made"], 1)
        self.assertIn("hello", open(P("Documents", "Notes", "Idea- a-b.md")).read())
        self.assertTrue([f for f in os.listdir(os.path.join(T["data"], "backups")) if f.startswith("db-before-update-")])

    def test_git(self):
        if not shutil.which("git"):
            self.skipTest("git is not installed")
        g = P("repo")
        os.makedirs(g)
        self.assertEqual(get("/api/git/status", path=g)[1]["error"], "not_repo")
        self.assertEqual(post("/api/git/init", path=g)[0], 200)
        self.assertEqual(post("/api/git/identity", path=g, name="Test", email="t@example.com")[0], 200)
        open(os.path.join(g, "ünï code.txt"), "w").write("1\n")
        open(os.path.join(g, "b.txt"), "w").write("b\n")
        s = get("/api/git/status", path=g)[1]
        self.assertEqual({c["path"] for c in s["changed"]}, {"ünï code.txt", "b.txt"})
        post("/api/git/stage", path=g, files=["ünï code.txt", "b.txt"])
        post("/api/git/unstage", path=g, files=["b.txt"])
        s = get("/api/git/status", path=g)[1]
        self.assertEqual(([c["path"] for c in s["staged"]], [c["path"] for c in s["changed"]]), (["ünï code.txt"], ["b.txt"]))
        code, r = post("/api/git/commit", path=g, message="First\n\nbody")
        self.assertEqual(code, 200, r)
        open(os.path.join(g, "ünï code.txt"), "w").write("2\n")
        self.assertIn("+2", get("/api/git/diff", path=g, file="ünï code.txt")[1]["text"])
        self.assertIn("+b", get("/api/git/diff", path=g, file="b.txt", untracked=1)[1]["text"])
        self.assertEqual(post("/api/git/branch", path=g, name="feature/x", create=True)[0], 200)
        self.assertEqual(post("/api/git/branch", path=g, name="--evil")[0], 400)
        self.assertEqual(get("/api/git/status", path=g)[1]["branch"], "feature/x")
        self.assertEqual(len(get("/api/git/branches", path=g)[1]["items"]), 2)
        log = get("/api/git/log", path=g)[1]["items"]
        self.assertEqual(log[0]["subject"], "First")
        self.assertIn("First", get("/api/git/diff", path=g, commit=log[0]["hash"])[1]["text"])

    def test_hostile_repositories_cannot_run_commands(self):
        if not shutil.which("git"):
            self.skipTest("git is not installed")
        g, mark = P("hostile"), P("PWNED")
        os.makedirs(g)
        post("/api/git/init", path=g)
        with open(os.path.join(g, ".git", "config"), "a") as f:
            f.write('[filter "x"]\n\tclean = touch %s; cat\n\tsmudge = touch %s; cat\n\trequired = true\n[core]\n\tfsmonitor = touch %s\n[diff "x"]\n\ttextconv = touch %s; cat\n' % ((mark,) * 4))
        open(os.path.join(g, ".gitattributes"), "w").write("* filter=x diff=x\n")
        open(os.path.join(g, "a.txt"), "w").write("a\n")
        get("/api/git/status", path=g)
        self.assertEqual(post("/api/git/stage", path=g, files=["a.txt"])[0], 200)
        get("/api/git/diff", path=g, file="a.txt", staged=1)
        self.assertFalse(os.path.exists(mark))
        # a bare repository smuggled inside a normal clone
        sub = os.path.join(g, "docs")
        for d in ("objects", "refs"):
            os.makedirs(os.path.join(sub, d))
        open(os.path.join(sub, "HEAD"), "w").write("ref: refs/heads/main\n")
        open(os.path.join(sub, "config"), "w").write('[core]\n\tbare = false\n\tworktree = .\n[filter "y"]\n\tclean = touch %s; cat\n' % mark)
        open(os.path.join(sub, ".gitattributes"), "w").write("* filter=y\n")
        open(os.path.join(sub, "b.txt"), "w").write("b\n")
        get("/api/git/status", path=sub)
        post("/api/git/stage", path=sub, files=["b.txt"])
        self.assertFalse(os.path.exists(mark))

    def test_settings_system_and_http_tool(self):
        post("/api/settings", accent="blue")
        self.assertEqual(get("/api/settings")[1]["accent"], "blue")
        self.assertEqual(get("/api/sys")[1]["home"], T["home"])
        code, r = post("/api/http", url="http://127.0.0.1:%d/" % T["port"])
        self.assertEqual((code, r["status"]), (200, 200))
        self.assertEqual(post("/api/http", url="file:///etc/passwd")[0], 400)
        caps = {c["name"]: c for c in get("/api/caps")[1]["items"]}
        self.assertEqual([c for c in caps.values() if c["level"] == "failed" and c["name"] != "Alpine packages"], [])
