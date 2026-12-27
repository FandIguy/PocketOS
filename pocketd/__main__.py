"""python3 -m pocketd serve | caps"""
import fcntl
import os
import signal
import sys
import threading
import time

from . import SLEEP_PATCHED, VERSION, config


# Every module that registers routes or migrations. Order does not matter.
MODULES = ("fs", "db", "term", "servers", "projects", "git", "system", "apps",
           "archive", "backup", "monitor", "dev", "planner", "notes", "security", "cases", "learn", "creative", "remote")


def load_modules():
    import importlib
    for name in MODULES:
        importlib.import_module("pocketd." + name)


def serve():
    config.ensure_dirs()
    # One backend per data folder, however it is started. The lock dies with the process.
    lock = open(os.path.join(config.RUN, "lock"), "a+")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("POCKET OS is already running.", file=sys.stderr)
        return 3
    from . import auth, db, web
    load_modules()
    from . import servers, system, term
    db.init()
    port = config.port()
    try:
        httpd = web.make_server(port)
    except OSError as e:
        print("Could not use port %d: %s" % (port, e.strerror), file=sys.stderr)
        return 4
    for name in os.listdir(config.RUN):
        if name.startswith("zip-"):
            os.unlink(os.path.join(config.RUN, name))
    from . import archive
    recovered = archive.recover_renames()
    if recovered:
        print("Gave %d files their names back after an interrupted rename." % recovered, flush=True)
    auth.new_pin()
    config.write_private(os.path.join(config.RUN, "pid"), "%d\n" % os.getpid())
    stopping = []     # a handler must not touch an Event: it can deadlock on the Event's own lock
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, lambda *a: stopping.append(1))
    if config.load().get("awake", True) and system.is_ish():
        system.awake(True)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 1}, daemon=True).start()
    print("POCKET OS %s on http://localhost:%d%s" % (VERSION, port, " (sleep shim on)" if SLEEP_PATCHED else ""), flush=True)
    # Short sleeps, because iSH may hand the signal to another thread and leave this one asleep.
    while not stopping and not system.stop_event.is_set():
        time.sleep(0.5)
    print("Stopping.", flush=True)
    servers.stop_all()
    term.close_all()
    system.awake(False)
    httpd.shutdown()
    for f in ("pid", "pin"):
        try:
            os.unlink(os.path.join(config.RUN, f))
        except OSError:
            pass
    return 0


def caps():
    config.ensure_dirs()
    from . import system
    title = {"full": "Fully supported", "limited": "Supported with limitations", "package": "Requires an additional package",
             "bridge": "Requires the Safari-to-iSH bridge (included)", "impossible": "Not possible within iOS and iSH", "failed": "Failed on this device"}
    rows = system.capabilities()
    i = system.info()
    print("# POCKET OS capability report\n\niSH: %s, kernel %s, Alpine %s, Python %s\nFree space: %.1f GB\n"
          % ("yes" if i["ish"] else "NO (this is not iSH)", i["kernel"], i["alpine"] or "?", i["python"], i["disk"]["free"] / 1e9))
    for level, name in title.items():
        got = [r for r in rows if r["level"] == level]
        if got:
            print("## %s\n" % name)
            for r in got:
                print("- %s: %s" % (r["name"], r["detail"]))
            print()
    return 0


if __name__ == "__main__":
    os.umask(0o022)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "serve"
    if cmd in ("app", "backup"):       # pos app ..., pos backup ...
        config.ensure_dirs()
        load_modules()
        from . import apps, backup, db
        db.init()
        sys.exit((apps if cmd == "app" else backup).cli(sys.argv[2:]))
    sys.exit({"serve": serve, "caps": caps}.get(cmd, serve)())
