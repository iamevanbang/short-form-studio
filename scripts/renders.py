"""What's on the lanes above the main video: clips from 🧪 Render Lab (scripts/lab.py), and photos and videos people add themselves
(scripts/media.py: "media" and "fill" instead of "clip").

One entry in edit["visuals"] says which clip, where, how big and how loud:
  {id, v, clip, title, at, secs, skip, box {x, y, scale}, volume, enabled}
"at" is a moment of the original take (seconds), so a render stays with the footage under it when something earlier is
cut. "secs" is how long it shows and "skip" how far into the clip it starts (trimming and slicing change those two). The
voice and the main video carry on underneath; the clip's own sounds are mixed in.

The page draws the frames (editor/lab): for a render of the video it hands them over at full size, they're kept as one file
per clip in cuts/broll, and cut.render() lays them over the picture. The same files hold drawn transitions."""
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import threading
import time

import color
import contentskills
import graphics
import lab
import media
import settings

VERSION = 2          # of the stored entry (1 was the built-in animation templates, never released)
DRAWING = 1          # raise it when editor/lab or Three.js change what they draw: old clips are redrawn
ENGINE = 1           # the same for transitions (scripts/transitions.py)
MAX_ENTRIES = 60
MIN_SEC = 0.1
KEEP_DAYS, KEEP_BYTES = 30, 8 * 1024 ** 3
NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}
FIELDS = {"id", "v", "clip", "title", "at", "secs", "skip", "box", "volume", "enabled", "media", "fill", "color"}


class RenderError(ValueError):
    """Something wrong with a render on the timeline, in words a person can act on."""


# ================= checks =================
def _num(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise RenderError(f"{what} must be a number")
    return round(max(lo, min(hi, float(v))), 4)


def check(raw):
    """A clean copy of one entry, or RenderError."""
    if not isinstance(raw, dict) or set(raw) - FIELDS or raw.get("v", VERSION) != VERSION:
        raise RenderError("This render was made by another version of the studio.")
    own = raw.get("media") is not None          # a photo or video someone added, not a render
    clip = media.load(raw["media"]) if own else lab.load(raw.get("clip"))
    if own and not clip:
        raise RenderError(f"The photo or video “{str(raw.get('title') or 'Untitled')[:60]}” isn't on this computer. Remove it from the timeline, or add it again.")
    if not clip:
        raise RenderError(f"The render “{str(raw.get('title') or 'Untitled')[:60]}” isn't on this computer. Remove it from the timeline, or make it again in Render Lab.")
    box = raw.get("box") or {}
    if not isinstance(box, dict) or not isinstance(raw.get("enabled", True), bool):
        raise RenderError("This render's settings aren't right.")
    full = float(clip["seconds"])
    skip = _num(raw.get("skip", 0), 0, full - MIN_SEC, "The start")
    i = raw.get("id")
    tint = color.clean(raw.get("color"))
    return {"id": i if isinstance(i, str) and re.fullmatch(r"b[0-9a-f]{8}", i) else None, "v": VERSION, **({"media": clip["id"], "fill": raw.get("fill") is True} if own else {"clip": clip["id"]}),
            "title": str(raw.get("title") or clip["title"])[:60], "at": _num(raw.get("at", 0), 0, 1e6, "The position"),
            "secs": _num(raw.get("secs", full), MIN_SEC, full - skip, "The length"), "skip": skip,
            "box": {"x": _num(box.get("x", .5), -.5, 1.5, "x"), "y": _num(box.get("y", .5), -.5, 1.5, "y"), "scale": _num(box.get("scale", 1), .05 if own else .1, 6 if own else 2, "The size")},
            "volume": _num(raw.get("volume", 0 if own else 1), 0, 1 if own else 2, "The volume"), "enabled": raw.get("enabled", True), **({"color": dict(zip(color.KEYS, tint))} if tint else {})}


def accept(new, old):
    """Check the renders a save brings, and give new ones an id. Changes `new`; raises RenderError. Ones that didn't change
    are left exactly as they are, so an odd old entry never blocks other edits."""
    items = new.get("visuals")
    if items is None:
        new["visuals"] = []
        return
    if not isinstance(items, list) or len(items) > MAX_ENTRIES:
        raise RenderError(f"A video can have at most {MAX_ENTRIES} renders on it.")
    same, taken = old.get("visuals") or [], set()
    for k, raw in enumerate(items):
        v = raw if raw in same else check(raw)
        i = v.get("id") if isinstance(v, dict) else None
        if isinstance(v, dict) and (i in taken or (i is None and raw not in same)):
            v = {**v, "id": "b" + secrets.token_hex(4)}
        taken.add(v.get("id") if isinstance(v, dict) else None)
        items[k] = v


# ================= when it plays =================
def items(edit, segs, fps, size, strict=False):
    """Every render that shows, for one output (size and frame rate), bottom one first. strict: stop when a clip is missing
    (an export must never leave one out silently)."""
    tl, out = graphics.Timeline(segs), []
    total = int(math.floor(tl.total * fps + .5))
    for n, raw in enumerate(edit.get("visuals") or []):
        try:
            v = check(raw)
        except RenderError:
            if strict and isinstance(raw, dict) and raw.get("v") == VERSION and raw.get("enabled", True):
                raise
            continue
        if not v["enabled"]:
            continue
        clip, a = media.load(v["media"]) if "media" in v else lab.load(v["clip"]), tl.out(v["at"])
        frames, skip = max(1, round(clip["seconds"] * fps)), int(math.floor(v["skip"] * fps + .5))
        f0 = int(math.floor(a * fps + .5))
        f1 = min(total, f0 + min(max(1, int(math.floor(v["secs"] * fps + .5))), frames - skip))
        if f1 <= f0:
            continue
        if "media" in v:
            it = {"file": clip["file"], "kind": clip["kind"], "rect": media.place(clip, v["box"], v["fill"], *size)}
            out.append({"n": n, "id": v["id"], "title": v["title"], "a": f0 / fps, "b": f1 / fps, "f0": f0, "f1": f1, "skip": skip, "frames": frames, "fps": fps, "w": size[0], "h": size[1],
                        "browser": False, "entry": {"template": "media", "mode": "overlay"}, "media": it, "volume": 0, "sound": v["volume"] if clip["audio"] else 0, "color": color.clean(v.get("color")),
                        "key": hashlib.sha1(json.dumps([DRAWING, it, list(size), fps], sort_keys=True).encode()).hexdigest()[:24]})
            continue
        whole = v["box"] == {"x": .5, "y": .5, "scale": 1}
        entry = {"template": "render", "clip": v["clip"], "mode": "cutaway" if whole and not clip["clear"] else "overlay", "box": v["box"]}
        key = hashlib.sha1(json.dumps([DRAWING, entry, lab.mark(clip), list(size), fps, frames], sort_keys=True).encode()).hexdigest()[:24]
        out.append({"n": n, "id": v["id"], "title": v["title"], "a": f0 / fps, "b": f1 / fps, "f0": f0, "f1": f1, "skip": skip, "frames": frames, "fps": fps,
                    "w": size[0], "h": size[1], "browser": True, "entry": entry, "volume": v["volume"], "color": color.clean(v.get("color")), "key": key})
    return out


def cues(todo):
    """The sounds of the renders in `todo` (from items), in seconds of the finished video."""
    out = []
    for i in todo:
        if i["entry"]["template"] != "render" or i["volume"] <= 0:
            continue
        for s in lab.load(i["entry"]["clip"])["sounds"]:
            at = i["a"] + s["at"] - i["skip"] / i["fps"]
            if i["a"] - 1e-3 <= at < i["b"]:
                gain = contentskills.SFX_GAIN.get(s["name"], -14) + s["gain"] + 20 * math.log10(i["volume"])
                out.append({"name": s["name"], "at": round(max(0, at), 3), "gain": round(gain, 1), "vis": i["n"], "level": round(i["volume"] * 10 ** (s["gain"] / 20), 3),
                            "dur": contentskills.sound_length(s["name"])})
    return out


# ================= clips =================
def folder():
    d = settings.data_dir() / "cuts" / "broll"
    d.mkdir(parents=True, exist_ok=True)
    return d


def asset(item):
    f = folder() / f"{item['key']}.mkv"
    return f if f.is_file() else None


class Missing(RuntimeError):
    def __init__(self, items):
        self.items = items
        names = ", ".join(f"“{i['title']}”" for i in items[:3]) + (f" and {len(items) - 3} more" if len(items) > 3 else "")
        super().__init__(f"{names} isn't drawn yet for this video size. Open this project in Short Form Studio and "
                         "Export there: it draws what's missing first.")


def ready(todo):
    """[(item, file)]; raises Missing for the ones the studio's page has to draw first."""
    lost = [i for i in todo if i["browser"] and not asset(i)]
    if lost:
        raise Missing(lost)
    out = []
    for i in todo:
        if i.get("media"):
            out.append((i, media.folder() / i["media"]["file"]))
            continue
        f = asset(i)
        if not f:      # only a transition can get here: its plain version is drawn without the page
            import transitions
            f = transitions.draw_flat(i)
        os.utime(f)
        out.append((i, f))
    return out


JOBS, _jobs_lock = {}, threading.Lock()
IDLE_SEC, MAX_JOBS, MAX_BODY = 90, 2, 40 * 1024 * 1024


class Job:
    """One clip being drawn: frames come in order and go straight to FFmpeg; nothing is kept in memory. The clip only gets
    its real name once every frame is in, so a half-drawn one is never used."""

    def __init__(self, item):
        need = item["frames"] * item["w"] * item["h"] * 1.5 + 300 * 1024 ** 2
        free = shutil.disk_usage(folder()).free
        if free < need:
            raise RenderError(f"Not enough disk space to draw “{item['title']}”: it needs about {need / 1024 ** 3:.1f} GB free and there's {free / 1024 ** 3:.1f} GB. "
                             "Free some space, or clear drawn clips in ⚙ Settings.")
        self.item, self.token, self.next, self.last, self.used, self.state = item, secrets.token_hex(16), 0, -1, time.time(), "open"
        self.size = item["w"] * item["h"] * 4
        self.tmp = folder() / f"{item['key']}.{self.token[:8]}.part.mkv"
        self.lock, self.proc = threading.Lock(), None

    def _start(self, fmt):
        i = self.item
        self.proc = subprocess.Popen(
            ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", fmt, "-s", f"{i['w']}x{i['h']}", "-r", str(i["fps"]), "-i", "pipe:0",
             "-c:v", "ffv1", "-level", "3", "-slices", "12", "-pix_fmt", "bgra" if i["entry"]["mode"] == "overlay" else "bgr0", str(self.tmp)],
            stdin=subprocess.PIPE, stderr=subprocess.PIPE, **NO_WINDOW)

    def push_bgr(self, frame):
        if not self.proc:
            self._start("bgr24")
        self.proc.stdin.write(frame)
        self.next += 1

    def push(self, first, data):
        """RGBA frames from the page, starting at frame `first`."""
        with self.lock:
            if self.state != "open":
                raise RenderError("That drawing job has ended.")
            n = len(data) // self.size
            if not n or len(data) != n * self.size:
                raise RenderError("Those frames aren't the right size.")
            if first + n == self.next and first == self.last:
                return self.next            # the page sent it twice because the answer got lost
            if first != self.next:
                raise RenderError(f"Frames arrived out of order: expected {self.next}, got {first}.")
            if self.next + n > self.item["frames"]:
                raise RenderError("Too many frames.")
            if not self.proc:
                self._start("rgba")
            try:
                self.proc.stdin.write(data)
            except OSError:
                raise RenderError("Couldn't save the render (is the disk full?). " + self.proc.stderr.read().decode(errors="replace")[-200:])
            self.last = first
            self.next += n
            self.used = time.time()
            return self.next

    def finish(self):
        with self.lock:
            if self.state != "open":
                raise RenderError("That drawing job has ended.")
            if self.next != self.item["frames"]:
                raise RenderError(f"Only {self.next} of {self.item['frames']} frames arrived.")
            err = self.proc.communicate()[1]
            if self.proc.returncode or not self.tmp.is_file():
                self.state = "failed"
                self.tmp.unlink(missing_ok=True)
                raise RenderError("Couldn't save the render: " + err.decode(errors="replace")[-300:])
            f = folder() / f"{self.item['key']}.mkv"
            self.tmp.replace(f)
            self.state = "done"
            return f

    def cancel(self):
        with self.lock:
            if self.state != "open":
                return
            self.state = "cancelled"
            if self.proc:
                self.proc.kill()
                self.proc.wait()
                for s in (self.proc.stdin, self.proc.stderr):
                    try:
                        s.close()
                    except OSError:
                        pass
            self.tmp.unlink(missing_ok=True)


def start_job(item):
    sweep()
    with _jobs_lock:
        if len([j for j in JOBS.values() if j.state == "open"]) >= MAX_JOBS:
            raise RenderError("Renders are already being drawn, maybe in another tab. Wait for that to finish, then try again.")
        job = Job(item)
        JOBS[job.token] = job
    t = threading.Timer(IDLE_SEC + 5, sweep)
    t.daemon = True
    t.start()
    return job


def job(token):
    j = JOBS.get(token)
    if not j or j.state != "open":
        raise RenderError("That drawing job has ended. Start again.")
    return j


def sweep():
    """End jobs whose page went away, and forget finished ones."""
    waiting = False
    for tok, j in list(JOBS.items()):
        if j.state == "open" and time.time() - j.used > IDLE_SEC:
            j.cancel()
        if j.state != "open":
            JOBS.pop(tok, None)
        else:
            waiting = True
    if waiting:
        t = threading.Timer(IDLE_SEC, sweep)
        t.daemon = True
        t.start()


def _clips():
    return [f for f in folder().iterdir() if f.suffix == ".mkv" and re.fullmatch(r"[0-9a-f]{24}(\.[0-9a-f]{8}\.part)?", f.stem)]


def cache_size():
    fs = [f.stat().st_size for f in _clips()]
    return {"clips": len(fs), "bytes": sum(fs)}


def tidy(everything=False):
    """Remove clips not used for a month, leftovers, and the oldest ones over the size limit. They're drawn again when needed."""
    busy, total, gone = {j.tmp for j in JOBS.values()}, 0, 0
    for f in sorted(_clips(), key=lambda f: f.stat().st_mtime, reverse=True):
        st = f.stat()
        age = time.time() - st.st_mtime
        total += st.st_size
        if f not in busy and (everything or age > KEEP_DAYS * 86400 or (total > KEEP_BYTES and age > 3600) or (".part" in f.name and age > 3600)):
            try:
                f.unlink()
                gone += 1
            except OSError:
                pass        # in use by a render right now
    return gone
