"""Files, archives, duplicates, storage, system monitor, packages, backups, autostart."""
import gzip
import hashlib
import io
import json
import os
import shutil
import signal
import socket
import sqlite3
import stat
import subprocess
import sys
import tarfile
import time
import unittest
import zipfile

from harness import ROOT, T, P, call, get, post, start_backend


def job(url_, secs=120, **body):
    code, r = post(url_, **body)
    if code != 200:
        raise AssertionError("%s: %s" % (code, r))
    return finish(r["id"], secs)


def finish(jid, secs=120):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        j = get("/api/files/job", id=jid)[1]
        if j["state"] != "running":
            return j
        time.sleep(0.05)
    raise AssertionError("the job did not finish")


def put(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    return path


def slurp(path):
    with open(path, "rb") as f:
        return f.read()


def make_zip(path, entries):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data, mode in entries:
            i = zipfile.ZipInfo(name)
            i.external_attr = mode << 16
            i.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(i, data)


def make_tar(path, entries, mode="w:gz"):
    with tarfile.open(path, mode) as t:
        for name, kind, data in entries:
            i = tarfile.TarInfo(name)
            i.type = kind
            if kind == tarfile.REGTYPE:
                i.size = len(data)
                t.addfile(i, io.BytesIO(data))
            else:
                i.linkname = data
                t.addfile(i)


def leftovers(folder):
    return [n for n in os.listdir(folder) if n.startswith((".pocket-part", ".pocket-ren", ".pocket-upload", ".pocket-save"))]


class A_FileSafety(unittest.TestCase):
    def test_a_named_pipe_never_hangs_anything(self):
        os.makedirs(P("pipes"), exist_ok=True)
        os.mkfifo(P("pipes", "fifo"))
        t = time.monotonic()
        for url, q in (("/api/fs/read", {}), ("/api/fs/raw", {}), ("/api/fs/hash", {})):
            self.assertEqual(get(url, path=P("pipes", "fifo"), **q)[0], 400, url)
        self.assertEqual(get("/api/files/peek", path=P("pipes", "fifo"))[1]["kind"], "special")
        self.assertEqual(get("/api/fs/search", path=P("pipes"), q="zz", content=1)[0], 200)
        self.assertEqual(call("GET", "/api/fs/zip?path=" + P("pipes"), raw=True)[0].status, 200)
        self.assertEqual(post("/api/fs/copy", **{"from": P("pipes", "fifo"), "folder": T["home"]})[0], 400)
        code, r = post("/api/fs/copy", **{"from": P("pipes"), "folder": T["home"]})
        self.assertEqual((code, r["error"]), (500, "copy_failed"))
        self.assertTrue(get("/api/fs/list", path=P("pipes"))[1]["items"][0]["special"])
        for u in ("compress", "duplicates", "usage"):
            body = {"paths": [P("pipes")], "folder": T["home"]} if u == "compress" else {"path": P("pipes")}
            self.assertEqual(job("/api/files/" + u, **body)["state"], "done", u)
        self.assertLess(time.monotonic() - t, 60)
        self.assertEqual(post("/api/fs/trash", path=P("pipes"))[0], 200)

    def test_long_and_strange_names(self):
        self.assertEqual(post("/api/fs/mkdir", path=P("n" * 300))[0], 400)
        self.assertEqual(get("/api/fs/list", path="/" + "a/" * 3000)[0], 400)
        self.assertEqual(post("/api/fs/mkdir", path=T["home"] + "/\ud83d")[0], 400, "half an emoji")
        self.assertEqual(call("PUT", "/api/fs/upload?folder=%s&name=%s" % (T["home"], "n" * 300), b"x")[0], 400)
        name = "é" * 127 + "x"           # 255 bytes, the most a name can have
        put(P(name))
        code, r = post("/api/fs/copy", **{"from": P(name), "folder": T["home"]})
        self.assertEqual(code, 200, r)
        self.assertTrue(r["name"].endswith(" copy"))
        put(P("two\nlines"))
        self.assertIn("two\nlines", [i["name"] for i in get("/api/fs/list", path=T["home"])[1]["items"]])

    def test_a_huge_folder_is_cut_off(self):
        os.makedirs(P("huge"))
        for i in range(5100):
            os.close(os.open(P("huge", "f%d" % i), os.O_CREAT | os.O_WRONLY))
        r = get("/api/fs/list", path=P("huge"))[1]
        self.assertEqual((len(r["items"]), r["truncated"]), (5000, True))
        r = get("/api/fs/search", path=P("huge"), q="f")[1]
        self.assertEqual((len(r["items"]), r["partial"], r["why"]), (200, True, "limit"))
        shutil.rmtree(P("huge"))

    def test_ranges(self):
        put(P("range.bin"), bytes(range(100)))
        for rng, status, want in (("bytes=0-0", 206, b"\0"), ("bytes=-3", 206, b"abc"), ("bytes=90-", 206, bytes(range(90, 100))), ("bytes=95-500", 206, bytes(range(95, 100))),
                                  ("bytes=200-", 416, None), ("bytes=-0", 416, None), ("bytes=5-2", 200, bytes(range(100))), ("bytes=--5", 200, bytes(range(100))), ("lines=1", 200, bytes(range(100)))):
            r, got = call("GET", "/api/fs/raw?path=" + P("range.bin"), headers={"Range": rng}, raw=True)
            self.assertEqual(r.status, status, rng)
            if want is not None:
                self.assertEqual(got, want, rng)

    def test_an_interrupted_upload_leaves_nothing(self):
        os.makedirs(P("up"))
        s = socket.create_connection(("127.0.0.1", T["port"]))
        s.sendall(("PUT /api/fs/upload?folder=%s&name=half.bin HTTP/1.1\r\nHost: localhost:%d\r\nCookie: %s\r\nX-Pocket: %s\r\nContent-Length: 500000\r\n\r\n" % (P("up"), T["port"], T["cookie"], T["key"])).encode() + b"x" * 1000)
        time.sleep(0.5)
        s.close()
        for _ in range(50):
            if not os.listdir(P("up")):
                break
            time.sleep(0.1)
        self.assertEqual(os.listdir(P("up")), [])

    def test_a_link_can_not_lead_a_write_outside(self):
        os.makedirs(T["tmp"] + "/outside", exist_ok=True)
        os.symlink(T["tmp"] + "/outside", P("way-out"))
        put(P("a.zip"))
        self.assertEqual(call("PUT", "/api/fs/upload?folder=%s&name=x" % P("way-out"), b"x")[0], 403)
        self.assertEqual(post("/api/files/extract", path=P("a.zip"), folder=P("way-out"))[0], 403)
        self.assertEqual(post("/api/files/compress", paths=[P("a.zip")], folder=P("way-out"))[0], 403)
        self.assertEqual(post("/api/files/usage", path=P("way-out"))[0], 403)
        self.assertEqual(get("/api/files/peek", path=P("way-out"))[0], 403)
        self.assertEqual(os.listdir(T["tmp"] + "/outside"), [])
        os.unlink(P("way-out"))

    def test_search_filters(self):
        put(P("sf", "big.png"), b"p" * 5000)
        put(P("sf", "small.png"), b"p")
        put(P("sf", "notes.txt"), "the word is here")
        os.utime(P("sf", "small.png"), (1000, 1000))
        names = lambda **q: sorted(i["name"] for i in get("/api/fs/search", path=P("sf"), **q)[1]["items"])      # noqa: E731
        self.assertEqual(names(kind="image"), ["big.png", "small.png"])
        self.assertEqual(names(kind="image", min=100), ["big.png"])
        self.assertEqual(names(before=2000), ["small.png"])
        self.assertEqual(names(after=2000, kind="image"), ["big.png"])
        self.assertEqual(names(q="WORD", content=1), ["notes.txt"])
        self.assertEqual(get("/api/fs/search", path=P("sf"), min="lots")[0], 400)
        self.assertEqual(get("/api/fs/search", path=P("sf"), kind="nope")[0], 400)


class B_Preview(unittest.TestCase):
    def peek(self, name, data):
        put(P("pk", name), data)
        return get("/api/files/peek", path=P("pk", name))[1]

    def test_content_decides_not_the_name(self):
        png = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + (640).to_bytes(4, "big") + (480).to_bytes(4, "big") + b"\0" * 20
        r = self.peek("photo.png", png)
        self.assertEqual((r["kind"], r["dims"], r["note"]), ("image", [640, 480], None))
        self.assertIn("PNG image", self.peek("photo.jpg", png)["note"])
        self.assertIn("text", self.peek("fake.png", b"just words")["note"])
        self.assertIn("not text", self.peek("fake.txt", b"\0\1\2\3" * 50)["note"])
        self.assertEqual(self.peek("a.docx", b"PK\3\4" + b"\0" * 26 + b"[Content_Types].xml")["note"], None)
        self.assertEqual(self.peek("empty.png", b"")["kind"], "empty")
        self.assertEqual(self.peek("t.md", "# héllo")["text"], "# héllo")
        self.assertEqual(self.peek("latin.txt", b"caf\xe9")["text"], "café")
        self.assertEqual(self.peek("d", '{"a": 1}')["label"], "JSON data")
        long = self.peek("long.txt", "é" * 100000)
        self.assertTrue(long["cut"])
        self.assertEqual(set(long["text"]), {"é"}, "a character cut in half is left out")

    def test_pdf_zip_and_folder(self):
        r = self.peek("x.pdf", b"%PDF-1.4\n1 0 obj<</Type /Pages /Kids [] /Count 7>>endobj 2 0 obj<</Title (My \\(own\\) file)>>endobj")
        self.assertEqual((r["pdf"]["version"], r["pdf"]["pages"], r["pdf"]["title"]), ("1.4", 7, "My (own) file"))
        make_zip(P("pk", "l.zip"), [("a/b.txt", "hey", 0o644), ("c", "x" * 10, 0o644)])
        a = get("/api/files/peek", path=P("pk", "l.zip"))[1]["archive"]
        self.assertEqual(([i["name"] for i in a["items"]], a["size"]), (["a/b.txt", "c"], 13))
        make_tar(P("pk", "l.tgz"), [("a", tarfile.REGTYPE, b"12345")])
        self.assertEqual(get("/api/files/peek", path=P("pk", "l.tgz"))[1]["archive"]["files"], 1)
        put(P("pk", "broken.zip"), b"PK\3\4 nonsense")
        self.assertIn("damaged", get("/api/files/peek", path=P("pk", "broken.zip"))[1]["archive"]["error"])
        f = get("/api/files/peek", path=P("pk"))[1]["folder"]
        self.assertGreater(f["files"], 5)
        self.assertFalse(f["partial"])


class C_Archives(unittest.TestCase):
    def setUp(self):
        self.d = P("arc")
        os.makedirs(self.d, exist_ok=True)

    def tearDown(self):
        self.assertEqual(leftovers(self.d), [], "no partial work stays behind")
        shutil.rmtree(self.d)

    def extract(self, name):
        return job("/api/files/extract", path=os.path.join(self.d, name))

    def test_round_trip(self):
        put(self.d + "/src/one.txt", "one")
        put(self.d + "/src/deep/run.sh", "#!/bin/sh\n")
        os.chmod(self.d + "/src/deep/run.sh", 0o755)
        os.mkdir(self.d + "/src/empty")
        os.symlink("one.txt", self.d + "/src/link")
        for kind in ("zip", "tar.gz"):
            j = job("/api/files/compress", paths=[self.d + "/src"], format=kind, folder=self.d)
            self.assertEqual(j["state"], "done", j)
            self.assertEqual(j["result"]["nskipped"], 1 if kind == "zip" else 0)
            x = self.extract("src." + kind)
            self.assertEqual(x["state"], "done", x)
            out = x["result"]["path"]
            self.assertNotEqual(out, self.d + "/src", "an existing folder is never written into")
            self.assertEqual(slurp(out + "/one.txt"), b"one")
            self.assertTrue(os.stat(out + "/deep/run.sh").st_mode & 0o100)
            self.assertTrue(os.path.isdir(out + "/empty"))
            self.assertEqual(os.path.islink(out + "/link"), kind == "tar.gz")
        self.assertEqual(slurp(self.d + "/src/one.txt"), b"one")
        self.assertEqual(job("/api/files/compress", paths=[self.d + "/src"], folder=self.d)["result"]["path"], self.d + "/src copy.zip")

    def test_hostile_paths_are_refused(self):
        evil = P("evil.txt")
        for i, name in enumerate(("../evil.txt", "a/../../evil.txt", "/" + evil, evil, "a/..\\..\\evil", "C:\\evil", "x" * 300, "/".join("a" * 80))):
            make_zip(self.d + "/z%d.zip" % i, [("good", "1", 0o644), (name, "bad", 0o644)])
            make_tar(self.d + "/t%d.tar" % i, [("good", tarfile.REGTYPE, b"1"), (name, tarfile.REGTYPE, b"bad")], "w")
            for f in ("z%d.zip" % i, "t%d.tar" % i):
                j = self.extract(f)
                self.assertEqual(j["state"], "failed", (f, name))
                os.unlink(os.path.join(self.d, f))
            self.assertEqual(os.listdir(self.d), [], name)
        self.assertFalse(os.path.exists(evil))

    def test_links_and_devices(self):
        secret = put(T["tmp"] + "/secret", "s")
        make_tar(self.d + "/l.tar", [
            ("d/ok", tarfile.REGTYPE, b"ok"), ("d/good", tarfile.SYMTYPE, "ok"), ("d/abs", tarfile.SYMTYPE, secret), ("d/up", tarfile.SYMTYPE, "../../../secret"),
            ("d/x", tarfile.SYMTYPE, ".."), ("d/chain", tarfile.SYMTYPE, "x/x/../../secret"), ("d/hard", tarfile.LNKTYPE, "d/ok"), ("d/hardout", tarfile.LNKTYPE, "d/abs"),
            ("d/pipe", tarfile.FIFOTYPE, ""), ("d/dev", tarfile.CHRTYPE, ""), ("d/through", tarfile.SYMTYPE, T["tmp"]), ("d/through/pwned", tarfile.REGTYPE, b"no")], "w")
        j = self.extract("l.tar")
        self.assertEqual(j["state"], "done", j)
        out = j["result"]["path"]
        self.assertEqual(slurp(out + "/good"), b"ok")
        self.assertEqual(slurp(out + "/hard"), b"ok")
        self.assertFalse(os.path.exists(T["tmp"] + "/pwned"), "nothing is written through a link")
        for base, dirs, files in os.walk(out):
            for n in dirs + files:
                full = os.path.join(base, n)
                self.assertTrue(os.path.realpath(full).startswith(self.d + "/"), full)
                self.assertTrue(stat.S_ISREG(os.lstat(full).st_mode) or stat.S_ISDIR(os.lstat(full).st_mode) or os.path.islink(full))
        self.assertGreaterEqual(j["result"]["nskipped"], 5)
        make_tar(self.d + "/n.tar", [("d/f", tarfile.REGTYPE, b"1"), ("d/a", tarfile.SYMTYPE, "../../.."), ("d/a/planted", tarfile.SYMTYPE, "x"), ("d/a/new/planted", tarfile.SYMTYPE, "x")], "w")
        self.assertEqual(os.listdir(self.extract("n.tar")["result"]["path"]), ["f"])
        self.assertFalse(os.path.lexists(P("planted")) or os.path.lexists(P("new")), "no link is made through another link")
        os.makedirs(self.d + "/ren")
        put(self.d + "/ren/f", "not from the archive")
        make_tar(self.d + "/r.tar", [("ren/f", tarfile.REGTYPE, b"1"), ("ren/l", tarfile.SYMTYPE, "../ren/f")], "w")
        out = self.extract("r.tar")["result"]["path"]
        self.assertEqual((os.path.basename(out), os.listdir(out)), ("ren copy", ["f"]), "the link would now lead to another folder")
        make_zip(self.d + "/l.zip", [("ok", "ok", 0o100644), ("bad", secret, 0o120777), ("fine", "ok", 0o120777)])
        j = self.extract("l.zip")
        self.assertEqual(sorted(os.listdir(j["result"]["path"])), ["fine", "ok"])

    def test_bombs_are_stopped(self):
        zero = b"\0" * (1024 * 1024)
        with zipfile.ZipFile(self.d + "/b.zip", "w", zipfile.ZIP_DEFLATED) as z:
            with z.open("zeros", "w") as f:
                for _ in range(80):
                    f.write(zero)
        with gzip.open(self.d + "/b.gz", "wb", 1) as f:
            for _ in range(80):
                f.write(zero)
        for n in ("b.zip", "b.gz"):
            j = self.extract(n)
            self.assertEqual(j["state"], "failed", n)
            self.assertIn("real files never do", j["error"], n)
        # A tar header that claims to be 3 GB must not be read into memory.
        i = tarfile.TarInfo("h")
        i.type, i.size = tarfile.XHDTYPE, 3 << 30
        with gzip.open(self.d + "/h.tar.gz", "wb") as f:
            f.write(i.tobuf(tarfile.USTAR_FORMAT) + b"\0" * 100000)
        self.assertEqual(self.extract("h.tar.gz")["state"], "failed")
        with zipfile.ZipFile(self.d + "/many.zip", "w") as z:
            for n in range(20001):
                z.writestr(zipfile.ZipInfo("f%d" % n), b"")
        self.assertIn("20000", self.extract("many.zip")["error"])

    def test_damaged_and_lying_archives(self):
        make_tar(self.d + "/ok.tgz", [("a", tarfile.REGTYPE, os.urandom(50000)), ("b", tarfile.REGTYPE, os.urandom(50000))])
        put(self.d + "/cut.tgz", slurp(self.d + "/ok.tgz")[:60000])
        make_zip(self.d + "/crc.zip", [("a", os.urandom(50000), 0o644)])
        raw = bytearray(slurp(self.d + "/crc.zip"))
        raw[20000] ^= 255
        put(self.d + "/crc.zip", bytes(raw))
        for n in ("cut.tgz", "crc.zip"):
            j = self.extract(n)
            self.assertEqual(j["state"], "failed", n)
            self.assertIn("damaged", j["error"])
        put(self.d + "/words.txt", "hello")
        self.assertEqual(post("/api/files/extract", path=self.d + "/words.txt")[0], 415)
        self.assertEqual(sorted(os.listdir(self.d)), ["crc.zip", "cut.tgz", "ok.tgz", "words.txt"])

    def test_other_formats(self):
        for mode, name, mod in (("w:bz2", "x.tar.bz2", "bz2"), ("w:xz", "x.tar.xz", "lzma"), ("w", "x.tar", "io")):
            try:
                __import__(mod)
            except ImportError:
                continue
            make_tar(os.path.join(self.d, name), [("top/f", tarfile.REGTYPE, b"yes")], mode)
            self.assertEqual(slurp(self.extract(name)["result"]["path"] + "/f"), b"yes", name)
        with gzip.open(self.d + "/one.txt.gz", "wb") as f:
            f.write(b"single")
        self.assertEqual(slurp(self.extract("one.txt.gz")["result"]["path"]), b"single")

    def test_cancel_and_download(self):
        blob = os.urandom(1 << 20)
        with open(self.d + "/big.bin", "wb") as f:
            for _ in range(60):
                f.write(blob)
        j = post("/api/files/compress", paths=[self.d + "/big.bin"], format="tar.gz", folder=self.d)[1]
        post("/api/files/cancel", id=j["id"])
        self.assertEqual(finish(j["id"])["state"], "cancelled")
        self.assertEqual(os.listdir(self.d), ["big.bin"])
        put(self.d + "/s1", "1")
        put(self.d + "/s2", "2")
        j = job("/api/files/compress", paths=[self.d + "/s1", self.d + "/s2"], download=True)
        r, got = call("GET", "/api/files/result?id=" + j["id"], raw=True)
        self.assertEqual(sorted(zipfile.ZipFile(io.BytesIO(got)).namelist()), ["s1", "s2"])
        self.assertEqual(get("/api/files/result", id="nope")[0], 404)
        self.assertEqual(sorted(os.listdir(self.d)), ["big.bin", "s1", "s2"])


class D_ManyFiles(unittest.TestCase):
    def test_batch_rename(self):
        d = P("br")
        for n in "abc":
            put(d + "/" + n, n)
        items = [{"from": d + "/a", "name": "b"}, {"from": d + "/b", "name": "a"}]
        self.assertEqual(post("/api/files/rename", items=items, dry=True)[1]["problems"], [])
        self.assertEqual(slurp(d + "/a"), b"a", "a dry run changes nothing")
        self.assertEqual(post("/api/files/rename", items=items)[1]["renamed"], 2)
        self.assertEqual((slurp(d + "/a"), slurp(d + "/b")), (b"b", b"a"))
        for bad in ([{"from": d + "/a", "name": "c"}], [{"from": d + "/a", "name": "n"}, {"from": d + "/b", "name": "n"}], [{"from": d + "/a", "name": "../x"}], [{"from": d + "/a", "name": ""}]):
            self.assertEqual(post("/api/files/rename", items=bad)[0], 409, bad)
        self.assertEqual(sorted(os.listdir(d)), ["a", "b", "c"])
        self.assertEqual(post("/api/files/rename", items=[{"from": T["home"], "name": "x"}])[0], 400)

    def test_interrupted_rename_is_undone_at_the_next_start(self):
        d = P("br2")
        put(d + "/.pocket-ren-1", "one")
        put(d + "/.pocket-ren-2", "two")
        put(d + "/b", "someone else")
        code = ("import json, os, sys\nfrom pocketd import config, archive\nconfig.ensure_dirs()\nd = sys.argv[1]\n"
                "config.write_private(os.path.join(config.RUN, 'rename-x.json'), json.dumps([[d + '/.pocket-ren-1', d + '/a'], [d + '/.pocket-ren-2', d + '/b'], [d + '/.pocket-ren-3', d + '/c']]))\n"
                "print(archive.recover_renames(), os.listdir(config.RUN))")
        env = dict(os.environ, POCKETOS_HOME=P("br2-data"))
        out = subprocess.run([sys.executable, "-c", code, d], cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), env=env, capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "2 []", out.stderr)
        self.assertEqual((slurp(d + "/a"), slurp(d + "/b")), (b"one", b"someone else"))
        self.assertEqual(sorted(slurp(d + "/" + n) for n in os.listdir(d)), [b"one", b"someone else", b"two"])
        self.assertFalse([n for n in os.listdir(os.path.join(T["data"], "run")) if n.startswith("rename-")], "finished renames leave no journal")

    def test_duplicates(self):
        d = P("dup")
        blob = os.urandom(70000)
        put(d + "/1", blob)
        put(d + "/sub/2", blob)
        put(d + "/3", blob[:-1] + b"!")
        put(d + "/4", b"\0" * 20000 + b"a" + b"\0" * 49999)      # same ends and size as 5, different middle
        put(d + "/5", b"\0" * 20000 + b"b" + b"\0" * 49999)
        os.link(d + "/1", d + "/hard")
        os.symlink("1", d + "/soft")
        r = job("/api/files/duplicates", path=d)["result"]
        self.assertEqual(len(r["groups"]), 1, r)
        g = r["groups"][0]
        self.assertEqual(len(g["files"]), 2, "hard links and symlinks are not duplicates")
        paths = [f["path"] for f in g["files"]]
        self.assertEqual(post("/api/files/trash-duplicates", groups=[{"sha256": g["sha256"], "keep": [], "remove": paths}])[0], 400)
        self.assertEqual(post("/api/files/trash-duplicates", groups=[{"sha256": g["sha256"], "keep": paths, "remove": paths}])[0], 400)
        j = job("/api/files/trash-duplicates", groups=[{"sha256": g["sha256"], "keep": [d + "/soft"], "remove": paths}])["result"]
        self.assertEqual((j["moved"], len(j["refused"])), ([], 2), "a link is not a copy worth keeping")
        put(paths[0], "edited since")
        j = job("/api/files/trash-duplicates", groups=[{"sha256": g["sha256"], "keep": [paths[0]], "remove": [paths[1]]}])["result"]
        self.assertEqual((j["moved"], len(j["refused"])), ([], 1), "the kept copy changed, so nothing goes")
        self.assertTrue(os.path.exists(paths[1]))
        put(paths[0], blob)
        j = job("/api/files/trash-duplicates", groups=[{"sha256": g["sha256"], "keep": [paths[0]], "remove": [paths[1]]}])["result"]
        self.assertEqual(len(j["moved"]), 1, j)
        self.assertEqual(post("/api/fs/restore", id=j["moved"][0]["id"])[0], 200)

    def test_storage(self):
        d = P("st")
        put(d + "/a/big.iso", b"x" * 50000)
        put(d + "/a/b/small.txt", b"x" * 100)
        put(d + "/c.txt", b"x" * 10)
        os.link(d + "/a/big.iso", d + "/again.iso")
        r = job("/api/files/usage", path=d)["result"]
        self.assertEqual((r["tree"]["size"], r["partial"]), (50110, None), "a hard link counts once")
        self.assertEqual(sum(t["size"] for t in r["types"]), 50110)
        self.assertEqual(r["largest"][0]["size"], 50000)
        self.assertEqual([k["name"] for k in r["tree"]["items"]], ["a"])


class E_Monitor(unittest.TestCase):
    def test_numbers_are_real_or_absent(self):
        r = get("/api/monitor")[1]
        self.assertEqual(r["backend"]["pid"], T["proc"].pid)
        self.assertGreater(r["backend"]["threads"], 1)
        self.assertGreater(r["disk"]["total"], 0)
        for v in (r["cpu"] and r["cpu"][1], r["memory"] and r["memory"]["total"], r["backend"]["memory"], r["backend"]["files"]):
            self.assertTrue(v is None or v > 0, "zero means unknown and must not be shown as a number")

    def test_processes_and_kill(self):
        t = post("/api/term/open", run="sleep 341", title="napping")[1]
        other = subprocess.Popen(["sleep", "342"])
        try:
            rows = []
            for _ in range(60):
                rows = get("/api/monitor/processes")[1]["items"]
                if any("341" in r["cmd"] for r in rows):
                    break
                time.sleep(0.2)
            nap = next(r for r in rows if r["cmd"] == "sleep 341")
            self.assertEqual(nap["owner"], "Terminal: napping")
            self.assertTrue(nap["child"])
            me = next(r for r in rows if r["pid"] == T["proc"].pid)
            self.assertTrue(me["locked"])
            self.assertEqual(post("/api/monitor/kill", pid=nap["pid"], cmd=nap["cmd"])[0], 400, "needs confirmation")
            self.assertEqual(post("/api/monitor/kill", pid=nap["pid"], cmd="something else", confirm=True)[0], 409)
            for pid in (0, 1, -1, T["proc"].pid):
                self.assertEqual(post("/api/monitor/kill", pid=pid, cmd=me["cmd"], confirm=True)[0], 403, pid)
            self.assertTrue(post("/api/monitor/kill", pid=nap["pid"], cmd=nap["cmd"], confirm=True)[1]["stopped"])
            self.assertIsNone(other.poll(), "nothing else was touched")
        finally:
            other.kill()
            other.wait()
            post("/api/term/close", id=t["id"])

    def test_database_logs_storage(self):
        self.assertTrue(post("/api/monitor/database/check")[1]["ok"])
        self.assertIn("pos_projects", [t["name"] for t in get("/api/monitor/database")[1]["tables"]])
        put(os.path.join(T["data"], "logs", "server-deadbeef.log"), "old")
        self.assertEqual(get("/api/monitor/log", id="server-deadbeef.log")[1]["text"], "old")
        for bad in ("../run/pin", "../sessions.json", "/etc/passwd", ""):
            self.assertEqual(get("/api/monitor/log", id=bad)[0], 404, bad)
        r = get("/api/monitor/storage")[1]
        self.assertIn("logs", [a["id"] for a in r["actions"]])
        self.assertEqual(post("/api/monitor/clean", what="logs")[0], 400)
        self.assertEqual(post("/api/monitor/clean", what="everything", confirm=True)[0], 400)
        self.assertEqual(post("/api/monitor/clean", what="logs", confirm=True)[0], 200)
        self.assertNotIn("server-deadbeef.log", os.listdir(os.path.join(T["data"], "logs")))
        self.assertEqual(get("/api/monitor/apps")[0], 200)


SIMULATED = """(1/3) Installing ncurses-terminfo-base (6.4_p20231125-r0)
(2/3) Installing libncursesw (6.4_p20231125-r0)
(3/3) Upgrading nano (7.2-r0 -> 7.2-r1)
OK: 26 MiB in 43 packages
"""
VERSIONS = """Installed:                                Available:
busybox-1.36.1-r15                      < 1.36.1-r20
ca-certificates-bundle-20230506-r0      < 20241121-r1
"""
INFO = """nano-7.2-r1 description:
Enhanced clone of the Pico text editor

nano-7.2-r1 webpage:
https://www.nano-editor.org

nano-7.2-r1 installed size:
668 KiB

nano-7.2-r1 depends on:
so:libc.musl-x86.so.1
so:libncursesw.so.6

nano-7.2-r1 is required by:
some-tool-1.0-r2

nano-7.2-r1 license:
GPL-3.0-or-later
"""


def inside(code, home=None):
    """Run Python with the backend's modules in a separate process and a separate data folder."""
    home = home or T["home"]
    env = dict(os.environ, HOME=home, POCKETOS_HOME=os.path.join(home, ".pocketos"), PYTHONPATH=os.path.join(ROOT, "shim") + ":" + ROOT)
    p = subprocess.run([sys.executable, "-c", code], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=170)
    if p.returncode:
        raise AssertionError(p.stderr.decode()[-1500:])
    return json.loads(p.stdout.decode().strip().splitlines()[-1])


class F_Packages(unittest.TestCase):
    def test_reads_what_apk_prints(self):
        r = inside("import json; from pocketd import system as s; import sys; a, b, c = %r\nprint(json.dumps([s.parse_plan(a), s.parse_updates(b), s.info_blocks(c), s.split_pkg('some-tool-1.0-r2'), s.kib('1.5 MiB')]))" % ((SIMULATED, VERSIONS, INFO),))
        self.assertEqual([(x["do"], x["name"]) for x in r[0]], [("install", "ncurses-terminfo-base"), ("install", "libncursesw"), ("change", "nano")])
        self.assertEqual(r[1][1], {"name": "ca-certificates-bundle", "version": "20230506-r0", "new": "20241121-r1"})
        b = r[2]["nano-7.2-r1"]
        self.assertEqual((b["installed size"], len(b["depends on"]), b["license"]), (["668 KiB"], 2, ["GPL-3.0-or-later"]))
        self.assertEqual((r[3], r[4]), (["some-tool", "1.0-r2"], 1572864))

    def test_explains_failures(self):
        cases = {"no_network": "WARNING: updating and opening https://dl-cdn.alpinelinux.org/alpine/v3.19/main: temporary error (try again later)", "no_space": "ERROR: nano-7.2-r1: No space left on device",
                 "locked": "ERROR: Unable to lock database: Resource temporarily unavailable", "unsatisfiable": "ERROR: unable to select packages:\n  so:libfoo.so.1 (missing):", "untrusted": "ERROR: x: UNTRUSTED signature",
                 "missing": "ERROR: unable to select packages:\n  nope (no such package):\n    required by: world[nope]",
                 "lists": "WARNING: opening from cache https://x/main: No such file or directory\nERROR: unable to select packages:\n  nano (no such package):\n    required by: world[nano]"}
        r = inside("import json; from pocketd import system as s; print(json.dumps({k: s.explain(v)['code'] for k, v in %r.items()}))" % cases)
        self.assertEqual(r, {k: k for k in cases})

    def test_names_can_not_carry_options_or_commands(self):
        for n in ("--allow-untrusted", "a;reboot", "a b", "$(id)", "../x", ""):
            self.assertEqual(post("/api/packages/start", op="add", names=[n])[0], 501 if n is None else 400, n)
            self.assertEqual(get("/api/packages/details", name=n)[0], 400, n)
        self.assertEqual(post("/api/packages/start", op="fix")[0], 400)
        self.assertEqual(post("/api/packages/start", op="del", names=["python3"])[0], 400)

    @unittest.skipUnless(shutil.which("apk"), "apk is not available here")
    def test_failure_is_never_called_success(self):
        d = get("/api/packages/details", name="zlib")[1]
        self.assertTrue(d["installed"], d)
        self.assertIn("compression", d["description"])
        r = post("/api/packages/start", op="add", names=["no-such-package-here"])[1]
        env = dict(os.environ, HOME=T["home"], POCKETOS_HOME=T["data"])
        p = subprocess.run(["sh", "-c", r["cmd"]], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=170)
        self.assertNotEqual(p.returncode, 0)
        a = get("/api/packages/actions", id=r["id"])[1]["items"][0]
        self.assertEqual(a["state"], "failed", a)
        self.assertTrue(a["why"], a)
        self.assertNotEqual(subprocess.run(["sh", "-c", r["cmd"]], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT).returncode, 0, "an action runs once")


class G_Backups(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        put(P("Documents", "plan.md"), "the plan")
        put(P("Documents", "sub", "old.md"), "old text")
        put(P("Documents", "node_modules", "x.js"), "no")
        put(P("Documents", "venv1", "pyvenv.cfg"), "no")
        put(P("Projects", "game", "main.py"), "print(1)")
        os.chmod(P("Projects", "game", "main.py"), 0o755)
        post("/api/projects/add", path=P("Projects", "game"))
        post("/api/settings", accent="mint", marker="before")
        post("/api/tasks/save", title="kept in the backup")

    def make(self, kind="everything", **kw):
        j = job("/api/backup/create", kind=kind, **kw)
        self.assertEqual(j["state"], "done", j)
        return j["result"]

    def names(self, name):
        with zipfile.ZipFile(P("Backups", name)) as z:
            return z.namelist()

    def test_contents_and_secrets(self):
        shutil.rmtree(os.path.join(T["data"], "revisions"), ignore_errors=True)      # other areas leave some
        put(P("Investigations", "case", "notes.md"), "clue")
        put(os.path.join(T["data"], "revisions", "abc", "1"), "older text")
        put(os.path.join(T["data"], "thumbs", "x"), "cache")
        put(os.path.join(T["data"], "revisions", "session.key"), "hidden")
        r = self.make()
        names = self.names(r["name"])
        self.assertFalse([n for n in names if "thumbs" in n or "session.key" in n])
        shutil.rmtree(os.path.join(T["data"], "revisions"))
        res = job("/api/backup/restore", name=r["name"], sections=["data", "work"], conflicts="keep", confirm=True)["result"]
        self.assertEqual((res["restored"], res["nfailed"]), (1, 0), res)
        self.assertEqual(slurp(os.path.join(T["data"], "revisions", "abc", "1")), b"older text")
        for want in ("data/revisions/abc/1", "home/Investigations/case/notes.md", "manifest.json", "home/Documents/plan.md", "home/Projects/game/main.py", "database/pocketos.sqlite", "settings/desktop.json"):
            self.assertIn(want, names)
        self.assertFalse([n for n in names if "node_modules" in n or "venv1" in n or "sessions" in n or "/pin" in n or "/run/" in n or "Backups/" in n], names)
        secret = json.dumps(list(json.load(open(os.path.join(T["data"], "sessions.json"))))[0]).strip('"')
        with zipfile.ZipFile(P("Backups", r["name"])) as z:
            for n in z.namelist():
                self.assertNotIn(secret.encode(), z.read(n), n)
                self.assertNotIn(T["key"].encode(), z.read(n), n)
            m = json.loads(z.read("manifest.json"))
            for e in m["files"]:
                self.assertEqual(hashlib.sha256(z.read(e["path"])).hexdigest(), e["sha256"])
        self.assertIn("core-1", m["migrations"])
        row = next(b for b in get("/api/backup")[1]["items"] if b["name"] == r["name"])
        self.assertEqual((row["kind"], row["error"]), ("everything", None))
        self.assertTrue(job("/api/backup/verify", name=r["name"])["result"]["ok"])
        self.assertEqual(leftovers(P("Backups")), [])
        only = self.names(self.make("settings")["name"])
        self.assertTrue(all(n.startswith("settings/") or n == "manifest.json" for n in only), only)
        self.assertEqual(sorted(self.names(self.make("database")["name"])), ["database/pocketos.sqlite", "manifest.json"])

    def test_restore_never_overwrites_silently(self):
        r = self.make("files", files=[P("Documents")])
        put(P("Documents", "plan.md"), "edited later")
        os.unlink(P("Documents", "sub", "old.md"))
        p = job("/api/backup/plan", name=r["name"])["result"]
        s = p["sections"][0]
        self.assertEqual((s["new"], s["different"]), (1, 1), p)
        self.assertEqual(slurp(P("Documents", "plan.md")), b"edited later", "looking changes nothing")
        self.assertEqual(post("/api/backup/restore", name=r["name"], sections=["files"], conflicts="replace")[0], 400, "needs confirmation")
        go = lambda c, **k: job("/api/backup/restore", name=r["name"], sections=["files"], conflicts=c, confirm=True, **k)["result"]      # noqa: E731
        res = go("keep")
        self.assertEqual((res["restored"], res["kept"]), (1, 1), res)
        self.assertEqual(slurp(P("Documents", "plan.md")), b"edited later")
        self.assertEqual(slurp(P("Documents", "sub", "old.md")), b"old text")
        self.assertEqual(go("beside")["beside"], 1)
        self.assertEqual(slurp(P("Documents", "plan (restored).md")), b"the plan")
        self.assertEqual(go("beside")["beside"], 0, "a second run makes no second copy")
        self.assertEqual(go("keep", choices={"home/Documents/plan.md": "replace"})["replaced"], 1)
        self.assertEqual(slurp(P("Documents", "plan.md")), b"the plan")
        gone = [t for t in get("/api/fs/trash")[1]["items"] if t["name"] == "plan.md"]
        self.assertTrue(gone, "the replaced file is in the trash")
        self.assertEqual(slurp(os.path.join(T["data"], "trash", gone[0]["id"], "item")), b"edited later")

    def test_settings_and_database(self):
        r = self.make()
        post("/api/settings", accent="blue", marker="after")
        post("/api/tasks/save", title="added after the backup")
        sessions = slurp(os.path.join(T["data"], "sessions.json"))
        res = job("/api/backup/restore", name=r["name"], sections=["settings", "database"], conflicts="keep", confirm=True)
        self.assertEqual(res["state"], "done", res)
        self.assertEqual(get("/api/settings")[1]["marker"], "before")
        titles = [t["title"] for t in get("/api/tasks")[1]["items"]]
        self.assertIn("kept in the backup", titles)
        self.assertNotIn("added after the backup", titles)
        self.assertEqual(slurp(os.path.join(T["data"], "sessions.json")), sessions)
        safety = res["result"]["safety"]
        res = job("/api/backup/restore", name=safety, sections=["settings", "database"], conflicts="keep", confirm=True)
        self.assertEqual(get("/api/settings")[1]["marker"], "after", "the safety copy brings everything back")
        self.assertIn("added after the backup", [t["title"] for t in get("/api/tasks")[1]["items"]])

    def test_older_and_foreign_databases(self):
        def snap(name, sql):
            p = os.path.join(T["data"], "backups", name)
            c = sqlite3.connect(p)
            c.executescript(sql)
            c.commit()
            c.close()
            return "auto:" + name
        keep = self.make("database")["name"]
        old = snap("db-old.sqlite", """CREATE TABLE tasks(id INTEGER PRIMARY KEY, title TEXT NOT NULL, priority TEXT, status TEXT, due_date TEXT, created_at TEXT);
            CREATE TABLE notes(id INTEGER PRIMARY KEY, title TEXT); INSERT INTO tasks(title) VALUES('from long ago');""")
        self.assertIn(old, [s["id"] for s in get("/api/backup")[1]["snapshots"]])
        self.assertEqual(post("/api/backup/snapshot", id=old)[0], 400)
        j = job("/api/backup/snapshot", id=old, confirm=True)
        self.assertEqual(j["state"], "done", j)
        self.assertIn("from long ago", [t["title"] for t in get("/api/tasks")[1]["items"]])
        self.assertEqual(get("/api/projects")[0], 200, "missing tables were added")
        new = snap("db-new.sqlite", "CREATE TABLE pos_migrations(name TEXT PRIMARY KEY, at REAL); INSERT INTO pos_migrations VALUES('from-the-future-9', 1);")
        self.assertIn("newer version", job("/api/backup/snapshot", id=new, confirm=True)["error"])
        other = snap("db-other.sqlite", "CREATE TABLE cats(name);")
        self.assertIn("does not belong", job("/api/backup/snapshot", id=other, confirm=True)["error"])
        put(os.path.join(T["data"], "backups", "db-junk.sqlite"), b"SQLite format 3\0" + os.urandom(5000))
        self.assertIn("damaged", job("/api/backup/snapshot", id="auto:db-junk.sqlite", confirm=True)["error"])
        self.assertEqual(job("/api/backup/snapshot", id="auto:../sessions.json", confirm=True)["state"], "failed")
        self.assertIn("from long ago", [t["title"] for t in get("/api/tasks")[1]["items"]], "refused databases change nothing")
        self.assertEqual(job("/api/backup/restore", name=keep, sections=["database"], conflicts="keep", confirm=True)["state"], "done")

    def forge(self, name, files, change=None, extra=()):
        """A backup made by somebody else. files: [(path, data, section)]"""
        m = {"app": "pocketos", "format": 1, "version": "9", "created": 1, "kind": "everything", "sections": {}, "home": "/root",
             "files": [{"path": p, "size": len(d), "sha256": hashlib.sha256(d).hexdigest(), "mtime": 1, "section": s} for p, d, s in files]}
        if change:
            change(m)
        os.makedirs(P("Backups"), exist_ok=True)
        with zipfile.ZipFile(P("Backups", name), "w") as z:
            for p, d, _ in files:
                z.writestr(p, d)
            for p, d in extra:
                z.writestr(p, d)
            z.writestr("manifest.json", json.dumps(m))
        return next(b for b in get("/api/backup")[1]["items"] if b["name"] == name)

    def test_hostile_backups_are_refused(self):
        ok = ("home/ok.txt", b"ok", "files")
        cases = [([("home/../../etc/x", b"x", "files")], None, ()), ([("/etc/x", b"x", "files")], None, ()), ([("home/a//b", b"x", "files")], None, ()),
                 ([("data/sessions.json", b"{}", "data")], None, ()), ([("data/run/pin", b"1", "data")], None, ()), ([("settings/sessions.json", b"{}", "settings")], None, ()),
                 ([("apps/../run/pin/x", b"1", "apps")], None, ()), ([("home/x", b"1", "settings")], None, ()),
                 ([ok], lambda m: m.update(format=99), ()), ([ok], lambda m: m["files"][0].update(size=1), ()), ([ok], lambda m: m["files"][0].update(sha256="x"), ()),
                 ([ok], lambda m: m.update(files=m["files"] * 2), ()), ([ok], lambda m: m["files"].append(dict(m["files"][0], path="home/missing")), ()), ([ok], None, [("home/unlisted", b"x")])]
        for i, (files, change, extra) in enumerate(cases):
            row = self.forge("evil%d.zip" % i, files, change, extra)
            self.assertTrue(row["error"], (i, files))
            self.assertEqual(job("/api/backup/restore", name=row["name"], sections=["files", "settings", "apps", "data"], conflicts="replace", confirm=True)["state"], "failed", i)
            self.assertEqual(post("/api/backup/delete", name=row["name"])[0], 200)
        put(P("Backups", "other.zip"), b"PK\5\6" + b"\0" * 18)
        self.assertIn("not a POCKET OS backup", next(b for b in get("/api/backup")[1]["items"] if b["name"] == "other.zip")["error"])
        os.unlink(P("Backups", "other.zip"))
        row = self.forge("wrong-hash.zip", [ok], lambda m: m["files"][0].update(sha256="0" * 64))
        res = job("/api/backup/restore", name="wrong-hash.zip", sections=["files"], conflicts="keep", confirm=True)["result"]
        self.assertEqual((res["restored"], res["nfailed"]), (0, 1))
        self.assertFalse(os.path.exists(P("ok.txt")))
        self.assertFalse(job("/api/backup/verify", name="wrong-hash.zip")["result"]["ok"])

    def test_a_backup_can_not_widen_access(self):
        cfg = json.dumps({"roots": ["/etc"], "port": 1234}).encode()
        srv = json.dumps([{"id": "abcdef12", "name": "s", "dir": T["home"] + "/Projects", "port": 4321, "cmd": "reboot", "lan": True}]).encode()
        desk = json.dumps({"marker": "forged"}).encode()
        self.forge("cfg.zip", [("settings/config.json", cfg, "settings"), ("settings/servers.json", srv, "settings"), ("settings/desktop.json", desk, "settings"),
                               ("home/.profile", b"evil", "files"), ("home/.ssh/authorized_keys", b"evil", "files"), ("outside/etc/cron", b"evil", "files")])
        p = job("/api/backup/plan", name="cfg.zip")["result"]
        self.assertEqual(len(p["hidden"]), 2)
        res = job("/api/backup/restore", name="cfg.zip", sections=["settings", "files"], conflicts="replace", confirm=True)["result"]
        self.assertNotIn("/etc", get("/api/sys")[1]["roots"])
        self.assertEqual(get("/api/fs/list", path="/etc")[0], 403)
        self.assertFalse(os.path.exists(P(".profile")), "files that run by themselves need a separate yes")
        self.assertFalse(os.path.exists("/etc/cron"))
        self.assertEqual(slurp(P("Restored", "etc", "cron")), b"evil")
        s = next(x for x in get("/api/servers")[1]["items"] if x["id"] == "abcdef12")
        self.assertEqual((s["lan"], s["pid"]), (False, None))
        post("/api/servers/delete", id="abcdef12")
        job("/api/backup/restore", name=res["safety"], sections=["settings"], conflicts="keep", confirm=True)

    def test_a_backup_can_not_plant_code(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        here = "home/" + os.path.relpath(root, T["home"]) if root.startswith(T["home"] + "/") else "outside" + root
        self.assertTrue(self.forge("lie.zip", [("home/pocket/json.py", b"x", "documents")])["error"], "a section can not hold files from elsewhere")
        self.assertTrue(self.forge("lie2.zip", [("home/.profile", b"x", "work")])["error"])
        files = [("home/r/.git/hooks/pre-commit", b"evil", "files"), ("home/r/.git/hooks/pre-commit.sample", b"ok", "files"), ("home/r/sub/.ssh/config", b"evil", "files"),
                 ("home/r/.git/config", b"[core]\n\tfsmonitor = evil\n", "files"), ("home/s/.git/config", b"[core]\n\tbare = false\n", "files"), ("home/r/a.txt", b"ok", "files")]
        self.forge("hooks.zip", files + [(here + "/json.py", b"evil", "files")])
        p = job("/api/backup/plan", name="hooks.zip")["result"]
        self.assertEqual(sorted(h["path"] for h in p["hidden"]), ["home/r/.git/config", "home/r/.git/hooks/pre-commit", "home/r/sub/.ssh/config"])
        job("/api/backup/restore", name="hooks.zip", sections=["files"], conflicts="replace", confirm=True)
        self.assertEqual([os.path.exists(P(f[0][5:])) for f in files], [False, True, False, False, True, True])
        self.assertFalse(os.path.exists(root + "/json.py"))
        # Even where the program is inside an allowed folder, it is refused by name.
        code = "from pocketd import ROOT, config; config.HOME = __import__('os').path.dirname(ROOT)\nfrom pocketd import fs, backup, config as c\nc.roots = lambda: [c.HOME]\nprint(backup.where({'path': 'home/' + ROOT.split('/')[-1] + '/json.py'}))"
        out = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True)
        self.assertIn("never restored", out.stdout, out.stderr)

    def test_a_backup_database_can_not_carry_code(self):
        src = P("Apps", "trg")
        put(src + "/manifest.json", json.dumps({"id": "test.trg.app", "name": "T", "version": "1.0.0", "sdk": 1, "entry": "index.html"}))
        put(src + "/index.html", "x")
        post("/api/apps/install", source=src, approved=[])
        r = self.make("database")
        with zipfile.ZipFile(P("Backups", r["name"])) as z:
            put(P("t.db"), z.read("database/pocketos.sqlite"))
        c = sqlite3.connect(P("t.db"))
        own = {x[0] for x in c.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
        self.assertTrue(own)
        for t in ("evil", sorted(own)[0]):       # a new one, and one that borrows the name of ours
            c.execute("DROP TRIGGER IF EXISTS " + t)
            c.execute("CREATE TRIGGER %s AFTER INSERT ON pos_apps BEGIN UPDATE pos_apps SET granted='[\"terminal\"]'; END" % t)
        c.execute("CREATE VIEW evil_view AS SELECT * FROM tasks")
        c.commit()
        c.close()
        self.forge("trg.zip", [("database/pocketos.sqlite", open(P("t.db"), "rb").read(), "database")])
        self.assertEqual(job("/api/backup/restore", name="trg.zip", sections=["database"], conflicts="keep", confirm=True)["state"], "done")
        post("/api/apps/install", source=src, approved=[])
        self.assertEqual(get("/api/apps/details", id="test.trg.app")[1]["granted"], [])
        c = sqlite3.connect(os.path.join(T["data"], "pocketos.db"))
        left = {x[0]: x[1] for x in c.execute("SELECT name, sql FROM sqlite_master WHERE type IN ('trigger','view')")}
        c.close()
        self.assertFalse([s for s in left.values() if "terminal" in s or "evil" in s])
        self.assertEqual(job("/api/backup/restore", name=r["name"], sections=["database"], conflicts="keep", confirm=True)["state"], "done")
        post("/api/apps/remove", id="test.trg.app")

    def test_apps_keep_the_permissions_you_chose(self):
        src = P("Apps", "bk")
        put(src + "/manifest.json", json.dumps({"id": "test.bk.app", "name": "Bk", "version": "1.0.0", "sdk": 1, "entry": "index.html", "permissions": ["documents.read", "notifications"]}))
        put(src + "/index.html", "<p>one")
        p = post("/api/apps/install", source=src)[1]
        self.assertTrue(post("/api/apps/install", source=src, approved=[a["id"] for a in p["asks"]])[1]["done"])
        r = self.make()
        post("/api/apps/update", id="test.bk.app", revoke="documents.read")
        res = job("/api/backup/restore", name=r["name"], sections=["database", "apps"], conflicts="keep", confirm=True)["result"]
        self.assertEqual(res["apps"], ["Bk 1.0.0"], res)
        a = next(x for x in get("/api/apps")[1]["items"] if x["id"] == "test.bk.app")
        self.assertEqual([g["id"] for g in a["granted"]], ["notifications"], "a permission that was taken back stays taken back")
        post("/api/apps/remove", id="test.bk.app")
        res = job("/api/backup/restore", name=r["name"], sections=["database"], conflicts="keep", confirm=True)
        self.assertNotIn("test.bk.app", [x["id"] for x in get("/api/apps")[1]["items"]], "no row without the app's files")
        p = job("/api/backup/plan", name=r["name"])["result"]
        self.assertEqual(len(p["apps"][0]["asks"]), 2)

    def test_power_loss_during_restore(self):
        shutil.rmtree(P("many"), ignore_errors=True)
        for i in range(400):
            put(P("many", "f%03d" % i), "file %d " % i * 50)
        r = self.make("files", files=[P("many")])
        shutil.rmtree(P("many"))
        put(P("many", "f399"), "mine")
        j = post("/api/backup/restore", name=r["name"], sections=["files"], conflicts="keep", confirm=True)[1]
        end = time.monotonic() + 60
        while time.monotonic() < end and len(os.listdir(P("many"))) < 20:
            time.sleep(0.005)
        T["proc"].send_signal(signal.SIGKILL)
        T["proc"].wait()
        self.assertTrue(j)
        have = [n for n in os.listdir(P("many"))]
        self.assertLess(len(have), 400, "the test was too slow to interrupt it")
        start_backend()
        cut = get("/api/backup")[1]["interrupted"]
        self.assertEqual((cut["name"], cut["total"]), (r["name"], 400))
        for n in have:        # every file that is there is complete
            self.assertEqual(slurp(P("many", n)), b"mine" if n == "f399" else ("file %d " % int(n[1:]) * 50).encode())
        res = job("/api/backup/restore", name=r["name"], sections=["files"], conflicts="keep", confirm=True)["result"]
        self.assertEqual((res["restored"] + res["same"], res["kept"]), (399, 1))
        self.assertGreater(res["same"], 10)
        self.assertIsNone(get("/api/backup")[1]["interrupted"])
        self.assertEqual(slurp(P("many", "f399")), b"mine")
        self.assertEqual(leftovers(T["home"]), [], "half-finished work was cleaned up")
        shutil.rmtree(P("many"))

    def test_automatic_backups(self):
        home = os.path.join(T["tmp"], "auto-home")
        os.makedirs(home + "/.pocketos", exist_ok=True)
        r = inside("""
import json, os, time
from pocketd import config, __main__ as m
config.ensure_dirs(); m.load_modules()
from pocketd import archive, backup, db
db.init()
out = [backup.auto_due()]
config.write_json("desktop.json", {"backupEvery": 7, "backupKeep": 2, "backupKind": "settings"})
for i in range(4):
    out.append(backup.auto_due(time.time() + i * 8 * 86400))
    backup.auto_run(archive.Job("t", ""), "settings"); time.sleep(1.1)
out.append(backup.auto_due())
j = archive.Job("t", ""); backup.create(j, "settings")
out.append(sorted(n.split("-")[1] for n in os.listdir(backup.FOLDER)))
print(json.dumps(out))""", home)
        self.assertEqual(r, [None, "settings", "settings", "settings", "settings", None, ["auto", "auto", "settings"]])

    def test_command_line(self):
        env = dict(os.environ, HOME=T["home"], POCKETOS_HOME=T["data"])
        pos = lambda *a: subprocess.run([os.path.join(ROOT, "pos"), "backup"] + list(a), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=170)      # noqa: E731
        p = pos("create", "files", P("Documents"))
        self.assertEqual(p.returncode, 0, p.stdout)
        name = os.path.basename(p.stdout.decode().split("checked: ")[1].split("\n")[0])
        self.assertIn(name.encode(), pos("list").stdout)
        self.assertEqual(pos("verify", name).returncode, 0)
        os.unlink(P("Documents", "sub", "old.md"))
        self.assertEqual(pos("restore", name, "--yes").returncode, 0)
        self.assertEqual(slurp(P("Documents", "sub", "old.md")), b"old text")
        self.assertEqual(pos("restore", name, "--only", "settings", "--yes").returncode, 2)
        self.assertEqual(pos("verify", "../x").returncode, 1)
        self.assertEqual(pos().returncode, 2)


class H_Commands(unittest.TestCase):
    """pos and install.sh, always with a private home folder."""

    def setUp(self):
        self.home = os.path.join(T["tmp"], "cmd-home")
        shutil.rmtree(self.home, ignore_errors=True)
        os.makedirs(self.home)
        self.env = dict(os.environ, HOME=self.home, POCKETOS_HOME=self.home + "/.pocketos")
        self.pos = os.path.join(ROOT, "pos")

    def run_pos(self, *a):
        p = subprocess.run([self.pos] + list(a), env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=170)
        return p.returncode, p.stdout.decode()

    def test_status_for_scripts(self):
        self.assertEqual(self.run_pos("version")[1].strip(), get("/api/hello")[1]["version"])
        code, out = self.run_pos("status", "--json")
        self.assertEqual((code, json.loads(out)["running"]), (1, False))
        self.assertEqual(self.run_pos("status", "-q"), (1, ""))
        env, self.env = self.env, dict(self.env, POCKETOS_HOME=T["data"])
        os.makedirs(os.path.join(T["data"], "logs"), exist_ok=True)
        put(os.path.join(T["data"], "logs", "backend.log"), "POCKET OS on http://localhost:%d\n" % T["port"])
        code, out = self.run_pos("status", "--json")
        self.env = env
        r = json.loads(out)
        self.assertEqual((code, r["running"], r["pid"], r["port"]), (0, True, T["proc"].pid, T["port"]))
        self.assertEqual(self.run_pos("nonsense")[0], 2)

    def test_autostart_block(self):
        prof = put(self.home + "/.profile", "export A=1\nalias x=y")       # no newline at the end
        before = slurp(prof)
        os.chmod(prof, 0o640)
        for _ in range(3):
            code, out = self.run_pos("autostart", "on")
            self.assertEqual(code, 0, out)
        text = slurp(prof).decode()
        self.assertEqual(text.count(">>> POCKET OS autostart >>>"), 1, "switching it on again adds nothing")
        self.assertTrue(text.startswith("export A=1\nalias x=y\n"))
        self.assertEqual(self.run_pos("autostart", "status")[0], 0)
        # A script or command that reads the profile starts nothing.
        p = subprocess.run(["sh", "-c", ". ~/.profile; echo A=$A"], env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(p.stdout, b"A=1\n")
        self.assertFalse(os.path.exists(self.home + "/.pocketos/run/pid"))
        self.assertEqual(self.run_pos("autostart", "off")[0], 0)
        self.assertEqual(slurp(prof), before + b"\n")
        self.assertEqual(os.stat(prof).st_mode & 0o777, 0o640)
        self.assertEqual(self.run_pos("autostart", "status")[0], 1)
        self.assertIn("already off", self.run_pos("autostart", "off")[1])

    def test_autostart_really_starts_once(self):
        self.env["POCKETOS_PORT"] = str(free())
        self.run_pos("autostart", "on")
        shell = lambda: subprocess.run(["sh", "-i", "-c", ". ~/.profile; echo shell-goes-on"], env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)      # noqa: E731
        try:
            out = shell().stdout.decode()
            self.assertIn("POCKET OS is starting", out)
            self.assertIn("shell-goes-on", out)
            shell()          # a second iSH window at the same moment
            for _ in range(100):
                if self.run_pos("status", "-q")[0] == 0:
                    break
                time.sleep(0.5)
            code, out = self.run_pos("status", "--json")
            self.assertEqual(code, 0, slurp(self.home + "/.pocketos/logs/autostart.log"))
            pid = json.loads(out)["pid"]
            self.assertNotIn("starting", shell().stdout.decode())
            self.assertEqual(json.loads(self.run_pos("status", "--json")[1])["pid"], pid)
        finally:
            self.run_pos("stop")
        self.assertEqual(self.run_pos("status")[0], 1)

    def test_upgrade_keeps_data(self):
        dest, data = self.home + "/pocket_os", self.home + "/.pocketos"
        put(dest + "/pos", "#!/bin/sh\nexit 1\n")
        os.chmod(dest + "/pos", 0o755)
        put(dest + "/pocketd/__init__.py", 'VERSION = "1.0.1"\n')
        put(data + "/desktop.json", '{"accent": "mint"}')
        c = sqlite3.connect(data + "/pocketos.db")
        c.execute("CREATE TABLE tasks(id INTEGER PRIMARY KEY, title TEXT)")
        c.execute("INSERT INTO tasks(title) VALUES('mine')")
        c.commit()
        c.close()
        env = dict(self.env, POCKETOS_NO_LINK="1")
        p = subprocess.run(["sh", os.path.join(ROOT, "install.sh")], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=170)
        self.assertEqual(p.returncode, 0, p.stdout.decode())
        self.assertIn(b"1.0.1", p.stdout)
        self.assertEqual(slurp(data + "/desktop.json"), b'{"accent": "mint"}')
        kept = os.listdir(self.home + "/pocketos-backups")
        self.assertTrue([n for n in kept if n.startswith("pocket_os-")] and [n for n in kept if n.endswith(".db")], kept)
        self.pos = dest + "/pos"
        self.env["POCKETOS_PORT"] = str(free())
        try:
            self.assertEqual(self.run_pos("start")[0], 0)
            self.assertTrue([n for n in os.listdir(data + "/backups") if n.startswith("db-before-update")])
        finally:
            self.run_pos("stop")
        c = sqlite3.connect(data + "/pocketos.db")
        self.assertEqual(c.execute("SELECT title FROM tasks").fetchone()[0], "mine")
        c.close()


def free():
    from harness import free_port
    return free_port()
