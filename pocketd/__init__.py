"""POCKET OS backend. Standard library only, Python 3.8+."""
import os

VERSION = "1.1.0"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHIM = os.path.join(ROOT, "shim")

# iSH lacks clock_nanosleep; see shim/sitecustomize.py. Must run before anything sleeps.
import importlib.util as _u  # noqa: E402

_spec = _u.spec_from_file_location("pocketd_sleepfix", os.path.join(SHIM, "sitecustomize.py"))
_mod = _u.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
SLEEP_PATCHED = _mod.SLEEP_PATCHED
