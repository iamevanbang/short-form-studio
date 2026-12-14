"""The AI assistant on this PC that the studio asks for editing plans: Claude Code or Codex (ChatGPT).

The studio never installs either one and never needs an API key: it runs the command-line tool the person already
has, signed in with their own account. The assistant gets one prompt (the transcript and the studio's editing
options, built by server.ai_request) and no access to files or commands: it can only answer with a plan, which the
studio checks and shows before anything is applied.

Chosen in ⚙ Settings ("aiAssistant"): "auto" (Claude Code if found, else Codex, else copy & paste), "claude",
"codex" or "paste" (copy the request into any AI chat by hand)."""
import os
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
    return next((str(p) for p in spots if p.is_file()), None)


def status(choice):
    """What Settings and the Ask AI panel show: what's installed and which one is in use."""
    found = {k: find(k) for k in ("claude", "codex")}
    choice = choice if choice in CHOICES else "auto"
    if choice == "auto":
        active = "claude" if found["claude"] else "codex" if found["codex"] else "paste"
    else:
        active = choice
    ready = active == "paste" or bool(found.get(active))
    return {"choice": choice, "active": active, "ready": ready, "name": NAMES[active],
            "found": {k: bool(v) for k, v in found.items()}}


def _command(kind, exe, work, out_file, images):
    if kind == "codex":
        cmd = [exe, "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral", "--color", "never",
               "-C", str(work), "-o", str(out_file)]
        for img in images:
            cmd += ["-i", str(img)]
        return cmd + ["-"]
    # Claude Code: print mode, no tools that could touch files, the web or commands. It only answers.
    return [exe, "-p", "--output-format", "text", "--max-turns", "3", "--disallowedTools",
            "Bash Edit Write MultiEdit NotebookEdit WebFetch WebSearch Task Read Glob Grep"]


def ask(project, kind, prompt, images=()):
    """Run the assistant once with the prompt on stdin. Returns its reply text. Raises RuntimeError with a
    plain-language reason if it isn't installed, isn't signed in, times out or fails."""
    exe = find(kind)
    if not exe:
        raise RuntimeError(f"{NAMES[kind]} isn't installed on this PC (or isn't on PATH). Pick another assistant in ⚙ Settings.")
    with _lock:
        if project in _running:
            raise RuntimeError("The AI is already working on this video. Wait for it, or cancel it.")
    with tempfile.TemporaryDirectory(prefix="sfs-ai-") as tmp:   # an empty folder: nothing of yours to read
        work, out_file = Path(tmp), Path(tmp) / "reply.txt"
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        p = subprocess.Popen(_command(kind, exe, work, out_file, images), cwd=work, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags)
        with _lock:
            _running[project] = p
        try:
            out, err = p.communicate(prompt.encode("utf-8"), timeout=TIMEOUT)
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
        reply = reply or out.decode("utf-8", errors="replace")
        if p.returncode != 0 and not reply.strip():
            why = (err.decode("utf-8", errors="replace") or out.decode("utf-8", errors="replace")).strip()
            low = why.lower()
            if any(k in low for k in ("login", "log in", "logged in", "auth", "api key", "401")):
                why = (f"{NAMES[kind]} isn't signed in. Open a terminal, run `{kind}` once and sign in with your "
                       f"account, then try again.\n\n{why[-300:]}")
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
