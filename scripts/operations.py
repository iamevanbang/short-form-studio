"""Editing operations: the one validated way for an AI assistant (or an imported editing plan) to change a video.

Every operation checks its fields against the transcript and the studio's own lists (effects, sounds, styles,
graphics, notes), then changes a COPY of the edit. A plan runs its operations in order on that copy: if any one is
invalid, nothing is applied. The server (editor/server.py, /api/plan) adds the version check, the History snapshot
and the activity log, and saves. Every route in (the studio page, an imported plan, an assistant calling the API) shares these
exact rules; OPS is also the place to generate MCP tool definitions from, if that's added later.

Words are addressed by index and phrases by id, as in <name>.words.json. Overlays (hook titles, stats, lists) and
effects are addressed by their position in edit["graphics"] / edit["effects"], as get_project returns them.
"""
import copy
import re

import cleanup
import broll
import graphics
import timeline
import visuals

SCHEMA_VERSION = "1.0"
MAX_OPS = 200
MAX_TEXT = 200


class PlanError(ValueError):
    pass


# ---------------- field checks ----------------

class Ctx:
    """What a plan is checked against: the transcript, the edit being built, and the studio's lists."""

    def __init__(self, words_data, edit, effects=(), sounds=(), styles=()):
        self.words = words_data["words"]
        self.phrases = {ph["id"]: ph for ph in words_data["phrases"]}
        self.words_data = words_data
        self.edit = edit
        self.effects, self.sounds, self.styles = set(effects), set(sounds), set(styles)


def _int(v, what):
    # AIs often quote ids ("3", "#3") or write 3.0: same number, so accept it
    if isinstance(v, str) and re.fullmatch(r"\s*#?\d+\s*", v):
        v = int(v.strip().lstrip("#"))
    elif isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, bool) or not isinstance(v, int):
        raise PlanError(f"{what} must be a whole number, got {v!r}")
    return v


def _num(v, what, lo, hi):
    if isinstance(v, str) and re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", v):
        v = float(v)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise PlanError(f"{what} must be a number, got {v!r}")
    if not lo <= v <= hi:
        raise PlanError(f"{what} must be between {lo} and {hi}, got {v}")
    return float(v)


def _text(v, what, empty=False):
    if not isinstance(v, str) or (not empty and not v.strip()):
        raise PlanError(f"{what} must be text")
    if len(v) > MAX_TEXT:
        raise PlanError(f"{what} is longer than {MAX_TEXT} characters")
    return v.strip()


def word(ctx, v, what="word"):
    v = _int(v, what)
    if not 0 <= v < len(ctx.words):
        raise PlanError(f"{what} {v} doesn't exist: word indexes run 0 to {len(ctx.words) - 1}")
    return v


def words(ctx, v, what="words"):
    if not isinstance(v, list) or not v:
        raise PlanError(f"{what} must be a non-empty list of word indexes")
    return sorted({word(ctx, x, what[:-1] if what.endswith('s') else what) for x in v})


def phrase(ctx, v, what="phrase"):
    v = _int(v, what)
    if v not in ctx.phrases:
        raise PlanError(f"{what} {v} doesn't exist: phrase ids are {min(ctx.phrases)} to {max(ctx.phrases)}")
    return v


def overlay(ctx, v, what="overlay"):
    v = _int(v, what)
    if not 0 <= v < len(ctx.edit["graphics"]):
        raise PlanError(f"{what} {v} doesn't exist: this video has {len(ctx.edit['graphics'])} overlay(s)")
    return v


def until(ctx, v, start):
    if v is None:
        return None
    v = word(ctx, v, "until")
    if v < start:
        raise PlanError(f"until ({v}) must be the same word or later than where it starts ({start})")
    return v


def _known(fields, op):
    extra = set(op) - set(fields) - {"op"}
    if extra:
        raise PlanError(f"unknown field(s): {', '.join(sorted(extra))}")


def _quote(ctx, a, b=None):
    b = a if b is None else b
    t = " ".join(ctx.words[i]["w"] for i in range(a, b + 1))
    return f"“{t[:60]}{'…' if len(t) > 60 else ''}”"


def _toggle(lst, v, on):
    if on and v not in lst:
        lst.append(v)
    if not on and v in lst:
        lst.remove(v)


# ---------------- operations ----------------
# Each: fn(ctx, op) -> one plain-English line. Changes ctx.edit in place (ctx.edit is the plan's working copy).

def op_remove_words(ctx, op):
    ws = words(ctx, op.get("words"))
    for i in ws:
        _toggle(ctx.edit["cutWords"], i, True)
    return f"Cut {len(ws)} word(s): {', '.join(_quote(ctx, i) for i in ws[:6])}{' …' if len(ws) > 6 else ''}"


def op_restore_words(ctx, op):
    ws = words(ctx, op.get("words"))
    for i in ws:
        _toggle(ctx.edit["cutWords"], i, False)
        if i in timeline.gone(ctx.words, ctx.edit):
            timeline.restore(ctx.words, ctx.edit, ctx.words[i]["start"], ctx.words[i]["end"])
    return f"Put back {len(ws)} word(s)"


def op_remove_phrase(ctx, op):
    p = phrase(ctx, op.get("phrase"))
    _toggle(ctx.edit["cutPhrases"], p, True)
    return f"Cut phrase #{p}: “{ctx.phrases[p]['text'][:60]}”"


def op_restore_phrase(ctx, op):
    p = phrase(ctx, op.get("phrase"))
    _toggle(ctx.edit["cutPhrases"], p, False)
    ws = ctx.phrases[p]["words"]
    if set(ws) & timeline.gone(ctx.words, ctx.edit):
        timeline.restore(ctx.words, ctx.edit, ctx.words[ws[0]]["start"], ctx.words[ws[-1]]["end"])
    return f"Put back phrase #{p}"


def _cleanup(ctx, kinds):
    found = [s for s in cleanup.suggest(ctx.words_data, ctx.edit) if s["kind"] in kinds]
    auto = ctx.edit.setdefault("autoCuts", [])
    for s in found:
        if s["kind"] == "retake":
            _toggle(ctx.edit["cutPhrases"], s["phrase"], True)
        else:
            for i in s["words"]:
                _toggle(ctx.edit["cutWords"], i, True)
        auto.append(s)
    return found


def op_remove_filler_words(ctx, op):
    found = _cleanup(ctx, {"filler", "stutter"})
    return f"Clean up: cut {len(found)} filler word(s) and stutter(s)" if found else "Clean up: no filler words found"


def op_remove_repeated_phrases(ctx, op):
    found = _cleanup(ctx, {"retake"})
    return (f"Clean up: cut {len(found)} restarted line(s), keeping the later take" if found
            else "Clean up: no restarted lines found")


def op_set_zoom(ctx, op):
    p = phrase(ctx, op.get("phrase"))
    z = _num(op.get("zoom"), "zoom", 1.0, 2.0)
    if z == 1.0:
        ctx.edit["zoom"].pop(str(p), None)
    else:
        ctx.edit["zoom"][str(p)] = round(z, 2)
    return f"Zoom phrase #{p} to {z:.2f}×"


def op_set_crop_position(ctx, op):
    if "x" in op:
        ctx.edit["cropX"] = _num(op["x"], "x", 0, 1)
    if "y" in op:
        ctx.edit["cropY"] = _num(op["y"], "y", 0, 1)
    if "x" not in op and "y" not in op:
        raise PlanError("give x and/or y (0 to 1)")
    return f"Frame the shot at x {ctx.edit['cropX']:.2f}, y {ctx.edit['cropY']:.2f}"


FRAME_WORDS = {"9:16": "a vertical 9:16 short", "16:9": "a wide 16:9 video", "1:1": "a square 1:1 video"}


def op_set_frame(ctx, op):
    f = op.get("frame")
    if f not in FRAME_WORDS:
        raise PlanError("frame must be '9:16' (vertical short), '16:9' (wide video) or '1:1' (square)")
    ctx.edit["frame"] = f
    return f"Make it {FRAME_WORDS[f]}"


def op_set_fill(ctx, op):
    f = op.get("fill")
    if f not in ("crop", "blur"):
        raise PlanError("fill must be 'crop' or 'blur'")
    ctx.edit["fill"] = f
    return "Show the whole shot on blurred sides" if f == "blur" else "Crop the shot to fill the frame"


def op_set_also_export(ctx, op):
    fs = op.get("frames")
    if not isinstance(fs, list) or any(f not in FRAME_WORDS for f in fs):
        raise PlanError("frames must be a list of '9:16', '16:9' and/or '1:1'")
    ctx.edit["alsoExport"] = [f for f in FRAME_WORDS if f in fs]
    return ("Also export " + ", ".join(FRAME_WORDS[f] for f in ctx.edit["alsoExport"])) if fs else "Export one shape only"


def op_set_captions(ctx, op):
    on = op.get("on")
    if not isinstance(on, bool):
        raise PlanError("on must be true or false")
    ctx.edit["captions"] = on
    return "Turn running captions " + ("on" if on else "off")


def op_fix_caption_word(ctx, op):
    i = word(ctx, op.get("word"))
    t = _text(op.get("text"), "text")
    if " " in t:
        raise PlanError("text must be one word: this only changes how a caption spells a word, not what was said")
    ctx.edit["fixes"][str(i)] = t
    return f"Caption spelling: {_quote(ctx, i)} → “{t}”"


def op_emphasize_word(ctx, op):
    i = word(ctx, op.get("word"))
    on = op.get("on", True)
    if not isinstance(on, bool):
        raise PlanError("on must be true or false")
    _toggle(ctx.edit["emph"], i, on)
    return f"{'Emphasize' if on else 'Stop emphasizing'} {_quote(ctx, i)} in the captions"


def _lines(ctx, v):
    if not isinstance(v, list) or not 1 <= len(v) <= 4:
        raise PlanError("lines must be a list of 1 to 4 {text, word} lines")
    out = []
    for n, ln in enumerate(v):
        if not isinstance(ln, dict):
            raise PlanError(f"line {n + 1} must be {{text, word}}")
        extra = set(ln) - {"text", "word", "size"}
        if extra:
            raise PlanError(f"line {n + 1}: unknown field(s) {', '.join(sorted(extra))}")
        item = {"text": _text(ln.get("text"), f"line {n + 1} text"), "word": word(ctx, ln.get("word"), f"line {n + 1} word")}
        size = ln.get("size", "xl" if n == 0 else "md")
        if size not in ("xl", "lg", "md"):
            raise PlanError(f"line {n + 1} size must be xl, lg or md")
        item["size"] = size
        out.append(item)
    return out


def op_add_hook_title(ctx, op):
    _known({"lines", "until"}, op)
    lines = _lines(ctx, op.get("lines"))
    g = {"type": "hook", "lines": lines}
    u = until(ctx, op.get("until"), min(l["word"] for l in lines))
    if u is not None:
        g["until"] = u
    ctx.edit["graphics"].append(g)
    return f"Add hook title “{' / '.join(l['text'] for l in lines)}” at {_quote(ctx, lines[0]['word'])}"


def op_add_stat_overlay(ctx, op):
    _known({"text", "word", "until"}, op)
    w = word(ctx, op.get("word"))
    g = {"type": "stat", "text": _text(op.get("text"), "text"), "word": w}
    u = until(ctx, op.get("until"), w)
    if u is not None:
        g["until"] = u
    ctx.edit["graphics"].append(g)
    return f"Add stat “{g['text']}” at {_quote(ctx, w)}"


def op_add_list_overlay(ctx, op):
    _known({"heading", "word", "items", "until"}, op)
    w = word(ctx, op.get("word"))
    items = op.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= 8:
        raise PlanError("items must be a list of 1 to 8 {text, word}")
    its = []
    for n, it in enumerate(items):
        if not isinstance(it, dict) or set(it) - {"text", "word"}:
            raise PlanError(f"item {n + 1} must be {{text, word}}")
        iw = word(ctx, it.get("word"), f"item {n + 1} word")
        if iw < w:
            raise PlanError(f"item {n + 1} appears before the list's heading")
        its.append({"text": _text(it.get("text"), f"item {n + 1} text"), "word": iw})
    g = {"type": "list", "heading": _text(op.get("heading", ""), "heading", empty=True), "word": w, "items": its}
    u = until(ctx, op.get("until"), max(i["word"] for i in its))
    if u is not None:
        g["until"] = u
    ctx.edit["graphics"].append(g)
    return f"Add list “{g['heading'] or its[0]['text']}” with {len(its)} item(s) at {_quote(ctx, w)}"


def op_update_overlay_text(ctx, op):
    _known({"overlay", "text", "heading", "lines", "items"}, op)
    k = overlay(ctx, op.get("overlay"))
    g = ctx.edit["graphics"][k]
    if g["type"] == "hook" and "lines" in op:
        g["lines"] = _lines(ctx, op["lines"])
    elif g["type"] == "stat" and "text" in op:
        g["text"] = _text(op["text"], "text")
    elif g["type"] == "list" and ("heading" in op or "items" in op):
        if "heading" in op:
            g["heading"] = _text(op["heading"], "heading", empty=True)
        if "items" in op:
            tmp = {"heading": g["heading"], "word": g["word"], "items": op["items"]}
            op_add_list_overlay(ctx, {"op": "x", **tmp})
            g["items"] = ctx.edit["graphics"].pop()["items"]
    else:
        raise PlanError(f"overlay {k} is a {g['type']}: hooks take lines, stats take text, lists take heading/items")
    return f"Change the text of overlay {k} ({g['type']})"


def op_remove_overlay(ctx, op):
    k = overlay(ctx, op.get("overlay"))
    g = ctx.edit["graphics"].pop(k)
    return f"Remove overlay {k} ({g['type']}). Later overlays move up one number."


def op_set_overlay_timing(ctx, op):
    _known({"overlay", "word", "until"}, op)
    k = overlay(ctx, op.get("overlay"))
    g = ctx.edit["graphics"][k]
    if "word" in op:
        w = word(ctx, op["word"])
        if g["type"] == "hook":
            shift = w - min(l["word"] for l in g["lines"])
            g["lines"] = [{**l, "word": word(ctx, l["word"] + shift, "a hook line's word")} for l in g["lines"]]
        else:
            shift = w - g["word"]
            g["word"] = w
            if g["type"] == "list":
                g["items"] = [{**i, "word": word(ctx, i["word"] + shift, "a list item's word")} for i in g["items"]]
    if "until" in op:
        start = min(l["word"] for l in g["lines"]) if g["type"] == "hook" else g["word"]
        if op["until"] is None:
            g.pop("until", None)
        else:
            g["until"] = until(ctx, op["until"], start)
    if "word" not in op and "until" not in op:
        raise PlanError("give word and/or until")
    return f"Retime overlay {k} ({g['type']})"


def op_set_overlay_position(ctx, op):
    k = overlay(ctx, op.get("overlay"))
    g = ctx.edit["graphics"][k]
    g["dx"] = _num(op.get("dx", 0), "dx", -0.5, 0.5)
    g["dy"] = _num(op.get("dy", 0), "dy", -0.5, 0.5)
    return f"Move overlay {k} ({g['type']})"


def op_set_overlay_sound(ctx, op):
    k = overlay(ctx, op.get("overlay"))
    s = op.get("sound")
    g = ctx.edit["graphics"][k]
    if s == "auto":
        g.pop("sound", None)
    elif s == "none" or s in ctx.sounds:
        g["sound"] = s
    else:
        raise PlanError(f"sound {s!r} isn't one of the studio's sounds (see the list of sounds), 'auto' or 'none'")
    return f"Sound for overlay {k}: {s}"


def op_set_sound_timing(ctx, op):
    k = overlay(ctx, op.get("overlay"))
    sh = _num(op.get("shift"), "shift", -2, 2)
    g = ctx.edit["graphics"][k]
    if abs(sh) < 0.01:
        g.pop("soundShift", None)
    else:
        g["soundShift"] = round(sh, 2)
    return f"Shift overlay {k}'s sound by {sh:+.2f} s"


def op_apply_visual_effect(ctx, op):
    _known({"effect", "word", "until", "amount"}, op)
    fx = op.get("effect")
    if fx not in ctx.effects:
        raise PlanError(f"effect {fx!r} isn't one of the studio's effects (see the list of available effects)")
    w = word(ctx, op.get("word"))
    e = {"fx": fx, "word": w, "amount": _num(op.get("amount", 0.8), "amount", 0.1, 1.0)}
    u = until(ctx, op.get("until"), w)
    if u is not None:
        e["until"] = u
    ctx.edit["effects"].append(e)
    return f"Add effect {fx} at {_quote(ctx, w)}"


def op_remove_visual_effect(ctx, op):
    k = _int(op.get("effect_index"), "effect_index")
    if not 0 <= k < len(ctx.edit["effects"]):
        raise PlanError(f"effect_index {k} doesn't exist: this video has {len(ctx.edit['effects'])} effect(s)")
    e = ctx.edit["effects"].pop(k)
    return f"Remove effect {e['fx']}. Later effects move up one number."


def op_apply_style(ctx, op):
    s = op.get("style")
    if s not in ctx.styles:
        raise PlanError(f"style {s!r} doesn't exist (see the list of styles)")
    ctx.edit["style"] = s
    return f"Use style {s}"


def op_resolve_note(ctx, op):
    _known({"note", "status", "reply"}, op)
    nid = op.get("note")
    note = next((n for n in ctx.edit.get("notes", []) if n.get("id") == nid), None)
    if note is None:
        raise PlanError(f"note {nid!r} doesn't exist")
    st = op.get("status")
    if st not in ("done", "question"):
        raise PlanError("status must be 'done' or 'question'")
    note["status"] = st
    note["reply"] = _text(op.get("reply"), "reply")
    return f"Note {nid}: {'done' if st == 'done' else 'question'}: {note['reply'][:80]}"


def _fields(**f):
    return f


def _broll(ctx, op):
    i = op.get("broll")
    k = next((k for k, v in enumerate(ctx.edit["visuals"]) if isinstance(v, dict) and v.get("id") == i and i), None)
    if k is None:
        have = ", ".join(str(v.get("id")) for v in ctx.edit["visuals"] if isinstance(v, dict)) or "none"
        raise PlanError(f"animation {i!r} doesn't exist. On this video: {have}")
    return k


def _broll_check(ctx, v, skip=None):
    try:
        v = broll.check(v, len(ctx.words), graphics.FRAMES[graphics.frame_of(ctx.edit)])
    except broll.BrollError as e:
        raise PlanError(str(e))
    c = broll.clash(ctx.edit["visuals"], v, skip)
    if c:
        raise PlanError(broll.clash_text(c))
    return v


BROLL_FIELDS = {"template": "template", "title": "title", "word": "word", "until": "until", "emphasis_word": "emph", "mode": "mode", "position": "box", "seed": "seed", "enabled": "enabled", "trim": "trim"}


def _broll_set(ctx, op, v):
    if op.get("scene_version", broll.VERSION) != broll.VERSION:
        raise PlanError(f"scene_version must be {broll.VERSION}")
    if op.get("template") is not None and op["template"] != v.get("template"):
        v["params"] = {}
    for k, f in BROLL_FIELDS.items():
        if op.get(k) is not None:
            v[f] = _int(op[k], k) if k in ("word", "until", "emphasis_word", "seed") else {**(v.get("box") or {}), **op[k]} if k == "position" and isinstance(op[k], dict) else op[k]
    if op.get("params") is not None:
        if not isinstance(op["params"], dict):
            raise PlanError("params must be an object")
        v["params"] = {**(v.get("params") or {}), **op["params"]}
    return v


def op_add_broll(ctx, op):
    v = _broll_check(ctx, _broll_set(ctx, op, {}))
    v["id"] = broll.new_id({x.get("id") for x in ctx.edit["visuals"] if isinstance(x, dict)})
    ctx.edit["visuals"].append(v)
    return f"Add the animation “{v['title']}” over {_quote(ctx, v['word'], v['until'])}"


def op_update_broll(ctx, op):
    k = _broll(ctx, op)
    old = copy.deepcopy(ctx.edit["visuals"][k])
    v = _broll_set(ctx, op, copy.deepcopy(old))
    if op.get("emphasis_word") is None and isinstance(v.get("emph"), int) and not v["word"] <= v["emph"] <= v["until"]:
        v["emph"] = None
    v = ctx.edit["visuals"][k] = _broll_check(ctx, v, old["id"])
    return f"Change the animation “{v['title']}” over {_quote(ctx, v['word'], v['until'])}"


def op_duplicate_broll(ctx, op):
    old = ctx.edit["visuals"][_broll(ctx, op)]
    v = {**copy.deepcopy(old), "id": None, "word": word(ctx, op["word"]), "until": word(ctx, op["until"], "until"), "emph": None}
    v = _broll_check(ctx, _broll_set(ctx, {k: op[k] for k in ("emphasis_word",) if k in op}, v))
    v["id"] = broll.new_id({x.get("id") for x in ctx.edit["visuals"] if isinstance(x, dict)})
    ctx.edit["visuals"].append(v)
    return f"Copy the animation “{v['title']}” to {_quote(ctx, v['word'], v['until'])}"


def op_remove_broll(ctx, op):
    v = ctx.edit["visuals"].pop(_broll(ctx, op))
    return f"Remove the animation “{v.get('title', 'Animation')}”"


# name: (fn, description, fields {name: description}, required, destructive)
OPS = {
    "remove_words": (op_remove_words, "Cut words from the video.", _fields(words="list of word indexes"), ["words"], False),
    "restore_words": (op_restore_words, "Put cut words back.", _fields(words="list of word indexes"), ["words"], False),
    "remove_phrase": (op_remove_phrase, "Cut a whole phrase.", _fields(phrase="phrase id"), ["phrase"], False),
    "restore_phrase": (op_restore_phrase, "Put a cut phrase back.", _fields(phrase="phrase id"), ["phrase"], False),
    "remove_filler_words": (op_remove_filler_words, "Cut filler sounds (um, uh, you know,) and stutters, like ✨ Clean up.", {}, [], False),
    "remove_repeated_phrases": (op_remove_repeated_phrases, "Cut restarted lines, keeping the later take.", {}, [], False),
    "set_zoom": (op_set_zoom, "Punch in on a phrase (1 = no zoom, up to 2).", _fields(phrase="phrase id", zoom="1.0 to 2.0"), ["phrase", "zoom"], False),
    "set_frame": (op_set_frame, "The video's shape: '9:16' vertical short, '16:9' wide video or '1:1' square. Cuts, captions and titles are kept and re-placed.", _fields(frame="'9:16', '16:9' or '1:1'"), ["frame"], False),
    "set_fill": (op_set_fill, "When the take's shape differs from the frame's: 'crop' it to fill the frame, or 'blur' to show the whole shot on a blurred copy of itself.", _fields(fill="'crop' or 'blur'"), ["fill"], False),
    "set_also_export": (op_set_also_export, "Other shapes the final export also makes from the same edit (each its own file).", _fields(frames="list of '9:16', '16:9', '1:1'; [] for none"), ["frames"], False),
    "set_crop_position": (op_set_crop_position, "Where the frame sits in the shot.", _fields(x="0 (left) to 1 (right)", y="0 (top) to 1 (bottom), matters when zoomed"), [], False),
    "set_captions": (op_set_captions, "Turn the running word-by-word captions on or off.", _fields(on="true or false"), ["on"], False),
    "fix_caption_word": (op_fix_caption_word, "Change how one word is spelled in the captions (not what was said).", _fields(word="word index", text="the spelling"), ["word", "text"], False),
    "emphasize_word": (op_emphasize_word, "Show a word bigger, in the emphasis color, in the captions.", _fields(word="word index", on="true (default) or false"), ["word"], False),
    "add_hook_title": (op_add_hook_title, "Add a hook title (1-4 big lines), each line appearing on its word. Hides captions while on screen.", _fields(lines="[{text, word, size: xl|lg|md}]", until="word index it clears after (optional)"), ["lines"], False),
    "add_stat_overlay": (op_add_stat_overlay, "Add a big number or short stat on a word.", _fields(text="the stat", word="word index", until="word index (optional)"), ["text", "word"], False),
    "add_list_overlay": (op_add_list_overlay, "Add a list: a heading, then items appearing on their words.", _fields(heading="heading text", word="word index for the heading", items="[{text, word}]", until="word index (optional)"), ["word", "items"], False),
    "update_overlay_text": (op_update_overlay_text, "Change an overlay's text.", _fields(overlay="overlay index", text="stat text", heading="list heading", lines="hook lines", items="list items"), ["overlay"], False),
    "remove_overlay": (op_remove_overlay, "Remove an overlay.", _fields(overlay="overlay index"), ["overlay"], True),
    "set_overlay_timing": (op_set_overlay_timing, "Move when an overlay appears (word) and clears (until; null = end of its phrase).", _fields(overlay="overlay index", word="word index", until="word index or null"), ["overlay"], False),
    "set_overlay_position": (op_set_overlay_position, "Nudge an overlay on screen.", _fields(overlay="overlay index", dx="-0.5 to 0.5 of the width", dy="-0.5 to 0.5 of the height"), ["overlay"], False),
    "set_overlay_sound": (op_set_overlay_sound, "Pick the sound effect an overlay plays, 'auto' for the default, or 'none'.", _fields(overlay="overlay index", sound="sound id, 'auto' or 'none'"), ["overlay", "sound"], False),
    "set_sound_timing": (op_set_sound_timing, "Shift an overlay's sound earlier or later.", _fields(overlay="overlay index", shift="seconds, -2 to 2"), ["overlay", "shift"], False),
    "apply_visual_effect": (op_apply_visual_effect, "Add a video effect on a word. Use sparingly, with a reason.", _fields(effect="effect id", word="word index", until="word index (optional)", amount="0.1 to 1 (default 0.8)"), ["effect", "word"], False),
    "remove_visual_effect": (op_remove_visual_effect, "Remove an effect.", _fields(effect_index="effect index"), ["effect_index"], True),
    "add_animated_broll": (op_add_broll, "Cover the picture (or float over it) with an animation while these words are said; the voice and captions carry on. Templates and their params: animated_broll.", _fields(**broll.ENVELOPE, scene_version="1 (optional)", reason="why it helps here, one short sentence (shown to the person)"), ["template", "word", "until"], False),
    "update_animated_broll": (op_update_broll, "Change an animation; send only what changes.", _fields(broll="its id", **broll.ENVELOPE, scene_version="1 (optional)", reason="optional"), ["broll"], False),
    "duplicate_animated_broll": (op_duplicate_broll, "Use the same animation on other words too.", _fields(broll="its id", word="word index", until="word index", emphasis_word="word index (optional)"), ["broll", "word", "until"], False),
    "remove_animated_broll": (op_remove_broll, "Remove an animation.", _fields(broll="its id"), ["broll"], True),
    "apply_style": (op_apply_style, "Use a saved style for captions and titles.", _fields(style="style id"), ["style"], False),
    "resolve_note": (op_resolve_note, "Answer a note from the person: done (with a short reply) or a question.", _fields(note="note id", status="done or question", reply="text"), ["note", "status", "reply"], False),
}


def schema():
    """What get_plan_schema / the copied AI request show: every operation and its fields."""
    return {"schema_version": SCHEMA_VERSION,
            "plan": {"schema_version": SCHEMA_VERSION, "base_version": "the edit's current version",
                     "description": "one line", "operations": "[{op, ...fields}]"},
            "operations": {name: {"description": d, "fields": f, "required": r, "destructive": x}
                           for name, (_, d, f, r, x) in OPS.items()},
            "animated_broll": broll.public_catalog(), "custom_scene_format": visuals.GUIDE}


def run_plan(plan, words_data, edit, effects=(), sounds=(), styles=()):
    """Check a plan and build the edit it would make. Returns (new_edit, summary_lines, errors).
    new_edit is None when there are errors; the original edit is never changed."""
    errors = []
    if not isinstance(plan, dict):
        return None, [], ["The plan must be a JSON object."]
    unknown = set(plan) - {"schema_version", "base_version", "description", "operations", "project"}
    if unknown:
        errors.append(f"Unknown plan field(s): {', '.join(sorted(unknown))}")
    if str(plan.get("schema_version", SCHEMA_VERSION)) != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}")
    ops = plan.get("operations")
    if not isinstance(ops, list) or not ops:
        errors.append("operations must be a non-empty list")
        return None, [], errors
    if len(ops) > MAX_OPS:
        return None, [], errors + [f"A plan can have at most {MAX_OPS} operations"]
    ctx = Ctx(words_data, copy.deepcopy(edit), effects, sounds, styles)
    for k in ("cutWords", "cutPhrases", "graphics", "effects", "notes", "emph", "visuals"):
        ctx.edit.setdefault(k, [])
    for k in ("zoom", "fixes"):
        ctx.edit.setdefault(k, {})
    summary = []
    for n, op in enumerate(ops, 1):
        name = op.get("op") if isinstance(op, dict) else None
        if name not in OPS:
            errors.append(f"Operation {n}: {name!r} isn't a supported operation")
            continue
        fn, _, fields, required, _ = OPS[name]
        missing = [f for f in required if f not in op]
        try:
            if missing:
                raise PlanError(f"missing {', '.join(missing)}")
            _known(fields, op)
            summary.append(fn(ctx, op))
        except PlanError as e:
            errors.append(f"Operation {n} ({name}): {e}")
    if errors:
        return None, summary, errors
    return ctx.edit, summary, []
