"""Updates: is a newer Short Form Studio released, getting it, and going back.

Only published GitHub releases are offered (tag v<VERSION>), never unfinished work on main. Only the app's own files
change. Your videos, projects, styles and settings are never touched.

How an update goes, so a bad one can't leave you without a studio:
1. The new version is put in a temporary folder and started there once, on a spare port with empty test data.
   If it doesn't start, nothing on your copy has changed.
2. The files about to change are backed up in .sfs-backup/. Files you had edited yourself are also kept, for good,
   in .sfs-backup/your-changes/<version>/.
3. The files are swapped (a git clone fast-forwards to the release instead).
4. A copy of THIS updater (the old version's) restarts the studio and watches it. If it doesn't come up, the old
   files go back and the old version starts again. editor/launch.ps1 finishes the job if the PC went off halfway.

.sfs-backup/state.json "state": applying -> pending (swapped, not yet seen running) -> ok, or "back" (old version
restored). The only outside address used is GitHub, and nothing about you is sent. Standard library only: the copy in
.sfs-backup runs by itself.

  python scripts/updater.py --rollback     go back by hand (close the studio first)"""
import hashlib
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
REPO = "iamevanbang/short-form-studio"
BRANCH = "main"
API = f"https://api.github.com/repos/{REPO}"
ZIP = f"https://codeload.github.com/{REPO}/zip/refs/tags/"
GIT_URL = f"https://github.com/{REPO}.git"
_test = os.environ.get("SFS_UPDATE_TEST", "")   # tests only: a pretend GitHub on this PC
if re.fullmatch(r"http://127\.0\.0\.1:\d+", _test):
    API, ZIP, GIT_URL = f"{_test}/api", f"{_test}/zip/", os.environ.get("SFS_UPDATE_TEST_GIT", "")
UA = {"User-Agent": "ShortFormStudio-updater", "Accept": "application/vnd.github+json"}
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
# never written by an update, whatever a release contains (older installs keep their videos in the app folder)
YOURS = ("takes", "edits", "cuts", "review", "final", "reference", "archive", ".git", ".sfs-backup", "studio-settings.json",
         "taste.md")
_cache = {"at": 0.0, "result": None}
_lock = threading.Lock()


class UpdateError(Exception):
    """Something to tell the person; their copy is unchanged (or was put back)."""


# ---------------- small helpers ----------------
def _get(url, timeout=15):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def _git(*args, timeout=60, app=None):
    r = subprocess.run(["git", "-C", str(app or APP), *args], capture_output=True, text=True, timeout=timeout,
                       encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, creationflags=NO_WINDOW,
                       env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def is_git():
    return (APP / ".git").exists()


def version(app=None):
    f = (app or APP) / "VERSION"
    return f.read_text(encoding="utf-8").strip() if f.exists() else "0.0.0"


def _num(v):
    """"v1.10.2" -> (1, 10, 2); None if it isn't a version."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", (v or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def blob_sha(path):
    """Git's id for a file's content (text with line endings as stored in the repo: LF; binary files as they are)."""
    data = path.read_bytes()
    if b"\0" not in data[:8000]:   # text: git stores it with LF
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _backup(app=None):
    return (app or APP) / ".sfs-backup"


def state(app=None):
    try:
        return json.loads((_backup(app) / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(st, app=None):
    f = _backup(app) / "state.json"
    f.parent.mkdir(exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1), encoding="utf-8")
    os.replace(tmp, f)


def _put(src, dst):
    """Copy a file into place in one step: it's either the old one or the new one, never half."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".sfs-new")
    for i in range(6):   # OneDrive or antivirus may hold a file for a moment
        try:
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)
            return
        except PermissionError:
            if i == 5:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.5)


def _allowed(rel):
    p = Path(rel)
    return not p.is_absolute() and ".." not in p.parts and ":" not in rel and p.parts[0].lower() not in YOURS


# ---------------- is there a newer release? ----------------
def latest_release():
    """The newest published release (GitHub leaves out drafts and pre-releases), or None before the first one."""
    try:
        r = json.loads(_get(f"{API}/releases/latest"))
    except urllib.error.HTTPError as e:
        e.close()
        if e.code == 404:
            return None
        raise
    if not _num(r.get("tag_name")):
        return None
    url = r.get("html_url") or ""
    notes = [re.sub(r"^\s*(#+|[-*])\s*", "", x).replace("**", "").strip() for x in (r.get("body") or "").splitlines()]
    return {"tag": r["tag_name"], "version": r["tag_name"].lstrip("v"), "date": r.get("published_at"),
            "notes": [x[:300] for x in notes if x][:20],
            "url": url if url.startswith(f"https://github.com/{REPO}/") else ""}


def _tree(ref):
    """{path: git blob id} of every app file at a tag."""
    t = json.loads(_get(f"{API}/git/trees/{ref}?recursive=1"))
    return {x["path"]: x["sha"] for x in t.get("tree", []) if x["type"] == "blob"}


def _edited(new):
    """App files you changed yourself that an update to `new` ({path: blob id}) would replace. None = can't tell."""
    try:
        old = _tree("v" + version())
    except Exception:
        return None
    out = []
    for rel, sha in new.items():
        f = APP / rel
        if _allowed(rel) and f.exists():
            mine = blob_sha(f)
            if mine != sha and mine != old.get(rel):
                out.append(rel)
    return out


def check(force=False):
    """{available, current, latest, news, canUpdate, why, edited, back, last}. GitHub is asked at most once an hour
    (it allows 60 checks an hour without an account)."""
    if not force and _cache["result"] and time.time() - _cache["at"] < 3600:
        return {**_cache["result"], **_past()}
    res = {"available": False, "canUpdate": True, "why": "", "news": [], "edited": [], "current": version(),
           "kind": "git" if is_git() else "zip"}
    try:
        rel = latest_release()
        res["latest"] = rel
        if rel and _num(rel["version"]) > (_num(version()) or (0, 0, 0)):
            res.update(available=True, news=rel["notes"])
            if is_git():
                res["why"] = _git_problem()
                res["canUpdate"] = not res["why"]
            else:
                res["edited"] = _edited(_tree(rel["tag"])) or []
    except Exception as e:
        return {**res, "available": False, "error": f"Couldn't reach GitHub ({str(e)[:120]}). Try again later.", **_past()}
    _cache.update(at=time.time(), result=res)
    return {**res, **_past()}


def _past():
    """What the last update left: a version to go back to, and whether it failed (then it isn't offered by itself)."""
    st = state()
    return {"back": st.get("from") if st.get("state") in ("ok", "pending") and st.get("to") == version() else None,
            "skip": st.get("to") if st.get("state") == "back" else None,
            "last": {k: st.get(k) for k in ("state", "from", "to", "reason")} if st else None}


def _git_problem():
    """Why this git clone can't be updated by itself, or ""."""
    if not shutil.which("git"):
        return "This copy was installed with git, but git isn't on this PC anymore."
    _, branch, _ = _git("rev-parse", "--abbrev-ref", "HEAD")
    if branch != BRANCH:
        return f"This copy is on the '{branch}' branch, not {BRANCH}. Switch back to {BRANCH} to update."
    code, dirty, err = _git("status", "--porcelain", "--untracked-files=no")
    if code != 0:
        return "git couldn't read this copy: " + err[-200:]
    if dirty:
        return ("Some of the studio's own files were changed on this computer. Ask your AI assistant to update it "
                "(it can keep your changes), or undo them first.")
    return ""


# ---------------- getting it ----------------
def _unzip(data, dest):
    """GitHub's zip has one top folder; its contents go in dest. Returns the file paths."""
    files = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            rel = info.filename.split("/", 1)[1] if "/" in info.filename else ""
            if not rel or info.is_dir() or not _allowed(rel):
                continue
            f = dest / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(z.read(info))
            files.append(rel)
    return files


def _missing_packages(staged):
    """Packages the new version needs that aren't on this PC (by name; the trial start catches the rest)."""
    from importlib import metadata
    f, out = staged / "requirements.txt", []
    for line in f.read_text(encoding="utf-8").splitlines() if f.exists() else []:
        line = line.split("#")[0].strip()
        m = re.match(r"[A-Za-z0-9._-]+", line)
        if m:
            try:
                metadata.version(m.group())
            except metadata.PackageNotFoundError:
                out.append(line)
    return out


def _exe():
    """Python without a console window, if there is one."""
    pyw = Path(sys.executable).with_name("pythonw.exe")
    return str(pyw) if pyw.exists() else sys.executable


def _start(app, port, log, env=None):
    with open(log, "w", encoding="utf-8") as out:
        return subprocess.Popen([_exe(), str(app / "editor" / "server.py")], cwd=app, stdin=subprocess.DEVNULL,
                                stdout=out, stderr=subprocess.STDOUT, creationflags=NO_WINDOW, close_fds=True,
                                env={**os.environ, "SFS_PORT": str(port), **(env or {})})


def _answers(port, want):
    """True when the studio on this port is version `want`, and its page and project list load."""
    base = f"http://127.0.0.1:{port}"
    try:
        if json.loads(_get(f"{base}/api/health", 5)).get("version") != want:
            return False
        return b"</html>" in _get(f"{base}/", 5)[-200:] and isinstance(json.loads(_get(f"{base}/api/projects", 20)), list)
    except Exception:
        return False


def _comes_up(proc, port, want, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        if _answers(port, want):
            return True
        if proc.poll() is not None:   # quit: maybe another copy already has the port (a double click on the shortcut)
            time.sleep(2)
            return _answers(port, want)
        time.sleep(0.5)
    return False


def _tail(log):
    try:
        lines = [x for x in Path(log).read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
        return lines[-1][:300] if lines else "it didn't answer"
    except OSError:
        return "it didn't answer"


def _try_out(staged, want, tmp):
    """Start the new version once, on a spare port, with an empty projects folder. Raises if it doesn't work."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    (tmp / "data").mkdir()
    (tmp / "exports").mkdir()
    (tmp / "settings.json").write_text(json.dumps({"dataDir": str(tmp / "data"), "exportDir": str(tmp / "exports")}),
                                       encoding="utf-8")
    log = tmp / "trial.log"
    proc = _start(staged, port, log, {"SFS_SETTINGS": str(tmp / "settings.json"), "PYTHONDONTWRITEBYTECODE": "1"})
    try:
        if not _comes_up(proc, port, want):
            raise UpdateError(f"Version {want} didn't start when tried out on this PC ({_tail(log)}). "
                              "Nothing was changed: your studio is as it was.")
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait(10)


def apply():
    """Get the newest release. {ok, updated, message}. After updated, call restart(): it finishes the job."""
    if not _lock.acquire(blocking=False):
        return {"ok": False, "message": "An update is already running."}
    try:
        if state().get("state") == "pending" and time.time() - (_backup() / "state.json").stat().st_mtime < 180:
            return {"ok": False, "message": "The last update is still finishing. Try again in a minute."}
        st = check(force=True)
        if st.get("error"):
            return {"ok": False, "message": st["error"]}
        if not st["available"]:
            return {"ok": True, "updated": False, "message": "You already have the newest version."}
        if not st["canUpdate"]:
            return {"ok": False, "message": st["why"]}
        with tempfile.TemporaryDirectory(prefix="sfs-update-", ignore_cleanup_errors=True) as tmp:
            _install(st["latest"], Path(tmp))
        _cache["result"] = None
        return {"ok": True, "updated": True, "version": st["latest"]["version"],
                "message": f"Updated to {st['latest']['version']}."}
    except UpdateError as e:
        return {"ok": False, "message": str(e)}
    finally:
        _lock.release()


def _install(rel, tmp):
    git, want, sha, old_sha = is_git(), rel["version"], None, None
    if git:
        code, _, err = _git("fetch", "--no-tags", GIT_URL, f"refs/tags/{rel['tag']}", timeout=600)
        if code != 0:
            raise UpdateError("Couldn't download the update: " + err[-300:])
        sha, old_sha = _git("rev-parse", "FETCH_HEAD^{commit}")[1], _git("rev-parse", "HEAD")[1]
        if _git("merge-base", "--is-ancestor", "HEAD", sha)[0] != 0:
            raise UpdateError("This copy has its own commits that aren't in the release. Ask your AI assistant to "
                              "merge the update.")
        code, _, err = _git("archive", "--format=zip", "--prefix=app/", "-o", str(tmp / "new.zip"), sha, timeout=300)
        if code != 0:
            raise UpdateError("Couldn't unpack the update: " + err[-300:])
        data = (tmp / "new.zip").read_bytes()
    else:
        data = _get(ZIP + rel["tag"], timeout=600)
    staged = tmp / "app"
    files = _unzip(data, staged)
    if version(staged) != want or not (staged / "editor" / "server.py").exists():
        raise UpdateError("The download doesn't look like that version of the studio. Nothing was changed.")
    need = _missing_packages(staged)
    if need:
        raise UpdateError("This version needs new Python packages first: " + ", ".join(need) + ". Ask your AI assistant "
                          "to install them, then update. Nothing was changed.")
    _try_out(staged, want, tmp)

    # from here on your copy changes: back up first
    new = {f: blob_sha(staged / f) for f in files}
    diff = {f: s for f, s in new.items() if not (APP / f).exists() or blob_sha(APP / f) != s}
    added = [f for f in diff if not (APP / f).exists()]
    back, before = _backup(), version()
    if (back / "files").exists():
        shutil.rmtree(back / "files")
    (back / "files").mkdir(parents=True)
    shutil.copyfile(__file__, back / "guard.py")
    if not git:
        edited = _edited(new)
        for f in diff:
            if f in added:
                continue
            _put(APP / f, back / "files" / f)
            # can't tell which ones you edited: keep every small one
            if f in edited if edited is not None else (APP / f).stat().st_size < 1_000_000:
                _put(APP / f, back / "your-changes" / before / f)
    st = {"state": "applying", "kind": "git" if git else "zip", "from": before, "to": want, "files": diff,
          "added": added, "oldSha": old_sha, "newSha": sha}
    _save_state(st)
    try:
        if git:
            code, out, err = _git("merge", "--ff-only", sha, timeout=300)
            if code != 0:
                raise RuntimeError((err or out)[-300:])
        else:
            for f in diff:
                _put(staged / f, APP / f)
    except Exception as e:
        rollback(reason=str(e)[:300])
        raise UpdateError(f"The update didn't go through, so everything was put back ({str(e)[:200]}).")
    _save_state({**st, "state": "pending"})


# ---------------- going back ----------------
def rollback(app=None, reason=""):
    """Put the version from before the last update back."""
    app = app or APP
    st, back = state(app), _backup(app)
    if st.get("state") not in ("applying", "pending", "ok"):
        raise UpdateError("There's no earlier version to go back to.")
    if st["kind"] == "git":
        _, head, _ = _git("rev-parse", "HEAD", app=app)
        if head != st["oldSha"]:
            if head != st["newSha"]:
                raise UpdateError("This copy has changed since the update. Ask your AI assistant to go back.")
            code, _, err = _git("reset", "--keep", st["oldSha"], timeout=300, app=app)   # --keep: never drops your edits
            if code != 0:
                raise UpdateError("Couldn't go back: " + err[-300:])
    else:
        for f, new_sha in st["files"].items():
            cur, old = app / f, back / "files" / f
            # a file edited since the update: keep that copy too
            if st["state"] == "ok" and cur.exists() and blob_sha(cur) != new_sha:
                _put(cur, back / "your-changes" / st["to"] / f)
            if old.exists():
                _put(old, cur)
            elif f in st["added"]:
                cur.unlink(missing_ok=True)
    _save_state({**st, "state": "back", "reason": reason}, app)
    _cache["result"] = None


def guard(app, port):
    """Start the studio and watch it. Runs from .sfs-backup/guard.py, so a broken new version can't break it."""
    for _ in range(60):   # the server that started us has to let go of the port first
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                break
        time.sleep(0.5)
    st, log = state(app), _backup(app) / "server.log"
    if st.get("state") == "applying":   # the PC went off halfway
        rollback(app, "it was interrupted")
        st = state(app)
    if st.get("state") != "pending":
        _start(app, port, log)
        return
    proc = _start(app, port, log)
    if _comes_up(proc, port, st["to"]):
        _save_state({**st, "state": "ok"}, app)
        return
    reason = _tail(log)
    if proc.poll() is None:
        proc.kill()
    proc.wait(10)
    rollback(app, reason)
    _start(app, port, _backup(app) / "server-after-rollback.log")


def restart(port):
    """Start the studio again in a moment, watched by guard(). The caller then quits."""
    copy = _backup() / "guard.py"
    run = copy if copy.exists() and state().get("state") in ("pending", "applying") else Path(__file__).resolve()
    subprocess.Popen([_exe(), str(run), "--guard", str(APP), str(port)], cwd=APP, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                     creationflags=(0x00000008 | 0x00000200) if os.name == "nt" else 0)   # outlives this server


if __name__ == "__main__":
    if sys.argv[1:2] == ["--guard"]:
        guard(Path(sys.argv[2]), int(sys.argv[3]))
    elif sys.argv[1:] == ["--rollback"]:
        here = Path(__file__).resolve().parent
        app_ = here.parent   # scripts/ and .sfs-backup/ both sit in the app folder
        try:
            rollback(app_)
            print(f"Back on version {version(app_)}. Open the studio again.")
        except UpdateError as e:
            print(e)
            sys.exit(1)
    else:
        print(__doc__)
