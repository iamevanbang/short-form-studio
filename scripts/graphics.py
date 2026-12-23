"""Captions + motion text, drawn in a saved style (styles/<id>.json, built from a reference
video), written as an ASS subtitle file that ffmpeg burns in. Everything is anchored to word
indexes, so it follows the cuts.

Graphics in edit.json ("graphics": [...]):
  {"type": "hook", "lines": [{"text": "POST", "word": 0, "size": "xl"},
                             {"text": "EVERYTHING", "word": 1, "size": "md"}], "until": 6}
  {"type": "stat", "text": "5X", "word": 5, "until": 8}
  {"type": "list", "heading": "For every Reel:", "word": 9,
   "items": [{"text": "1. Trial Reel", "word": 14}], "until": 60}
"word" = when it appears (that word's start); "until" = it clears after that word ends
(default: end of the phrase it starts in). Hook/stat hide the running captions.
Optional "dx"/"dy" (fractions of the frame) = where the user dragged it.
Optional "look" = this one's own font, size and colors (see LOOKS below).
"""
import copy
import json
import re
import struct
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import settings as studio_settings  # noqa: E402  (graphics.settings() below is the style settings)
import timeline
STYLES = None


def _repoint():
    global STYLES
    STYLES = studio_settings.data_dir() / "styles"


studio_settings.on_change(_repoint)
FONTS = ROOT / "fonts"
# The frame a project is drawn in. Styles are written for 9:16 (1080x1920 pixels); for a wide project
# style_for() converts them (and a style's optional "wide": {...} block fine-tunes the result).
FRAMES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}
FRAME_NAMES = {"9:16": "vertical", "16:9": "wide", "1:1": "square"}   # also each frame's style block and file tag
DEFAULT_FRAME = "9:16"
GAP_BREAK = 0.25
POP = r"\fscx40\fscy40\alpha&HFF&\t(0,120,\alpha&H00&\fscx110\fscy110)\t(120,220,\fscx100\fscy100)"

FALLBACK_STYLE = {
    "id": "basic", "name": "Basic", "status": "ready", "notes": "", "sheets": [], "reference": "",
    "captions": {"font": "Poppins-Bold.ttf", "size": 84, "color": "#FFFFFF", "highlight": "#FFE14D", "outline": 6,
                 "shadow": 3, "y": 0.52, "uppercase": True, "maxWords": 3, "maxChars": 16,
                 "wordBox": False, "wordBoxColor": "#7C3AED",       # colored box behind the spoken word
                 "lineBox": False, "lineBoxColor": "#000000", "lineBoxOpacity": 55,  # box behind the caption
                 "emphasis": "#FF8A3D", "emphasisScale": 1.25, "edge": "#000000"},     # words you mark "emphasize"
    "hook": {"font": "Poppins-ExtraBold.ttf", "sizes": {"xl": 330, "lg": 230, "md": 150}, "color": "#FFFFFF",
             "outline": 11, "shadow": 6, "y": 410, "edge": "#000000"},
    "stat": {"size": 480, "y": 1220},
    "list": {"font": "Poppins-Bold.ttf", "headingSize": 116, "itemSize": 96, "color": "#FFFFFF", "outline": 6,
             "shadow": 4, "headingY": 250, "itemX": 120, "itemY": 375, "itemGap": 100, "edge": "#101010"},
}


# ---------------- styles ----------------
def settings():
    f = STYLES / "settings.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def list_styles():
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(STYLES.glob("*.json")) if p.name != "settings.json"]


def load_style(style_id=None):
    """A style with every field filled (missing fields fall back to the basic look)."""
    sid = style_id or settings().get("defaultStyle")
    f = STYLES / f"{sid}.json"
    if not f.exists():  # a deleted style: use the default instead
        sid = settings().get("defaultStyle")
        f = STYLES / f"{sid}.json"
    data = json.loads(f.read_text(encoding="utf-8")) if sid and f.exists() else {}
    style = copy.deepcopy(FALLBACK_STYLE)
    for k, v in data.items():
        if isinstance(v, dict) and isinstance(style.get(k), dict):
            style[k].update(v)
        else:
            style[k] = v
    return style


def frame_of(edit):
    """The project's frame: "9:16" (vertical short), "16:9" (wide) or "1:1" (square). Old projects have none: vertical."""
    f = (edit or {}).get("frame")
    return f if f in FRAMES else DEFAULT_FRAME


def dims(style):
    """Frame width and height in pixels that this (converted) style draws in."""
    w, h = style.get("frameSize") or FRAMES[DEFAULT_FRAME]
    return int(w), int(h)


def _merge(base, extra):
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            base[k].update(v)
        elif k in base:
            base[k] = v
    return base


def for_frame(style, frame):
    """The style ready to draw in this frame. 9:16 = as written. Other frames are sized by the frame's height
    (a title filling 17% of a phone screen's height fills 17% of a wide one's).
    16:9: captions get longer lines and sit in the lower third, lists keep their share of the width.
    1:1: the same width as a phone screen, so running text shrinks less and lines stay as long.
    Then the style's block for that frame ("wide" or "square") wins."""
    s = copy.deepcopy(style)
    frame = frame if frame in FRAMES else DEFAULT_FRAME
    s["frame"], s["frameSize"] = frame, list(FRAMES[frame])
    if frame == "9:16":
        return s
    W, H = FRAMES[frame]
    k, kx = H / 1920, W / 1080
    r = lambda v, f=k: round(v * f, 1)
    c, hk, st, ls = s["captions"], s["hook"], s["stat"], s["list"]
    if frame == "16:9":
        t, kh = k * 1.3, k  # running text a touch bigger than a straight scale: wide screens are watched further away
        c.update(y=0.84, maxWords=max(int(c["maxWords"]) * 2, 5), maxChars=max(int(c["maxChars"]) * 2, 28))
        ls["headingAlign"] = "left"
    else:  # 1:1
        t, kh = 0.8, 0.8
        c.update(y=0.8)
    c.update(size=round(c["size"] * t), outline=r(c["outline"]), shadow=r(c["shadow"]))
    hk.update(sizes={n: round(v * kh) for n, v in hk["sizes"].items()}, outline=r(hk["outline"]),
              shadow=r(hk["shadow"]), y=round(hk["y"] * k))
    st.update(size=round(st["size"] * k), y=round(st["y"] * k))
    ls.update(headingSize=round(ls["headingSize"] * t), itemSize=round(ls["itemSize"] * t),
              outline=r(ls["outline"]), shadow=r(ls["shadow"]), headingY=round(ls["headingY"] * k),
              itemY=round(ls["headingY"] * k + (ls["itemY"] - ls["headingY"]) * t),
              itemGap=round(ls["itemGap"] * t), itemX=round(ls["itemX"] * kx))
    own = style.get(FRAME_NAMES[frame])
    own = own if isinstance(own, dict) else {}
    for part in ("captions", "hook", "stat", "list"):
        if isinstance(own.get(part), dict):
            _merge(s[part], own[part])
    return s


def style_for(edit):
    """The project's style, converted for the project's frame. Use this for anything drawn on a video."""
    s = for_frame(load_style((edit or {}).get("style")), frame_of(edit))
    look = (edit or {}).get("look")
    return with_look(s, "captions", look.get("captions")) if isinstance(look, dict) else s


# ---------------- a text's own look (the bar under the video) ----------------
# A look is {"font", "scale", "color", "highlight", "edge"}, any of them left out = the style's.
#   edit["look"]["captions"]        every caption of this video
#   edit["capLook"]["<phrase id>"]  one phrase's captions
#   graphics[n]["look"]             one title, stat or list
# "scale" is a multiple of the style's size, so it means the same in every shape.
LOOKS = {"captions": ("font", "scale", "color", "highlight", "edge"), "hook": ("font", "scale", "color", "edge"),
         "list": ("font", "scale", "color", "edge")}
SCALE = (0.3, 3.0)


def clean_look(look, part):
    """Only what we know, and only values that are safe to draw with. Anything else falls back to the style."""
    out = {}
    for k in LOOKS[part] if isinstance(look, dict) else ():
        v = look.get(k)
        if k == "font":
            if isinstance(v, str) and re.fullmatch(r"[\w-]+\.ttf", v) and (FONTS / v).is_file():
                out[k] = v
        elif k == "scale":
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v != 1:
                out[k] = min(SCALE[1], max(SCALE[0], float(v)))
        elif isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            out[k] = v
    return out


def with_look(style, part, look):
    """The style with one part ("captions", "hook" for titles and stats, "list") redrawn in this look."""
    look = clean_look(look, part)
    if not look:
        return style
    s = {**style, part: copy.deepcopy(style[part])}
    p, z = s[part], look.pop("scale", 1)
    p.update(look)
    p["outline"], p["shadow"] = round(p["outline"] * z, 1), round(p["shadow"] * z, 1)
    if part == "captions":
        p["size"], p["fit"] = round(p["size"] * z), True   # fit: it may no longer fit its line, so measure it
        p["maxChars"] = max(6, int(p["maxChars"] / max(1, z)))
    elif part == "hook":
        p["sizes"] = {n: round(v * z) for n, v in p["sizes"].items()}
        s["stat"] = {**style["stat"], "size": round(style["stat"]["size"] * z)}
    else:
        p["itemY"] = round(p["headingY"] + (p["itemY"] - p["headingY"]) * z)
        for k in ("headingSize", "itemSize", "itemGap"):
            p[k] = round(p[k] * z)
    return s


def gfx_part(g):
    return "list" if g.get("type") == "list" else "hook"


def drawn_as(style, part):
    """The part of a look the editor and the subtitle file need to draw one text."""
    p = style[part]
    out = {k: p[k] for k in ("font", "color", "edge", "outline", "shadow")}
    if part == "captions":
        out.update(size=p["size"], highlight=p["highlight"])
    return {**out, "em": font_info(p["font"])["em"]}


def look_tags(look, size):
    return (rf"\fn{font_info(look['font'])['name']}\fs{size}\bord{look['outline']}\shad{look['shadow']}"
            rf"\1c{ass_color(look['color'])}\3c{ass_color(look['edge'])}")


def save_style(style):
    STYLES.mkdir(exist_ok=True)
    (STYLES / f"{style['id']}.json").write_text(json.dumps(style, indent=1), encoding="utf-8")


@lru_cache(maxsize=32)
def font_info(file):
    """Full name (what the renderer looks the font up by) and em scale for a font in fonts/.
    em = how big the browser must draw the font to match the renderer: libass sizes a font
    by its whole Windows line height (winAscent + winDescent), the browser by its em."""
    b = (FONTS / file).read_bytes()
    n = struct.unpack(">H", b[4:6])[0]
    tables = {b[12 + 16 * i:16 + 16 * i].decode("latin1"): struct.unpack(">I", b[20 + 16 * i:24 + 16 * i])[0]
              for i in range(n)}
    upm = struct.unpack(">H", b[tables["head"] + 18:tables["head"] + 20])[0]
    o = tables["OS/2"]
    win_a, win_d = struct.unpack(">HH", b[o + 74:o + 78])
    name, family = Path(file).stem.replace("-", " "), None
    t = tables["name"]
    count, str_off = struct.unpack(">HH", b[t + 2:t + 6])
    for r in range(count):
        plat, enc, lang, nid, length, off = struct.unpack(">HHHHHH", b[t + 6 + 12 * r:t + 18 + 12 * r])
        if plat == 3 and nid in (1, 4):
            s = b[t + str_off + off:t + str_off + off + length].decode("utf-16-be", "ignore")
            if nid == 4:
                name = s
            else:
                family = s
    cap = struct.unpack(">h", b[o + 88:o + 90])[0] if struct.unpack(">H", b[o:o + 2])[0] >= 2 else int(upm * 0.7)
    lh = win_a + win_d
    return {"file": file, "name": name, "family": family or name, "em": round(upm / lh, 4),
            "asc": round(win_a / lh, 4), "cap": round(cap / lh, 4)}


@lru_cache(maxsize=8)
def _advances(file):
    from fontTools.ttLib import TTFont
    f = TTFont(str(FONTS / file), lazy=True)
    cmap, hmtx = f.getBestCmap(), f["hmtx"].metrics
    a, d = f["OS/2"].usWinAscent, f["OS/2"].usWinDescent
    return {ch: hmtx[g][0] / (a + d) for ch, g in cmap.items()}


def text_width(file, text, size):
    """Width in frame pixels of text drawn at ASS font size `size` (matches libass, minus kerning)."""
    adv = _advances(file)
    fallback = adv.get(ord("n"), 0.3)
    return sum(adv.get(ord(c), fallback) for c in text) * size


def rrect(w, h, r):
    """ASS drawing: rounded rectangle w x h with corner radius r, top-left at 0,0."""
    w, h = int(round(w)), int(round(h))
    r = int(max(0, min(r, w / 2, h / 2)))
    return (f"m {r} 0 l {w - r} 0 b {w} 0 {w} 0 {w} {r} l {w} {h - r} b {w} {h} {w} {h} {w - r} {h} "
            f"l {r} {h} b 0 {h} 0 {h} 0 {h - r} l 0 {r} b 0 0 0 0 {r} 0")


def ass_color(hex_color, alpha=0):
    h = hex_color.lstrip("#")
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def header(style):
    W, H = dims(style)
    c, h, l = style["captions"], style["hook"], style["list"]
    fc, fh, fl = (font_info(x["font"])["name"] for x in (c, h, l))
    fmt = ("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
           "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
           "MarginR, MarginV, Encoding")
    row = lambda name, font, size, col, out, sh, al, edge="&H00000000", back="&H80000000": (
        f"Style: {name},{font},{size},{ass_color(col)},{ass_color(col)},{edge},{back},0,0,0,0,100,100,0,0,1,"
        f"{out},{sh},{al},40,40,0,1")
    return "\n".join([
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}",
        "ScaledBorderAndShadow: yes", "WrapStyle: 2", "", "[V4+ Styles]", fmt,
        row("Cap", fc, c["size"], c["color"], c["outline"], c["shadow"], 5, edge=ass_color(c.get("edge", "#000000")), back="&H90000000"),
        row("Hook", fh, h["sizes"]["xl"], h["color"], h["outline"], h["shadow"], 5, edge=ass_color(h.get("edge", "#000000")), back="&H70000000"),
        row("List", fl, l["itemSize"], l["color"], l["outline"], l["shadow"], 4, edge=ass_color(l.get("edge", "#101010")), back="&H80000000"),
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text", "",
    ])


# ---------------- helpers ----------------
def ts(t):
    t = max(0.0, t)
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def clean(text):
    return text.replace("{", "(").replace("}", ")").replace("\\", "/")


def fit(text, fs, max_w=1000, em=0.5, font=None):
    """Shrink big text so it fits across the frame. The quick estimate is what sizes have always used; when
    the font is given, wide fonts (whose real letters run wider than the estimate) are shrunk further."""
    est = len(text) * fs * em
    out = fs if est <= max_w else int(max_w / (len(text) * em))
    if font:
        try:
            w = text_width(font, text, out)
            if w > max_w:
                out = int(out * max_w / w)
        except Exception:
            pass
    return out


def cap_word(w, upper=True):
    w = clean(re.sub(r"[.,!?;:\"]+", "", w))
    return w.upper() if upper else w


def gfx_first_word(g):
    return min(l["word"] for l in g["lines"]) if g.get("type") == "hook" else g.get("word", 0)


def layout(g, style=None):
    """Where each piece of a graphic sits, in frame pixels (1080x1920 for a vertical project), before the
    user's drag offset (dx, dy). Shared by the renderer and the editor's drag boxes."""
    style = with_look(style or load_style(), gfx_part(g), g.get("look"))
    W, H = dims(style)
    mw = W - 80
    hk, st, ls = style["hook"], style["stat"], style["list"]
    kind, out = g.get("type"), []
    if kind == "hook":
        y, prev = hk["y"], None
        for line in g["lines"]:
            fs = fit(line["text"], hk["sizes"].get(line.get("size", "xl"), hk["sizes"]["xl"]), max_w=mw, font=hk["font"])
            if prev is not None:
                y += int(prev * 0.42 + fs * 0.42 + 24 * H / 1920)
            out.append({"text": line["text"], "x": W // 2, "y": y, "fs": fs, "align": "center",
                        "style": "hook", "word": line["word"]})
            prev = fs
    elif kind == "stat":
        out.append({"text": g["text"], "x": W // 2, "y": st["y"], "fs": fit(g["text"], st["size"], max_w=mw, font=hk["font"]),
                    "align": "center", "style": "hook", "word": g["word"]})
    elif kind == "list":
        if g.get("heading"):  # centered, or (wide frames) lined up with the items
            left = ls.get("headingAlign") == "left"
            out.append({"text": g["heading"], "x": ls["itemX"] if left else W // 2, "y": ls["headingY"],
                        "fs": ls["headingSize"], "align": "left" if left else "center", "style": "list",
                        "word": g["word"]})
        for n, item in enumerate(g.get("items", [])):
            out.append({"text": item["text"], "x": ls["itemX"], "y": ls["itemY"] + n * ls["itemGap"],
                        "fs": ls["itemSize"], "align": "left", "style": "list", "word": item["word"]})
    return out


def gfx_events(g, style, t_start, t_end, t_word):
    """ASS events for one graphic. t_word(word index) -> seconds in the output."""
    kind = g.get("type")
    W, H = dims(style)
    ox, oy = int(W * g.get("dx", 0)), int(H * g.get("dy", 0))
    events = []
    for el in layout(g, style):
        x, y = el["x"] + ox, el["y"] + oy
        if el["style"] == "hook":
            tags = rf"\an5\pos({x},{y})\fs{el['fs']}{POP}"
            name, layer = "Hook", 2 if kind == "stat" else 1
        elif el["align"] == "left":
            tags = rf"\an4\move({x - 30},{y},{x},{y},0,160)\fs{el['fs']}\fad(120,0)"
            name, layer = "List", 1
        else:
            tags = rf"\an5\pos({x},{y})\fs{el['fs']}\fad(120,0)"
            name, layer = "List", 1
        events.append((layer, t_word(el["word"]), t_end, name, "{" + tags + "}" + clean(el["text"])))
    return events


class Timeline:
    """Maps source-video seconds to output seconds after cuts."""

    def __init__(self, segs):
        self.segs, acc = [], 0.0
        for s in segs:
            self.segs.append((s["start"], s["end"], acc))
            acc += s["end"] - s["start"]
        self.total = acc
        self.kept = {i for s in segs for i in s["words"]}

    def out(self, t):
        for start, end, acc in self.segs:
            if t < start:
                return acc
            if t <= end:
                return acc + t - start
        return self.total


# ---------------- full video ----------------
def word_text(words, i, edit):
    """A word as the captions show it: the user's spelling fix if any."""
    return (edit.get("fixes") or {}).get(str(i), words[i]["w"])


def caption_text(texts, hi, style, emph=None):
    """ASS text for one caption line; texts are already display-ready (cap_word)."""
    c = style["captions"]
    emph = emph or [False] * len(texts)
    out = []
    for k, t in enumerate(texts):
        col = c["highlight"] if k == hi else (c["emphasis"] if emph[k] else None)
        tags = (rf"\c{ass_color(col)}" if col else "")
        if emph[k]:
            sc = int(round(c["emphasisScale"] * 100))
            tags += rf"\fscx{sc}\fscy{sc}"
        if tags:
            t = "{" + tags + "}" + t + "{" + rf"\c{ass_color(c['color'])}\fscx100\fscy100" + "}"
        out.append(t)
    return " ".join(out)


def caption_boxes(item, style):
    """ASS drawing events for the word box / line box behind one caption line."""
    c = style["captions"]
    if not (c["wordBox"] or c["lineBox"]):
        return []
    fi = font_info(c["font"])
    S = c["size"]
    scales = [c["emphasisScale"] if e else 1.0 for e in item["emph"]]
    widths = [text_width(c["font"], t, S * sc) for t, sc in zip(item["texts"], scales)]
    space = text_width(c["font"], " ", S)
    total = sum(widths) + space * (len(widths) - 1)
    left = item["x"] - total / 2
    line_h = S * max(scales)
    baseline = item["y"] - line_h / 2 + fi["asc"] * line_h
    pad = S * 0.14
    ev = []

    def box(x0, x1, top, bottom, color, alpha, layer):
        tag = rf"{{\an7\pos({int(x0)},{int(top)})\p1\bord0\shad0\1c{ass_color(color)}\1a&H{alpha:02X}&}}"
        ev.append((layer, item["a"], item["b"], "Cap", tag + rrect(x1 - x0, bottom - top, S * 0.18) + r"{\p0}"))

    cap_top = baseline - fi["cap"] * line_h
    if c["lineBox"]:
        alpha = int(round(255 * (1 - c["lineBoxOpacity"] / 100)))
        box(left - pad * 1.6, left + total + pad * 1.6, cap_top - pad * 1.5, baseline + pad * 1.5,
            c["lineBoxColor"], alpha, 0)
    if c["wordBox"] and item["hi"] is not None:
        k = item["hi"]
        x0 = left + sum(widths[:k]) + space * k
        top = baseline - fi["cap"] * S * scales[k]
        box(x0 - pad, x0 + widths[k] + pad, top - pad, baseline + pad, c["wordBoxColor"], 0, 1)
    return ev


def build_events(words_data, edit, segs, style=None):
    """Everything drawn on the video, as plain data in output seconds. Used for the ASS
    file (render) and for the live draft's text overlay in the editor."""
    style = style or load_style(edit.get("style"))
    cs = style["captions"]
    W, H = dims(style)
    words, phrases = words_data["words"], words_data["phrases"]
    tl = Timeline(segs)
    phrase_end, phrase_of = {}, {}
    for ph in phrases:
        for i in ph["words"]:
            phrase_end[i] = ph["words"][-1]
            phrase_of[i] = ph["id"]
    items, quiet = [], []  # quiet = windows where captions hide

    def start_of(i):
        return tl.out(words[i]["start"])

    def end_of(g, min_sec=1.0):
        last = g.get("until", phrase_end.get(g.get("word", 0), 0))
        end = tl.out(words[min(last, len(words) - 1)]["end"]) + 0.1
        return max(end, start_of(g.get("word", 0)) + min_sec)

    for gi, g in enumerate(edit.get("graphics", [])):
        first = gfx_first_word(g)
        if first not in tl.kept and not any(i in tl.kept for i in range(first, g.get("until", first) + 1)):
            continue
        g_end, part = end_of({**g, "word": first}), timeline.part_of(g)
        if part and g["until"] < min(part[1], len(words) - 1):
            g_end = start_of(g["until"] + 1)       # sliced: up to where the next piece starts
        ox, oy = int(W * g.get("dx", 0)), int(H * g.get("dy", 0))
        own = {"look": drawn_as(with_look(style, gfx_part(g), g["look"]), gfx_part(g))} if clean_look(g.get("look"), gfx_part(g)) else {}
        for n, el in enumerate(layout(g, style)):
            if part and start_of(el["word"]) >= g_end:
                continue            # this line only comes in later, on another piece
            still = {"still": True} if part and first > part[0] and el["word"] == first else {}      # already up: no entrance
            items.append({**own, **still, "kind": "gfx", "type": g.get("type"), "g": gi, "el": n, "a": round(start_of(el["word"]), 3),
                          "b": round(g_end, 3), "x": el["x"] + ox, "y": el["y"] + oy, "fs": el["fs"],
                          "style": el["style"], "align": el["align"], "text": el["text"]})
        if g.get("type") in ("hook", "stat"):
            quiet.append((start_of(first), g_end))

    if edit.get("captions", True):
        hidden = set(edit.get("hideCaps") or [])
        emph_set = set(edit.get("emph") or [])
        cap_range = edit.get("capRange") or {}   # {phrase id: [first word, last word]} from the caption handles
        cap_look = edit.get("capLook") if isinstance(edit.get("capLook"), dict) else {}
        phrase_style = {ph["id"]: with_look(style, "captions", cap_look.get(str(ph["id"]))) for ph in phrases if cap_look.get(str(ph["id"]))}
        dropped = {int(k) for k, v in (edit.get("fixes") or {}).items() if v == "" and str(k).isdigit()}   # taken out of the captions
        def in_range(i):
            r = cap_range.get(str(phrase_of.get(i)))
            return not r or r[0] <= i <= r[1]
        kept = [i for i in range(len(words)) if i in tl.kept and i not in dropped and phrase_of.get(i) not in hidden and in_range(i)]
        chunks, cur = [], []
        for i in kept:
            if cur:
                prev = cur[-1]
                chars = sum(len(words[j]["w"]) + 1 for j in cur) + len(words[i]["w"])
                cs = phrase_style.get(phrase_of.get(prev), style)["captions"]
                if (len(cur) >= cs["maxWords"] or chars > cs["maxChars"]
                        or re.search(r"[.!?,]$", words[prev]["w"])
                        or phrase_end.get(prev) == prev
                        or phrase_of.get(prev) != phrase_of.get(i)
                        or start_of(i) - tl.out(words[prev]["end"]) > GAP_BREAK):
                    chunks.append(cur)
                    cur = []
            cur.append(i)
        if cur:
            chunks.append(cur)

        cs = style["captions"]
        default_y = edit.get("captionY") if edit.get("captionY") is not None else cs["y"]

        def cap_pos(word):
            """Per-phrase position dragged in the editor (capPos), else the default height."""
            pos = (edit.get("capPos") or {}).get(str(phrase_of.get(word)))
            x = pos["x"] if pos else (edit.get("captionX") if edit.get("captionX") is not None else 0.5)
            y = pos["y"] if pos else default_y
            return int(W * x), int(H * y)

        for c, chunk in enumerate(chunks):
            c_start = start_of(chunk[0])
            c_end = tl.out(words[chunk[-1]]["end"])
            if c + 1 < len(chunks):
                nxt = start_of(chunks[c + 1][0])
                # it stays up until the next line of the same phrase, so text never blinks out in the middle of a sentence
                if nxt - c_end < 0.3 or phrase_of.get(chunks[c + 1][0]) == phrase_of.get(chunk[0]):
                    c_end = nxt
            else:
                c_end += 0.3
            cx, cy = cap_pos(chunk[0])
            mine = phrase_style.get(phrase_of.get(chunk[0]), style)
            cs = mine["captions"]
            texts = [cap_word(word_text(words, j, edit), cs["uppercase"]) for j in chunk]
            emph = [j in emph_set for j in chunk]
            own = {}
            if cs.get("fit"):   # a changed font or size: shrink a line that would leave the frame
                wide = sum(text_width(cs["font"], t, cs["size"] * (cs["emphasisScale"] if e else 1)) for t, e in zip(texts, emph)) + \
                    text_width(cs["font"], " ", cs["size"]) * (len(texts) - 1)
                if mine is not style or wide > W - 60:
                    own = {"look": drawn_as(mine, "captions")}
                    if wide > W - 60:
                        own["look"]["size"] = max(8, int(cs["size"] * (W - 60) / wide))
            for k, i in enumerate(chunk):
                a = c_start if k == 0 else start_of(i)
                b = start_of(chunk[k + 1]) if k + 1 < len(chunk) else c_end
                if b - a < 0.01:
                    continue
                mid = (a + b) / 2
                if any(q0 <= mid < q1 for q0, q1 in quiet):
                    continue
                items.append({**own, "kind": "cap", "a": round(a, 3), "b": round(b, 3), "x": cx, "y": cy,
                              "texts": texts, "emph": emph, "hi": k, "words": chunk, "phrase": phrase_of.get(chunk[0])})
    items.sort(key=lambda e: e["a"])
    return items


def events_to_ass(items, style):
    events = []
    for it in items:
        own = it.get("look")
        if it["kind"] == "cap":
            st = {**style, "captions": {**style["captions"], **own}} if own else style
            events += caption_boxes(it, st)
            events.append((2, it["a"], it["b"], "Cap", rf"{{\an5\pos({it['x']},{it['y']}){look_tags(own, own['size']) if own else ''}}}"
                           + caption_text(it["texts"], it["hi"], st, it["emph"])))
        else:
            x, y, fs = it["x"], it["y"], it["fs"]
            if it["style"] == "hook":
                tags, name, layer = rf"\an5\pos({x},{y})\fs{fs}{POP}", "Hook", 5 if it["type"] == "stat" else 4
            elif it["align"] == "left":
                tags, name, layer = rf"\an4\move({x - 30},{y},{x},{y},0,160)\fs{fs}\fad(120,0)", "List", 3
            else:
                tags, name, layer = rf"\an5\pos({x},{y})\fs{fs}\fad(120,0)", "List", 3
            if it.get("still"):
                tags = rf"\an{4 if it['align'] == 'left' and it['style'] != 'hook' else 5}\pos({x},{y})\fs{fs}"
            if own:
                tags = look_tags(own, fs) + tags
            events.append((layer, it["a"], it["b"], name, "{" + tags + "}" + clean(it["text"])))
    return finish(style, events)


def build_ass(words_data, edit, segs, style=None):
    style = style or load_style(edit.get("style"))
    return events_to_ass(build_events(words_data, edit, segs, style), style)


def finish(style, events):
    events.sort(key=lambda e: (e[1], e[0]))
    lines = [f"Dialogue: {layer},{ts(a)},{ts(b)},{name},,0,0,0,,{text}" for layer, a, b, name, text in events]
    return header(style) + "\n".join(lines) + "\n"


# ---------------- style sample (one still frame) ----------------
def sample_ass(style, kind="hook"):
    """A still showing the style: a hook title (or list) plus one caption line."""
    events = []
    if kind == "list":
        g = {"type": "list", "heading": "For every video:", "word": 0,
             "items": [{"text": "1. Film one take", "word": 0}, {"text": "2. Cut the flubs", "word": 0},
                       {"text": "3. Add your hook", "word": 0}]}
    else:
        g = {"type": "hook", "lines": [{"text": "YOUR HOOK", "word": 0, "size": "xl"},
                                       {"text": "GOES HERE", "word": 0, "size": "md"}]}
    for layer, _, _, name, text in gfx_events(g, style, 0, 5, lambda i: 0):
        events.append((layer, 0, 5, name, re.sub(r"\\fscx40.*?\\t\(120,220,\\fscx100\\fscy100\)", "", text)
                       .replace(r"\fad(120,0)", "").replace(r"\move(", r"\pos(").replace(",0,160)", ")")))
    cs = style["captions"]
    W, H = dims(style)
    # \move(x0,y,x1,y) -> \pos(x0,y,x1,y) is invalid; rebuild list items cleanly
    events = [(l, a, b, n, re.sub(r"\\pos\((-?\d+),(-?\d+),(-?\d+),(-?\d+)\)", r"\\pos(\3,\4)", t))
              for l, a, b, n, t in events]
    cap = {"kind": "cap", "a": 0, "b": 5, "x": W // 2, "y": int(H * cs["y"]), "hi": 1,
           "texts": [cap_word(w, cs["uppercase"]) for w in ("your", "caption", "here")], "emph": [False, False, False]}
    events += caption_boxes(cap, style)
    events.append((2, 0, 5, "Cap", rf"{{\an5\pos({cap['x']},{cap['y']})}}" + caption_text(cap["texts"], 1, style)))
    return finish(style, events)
