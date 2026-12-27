"""Search inside a folder, and work out replacements.

A regular expression can take forever, and Python cannot interrupt one. So dev.py runs this file
as a separate process that it can kill. It imports nothing from the rest of POCKET OS. Plain-text
searches cannot run away, so for those dev.py calls these functions directly.
"""
import fnmatch
import json
import os
import re
import stat
import sys
import time

MAX_FILE = 1024 * 1024
MAX_FILES = 8000
PER_FILE = 500
TOTAL = 2000


def compile_query(o):
    q = o["q"] if o.get("regex") else re.escape(o["q"])
    if o.get("word"):
        q = r"(?<!\w)(?:%s)(?!\w)" % q
    return re.compile(q, re.M | (0 if o.get("case") else re.I))


def patterns(raw):
    return [p.strip().strip("/").replace("**/", "*") for p in (raw or "").split(",") if p.strip().strip("/")]


def named(rel, pats):
    """Whether a relative path is covered by a list such as "*.py, src, docs/*.md"."""
    return any(fnmatch.fnmatch(rel, p) or rel.startswith(p + "/") if "/" in p else any(fnmatch.fnmatch(x, p) for x in rel.split("/")) for p in pats)


def decode(data):
    """(text, encoding, line ending), or None for a file that is not text."""
    if b"\0" in data[:8192]:
        return None
    bom = data.startswith(b"\xef\xbb\xbf")
    try:
        enc = "utf-8-sig" if bom else "utf-8"
        text = data.decode(enc)
    except UnicodeDecodeError:
        text, enc = data.decode("latin-1"), "latin-1"
    # Files that use Windows line endings throughout are searched without them, so $ works. Mixed files are left as they are.
    crlf = text.count("\r\n")
    if crlf and crlf == text.count("\n"):
        return text.replace("\r\n", "\n"), enc, "\r\n"
    return text, enc, "\n"


def expand(m, repl, regex):
    if not regex:
        return repl

    def one(x):
        t = x.group(0)
        if t in ("$$", "\\\\"):
            return t[0]
        if t in ("\\n", "\\t"):
            return {"n": "\n", "t": "\t"}[t[1]]
        if t == "$&":
            return m.group(0)
        name = x.group(1) or x.group(2)
        try:
            return m.group(int(name) if name.isdigit() else name) or ""
        except (IndexError, error):
            return t
    return re.sub(r"\$\$|\\\\|\\n|\\t|\$&|[$\\](\d)|\$\{(\w+)\}", one, repl)


error = re.error


def find(rx, o, text):
    """(start, end, replacement) of every match. Empty matches are left out."""
    repl = o.get("repl")
    if not o.get("regex") or "\\n" in o["q"]:
        for m in rx.finditer(text):
            if m.end() > m.start():
                yield m.start(), m.end(), None if repl is None else expand(m, repl, o.get("regex"))
        return
    at = 0
    for line in text.split("\n"):         # like other editors: a pattern stays within a line unless it asks for \n
        for m in rx.finditer(line):
            if m.end() > m.start():
                yield at + m.start(), at + m.end(), None if repl is None else expand(m, repl, True)
        at += len(line) + 1


def load(path):
    """(stat numbers, decoded) for a regular text file of reasonable size, else None."""
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            return None
        with open(path, "rb") as f:
            st = os.fstat(f.fileno())
            if st.st_size > MAX_FILE:
                return None
            got = decode(f.read())
    except OSError:
        return None
    return got and ((st.st_mtime_ns, st.st_size, st.st_ino), got)


def scan(o, emit):
    """Report {"path", "stat", "matches", "more"} for each file, then a summary."""
    rx, inc, exc = compile_query(o), patterns(o.get("include")), patterns(o.get("exclude"))
    root, skip, private = o["root"], set(o["skip"]), o["private"]
    end = time.monotonic() + o["seconds"]
    total = files = big = 0
    why = None
    for base, dirs, names in os.walk(root):
        rel0 = os.path.relpath(base, root)
        rel0 = "" if rel0 == "." else rel0 + "/"
        dirs[:] = sorted(d for d in dirs if d not in skip and os.path.join(base, d) != private and not named(rel0 + d, exc))
        for name in sorted(names):
            rel = rel0 + name
            if inc and not named(rel, inc) or named(rel, exc):
                continue
            if time.monotonic() > end:
                why = "time"
            elif files >= MAX_FILES:
                why = "files"
            if why:
                break
            files += 1
            path = os.path.join(base, name)
            got = load(path)
            if not got:
                try:
                    big += os.lstat(path).st_size > MAX_FILE
                except OSError:
                    pass
                continue
            text, out, more = got[1][0], [], False
            line, counted = 1, 0
            for a, b, repl in find(rx, o, text):
                if len(out) >= PER_FILE or total >= TOTAL:
                    more = True
                    break
                line += text.count("\n", counted, a)
                counted = a
                ls = text.rfind("\n", 0, a) + 1
                le = text.find("\n", b)
                le = len(text) if le < 0 else le
                out.append([line, a - ls + 1, text[max(ls, a - 60):a], text[a:min(b, a + 300)], text[b:min(le, b + 140)],
                            None if repl is None else repl[:300]])
                total += 1
                if len(out) % 50 == 0 and time.monotonic() > end:
                    why = "time"
                    more = True
                    break
            if out:
                emit({"path": path, "rel": rel, "stat": got[0], "matches": out, "more": more})
            if total >= TOTAL:
                why = "matches"
            if why:
                break
        if why:
            break
    emit({"done": True, "files": files, "total": total, "partial": why, "big": big})


def plan(o, emit):
    """Where exactly to change each file: {"path", "stat", "edits": [[start, end, text]]}."""
    rx = compile_query(o)
    for path, want in o["files"]:
        got = load(path)
        if not got:
            emit({"path": path, "stat": None, "edits": []})
            continue
        want, edits = set(want), []
        last = max(want) if want else -1
        for i, (a, b, repl) in enumerate(find(rx, o, got[1][0])):
            if i > last:
                break
            if i in want:
                edits.append([a, b, repl])
        emit({"path": path, "stat": got[0], "edits": edits})
    emit({"done": True})


if __name__ == "__main__":
    def send(x):
        sys.stdout.write(json.dumps(x) + "\n")
        sys.stdout.flush()
    job = json.loads(sys.stdin.read())
    (plan if job.get("files") else scan)(job, send)
