"""Backend behaviour the desktop relies on: how settings are stored, and the data behind the dashboard and setup."""
import os
import threading
import unittest

from harness import P, call, get, post


class T_Desk(unittest.TestCase):
    def test_nested_settings_survive_and_null_resets(self):
        desk = {"extra": [{"id": "app:git", "kind": "app", "target": "git", "label": "Git", "icon": "git"}], "hide": ["home"], "order": ["trash"]}
        post("/api/settings", desk=desk, keys={"terminal": ["ctrl+alt+KeyY"]}, defaults={"txt": "docs"}, theme="light")
        s = get("/api/settings")[1]
        self.assertEqual((s["desk"], s["keys"], s["defaults"], s["theme"]), (desk, {"terminal": ["ctrl+alt+KeyY"]}, {"txt": "docs"}, "light"))
        post("/api/settings", desk=None, keys=None, defaults=None, theme=None)
        s = get("/api/settings")[1]
        self.assertFalse({"desk", "keys", "defaults", "theme"} & set(s))

    def test_settings_saved_at_once_all_count(self):
        ts = [threading.Thread(target=post, args=("/api/settings",), kwargs={"par%d" % i: i}) for i in range(12)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        s = get("/api/settings")[1]
        self.assertEqual([s.get("par%d" % i) for i in range(12)], list(range(12)))
        post("/api/settings", **{"par%d" % i: None for i in range(12)})

    def test_settings_too_large_are_refused_and_old_ones_kept(self):
        post("/api/settings", accent="mint")
        self.assertEqual(post("/api/settings", dashboard=[{"id": "x", "kind": "note", "o": {"text": "x" * 120000}}])[0], 413)
        s = get("/api/settings")[1]
        self.assertEqual(s["accent"], "mint")
        self.assertNotIn("dashboard", s)

    def test_recent_files_come_newest_first_without_a_search_word(self):
        os.makedirs(P("recent"), exist_ok=True)
        for i, n in enumerate(("old.md", "new.md", "mid.md")):
            with open(P("recent", n), "w") as f:
                f.write("x")
            os.utime(P("recent", n), (1000 + [1, 3, 2][i],) * 2)
        r = get("/api/fs/search", path=P("recent"), ext=".md", limit=500)[1]
        self.assertEqual([i["name"] for i in r["items"]], ["new.md", "mid.md", "old.md"])

    def test_missing_documents_folder_is_an_empty_answer_for_setup(self):
        code, r = get("/api/fs/search", path="~/no-such-folder", limit=1)
        self.assertTrue(code == 404 or r["items"] == [], (code, r))

    def test_picture_for_the_wallpaper_is_served_as_an_image(self):
        with open(P("w.png"), "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n")
        r, _ = call("GET", "/api/fs/raw?path=" + P("w.png"), raw=True)
        self.assertEqual((r.status, r.getheader("Content-Type")), (200, "image/png"))
