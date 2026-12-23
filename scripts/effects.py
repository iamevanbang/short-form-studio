"""Video effects (glitch, flash, VHS, light leaks, lighting looks...) from ContentSkills by Blotato (MIT).

The engine is ContentSkills' library/_shared/effects_engine.py and the modules it loads (lighting.py,
overlay_fx.py, signature.py, signature_kit.py, element_fx.py), copied unmodified into
third_party/contentskills/library/_shared/. It changes one video frame at a time with OpenCV.

This file is our glue: which effects the studio offers, when each one plays (effects sit on words, like titles),
and running the frames of a render through the engine before captions and titles are drawn on top.

An effect in the edit file:  {"fx": "glitch", "word": 12, "until": 15, "amount": 0.8}
  word   = it starts as that word is said
  until  = optional: it lasts until that word ends (otherwise a moment lasts ~0.5 s, a look until the phrase ends)
  amount = strength, 0.1 .. 1
"""
import math
import subprocess
import sys
import threading
from functools import lru_cache
from pathlib import Path

import graphics
import timeline

ROOT = Path(__file__).resolve().parent.parent
ENGINE_DIR = ROOT / "third_party" / "contentskills" / "library" / "_shared"

# What the picker offers, by group. Moments hit hard and fade in and out quickly (a pulse); looks, lighting and
# camera effects ease in, hold, and ease out over their whole span. (Left out: her element effects, which need a
# cut-out of the speaker, and her signature "moments" built around her own text and footage.)
GROUPS = [
    ("Moments", "A quick hit on a word: punch up a beat, a reveal or a cut.", "pulse", [
        "flash", "glitch", "rgb_split", "chromatic", "zoom_blur", "whip", "shutter", "camera_shake", "pixelate",
        "pixel_stretch", "iris", "ripple", "glass", "prism", "film_burn", "light_leak", "pop_flash"]),
    ("Looks", "A look held over a stretch of the video.", "hold", [
        "vhs", "crt", "scanlines", "grain", "vignette", "bloom", "halation", "cool_grade", "sunset_grade", "duotone",
        "halftone", "halftone_print", "comic_ink", "cel_shade", "night_vision", "thermal", "hologram", "neon_edges",
        "neon_bloom", "edge_hud", "cyber_poster", "chroma_bars", "letterbox", "focus", "sun_bloom", "vhs_vacation",
        "parallax"]),
    ("Lighting", "Relight the shot.", "hold", [
        "light_spotlight", "light_rim", "light_flashlight", "light_golden_hour", "light_neon", "light_projector",
        "light_under_light", "light_low_key", "light_silhouette", "cop_lights", "lines_of_light"]),
    ("Camera", "Make the camera feel handheld or filmic.", "hold", [
        "handheld_drift", "rolling_jello", "camcorder_hud", "bokeh_drift", "anamorphic_streak"]),
]
KIND = {fx: kind for _, _, kind, names in GROUPS for fx in names}
NAMES = {"rgb_split": "RGB split", "crt": "CRT", "vhs": "VHS", "vhs_vacation": "VHS vacation", "edge_hud": "Edge HUD",
         "camcorder_hud": "Camcorder HUD", "light_under_light": "Under light", "light_low_key": "Low key",
         "cop_lights": "Police lights", "pop_flash": "Pop flash", "cel_shade": "Cel shade"}
MOMENT_SEC = 0.5   # how long a moment lasts when it has no "until"
EASE_SEC = 0.2     # looks ease in and out over this long


def label(fx):
    return NAMES.get(fx) or fx.removeprefix("light_").replace("_", " ").capitalize()


@lru_cache(maxsize=1)
def engine():
    """The ContentSkills effects engine (imports OpenCV). Raises ImportError if OpenCV isn't installed."""
    if str(ENGINE_DIR) not in sys.path:
        sys.path.insert(0, str(ENGINE_DIR))
    import effects_engine
    return effects_engine


def available():
    try:
        engine()
        return True, ""
    except Exception as e:  # OpenCV missing, or the engine files
        return False, f"{type(e).__name__}: {e}"


def catalog():
    ok, err = available()
    return {"ok": ok, "error": err, "moment": MOMENT_SEC,
            "groups": [{"name": n, "hint": h, "kind": k, "items": [{"id": fx, "label": label(fx)} for fx in names]}
                       for n, h, k, names in GROUPS]}


def spans(words_data, edit, segs):
    """Each effect's time in the output video: [(start_sec, end_sec, fx, amount, kind, seed)], plus the whole
    effect's [start, end] when this is one piece of a sliced one."""
    words = words_data["words"]
    tl = graphics.Timeline(segs)
    phrase_end = {i: ph["words"][-1] for ph in words_data["phrases"] for i in ph["words"]}
    lost = timeline.gone(words, edit)
    out = []
    for n, e in enumerate(edit.get("effects") or []):
        fx, w = e.get("fx"), e.get("word")
        if fx not in KIND or w is None or not 0 <= w < len(words):
            continue
        kind = KIND[fx]
        last = e["until"] if e.get("until") is not None else w if kind == "pulse" else phrase_end.get(w, w)
        if lost and all(i in lost for i in range(w, max(w, last) + 1)):
            continue   # everything it plays on was removed on the timeline
        a = tl.out(words[w]["start"])
        if e.get("until") is not None:
            b = tl.out(words[min(e["until"], len(words) - 1)]["end"])
        elif kind == "pulse":
            b = a + MOMENT_SEC
        else:
            b = tl.out(words[phrase_end.get(w, w)]["end"])
        part, whole = timeline.part_of(e), []
        if part and part[1] < len(words):      # one piece of a sliced effect: it shows here, but runs on the whole one's clock
            fa, fb = tl.out(words[part[0]]["start"]), tl.out(words[part[1]]["end"])
            whole = [[fa, min(max(fb, fa + 0.2), tl.total)]]
            a, b = fa if w == part[0] else a, whole[0][1] if e["until"] == part[1] else tl.out(words[e["until"] + 1]["start"])
        else:
            b = min(max(b, a + 0.2), tl.total)
        if b - a < 0.05:
            continue
        out.append((a, b, fx, max(0.0, min(1.0, float(e.get("amount", 1)))), kind, int(e.get("seed") or n + 1), *whole))
    return out


def strength(t, a, b, kind):
    """0..1 envelope at time t inside [a, b)."""
    p = (t - a) / max(1e-6, b - a)
    if kind == "pulse":
        return math.sin(math.pi * min(1.0, max(0.0, p))) ** 2
    return max(0.0, min(1.0, (t - a) / EASE_SEC, (b - t) / EASE_SEC))


def apply(img, t, frame, fps, active):
    """Run one BGR frame (output time t) through every effect playing at t."""
    E = engine()
    for a, b, fx, amount, kind, seed, *whole in active:
        if not a <= t < b:
            continue
        if whole:
            a, b = whole[0]
        p = (t - a) / max(1e-6, b - a)
        amt = amount * strength(t, a, b, kind)
        if amt <= 0.002:
            continue
        img = E.effect(fx, img, p, min(1.0, amt), frame, seed, props={"seconds": b - a, "fps": fps})
    return img


def filter_frames(src_proc, dst_proc, w, h, fps, fx_spans, total_frames, progress=None):
    """Copy raw BGR frames from one ffmpeg to another, applying effects where they play."""
    import numpy as np
    size = w * h * 3
    n = 0
    while True:
        buf = src_proc.stdout.read(size)
        if len(buf) < size:
            break
        t = n / fps
        live = [s for s in fx_spans if s[0] <= t < s[1]]
        if live:
            img = np.frombuffer(buf, np.uint8).reshape(h, w, 3).copy()
            buf = apply(img, t, n, fps, live).tobytes()
        dst_proc.stdin.write(buf)
        n += 1
        if progress and n % 15 == 0:
            progress(min(1.0, n / max(1, total_frames)))
    dst_proc.stdin.close()
    return n


_still_lock = threading.Lock()


def _still(*a):
    with _still_lock:       # asked for several at once: read the frame once
        return _read_still(*a)


@lru_cache(maxsize=4)
def _read_still(video, t, crop_x, w, h):
    """One frame of the source video, framed like the edit, as a BGR array."""
    import cv2
    import numpy as np
    import cut
    info = cut.probe(video)
    x, y, cw, ch = cut.crop_box(info["width"], info["height"], crop_x, 0.4, 1.0, w / h)
    png = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(video), "-frames:v", "1",
                          "-vf", f"crop={cw}:{ch}:{x}:{y},scale={w}:{h},setsar=1", "-f", "image2pipe",
                          "-vcodec", "png", "-"], capture_output=True, check=True).stdout
    return cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)


def preview_jpeg(video, t, crop_x, fx, amount=1.0, w=216, h=384):
    """A small still of this effect at its peak, on a frame of your own video (JPEG bytes).
    w, h: the still's size, in the project's shape (216x384 vertical, 384x216 wide)."""
    import cv2
    img = _still(str(video), round(t, 1), round(crop_x, 3), w, h)
    p = 0.5 if KIND.get(fx) == "pulse" else 0.6
    out = engine().effect(fx, img.copy(), p, max(0.1, min(1.0, amount)), 12, 1,
                          props={"seconds": 1.0, "fps": 30})
    ok, jpg = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 82])
    return jpg.tobytes()
