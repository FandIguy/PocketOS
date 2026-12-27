"""Pairing. A browser proves it belongs to you by entering the PIN shown in iSH, once."""
import hashlib
import hmac
import os
import re
import secrets
import threading
import time

from . import config

COOKIE = "pocketos_session"
MAX_AGE = 180 * 86400
PIN_FILE = os.path.join(config.RUN, "pin")
PIN_LIFE = 600
_lock = threading.Lock()
_state = {"fails": 0, "until": 0.0}
_sessions = None


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def sessions():
    global _sessions
    if _sessions is None:
        now = time.time()
        raw = config.read_json("sessions.json", {})
        _sessions = {k: v for k, v in raw.items() if now - v.get("created", 0) < MAX_AGE}
    return _sessions


def new_pin():
    pin = "%06d" % secrets.randbelow(10 ** 6)
    config.write_private(PIN_FILE, pin + "\n")
    return pin


def read_pin():
    """The PIN, or nothing once it is ten minutes old."""
    try:
        if not 0 <= time.time() - os.stat(PIN_FILE).st_mtime + 5 < PIN_LIFE + 5:
            return ""
        with open(PIN_FILE) as f:
            return f.read().strip()
    except OSError:
        return ""


def check(cookie_header):
    if not cookie_header:
        return None
    # Another localhost port can plant a junk cookie with our name, so try each one.
    for token in re.findall(r"(?:^|;\s*)" + COOKIE + r"=([A-Za-z0-9_-]{20,100})(?=;|$)", cookie_header)[:10]:
        sid = _hash(token)
        s = sessions().get(sid)
        if s and time.time() - s["created"] <= MAX_AGE:
            return sid
    return None


def check_key(sid, key):
    s = sessions().get(sid) if sid else None
    return bool(s and key and hmac.compare_digest(s.get("key", "").encode(), _hash(key).encode()))


def pair(pin, agent):
    """Returns (cookie or None, key, seconds to wait)."""
    with _lock:
        now = time.monotonic()
        if now < _state["until"]:
            return None, None, int(_state["until"] - now) + 1
        real = read_pin()
        if not real or not hmac.compare_digest(real.encode(), str(pin).strip().encode("utf-8", "replace")):
            _state["fails"] += 1
            if _state["fails"] >= 5:
                _state.update(fails=0, until=now + 30)
                new_pin()
                return None, None, 30
            return None, None, 0
        _state["fails"] = 0
        token, key = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        sessions()[_hash(token)] = {"created": int(time.time()), "agent": (agent or "")[:200], "key": _hash(key)}
        config.write_json("sessions.json", sessions())
        new_pin()   # each PIN pairs one browser
        return "%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Strict" % (COOKIE, token, MAX_AGE), key, 0


def revoke(sid):
    with _lock:
        found = sessions().pop(sid, None)
        config.write_json("sessions.json", sessions())
        return found is not None
