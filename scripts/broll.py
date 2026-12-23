"""✨ Animated B-roll: animations that cover the picture (or float over it) while the voice keeps playing.

edit["visuals"] = [{"id", "v", "template", "title", "word", "until", "emph", "mode", "box", "trim", "seed", "enabled", "params"}]
Anchored to words, so cuts, restored words and closed gaps move them along. CATALOG below is the one list of what
exists: the page's controls, the checks on every save, the AI's instructions and the renders all come from it.

Drawing: editor/broll/scenes.js draws the templates in the studio's page (Three.js and Canvas). For a preview or export
the page draws every frame at full size and sends them here (Job); they're kept as lossless clips and cut.py lays them
over the picture. The "custom" template is drawn in Python instead (scripts/visuals.py), so it needs no page."""
import copy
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

import graphics
import settings
import visuals
import timeline

VERSION = 1          # of the stored definition
ENGINE = 1           # raise it when scenes.js, kit.js, phone3d.js or Three.js change what they draw: old clips are redrawn
MAX_SCENES = 40
MAX_SEC = 30.0
KEEP_DAYS, KEEP_BYTES = 30, 8 * 1024 ** 3
MODES = ("cutaway", "overlay")


class BrollError(ValueError):
    """Something wrong with an animation, in words a person or an AI can act on."""


# ================= the catalog =================
def T(label, n, default="", **k):
    return {"type": "text", "label": label, "max": n, "default": default, **k}


def N(label, lo, hi, default, step=1, **k):
    return {"type": "number", "label": label, "min": lo, "max": hi, "step": step, "default": default, **k}


def C(label, options, default, **k):
    return {"type": "choice", "label": label, "options": list(options), "default": default, **k}


def B(label, default, **k):
    return {"type": "bool", "label": label, "default": default, **k}


def L(label, lo, hi, n, default, **k):
    return {"type": "texts", "label": label, "min": lo, "max": hi, "length": n, "default": default, **k}


def R(label, lo, hi, fields, default, **k):
    return {"type": "rows", "label": label, "min": lo, "max": hi, "fields": fields, "default": default, **k}


LOOK = {
    "accent": {"type": "color", "label": "Color", "default": "", "help": "'#rrggbb', or '' for the style's highlight color"},
    "background": C("Background", ("style", "dark", "light", "neon"), "style", help="neon = neon blue on navy"),
    "motion": C("Motion", ("gentle", "smooth", "snappy"), "smooth"),
}
CATALOG = {
    "phone_scroll": {
        "name": "Phone scrolling", "about": "A 3D phone tilts in and a made-up feed scrolls; a clock can run ahead and a headline lands on the emphasis word.",
        "use": "scrolling, social media, screen time, apps, distraction",
        "params": {"headline": T("Headline", 40, help="lands on the emphasis word; use the words or number said there"), "subline": T("Line above it", 70),
                   "clock": B("Clock", False), "clock_start": N("Clock starts at (hour)", 0, 23, 9), "clock_hours": N("Hours that pass", 0, 24, 3, 0.25),
                   "notifications": N("Notifications", 0, 4, 0), "phone": C("Phone", ("dark", "light", "accent"), "dark"), "screen": C("Screen", ("dark", "light"), "dark"),
                   "look": C("Look", ("3d", "flat"), "3d", help="flat = drawn without 3D"), **LOOK},
        "example": {"headline": "3 hours", "accent": "#168BFF", "motion": "gentle", "clock": True, "notifications": 2}},
    "notifications": {
        "name": "Notification stack", "about": "Made-up notifications pop in one after another; the last one lands on the emphasis word.",
        "use": "interruptions, messages, alerts, busy days, being overwhelmed",
        "params": {"messages": R("Messages", 1, 6, {"app": T("App", 20), "text": T("Message", 60, "New message")},
                                 [{"app": "Messages", "text": "Are you there?"}, {"app": "Calendar", "text": "Meeting in 5 minutes"}, {"app": "Email", "text": "You have 12 new emails"}], help="made-up apps and messages, no real brands"),
                   "stagger": N("Seconds between them", 0.1, 2, 0.5, 0.1), "icon_style": C("Icons", ("square", "round"), "square"), **LOOK},
        "example": {"messages": [{"app": "Messages", "text": "Are you there?"}, {"app": "Calendar", "text": "Meeting in 5 minutes"}], "stagger": 0.4}},
    "clock": {
        "name": "Clock or countdown", "about": "Time runs from start to end (up, or down for a countdown) and stops on the emphasis word.",
        "use": "time passing, deadlines, how long something takes",
        "params": {"start": N("Starts at", 0, 100000, 0, 0.5), "end": N("Ends at", 0, 100000, 3, 0.5), "unit": C("Unit", ("seconds", "minutes", "hours", "days"), "hours"),
                   "label": T("Label", 60), "show": C("Show", ("clock", "ring"), "clock", help="ring = a countdown ring with the number in it"), **LOOK},
        "example": {"start": 10, "end": 0, "unit": "seconds", "show": "ring", "label": "to catch attention"}},
    "stat": {
        "name": "Statistic", "about": "One big number counts up and lands exactly on the emphasis word.",
        "use": "a number, percentage, price or amount said out loud",
        "params": {"value": N("Number", -1e12, 1e12, 80, 0.01), "from": N("Counts from", -1e12, 1e12, 0, 0.01), "decimals": N("Decimals", 0, 3, 0), "prefix": T("Before it", 6, help="for example $"),
                   "suffix": T("After it", 14, "%", keep=True, help="for example % or hours"), "label": T("Label", 80), "count_up": B("Count up", True), **LOOK},
        "example": {"value": 80, "suffix": "%", "label": "of people never finish"}},
    "chart": {
        "name": "Comparison chart", "about": "Bars grow from a visible zero line; one can be highlighted. Only values the person said.",
        "use": "comparing two or more amounts",
        "params": {"title": T("Title", 60), "items": R("Bars", 2, 8, {"label": T("Label", 24, "Item"), "value": N("Value", -1e12, 1e12, 10, 0.01)}, [{"label": "Before", "value": 20}, {"label": "After", "value": 90}]),
                   "prefix": T("Before each value", 6, help="for example $"), "unit": T("Unit", 14, help="for example % or hours"), "kind": C("Bars go", ("columns", "rows"), "columns"),
                   "highlight": N("Highlight bar number (0 = biggest)", 0, 8, 0), **LOOK},
        "example": {"title": "Hours a day", "items": [{"label": "Reading", "value": 0.5}, {"label": "Scrolling", "value": 3}], "unit": "h"}},
    "search": {
        "name": "Search and typing", "about": "A question is typed into a search box, ending on the emphasis word. Nothing is really searched.",
        "use": "questions, looking something up, curiosity",
        "params": {"query": T("Typed text", 70, "how to focus again"), "hint": T("Hint before typing", 30, "Search"), "pace": N("Letters per second", 4, 40, 16),
                   "results": L("Suggestions under it", 0, 3, 50, []), **LOOK},
        "example": {"query": "why can't i stop scrolling", "results": ["why can't i stop scrolling at night"]}},
    "steps": {
        "name": "Process steps", "about": "Two to five steps light up in order, joined by lines; the last one shown lands on the emphasis word.",
        "use": "how-to, a process, a plan, first-then-finally",
        "params": {"title": T("Title", 50), "steps": L("Steps", 2, 5, 60, ["First", "Then", "Done"]), "current": N("Up to step (0 = all)", 0, 5, 0), **LOOK},
        "example": {"steps": ["Put the phone away", "Set a timer", "Start small"]}},
}
CUSTOM = {"name": "Custom scene", "about": "A scene composed from simple layers (see custom_scene_format). Only when no template fits. Cutaway only.",
          "use": "anything drawn that the templates don't cover", "params": {"scene": {"type": "scene", "label": "Scene"}}, "example": None}
ENVELOPE = {
    "template": "one of the templates", "word": "word index it starts on", "until": "last word index it covers",
    "emphasis_word": "word index the main point lands on (a number, usually); default: just before the middle",
    "mode": "cutaway (covers the picture) or overlay (floats over it)",
    "position": "overlay only: {x, y, scale}; x, y 0 to 1 = its center, scale 0.2 to 1.5",
    "trim": "[seconds to start later, seconds to end earlier] (optional)",
    "params": "the template's parameters; leave one out for its default", "seed": "whole number; another one gives a variation",
    "title": "a short name for the timeline", "enabled": "true or false",
}


def public_catalog():
    """For the page and the AI: every template with its parameters, ranges, defaults and an example."""
    return {"scene_version": VERSION, "max_seconds": MAX_SEC, "modes": list(MODES), "templates": {**CATALOG, "custom": CUSTOM}}


# ================= checks =================
def _bad(where, msg):
    raise BrollError(f"{where}: {msg}")


def _num(v, lo, hi, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        _bad(where, "must be a number")
    if not lo <= v <= hi:
        _bad(where, f"must be between {lo:g} and {hi:g}")
    return int(v) if float(v).is_integer() else round(float(v), 4)


def _text(v, n, where, keep=False):
    if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
        v = str(v)
    if not isinstance(v, str):
        _bad(where, "must be text")
    lead = " " if keep and v[:1].isspace() and v.strip() else ""         # " hours" after a number keeps its space
    v = lead + " ".join("".join(c if c.isprintable() else " " for c in v).split())
    if len(v) > n:
        _bad(where, f"is too long ({len(v)} characters; at most {n})")
    return v


def _param(d, v, where):
    t = d["type"]
    if t == "text":
        return _text(v, d["max"], where, d.get("keep", False))
    if t == "number":
        v = _num(v, d["min"], d["max"], where)
        return int(round(v)) if d["step"] == 1 else v
    if t == "choice":
        return v if isinstance(v, str) and v in d["options"] else _bad(where, f"must be one of {', '.join(d['options'])}")
    if t == "bool":
        return v if isinstance(v, bool) else _bad(where, "must be true or false")
    if t == "color":
        return v if isinstance(v, str) and (v == "" or re.fullmatch(r"#[0-9a-fA-F]{6}", v)) else _bad(where, "must be '#rrggbb', or '' for the style's color")
    if not isinstance(v, list) or not d["min"] <= len(v) <= d["max"]:
        _bad(where, f"must be a list of {d['min']} to {d['max']}")
    if t == "texts":
        out = [_text(x, d["length"], f"{where} {k + 1}") for k, x in enumerate(v)]
        return out if all(out) else _bad(where, "has an empty line")
    out = []
    for k, row in enumerate(v):
        if not isinstance(row, dict):
            _bad(f"{where} {k + 1}", "must be an object")
        extra = set(row) - set(d["fields"])
        if extra:
            _bad(f"{where} {k + 1}", f"unknown field(s) {', '.join(sorted(map(str, extra)))}")
        out.append({f: _param(fd, row.get(f, fd["default"]), f"{where} {k + 1} {f}") for f, fd in d["fields"].items()})
    return out


def check_params(template, raw, frame):
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        _bad("params", "must be an object")
    if template == "custom":
        if set(raw) - {"scene"}:
            _bad("params", "a custom animation takes only: scene")
        s = raw.get("scene")
        size = s.get("size") if isinstance(s, dict) else None      # a saved scene keeps the shape it was designed for
        if not (isinstance(size, list) and size in [list(f) for f in graphics.FRAMES.values()]):
            size = frame
        try:
            return {"scene": visuals.check_scene(s, size)}
        except visuals.SceneError as e:
            _bad("scene", str(e))
    if not isinstance(template, str) or template not in CATALOG:
        _bad("template", f"{template!r} isn't one of {', '.join([*CATALOG, 'custom'])}")
    ps = CATALOG[template]["params"]
    extra = set(raw) - set(ps)
    if extra:
        _bad("params", f"unknown for {template}: {', '.join(sorted(map(str, extra)))}. Allowed: {', '.join(ps)}")
    return {k: _param(d, raw[k], k) if raw.get(k) is not None else copy.deepcopy(d["default"]) for k, d in ps.items()}


FIELDS = {"part", "id", "v", "template", "title", "word", "until", "emph", "mode", "box", "trim", "seed", "enabled", "params"}


def check(raw, n_words, frame):
    """A clean copy of one stored animation, or BrollError."""
    if not isinstance(raw, dict):
        _bad("animation", "must be an object")
    extra = set(raw) - FIELDS
    if extra:
        _bad("animation", f"unknown field(s): {', '.join(sorted(map(str, extra)))}")
    if raw.get("v", VERSION) != VERSION:
        _bad("scene_version", f"must be {VERSION}; this one was made by another version of the studio")

    def word(k):
        v = raw.get(k)
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v < n_words:
            _bad(k, f"must be a word index from 0 to {n_words - 1}")
        return v
    w, u = word("word"), word("until")
    if u < w:
        _bad("until", "must be the same word or later than the first word")
    emph = None if raw.get("emph") is None else word("emph")
    part = timeline.part_of(raw)
    if part and not 0 <= part[0] <= part[1] < n_words:
        part = None
    if emph is not None and not (part or [w])[0] <= emph <= (part or [w, u])[1]:
        _bad("emphasis word", f"must be one of the words it covers ({w} to {u})")
    t, mode = raw.get("template"), raw.get("mode") or "cutaway"
    if mode not in MODES:
        _bad("mode", "must be cutaway or overlay")
    if t == "custom" and mode == "overlay":
        _bad("mode", "a custom scene can only be a cutaway")
    box = raw.get("box") or {}
    if not isinstance(box, dict) or set(box) - {"x", "y", "scale"}:
        _bad("position", "takes x, y and scale")
    trim = raw.get("trim") or [0, 0]
    if not isinstance(trim, list) or len(trim) != 2:
        _bad("trim", "must be [seconds off the start, seconds off the end]")
    if not isinstance(raw.get("enabled", True), bool):
        _bad("enabled", "must be true or false")
    params = check_params(t, raw.get("params"), frame)
    i = raw.get("id")
    return {"id": i if isinstance(i, str) and re.fullmatch(r"b[0-9a-f]{8}", i) else None, "v": VERSION, "template": t,
            "title": _text(raw.get("title") or (CUSTOM if t == "custom" else CATALOG[t])["name"], 60, "title"), "word": w, "until": u, "emph": emph, "mode": mode,
            "box": {"x": _num(box.get("x", .5), 0, 1, "position x"), "y": _num(box.get("y", .5), 0, 1, "position y"), "scale": _num(box.get("scale", .6), .2, 1.5, "position scale")},
            "trim": [_num(x, 0, MAX_SEC, "trim") for x in trim], "seed": int(_num(raw.get("seed", 1), 0, 2 ** 31 - 1, "seed")),
            "enabled": raw.get("enabled", True), "params": params, **({"part": part} if part else {})}


def clash(items, one, skip=None):
    """The enabled cutaway that covers some of the same words as `one`, or None. Overlays may sit on anything."""
    if one.get("mode", "cutaway") != "cutaway" or not one.get("enabled", True):
        return None
    for v in items:
        if (v is not one and isinstance(v, dict) and v.get("id") != skip and v.get("mode", "cutaway") == "cutaway" and v.get("enabled", True)
                and isinstance(v.get("word"), int) and isinstance(v.get("until"), int) and v["word"] <= one["until"] and one["word"] <= v["until"]):
            return v
    return None


def clash_text(v):
    return (f"“{v.get('title') or 'Another animation'}” ({v.get('id')}) already covers words {v['word']} to {v['until']}. "
            "Pick other words, remove or change that one, or make this an overlay.")


def new_id(taken):
    while True:
        i = "b" + secrets.token_hex(4)
        if i not in taken:
            return i


def accept(words, new, old, segs):
    """Check what a save or a plan did to the animations, and give new ones an id. Changes `new`; raises BrollError.
    Ones that didn't change are left exactly as they are, so an odd old entry never blocks other edits."""
    items = new.get("visuals")
    if items is None:
        new["visuals"] = []
        return
    if not isinstance(items, list) or len(items) > MAX_SCENES:
        _bad("animations", f"a video can have at most {MAX_SCENES}")
    before = {v["id"]: v for v in old.get("visuals") or [] if isinstance(v, dict) and isinstance(v.get("id"), str)}
    same = [v for v in old.get("visuals") or [] if v in items]
    frame, taken, changed = graphics.FRAMES[graphics.frame_of(new)], set(), []
    for k, raw in enumerate(items):
        if raw in same and (not isinstance(raw, dict) or raw.get("id") not in taken):
            taken.add(raw.get("id") if isinstance(raw, dict) else None)
            continue
        v = check(raw, len(words["words"]), frame)
        if v["id"] is None or v["id"] in taken:
            v["id"] = new_id(taken | set(before) | {x.get("id") for x in items if isinstance(x, dict)})
        taken.add(v["id"])
        items[k] = v
        changed.append(v)
    for v in changed:
        c = clash(items, v)
        if c:
            _bad(v["title"], clash_text(c))
        r = resolve(v, words["words"], graphics.Timeline(segs), 30.0, clip=False)
        if r and r["b"] - r["a"] > MAX_SEC + 0.05:
            _bad(v["title"], f"covers {r['b'] - r['a']:.0f} seconds; the longest is {MAX_SEC:.0f}. Pick fewer words")


# ================= when it plays =================
def resolve(v, words, tl, fps, clip=True):
    """Where one animation sits in the finished video, or None when nothing of it is left.
    From the start of its first kept word to the end of its last, in edited time. {a, b (seconds), f0, f1 (frames, end
    not included), emph (frame, counted from f0)}. For one piece of a sliced one, also skip (frames before it) and
    frames (of the whole one); emph is then counted from the start of the whole one."""
    part = timeline.part_of(v)
    if part:
        r = resolve({**{k: x for k, x in v.items() if k != "part"}, "word": part[0], "until": part[1]}, words, tl, fps, clip)
        if not r or not any(i in tl.kept for i in range(v["word"], v["until"] + 1)):
            return None
        a = r["a"] if v["word"] == part[0] else tl.out(words[v["word"]]["start"])
        b = r["b"] if v["until"] == part[1] else tl.out(words[v["until"] + 1]["start"])
        f0, f1 = (max(r["f0"], min(r["f1"], int(math.floor(x * fps + .5)))) for x in (a, b))
        return {"a": a, "b": b, "f0": f0, "f1": f1, "emph": r["emph"], "skip": f0 - r["f0"], "frames": r["f1"] - r["f0"]} if f1 > f0 else None
    kept = [i for i in range(v["word"], v["until"] + 1) if i in tl.kept]
    if not kept or not v.get("enabled", True):
        return None
    a, b = tl.out(words[kept[0]]["start"]), tl.out(words[kept[-1]]["end"])
    t0, t1 = v.get("trim") or (0, 0)
    if b - a - t0 - t1 >= 0.2:
        a, b = a + t0, b - t1
    b = min(b, tl.total)
    if clip:
        b = min(b, a + MAX_SEC)
    f0, f1 = int(math.floor(a * fps + .5)), min(int(math.floor(b * fps + .5)), int(math.floor(tl.total * fps + .5)))
    if f1 <= f0:
        return None
    e = v.get("emph")
    at = tl.out(words[e]["start"]) if e in kept else a + (b - a) * .42      # its word was cut: a natural spot instead
    return {"a": a, "b": b, "f0": f0, "f1": f1, "emph": max(0, min(f1 - f0 - 1, int(math.floor(at * fps + .5)) - f0))}


def context(edit, style):
    """What a scene needs to know about the video around it: the style's colors and fonts, and where captions sit."""
    p = visuals.palette(style)
    c, (_, h) = style["captions"], graphics.dims(style)
    cap = {"y": round(float(edit["captionY"] if edit.get("captionY") is not None else c["y"]), 4), "h": round(c["size"] * 1.6 / h, 4)} if edit.get("captions", True) else None
    return {"colors": {k: p[k] for k in ("accent", "accent2", "ink", "paper", "panel")}, "title": p["title"], "body": p["body"], "cap": cap}


def is_flat(v, flat):
    """Drawn without 3D: chosen for this animation, or for this whole render because 3D isn't available."""
    return bool(flat) and v["template"] == "phone_scroll" and v["params"].get("look") == "3d"


def items(words_data, edit, segs, fps, size, style, flat=False):
    """Every animation that shows, resolved for one output (size and frame rate), with the key of its clip."""
    words, tl, ctx, frame = words_data["words"], graphics.Timeline(segs), context(edit, style), graphics.FRAMES[graphics.frame_of(edit)]
    out = []
    for n, raw in enumerate(edit.get("visuals") or []):
        try:
            v = check(raw, len(words), frame)
        except BrollError:
            continue            # a file changed by hand, or from a newer studio: leave it out rather than stop the video
        r = resolve(v, words, tl, fps)
        if not r:
            continue
        nf, fl = r.get("frames", r["f1"] - r["f0"]), is_flat(v, flat)
        draw = {"template": v["template"], "mode": v["mode"], "box": v["box"] if v["mode"] == "overlay" else None, "seed": v["seed"], "params": v["params"]}
        key = hashlib.sha1(json.dumps([ENGINE, visuals.ENGINE, v["v"], draw, fl, ctx, list(size), fps, nf, r["emph"]], sort_keys=True).encode()).hexdigest()[:24]
        out.append({**r, "n": n, "id": v["id"], "title": v["title"], "frames": nf, "fps": fps, "w": size[0], "h": size[1], "flat": fl,
                    "browser": v["template"] != "custom", "entry": draw, "ctx": ctx, "key": key})
    return sorted(out, key=lambda i: (i["entry"]["mode"] == "overlay", i["n"]))     # overlays on top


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
        super().__init__(f"The animation {names} isn't drawn yet for this video size. Open this project in Short Form Studio and click "
                         "✨ Prepare animations (or render from there), then try again.")


def ready(todo):
    """[(item, file)]: draws the ones Python can draw; raises Missing for the ones the studio's page has to draw."""
    lost = [i for i in todo if i["browser"] and not asset(i)]
    if lost:
        raise Missing(lost)
    out = []
    for i in todo:
        f = asset(i)
        if not f:
            if i["entry"]["template"] == "transition":
                import transitions
                out.append((i, transitions.draw_flat(i)))
                continue
            f = folder() / f"{i['key']}.mkv"
            job = Job(i)
            try:
                sc = visuals.Scene(i["entry"]["params"]["scene"], _pal(i["ctx"]), (i["w"], i["h"]))
                for fr in sc.frames(i["frames"], i["fps"]):
                    job.push_bgr(fr)
                f = job.finish()
            except BaseException:
                job.cancel()
                raise
        os.utime(f)
        out.append((i, f))
    return out


def _pal(ctx):
    return {**ctx["colors"], "white": "#ffffff", "black": "#000000", "title": ctx["title"], "body": ctx["body"]}


JOBS, _jobs_lock = {}, threading.Lock()
IDLE_SEC, MAX_JOBS, MAX_BODY = 90, 2, 40 * 1024 * 1024


class Job:
    """One clip being drawn: frames come in order and go straight to FFmpeg; nothing is kept in memory. The clip only gets
    its real name once every frame is in, so a half-drawn one is never used."""

    def __init__(self, item):
        need = item["frames"] * item["w"] * item["h"] * 1.5 + 300 * 1024 ** 2
        free = shutil.disk_usage(folder()).free
        if free < need:
            raise BrollError(f"Not enough disk space to draw “{item['title']}”: it needs about {need / 1024 ** 3:.1f} GB free and there's {free / 1024 ** 3:.1f} GB. "
                             "Free some space, or clear old animation clips in ⚙ Settings.")
        self.item, self.token, self.next, self.last, self.used, self.state = item, secrets.token_hex(16), 0, -1, time.time(), "open"
        self.size = item["w"] * item["h"] * 4
        self.tmp = folder() / f"{item['key']}.{self.token[:8]}.part.mkv"
        self.lock, self.proc = threading.Lock(), None

    def _start(self, fmt):
        i = self.item
        self.proc = subprocess.Popen(
            ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", fmt, "-s", f"{i['w']}x{i['h']}", "-r", str(i["fps"]), "-i", "pipe:0",
             "-c:v", "ffv1", "-level", "3", "-slices", "12", "-pix_fmt", "bgra" if i["entry"]["mode"] == "overlay" else "bgr0", str(self.tmp)],
            stdin=subprocess.PIPE, stderr=subprocess.PIPE, **visuals.NO_WINDOW)

    def push_bgr(self, frame):
        if not self.proc:
            self._start("bgr24")
        self.proc.stdin.write(frame)
        self.next += 1

    def push(self, first, data):
        """RGBA frames from the page, starting at frame `first`."""
        with self.lock:
            if self.state != "open":
                raise BrollError("That drawing job has ended.")
            n = len(data) // self.size
            if not n or len(data) != n * self.size:
                raise BrollError("Those frames aren't the right size.")
            if first + n == self.next and first == self.last:
                return self.next            # the page sent it twice because the answer got lost
            if first != self.next:
                raise BrollError(f"Frames arrived out of order: expected {self.next}, got {first}.")
            if self.next + n > self.item["frames"]:
                raise BrollError("Too many frames.")
            if not self.proc:
                self._start("rgba")
            try:
                self.proc.stdin.write(data)
            except OSError:
                raise BrollError("Couldn't save the animation (is the disk full?). " + self.proc.stderr.read().decode(errors="replace")[-200:])
            self.last = first
            self.next += n
            self.used = time.time()
            return self.next

    def finish(self):
        with self.lock:
            if self.state != "open":
                raise BrollError("That drawing job has ended.")
            if self.next != self.item["frames"]:
                raise BrollError(f"Only {self.next} of {self.item['frames']} frames arrived.")
            err = self.proc.communicate()[1]
            if self.proc.returncode or not self.tmp.is_file():
                self.state = "failed"
                self.tmp.unlink(missing_ok=True)
                raise BrollError("Couldn't save the animation: " + err.decode(errors="replace")[-300:])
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
            raise BrollError("Animations are already being drawn, maybe in another tab. Wait for that to finish, then try again.")
        job = Job(item)
        JOBS[job.token] = job
    t = threading.Timer(IDLE_SEC + 5, sweep)
    t.daemon = True
    t.start()
    return job


def job(token):
    j = JOBS.get(token)
    if not j or j.state != "open":
        raise BrollError("That drawing job has ended. Start again.")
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
