"""Visuals: motion graphics that cover the picture for a stretch of the video (the 🎞 Visuals row) while the voice
keeps playing. edit["visuals"] = [{"title", "word", "until", "scene"}], anchored to words like everything else.

A scene is a plain description (JSON): a background and layers with positions, looks and movement. Claude, a template
or a person writes it; this file checks it (check_scene) and draws it (Scene.frame). Nothing in a scene is ever run
as code, and it can't load files or web pages. The live draft and the render play the same drawn clip."""
import hashlib
import json
import math
import os
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np

import graphics
import settings
import timeline

ENGINE = 1          # raise it when the drawing changes, so old clips are drawn again
FPS = 30
MAX_SEC = 30
MAX_LAYERS = 24
_draw_lock = threading.Lock()
NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}


class SceneError(ValueError):
    """Something wrong in a scene, in words an AI or a person can act on."""


# ================= what a scene may contain =================
COLORS = ("accent", "accent2", "ink", "paper", "panel", "white", "black")
ICONS = ("heart", "comment", "share", "play", "search", "bell", "check", "cross", "star", "home", "plus", "user",
         "clock", "bolt", "lock", "mail", "arrow")
ENTER = ("none", "fade", "pop", "slide_up", "slide_down", "slide_left", "slide_right")
LEAVE = ENTER
# field: (kind, low, high) for numbers; a tuple of words for a choice
_N = lambda lo, hi: ("num", lo, hi)
_T = lambda n: ("text", n)
COMMON = {"x": _N(-2000, 4000), "y": _N(-2000, 4000), "opacity": _N(0, 1), "scale": _N(0.05, 5), "rotate": _N(-360, 360),
          "at": _N(0, MAX_SEC), "end": _N(0, MAX_SEC), "enter": ENTER, "leave": LEAVE, "float": _N(0, 60), "keys": ("keys",)}
SCREENS = {
    "feed": {"items": ("items",), "every": _N(0.5, 6)},
    "chat": {"name": _T(30), "messages": ("messages",)},
    "notifications": {"clock": _T(8), "messages": ("messages",)},
}
TYPES = {
    "rect": {"w": _N(1, 4000), "h": _N(1, 4000), "radius": _N(0, 2000), "color": ("color",), "color2": ("color",),
             "stroke": ("color",), "stroke_width": _N(0, 80), "shadow": ("bool",)},
    "circle": {"r": _N(1, 2000), "color": ("color",), "color2": ("color",), "stroke": ("color",), "stroke_width": _N(0, 80),
               "shadow": ("bool",)},
    "text": {"text": _T(200), "size": _N(12, 500), "font": ("title", "body"), "color": ("color",), "width": _N(40, 4000),
             "align": ("left", "center", "right"), "shadow": ("bool",)},
    "counter": {"from": _N(-1e9, 1e9), "to": _N(-1e9, 1e9), "seconds": _N(0.1, MAX_SEC), "decimals": _N(0, 3),
                "prefix": _T(8), "suffix": _T(12), "size": _N(12, 500), "font": ("title", "body"), "color": ("color",)},
    "icon": {"icon": ICONS, "size": _N(10, 1200), "color": ("color",), "shadow": ("bool",)},
    "line": {"points": ("points",), "width": _N(1, 80), "color": ("color",), "draw": _N(0, MAX_SEC), "arrow": ("bool",)},
    "bars": {"w": _N(60, 4000), "h": _N(60, 4000), "items": ("bars",), "color": ("color",), "highlight": _N(0, 20)},
    "ring": {"r": _N(20, 1500), "width": _N(4, 200), "value": _N(0, 1), "color": ("color",), "seconds": _N(0.1, MAX_SEC)},
    "phone": {"h": _N(300, 3000), "color": ("color",), "screen": ("screen",)},
    "hand": {"size": _N(200, 2000), "gesture": ("scroll", "tap", "still"), "every": _N(0.5, 6), "skin": ("color",)},
    "rising": {"icon": ICONS, "color": ("color",), "size": _N(10, 300), "count": _N(1, 24), "w": _N(10, 3000), "h": _N(50, 3000)},
    **{k: {"w": _N(200, 3000), "h": _N(200, 3000), "radius": _N(0, 200), **v} for k, v in SCREENS.items()},
}
REQUIRED = {"rect": ("w", "h"), "circle": ("r",), "text": ("text", "size"), "counter": ("to", "size"), "icon": ("icon", "size"),
            "line": ("points",), "bars": ("w", "h", "items"), "ring": ("r", "value"), "phone": ("h", "screen"),
            "rising": ("icon",), "feed": ("w", "h"), "chat": ("w", "h", "messages"), "notifications": ("w", "h", "messages")}

GUIDE = {
    "about": "A scene fills the whole frame while its words are spoken; the voice and captions carry on over it. Build clean, "
             "stylized motion graphics from these layers, back to front. Times are seconds from the scene's start; it lasts from its first word to "
             "the end of its last word, so design for that length. It is drawn, never filmed: no realistic people, "
             "photos or logos. Something should move all the time.",
    "scene": {"background": {"color": "color", "color2": "second color (gradient), optional", "pattern": "none|grid|dots|glow"},
              "layers": "[layer, ...] up to 24, drawn in order (later ones on top)",
              "camera": "optional [{t, zoom, x, y}]: slow push-ins; x, y = the point kept in the middle"},
    "colors": "'#rrggbb' or one of: accent, accent2 (the style's highlight colors), ink (its text color), paper (its dark "
              "edge color, a good background), panel (a card color that sits on paper), white, black",
    "every_layer": {"type": "required", "x, y": "its center in pixels; default the middle of the frame", "at": "second it appears (default 0)",
                    "end": "second it leaves (optional)", "enter": "|".join(ENTER) + " (default fade)", "leave": "same words",
                    "float": "pixels of gentle bobbing", "opacity, scale, rotate": "optional",
                    "keys": "[{t, x, y, scale, rotate, opacity}]: moves smoothly from one to the next"},
    "layers": {
        "phone": {"h": "height, e.g. 1350", "screen": "one of: {type: feed, items: [{kind: video|photo|text, name, title, color}], "
                  "every: seconds per flick} · {type: chat, name, messages: [{from: me|them, text, at}]} · "
                  "{type: notifications, clock, messages: [{name, text, at}]}"},
        "hand": {"size": "e.g. 700", "gesture": "scroll (flicks a feed: use the same every)|tap|still", "every": "seconds",
                 "note": "x, y = the fingertip; the hand comes from the lower right, so put it a bit right of and below the phone's middle"},
        "feed / chat / notifications": "the same screens without the phone: add w, h, radius",
        "text": {"text": "", "size": "px", "font": "title|body", "color": "", "width": "wraps to this", "align": "left|center|right"},
        "counter": {"from": 0, "to": 100, "seconds": "how long it counts", "prefix": "", "suffix": "", "decimals": 0, "size": "px", "color": ""},
        "bars": {"w": "", "h": "", "items": "[{label, value}] up to 8", "highlight": "index drawn in accent"},
        "ring": {"r": "", "width": "", "value": "0 to 1, fills up", "seconds": ""},
        "icon": {"icon": "|".join(ICONS), "size": "px", "color": ""},
        "rising": {"icon": "icons floating up, e.g. heart", "count": "", "size": "", "w": "", "h": "area", "color": ""},
        "line": {"points": "[[x, y], ...]", "width": "", "color": "", "draw": "seconds to draw it", "arrow": "true|false"},
        "rect": {"w": "", "h": "", "radius": "", "color": "", "color2": "", "stroke": "", "stroke_width": "", "shadow": "true|false"},
        "circle": {"r": "", "color": "", "color2": "", "shadow": "true|false"}},
    "example": {"background": {"color": "paper", "color2": "panel", "pattern": "glow"},
                "layers": [{"type": "phone", "h": 1400, "x": 520, "y": 960, "enter": "slide_up", "float": 8,
                            "screen": {"type": "feed", "every": 1.1, "items": [
                                {"kind": "video", "name": "travel.daily", "title": "You have to see this"},
                                {"kind": "photo", "name": "food", "title": "Dinner tonight"},
                                {"kind": "text", "name": "news", "title": "Everyone is talking about this"}]}},
                           {"type": "hand", "x": 660, "y": 1180, "size": 760, "gesture": "scroll", "every": 1.1, "at": 0.3, "enter": "slide_up"}]},
}


def _bad(where, msg):
    raise SceneError(f"{where}: {msg}")


def _text(v, n, where):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        v = str(v)
    if not isinstance(v, str):
        _bad(where, "must be text")
    v = " ".join(v.split())
    if len(v) > n:
        _bad(where, f"is too long ({len(v)} characters; at most {n})")
    return v


def _num(v, lo, hi, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        _bad(where, "must be a number")
    if not lo <= v <= hi:
        _bad(where, f"must be between {lo:g} and {hi:g}")
    return round(float(v), 4)


def _color(v, where):
    if isinstance(v, str) and (v in COLORS or re.fullmatch(r"#[0-9a-fA-F]{6}", v)):
        return v
    _bad(where, f"must be '#rrggbb' or one of {', '.join(COLORS)}")


def _list(v, n, where):
    if not isinstance(v, list) or not v:
        _bad(where, "must be a non-empty list")
    if len(v) > n:
        _bad(where, f"can have at most {n} entries")
    return v


def _only(o, allowed, where):
    if not isinstance(o, dict):
        _bad(where, "must be an object")
    extra = set(o) - set(allowed)
    if extra:
        _bad(where, f"unknown field(s) {', '.join(sorted(map(str, extra)))}; allowed: {', '.join(allowed)}")
    return o


def _rows(v, n, fields, where):
    out = []
    for k, it in enumerate(_list(v, n, where)):
        w = f"{where} {k + 1}"
        out.append(_values(_only(it, fields, w), fields, w))
    return out


def _value(kind, v, where):
    if kind[0] == "num":
        return _num(v, kind[1], kind[2], where)
    if kind[0] == "text":
        return _text(v, kind[1], where)
    if kind[0] == "color":
        return _color(v, where)
    if kind[0] == "bool":
        if not isinstance(v, bool):
            _bad(where, "must be true or false")
        return v
    if kind[0] == "keys":
        rows = _rows(v, 20, {"t": _N(0, MAX_SEC), **{k: COMMON[k] for k in ("x", "y", "scale", "rotate", "opacity")}}, where)
        if any("t" not in r for r in rows):
            _bad(where, "every entry needs t")
        return sorted(rows, key=lambda r: r["t"])
    if kind[0] == "points":
        pts = [p for p in _list(v, 60, where)]
        if len(pts) < 2 or any(not isinstance(p, (list, tuple)) or len(p) != 2 for p in pts):
            _bad(where, "must be two or more [x, y] pairs")
        return [[_num(p[0], -2000, 4000, where), _num(p[1], -2000, 4000, where)] for p in pts]
    if kind[0] == "items":
        return _rows(v, 8, {"kind": ("video", "photo", "text"), "name": _T(30), "title": _T(80), "color": ("color",)}, where)
    if kind[0] == "messages":
        return _rows(v, 8, {"from": ("me", "them"), "name": _T(30), "text": _T(120), "at": _N(0, MAX_SEC)}, where)
    if kind[0] == "bars":
        rows = _rows(v, 8, {"label": _T(20), "value": _N(0, 1e12)}, where)
        if any("value" not in r for r in rows):
            _bad(where, "every bar needs a value")
        return rows
    if kind[0] == "screen":
        t = v.get("type") if isinstance(v, dict) else None
        if t not in SCREENS:
            _bad(where, f"type must be one of {', '.join(SCREENS)}")
        out = {"type": t, **_values(_only(v, {"type": 0, **SCREENS[t]}, where), SCREENS[t], where)}
        if t != "feed" and "messages" not in out:
            _bad(where, "needs messages")
        return out
    if v not in kind:   # a choice
        _bad(where, f"{v!r} isn't one of {', '.join(kind)}")
    return v


def _values(o, fields, where):
    return {k: _value(fields[k], v, f"{where} {k}") for k, v in o.items() if k in fields and v is not None}


def check_scene(scene, size):
    """A clean copy of the scene with only known fields and sane values, or SceneError. size: the frame it's made for."""
    _only(scene, ("background", "layers", "camera", "size"), "scene")
    bg = {"color": ("color",), "color2": ("color",), "pattern": ("none", "grid", "dots", "glow")}
    raw_bg = scene.get("background") or {}
    if isinstance(raw_bg, str):
        raw_bg = {"color": raw_bg}
    out = {"size": [int(size[0]), int(size[1])], "background": _values(_only(raw_bg, bg, "background"), bg, "background"), "layers": []}
    for k, la in enumerate(_list(scene.get("layers"), MAX_LAYERS, "layers")):
        t = la.get("type") if isinstance(la, dict) else None
        if t not in TYPES:
            _bad(f"layer {k + 1}", f"type {t!r} isn't one of {', '.join(TYPES)}")
        where, fields = f"layer {k + 1} ({t})", {**COMMON, **TYPES[t]}
        missing = [f for f in REQUIRED.get(t, ()) if la.get(f) is None]
        if missing:
            _bad(where, f"needs {', '.join(missing)}")
        out["layers"].append({"type": t, **_values(_only(la, {"type": 0, **fields}, where), fields, where)})
    if scene.get("camera"):
        cam = {"t": _N(0, MAX_SEC), "zoom": _N(0.3, 4), "x": COMMON["x"], "y": COMMON["y"]}
        out["camera"] = sorted(_rows(scene["camera"], 12, cam, "camera"), key=lambda r: r.get("t", 0))
    return out


# ================= ready-made scenes (work without an AI; Claude can start from them too) =================
def templates(size):
    W, H = size
    cx, tall = W / 2, H >= W
    ph = min(1450, H * 0.9)
    k = ph / 1400
    bg = {"color": "paper", "color2": "panel", "pattern": "glow"}
    big = 1.0 if tall else 0.8
    out = [
        {"id": "scroll", "name": "Phone scrolling", "layers": [
            {"type": "phone", "h": ph, "x": cx - 30 * k, "y": H / 2, "enter": "slide_up", "float": 8,
             "screen": {"type": "feed", "every": 1.1, "items": [
                 {"kind": "video", "name": "daily.clips", "title": "Wait for it"}, {"kind": "photo", "name": "weekend", "title": "Take me back"},
                 {"kind": "text", "name": "trending", "title": "Everyone is talking about this"},
                 {"kind": "video", "name": "quick.tips", "title": "Three things to try"}]}},
            {"type": "hand", "x": cx + 130 * k, "y": H / 2 + 230 * k, "size": 760 * k, "gesture": "scroll", "every": 1.1, "at": 0.25, "enter": "slide_up"}]},
        {"id": "chat", "name": "Text messages", "layers": [
            {"type": "phone", "h": ph, "x": cx, "y": H / 2, "enter": "slide_up", "float": 6, "screen": {"type": "chat", "name": "Sam", "messages": [
                {"from": "them", "text": "Did you see this?", "at": 0.5}, {"from": "me", "text": "Not yet, send it", "at": 1.4},
                {"from": "them", "text": "You need to watch it", "at": 2.3}]}}]},
        {"id": "alerts", "name": "Notifications", "layers": [
            {"type": "phone", "h": ph, "x": cx, "y": H / 2, "enter": "slide_up", "float": 6, "screen": {"type": "notifications", "clock": "9:41", "messages": [
                {"name": "Messages", "text": "Are you there?", "at": 0.5}, {"name": "Calendar", "text": "Meeting in 5 minutes", "at": 1.1},
                {"name": "Email", "text": "You have 12 new emails", "at": 1.7}, {"name": "Social", "text": "Someone liked your post", "at": 2.3}]}}]},
        {"id": "counter", "name": "Counting number", "layers": [
            {"type": "ring", "r": 330 * big, "width": 34, "value": 0.8, "seconds": 1.8, "x": cx, "y": H * 0.45},
            {"type": "counter", "from": 0, "to": 80, "suffix": "%", "seconds": 1.8, "size": 230 * big, "x": cx, "y": H * 0.45},
            {"type": "text", "text": "Your label here", "size": 64, "font": "body", "x": cx, "y": H * 0.45 + 440 * big, "at": 0.6, "enter": "slide_up"}]},
        {"id": "bars", "name": "Bar chart", "layers": [
            {"type": "bars", "w": W * 0.8, "h": H * 0.42, "x": cx, "y": H * 0.47, "highlight": 3, "items": [
                {"label": "Mon", "value": 20}, {"label": "Tue", "value": 35}, {"label": "Wed", "value": 50}, {"label": "Thu", "value": 90}]}]},
    ]
    return [{"id": t["id"], "name": t["name"], "scene": check_scene({"background": bg, "layers": t["layers"]}, size)} for t in out]


# ================= colors, shapes, text =================
def palette(style):
    c = style["captions"]
    p = {"accent": c["highlight"], "accent2": c.get("emphasis") or c["highlight"], "ink": c["color"], "paper": c.get("edge") or "#101114",
         "white": "#ffffff", "black": "#000000"}
    if _lum(p["paper"]) > 90:       # a light edge color makes a poor backdrop for the style's light text
        p["paper"] = "#101114"
    if _lum(p["ink"]) < 120:
        p["ink"] = "#ffffff"
    p["panel"] = _mix(p["paper"], p["accent"], 0.16)
    return {**p, "title": style["hook"]["font"], "body": style["list"]["font"]}


def _rgb(h):
    return tuple(int(h[k:k + 2], 16) for k in (1, 3, 5))


def _lum(h):
    r, g, b = _rgb(h)
    return 0.3 * r + 0.59 * g + 0.11 * b


def _mix(a, b, f):
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * f) for x, y in zip(_rgb(a), _rgb(b)))


SS = 3   # shapes are drawn 3x bigger and shrunk: smooth edges


class Art:
    """A picture with transparency being built up (premultiplied BGRA floats, 0..1), in frame pixels."""

    def __init__(self, w, h):
        self.w, self.h = max(1, int(math.ceil(w))), max(1, int(math.ceil(h)))
        self.px = np.zeros((self.h, self.w, 4), np.float32)

    def paint(self, mask, color, color2=None, alpha=1.0, at=(0, 0)):
        """Fill a mask (0..1, its own size, placed at `at`) with a color, or a top-to-bottom blend of two."""
        x, y = int(at[0]), int(at[1])
        x0, y0, x1, y1 = max(0, x), max(0, y), min(self.w, x + mask.shape[1]), min(self.h, y + mask.shape[0])
        if x1 <= x0 or y1 <= y0:
            return self
        m = mask[y0 - y:y1 - y, x0 - x:x1 - x, None] * alpha
        c = np.array(_rgb(color)[::-1], np.float32) / 255
        if color2:
            f = np.linspace(0, 1, mask.shape[0], dtype=np.float32)[y0 - y:y1 - y, None, None]
            c = c + (np.array(_rgb(color2)[::-1], np.float32) / 255 - c) * f
        roi = self.px[y0:y1, x0:x1]
        roi *= 1 - m
        roi[..., :3] += c * m
        roi[..., 3:] += m
        return self

    def shape(self, polys, color, color2=None, alpha=1.0):
        return self.paint(poly_mask(self.w, self.h, polys), color, color2, alpha)

    def box(self, x, y, w, h, r, color, color2=None, alpha=1.0):
        x0, y0 = math.floor(x), math.floor(y)
        m = poly_mask(math.ceil(x + w) - x0, math.ceil(y + h) - y0, [round_rect(x - x0, y - y0, w, h, r)])
        return self.paint(m, color, color2, alpha, (x0, y0))

    def text(self, s, x, y, size, font, color, align="left", alpha=1.0):
        """x: left, middle or right by align; y: the middle of the capital letters."""
        m, base, wd = text_mask(s, max(2.0, round(size * 2) / 2), font)
        left = x - (wd / 2 if align == "center" else wd if align == "right" else 0)
        cap = graphics.font_info(font)
        return self.paint(m, color, alpha=alpha, at=(round(left) - 2, round(y + cap["cap"] / cap["em"] * size / 2 - base)))

    def put(self, other, x, y):
        x, y = int(round(x)), int(round(y))
        x0, y0, x1, y1 = max(0, x), max(0, y), min(self.w, x + other.shape[1]), min(self.h, y + other.shape[0])
        if x1 > x0 and y1 > y0:
            o = other[y0 - y:y1 - y, x0 - x:x1 - x]
            roi = self.px[y0:y1, x0:x1]
            roi *= 1 - o[..., 3:]
            roi += o
        return self


def poly_mask(w, h, polys, close=True):
    """0..1 mask of filled outlines. Each outline adds (or, wound the other way, takes away): letters keep their holes."""
    import cv2
    w, h = max(1, int(math.ceil(w))), max(1, int(math.ceil(h)))
    acc = np.zeros((h * SS, w * SS), np.int16)
    for p in polys:
        p = np.asarray(p, np.float32)
        area = float(np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1]))
        one = np.zeros(acc.shape, np.uint8)
        cv2.fillPoly(one, [np.round(p * SS * 16).astype(np.int32)], 1, lineType=cv2.LINE_8, shift=4)
        acc += one.astype(np.int16) if area >= 0 else -one.astype(np.int16)
    return cv2.resize((acc != 0).astype(np.float32), (w, h), interpolation=cv2.INTER_AREA)


def round_rect(x, y, w, h, r):
    r = max(0.0, min(r, w / 2, h / 2))
    if r < 0.5:
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    n = max(6, int(r / 2))
    return [(cx + r * math.cos(a0 + math.pi / 2 * k / n), cy + r * math.sin(a0 + math.pi / 2 * k / n))
            for cx, cy, a0 in ((x + r, y + r, math.pi), (x + w - r, y + r, -math.pi / 2), (x + w - r, y + h - r, 0), (x + r, y + h - r, math.pi / 2))
            for k in range(n + 1)]


def oval(cx, cy, r, ry=None):
    n = max(16, int(r))
    return [(cx + r * math.cos(2 * math.pi * k / n), cy + (ry or r) * math.sin(2 * math.pi * k / n)) for k in range(n)]


def stroke(pts, w):
    """Outlines that draw a round-ended line through the points."""
    out = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        L = math.hypot(x1 - x0, y1 - y0)
        if L > 1e-6:
            dx, dy = (y0 - y1) / L * w / 2, (x1 - x0) / L * w / 2
            out.append([(x0 - dx, y0 - dy), (x1 - dx, y1 - dy), (x1 + dx, y1 + dy), (x0 + dx, y0 + dy)])
    return out + [oval(x, y, w / 2) for x, y in pts]


@lru_cache(maxsize=32)
def _font(file):
    from fontTools.ttLib import TTFont
    f = TTFont(str(graphics.FONTS / file), lazy=True)
    return f, f.getGlyphSet(), f.getBestCmap(), f["head"].unitsPerEm


@lru_cache(maxsize=4000)
def _glyph(file, ch):
    """(outlines in ems, y down; advance in ems)"""
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    f, gs, cmap, upm = _font(file)
    if ord(ch) not in cmap:
        if file != "Poppins-Bold.ttf" and ord(ch) in _font("Poppins-Bold.ttf")[2]:
            return _glyph("Poppins-Bold.ttf", ch)
        return (), 0.0 if ord(ch) > 0x2fff or 0x2190 <= ord(ch) else 0.3   # no emoji in the fonts: left out
    g = gs[cmap[ord(ch)]]
    pen = DecomposingRecordingPen(gs)
    g.draw(pen)
    polys, cur = [], []
    N = 8
    for op, a in pen.value:
        if op == "moveTo":
            cur = [a[0]]
        elif op == "lineTo":
            cur.append(a[0])
        elif op == "qCurveTo":
            if a[-1] is None:       # a closed curve with no on-curve point
                a = list(a[:-1])
                start = ((a[-1][0] + a[0][0]) / 2, (a[-1][1] + a[0][1]) / 2)
                cur, a = [start], a + [start]
            pts = list(a)
            for k in range(len(pts) - 1):
                c = pts[k]
                e = pts[k + 1] if k == len(pts) - 2 else ((c[0] + pts[k + 1][0]) / 2, (c[1] + pts[k + 1][1]) / 2)
                s = cur[-1]
                cur += [((1 - t) ** 2 * s[0] + 2 * t * (1 - t) * c[0] + t * t * e[0],
                         (1 - t) ** 2 * s[1] + 2 * t * (1 - t) * c[1] + t * t * e[1]) for t in (j / N for j in range(1, N + 1))]
        elif op == "curveTo":
            s, (c1, c2, e) = cur[-1], a
            cur += [tuple((1 - t) ** 3 * s[i] + 3 * t * (1 - t) ** 2 * c1[i] + 3 * t * t * (1 - t) * c2[i] + t ** 3 * e[i] for i in (0, 1))
                    for t in (j / N for j in range(1, N + 1))]
        elif op in ("closePath", "endPath") and len(cur) > 2:
            polys.append(tuple((x / upm, -y / upm) for x, y in cur))
    return tuple(polys), g.width / upm


def text_w(s, size, font):
    return sum(_glyph(font, c)[1] for c in s) * size


@lru_cache(maxsize=600)
def text_mask(s, size, font):
    """(mask, baseline row, width). The mask starts 2 px left of the text."""
    x, polys = 2.0, []
    for c in s:
        g, adv = _glyph(font, c)
        polys += [[(x + px * size, py * size) for px, py in p] for p in g]
        x += adv * size
    if not polys:
        return np.zeros((1, 1), np.float32), 0, x - 2
    top = math.floor(min(y for p in polys for _, y in p)) - 1
    bot = math.ceil(max(y for p in polys for _, y in p)) + 1
    # winding differs between font formats: count the biggest outline as "adds"
    area = lambda p: sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1]))
    if area(max(polys, key=lambda p: abs(area(p)))) < 0:
        polys = [p[::-1] for p in polys]
    return poly_mask(x + 4, bot - top, [[(px, py - top) for px, py in p] for p in polys]), -top, x - 2


def wrap(s, size, font, width):
    lines, cur = [], ""
    for w in s.split():
        t = f"{cur} {w}".strip()
        if cur and text_w(t, size, font) > width:
            lines.append(cur)
            cur = w
        else:
            cur = t
    return lines + [cur] if cur else lines


def ellipsis(s, size, font, width):
    if text_w(s, size, font) <= width:
        return s
    while s and text_w(s + "…", size, font) > width:
        s = s[:-1]
    return s.rstrip() + "…"


def icon_polys(name, s):
    """Outlines of an icon in an s x s square."""
    P = lambda *pts: [(x * s, y * s) for x, y in pts]
    if name == "heart":
        return [[(s / 2 + s * 0.029 * 16 * math.sin(t) ** 3, s * 0.46 - s * 0.029 * (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)))
                 for t in (2 * math.pi * k / 60 for k in range(60))]]
    if name == "comment":
        return [round_rect(s * .08, s * .12, s * .84, s * .62, s * .26), P((.24, .62), (.52, .7), (.22, .94))]
    if name == "share":
        return [P((.06, .46), (.95, .06), (.62, .95), (.46, .58))]
    if name == "play":
        return [P((.24, .12), (.9, .5), (.24, .88))]
    if name == "search":
        return [oval(s * .42, s * .42, s * .34), oval(s * .42, s * .42, s * .22)[::-1], *stroke(P((.68, .68), (.9, .9)), s * .13)]
    if name == "bell":
        return [round_rect(s * .22, s * .14, s * .56, s * .7, s * .28), round_rect(s * .12, s * .66, s * .76, s * .13, s * .06), oval(s * .5, s * .88, s * .1)]
    if name == "check":
        return stroke(P((.14, .54), (.4, .8), (.88, .22)), s * .16)
    if name == "cross":
        return stroke(P((.2, .2), (.8, .8)), s * .16) + stroke(P((.8, .2), (.2, .8)), s * .16)
    if name == "star":
        return [[(s / 2 + s * (.48 if k % 2 == 0 else .2) * math.sin(math.pi * k / 5), s * .52 - s * (.48 if k % 2 == 0 else .2) * math.cos(math.pi * k / 5)) for k in range(10)]]
    if name == "home":
        return [P((.5, .06), (.96, .5), (.04, .5)), round_rect(s * .18, s * .44, s * .64, s * .48, s * .05)]
    if name == "plus":
        return stroke(P((.5, .14), (.5, .86)), s * .17) + stroke(P((.14, .5), (.86, .5)), s * .17)
    if name == "user":
        return [oval(s * .5, s * .3, s * .21), round_rect(s * .14, s * .57, s * .72, s * .6, s * .3)]
    if name == "clock":
        return [oval(s * .5, s * .5, s * .46), oval(s * .5, s * .5, s * .35)[::-1], *stroke(P((.5, .27), (.5, .52), (.67, .62)), s * .09)]
    if name == "bolt":
        return [P((.6, .02), (.16, .56), (.46, .56), (.36, .98), (.84, .4), (.54, .4))]
    if name == "lock":
        return [round_rect(s * .16, s * .44, s * .68, s * .5, s * .1), *stroke([(s * .5 + s * .21 * math.cos(a), s * .36 + s * .24 * math.sin(a)) for a in (math.pi + math.pi * k / 12 for k in range(13))] + P((.71, .46)), s * .1), *stroke(P((.29, .36), (.29, .46)), s * .1)]
    if name == "mail":
        return [round_rect(s * .06, s * .18, s * .88, s * .64, s * .1), P((.1, .24), (.5, .58), (.9, .24), (.9, .33), (.5, .67), (.1, .33))[::-1]]
    return stroke(P((.1, .5), (.86, .5)), s * .13) + stroke(P((.56, .2), (.88, .5), (.56, .8)), s * .13)   # arrow


# ================= easing =================
def _clamp(v):
    return max(0.0, min(1.0, v))


def out_cubic(p):
    return 1 - (1 - _clamp(p)) ** 3


def in_out(p):
    p = _clamp(p)
    return p * p * (3 - 2 * p)


def out_back(p):
    p = _clamp(p) - 1
    return 1 + 2.4 * p ** 3 + 1.4 * p ** 2


def flick(t, every):
    """How many cards a feed has scrolled by at t: still, then a quick flick, again and again."""
    n = math.floor(t / every)
    return n + out_cubic((t / every - n - (1 - min(0.55, 0.6 / every))) / min(0.55, 0.6 / every))


# ================= drawing a scene =================
class Scene:
    """scene: checked. out: the size to draw at. A scene made for another shape is fitted inside, on its background."""

    def __init__(self, scene, pal, out):
        self.s, self.pal, (self.W, self.H) = scene, pal, out
        w, h = scene["size"]
        self.k = min(self.W / w, self.H / h)
        self.ox, self.oy = (self.W - w * self.k) / 2, (self.H - h * self.k) / 2
        self.cache = {}
        bg = scene["background"]
        c1 = self.col(bg.get("color", "paper"))
        base = Art(self.W, self.H).paint(np.ones((self.H, self.W), np.float32), c1, self.col(bg["color2"]) if bg.get("color2") else None)
        self.pattern(base, bg.get("pattern", "none"))
        self.bg = base.px[..., :3].copy()

    def col(self, c):
        return self.pal.get(c, c)

    def pattern(self, art, kind):
        k = self.k
        if kind == "glow":
            y, x = np.mgrid[0:self.H, 0:self.W].astype(np.float32)
            for cx, cy, r, c in ((.25, .22, .62, "accent"), (.85, .85, .55, "accent2")):
                d = np.hypot(x - cx * self.W, y - cy * self.H) / (r * max(self.W, self.H))
                art.paint(np.clip(1 - d, 0, 1) ** 2, self.col(c), alpha=0.28)
        elif kind == "grid":
            m = np.zeros((self.H, self.W), np.float32)
            step, t = max(8, int(90 * k)), max(1, int(2 * k))
            for j in range(t):
                m[step // 2 + j::step] = 1
                m[:, step // 2 + j::step] = 1
            art.paint(m, self.col("ink"), alpha=0.07)
        elif kind == "dots":
            step, r = max(8, int(70 * k)), max(1.0, 5 * k)
            y, x = np.mgrid[0:self.H, 0:self.W].astype(np.float32)
            art.paint(np.clip(r + .5 - np.hypot(x % step - step / 2, y % step - step / 2), 0, 1), self.col("ink"), alpha=0.13)

    def once(self, key, make):
        if key not in self.cache:
            self.cache[key] = make()
        return self.cache[key]

    # ---- where a layer is at time t ----
    def state(self, la, t):
        at, end = la.get("at", 0.0), la.get("end")
        if t < at or (end is not None and t >= end):
            return None
        w, h = self.s["size"]
        v = {"x": la.get("x", w / 2), "y": la.get("y", h / 2), "scale": la.get("scale", 1.0), "rotate": la.get("rotate", 0.0), "opacity": la.get("opacity", 1.0)}
        for f in v:
            ks = [q for q in la.get("keys", ()) if f in q]
            if ks:
                nxt = next((n for n, q in enumerate(ks) if q["t"] > t), len(ks))
                if nxt == 0:
                    v[f] = ks[0][f]
                elif nxt == len(ks):
                    v[f] = ks[-1][f]
                else:
                    a, b = ks[nxt - 1], ks[nxt]
                    v[f] = a[f] + (b[f] - a[f]) * in_out((t - a["t"]) / max(1e-6, b["t"] - a["t"]))
        if la.get("float"):
            v["y"] += la["float"] * math.sin(2 * math.pi * t / 3.6)
            v["rotate"] += la["float"] * 0.06 * math.sin(2 * math.pi * t / 5.1)
        for how, p in ((la.get("enter", "fade"), (t - at) / 0.45), (la.get("leave", "fade") if end is not None else "none", ((end or 0) - t) / 0.3)):
            if how == "none" or p >= 1:
                continue
            e = out_cubic(p)
            v["opacity"] *= _clamp(p * 2.5)
            if how == "pop":
                v["scale"] *= max(0.05, 0.6 + 0.4 * out_back(p))
            elif how.startswith("slide"):
                far = (1 - e) * (0.55 * h if how in ("slide_up", "slide_down") else 0.6 * w)
                if how == "slide_up":
                    v["y"] += far
                elif how == "slide_down":
                    v["y"] -= far
                elif how == "slide_left":
                    v["x"] += far
                else:
                    v["x"] -= far
        return v

    def camera(self, t):
        w, h = self.s["size"]
        cam = {"zoom": 1.0, "x": w / 2, "y": h / 2}
        ks = self.s.get("camera")
        if ks:
            for f in cam:
                q = [(c.get("t", 0), c[f]) for c in ks if f in c]
                if q:
                    n = next((j for j, c in enumerate(q) if c[0] > t), len(q))
                    cam[f] = q[0][1] if n == 0 else q[-1][1] if n == len(q) else (
                        q[n - 1][1] + (q[n][1] - q[n - 1][1]) * in_out((t - q[n - 1][0]) / max(1e-6, q[n][0] - q[n - 1][0])))
        return cam

    # ---- one frame: BGR bytes ----
    def frame(self, t):
        img = self.bg.copy()
        cam, (w, h) = self.camera(t), self.s["size"]
        for n, la in enumerate(self.s["layers"]):
            st = self.state(la, t)
            if not st or st["opacity"] <= 0.004:
                continue
            got = getattr(self, "draw_" + la["type"])(n, la, t - la.get("at", 0.0), t)
            if got is None:
                continue
            art, ax, ay = got       # picture, and which of its pixels sits on x, y
            x = ((st["x"] - cam["x"]) * cam["zoom"] + w / 2) * self.k + self.ox
            y = ((st["y"] - cam["y"]) * cam["zoom"] + h / 2) * self.k + self.oy
            paste(img, art, ax, ay, x, y, st["scale"] * cam["zoom"], st["rotate"], st["opacity"])
        return (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)

    def finish(self, art, shadow=False):
        """Add a soft shadow. Returns (picture, extra border)."""
        if not shadow:
            return art.px, 0
        import cv2
        b = int(40 * self.k) + 2
        big = Art(art.w + 2 * b, art.h + 2 * b)
        sh = np.zeros((big.h, big.w), np.float32)
        dy = int(14 * self.k)
        sh[b + dy:b + dy + art.h, b:b + art.w] = art.px[..., 3]
        big.px[..., 3] = cv2.GaussianBlur(sh, (0, 0), max(1, 14 * self.k)) * 0.5
        big.put(art.px, b, b)
        return big.px, b

    def still(self, key, make, shadow=False):
        def go():
            px, _ = self.finish(make(), shadow)
            return px, px.shape[1] / 2, px.shape[0] / 2
        return self.once(key, go)

    # ---- simple layers ----
    def draw_rect(self, n, la, u, t):
        k, sw = self.k, la.get("stroke_width", 6 if la.get("stroke") else 0) * self.k

        def make():
            w, h, r = la["w"] * k, la["h"] * k, la.get("radius", 0) * k
            a = Art(w + sw + 2, h + sw + 2)
            o = sw / 2 + 1
            if la.get("stroke"):
                a.box(o - sw / 2, o - sw / 2, w + sw, h + sw, r + sw / 2, self.col(la["stroke"]))
            if la.get("color") or not la.get("stroke"):
                a.box(o + sw / 2, o + sw / 2, max(1, w - sw), max(1, h - sw), max(0, r - sw / 2), self.col(la.get("color", "panel")), self.col(la["color2"]) if la.get("color2") else None)
            else:   # outline only
                m = poly_mask(a.w, a.h, [round_rect(o + sw / 2, o + sw / 2, max(1, w - sw), max(1, h - sw), max(0, r - sw / 2))])
                a.px *= 1 - m[..., None]
            return a
        return self.still(n, make, la.get("shadow"))

    def draw_circle(self, n, la, u, t):
        r = la["r"]
        return self.draw_rect(n, {**la, "w": 2 * r, "h": 2 * r, "radius": r}, u, t)

    def draw_text(self, n, la, u, t):
        def make():
            size, font = la["size"] * self.k, self.pal[la.get("font", "title")]
            width = la.get("width", self.s["size"][0] * 0.88) * self.k
            longest = max((text_w(w, size, font) for w in la["text"].split()), default=1)
            size *= min(1.0, width / max(1.0, longest))     # one long word shrinks to fit
            lines = wrap(la["text"], size, font, width) or [""]
            al, lh = la.get("align", "center"), size * 1.18
            a = Art(max(text_w(x, size, font) for x in lines) + 8, lh * len(lines) + size * 0.4)
            for j, x in enumerate(lines):
                a.text(x, {"left": 4, "center": a.w / 2, "right": a.w - 4}[al], size * 0.2 + lh * (j + .5), size, font, self.col(la.get("color", "ink")), al)
            return a
        return self.still(n, make, la.get("shadow"))

    def draw_counter(self, n, la, u, t):
        a0, b, sec = la.get("from", 0), la["to"], la.get("seconds", 1.5)
        d = int(la.get("decimals", 0))
        s = f"{la.get('prefix', '')}{a0 + (b - a0) * out_cubic(u / sec):,.{d}f}{la.get('suffix', '')}"
        size, font = la["size"] * self.k, self.pal[la.get("font", "title")]
        room = self.s["size"][0] * 0.92 * self.k
        size *= min(1, room / max(1, text_w(f"{la.get('prefix', '')}{max(abs(a0), abs(b)):,.{d}f}{la.get('suffix', '')}", size, font)))
        a = Art(text_w(s, size, font) + 8, size * 1.5).text(s, 4, size * .75, size, font, self.col(la.get("color", "ink")))
        return a.px, a.w / 2, a.h / 2

    def draw_icon(self, n, la, u, t):
        s = la["size"] * self.k
        return self.still(n, lambda: Art(s, s).shape(icon_polys(la["icon"], s), self.col(la.get("color", "accent"))), la.get("shadow"))

    def draw_line(self, n, la, u, t):
        k, w = self.k, la.get("width", 10) * self.k
        pts = [(x * k, y * k) for x, y in la["points"]]
        pad = w * 3 + 2
        x0, y0 = min(p[0] for p in pts) - pad, min(p[1] for p in pts) - pad
        size = (max(p[0] for p in pts) - x0 + pad, max(p[1] for p in pts) - y0 + pad)
        p = in_out(u / la["draw"]) if la.get("draw") else 1.0
        key = (n, round(p, 3))

        def make():
            lens = [math.dist(a, b) for a, b in zip(pts, pts[1:])]
            left, got = sum(lens) * p, [pts[0]]
            for (a, b), L in zip(zip(pts, pts[1:]), lens):
                f = _clamp(left / L) if L else 1
                got.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
                left -= L
                if left <= 0:
                    break
            polys = stroke(got, w)
            if la.get("arrow") and len(got) > 1:
                (ax, ay), (bx, by) = got[-2], got[-1]
                an = math.atan2(by - ay, bx - ax)
                for side in (2.5, -2.5):
                    polys += stroke([(bx, by), (bx + w * 2.6 * math.cos(an + side), by + w * 2.6 * math.sin(an + side))], w)
            polys = [[(x - x0, y - y0) for x, y in q] for q in polys]
            polys = [q if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(q, q[1:] + q[:1])) >= 0 else q[::-1] for q in polys]
            return Art(*size).shape(polys, self.col(la.get("color", "accent"))).px
        px = self.once(key, make) if p >= 1 else make()
        # points are frame positions: x, y only shift the line when given
        w0, h0 = self.s["size"]
        return px, (la.get("x", w0 / 2) if "x" not in la else w0 / 2) * k - x0, (h0 / 2) * k - y0

    def draw_bars(self, n, la, u, t):
        k = self.k
        W, H, items = la["w"] * k, la["h"] * k, la["items"]
        font, top = self.pal["body"], max(i["value"] for i in items) or 1
        fs = min(H * 0.09, W / len(items) * 0.3)
        a = Art(W, H)
        slot, bw = W / len(items), W / len(items) * 0.62
        room = H - fs * 3.4
        for j, it in enumerate(items):
            p = out_cubic((u - 0.15 * j) / 0.7)
            h = max(2.0, room * it["value"] / top * p)
            x = slot * j + (slot - bw) / 2
            hot = la.get("highlight") is None or int(la["highlight"]) == j
            c = self.col(la.get("color", "accent"))
            a.box(x, H - fs * 1.7 - h, bw, h, min(bw * 0.18, 26 * k), c if hot else _mix(self.col("panel"), c, 0.45))
            a.text(ellipsis(it.get("label", ""), fs, font, slot * 0.96), x + bw / 2, H - fs * 0.7, fs, font, self.col("ink"), "center")
            if p > 0.05:
                a.text(f"{it['value'] * p:,.0f}", x + bw / 2, H - fs * 2.4 - h, fs, font, self.col("ink"), "center")
        return a.px, W / 2, H / 2

    def draw_ring(self, n, la, u, t):
        r, w = la["r"] * self.k, la.get("width", 40) * self.k
        a = Art(2 * r + w + 4, 2 * r + w + 4)
        c, p = r + w / 2 + 2, la["value"] * in_out(u / la.get("seconds", 1.5))
        arc = lambda f: [(c + r * math.sin(2 * math.pi * f * j / 90), c - r * math.cos(2 * math.pi * f * j / 90)) for j in range(91)]
        a.px += self.once((n, "track"), lambda: Art(a.w, a.h).paint(poly_mask(a.w, a.h, [oval(c, c, r + w / 2), oval(c, c, r - w / 2)[::-1]]), self.col("ink"), alpha=0.14).px)
        if p > 0.002:
            q = arc(p)
            band = [(c + (x - c) * (1 + w / 2 / r), c + (y - c) * (1 + w / 2 / r)) for x, y in q] + [(c + (x - c) * (1 - w / 2 / r), c + (y - c) * (1 - w / 2 / r)) for x, y in q[::-1]]
            a.shape([band, oval(*q[0], w / 2), oval(*q[-1], w / 2)], self.col(la.get("color", "accent")))
        return a.px, a.w / 2, a.h / 2

    def draw_rising(self, n, la, u, t):
        k = self.k
        W, H, s, cnt = la.get("w", 500) * k, la.get("h", 900) * k, la.get("size", 90) * k, int(la.get("count", 8))
        ic = self.once((n, "ic"), lambda: Art(s, s).shape(icon_polys(la["icon"], s), self.col(la.get("color", "accent2"))).px)
        a = Art(W + 2 * s, H + 2 * s)
        for j in range(cnt):
            life = 2.4 + 0.9 * ((j * 7919) % 10) / 10
            p = (u / life - j / cnt) % 1.0 if u > j / cnt * life else None
            if p is None:
                continue
            x = s + W * ((j * 0.618) % 1) + math.sin(p * 7 + j) * s * 0.35
            small = _scaled(ic, 0.55 + 0.45 * ((j * 31) % 10) / 10)
            a.put(small * _clamp(p * 6) * _clamp((1 - p) * 3), x - small.shape[1] / 2, s + H * (1 - p) - small.shape[0] / 2)
        return a.px, a.w / 2, a.h / 2

    # ---- screens ----
    def card(self, it, w, h, j):
        """One full-screen post of a feed."""
        a, k = Art(w, h), w / 640
        pal = ["#5b5bd6", "#d6455b", "#1f9d8b", "#d98a1f", "#8e4ec6", "#2f7ed8"]
        base = self.col(it["color"]) if it.get("color") else pal[j % len(pal)]
        kind, font = it.get("kind", "video"), self.pal["body"]
        name = it.get("name", "someone")
        if kind == "text":
            a.box(0, 0, w, h, 0, "#f4f4f2")
            a.shape([oval(80 * k, 190 * k, 42 * k)], base)
            a.text(ellipsis(name, 34 * k, font, w - 200 * k), 145 * k, 190 * k, 34 * k, font, "#15161a")
            y = 330 * k
            for ln in wrap(it.get("title", ""), 62 * k, font, w - 90 * k)[:6]:
                a.text(ln, 45 * k, y, 62 * k, font, "#15161a")
                y += 78 * k
            for q in (1, .92, .97, .6):
                a.box(45 * k, y + 20 * k, (w - 90 * k) * q, 20 * k, 10 * k, "#d5d6da")
                y += 48 * k
            a.box(45 * k, y + 40 * k, w - 180 * k, max(10, h - y - 130 * k), 34 * k, _mix(base, "#ffffff", 0.45), base)
            ink = "#6a6d75"
        else:
            a.box(0, 0, w, h, 0, _mix(base, "#ffffff", 0.18), _mix(base, "#000000", 0.55))
            if kind == "photo":     # a simple landscape
                a.shape([oval(w * .72, h * .28, 70 * k)], "#ffe9a8")
                a.shape([[(0, h * .62), (w * .3, h * .4), (w * .58, h * .62), (w * .78, h * .48), (w, h * .63), (w, h), (0, h)]], _mix(base, "#000000", 0.35))
                a.shape([[(0, h * .75), (w * .45, h * .6), (w, h * .77), (w, h), (0, h)]], _mix(base, "#000000", 0.55))
            else:                   # a person-shaped presenter and a play button
                a.shape([oval(w * .5, h * .4, 105 * k), round_rect(w * .5 - 190 * k, h * .5, 380 * k, h * .6, 180 * k)], _mix(base, "#ffffff", 0.35), alpha=0.75)
                a.shape([oval(w * .5, h * .46, 70 * k)], "#000000", alpha=0.35)
                s = 62 * k
                a.paint(poly_mask(s, s, icon_polys("play", s)), "#ffffff", at=(w * .5 - s * .47, h * .46 - s / 2))
            a.paint(np.linspace(0, 1, int(h * .35), dtype=np.float32)[:, None].repeat(a.w, 1), "#000000", alpha=0.55, at=(0, a.h - int(h * .35)))
            ink = "#ffffff"
            a.text(ellipsis("@" + name, 36 * k, font, w - 190 * k), 40 * k, h - 215 * k, 36 * k, font, ink)
            for q, ln in enumerate(wrap(it.get("title", ""), 40 * k, font, w - 190 * k)[:2]):
                a.text(ln, 40 * k, h - (160 - 48 * q) * k, 40 * k, font, ink)
        for q, ic in enumerate(("heart", "comment", "share")):
            s = 58 * k
            a.paint(poly_mask(s, s, icon_polys(ic, s)), "#ff4d67" if ic == "heart" and j % 2 == 0 else ink, at=(w - 98 * k, h - (520 - 115 * q) * k))
        return a.px

    def screen(self, n, sc, w, h, u, t):
        """The picture inside a phone or panel. u: seconds since it appeared; t: since the scene began."""
        w, h = int(round(w)), int(round(h))
        k, font = w / 640, self.pal["body"]
        if sc["type"] == "feed":
            items = sc.get("items") or [{"kind": q} for q in ("video", "photo", "text", "video")]
            cards = self.once((n, "cards"), lambda: [self.card(it, w, h, j) for j, it in enumerate(items)])
            pos = flick(t, sc.get("every", 1.1))      # the scene's clock, like the hand, so they always move together
            j, f = int(math.floor(pos)), pos - math.floor(pos)
            cut_ = min(h, int(round(f * h)))
            a = Art(w, h)
            a.px[:h - cut_] = cards[j % len(cards)][cut_:h]
            if cut_:
                a.px[h - cut_:] = cards[(j + 1) % len(cards)][:cut_]
            return a
        a = Art(w, h)
        if sc["type"] == "chat":
            a.box(0, 0, w, h, 0, "#f4f4f6")
            a.box(0, 0, w, 175 * k, 0, "#ffffff")
            a.shape([oval(85 * k, 122 * k, 34 * k)], self.col("accent"))
            a.text(ellipsis(sc.get("name", "Chat"), 38 * k, font, w - 200 * k), 140 * k, 122 * k, 38 * k, font, "#15161a")
            fs, y, rows = 40 * k, 215 * k, []
            for j, m in enumerate(sc["messages"]):
                at = m.get("at", 0.5 + 0.9 * j)
                if u < at:
                    continue
                lines = wrap(m.get("text", ""), fs, font, w * 0.62) or [""]
                bw, bh = max(text_w(x, fs, font) for x in lines) + 56 * k, len(lines) * fs * 1.25 + 38 * k
                rows.append((m, lines, bw, bh, out_back((u - at) / 0.35), y))
                y += bh + 22 * k
            up = max(0.0, y - (h - 150 * k))      # a long chat scrolls up
            for m, lines, bw, bh, p, y0 in rows:
                me = m.get("from") == "me"
                b = Art(bw, bh)
                c = self.col("accent") if me else "#e3e4e9"
                b.box(0, 0, bw, bh, 34 * k, c)
                tc = "#15161a" if _lum(c) > 130 else "#ffffff"
                for q, ln in enumerate(lines):
                    b.text(ln, 28 * k, 19 * k + fs * 1.25 * (q + .5), fs, font, tc)
                px = _scaled(b.px, max(0.05, p)) if abs(p - 1) > 0.004 else b.px
                yy = y0 - up
                a.put(px, w - 30 * k - px.shape[1] if me else 30 * k, yy + bh - px.shape[0])
            a.box(0, 0, w, 175 * k, 0, "#ffffff")
            a.shape([oval(85 * k, 122 * k, 34 * k)], self.col("accent"))
            a.text(ellipsis(sc.get("name", "Chat"), 38 * k, font, w - 200 * k), 140 * k, 122 * k, 38 * k, font, "#15161a")
            a.box(30 * k, h - 110 * k, w - 60 * k, 70 * k, 35 * k, "#ffffff")
            a.text("Message", 65 * k, h - 75 * k, 32 * k, font, "#a0a3ab")
            return a
        # notifications on a lock screen
        a.put(self.once((n, "wall"), lambda: Art(w, h).box(0, 0, w, h, 0, _mix(self.col("panel"), self.col("accent"), 0.35), _mix(self.col("paper"), self.col("accent2"), 0.3)).px), 0, 0)
        a.text(sc.get("clock", "9:41"), w / 2, 260 * k, 150 * k, font, "#ffffff", "center")
        on = [(m, out_cubic((u - m.get("at", 0.4 + 0.6 * j)) / 0.4)) for j, m in enumerate(sc["messages"]) if u >= m.get("at", 0.4 + 0.6 * j)]
        y = 400 * k
        for m, p in reversed(on):     # the newest lands on top and pushes the others down
            nm, tx = m.get("name", "App"), m.get("text", "")
            card = self.once((n, "note", nm, tx), lambda nm=nm, tx=tx: (
                Art(w - 60 * k, 150 * k).box(0, 0, w - 60 * k, 150 * k, 38 * k, "#ffffff", alpha=0.9)
                .box(24 * k, 35 * k, 80 * k, 80 * k, 22 * k, pal_of(nm))
                .text(nm[:1].upper(), 64 * k, 75 * k, 44 * k, font, "#ffffff", "center")
                .text(ellipsis(nm, 32 * k, font, w - 230 * k), 130 * k, 52 * k, 32 * k, font, "#15161a")
                .text(ellipsis(tx, 34 * k, font, w - 230 * k), 130 * k, 100 * k, 34 * k, font, "#3c3f47")).px)
            a.put(card * _clamp(p * 1.5), 30 * k, y - (1 - p) * 90 * k)
            y += 172 * k * p
        return a

    def draw_phone(self, n, la, u, t):
        h = la["h"] * self.k
        w, b = h * 0.487, h * 0.0155
        sw, sh, r = int(round(w - 2 * b)), int(round(h - 2 * b)), h * 0.052

        def body():
            a = Art(w + 2, h + 2)
            a.box(1, 1, w, h, r + b, _mix(self.col(la.get("color", "black")), "#ffffff", 0.3), _mix(self.col(la.get("color", "black")), "#ffffff", 0.12))
            a.box(1 + b * .28, 1 + b * .28, w - b * .56, h - b * .56, r + b * .72, "#08090b")
            px, pad = self.finish(a, True)
            return px, pad, poly_mask(sw, sh, [round_rect(0, 0, sw, sh, r)])[..., None]
        px, pad, mask = self.once((n, "body"), body)
        scr = self.screen(n, la["screen"], sw, sh, u, t)
        k = sw / 640
        scr.box(sw / 2 - 92 * k, 22 * k, 184 * k, 48 * k, 24 * k, "#08090b")       # camera pill
        out = px.copy()
        x, y = pad + 1 + int(round(b)), pad + 1 + int(round(b))
        roi = out[y:y + sh, x:x + sw]
        roi *= 1 - mask
        roi += scr.px * mask
        return out, out.shape[1] / 2, out.shape[0] / 2

    def panel(self, n, la, u, t):
        w, h, r = la["w"] * self.k, la["h"] * self.k, la.get("radius", 40) * self.k
        scr = self.screen(n, la, w, h, u, t)
        scr.px *= self.once((n, "mask"), lambda: poly_mask(scr.w, scr.h, [round_rect(0, 0, scr.w, scr.h, r)])[..., None])
        return scr.px, scr.w / 2, scr.h / 2

    def draw_feed(self, n, la, u, t):
        return self.panel(n, la, u, t)

    draw_chat = draw_notifications = draw_feed

    def draw_hand(self, n, la, u, t):
        s = la.get("size", 700) * self.k
        skin = self.col(la.get("skin", "#e8b48f"))

        def make():
            dark, light = _mix(skin, "#5a2a1c", 0.32), _mix(skin, "#ffffff", 0.22)
            a = Art(s * 1.9, s * 2.6)       # a long arm: it has to leave the frame in every shape
            line = s * 0.014
            cap = lambda pts, wd: stroke([(x * s, y * s) for x, y in pts], wd * s)
            fix = lambda ps: [q if sum(a_[0] * b_[1] - b_[0] * a_[1] for a_, b_ in zip(q, q[1:] + q[:1])) >= 0 else q[::-1] for q in ps]

            def limb(pts, wd, fill=skin):
                a.shape(fix(cap(pts, wd)), dark)
                a.shape(fix(cap(pts, wd - 2 * line / s)), fill)
            sleeve = self.col("accent")
            limb([(.64, .86), (.86, 1.3)], .36)                                             # wrist
            a.shape(fix(cap([(.80, 1.13), (1.75, 2.97)], .47)), _mix(sleeve, "#000000", 0.45))   # sleeve
            a.shape(fix(cap([(.80, 1.14), (1.75, 2.98)], .445)), _mix(sleeve, "#000000", 0.12))
            limb([(.44 - .20 * math.sin(math.pi * q / 12), .60 + .26 * q / 12) for q in range(13)], .125)   # thumb, behind the palm
            limb([(.47, .74), (.60, .82)], .40)                                             # palm
            limb([(.175, .10), (.36, .62)], .118)                                           # pointing finger
            a.shape(fix(cap([(.345, .575), (.45, .78)], .118 - 2 * line / s)), skin)         # blends the finger into the palm
            a.shape(fix(cap([(.41, .70), (.47, .80)], .15)), skin)
            a.shape(fix(cap([(.47, .78), (.58, .84)], .30)), skin)
            for (x0, y0), (x1, y1) in (((.47, .50), (.43, .68)), ((.60, .53), (.55, .71)), ((.71, .60), (.665, .75))):
                limb([(x0, y0), (x1, y1)], .118)                                            # folded fingers
            a.shape(fix(cap([(.155, .068), (.178, .125)], .056)), light)                    # nail
            return a
        px, b = self.once((n, "hand"), lambda: self.finish(make(), True))
        ax, ay = b + s * .155, b + s * .045
        g, ev = la.get("gesture", "scroll"), la.get("every", 1.1)
        if g == "scroll":       # in step with flick(): down while waiting, up with the flick
            w_ = min(0.55, 0.6 / ev)
            p = (t / ev) % 1.0
            up = out_cubic((p - (1 - w_)) / w_) if p > 1 - w_ else 1 - in_out(p / max(0.05, (1 - w_) * 0.8))
            ay += (up - 0.35) * s * 0.36
            ax += up * s * 0.05
        elif g == "tap":
            p = (u / ev) % 1.0
            d = math.sin(math.pi * _clamp((p - .55) / .3)) if p > .55 else 0
            ay -= (d - .5) * s * 0.07
            ax -= (d - .5) * -s * 0.04
        return px, ax, ay


def pal_of(name):
    c = ["#2f7ed8", "#1f9d8b", "#d6455b", "#8e4ec6", "#d98a1f", "#3c9a3f"]
    return c[sum(map(ord, name)) % len(c)]


def _scaled(px, s):
    import cv2
    return cv2.resize(px, (max(1, int(round(px.shape[1] * s))), max(1, int(round(px.shape[0] * s)))), interpolation=cv2.INTER_LINEAR if s > .6 else cv2.INTER_AREA)


def paste(img, px, ax, ay, x, y, scale, rot, opacity):
    """Put a picture on the frame with its point (ax, ay) at (x, y), scaled and turned around that point."""
    import cv2
    if scale < 0.75:        # shrink properly first, so nothing shimmers
        px, ax, ay, scale = _scaled(px, scale), ax * scale, ay * scale, 1.0
    a = math.radians(rot)
    c, s = math.cos(a) * scale, math.sin(a) * scale
    M = np.array([[c, -s, x - c * ax + s * ay], [s, c, y - s * ax - c * ay]], np.float64)
    h, w = px.shape[:2]
    q = np.array([[0, 0, 1], [w, 0, 1], [0, h, 1], [w, h, 1]]) @ M.T
    x0, y0 = max(0, int(math.floor(q[:, 0].min()))), max(0, int(math.floor(q[:, 1].min())))
    x1, y1 = min(img.shape[1], int(math.ceil(q[:, 0].max())) + 1), min(img.shape[0], int(math.ceil(q[:, 1].max())) + 1)
    if x1 <= x0 or y1 <= y0:
        return
    M[0, 2] -= x0
    M[1, 2] -= y0
    o = cv2.warpAffine(px, M, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR)
    if opacity < 1:
        o = o * opacity
    roi = img[y0:y1, x0:x1]
    roi *= 1 - o[..., 3:]
    roi += o[..., :3]


# ================= clips =================
def folder():
    d = settings.data_dir() / "cuts" / "visuals"
    d.mkdir(parents=True, exist_ok=True)
    return d


def clip_key(scene, pal, size, secs):
    return hashlib.sha1(json.dumps([ENGINE, scene, pal, size, round(secs, 2)], sort_keys=True).encode()).hexdigest()[:20]


def clip(scene, style, size, secs, quality=16, progress=None):
    """The scene as an mp4 of that size and length (kept, so it's only drawn once). Returns the file."""
    size = [int(size[0]) // 2 * 2, int(size[1]) // 2 * 2]
    secs = max(0.1, min(MAX_SEC, secs))
    pal = palette(style)
    out = folder() / f"{clip_key(scene, pal, size, secs)}.mp4"
    with _draw_lock:
        if out.exists():
            os.utime(out)
            return out
        for old in out.parent.glob("*.mp4"):     # clips nobody has used for a month
            if time.time() - old.stat().st_mtime > 30 * 86400:
                old.unlink(missing_ok=True)
        tmp = out.with_suffix(".part.mp4")
        proc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{size[0]}x{size[1]}", "-r", str(FPS), "-i", "pipe:0",
                                 "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(quality), "-g", "10",
                                 "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart", str(tmp)],
                                stdin=subprocess.PIPE, stderr=subprocess.PIPE, **NO_WINDOW)
        try:
            sc, n = Scene(scene, pal, size), max(1, math.ceil(secs * FPS) + 1)
            sc.frame(MAX_SEC * 0.99)            # draws what the frames share, once
            with ThreadPoolExecutor(max_workers=max(1, min(4, (os.cpu_count() or 2) // 2))) as pool:
                for start in range(0, n, 12):
                    for f in pool.map(lambda j: sc.frame(j / FPS).tobytes(), range(start, min(n, start + 12))):
                        proc.stdin.write(f)
                    if progress:
                        progress(min(1.0, (start + 12) / n))
            err = proc.communicate()[1]
        except BaseException:
            proc.kill()
            proc.wait()
            tmp.unlink(missing_ok=True)
            raise
        if proc.returncode:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(err.decode(errors="replace")[-600:])
        tmp.replace(out)
        return out


def still(scene, style, size, t, out):
    """One moment of a scene, as a picture file."""
    import cv2
    ok, data = cv2.imencode(".png", Scene(scene, palette(style), size).frame(t))
    Path(out).write_bytes(data.tobytes())


def stored(scene):
    """True for a scene saved in an edit that can be drawn (someone may have changed the file by hand)."""
    try:
        w, h = scene["size"]
        return 100 <= w <= 4000 and 100 <= h <= 4000 and check_scene(scene, (w, h)) == scene
    except (SceneError, TypeError, KeyError, ValueError):
        return False


def spans(words_data, edit, segs):
    """[(index, start, end, visual)] in output seconds, for the ones that show."""
    words, tl = words_data["words"], graphics.Timeline(segs)
    out = []
    for n, v in enumerate(edit.get("visuals") or []):
        w, u = v.get("word"), v.get("until")
        if not isinstance(w, int) or not 0 <= w < len(words) or not stored(v.get("scene")):
            continue
        u = max(w, min(u if isinstance(u, int) else w, len(words) - 1))
        if not any(i in tl.kept for i in range(w, u + 1)):
            continue
        a = tl.out(words[w]["start"])
        b = min(max(tl.out(words[u]["end"]), a + 0.5), tl.total, a + MAX_SEC)
        if b - a >= 0.1:
            out.append((n, round(a, 3), round(b, 3), v))
    return out


def payload(words_data, edit, segs, style):
    """What the page needs to play them in the live draft."""
    W, H = graphics.FRAMES[graphics.frame_of(edit)]
    pal = palette(style)
    return [{"n": n, "a": a, "b": b, "key": clip_key(v["scene"], pal, live_size((W, H)), b - a)} for n, a, b, v in spans(words_data, edit, segs)]


def live_size(size):
    return [int(size[0] * 0.5) // 2 * 2, int(size[1] * 0.5) // 2 * 2]
