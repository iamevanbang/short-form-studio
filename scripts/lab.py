"""🧪 Render Lab: short 3D clips the person's own AI writes for them, on this computer.

Nothing is ready-made. A request goes to the AI assistant chosen in ⚙ Settings (Claude Code or Codex, with the person's own
account); it answers with a small Three.js program, a title and a list of sound cues. The page runs the program in a sealed
frame (editor/lab), checks that it draws, and only then asks to keep it.

A clip is one file, <projects folder>/renders/<id>.json, and never changes afterwards: an edit makes a new clip ("parent" says
from which). So a clip that's on a video, or in its history, always stays what it was. Clip code is never run by Python."""
import base64
import functools
import hashlib
import json
import math
import os
import re
import secrets
import time
from pathlib import Path

import contentskills
import graphics
import settings

SECONDS = (3, 5, 7)
# The looks a clip can be made in. Each has a reference sheet (a picture) and written notes in scripts/lab_styles. They go to the AI
# with a request; the page shows the sheet, or the part of it that was picked, to say
# what a choice looks like: "parts" and "moves" in styles.json say where on the sheet (1670 x 941) each one is.
SHEETS = Path(__file__).resolve().parent / "lab_styles"
STYLES = json.loads((SHEETS / "styles.json").read_text(encoding="utf-8"))
TYPES = json.loads((SHEETS / "types.json").read_text(encoding="utf-8"))      # what a clip can be: a title, a name tag, a big number...
# With "My video's look" there is no sheet, so these are its animations.
MOVES = [{"id": i, "name": n, "css": i, "guide": g} for i, n, g in (
    ("slide", "Slide In", "it moves in from the side, eases out and settles"), ("pop", "Pop In", "each piece pops up from nothing past its size and settles"),
    ("scale", "Scale Up", "it grows smoothly from small to full size"), ("bounce", "Bounce", "it drops in and bounces two or three times"),
    ("reveal", "Reveal", "a moving edge wipes across and uncovers it"), ("fade", "Fade In", "it fades in while drifting gently toward the viewer"))]
MAX_CODE = 80_000
MAX_SOUNDS = 24
MAX_REQUEST = 2000
ID = re.compile(r"r[0-9a-f]{12}")
COLORS = ("accent", "accent2", "ink", "paper", "panel")


class LabError(ValueError):
    """Something wrong with a clip, in words a person or an AI can act on."""


def folder():
    d = settings.data_dir() / "renders"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ================= kept clips =================
@functools.lru_cache(maxsize=256)
def _read(path, _stamp):
    try:
        with open(path, encoding="utf-8") as f:
            c = json.load(f)
        return {**check(c), **{k: c.get(k) for k in ("id", "made", "parent", "hidden", "by")}}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def load(i):
    """One clip, or None. Don't change what it returns."""
    if not isinstance(i, str) or not ID.fullmatch(i):
        return None
    f = folder() / f"{i}.json"
    try:
        return _read(str(f), f.stat().st_mtime_ns)
    except OSError:
        return None


def mark(clip):
    """Changes when what the clip draws would."""
    return hashlib.sha1(json.dumps([clip[k] for k in ("code", "seconds", "clear", "seed", "colors", "fonts")], sort_keys=True).encode()).hexdigest()


def styles():
    """What the page needs to offer the choices and sketch them. "colors" of a tone: what each of the style's own colors turns into."""
    return [{"id": k, "name": s["name"], "about": s["about"], "colors": {c: s["colors"][c] for c in ("paper", "accent", "accent2")}, "parts": s["parts"], "clean": s.get("clean", {}),
             "tones": [{"id": t["id"], "name": t["name"], "map": t["map"]} for t in s["tones"]], "moves": [{x: m[x] for x in ("id", "name", "css", "box")} for m in s["moves"]]}
            for k, s in STYLES.items()]


def types():
    return {"types": [{k: v for k, v in t.items() if k != "guide"} for t in TYPES], "moves": [{k: m[k] for k in ("id", "name", "css")} for m in MOVES]}


def _pick(things, i):
    return next((x for x in things if x["id"] == i), None)


def picks(style, c):
    """The type, color variation and animation chosen for a clip, or "" for each that isn't one we know."""
    s = STYLES.get(style)
    return {"type": c.get("type") if _pick(TYPES, c.get("type")) else "",
            "tone": c.get("tone") if s and (c.get("tone") == "video" or _pick(s["tones"], c.get("tone"))) else "",
            "move": c.get("move") if _pick(s["moves"] if s else MOVES, c.get("move")) else ""}


def recolor(style, tone, video):
    """{one of the style's colors: what it becomes} for a color variation. "video" takes the video's own two main colors."""
    s = STYLES[style]
    if tone == "video":
        v = look(video)["colors"]
        return {s["colors"]["accent"]: v["accent"], s["colors"]["accent2"]: v["accent2"]} if style != "neo-brutalism" else {s["colors"]["accent"]: v["accent"]}
    return (_pick(s["tones"], tone) or {"map": {}})["map"]


def filled(t, fields):
    """The words typed into a type's boxes, as [(label, words)], or LabError when a needed one is empty."""
    out, fields = [], fields if isinstance(fields, dict) else {}
    for f in t["fields"]:
        v = str(fields.get(f["id"]) or "").strip()[:f["max"]]
        if not f.get("lines"):
            v = re.sub(r"\s+", " ", v)
        if f.get("options") and v not in f["options"]:
            v = f["options"][0]
        if f.get("need") and not v:
            raise LabError(f"Fill in “{f['label']}” first.")
        if v:
            out.append((f["label"], "; ".join(x.strip() for x in v.splitlines() if x.strip())))
    return out


def public(c, code=False):
    return {k: v for k, v in c.items() if code or k != "code"}


def listing():
    """Everything in My renders, newest first."""
    all_ = [c for c in (load(f.stem) for f in folder().glob("r*.json")) if c and not c["hidden"]]
    return [public(c) for c in sorted(all_, key=lambda c: -(c["made"] or 0))]


def check(c):
    """The parts of a clip that matter, cleaned, or LabError."""
    if not isinstance(c, dict):
        raise LabError("That isn't a clip.")
    code = c.get("code")
    if not isinstance(code, str) or not code.strip():
        raise LabError("The clip has no code.")
    if len(code) > MAX_CODE:
        raise LabError(f"The code is too long ({len(code)} characters; the most is {MAX_CODE}).")
    if "export default" not in code:
        raise LabError('The code must have one "export default function create(...)".')
    if re.search(r"^\s*import\b|\bimport\s*\(", code, re.M):
        raise LabError("The code can't import anything: THREE and the helpers are handed to the function.")
    if c.get("seconds") not in SECONDS:
        raise LabError("A clip is 3, 5 or 7 seconds long.")
    colors, fonts = c.get("colors") or {}, c.get("fonts") or {}
    if not all(re.fullmatch(r"#[0-9a-fA-F]{6}", str(colors.get(k))) for k in COLORS):
        raise LabError("The clip's colors aren't right.")
    if not all(re.fullmatch(r"[\w-]+\.ttf", str(fonts.get(k))) for k in ("title", "body")):
        raise LabError("The clip's fonts aren't right.")
    return {"title": re.sub(r"\s+", " ", str(c.get("title") or "")).strip()[:60] or "Untitled render", "request": str(c.get("request") or "")[:MAX_REQUEST],
            "seconds": c["seconds"], "clear": c.get("clear") is True, "style": c.get("style") if c.get("style") in STYLES else "", **picks(c.get("style"), c), "sounds": sounds(c.get("sounds"), c["seconds"]), "code": code,
            "seed": 1, "colors": {k: colors[k] for k in COLORS}, "fonts": {k: fonts[k] for k in ("title", "body")}}


def sounds(raw, seconds):
    names, out = {s["id"] for s in contentskills.sfx_catalog()}, []
    for s in raw if isinstance(raw, list) else []:
        if not isinstance(s, dict) or s.get("name") not in names:
            continue
        at, gain = s.get("at"), s.get("gain", 0)
        if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in (at, gain)) or not 0 <= at < seconds:
            continue
        out.append({"name": s["name"], "at": round(float(at), 3), "gain": round(max(-18.0, min(6.0, float(gain))), 1)})
    return sorted(out, key=lambda s: s["at"])[:MAX_SOUNDS]


def save(raw, thumb, parent=None, by=None):
    """Keep a clip the page has checked. Returns it as kept."""
    c = check(raw)
    m = re.fullmatch(r"data:image/jpeg;base64,([A-Za-z0-9+/=]+)", thumb or "")
    pic = base64.b64decode(m[1]) if m else b""
    if not pic.startswith(b"\xff\xd8\xff") or len(pic) > 400_000:
        raise LabError("The clip's picture didn't arrive.")
    c = {"id": "r" + secrets.token_hex(6), "made": time.time(), "parent": parent if load(parent) else None, "hidden": False, "by": str(by or "")[:40], **c}
    d = folder()
    (d / f"{c['id']}.jpg").write_bytes(pic)
    _write(d / f"{c['id']}.json", c)
    return c


def _write(f, c):
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)


def hide(i, hidden=True):
    """Out of My renders. The file stays, because a video or its history may use it."""
    c = load(i)
    if not c:
        raise LabError("That render isn't here any more.")
    _write(folder() / f"{i}.json", {**c, "hidden": bool(hidden)})


# ================= asking for one =================
def look(style):
    """The video's colors and fonts, as a clip gets them. Kept with the clip, so it stays as it was when it was made."""
    c = style["captions"]
    paper, ink = c.get("edge") or "#101114", c["color"]
    if _lum(paper) > 90:       # a light edge color makes a poor backdrop for the style's light text
        paper = "#101114"
    if _lum(ink) < 120:
        ink = "#ffffff"
    return {"colors": {"accent": c["highlight"], "accent2": c.get("emphasis") or c["highlight"], "ink": ink, "paper": paper, "panel": _mix(paper, c["highlight"], .16)},
            "fonts": {"title": style["hook"]["font"], "body": style["list"]["font"]}}


def _rgb(h):
    return tuple(int(h[k:k + 2], 16) for k in (1, 3, 5))


def _lum(h):
    r, g, b = _rgb(h)
    return .3 * r + .59 * g + .11 * b


def _mix(a, b, f):
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * f) for x, y in zip(_rgb(a), _rgb(b)))


def _swap(s, new):
    return re.sub(r"#[0-9a-f]{6}", lambda m: new.get(m[0], m[0]), s)


GUIDE = """You write one short 3D motion clip in Three.js (r170) for a video editor. Do not run commands, open files or browse. The clip
runs in a sealed player: no page, no DOM, no network, no files, no imports, no loaders, no eval. Everything you need is handed to you.

Reply with exactly two fenced blocks and nothing else:
1. ```json with {"title": "a short name", "sounds": [{"name": "whoosh", "at": 0.4, "gain": 0}]}
2. ```js with the clip:

export default function create({ THREE, scene, camera, renderer, width, height, seconds, clear, colors, rand, ease, step, clamp, lerp, text, picture, rounded, plate, dot }) {
  // build everything once here
  return t => { /* place everything for time t, in seconds from 0 to `seconds` */ };
}

HOW IT WORKS
- Frames are drawn in any order, some twice. The update function must work out every position, rotation, scale, opacity and color from t
  alone: never add to a value, never keep state between calls, no clocks, no requestAnimationFrame, no physics steps.
- The scene is measured in units: the picture is `width` x `height` units at z = 0, centered on 0,0 (x right, y up, z toward the viewer). The
  short side is always 10 units: a vertical video is 10 x 17.8, a wide one 17.8 x 10, a square one 10 x 10. The same clip must look right in all three:
  lay things out from width and height, and never let anything important leave the picture.
- `camera` is a perspective camera looking straight at 0,0,0. You may move it: set its position and call camera.lookAt every frame.
- There is already a soft studio reflection (scene.environment) for metal, glass and glossy materials. Add your own lights: usually one
  directional light with castShadow and a larger shadow camera, a colored rim light, a little ambient light. Shadows are switched on.
- colors: { accent, accent2, ink, paper, panel } from the person's video style. Use them unless the request names other colors.
- rand() gives repeatable random numbers. Call it only while building, never in the update function.
- step(t, from, to, 'out' | 'in' | 'inOut' | 'back' | 'elastic' | 'bounce' | 'linear') goes 0 to 1 between two times. ease.* are the same curves.
- text('Hello', { size, color, font: 'title' | 'body', maxWidth, align, italic, spacing, gradient: [top, ..., bottom], outline: color, outlineWidth }) returns a mesh with crisp text; size is the letter height in units, mesh.size is { w, h },
  mesh.setText('new words') changes it, its material is transparent so you can fade material.opacity. Emoji are allowed. For a number that counts up, call
  setText in the update function.
- picture(w, h, (c, w, h) => { ...canvas 2D painting in units... }) returns a texture, for screens, labels, icons and patterns; texture.repaint(fn) repaints it.
- rounded(w, h, depth, radius) returns a centered rounded slab geometry: cards, phones, buttons, tiles.
- plate(w, h, depth, { cut, lean, bevel, corners: 'all' | 'diagonal' }) returns a centered angular slab geometry with cut-off corners, leaning right by `lean`
  units; geometry.userData.outline holds its outline points (Vector3, z 0) for edge lines. Lines are always 1 pixel wide in WebGL: for thicker ones use thin meshes or TubeGeometry.
- Text is a flat mesh: put it a little in front of the surface it belongs to (depth / 2 + 0.03 or more) and add it as that mesh's child so they move together.
  Before placing text on something, compare mesh.size with the surface and make it smaller if it doesn't fit: text must never stick out of its card or the picture.
- dot() returns a soft white round texture for particles and glows; tint it with the material's color, usually with THREE.AdditiveBlending and depthWrite: false.

HOW IT SHOULD LOOK
- Real 3D with depth: thickness, light, shadow, perspective, layers in front of and behind each other. Not flat shapes facing the camera.
- Polished motion design: one clear idea, a strong first half second, eased moves with overlap and small settles, something always alive, a
  composed final second that holds. Big, readable, high contrast; it's watched on a phone. Few words, large.
- Readable on a phone: the main words at least 0.9 units high, usually much more, second lines at least 0.45. A bar, tag, badge, button or card in a vertical
  video is about 9 units wide in its final pose; if words don't fit at that size, make the piece taller and break the line rather than shrinking them.
- It has to draw fast: at most about 150 meshes and 6000 particles (use InstancedMesh or Points for many copies), lights with shadows: one, no postprocessing, no shaders over 100 steps.
- Show only what the person asked for. No real brand names or logos, no invented facts or figures, no realistic people.
- If they ask for something this can't do (filmed footage, a real person's likeness), don't make something else: reply with one or two plain
  sentences and no code blocks."""


def prompt(body, video):
    """(text for the AI, the clip's fixed parts, its style's reference sheet or None). video: the edit's caption style.
    body: {request, type, fields, style, tone, move, seconds, clear, sound, shape, from, problem}."""
    want = str(body.get("request") or "").strip()[:MAX_REQUEST]
    if body.get("seconds") not in SECONDS:
        raise LabError("Pick 3, 5 or 7 seconds.")
    old = load(body.get("from")) if body.get("from") else None
    if body.get("from") and not old:
        raise LabError("The render you're editing isn't on this computer any more.")
    st = body.get("style") if body.get("style") in STYLES else ""
    pick = picks(st, {**body, "type": old["type"]} if old else body)
    kind = _pick(TYPES, pick["type"])
    words = filled(kind, body.get("fields")) if kind and not old else []
    changed = [n for n, x, y in (("the style", old["style"], st), ("the colors", old["tone"], pick["tone"]), ("the animation", old["move"], pick["move"]), ("the length", old["seconds"], body["seconds"]),
                                 ("the background", old["clear"], body.get("clear") is True), ("the sound", bool(old["sounds"]), body.get("sound") is True)) if x != y] if old else []
    if not want and not words:
        if not changed:
            raise LabError("Say what should change, or change one of the choices." if old else "Describe the clip you want first.")
        want = f"Change {', '.join(changed)} as set above. Nothing else."
    if words:
        want = f"{kind['name']}. " + ". ".join(f"{a}: {b}" for a, b in words) + (f". {want}" if want else "")
        want = want[:MAX_REQUEST]
    base = {"seconds": body["seconds"], "clear": body.get("clear") is True, "request": want, **look(video)}
    base.update(style=st, **pick)
    new = recolor(st, pick["tone"], video) if st else {}
    if old and old["style"] == st and old["tone"] == pick["tone"]:
        base.update({k: old[k] for k in ("colors", "fonts")})
    elif st:
        base.update(colors={k: new.get(v, v) for k, v in STYLES[st]["colors"].items()}, fonts=dict(STYLES[st]["fonts"]))
    fw, fh = graphics.FRAMES.get(body.get("shape"), graphics.FRAMES["9:16"])
    out = [GUIDE, "", "THIS CLIP", f"- Length: {base['seconds']} seconds.", f"- Mainly for a {fw}x{fh} video.",
           "- Background: see-through. It floats over a person talking, so leave scene.background empty, add no backdrop, floor or fog that fills the picture, and keep to a compact subject with clear edges."
           if base["clear"] else "- Background: it covers the whole picture, so design a full background with depth.",
           f"- Colors: {json.dumps(base['colors'])}"]
    if st:
        out += ["", f"THE STYLE: {STYLES[st]['name']}", "The attached picture is this style's reference sheet (if you can't see one, go by these notes). Take its look from it: colors, "
                "shapes, materials, edges, light, lettering, depth. Match it closely enough that the clip clearly belongs to that sheet. Never copy the sheet's "
                "layout, its words, names, numbers or logo, or show several of its pieces at once: build only what the request asks for.",
                *(f"- {_swap(g, new)}" for g in STYLES[st]["guide"])]
        if new:
            tone = _pick(STYLES[st]["tones"], pick["tone"])
            out += [f"- COLOR VARIATION{': ' + tone['name'] if tone else ''}. This clip is not in the sheet's own colors: " + ", ".join(f"{a} on the sheet becomes {b}" for a, b in new.items())
                    + ". The color values above are already changed. Where the notes or the sheet show an old color by name or picture, use the new one, for glows, gradients and light too."]
            if tone and tone.get("note"):
                out.append(f"- Material: {tone['note']}.")
        out += ["If the request names other colors, use those in this style.", ""]
    if kind:
        out += ["", f"WHAT TO MAKE: a {kind['name'].lower()}, and only that. {kind['guide']}", "Show exactly the words and numbers given in the request, spelled the same, and no others."]
    move = _pick(STYLES[st]["moves"] if st else MOVES, pick["move"])
    if move:
        out += ["", f"HOW IT ANIMATES: {move['name']}. " + move["guide"][0].upper() + move["guide"][1:] + ". This is the main move of the clip and must be easy to recognise; build the rest of the motion around it.", ""]
    if body.get("sound"):
        out += ["- Sound: yes. List a few sounds (usually 2 to 8), each timed to the moment something lands, appears or moves. gain is extra loudness in dB (-18 to 6, usually 0). Only these names:",
                *(f"  {s['id']}: {s['description']} ({s['seconds']}s)" for s in contentskills.sfx_catalog())]
    else:
        out.append('- Sound: none. "sounds" must be [].')
    if old:
        out += ["", "You made this clip before. Change it as asked and keep everything else as it is. Send the whole clip again, not only the changes.",
                *([f"These choices are different now, follow THIS CLIP and the notes above for them: {', '.join(changed)}."] if changed else []),
                f"It was made for this request: {json.dumps(old['request'], ensure_ascii=False)}", f"Its length was {old['seconds']} seconds. Its sounds: {json.dumps(old['sounds'])}",
                "```js", old["code"], "```"]
    p = body.get("problem")
    if isinstance(p, dict) and isinstance(p.get("code"), str):
        out += ["", "Your last answer didn't pass the player's check. Fix it and send both blocks again.", f"The problem: {str(p.get('error'))[:800]}", "```js", p["code"][:MAX_CODE], "```"]
    out += ["", "THE CHANGE TO MAKE:" if old else "THE REQUEST:", want]
    return "\n".join(out), base, SHEETS / f"{st}.webp" if st else None


def parse(reply, base, sound):
    """(clip, "") from the AI's reply, or (None, its words) when it answered in words."""
    js = re.findall(r"```(?:js|javascript|jsx|ts)\s*\n(.*?)```", reply, re.S)
    if not js:
        return None, reply.strip()[:1500]
    m, meta = re.search(r"```json\s*\n(.*?)```", reply, re.S), {}
    try:
        meta = json.loads(m[1]) if m else {}
    except ValueError:
        pass
    meta = meta if isinstance(meta, dict) else {}
    return {**base, "title": str(meta.get("title") or base["request"])[:60], "sounds": sounds(meta.get("sounds"), base["seconds"]) if sound else [], "code": max(js, key=len).strip()}, ""
