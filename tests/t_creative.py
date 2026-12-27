"""Media library, music projects and game workspace."""
import base64
import io
import json
import os
import shutil
import struct
import unittest
import wave
import zlib

from harness import T, P, call, get, post


def png(w=8, h=6, extra=b""):
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)     # noqa: E731
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + extra
            + chunk(b"IDAT", zlib.compress((b"\0" + b"\x40\x90\xc0" * w) * h)) + chunk(b"IEND", b""))


def exif(gps=True):
    """A small big-endian Exif block: camera make, and a position in the southern and western hemispheres."""
    n = 2 if gps else 1
    ifd0 = struct.pack(">H", n) + struct.pack(">HHI4s", 0x10f, 2, 4, b"Cam\0")
    if gps:
        ifd0 += struct.pack(">HHII", 0x8825, 4, 1, 8 + 2 + n * 12 + 4)
    b = b"MM\0*" + struct.pack(">I", 8) + ifd0 + b"\0\0\0\0"
    if gps:
        at = len(b) + 2 + 4 * 12 + 4
        rat = lambda *v: b"".join(struct.pack(">II", x, 1) for x in v)      # noqa: E731
        b += (struct.pack(">H", 4) + struct.pack(">HHI4s", 1, 2, 2, b"S\0\0\0") + struct.pack(">HHII", 2, 5, 3, at)
              + struct.pack(">HHI4s", 3, 2, 2, b"W\0\0\0") + struct.pack(">HHII", 4, 5, 3, at + 24) + b"\0\0\0\0" + rat(12, 30, 0) + rat(45, 0, 36))
    return b


def jpeg(w=40, h=30, block=b"", end=b"\xff\xd9"):
    app1 = b"Exif\0\0" + block
    return (b"\xff\xd8" + (b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 if block else b"")
            + b"\xff\xc0\x00\x0b\x08" + struct.pack(">HH", h, w) + b"\x01\x01\x11\x00" + b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\x12" + end)


def tone(path, secs=0.5, rate=8000):
    with wave.open(path, "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", ""))
        w.writeframes(b"\0\x10" * int(secs * rate))


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    return path


def job(url, **body):
    code, r = post(url, **body)
    while code == 200 and not r["done"]:
        code, r = post(url, job=r["job"], **body)
    assert code == 200, r
    return r


def meta(path):
    return get("/api/media/meta", path=path)[1]["meta"]


class M_Media(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        write(P("Pictures", "a.png"), png())
        write(P("Pictures", "trip", "beach.jpg"), jpeg(block=exif()))
        write(P("Pictures", "note.txt"), "not media")
        write(P("Pictures", ".hidden.png"), png())
        write(P("private", "outside.png"), png())
        os.symlink(P("private", "outside.png"), P("Pictures", "link.png"))
        os.makedirs(P("Music"), exist_ok=True)
        tone(P("Music", "beat.wav"))

    @classmethod
    def tearDownClass(cls):
        for d in ("Pictures", "Music", "private"):
            shutil.rmtree(P(d), ignore_errors=True)

    def names(self, **q):
        return sorted(i["name"] for i in get("/api/media/list", **q)[1]["items"])

    def test_scan_finds_media_and_skips_links_and_hidden_files(self):
        r = job("/api/media/scan")
        self.assertFalse(r["partial"])
        self.assertEqual(self.names(), ["a.png", "beach.jpg", "beat.wav"])
        self.assertEqual(self.names(kind="audio"), ["beat.wav"])
        self.assertEqual(self.names(q="trip"), ["beach.jpg"])
        self.assertEqual(self.names(q="100%"), [])
        os.rename(P("Pictures", "a.png"), P("Pictures", "b.png"))
        job("/api/media/scan")
        self.assertIn("b.png", self.names())
        self.assertNotIn("a.png", self.names())
        os.rename(P("Pictures", "b.png"), P("Pictures", "a.png"))
        job("/api/media/scan")

    def test_an_old_scan_cannot_continue_after_a_new_one(self):
        self.assertEqual(post("/api/media/scan", job="abc")[1]["error"], "restarted")

    def test_folders_must_be_inside_the_allowed_places(self):
        self.assertEqual(post("/api/media/folders", folders=["/etc"])[0], 403)
        self.assertEqual(post("/api/media/folders", folders=[T["data"]])[0], 403)
        self.assertEqual(get("/api/media/file", path=P(".pocketos", "x.png"))[0], 403)
        self.assertEqual(get("/api/media/file", path=P("Pictures", "note.txt"))[0], 415)

    def test_metadata(self):
        m = meta(P("Pictures", "trip", "beach.jpg"))
        self.assertEqual((m["w"], m["h"], m["exif"]["make"], m["gps"]), (40, 30, "Cam", [-12.5, -45.01]))
        self.assertEqual(meta(P("Pictures", "a.png")), {"gps": False, "w": 8, "h": 6})
        m = meta(P("Music", "beat.wav"))
        self.assertEqual((m["dur"], m["rate"], m["bits"], m["ch"]), (0.5, 8000, 16, 1))

    def test_metadata_no_location_and_other_formats(self):
        d = P("Pictures", "x")
        try:
            self.assertIs(meta(write(d + "/n.jpg", jpeg(block=exif(False))))["gps"], False)
            xmp = b"http://ns.adobe.com/xap/1.0/\0<x exif:GPSLatitude='1'/>"
            xmp = b"\xff\xe1" + struct.pack(">H", len(xmp) + 2) + xmp
            plain = jpeg(block=exif(False))
            self.assertIs(meta(write(d + "/x1.jpg", plain[:2] + xmp + plain[2:]))["gps"], True, "found before the Exif block, and not forgotten")
            chunk = lambda t, b: struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xffffffff)     # noqa: E731
            packed = b"XML:com.adobe.xmp\0\1\0\0\0" + zlib.compress(b"<x exif:GPSLatitude='1'/>")
            for i, (block, want) in enumerate(((chunk(b"iTXt", packed), True), (chunk(b"iTXt", b"XML:com.adobe.xmp\0\1\0\0\0garbage"), None), (chunk(b"tEXt", b"Title\0hi"), False), (chunk(b"zTXt", b"Raw profile type exif\0\0" + zlib.compress(b"4578")), None))):
                self.assertIs(meta(write(d + "/p%d.png" % i, png(extra=block)))["gps"], want, i)
            self.assertIsNone(meta(write(d + "/n.heic", b"\0\0\0\x18ftypheic" + b"\0\0\0\x14ispe\0\0\0\0" + struct.pack(">II", 4032, 3024)))["gps"])
            tag = lambda i, t: i + struct.pack(">I", len(t) + 1) + b"\0\0\0" + t       # noqa: E731
            body = tag(b"TIT2", b"Song") + tag(b"TBPM", b"149")
            frames = (b"\xff\xfb\x90\x00" + b"\0" * 413) * 40      # 128 kbit/s, 44.1 kHz
            m = meta(write(d + "/n.mp3", b"ID3\x03\0\0" + bytes([0, 0, len(body) >> 7, len(body) & 127]) + body + frames))
            self.assertEqual((m["tags"], m["kbps"], m["rate"]), ({"title": "Song", "bpm": "149"}, 128, 44100))
            self.assertAlmostEqual(m["dur"], 40 * 1152 / 44100, 1)
            info = struct.pack(">HHBBBHBB", 4096, 4096, 0, 0, 0, 0, 0, 0)[:10] + ((44100 << 44) | (1 << 41) | (15 << 36) | 88200).to_bytes(8, "big") + b"\0" * 16
            vc = struct.pack("<I", 1) + b"x" + struct.pack("<I", 1) + struct.pack("<I", 8) + b"TITLE=Hi"
            m = meta(write(d + "/n.flac", b"fLaC\0" + len(info).to_bytes(3, "big") + info + b"\x84" + len(vc).to_bytes(3, "big") + vc))
            self.assertEqual((m["dur"], m["bits"], m["ch"], m["tags"]), (2.0, 16, 2, {"title": "Hi"}))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_damaged_files_never_break_the_reader(self):
        good = {"j.jpg": jpeg(block=exif()), "p.png": png(), "w.wav": open(P("Music", "beat.wav"), "rb").read()[:80]}
        d = P("Pictures", "bad")
        try:
            for name, b in good.items():
                for cut in range(1, len(b), 7):
                    self.assertEqual(get("/api/media/meta", path=write(os.path.join(d, name), b[:cut]))[0], 200)
                for x in ("mp3", "flac", "ogg", "m4a", "mov", "aiff", "webp", "heic", "gif", "bmp", "opus"):
                    for lead in (b"", b"ID3\x04\0\x40\x7f\x7f\x7f\x7f", b"fLaC\x04\xff\xff\xff", b"OggS\x03vorbis", b"\0\0\0\x20moovmvhd", b"FORM\0\0\0\0AIFFCOMM\0\0\0\x12"):
                        self.assertEqual(get("/api/media/meta", path=write(os.path.join(d, "f." + x), lead + b[:60]))[0], 200)
                    if name != "j.jpg":
                        break
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_thumbnails_must_be_real_small_pictures(self):
        p = P("Pictures", "a.png")
        put = lambda b, path=p: post("/api/media/thumb", path=path, data=base64.b64encode(b).decode())      # noqa: E731
        for bad in (b"<html><script>", b"\x89PNG\r\n\x1a\n<script>", png()[:-4], png()[:-13] + b"x" + png()[-12:], png() + b"<script>", png(2000, 4),
                    jpeg(end=b""), b"\xff\xd8\xff", b"RIFF\x04\0\0\0WEBP", b"\0" * 300000):
            self.assertGreaterEqual(put(bad)[0], 400, bad[:20])
        self.assertEqual(post("/api/media/thumb", path=p, data="%%%")[0], 400)
        self.assertEqual(put(png(), P("Pictures", "note.txt"))[0], 415)
        for good in (jpeg(), png(16, 16)):
            self.assertEqual(put(good)[0], 200)
        r, body = call("GET", "/api/media/thumb?path=" + p, raw=True)
        self.assertEqual((r.getheader("Content-Type"), body), ("image/png", png(16, 16)))
        self.assertTrue([i for i in get("/api/media/list")[1]["items"] if i["path"] == p][0]["thumb"])
        os.utime(p, (1, 1))
        self.assertEqual(get("/api/media/thumb", path=p)[0], 404)       # an edited file needs a new preview
        self.assertGreater(post("/api/media/thumbs/clear")[1]["freed"], 0)

    def test_thumbnail_cache_is_bounded(self):
        from pocketd import creative
        old, creative.THUMBS = creative.THUMBS, P("thumbs-test")
        try:
            for i in range(10):
                write(os.path.join(creative.THUMBS, str(i)), b"x" * 100)
                os.utime(os.path.join(creative.THUMBS, str(i)), (i, i))
            creative.prune_thumbs(500)
            self.assertEqual(sorted(os.listdir(creative.THUMBS)), ["6", "7", "8", "9"])
        finally:
            shutil.rmtree(creative.THUMBS)
            creative.THUMBS = old

    def test_albums_and_favourites_follow_a_rename(self):
        p, q = P("Pictures", "a.png"), P("Pictures", "z.png")
        job("/api/media/scan")
        aid = post("/api/media/album", op="create", name="Refs")[1]["id"]
        self.assertEqual(post("/api/media/album", op="create", name="Refs")[1]["error"], "exists")
        post("/api/media/album", op="add", id=aid, paths=[p])
        post("/api/media/fav", paths=[p], on=True)
        self.assertEqual(post("/api/media/move", **{"from": p, "to": P("Pictures", "z")})[0], 400)
        self.assertEqual(post("/api/media/move", **{"from": p, "to": P("Pictures", "trip", "beach.jpg")})[1]["error"], "exists")
        self.assertEqual(post("/api/media/move", **{"from": p, "to": q})[0], 200)
        self.assertEqual((self.names(album=aid), self.names(fav=1)), (["z.png"], ["z.png"]))
        t = post("/api/media/trash", path=q)[1]
        self.assertEqual(self.names(album=aid), [])
        self.assertEqual([a["missing"] for a in get("/api/media/info")[1]["albums"]], [1])
        post("/api/fs/restore", id=t["id"])
        post("/api/media/added", paths=[q])
        self.assertEqual(self.names(album=aid), ["z.png"])
        post("/api/media/album", op="delete", id=aid)
        post("/api/media/move", **{"from": q, "to": p})
        self.assertTrue(os.path.isfile(p))

    def test_replacing_keeps_the_original_in_the_trash(self):
        p, n = write(P("Pictures", "r.png"), png(9, 9)), write(P("Pictures", "r copy.png"), png(3, 3))
        tag = get("/api/media/meta", path=p)[1]["etag"]
        os.utime(p, (5, 5))
        self.assertEqual(post("/api/media/replace", path=p, etag=tag, **{"with": n})[1]["error"], "changed")
        self.assertTrue(os.path.exists(n))
        tag = get("/api/media/meta", path=p)[1]["etag"]
        r = post("/api/media/replace", path=p, etag=tag, **{"with": n})[1]
        self.assertEqual(open(p, "rb").read(), png(3, 3))
        self.assertFalse(os.path.exists(n))
        self.assertEqual(open(os.path.join(T["data"], "trash", r["trash"], "item"), "rb").read(), png(9, 9))
        os.unlink(p)

    def test_files_are_served_with_a_playable_type_and_no_scripts(self):
        write(P("Pictures", "s.svg"), "<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>")
        r, _ = call("GET", "/api/media/file?path=" + P("Pictures", "s.svg"), raw=True)
        self.assertIn("sandbox", r.getheader("Content-Security-Policy"))
        write(P("Music", "t.m4a"), b"x" * 100)
        r, b = call("GET", "/api/media/file?path=" + P("Music", "t.m4a"), headers={"Range": "bytes=10-19"}, raw=True)
        self.assertEqual((r.status, r.getheader("Content-Type"), len(b)), (206, "audio/mp4", 10))
        os.unlink(P("Pictures", "s.svg"))
        os.unlink(P("Music", "t.m4a"))


class M_Music(unittest.TestCase):
    def test_project_is_a_portable_folder(self):
        r = post("/api/music/create", name="Night: Drive/2", kind="ep")[1]
        self.assertEqual(r["path"], P("Music", "Projects", "Night- Drive-2"))
        d = json.load(open(r["path"] + "/project.json"))
        self.assertEqual((d["name"], d["kind"], d["tracks"]), ("Night: Drive/2", "ep", []))
        self.assertEqual(post("/api/music/create", name="Night: Drive/2", kind="ep")[1]["error"], "exists")
        self.assertEqual(post("/api/music/create", name="../..", kind="ep")[0], 200)       # stays inside the folder
        self.assertEqual(sorted(os.listdir(P("Music", "Projects"))), ["-", "Night- Drive-2"])
        self.assertEqual(post("/api/music/create", name="...", kind="ep")[0], 400)
        write(P("Music", "Projects", "Broken", "project.json"), '{"name": "x",\n oops')
        write(P("Music", "Projects", "Odd", "project.json"), '{"name": "Odd", "tracks": [3, {"length": 60, "status": "Finished"}, {"length": "x"}]}')
        items = {i["folder"]: i for i in get("/api/music/projects")[1]["items"]}
        self.assertIn("line 2", items["Broken"]["problem"])
        self.assertEqual((items["Odd"]["tracks"], items["Odd"]["done"], items["Odd"]["length"]), (2, 1, 60))
        self.assertTrue(os.path.exists(P("Music", "Projects", "Broken", "project.json")))
        shutil.rmtree(P("Music"))


GODOT = ('; Engine configuration file.\r\n\r\nconfig_version=5\r\n\r\n[application]\r\n\r\nconfig/name="My \\"Game\\""\r\nrun/main_scene="res://main.tscn"\r\n'
         'config/description="Line one\r\nkey=not a key\r\nend"   \r\n[input]\r\n\r\njump={\r\n"deadzone": 0.5,\r\n"events": [Object(InputEventKey,"text":"]")\r\n]\r\n}\r\n'
         '# a comment = kept\r\n\r\n[rendering]\r\nodd line without equals\r\ntextures/size=2048\r\n')


class M_Game(unittest.TestCase):
    def setUp(self):
        self.g = P("game")
        write(self.g + "/project.godot", GODOT)

    def tearDown(self):
        shutil.rmtree(self.g, ignore_errors=True)

    def settings(self, name="project.godot"):
        r = get("/api/game/settings", path=os.path.join(self.g, name))[1]
        return r, {(i["section"], i["key"]): dict(i, i=n) for n, i in enumerate(r["items"])}

    def save(self, r, item, value, name="project.godot"):
        return post("/api/game/settings", path=os.path.join(self.g, name), etag=r["etag"], edits=[dict(i=item["i"], section=item["section"], key=item["key"], value=value)])

    def test_settings_are_read_with_values_over_several_lines(self):
        r, d = self.settings()
        self.assertEqual([i["key"] for i in r["items"]], ["config_version", "config/name", "run/main_scene", "config/description", "jump", "textures/size"])
        self.assertEqual(d["application", "config/name"]["value"], '"My \\"Game\\""')
        self.assertTrue(d["input", "jump"]["value"].endswith("]\n}"))
        self.assertEqual(d["rendering", "textures/size"]["line"], GODOT[:GODOT.index("textures/")].count("\n") + 1)

    def test_only_the_edited_value_changes(self):
        r, d = self.settings()
        self.assertEqual(self.save(r, d["rendering", "textures/size"], "4096")[0], 200)
        got = open(self.g + "/project.godot", "rb").read().decode()
        self.assertEqual(got, GODOT.replace("2048", "4096"))
        self.assertEqual(self.save(r, d["rendering", "textures/size"], "1")[1]["error"], "changed")

    def test_edits_that_would_break_the_file_are_refused(self):
        r, d = self.settings()
        for v in ('"no end', "1\n[other]", "1\nx=2", "{", " 5"):
            code, e = self.save(r, d["application", "run/main_scene"], v)
            self.assertEqual(code, 400, v)
        self.assertEqual(open(self.g + "/project.godot", "rb").read().decode(), GODOT)

    def test_plain_ini_with_odd_bytes_survives(self):
        raw = b"\xef\xbb\xbf[a]\nname = caf\xe9 ; note\n\tpath=C:\\x\n;x=1\nname=two\nq=\"open\nlast=1"
        write(self.g + "/x.ini", raw)
        r, d = self.settings("x.ini")
        self.assertEqual(len(r["items"]), 5)
        self.assertEqual(self.save(r, d["a", "last"], "9", "x.ini")[0], 200)
        self.assertEqual(open(self.g + "/x.ini", "rb").read(), raw[:-1] + b"9")
        self.assertEqual(get("/api/game/settings", path=self.g + "/x.txt")[0], 415)

    def test_assets_find_missing_and_unused_files(self):
        g = self.g
        write(g + "/main.tscn", '[gd_scene load_steps=2 format=3 uid="uid://aaa"]\n[ext_resource type="Texture2D" path="res://art/used.png" id="1"]\n'
                                '[ext_resource type="Texture2D" uid="uid://bbb" id="2"]\n[ext_resource path="res://art/gone one.png" id="3"]\n')
        write(g + "/player.gd", 'var a = preload("res://sfx/hit.wav")\nfunc f(n): return load("res://enemies/%s.tscn" % n)\n')
        for n in ("art/used.png", "art/by_uid.png", "art/spare.png", "raw/work.blend", "sfx/hit.wav", "enemies/rat.tscn", ".godot/cache.png", "design/ref.png"):
            write(os.path.join(g, n), b"x")
        write(g + "/art/by_uid.png.import", 'uid="uid://bbb"\nsource_file="res://art/by_uid.png"\n')
        write(g + "/art/spare.png.import", 'uid="uid://ccc"\nsource_file="res://art/spare.png"\n')
        write(g + "/raw/.gdignore", "")
        r = job("/api/game/assets", path=g)
        use = {i["path"]: i.get("use") for i in r["items"]}
        self.assertEqual(use, {"main.tscn": "used", "player.gd": "unused", "art/used.png": "used", "art/by_uid.png": "used", "art/spare.png": "unused",
                               "raw/work.blend": "ignored", "sfx/hit.wav": "used", "enemies/rat.tscn": "maybe"})
        self.assertEqual(r["missing"], [{"path": "art/gone one.png", "by": "main.tscn"}])
        write(g + "/fx/gun.gd", 'var a = preload("shot.wav")\nvar b = load("../art/spare.png")\n')
        write(g + "/fx/shot.wav", b"x")
        write(g + "/art/rock.gltf", '{"images": [{"uri": "rock%20skin.png"}, {"uri": "data:image/png;base64,AA"}]}')
        write(g + "/art/rock skin.png", b"x")
        use = {i["path"]: i.get("use") for i in job("/api/game/assets", path=g)["items"]}
        self.assertEqual([use[p] for p in ("fx/shot.wav", "art/spare.png", "art/rock skin.png", "art/rock.gltf")], ["used", "used", "used", "unused"])
        write(g + "/level.scn", b"RSRC\0")
        r = job("/api/game/assets", path=g)
        self.assertNotIn("unused", [i["use"] for i in r["items"]], "a binary scene can't be searched, so nothing is called unused")
        self.assertIn("binary", r["partial"])
        os.unlink(g + "/project.godot")
        r = job("/api/game/assets", path=g)
        self.assertFalse(r["godot"])
        self.assertNotIn("use", r["items"][0])
