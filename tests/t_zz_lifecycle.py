"""Runs last: it kills and restarts the backend."""
import os
import signal
import socket
import subprocess
import sys
import unittest

from harness import ROOT, T, P, call, free_port, get, post, start_backend
from t_core import D_Servers


class F_Lifecycle(unittest.TestCase):
    def test_second_copy_refuses_to_start(self):
        env = dict(os.environ, HOME=T["home"], POCKETOS_HOME=T["data"], POCKETOS_PORT=str(free_port()), PYTHONPATH=ROOT)
        p = subprocess.run([sys.executable, "-m", "pocketd", "serve"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        self.assertEqual(p.returncode, 3, p.stdout)

    def test_z_crash_restart_and_clean_stop(self):
        post("/api/fs/write", path=P("persist.md"), text="kept", create=True)
        T["proc"].send_signal(signal.SIGKILL)
        T["proc"].wait()
        with self.assertRaises(OSError):
            call("GET", "/api/hello")
        start_backend()
        self.assertEqual(get("/api/fs/read", path=P("persist.md"))[1]["text"], "kept", "pairing and files survive a crash")
        port = free_port()
        os.makedirs(P("pub"), exist_ok=True)
        sid = post("/api/servers/save", name="x", dir=P("pub"), port=port)[1]["id"]
        post("/api/servers/start", id=sid)
        D_Servers.wait_state(self, sid, "running")
        for _ in range(3):     # some systems hand the signal to a worker thread
            get("/api/ping")
        T["proc"].terminate()
        self.assertEqual(T["proc"].wait(15), 0)
        with socket.socket() as s:
            self.assertNotEqual(s.connect_ex(("127.0.0.1", port)), 0, "development servers stop with the backend")
