"""Loaded by every Python started from a POCKET OS terminal or server.

Python 3.11+ implements time.sleep() with clock_nanosleep(), a system call that
iSH does not provide, so time.sleep() raises "Function not implemented". When
(and only when) that is the case, replace it with an equivalent built on
select(), which iSH does support.
"""
import time as _time


def _fix_sleep():
    try:
        _time.sleep(0.000001)
        return False
    except OSError as exc:
        if exc.errno != 38:  # ENOSYS
            return False
    import select

    def sleep(seconds):
        seconds = float(seconds)
        if seconds < 0:
            raise ValueError("sleep length must be non-negative")
        end = _time.monotonic() + seconds
        while True:
            left = end - _time.monotonic()
            if left <= 0:
                select.select([], [], [], 0)
                return
            select.select([], [], [], left)

    _time.sleep = sleep
    return True


SLEEP_PATCHED = _fix_sleep()
