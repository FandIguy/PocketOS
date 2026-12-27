"""Paths, settings and small file helpers."""
import json
import os
import tempfile
import threading

HOME = os.path.realpath(os.path.expanduser("~"))
DATA = os.path.realpath(os.environ.get("POCKETOS_HOME") or os.path.join(HOME, ".pocketos"))
RUN = os.path.join(DATA, "run")
LOGS = os.path.join(DATA, "logs")
TRASH = os.path.join(DATA, "trash")
APPS = os.path.join(DATA, "apps")
BACKUPS = os.path.join(DATA, "backups")
DEFAULT_PORT = 8787

_lock = threading.RLock()


def ensure_dirs():
    for d in (DATA, RUN, LOGS, TRASH, APPS, BACKUPS):
        os.makedirs(d, exist_ok=True)
        os.chmod(d, 0o700)


def read_json(name, default):
    try:
        with open(os.path.join(DATA, name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(name, value):
    write_private(os.path.join(DATA, name), json.dumps(value, indent=1))


def write_private(path, text):
    """Atomically replace a 0600 file."""
    with _lock:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            os.chmod(tmp, 0o600)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


def load():
    cfg = read_json("config.json", {})
    return cfg if isinstance(cfg, dict) else {}


def port():
    raw = os.environ.get("POCKETOS_PORT") or load().get("port") or DEFAULT_PORT
    try:
        p = int(raw)
        return p if 1024 <= p <= 65535 else DEFAULT_PORT
    except (TypeError, ValueError):
        return DEFAULT_PORT


def roots():
    """Directories the file APIs may touch: home, iOS mounts, and anything added in config.json."""
    out = [HOME]
    for extra in ["/mnt"] + list(load().get("roots") or []):
        if isinstance(extra, str) and extra.startswith("/"):
            real = os.path.realpath(extra)
            if real != "/" and os.path.isdir(real) and real not in out:
                out.append(real)
    return out
