"""Git, through the real git command. Arguments are passed as lists, never through a shell.

Pull, push and clone may ask for credentials, so the desktop runs those in a Terminal
window instead: whatever you type goes to git, never to this API or the browser's storage.
"""
import os
import re
import shutil
import subprocess

from . import config, db, fs
from .web import ApiError, route

# A cloned repository's own config must not be able to run programs just because we looked at it.
SAFE = ["-c", "core.fsmonitor=false", "-c", "core.quotepath=off", "-c", "color.ui=false", "-c", "core.pager=cat",
        "-c", "diff.external=", "-c", "log.showSignature=false",
        "-c", "submodule.recurse=false", "-c", "diff.ignoreSubmodules=dirty",
        "-c", "safe.bareRepository=explicit",
        "-c", "gc.auto=0", "-c", "maintenance.auto=false", "-c", "gc.recentObjectsHook="]
# For everything except committing, where hooks are expected to run.
NO_HOOKS = ["-c", "core.hooksPath=/dev/null"]
# Settings that name a program, and what to use instead when the repository itself sets them.
PROGRAMS = {"clean": "", "smudge": "", "process": "", "required": "false",
            "driver": "git merge-file --marker-size=%L %A %O %B",
            "ignore": "dirty"}        # never look at the changes inside a submodule: that would use the submodule's own config
SIGNERS = {"gpg.program": "gpg", "gpg.openpgp.program": "gpg", "gpg.x509.program": "gpgsm", "gpg.ssh.program": "ssh-keygen",
           "gpg.ssh.defaultkeycommand": ""}


def git(cwd, *args, ok=(0,), limit=1024 * 1024, stdin=None, extra=None, hooks=False):
    exe = shutil.which("git")
    if not exe:
        raise ApiError(501, "no_git", "Git is not installed yet. Install it from Packages, or run: apk add git")
    # No command here needs the network. A hostile partial clone could otherwise make git "fetch" with a command of its choice.
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GIT_EDITOR="true", LC_ALL="C", HOME=config.HOME,
               GIT_ALLOW_PROTOCOL="none", GIT_NO_LAZY_FETCH="1")
    if extra is None:
        safe = no_programs(cwd)
        extra = [x for k, v in safe if "=" not in k for x in ("-c", "%s=%s" % (k, v))]
        # Also through the environment, the only way to name a setting that contains "=".
        have = int(env.get("GIT_CONFIG_COUNT") or 0)
        env["GIT_CONFIG_COUNT"] = str(have + len(safe))
        for i, (k, v) in enumerate(safe, have):
            env["GIT_CONFIG_KEY_%d" % i], env["GIT_CONFIG_VALUE_%d" % i] = k, v
    try:
        p = subprocess.run([exe] + SAFE + ([] if hooks else NO_HOOKS) + list(extra) + list(args), cwd=cwd, env=env, input=stdin, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=60)
    except subprocess.TimeoutExpired:
        raise ApiError(504, "git_timeout", "Git took longer than a minute. Try this one in the Terminal.")
    if p.returncode not in ok:
        msg = redact(p.stderr.decode("utf-8", "replace").strip() or p.stdout.decode("utf-8", "replace").strip())
        raise ApiError(422, "git_failed", msg[:2000] or "Git exited with code %d." % p.returncode)
    return p.stdout[:limit].decode("utf-8", "replace")


def no_programs(cwd):
    """Replacements for the commands that a repository's own config defines (content filters, merge
    drivers, signing programs): git would run them while staging, diffing or merging. The same
    settings in your own ~/.gitconfig stay on."""
    ask = ["config", "--includes", "--name-only", "-z", "--get-regexp",
           r"^(filter\..*\.(clean|smudge|process|required)|merge\..*\.driver|gpg\..*program|gpg\..*command|submodule\..*\.ignore)$"]
    try:
        raw = git(cwd, *ask[:2], "--show-scope", *ask[2:], ok=(0, 1, 128), extra=()).split("\0")
        names = [k for scope, k in zip(raw[::2], raw[1::2]) if scope in ("local", "worktree")]
    except ApiError as e:
        if e.code != "git_failed":
            raise
        names = git(cwd, "config", "--local", *ask[1:], ok=(0, 1, 128, 129), extra=()).split("\0")     # git before 2.26
    # A submodule has a config of its own, and the main repository can ask for its files to be looked at.
    top = cwd
    while not os.path.lexists(os.path.join(top, ".git")) and os.path.dirname(top) != top:
        top = os.path.dirname(top)
    more = [os.path.join(top, ".gitmodules")] if os.path.isfile(os.path.join(top, ".gitmodules")) else []
    for base, dirs, files in os.walk(os.path.join(top, ".git", "modules")):
        if "config" in files and "HEAD" in files:
            more += [os.path.join(base, f) for f in ("config", "config.worktree") if f in files]
        dirs[:] = [d for d in dirs if d not in ("objects", "refs", "logs", "hooks", "info")]
        if len(more) > 100:
            raise ApiError(422, "git_failed", "This repository has too many submodules for this app. Use Git in the Terminal.")
    for f in more:
        names += git(cwd, "config", "-f", f, *ask[1:], ok=(0, 1), extra=()).split("\0")
    out = []
    for n in dict.fromkeys(names):
        if n.strip():
            out.append((n, SIGNERS[n.lower()] if n.lower() in SIGNERS else PROGRAMS.get(n.rsplit(".", 1)[-1].lower(), "")))
    return out


def redact(text):
    return re.sub(r"(\w+://)[^/\s@]+@", r"\1***@", text)


def repo(raw):
    path = fs.resolve(raw)
    if not os.path.isdir(path):
        raise ApiError(400, "not_dir", "That folder does not exist.")
    try:
        top = git(path, "rev-parse", "--show-toplevel").strip()
    except ApiError as e:
        if e.code == "git_failed":
            if "dubious ownership" in e.message:
                raise
            raise ApiError(404, "not_repo", "This folder is not a Git repository.")
        raise
    return fs.resolve(top)


def ref(name):
    if not isinstance(name, str) or not re.match(r"^(?!-)[\w][\w./+@-]{0,200}$", name) or ".." in name or name.endswith((".lock", "/", ".")):
        raise ApiError(400, "bad_ref", "That is not a valid branch name.")
    return name


def rel_paths(paths):
    if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p and "\0" not in p for p in paths):
        raise ApiError(400, "bad_value", "Choose at least one file.")
    return [":(literal)" + p for p in paths]


def has_head(top):
    return bool(git(top, "rev-parse", "--verify", "-q", "HEAD", ok=(0, 1, 128)).strip())


STATES = (("MERGE_HEAD", "merge"), ("rebase-merge", "rebase"), ("rebase-apply", "rebase"), ("CHERRY_PICK_HEAD", "cherry-pick"), ("REVERT_HEAD", "revert"))


def git_dir(top):
    return git(top, "rev-parse", "--absolute-git-dir", extra=()).strip()


@route("GET", "/api/git/status")
def status(req):
    top = repo(req.q("path"))
    gd = git_dir(top)
    out = {"root": top, "state": next((n for f, n in STATES if os.path.lexists(os.path.join(gd, f))), None), "branch": None, "upstream": None, "ahead": 0, "behind": 0, "staged": [], "changed": [], "conflicts": []}
    parts = git(top, "status", "--porcelain=v2", "--branch", "--untracked-files=normal", "--ignore-submodules=dirty", "-z").split("\0")
    i = 0
    while i < len(parts):
        p = parts[i]
        i += 1
        if p.startswith("# branch.head "):
            out["branch"] = p[14:]
        elif p.startswith("# branch.upstream "):
            out["upstream"] = p[18:]
        elif p.startswith("# branch.ab "):
            a, b = p[12:].split()
            out["ahead"], out["behind"] = int(a), -int(b)
        elif p[:2] in ("1 ", "2 "):
            f = p.split(" ", 8 if p[0] == "1" else 9)
            name, orig = f[-1], None
            if p[0] == "2":
                orig = parts[i]
                i += 1
            x, y = f[1][0], f[1][1]
            if x != ".":
                out["staged"].append({"path": name, "state": x, "from": orig})
            if y != ".":
                out["changed"].append({"path": name, "state": y})
        elif p.startswith("? "):
            out["changed"].append({"path": p[2:], "state": "?"})
        elif p.startswith("u "):
            out["conflicts"].append({"path": p.split(" ", 10)[-1], "state": "U", "xy": p[2:4]})
    out["empty"] = not has_head(top)
    if out["state"] == "merge":
        try:
            with open(os.path.join(gd, "MERGE_MSG"), encoding="utf-8", errors="replace") as f:
                out["message"] = "\n".join(l for l in f.read(20000).splitlines() if not l.startswith("#")).strip()
        except OSError:
            pass
    out["remote"] = redact(git(top, "remote", "-v").split("\n")[0].replace("(fetch)", "").replace("\t", "  ").strip())
    out["user"] = git(top, "config", "user.name", ok=(0, 1)).strip()
    out["email"] = git(top, "config", "user.email", ok=(0, 1)).strip()
    return out


@route("GET", "/api/git/log")
def log(req):
    top = repo(req.q("path"))
    if not has_head(top):
        return {"items": []}
    opts = ["--follow", "--no-ext-diff", "--no-textconv", "--ignore-submodules=dirty"] if req.q("file") else []
    raw = git(top, "log", "-n", "60", *opts, "--format=%H%x1f%h%x1f%an%x1f%at%x1f%s%x1f%D%x1e", *(["--", *rel_paths([req.q("file")])] if req.q("file") else []))
    items = [dict(zip(("hash", "short", "author", "at", "subject", "refs"), r.strip("\n").split("\x1f"))) for r in raw.split("\x1e") if r.strip()]
    return {"items": items}


@route("GET", "/api/git/branches")
def branches(req):
    top = repo(req.q("path"))
    raw = git(top, "for-each-ref", "--format=%(refname:short)%00%(HEAD)%00%(upstream:short)", "refs/heads")
    return {"items": [dict(zip(("name", "head", "upstream"), l.split("\0"))) for l in raw.splitlines()]}


@route("GET", "/api/git/diff")
def diff(req):
    top = repo(req.q("path"))
    opts = ["--no-ext-diff", "--no-textconv", "--ignore-submodules=dirty"]
    if req.q("commit"):
        if not re.match(r"^[0-9a-f]{7,64}$", req.q("commit")):
            raise ApiError(400, "bad_ref", "Unknown commit.")
        return {"text": git(top, "show", *opts, "--stat", "--patch", "--format=commit %H%nAuthor: %an%nDate: %ad%n%n%B", req.q("commit"),
                            *(["--", *rel_paths([req.q("file")])] if req.q("file") else []), limit=400000)}
    files = rel_paths([req.q("file")])
    if req.q("untracked"):
        full = fs.resolve(os.path.join(top, req.q("file")))
        if os.path.isdir(full):
            return {"text": "New folder: %s\n" % req.q("file")}
        return {"text": git(top, "diff", *opts, "--no-index", "--", "/dev/null", full, ok=(0, 1), limit=400000)}
    return {"text": git(top, "diff", *opts, *(["--cached"] if req.q("staged") else []), "--", *files, limit=400000)}


@route("POST", "/api/git/stage")
def stage(req):
    git(repo(req.arg("path")), "add", "-A", "--", *rel_paths(req.arg("files", list)))


@route("POST", "/api/git/unstage")
def unstage(req):
    top = repo(req.arg("path"))
    files = rel_paths(req.arg("files", list))
    if has_head(top):
        git(top, "reset", "-q", "HEAD", "--", *files)
    else:
        git(top, "rm", "-r", "-q", "--cached", "--", *files)


def need_identity(top):
    if not git(top, "config", "user.email", ok=(0, 1)).strip():
        raise ApiError(400, "no_identity", "Git needs your name and email before it can commit.")


def pushed(top):
    """Whether any remote branch we know of already contains the last commit."""
    return bool(git(top, "for-each-ref", "--count=1", "--contains", "HEAD", "refs/remotes").strip())


@route("POST", "/api/git/commit")
def commit(req):
    top = repo(req.arg("path"))
    msg = req.arg("message").strip()
    amend = req.json.get("amend") is True
    if not msg:
        raise ApiError(400, "missing", "Write a commit message first.")
    need_identity(top)
    if amend:
        if not has_head(top):
            raise ApiError(400, "no_commit", "There is no commit to change yet.")
        if any(os.path.lexists(os.path.join(git_dir(top), f)) for f, _ in STATES):
            raise ApiError(409, "busy", "Finish or abort the merge first.")
        if pushed(top):
            raise ApiError(409, "pushed", "The last commit is already on the remote. Changing it would make your history differ from everyone else's. Make a new commit instead.")
    out = git(top, "commit", *(["--amend"] if amend else []), "-F", "-", stdin=msg.encode(), hooks=True)
    db.activity("git", "%s: %s" % ("Changed the last commit" if amend else "Committed", msg.splitlines()[0][:100]), top)
    return {"text": out}


@route("GET", "/api/git/last")
def last(req):
    top = repo(req.q("path"))
    if not has_head(top):
        raise ApiError(404, "no_commit", "There is no commit to change yet.")
    return {"message": git(top, "log", "-1", "--format=%B").strip(), "pushed": pushed(top)}


@route("POST", "/api/git/identity")
def identity(req):
    top = repo(req.arg("path"))
    name, email = req.arg("name").strip(), req.arg("email").strip()
    if not name or "@" not in email or "\n" in name + email:
        raise ApiError(400, "bad_value", "Enter a name and an email address.")
    scope = "--global" if req.json.get("everywhere") else "--local"
    git(top, "config", scope, "user.name", name)
    git(top, "config", scope, "user.email", email)


@route("POST", "/api/git/branch")
def branch(req):
    top = repo(req.arg("path"))
    name = ref(req.arg("name"))
    git(top, "switch", *(["-c"] if req.json.get("create") else []), name)
    db.activity("git", "Switched to branch %s" % name, top)


@route("POST", "/api/git/init")
def init(req):
    path = fs.resolve(req.arg("path"))
    if not os.path.isdir(path) or path in config.roots():
        raise ApiError(400, "bad_path", "Choose a project folder, not your whole home folder.")
    git(path, "-c", "init.defaultBranch=main", "init", "-q")
    db.activity("git", "Created a Git repository", path)


# -- merging and conflicts ------------------------------------------------
def has_conflicts(top):
    return bool(git(top, "ls-files", "--unmerged", "-z", limit=1000))


@route("POST", "/api/git/merge")
def merge(req):
    top = repo(req.arg("path"))
    name = ref(req.arg("name"))
    need_identity(top)
    clash, out = False, ""
    try:
        out = git(top, "merge", "--no-edit", "--no-stat", "--no-gpg-sign", "--no-verify-signatures",
                  "-m", "Merge branch '%s'" % name, "refs/heads/" + name)
    except ApiError as e:
        clash = e.code == "git_failed" and has_conflicts(top)
        if not clash:
            raise
    db.activity("git", "Merged %s%s" % (name, ", with conflicts" if clash else ""), top)
    return {"conflicts": clash, "text": out[-2000:]}


@route("POST", "/api/git/abort")
def abort(req):
    top = repo(req.arg("path"))
    if not os.path.lexists(os.path.join(git_dir(top), "MERGE_HEAD")):
        raise ApiError(409, "no_merge", "No merge is in progress.")
    git(top, "merge", "--abort")


def one_file(top, name):
    """A file named by git's own relative path, as (relative, absolute). It must be inside the repository."""
    rel_paths([name])
    full = fs.target(os.path.join(top, name))
    if full != os.path.normpath(os.path.join(top, name)) or not fs.inside(full, top) or fs.inside(full, os.path.join(top, ".git")):
        raise ApiError(400, "bad_path", "That file is not in this repository.")
    return ":(literal)" + name, full


def unmerged(top, spec):
    return {l.split("\t")[0].split()[2] for l in git(top, "ls-files", "--unmerged", "-z", "--", spec).split("\0") if l}


class Inner:
    """Lets one API function call another with a body of its own."""

    def __init__(self, **body):
        self.json = body

    def arg(self, name, kind=str, default=None, required=True):
        return self.json.get(name, default)


def set_aside(full):
    """Move a file to the trash, where Files can restore it. None if there is nothing there."""
    return fs.to_trash(Inner(path=full))["id"] if os.path.lexists(full) else None


def replacing(full, action, top=None):
    """Run something that recreates a file, keeping the old one in the trash, or putting it back if that fails."""
    up = os.path.dirname(full)
    while top and up != top and fs.inside(up, top):       # a file where the folder should be is in the way, and git would delete it
        if os.path.lexists(up) and (os.path.islink(up) or not os.path.isdir(up)):
            full = up
        up = os.path.dirname(up)
    tid = set_aside(full)
    try:
        action()
    except BaseException:
        if tid and not os.path.lexists(full):
            fs.restore(Inner(id=tid))
        raise
    return {"trash": tid}


@route("POST", "/api/git/resolve")
def resolve(req):
    """Mark a conflicted file as resolved. take=ours|theirs replaces the whole file with that side first."""
    top = repo(req.arg("path"))
    spec, full = one_file(top, req.arg("file"))
    stages = unmerged(top, spec)
    if not stages:
        raise ApiError(409, "no_conflict", "That file has no conflict any more.")
    take = req.json.get("take")
    if take is None:
        if os.path.isfile(full) and req.json.get("force") is not True:
            with open(full, "rb") as f:
                if re.search(rb"^(<{7}|>{7})( |$)", f.read(fs.MAX_EDIT), re.M):
                    raise ApiError(409, "markers", "This file still has conflict markers in it.")
        git(top, "add", "-A", "--", spec)
        return {"trash": None}
    if take not in ("ours", "theirs"):
        raise ApiError(400, "bad_value", "Choose ours or theirs.")

    def go():
        if {"ours": "2", "theirs": "3"}[take] in stages:
            git(top, "checkout", "--" + take, "--", spec)
            git(top, "add", "--", spec)
        else:       # that side deleted the file
            git(top, "rm", "-q", "--cached", "--", spec)
    return replacing(full, go, top)


@route("POST", "/api/git/discard")
def discard(req):
    """Put a file back to how it was last staged or committed. The changed version goes to the trash."""
    top = repo(req.arg("path"))
    spec, full = one_file(top, req.arg("file"))
    if unmerged(top, spec):
        raise ApiError(409, "conflict", "Resolve the conflict in this file, or abort the merge.")
    if not git(top, "ls-files", "-z", "--", spec, limit=1000):
        if not os.path.lexists(full):
            raise ApiError(404, "not_found", "That file no longer exists.")
        return {"trash": set_aside(full)}
    return replacing(full, lambda: git(top, "checkout", "--", spec), top)


# -- stash ----------------------------------------------------------------
@route("GET", "/api/git/stash")
def stashes(req):
    top = repo(req.q("path"))
    raw = git(top, "stash", "list", "--format=%H%x1f%at%x1f%gs%x1e")
    return {"items": [dict(zip(("hash", "at", "subject"), r.strip("\n").split("\x1f")), index=i) for i, r in enumerate(x for x in raw.split("\x1e") if x.strip())]}


@route("POST", "/api/git/stash")
def stash(req):
    top = repo(req.arg("path"))
    what = req.arg("do")
    if what == "push":
        need_identity(top)
        msg = " ".join(str(req.json.get("message") or "").split())[:200]
        out = git(top, "stash", "push", "--include-untracked", *(["-m", msg] if msg else []))
        if "No local changes" in out:
            raise ApiError(409, "nothing", "There are no changes to stash.")
        return {"conflicts": False}
    want = req.arg("hash")          # positions shift, so the entry is found again by its commit
    at = next((s["index"] for s in stashes(type("Q", (), {"q": staticmethod(lambda n: top)}))["items"] if s["hash"] == want), None)
    if at is None:
        raise ApiError(404, "not_found", "That stash is no longer there.")
    if what == "drop":
        git(top, "stash", "drop", "-q", "stash@{%d}" % at)
        return {"conflicts": False}
    if what != "pop":
        raise ApiError(400, "bad_value", "Unknown stash action.")
    try:
        git(top, "stash", "pop", "-q", "stash@{%d}" % at)
    except ApiError as e:
        if e.code != "git_failed" or not has_conflicts(top):
            raise
        return {"conflicts": True}
    return {"conflicts": False}


@route("GET", "/api/git/blame")
def blame(req):
    """Who last changed each line. The first 3000 lines only."""
    top = repo(req.q("path"))
    _, full = one_file(top, req.q("file"))
    if not os.path.isfile(full) or os.path.getsize(full) > 1024 * 1024:
        raise ApiError(413, "too_large", "This works for text files up to 1 MB.")
    if not os.path.getsize(full):
        return {"commits": {}, "lines": [], "partial": False}
    raw = git(top, "blame", "--no-textconv", "--no-ignore-revs-file", "--porcelain", "-L", "1,+3000", "--", req.q("file"), limit=8 * 1024 * 1024)
    seen, rows, cur = {}, [], None
    for line in raw.split("\n"):
        if line.startswith("\t"):
            rows.append([cur, line[1:501]])
            continue
        m = re.match(r"^([0-9a-f]{40,64}) \d+ \d+", line)
        if m:
            cur = m.group(1)
            seen.setdefault(cur, {})
        elif cur:
            k, _, v = line.partition(" ")
            if k in ("author", "author-time", "summary"):
                seen[cur][k.replace("author-time", "at")] = v
    return {"commits": seen, "lines": rows, "partial": len(rows) >= 3000}
