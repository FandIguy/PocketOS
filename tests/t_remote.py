"""Saved SSH connections."""
import os
import socket
import threading
import unittest

from harness import P, free_port, get, post


class R_Remote(unittest.TestCase):
    def test_hosts_that_look_like_options_are_refused(self):
        for bad in ({"host": "-oProxyCommand=id", "user": "pi"}, {"host": "a b", "user": "pi"}, {"host": "x;id", "user": "pi"}, {"host": "$(id)", "user": "pi"},
                    {"host": "pi.local", "user": "-l"}, {"host": "pi.local", "user": "a@b"}, {"host": "pi.local", "user": "pi", "port": 0}, {"host": "pi.local", "user": "pi", "folder": "a\nid"}):
            self.assertEqual(post("/api/remote/save", **bad)[0], 400, bad)

    def test_save_edit_delete(self):
        code, r = post("/api/remote/save", name="Pi", host="192.168.1.20", user="pi")
        self.assertEqual((code, r["port"]), (200, 22))
        post("/api/remote/save", id=r["id"], name="Pi 5", host="fe80::1", user="pi", port=2222)
        self.assertEqual([(i["name"], i["port"]) for i in get("/api/remote")[1]["items"]], [("Pi 5", 2222)])
        post("/api/remote/delete", id=r["id"])
        self.assertEqual(get("/api/remote")[1]["items"], [])

    def test_check_recognises_ssh(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen(2)

        def serve():
            for greeting in (b"SSH-2.0-OpenSSH_9.6\r\n", b"220 ftp\r\n"):
                c, _ = s.accept()
                c.sendall(greeting)
                c.close()
        threading.Thread(target=serve, daemon=True).start()
        port = s.getsockname()[1]
        self.assertTrue(post("/api/remote/check", host="127.0.0.1", user="pi", port=port)[1]["ok"])
        self.assertFalse(post("/api/remote/check", host="127.0.0.1", user="pi", port=port)[1]["ok"])
        self.assertFalse(post("/api/remote/check", host="127.0.0.1", user="pi", port=free_port())[1]["ok"])
        s.close()

    def test_private_keys_are_never_returned(self):
        os.makedirs(P(".ssh"), exist_ok=True)
        open(P(".ssh", "id_ed25519"), "w").write("PRIVATE-MATERIAL")
        open(P(".ssh", "id_ed25519.pub"), "w").write("ssh-ed25519 AAAA me@phone\n")
        r = get("/api/remote")[1]
        self.assertEqual(r["keys"][0]["public"], "ssh-ed25519 AAAA me@phone")
        self.assertNotIn("PRIVATE-MATERIAL", str(r))
