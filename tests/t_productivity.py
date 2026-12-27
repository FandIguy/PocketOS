"""Notes library, document revisions and the planner."""
import io
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
import zipfile
from datetime import date

from harness import ROOT, T, P, call, get, post

from pocketd import notes as N, planner as L  # noqa: E402  (pure functions only; the running backend is separate)


def put(rel, text, when=None):
    path = P("Documents", "Notes", rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    if when:
        os.utime(path, (when, when))
    return path


def body(path):
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def dbase():
    c = sqlite3.connect(os.path.join(T["data"], "pocketos.db"), timeout=20)
    c.row_factory = sqlite3.Row
    return c


class M_Notes(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(P("Documents", "Notes"), ignore_errors=True)

    def items(self):
        return {i["rel"]: i for i in get("/api/notes")[1]["items"]}

    def test_parsing_tags_links_and_front_matter(self):
        p = N.parse("/n/a/x.md", "---\ntitle: \"Real title\"\ntags: [one, 'two words']\naliases:\n  - Other\n---\n# Head\ntext #Three, (#four/sub) no#pe [x](y.md#frag) #42\n"
                                 "`#code` [[Target|label]] [[Second#part]] `[[not]]`\n```\n#fenced [[no]]\n```\nhttp://h/#anchor [q](http://z/a.md) [u](sub%20dir/b.md)\n")
        self.assertEqual(p["title"], "Real title")
        self.assertEqual(sorted(p["tags"]), ["four/sub", "one", "three", "two words"])
        self.assertEqual(p["links"], {("w", "target"), ("w", "second"), ("m", "/n/a/y.md"), ("m", "/n/a/sub dir/b.md")})
        self.assertEqual(p["aliases"], ["other"])
        t = "a `b` ```c``` \n~~~\n# x\n~~~\nend é\u2028z"
        self.assertEqual(len(N.mask(t)), len(t))

    def test_terminal_changes_are_noticed(self):
        a = put("one.md", "# First\nalpha #work\n")
        self.assertEqual(self.items()["one.md"]["title"], "First")
        put("sub/two.md", "beta [[one]]\n")
        put("one.md", "# Changed title\nalpha #home\n", time.time() - 500)
        it = self.items()
        self.assertEqual((it["one.md"]["title"], it["one.md"]["tags"], "sub/two.md" in it), ("Changed title", ["home"], True))
        post("/api/notes/mark", path=a, fav=True, pin=True)
        os.rename(a, P("Documents", "Notes", "sub", "moved.md"))
        it = self.items()
        self.assertNotIn("one.md", it)
        self.assertTrue(it["sub/moved.md"]["fav"] and it["sub/moved.md"]["pin"], "marks follow a rename in the terminal")
        os.unlink(P("Documents", "Notes", "sub", "moved.md"))
        self.assertEqual(list(self.items()), ["sub/two.md"])

    def test_index_is_only_a_cache(self):
        put("keep.md", "# Keep\nneedle\n")
        self.items()
        with open(os.path.join(T["data"], "notes-index.sqlite"), "wb") as f:
            f.write(b"not a database at all" * 100)
        self.assertEqual(self.items()["keep.md"]["title"], "Keep")
        self.assertEqual(len(get("/api/notes/search", q="needle")[1]["items"]), 1)

    def test_search_with_and_without_fts(self):
        root = P("Documents", "Notes")
        put("pancakes.md", "# Pancakes\nflour and Milk, 100% good #food\n")
        put("other.md", "# Other\nPancakes are mentioned here, with crème #food/sweet\n")
        put("jp.md", "# 日本\n東京タワーに行く\n")
        modes = [False] + ([True] if N.has_fts() else [])
        for fts in modes:
            ix = N.Index(os.path.join(T["tmp"], "ix-%s" % fts), root, fts)
            ix.sync()
            with ix.open() as c:
                def q(s):
                    return [os.path.basename(r["path"]) for r in ix.search(c, s)]
                self.assertEqual(q("pancake"), ["pancakes.md", "other.md"], fts)
                self.assertEqual(q("MILK flour"), ["pancakes.md"])
                self.assertEqual(q("ancak good"), ["pancakes.md"])
                self.assertEqual(q("100%"), ["pancakes.md"])
                self.assertEqual(q("京タワ"), ["jp.md"])
                self.assertEqual(sorted(q("#food")), ["other.md", "pancakes.md"])
                self.assertEqual(q("#food milk"), ["pancakes.md"])
                self.assertEqual(q('" OR * ( zzz'), [])
                self.assertIn("Pancakes are mentioned", ix.search(c, "mentioned")[0]["snippet"])
        self.assertIn(get("/api/notes")[1]["engine"], ("fts5", "plain"))

    def test_links_and_backlinks(self):
        a = put("Alpha.md", "# The first\nsee [[Beta]] and [[Missing thing]]\n")
        b = put("deep/Beta.md", "# B\nback to [[the FIRST|a]] and [file](../Alpha.md)\n")
        self.items()
        i = get("/api/notes/info", path=a)[1]
        self.assertEqual([(x["target"], x["path"]) for x in i["links"]], [("Beta", b), ("Missing thing", None)])
        self.assertEqual([(x["path"], x["count"]) for x in i["backlinks"]], [(b, 2)])
        put("deep/Alpha.md", "nearer")
        self.items()
        self.assertEqual(get("/api/notes/resolve", target="alpha", **{"from": b})[1]["path"], P("Documents", "Notes", "deep", "Alpha.md"))

    def test_rename_updates_links_everywhere(self):
        old = put("Old name.md", "# Old name\nself [[Old name]] ![p](img/a%20b.png)\n")
        one = put("one.md", "x [[Old name]] y [[old name|label]] z [[Old name#part]] `[[Old name]]`\r\nplain Old name\r\n")
        two = put("sub/two.md", "[a](../Old%20name.md#top) [[Other]]\n")
        put("Other.md", "nothing")
        n = get("/api/notes/incoming", path=old)[1]
        self.assertEqual((len(n["items"]), n["links"]), (3, 5))
        code, r = post("/api/notes/rename", path=old, to=P("Documents", "Notes", "sub", "New.md"), update=True, title=True)
        self.assertEqual((code, r["skipped"]), (200, []), r)
        self.assertEqual(body(one), "x [[New]] y [[New|label]] z [[New#part]] `[[Old name]]`\r\nplain Old name\r\n")
        self.assertEqual(body(two), "[a](New.md#top) [[Other]]\n")
        self.assertEqual(body(r["path"]), "# New\nself [[New]] ![p](../img/a%20b.png)\n")
        self.assertEqual(len(get("/api/notes/info", path=r["path"])[1]["backlinks"]), 2)
        self.assertGreaterEqual(len(get("/api/revisions", path=one)[1]["items"]), 2, "changed files keep their earlier text")

    def test_rename_to_a_name_that_exists_elsewhere(self):
        p = put("P.md", "# P\n")
        q = put("d1/Q.md", "# Other\n")
        m = put("d1/M.md", "[[P]]\n")
        top = put("top.md", "[[Q]] [[q.md|label]] [[P]]\n")
        r = post("/api/notes/rename", path=p, to=P("Documents", "Notes", "Q.md"), update=True)[1]
        self.assertEqual(r["skipped"], [])
        def lead(src):
            return [get("/api/notes/resolve", target=t.split("|")[0], **{"from": src})[1]["path"] for t in __import__("re").findall(r"\[\[(.+?)\]\]", body(src))]
        self.assertEqual(lead(m), [r["path"]], body(m))
        self.assertEqual(lead(top), [q, q, r["path"]], body(top))
        self.assertIn(m, [x["path"] for x in get("/api/notes/info", path=r["path"])[1]["backlinks"]])

    def test_odd_headings_are_read_quickly(self):
        import time
        t0 = time.time()
        r = N.parse("/n/x.md", "# a" + " " * 60000 + "b\n")
        self.assertLess(time.time() - t0, 20)
        self.assertTrue(r["title"].startswith("a"))
        self.assertEqual(N.parse("/n/x.md", "# Title ## \n")["title"], "Title")

    def test_rename_never_overwrites_or_loses(self):
        a, b = put("a.md", "A"), put("b.md", "B")
        ref = put("ref.md", "[[a]]")
        self.assertEqual(post("/api/notes/rename", path=a, to=b, update=True)[1]["error"], "exists")
        self.assertEqual((body(a), body(b), body(ref)), ("A", "B", "[[a]]"))
        self.assertEqual(post("/api/notes/rename", path=a, to=P("Documents", "Notes", "c.md"), update=False)[1]["files"], 0)
        self.assertEqual(body(ref), "[[a]]")

    def test_links_added_in_the_terminal_count_too(self):
        a = put("a.md", "A")
        self.items()
        late = put("late.md", "[[a]]")      # after the last refresh
        self.assertEqual(get("/api/notes/incoming", path=a)[1]["links"], 1)
        os.chmod(late, 0o644)
        r = post("/api/notes/rename", path=a, to=P("Documents", "Notes", "z.md"), update=True)[1]
        self.assertEqual((r["files"], body(late)), (1, "[[z]]"))

    def test_a_file_that_changes_during_a_rewrite_is_left_alone(self):
        p = os.path.join(T["tmp"], "race.md")
        with open(p, "w") as f:
            f.write("old")

        def change(text):
            with open(p, "w") as f:
                f.write("written by someone else")
            return "mine"
        self.assertIs(N.edit_file(p, change), False)
        self.assertEqual(body(p), "written by someone else")

    def test_capture_daily_and_create(self):
        r = post("/api/notes/capture", text="buy milk", date="2026-12-27", time="09:05")[1]
        post("/api/notes/capture", text="second", date="2026-12-27", time="09:06")
        self.assertEqual(body(r["path"]), "# Inbox\n\n## 2026-12-27 09:05\n\nbuy milk\n\n## 2026-12-27 09:06\n\nsecond\n")
        d = post("/api/notes/daily", date="2026-12-27")[1]["path"]
        with open(d, "a") as f:
            f.write("mine\n")
        self.assertEqual(post("/api/notes/daily", date="2026-12-27")[1]["path"], d)
        self.assertIn("mine", body(d))
        post("/api/notes/capture", text="later", to="daily", date="2026-12-27", time="10:00")
        self.assertTrue(body(d).endswith("mine\n\n## 10:00\n\nlater\n"), body(d))
        self.assertEqual(post("/api/notes/daily", date="../../x")[0], 400)
        a = post("/api/notes/create", title="Idea: a/b?")[1]["path"]
        self.assertEqual((os.path.basename(a), body(a)), ("Idea- a-b.md", "# Idea: a/b?\n\n"))
        self.assertNotEqual(post("/api/notes/create", title="Idea: a/b?")[1]["path"], a)
        self.assertEqual(post("/api/notes/create", title="x", folder="../../..")[0], 403)
        os.symlink("/etc", P("Documents", "Notes", "out"))
        self.assertIn(post("/api/notes/create", title="x", folder="out")[0], (400, 403))

    def test_import_is_safe_and_export_reads_back(self):
        def pack(files):
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as z:
                for n, d in files:
                    z.writestr(n, d)
            return b.getvalue()
        put("mine/keep.md", "keep")
        data = pack([("mine/a.md", "# A\n[[b]]"), ("mine/s/b.md", "B"), ("mine/p.png", b"x"), ("mine/run.sh", "no"), ("mine/../../evil.md", "no"),
                     ("/abs.md", "no"), ("mine/.hidden.md", "no")])
        code, r = call("PUT", "/api/notes/import?name=mine.zip", data)
        self.assertEqual((code, r["made"], r["skipped"], r["rel"]), (200, 3, 4, "mine copy"), r)
        self.assertEqual(body(P("Documents", "Notes", "mine", "keep.md")), "keep")
        self.assertFalse(os.path.exists(P("Documents", "evil.md")) or os.path.exists(P("evil.md")) or os.path.exists("/abs.md"))
        self.assertEqual(call("PUT", "/api/notes/import?name=x.zip", b"garbage")[1]["error"], "bad_zip")
        self.assertEqual(call("PUT", "/api/notes/import?name=x.zip", pack([("a.exe", "x")]))[1]["error"], "nothing")
        self.assertEqual({i["rel"] for i in get("/api/notes/bundle")[1]["items"]}, {"mine/keep.md", "mine copy/a.md", "mine copy/s/b.md"})
        r, out = call("GET", "/api/fs/zip?path=~/Documents/Notes", raw=True)
        self.assertIn("Notes/mine/keep.md", [n.replace("./", "") for n in zipfile.ZipFile(io.BytesIO(out)).namelist()])

    def test_stays_inside_the_library(self):
        for path in ("/etc/passwd", T["data"] + "/pocketos.db", P("elsewhere.md")):
            self.assertIn(get("/api/notes/info", path=path)[0], (400, 403), path)
            self.assertIn(post("/api/notes/rename", path=path, to=P("Documents", "Notes", "x.md"))[0], (400, 403))
            self.assertIn(post("/api/notes/mark", path=path, fav=True)[0], (400, 403))
        self.assertEqual(get("/api/revisions", path=T["data"] + "/pocketos.db")[0], 403)
        put("a.md", "x")
        self.assertEqual(post("/api/notes/rename", path=P("Documents", "Notes", "a.md"), to="/etc/x.md")[0], 403)


class N_Revisions(unittest.TestCase):
    def setUp(self):
        self.p = P("rev-%d.md" % time.time_ns())

    def save(self, text, etag=None, path=None, **more):
        return post("/api/docs/save", path=path or self.p, text=text, **(dict(more, etag=etag) if etag else dict(more or {"create": True})))

    def revs(self, path=None):
        return get("/api/revisions", path=path or self.p)[1]["items"]

    def text(self, r, path=None):
        return get("/api/revisions/text", path=path or self.p, id=r["id"])[1]["text"]

    def test_thinning_rules(self):
        now = 1_800_000_000
        rows = [{"id": n, "at": now - n * 60, "kind": "save"} for n in range(3 * 1440)]       # one a minute for three days
        left = [r for r in rows if r["id"] not in set(N.thin(rows[:300], now))]
        self.assertEqual(left[0]["id"], 0)
        self.assertEqual(len(left[:300 - len(N.thin(rows[:300], now))]), 61)
        old = [{"id": n, "at": now - 40 * 86400 - n * 3600, "kind": "save"} for n in range(72)]
        self.assertIn(72 - len(N.thin(old, now)), (4, 5))
        kept = [{"id": n, "at": now - n, "kind": "before-restore"} for n in range(10)]
        self.assertEqual(N.thin(kept, now), [])
        self.assertEqual(N.thin([{"id": 1, "at": now + 99999, "kind": "save"}], now), [])

    def test_same_rules_as_a_normal_save(self):
        e = self.save("one\n")[1]["etag"]
        self.assertEqual(self.save("x")[1]["error"], "exists")
        self.assertEqual(self.save("x", "stale")[1]["error"], "changed")
        self.assertEqual(self.save("two\n", e)[0], 200)
        self.assertEqual(self.save("x", path="/etc/x.md")[0], 403)
        self.assertEqual(body(self.p), "two\n")

    def test_what_the_terminal_wrote_is_kept(self):
        with open(self.p, "w") as f:
            f.write("written in the terminal\n")
        e = get("/api/fs/read", path=self.p)[1]["etag"]
        e = self.save("edited here\n", e)[1]["etag"]
        self.assertEqual([self.text(r) for r in self.revs()], ["edited here\n", "written in the terminal\n"])
        with open(self.p, "w") as f:
            f.write("terminal again\n")
        self.assertEqual(self.save("mine", e)[1]["error"], "changed")
        self.assertEqual(body(self.p), "terminal again\n")
        self.assertEqual(self.save("keep mine\n", e, force=True)[0], 200)
        texts = {self.text(r): r["kind"] for r in self.revs()}
        self.assertEqual(texts["terminal again\n"], "replaced")
        self.assertIn("keep mine\n", texts)

    def test_restore_keeps_the_current_text(self):
        e = self.save("v1\r\n", eol="\r\n", create=True)[1]["etag"]
        e = self.save("v2\n", e)[1]["etag"]
        old = next(r for r in self.revs() if self.text(r) == "v1\n")
        self.assertEqual(post("/api/revisions/restore", path=self.p, id=old["id"], etag="stale")[1]["error"], "changed")
        self.assertEqual(body(self.p), "v2\n")
        r = post("/api/revisions/restore", path=self.p, id=old["id"], etag=e)[1]
        self.assertEqual(body(self.p), "v1\r\n", "restored byte for byte")
        v2 = next(x for x in self.revs() if self.text(x) == "v2\n")
        self.assertEqual(v2["kind"], "before-restore")
        self.assertTrue(self.revs()[0]["current"])
        post("/api/revisions/restore", path=self.p, id=v2["id"], etag=r["etag"])
        self.assertEqual(body(self.p), "v2\n")
        with open(self.p, "w") as f:
            f.write("changed outside")
        self.assertEqual(post("/api/revisions/restore", path=self.p, id=v2["id"], etag=r["etag"])[1]["error"], "changed")

    def test_history_follows_renames(self):
        e = self.save("first\n")[1]["etag"]
        self.save("second\n", e)
        b, c = self.p + "-b.md", self.p + "-c.md"
        self.assertEqual(post("/api/docs/move", **{"from": self.p, "to": b})[0], 200)
        self.assertEqual(len(self.revs(b)), 2)
        os.rename(b, c)         # in the terminal
        self.assertEqual(len(self.revs(c)), 2)
        self.assertEqual(self.revs(b), [])
        shutil.copy(c, b)       # a copy does not take the history away
        self.assertEqual((self.revs(b), len(self.revs(c))), ([], 2))

    def test_private_and_removable(self):
        e = self.save("secret one\n")[1]["etag"]
        self.save("secret two\n", e)
        store = os.path.join(T["data"], "revisions")
        self.assertEqual(os.stat(store).st_mode & 0o777, 0o700)
        n = sum(len(f) for _, _, f in os.walk(store))
        self.assertEqual(post("/api/revisions/clear", path=self.p)[1]["removed"], 2)
        self.assertEqual(sum(len(f) for _, _, f in os.walk(store)), n - 2)
        self.assertEqual(self.revs(), [])
        self.assertEqual(body(self.p), "secret two\n")
        other = P("other-rev.md")
        self.save("x", path=other)
        self.assertEqual(get("/api/revisions/text", path=self.p, id=99999)[0], 404)

    def test_parallel_saves_leave_one_winner_and_no_broken_history(self):
        e = self.save("start\n")[1]["etag"]
        got = []
        ts = [threading.Thread(target=lambda n=n: got.append((n, self.save("writer %d\n" % n, e)[0]))) for n in range(6)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        won = [n for n, code in got if code == 200]
        self.assertEqual(len(won), 1, got)
        self.assertEqual(body(self.p), "writer %d\n" % won[0])
        self.assertEqual([self.text(r) for r in self.revs()][0], "writer %d\n" % won[0])


D = date.fromisoformat


class O_Planner(unittest.TestCase):
    def tearDown(self):
        for i in self.all():
            post("/api/planner/delete", id=i["id"])

    def all(self, today="2026-12-27"):
        return get("/api/planner", today=today)[1]["items"]

    def one(self, tid, **k):
        return next((i for i in self.all(**k) if i["id"] == tid), None)

    def add(self, title="t", **k):
        code, r = post("/api/planner/save", title=title, **k)
        self.assertEqual(code, 200, r)
        return r["id"]

    def test_repeat_dates(self):
        month = {"kind": "monthly", "day": 31}
        d, got = D("2027-10-31"), []
        for _ in range(6):
            d = L.next_date(month, d)
            got.append(d.isoformat())
        self.assertEqual(got, ["2027-11-30", "2027-12-31", "2028-01-31", "2028-02-29", "2028-03-31", "2028-04-30"])
        self.assertEqual(L.next_date(month, D("2027-01-31")), D("2027-02-28"))
        self.assertEqual(L.next_date({"kind": "monthly", "day": 29}, D("2028-02-29")), D("2028-03-29"))
        year = {"kind": "yearly", "month": 2, "day": 29}
        self.assertEqual(L.next_date(year, D("2028-02-29")), D("2029-02-28"))
        self.assertEqual(L.next_date(year, D("2031-02-28")), D("2032-02-29"))
        for a, b in (("2027-03-13", "2027-03-14"), ("2027-03-14", "2027-03-15"), ("2027-11-06", "2027-11-07"), ("2027-11-07", "2027-11-08"), ("2027-03-28", "2027-03-29"), ("2027-10-31", "2027-11-01")):
            self.assertEqual(L.next_date({"kind": "daily"}, D(a)), D(b))       # days on which clocks change
        self.assertEqual(L.next_date({"kind": "weekdays"}, D("2026-12-25")), D("2026-12-28"))
        self.assertEqual(L.next_date({"kind": "weekly", "days": [0, 3]}, D("2026-12-28")), D("2026-12-31"))
        self.assertEqual(L.next_date({"kind": "weekly", "days": [0]}, D("2026-12-28")), D("2027-01-04"))
        self.assertEqual(L.next_date({"kind": "every", "n": 3}, D("2026-12-01"), D("2026-12-09")), D("2026-12-10"))
        self.assertEqual(L.next_date({"kind": "every", "n": 3}, D("2026-12-01"), D("2026-12-10")), D("2026-12-13"))
        self.assertEqual(L.next_date({"kind": "daily"}, D("2026-12-20"), D("2026-12-27")), D("2026-12-28"), "finished late")
        self.assertEqual(L.next_date(month, D("2027-01-31"), D("2027-03-05")), D("2027-03-31"))
        self.assertIsNone(L.next_date({"kind": "daily"}, date.max))
        self.assertEqual(L.moment("2027-03-14", "00:10", 30), "2027-03-13T23:40")

    def test_everything_round_trips(self):
        pid = post("/api/projects/create", name="Plan proj %d" % time.time_ns(), template="general")[1]["id"]
        rule = {"kind": "weekly", "days": [4, 1, 1]}
        t = self.add("Call Sam", notes="n1\nn2", priority="high", due="2026-12-31", time="15:00", project=pid, tags=["#home", "a b", "home"], minutes=45,
                     repeat=rule, remind=10, plan="2026-12-27", items=[{"title": "one"}, {"title": "two", "done": True}, {"title": " "}])
        i = self.one(t)
        self.assertEqual({k: i[k] for k in ("title", "notes", "priority", "due", "time", "project", "tags", "minutes", "remind", "plan", "done")},
                         dict(title="Call Sam", notes="n1\nn2", priority="high", due="2026-12-31", time="15:00", project=pid, tags=["home", "a-b"], minutes=45, remind=10, plan="2026-12-27", done=False))
        self.assertEqual((i["repeat"], [(x["title"], x["done"]) for x in i["items"]]), ({"kind": "weekly", "days": [1, 4]}, [("one", False), ("two", True)]))
        post("/api/planner/item", id=i["items"][0]["id"], done=True)
        post("/api/planner/save", id=t, title="Call Sam Smith")
        i = self.one(t)
        self.assertEqual((i["title"], i["time"], all(x["done"] for x in i["items"])), ("Call Sam Smith", "15:00", True))
        self.assertEqual([x["due"] for x in get("/api/tasks")[1]["items"] if x["id"] == t], ["2026-12-31"], "the shared table has it too")
        p = next(p for p in get("/api/planner")[1]["projects"] if p["id"] == pid)
        self.assertEqual((p["open"], p["done"]), (1, 0))
        post("/api/projects/remove", id=pid)
        self.assertIsNone(self.one(t)["project"])

    def test_bad_values(self):
        for bad in (dict(title=" "), dict(title="x", due="2026-02-30"), dict(title="x", time="25:00"), dict(title="x", priority="max"), dict(title="x", minutes=-1), dict(title="x", minutes=True),
                    dict(title="x", repeat={"kind": "weekly", "days": []}), dict(title="x", repeat={"kind": "every", "n": 0}), dict(title="x", repeat={"kind": "cron"}), dict(title="x", project="1"), dict(title="x", items="no")):
            self.assertEqual(post("/api/planner/save", **bad)[0], 400, bad)
        self.assertEqual(post("/api/planner/save", id=999999, title="x")[0], 404)
        self.assertEqual(post("/api/planner/done", id=999999, done=True)[0], 404)

    def test_finishing_makes_exactly_one_next(self):
        t = self.add("Rent", due="2027-01-31", repeat={"kind": "monthly", "day": 31}, items=[{"title": "pay", "done": True}], time="09:00")
        got = []
        ts = [threading.Thread(target=lambda: got.append(post("/api/planner/done", id=t, done=True, today="2027-01-31")[0])) for _ in range(5)]
        [x.start() for x in ts]
        [x.join() for x in ts]
        self.assertEqual(got, [200] * 5)
        for _ in range(3):
            live = [i for i in self.all("2027-01-31") if not i["done"]]
        self.assertEqual([(i["title"], i["due"], i["time"], [x["done"] for x in i["items"]]) for i in live], [("Rent", "2027-02-28", "09:00", [False])])
        n = post("/api/planner/done", id=live[0]["id"], done=True, today="2027-02-28")[1]["next"]
        self.assertEqual(n["due"], "2027-03-31", "back to the 31st after a short month")
        post("/api/planner/done", id=n["id"], done=False)

    def test_unticking_takes_an_unused_next_back(self):
        t = self.add("Water", due="2027-01-01", repeat={"kind": "daily"})
        post("/api/planner/done", id=t, done=True, today="2027-01-01")
        post("/api/planner/done", id=t, done=False, today="2027-01-01")
        self.assertEqual([i["id"] for i in self.all() if not i["done"]], [t])
        n = post("/api/planner/done", id=t, done=True, today="2027-01-01")[1]["next"]
        post("/api/planner/save", id=n["id"], notes="now it matters")
        post("/api/planner/done", id=t, done=False, today="2027-01-01")
        self.assertEqual(len([i for i in self.all() if not i["done"]]), 2)
        self.assertEqual(post("/api/planner/done", id=t, done=True, today="2027-01-01")[0], 200)
        self.assertEqual(len([i for i in self.all() if not i["done"]]), 1, "no second copy")

    def test_the_older_app_shares_the_table(self):
        c = dbase()
        with c:
            old = c.execute("INSERT INTO tasks(title,priority,status,due_date,created_at) VALUES('typed','urgent','open','friday','x1')").lastrowid
        i = self.one(old)
        self.assertEqual((i["title"], i["priority"], i["due"], i["dueText"]), ("typed", "normal", "", "friday"))
        post("/api/planner/save", id=old, notes="hi")
        self.assertEqual(c.execute("SELECT due_date FROM tasks WHERE id=?", (old,)).fetchone()[0], "friday", "untouched until a date is chosen")
        post("/api/planner/save", id=old, due="2027-01-01", repeat={"kind": "daily"}, items=[{"title": "s"}])
        with c:
            c.execute("UPDATE tasks SET status='done' WHERE id=?", (old,))      # finished in the terminal
        for _ in range(2):
            live = [i for i in self.all("2027-01-01") if not i["done"]]
        self.assertEqual([i["due"] for i in live], ["2027-01-02"])
        with c:
            c.execute("DELETE FROM tasks")
        self.assertEqual(self.all(), [])
        self.assertEqual([c.execute("SELECT COUNT(*) FROM " + t).fetchone()[0] for t in ("pos_task_meta", "pos_task_items")], [0, 0], "nothing left behind")
        with c:
            c.execute("INSERT INTO tasks(title,priority,status,due_date,created_at) VALUES('old task','high','open','','x')")
        c.close()

    def test_core_calls_still_work(self):
        t = post("/api/tasks/save", title="from dashboard", priority="low")[1]["id"]
        self.assertEqual(self.one(t)["priority"], "low")
        post("/api/tasks/save", id=t, done=True)
        i = self.one(t)
        self.assertEqual((i["done"], i["doneOn"]), (True, "2026-12-27"))
        post("/api/tasks/delete", id=t)
        self.assertIsNone(self.one(t))

    def test_delete_and_undo(self):
        t = self.add("precious", notes="n", due="2027-01-01", items=[{"title": "s", "done": True}], tags=["x"])
        before = self.one(t)
        u = post("/api/planner/delete", id=t)[1]["undo"]
        self.assertIsNone(self.one(t))
        self.assertEqual(post("/api/planner/undelete", undo=u)[0], 200)
        after = self.one(t)
        for x in before["items"] + after["items"]:
            x.pop("id")
        self.assertEqual(after, before)
        self.assertEqual(post("/api/planner/undelete", undo=u)[0], 404, "only once")

    def test_day_plan_and_calendar(self):
        a, b, r = self.add("a"), self.add("b"), self.add("r", due="2027-01-31", repeat={"kind": "monthly", "day": 31})
        self.assertEqual(post("/api/planner/plan", date="2026-12-27", order=[b, a])[0], 200)
        plan = sorted((i for i in self.all() if i["plan"] == "2026-12-27"), key=lambda i: i["pos"])
        self.assertEqual([i["id"] for i in plan], [b, a])
        post("/api/planner/plan", remove=[b])
        self.assertEqual([i["id"] for i in self.all() if i["plan"]], [a])
        self.assertEqual(get("/api/planner/repeats", **{"from": "2027-02-01", "to": "2027-03-31"})[1]["items"], [{"id": r, "date": "2027-02-28"}, {"id": r, "date": "2027-03-31"}])
        self.assertEqual(get("/api/planner/repeats", **{"from": "2027-02-01", "to": "2030-03-31"})[0], 400)

    def test_reminders_are_claimed_once(self):
        t = self.add("call", due="2026-12-27", time="15:00", remind=10, now="2026-12-27T09:00")
        mine = lambda: [i for i in get("/api/planner/reminders")[1]["items"] if i["id"] == t]     # noqa: E731
        self.assertEqual(mine()[0]["at"], "2026-12-27T14:50")
        got = []
        ts = [threading.Thread(target=lambda: got.extend(post("/api/planner/reminded", items=[{"id": t, "at": "2026-12-27T14:50"}])[1]["items"])) for _ in range(4)]
        [x.start() for x in ts]
        [x.join() for x in ts]
        self.assertEqual((got, mine()), ([t], []))
        post("/api/planner/save", id=t, time="16:00", now="2026-12-27T14:55")
        self.assertEqual(mine()[0]["at"], "2026-12-27T15:50", "a new time is a new reminder")
        post("/api/planner/save", id=t, time="08:00", now="2026-12-27T14:55")
        self.assertEqual(mine(), [], "already past when it was set")

    def test_z_other_table_shapes(self):
        """The smallest and an awkward tasks table, in a separate database."""
        code = r'''
import json, os, sqlite3, sys
from pocketd import config, db, planner
from pocketd.web import Request
config.ensure_dirs()
c = sqlite3.connect(db.PATH)
c.executescript(sys.argv[1]); c.commit(); before = c.execute("SELECT sql FROM sqlite_master WHERE name='tasks'").fetchone()[0]
db.init()
class R(Request):
    def __init__(self, **j): self._json, self.query, self.length = j, {}, 0
t = planner.save(R(title="new", due="2027-01-31", priority="high", repeat={"kind": "monthly", "day": 31}, notes="mine"))["id"]
i = {x["id"]: x for x in planner.overview(R())["items"]}
assert i[1]["title"] == "old", i
assert (i[t]["due"], i[t]["priority"], i[t]["notes"]) == ("2027-01-31", "high", "mine"), i
planner.done(R(id=t, done=True, today="2027-01-31"))
live = [x for x in planner.overview(R())["items"] if not x["done"] and x["title"] == "new"]
assert [x["due"] for x in live] == ["2027-02-28"], live
assert c.execute("SELECT sql FROM sqlite_master WHERE name='tasks'").fetchone()[0] == before
u = planner.delete(R(id=1))["undo"]; planner.undelete(R(undo=u))
c.execute("DELETE FROM tasks"); c.execute("INSERT INTO tasks(id,title%s) VALUES(1,'reused'%s)" % (sys.argv[2], sys.argv[3])); c.commit()
planner.save(R(id=1, notes="new owner"))
print("ok")
'''
        for n, (sql, cols, vals) in enumerate((
                ("CREATE TABLE tasks(id INTEGER PRIMARY KEY, title TEXT NOT NULL); INSERT INTO tasks(title) VALUES('old');", "", ""),
                ("CREATE TABLE tasks(id INTEGER PRIMARY KEY, title TEXT NOT NULL, status TEXT, notes TEXT NOT NULL, time INTEGER NOT NULL, owner TEXT NOT NULL); INSERT INTO tasks(title,notes,time,owner) VALUES('old','theirs',5,'me');",
                 ",notes,time,owner", ",'a',1,'b'"))):
            data = os.path.join(T["tmp"], "shape%d" % n)
            r = subprocess.run([sys.executable, "-c", code, sql, cols, vals], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=120,
                               env=dict(os.environ, HOME=T["tmp"], POCKETOS_HOME=data, PYTHONPATH=os.path.join(ROOT, "shim") + os.pathsep + ROOT))
            self.assertEqual(r.stdout.decode().strip(), "ok")
