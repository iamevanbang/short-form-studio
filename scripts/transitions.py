"""Transitions between clips, from the gl-transitions collection (MIT, third_party/gl-transitions, unmodified).

A transition sits on a join: where one clip of the edit ends and the next begins. It's centered there, on top of the picture:
nothing in the video moves, so the voice, captions and everything else stay exactly where they are. While it plays, the first
clip carries on a little past its cut and the next one starts a little before its own (silently, with footage from the take;
where the take has none, the nearest frame is held).

The page draws them with WebGL: live from small pictures of both clips, and for a render at full size, handed over as a clip
the way Render Lab clips are (scripts/renders.py). Where WebGL doesn't work, a render gets a plain crossfade instead.

A fade to a color plays entirely on the first clip and ends at the cut; a fade from one starts at the cut. Those two are ours.

In the edit file:  "transitions": {"12": {"t": "WhipPan", "dur": 0.5}}
  "12" = the first word after the join (it stays on that join when words beside it are cut), dur = seconds"""
import hashlib
import json
import math
import os
import re
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import renders
import cut
import live_fx

HOME = Path(__file__).resolve().parent.parent / "third_party" / "gl-transitions"
VERSION = 1             # change it when the same transition would be drawn differently
MIN_SEC, MAX_SEC = 0.2, 2.0

# our own two, in the collection's format
OURS = {
    "FadeOut": "// Author: Short Form Studio\n// License: MIT\nuniform vec3 color; // = vec3(0.0)\nvec4 transition(vec2 uv) { return mix(getFromColor(uv), vec4(color, 1.0), progress); }\n",
    "FadeIn": "// Author: Short Form Studio\n// License: MIT\nuniform vec3 color; // = vec3(0.0)\nvec4 transition(vec2 uv) { return mix(vec4(color, 1.0), getToColor(uv), progress); }\n",
}
SIDE = {"FadeOut": "before", "FadeIn": "after"}     # these play on one side of the join; the rest are centered on it

# id, the collection's file, our label, usual length in seconds, settings that differ from the file's own
GROUPS = [
    ("Smooth", "Calm changes: a new thought, a pause, time passing.", [
        ("Crossfade", "Fade", "Cross dissolve", .5, {}),
        ("ToBlack", "FadeOut", "Fade to black", .5, {}),
        ("FromBlack", "FadeIn", "Fade from black", .5, {}),
        ("ToWhite", "FadeOut", "Fade to white", .5, {"color": [1, 1, 1]}),
        ("FromWhite", "FadeIn", "Fade from white", .5, {"color": [1, 1, 1]}),
        ("DipBlack", "FadeColor", "Dip to black", .7, {}),
        ("DipWhite", "FadeColor", "Dip to white", .6, {"color": [1, 1, 1, 1]}),
        ("Flash", "FlashFade", "Flash", .4, {"color": [1, 1, 1]}),
        ("Blur", "DefocusBlur", "Blur", .6, {}),
        ("Dreamy", "DreamyZoom", "Dreamy zoom", .8, {}),
    ]),
    ("Move", "Energy: jump to the next point.", [
        ("WhipPan", "WhipPan", "Whip pan", .4, {}),
        ("WhipTilt", "WhipTilt", "Whip tilt", .4, {}),
        ("WhipSpin", "WhipSpin", "Whip spin", .6, {}),
        ("ZoomBlur", "CrossZoom", "Zoom blur", .5, {}),
        ("ZoomIn", "SimpleZoom", "Zoom in", .5, {}),
        ("PushLeft", "Directional", "Push left", .5, {"direction": [1, 0]}),
        ("PushUp", "Directional", "Push up", .5, {"direction": [0, -1]}),
        ("Stretch", "StretchSlide", "Stretch slide", .6, {}),
        ("Swirl", "Swirl", "Swirl", .7, {}),
    ]),
    ("Wipe", "One clip uncovers the next.", [
        ("Wipe", "DirectionalWipe", "Wipe", .6, {"direction": [1, 0]}),
        ("Circle", "CircleOpen", "Circle", .6, {}),
        ("Clock", "ClockWipe", "Clock", .7, {}),
        ("Slices", "WindowSlices", "Slices", .6, {}),
        ("Slash", "SlashSplit", "Slash", .6, {}),
        ("PaperTear", "PaperTear", "Paper tear", .8, {}),
        ("Brush", "BrushWipe", "Brush", .8, {}),
        ("Ink", "InkBleed", "Ink", .9, {}),
    ]),
    ("Glitch & light", "Screens, tape and film.", [
        ("Glitch", "GlitchMemories", "Glitch", .4, {}),
        ("GlitchWarp", "GlitchDisplace", "Glitch warp", .6, {}),
        ("Vhs", "VhsTracking", "VHS tracking", .7, {}),
        ("Static", "TvStatic", "TV static", .4, {}),
        ("Pixels", "Pixelize", "Pixels", .6, {}),
        ("FilmBurn", "FilmBurn", "Film burn", .9, {}),
        ("LightWipe", "LightWipe", "Light wipe", .7, {}),
        ("LightStreaks", "LightStreaks", "Light streaks", .7, {}),
    ]),
]
ALL = {i[0]: i for _, _, items in GROUPS for i in items}


def _head(src, what):
    m = re.search(rf"(?im)^\W*{what}\s*:\s*(.+)$", src)
    return m.group(1).strip() if m else ""


@lru_cache(maxsize=1)
def catalog():
    """For the page: the list, and each transition's code with the collection's own header left in."""
    code = {f: OURS.get(f) or (HOME / "transitions" / f"{f}.glsl").read_text(encoding="utf-8") for f in {i[1] for i in ALL.values()}}
    return {"code": code, "min": MIN_SEC, "max": MAX_SEC, "groups": [
        {"name": n, "hint": h, "items": [{"id": i, "file": f, "label": lab, "dur": d, "params": p, "side": SIDE.get(f, "both"), "author": _head(code[f], "authors?")} for i, f, lab, d, p in items]}
        for n, h, items in GROUPS]}


# ================= where they go =================
def joins(segs):
    """[(index of the clip after the join, last word before it, first word after it)]"""
    out, last = [], None
    for j, sg in enumerate(segs):
        if sg.get("words"):
            if j and last is not None:
                out.append((j, last, sg["words"][0]))
            last = sg["words"][-1]
    return out


def on_join(edit, before, after):
    """The transition on this join, if any. Same rule as trOn() in the page."""
    best = None
    for k, v in (edit.get("transitions") or {}).items():
        if str(k).isdigit() and before < int(k) <= after and isinstance(v, dict) and v.get("t") in ALL and (best is None or int(k) > best[0]):
            best = (int(k), v)
    return best and best[1]


def _sha(x):
    return hashlib.sha1(json.dumps(x, sort_keys=True).encode()).hexdigest()[:24]


def feed(words_data, edit, segs, j, sec, fps, size, info=None, side="both"):
    """The footage for a transition into clip j: (first frame, end frame, what to read), or None when the clips are too short."""
    parts = live_fx.frames_of(segs, fps)
    (a0, a1, A), (b0, b1, B) = parts[j - 1], parts[j]
    sec, half_a, half_b = max(MIN_SEC, min(MAX_SEC, sec)), (a1 - a0) / 2, (b1 - b0) / 2     # never past the middle of a clip: its other end may have one too
    if side == "both":
        before = after = int(min(sec * fps / 2, half_a, half_b))
    else:
        before, after = (int(min(sec * fps, half_a)), 0) if side == "before" else (0, int(min(sec * fps, half_b)))
    if before + after < 4:
        return None
    src = words_data["video"]
    st = os.stat(src)
    piece = lambda s, k: [round(s["start"], 3), k, s["zoom"], bool(s.get("gap")), *([s["color"]] if s.get("color") else [])]
    f = {"src": str(src), "file": [st.st_mtime_ns, st.st_size], "end": words_data["duration"], "info": info or cut.probe(src), "edit": {k: edit.get(k) for k in ("cropX", "cropY", "fill", "frame")},
         "w": size[0], "h": size[1], "fps": fps, "n": before + after, "from": piece(A, a1 - a0 - before), "to": piece(B, -before)}
    return b0 - before, b0 + after, {**f, "key": _sha([VERSION, f])}


def items(words_data, edit, segs, fps, size, flat=False):
    """Every transition that shows, in the shape of scripts/renders.py items, so renders and live effects treat them the same."""
    if not edit.get("transitions"):
        return []
    out, info = [], None
    for j, before, after in joins(segs):
        v = on_join(edit, before, after)
        if not v:
            continue
        ident, file, label, usual, params = ALL[v["t"]]
        try:
            sec = float(v.get("dur") or usual)
            info = info or cut.probe(words_data["video"])
            got = feed(words_data, edit, segs, j, sec if math.isfinite(sec) else usual, fps, size, info, SIDE.get(file, "both"))
        except (OSError, ValueError, TypeError):
            continue
        if not got:
            continue
        f0, f1, fd = got
        entry = {"template": "transition", "mode": "cutaway", "t": ident, "file": file, "params": params}
        out.append({"n": -1, "id": f"join-{after}", "title": f"{label} transition", "word": after, "f0": f0, "f1": f1, "a": f0 / fps, "b": f1 / fps, "emph": 0, "frames": f1 - f0, "fps": fps,
                    "w": size[0], "h": size[1], "flat": flat, "browser": not flat, "entry": entry, "ctx": {}, "feed": fd, "key": _sha([VERSION, renders.ENGINE, entry, flat, fd["key"]])})
    return out


# ================= the two clips' pictures =================
def _frames(fd, side):
    """The frames of one clip around the join, framed like the edit, as BGR arrays, one at a time."""
    import numpy as np
    start, k, zoom, gap, *tint = fd[side]
    fps, w, h, n = fd["fps"], fd["w"], fd["h"], fd["n"]
    edit = {**cut.DEFAULT_EDIT, **{a: b for a, b in fd["edit"].items() if b is not None}}
    at = start + k / fps
    early = max(0, math.ceil(-at * fps - 1e-6))         # before the take begins: hold its first frame
    at = max(0.0, at - (1e-4 if k else 0))
    img = None
    for back in (0, 1 / fps, .3, 1):                    # past its end: hold its last one
        ss = max(0.0, min(at, fd["end"] - 1 / fps) - back)
        chain = cut.picture(edit, fd["info"], zoom, w, h, f"[0:v]setpts=PTS-STARTPTS,fps={fps},tpad=start={early}:start_mode=clone:stop={n}:stop_mode=clone,trim=end_frame={n},{cut.BLACK if gap else ''}", "y", *tint) + f";[y]{cut.as_players_do(fd['info'])}[o]"
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{ss:.6f}", "-i", fd["src"], "-filter_complex", chain, "-map", "[o]", "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **live_fx.FLAGS)
        try:
            for _ in range(n):
                buf = p.stdout.read(w * h * 3)
                if len(buf) < w * h * 3:
                    break
                img = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
                yield img
                n -= 1
        finally:
            p.stdout.close()
            p.kill()
            p.wait()
        if img is not None:
            break
    if img is None:
        raise RuntimeError("There's no picture at this cut.")
    for _ in range(n):
        yield img


def _jpegs(fd, side, quality):
    import cv2
    how = [cv2.IMWRITE_JPEG_QUALITY, quality] + ([cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444] if quality > 92 else [])
    return [cv2.imencode(".jpg", im, how)[1].tobytes() for im in _frames(fd, side)]


_busy = threading.Semaphore(2)


def pictures(fd, final=False):
    """All frames of the first clip, then all of the second, packed for the page. The small ones are kept."""
    f = live_fx.folder() / f"{fd['key']}.fx"
    if not final and f.is_file():
        os.utime(f)
        return f.read_bytes()
    with _busy, ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda side: _jpegs(fd, side, 97 if final else 88), ("from", "to"))
    data = live_fx.pack(a + b)
    if not final:
        tmp = f.with_suffix(f".{threading.get_ident()}.part")
        tmp.write_bytes(data)
        tmp.replace(f)
    return data


def draw_flat(item):
    """No WebGL on this computer: a crossfade (or the fade to or from a color), drawn here."""
    import cv2
    import numpy as np
    job = renders.Job(item)
    try:
        n = item["frames"]
        for i, (a, b) in enumerate(zip(_frames(item["feed"], "from"), _frames(item["feed"], "to"))):
            p = (i + .5) / n
            side = SIDE.get(item["entry"]["file"])
            if side:
                flat = np.full_like(a, round(255 * item["entry"]["params"].get("color", [0])[0]))      # black or white
                a, b = (a, flat) if side == "before" else (flat, b)
            job.push_bgr(cv2.addWeighted(a, 1 - p, b, p, 0).tobytes())
        return job.finish()
    except BaseException:
        job.cancel()
        raise
