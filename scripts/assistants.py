"""The AI assistant on this PC that the studio asks for editing plans: Claude Code or Codex (ChatGPT).

The studio never installs either one and never needs an API key: it runs the command-line tool the person already
has, signed in with their own account. The assistant gets one prompt (the transcript and the studio's editing
options, built by server.ai_request) and no access to files or commands: it can only answer with a plan, which the
studio checks and shows before anything is applied.

Chosen in ⚙ Settings ("aiAssistant"): "auto" (Claude Code if found, else Codex, else copy & paste), "claude",
"codex" or "paste" (copy the request into any AI chat by hand)."""
import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

NAMES = {"claude": "Claude Code", "codex": "Codex (ChatGPT)", "paste": "Any AI chat (copy & paste)"}
CHOICES = ("auto", "claude", "codex", "paste")
TIMEOUT = 300           # seconds: a long video and a busy service can take a couple of minutes
_running = {}           # project name -> Popen, so Cancel can stop it
_lock = threading.Lock()


def find(kind):
    """Full path of the tool, or None. Looks on PATH and where its installers usually put it."""
    exe = shutil.which(kind)
    if exe:
        return exe
    home, appdata = Path.home(), Path(os.environ.get("APPDATA", ""))
    spots = {"claude": [home / ".local" / "bin" / "claude.exe", appdata / "npm" / "claude.cmd",
                        home / ".claude" / "local" / "claude.exe"],
             "codex": [appdata / "npm" / "codex.cmd", home / ".local" / "bin" / "codex.exe"]}[kind]
    hit = next((str(p) for p in spots if p.is_file()), None)
    if hit or kind != "claude":
        return hit
    # The Claude desktop app's own copy of Claude Code (its folder changes with each app update: take the newest)
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    bundled = sorted(local.glob("Claude-Data/claude_*/claude-code/*/*/claude.exe"), key=lambda p: p.stat().st_mtime)
    return str(bundled[-1]) if bundled else None


def _env(kind):
    """The environment for the tool. When the studio was started from inside a Claude Code session, that
    session's variables (its proxy, session ids) must not leak into a separate run."""
    if kind != "claude":
        return None
    return {k: v for k, v in os.environ.items()
            if not (k.startswith("CLAUDE_CODE") or k in ("CLAUDECODE", "ANTHROPIC_BASE_URL", "CLAUDE_PID"))}


class SignInNeeded(RuntimeError):
    """The tool is installed but not signed in: the page offers a Sign in button."""


def check_sign_in(kind):
    """Ask the tool itself (claude auth status / codex login status). Returns (signed in?, short detail)."""
    exe = find(kind)
    if not exe:
        return False, "not installed"
    cmd = [exe, "auth", "status"] if kind == "claude" else [exe, "login", "status"]
    try:
        p = subprocess.run(cmd, capture_output=True, env=_env(kind), timeout=60,
                           creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    text = (p.stdout + p.stderr).decode("utf-8", errors="replace").strip()
    if kind == "claude":
        try:
            info = json.loads(p.stdout)
            return bool(info.get("loggedIn")), info.get("authMethod") or ""
        except ValueError:
            pass
    return p.returncode == 0 and "not logged in" not in text.lower(), text[-200:]


_sign_ins = {}   # kind -> {"proc", "url", "output"}: a sign-in running in the background


def open_sign_in(kind, visible=False):
    """Start the tool's own sign-in (claude auth login / codex login) with no window: it opens the person's
    browser, and the login lands in the tool's own files. The studio never sees or stores the password or token.
    The sign-in link it prints is kept, so the page can offer it if the browser didn't open.
    visible=True opens it in a console window instead (fallback if the hidden one can't finish)."""
    exe = find(kind)
    if not exe:
        raise RuntimeError(f"{NAMES[kind]} isn't installed on this PC.")
    args = ["auth", "login"] if kind == "claude" else ["login"]
    old = _sign_ins.pop(kind, None)
    if old and old["proc"].poll() is None:
        _kill(old["proc"])
    if visible and os.name == "nt":
        p = subprocess.Popen([exe] + args, env=_env(kind), creationflags=subprocess.CREATE_NEW_CONSOLE)
        _sign_ins[kind] = {"proc": p, "url": "", "output": ""}
        return
    p = subprocess.Popen([exe] + args, env=_env(kind), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    job = _sign_ins[kind] = {"proc": p, "url": "", "output": ""}

    def read():
        for raw in iter(p.stdout.readline, b""):
            line = raw.decode("utf-8", errors="replace")
            job["output"] = (job["output"] + line)[-2000:]
            m = re.search(r"https://\S+", line)
            if m and not job["url"]:
                job["url"] = m.group(0).rstrip(".,)")
    threading.Thread(target=read, daemon=True).start()
    threading.Timer(600, lambda: p.poll() is None and _kill(p)).start()   # give up after 10 minutes


def sign_in_progress(kind):
    """For the page: the sign-in link (if the tool printed one) and whether the background sign-in has ended."""
    job = _sign_ins.get(kind)
    if not job:
        return {"running": False, "url": ""}
    return {"running": job["proc"].poll() is None, "url": job["url"]}


def signed_in(kind):
    """Best guess, without running anything: the sign-in file each tool keeps after you log in on this PC.
    (The Claude desktop app signs its own copy in only while the app runs it, so that copy alone doesn't count.)
    check_sign_in asks the tool itself."""
    home = Path.home()
    if kind == "claude":
        return (home / ".claude" / ".credentials.json").is_file() or bool(os.environ.get("ANTHROPIC_API_KEY"))
    codex_home = Path(os.environ.get("CODEX_HOME") or home / ".codex")
    return (codex_home / "auth.json").is_file() or bool(os.environ.get("OPENAI_API_KEY"))


def status(choice):
    """What Settings and the Ask AI panel show: what's installed, signed in, and which one is in use."""
    found = {k: bool(find(k)) for k in ("claude", "codex")}
    signed = {k: found[k] and signed_in(k) for k in found}
    choice = choice if choice in CHOICES else "auto"
    auto = next((k for k in ("claude", "codex") if signed[k]), None) or \
        next((k for k in ("claude", "codex") if found[k]), "paste")   # signed in first, then installed, then paste
    active = auto if choice == "auto" else choice
    ready = active == "paste" or found.get(active, False)
    return {"choice": choice, "active": active, "auto": auto, "ready": ready, "name": NAMES[active], "found": found,
            "signedIn": signed}


def _command(kind, exe, work, out_file, images, quick=False):
    if kind == "codex":
        cmd = [exe, "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral", "--color", "never",
               "-C", str(work), "-o", str(out_file)]
        for img in images:
            cmd += ["-i", str(img)]
        return cmd + ["-"]
    # Claude Code: print mode, no tools that could touch files, the web or commands. It only answers.
    # Pictures come with the question itself, so it needs no way to open files for them either.
    how = ["--input-format", "stream-json", "--output-format", "stream-json", "--verbose"] if images else ["--output-format", "text"]
    return [exe, "-p", *(["--model", "sonnet"] if quick else []), *how, "--max-turns", "3", "--disallowedTools",
            "Bash Edit Write MultiEdit NotebookEdit WebFetch WebSearch Task Read Glob Grep"]


def _question(kind, prompt, images):
    """What goes in on stdin: the prompt, or for Claude Code with pictures one message holding both."""
    if kind == "codex" or not images:
        return prompt.encode("utf-8")
    pics = [{"type": "image", "source": {"type": "base64", "media_type": f"image/{Path(f).suffix[1:].lower().replace('jpg', 'jpeg')}",
                                         "data": base64.b64encode(Path(f).read_bytes()).decode()}} for f in images]
    return (json.dumps({"type": "user", "message": {"role": "user", "content": [*pics, {"type": "text", "text": prompt}]}}) + "\n").encode("utf-8")


def _answer(out, kind, images):
    """The reply from what the tool printed."""
    if kind == "codex" or not images:
        return out
    for line in reversed(out.splitlines()):
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if isinstance(m, dict) and m.get("type") == "result":
            return str(m.get("result") or "")
    return ""


def ask(project, kind, prompt, images=(), quick=False):
    """Run the assistant once with the prompt on stdin. Returns its reply text. Raises RuntimeError with a
    plain-language reason if it isn't installed, isn't signed in, times out or fails. quick: Claude's lighter, faster model
    (Codex has no such switch here and ignores it)."""
    exe = find(kind)
    if not exe:
        raise RuntimeError(f"{NAMES[kind]} isn't installed on this PC (or isn't on PATH). Pick another assistant in ⚙ Settings.")
    with _lock:
        if project in _running:
            raise RuntimeError("The AI is already working on this video. Wait for it, or cancel it.")
    with tempfile.TemporaryDirectory(prefix="sfs-ai-") as tmp:   # an empty folder: nothing of yours to read
        work, out_file = Path(tmp), Path(tmp) / "reply.txt"
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        p = subprocess.Popen(_command(kind, exe, work, out_file, images, quick), cwd=work, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags, env=_env(kind))
        with _lock:
            _running[project] = p
        try:
            out, err = p.communicate(_question(kind, prompt, images), timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            _kill(p)
            p.communicate()
            raise RuntimeError(f"{NAMES[kind]} took longer than {TIMEOUT // 60} minutes. Try a smaller request.")
        finally:
            with _lock:
                _running.pop(project, None)
        if getattr(p, "cancelled", False):
            raise RuntimeError("Cancelled.")
        reply = out_file.read_text(encoding="utf-8", errors="replace") if out_file.exists() else ""
        reply = reply or _answer(out.decode("utf-8", errors="replace"), kind, images)
        low = reply.lower()
        if kind == "claude" and low.startswith("api error"):     # it stopped part way and says so where the answer goes
            if any(k in low for k in ("usage", "credit", "limit")):
                raise RuntimeError("Your Claude plan's usage has run out for now, so it stopped before finishing. Try again when it resets.")
            raise RuntimeError(f"{NAMES[kind]} stopped before finishing. {reply.strip()[:300]}")
        if p.returncode != 0 and (not reply.strip() or "not logged in" in low or "/login" in low):
            why = (err.decode("utf-8", errors="replace") + out.decode("utf-8", errors="replace")).strip() or reply
            low = why.lower()
            if any(k in low for k in ("login", "log in", "logged in", "auth", "api key", "401")):
                raise SignInNeeded(f"{NAMES[kind]} isn't signed in on this PC yet. Click Sign in, finish in the "
                                   f"window that opens, then ask again.")
            raise RuntimeError(why[-600:] or f"{NAMES[kind]} stopped without an answer.")
        return reply


def cancel(project):
    with _lock:
        p = _running.get(project)
    if not p:
        return False
    p.cancelled = True
    _kill(p)
    return True


def _kill(p):
    """Stop the tool and anything it started (npm installs run it through cmd.exe and node)."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        p.kill()
