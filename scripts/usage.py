"""How much of the person's own Claude or ChatGPT plan is used: the little dial at the top of the studio.

It asks the tool that's already on this PC (Claude Code's /usage, Codex's account/rateLimits/read). Neither one asks a model
anything, so looking costs none of the plan. The studio sees percentages and reset times only, never the login, and keeps
them in memory. How the tools say it can change with their updates: anything not understood is "error", never a guess."""
import datetime
import json
import os
import re
import subprocess
import tempfile
import threading
import time

import assistants

KEEP = 60               # seconds an answer is reused, so several tabs don't each ask
KEEP_FORCED = 5         # the same for Refresh and right after an AI request
TIMEOUT = 45
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

_cache = {}             # kind -> answer
_locks = {"claude": threading.Lock(), "codex": threading.Lock()}
_costly = set()         # a Claude Code that took /usage for a question to the model: not asked again until the studio restarts


class NoPlan(Exception):
    """Nothing to show: not signed in, or signed in with an API key instead of a plan."""


class Unreadable(Exception):
    """There may be a plan, but its usage couldn't be read."""


def read(kind, force=False):
    """{"state": "ok" | "none" | "error", "kind", "checked", "windows": [{"id", "label", "used", "resets", "resetsText"}]}"""
    if kind not in _locks:
        return {"state": "none", "kind": kind, "windows": [], "checked": time.time()}
    with _locks[kind]:
        old = _cache.get(kind)
        if old and time.time() - old["checked"] < (KEEP_FORCED if force else KEEP):
            return old
        try:
            exe = assistants.find(kind)
            if not exe or not (assistants.signed_in(kind) or assistants.check_sign_in(kind)[0]):
                raise NoPlan
            state, windows = "ok", (_claude if kind == "claude" else _codex)(exe)
        except NoPlan:
            state, windows = "none", []
        except (Unreadable, OSError, ValueError, TypeError, AttributeError, KeyError, subprocess.SubprocessError):
            state, windows = "error", []
        _cache[kind] = {"state": state, "kind": kind, "windows": windows, "checked": time.time()}
        return _cache[kind]


def _window(id, label, used, resets=None, text=""):
    return {"id": id, "label": label, "used": max(0, min(100, round(float(used)))), "resets": resets, "resetsText": text}


# ---------------- Claude Code ----------------

def _claude(exe):
    if "claude" in _costly:
        raise Unreadable
    cmd = [exe, "-p", "/usage", "--output-format", "json", "--no-session-persistence", "--strict-mcp-config", "--max-turns", "1"]
    with tempfile.TemporaryDirectory(prefix="sfs-use-") as tmp:
        p = subprocess.Popen(cmd, cwd=tmp, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             env=assistants._env("claude"), creationflags=NO_WINDOW)
        try:
            out, _ = p.communicate(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            assistants._kill(p)
            p.communicate()
            raise Unreadable
    reply = json.loads(out.decode("utf-8", errors="replace"))
    if reply.get("num_turns") or reply.get("total_cost_usd"):
        _costly.add("claude")
        raise Unreadable
    return parse_claude(str(reply.get("result") or ""))


def parse_claude(text, now=None):
    """Lines like: Current week (all models): 51% used · day 7 of 7 · resets Dec 24, 4am (America/Los_Angeles)"""
    out = []
    for m in re.finditer(r"^\s*Current (session|week)(?: \(([^)\n]{1,40})\))?:\s*(\d{1,3}(?:\.\d+)?)% used\b(.*)$", text, re.M | re.I):
        week, which = m[1].lower() == "week", (m[2] or "").strip()
        every = not which or which.lower() == "all models"
        r = re.search(r"\bresets (?:at |on )?([^(\n]{2,40})", m[4], re.I)
        said = r[1].strip(" ·.,") if r else ""
        out.append(_window("week" if week and every else "model" if week else "5h",
                           ("Weekly limit" if every else f"Weekly limit, {which}") if week else "5-hour limit",
                           m[3], _when(said, now), said))
    if any(w["id"] != "model" for w in out):
        return out
    if re.search(r"subscription|current (session|week)", text, re.I) and not re.search(r"not logged in|/login", text, re.I):
        raise Unreadable
    raise NoPlan


def _when(said, now=None):
    """'Dec 24, 7:50am' or '7:50am' on this PC's clock, as a timestamp; None when it's written some other way."""
    m = re.fullmatch(r"(?:([a-z]{3})[a-z]* (\d{1,2})(?:,| at)? )?(\d{1,2})(?::(\d\d))? ?([ap])m", said.strip(), re.I)
    if not m or not 1 <= int(m[3]) <= 12 or (m[1] and m[1].lower() not in MONTHS):
        return None
    now = now or datetime.datetime.now()
    try:
        t = now.replace(hour=int(m[3]) % 12 + (12 if m[5].lower() == "p" else 0), minute=int(m[4] or 0), second=0, microsecond=0)
        if m[1]:
            t = t.replace(month=MONTHS.index(m[1].lower()) + 1, day=int(m[2]))
            if t < now - datetime.timedelta(days=180):       # said in December about January
                t = t.replace(year=t.year + 1)
        elif t < now:
            t += datetime.timedelta(days=1)
        return int(t.timestamp())
    except ValueError:
        return None


# ---------------- Codex ----------------

def _codex(exe):
    p = subprocess.Popen([exe, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         creationflags=NO_WINDOW)
    late = threading.Timer(TIMEOUT, assistants._kill, [p])
    late.start()
    try:
        def say(m):
            p.stdin.write((json.dumps(m) + "\n").encode())
            p.stdin.flush()
        say({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "short-form-studio", "version": "1"}}})
        for line in p.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if m.get("id") == 1:
                if "error" in m:
                    raise Unreadable
                say({"method": "initialized"})
                say({"id": 2, "method": "account/rateLimits/read"})
            elif m.get("id") == 2:
                return parse_codex(m)
        raise Unreadable
    finally:
        late.cancel()
        if p.poll() is None:
            assistants._kill(p)
        for pipe in (p.stdin, p.stdout):
            try:
                pipe.close()
            except OSError:
                pass
        p.wait(10)


def parse_codex(m):
    if "error" in m:      # an API key has no plan limits, and Codex says it needs a ChatGPT sign-in for them
        if re.search(r"auth|api key|log ?in|sign ?in", str(m["error"].get("message")), re.I):
            raise NoPlan
        raise Unreadable
    limits, out = m["result"]["rateLimits"], []
    for w in (limits.get("primary"), limits.get("secondary")):
        if not w or w.get("usedPercent") is None:
            continue
        mins = w.get("windowDurationMins") or 0
        id, label = (("5h", "5-hour limit") if mins == 300 else ("week", "Weekly limit") if mins == 10080 else
                     ("other", f"{round(mins / 1440)}-day limit" if mins >= 1440 else f"{round(mins / 60)}-hour limit" if mins >= 60 else "Plan limit"))
        out.append(_window(id, label, w["usedPercent"], w.get("resetsAt")))
    if not out:
        raise NoPlan
    return out
