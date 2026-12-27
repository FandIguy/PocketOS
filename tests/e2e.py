"""Browser end-to-end test (developer machine only; needs Playwright and Chrome).

  python3 tests/e2e.py http://localhost:8787 PIN_FILE [desk|portrait|landscape] [area ...]

Runs every tests/e2e_*.py, or only the areas named, against a running backend.
"""
import glob
import importlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import e2e_lib  # noqa: E402

for name in sorted(os.path.basename(f)[:-3] for f in glob.glob(os.path.join(HERE, "e2e_*.py"))):
    if name != "e2e_lib" and (len(sys.argv) < 5 or name[4:] in sys.argv[4:]):
        print("-- " + name[4:], flush=True)
        importlib.import_module(name)
e2e_lib.finish()
