#!/usr/bin/env python3
"""POCKET OS backend self-test. Run on the phone with:  pos selftest [area ...]

Starts a second, private backend with a temporary home folder, so your files, projects
and settings are never touched. Runs every tests/t_*.py, or just the areas you name.
"""
import glob
import importlib
import os
import platform
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness  # noqa: E402

REAL_HOME = os.path.expanduser("~")


class Result(unittest.TextTestResult):
    rows = []

    def startTest(self, test):
        super().startTest(test)
        self.t0 = time.monotonic()

    def note(self, test, state, why=""):
        name = "%s: %s" % (type(test).__name__.split("_", 1)[-1], test._testMethodName[5:].replace("zz_", "").replace("z_", "").replace("_", " "))
        self.rows.append((state, name, time.monotonic() - self.t0, why))
        print("%-5s %s (%.1fs)" % (state, name, time.monotonic() - self.t0), flush=True)

    def addSuccess(self, test):
        self.note(test, "PASS")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.note(test, "FAIL", str(err[1])[:300])

    def addError(self, test, err):
        super().addError(test, err)
        if hasattr(test, "_testMethodName"):
            self.note(test, "ERROR", str(err[1])[:300])

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.note(test, "SKIP", reason)


if __name__ == "__main__":
    print("Testing in a temporary folder. In iSH this takes a few minutes.\n", flush=True)
    t0 = time.monotonic()
    runner = unittest.TextTestRunner(stream=sys.stdout, resultclass=Result, verbosity=0)
    names = sorted(os.path.basename(f)[:-3] for f in glob.glob(os.path.join(HERE, "t_*.py")))
    want = sys.argv[1:]
    suite = unittest.TestSuite()
    for name in names:
        if want and name[2:] not in want:
            continue
        mod = importlib.import_module(name)
        for cls in sorted((c for c in vars(mod).values() if isinstance(c, type) and issubclass(c, unittest.TestCase) and c.__module__ == name), key=lambda c: c.__name__):
            suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(cls))
    harness.begin()
    try:
        result = runner.run(suite)
    finally:
        harness.end()
    ish = "ish" in platform.release()
    rows = Result.rows
    lines = ["# POCKET OS self-test", "", "%s on %s, Python %s, %d s" % (time.strftime("%Y-%m-%d %H:%M"), platform.release(), platform.python_version(), time.monotonic() - t0),
             "Environment: %s" % ("iSH" if ish else "not iSH"), "Passed %d of %d" % (sum(r[0] == "PASS" for r in rows), len(rows)), "", "| Result | Test | Seconds | Note |", "| --- | --- | --- | --- |"]
    lines += ["| %s | %s | %.1f | %s |" % (s, n, d, w.replace("\n", " ").replace("|", "/")) for s, n, d, w in rows]
    out = os.environ.get("SELFTEST_REPORT") or os.path.join(REAL_HOME, "pocketos-selftest.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\nReport saved to %s" % out)
    sys.exit(not result.wasSuccessful())
