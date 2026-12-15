"""Updates: is a newer Short Form Studio on GitHub, and getting it.

Only the app is updated (code, fonts, docs, third_party, the welcome video). Your videos, projects, styles and
settings are never touched: they aren't part of the app's files (git keeps them out with .gitignore).

Two kinds of install:
- a git clone: compares commits; updating is `git pull --ff-only` (refused when app files were changed here, or on
  another branch than main, so nothing local is ever overwritten).
- a downloaded zip (no .git): compares each app file with GitHub's copy by its git blob hash; updating downloads the
  zip and copies over only the app files that differ.
The only outside address used is github.com (api.github.com and codeload.github.com). Nothing about you is sent."""
import hashlib
import io
import json
import shutil
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
REPO = "iamevanbang/short-form-studio"
BRANCH = "main"
API = f"https://api.github.com/repos/{REPO}"
UA = {"User-Agent": "ShortFormStudio-updater", "Accept": "application/vnd.github+json"}
NO_WINDOW = 0x08000000
_cache = {"at": 0.0, "result": None}


def _get(url, timeout=15):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def _git(*args, timeout=60):
    import os
    r = subprocess.run(["git", "-C", str(APP), *args], capture_output=True, text=True, timeout=timeout,
                       creationflags=NO_WINDOW if os.name == "nt" else 0)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def is_git():
    return (APP / ".git").exists() and shutil.which("git") is not None


def blob_sha(path):
    """Git's id for a file's content (text with line endings as stored in the repo: LF; binary files as they are)."""
    data = path.read_bytes()
    if b"\0" not in data[:8000]:   # text: git stores it with LF
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def remote():
    """The newest commit on GitHub: {sha, date, message}."""
    c = json.loads(_get(f"{API}/commits/{BRANCH}"))
    return {"sha": c["sha"], "date": c["commit"]["committer"]["date"],
            "message": c["commit"]["message"].split("\n")[0][:140]}


def _changed_files(sha):
    """App files that differ from GitHub's at this commit (zip installs)."""
    tree = json.loads(_get(f"{API}/git/trees/{sha}?recursive=1"))
    out = []
    for t in tree.get("tree", []):
        if t["type"] != "blob":
            continue
        f = APP / t["path"]
        if not f.exists() or blob_sha(f) != t["sha"]:
            out.append(t["path"])
    return out


def _news(local_sha, sha):
    """What's new: the commit titles between the two (newest first), at most 12."""
    try:
        c = json.loads(_get(f"{API}/compare/{local_sha}...{sha}"))
        return [x["commit"]["message"].split("\n")[0][:140] for x in reversed(c.get("commits", []))][:12]
    except Exception:
        return []


def check(force=False):
    """{available, kind, current, latest, news, canUpdate, why}. Cached for an hour (GitHub allows 60 checks
    an hour without an account)."""
    if not force and _cache["result"] and time.time() - _cache["at"] < 3600:
        return _cache["result"]
    try:
        latest = remote()
    except Exception as e:
        return {"available": False, "error": f"Couldn't reach GitHub ({str(e)[:120]}). Try again later."}
    res = {"latest": latest, "available": False, "canUpdate": True, "why": "", "news": []}
    if is_git():
        res["kind"] = "git"
        _, head, _ = _git("rev-parse", "HEAD")
        _, branch, _ = _git("rev-parse", "--abbrev-ref", "HEAD")
        res["current"] = head[:7]
        if head != latest["sha"]:
            known = _git("cat-file", "-e", latest["sha"] + "^{commit}")[0] == 0
            ahead = known and _git("merge-base", "--is-ancestor", latest["sha"], "HEAD")[0] == 0
            res["available"] = not ahead
        if res["available"]:
            res["news"] = _news(head, latest["sha"])
            _, dirty, _ = _git("status", "--porcelain", "--untracked-files=no")
            if branch != BRANCH:
                res.update(canUpdate=False, why=f"This copy is on the '{branch}' branch, not {BRANCH}. Switch back to {BRANCH} to update.")
            elif dirty:
                res.update(canUpdate=False, why="Some of the studio's own files were changed on this computer. "
                           "Ask your AI assistant to update it (it can keep your changes), or undo them first.")
    else:
        res["kind"] = "zip"
        res["current"] = (APP / ".sfs-version").read_text(encoding="utf-8").strip()[:7] if (APP / ".sfs-version").exists() else "unknown"
        try:
            files = _changed_files(latest["sha"])
        except Exception as e:
            return {"available": False, "error": f"Couldn't compare with GitHub ({str(e)[:120]})."}
        res["available"] = bool(files)
        res["files"] = len(files)
        res["news"] = [latest["message"]] if files else []
    _cache.update(at=time.time(), result=res)
    return res


def apply():
    """Update the app to GitHub's newest version. Returns {ok, message, needsSetup}."""
    before = (APP / "requirements.txt").read_bytes() if (APP / "requirements.txt").exists() else b""
    st = check(force=True)
    if st.get("error"):
        return {"ok": False, "message": st["error"]}
    if not st["available"]:
        return {"ok": True, "message": "You already have the newest version.", "updated": False}
    if not st["canUpdate"]:
        return {"ok": False, "message": st["why"]}
    if st["kind"] == "git":
        code, out, err = _git("pull", "--ff-only", "origin", BRANCH, timeout=600)
        if code != 0:
            return {"ok": False, "message": "The update didn't go through: " + (err or out)[-400:]}
    else:
        sha = st["latest"]["sha"]
        files = set(_changed_files(sha))
        data = _get(f"https://codeload.github.com/{REPO}/zip/{sha}", timeout=600)
        with zipfile.ZipFile(io.BytesIO(data)) as z, tempfile.TemporaryDirectory() as tmp:
            for info in z.infolist():
                rel = info.filename.split("/", 1)[1] if "/" in info.filename else ""
                if not rel or info.is_dir() or rel not in files:
                    continue
                dst = (APP / rel).resolve()
                if APP.resolve() not in dst.parents:   # never write outside the app folder
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                part = Path(tmp) / "part"
                part.write_bytes(z.read(info))
                shutil.move(str(part), dst)
        (APP / ".sfs-version").write_text(sha + "\n", encoding="utf-8")
    _cache["result"] = None
    after = (APP / "requirements.txt").read_bytes() if (APP / "requirements.txt").exists() else b""
    return {"ok": True, "updated": True, "needsSetup": after != before,
            "message": "Updated to the newest version."}
