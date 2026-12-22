"""Start a style from one of ContentSkills' built-in themes (Blotato, MIT): its palette and fonts on our
captions, hook titles, stats and lists. The theme files are read unmodified from
third_party/contentskills/library/themes/<id>/theme.json; the fonts are her static font files, unmodified,
copied into fonts/ with their licenses.

Her themes also have animated pieces, caption animations and transitions that run on her own renderer;
those aren't part of this. Only the look (colors and fonts) carries over."""
import json
from pathlib import Path

import graphics

THEMES = Path(__file__).resolve().parent.parent / "third_party" / "contentskills" / "library" / "themes"

# Which of each theme's own static fonts plays which part here (her heading fonts are often variable fonts,
# which the renderer can't set to a heavy weight, so the closest static font from that theme stands in).
# mode: "dark" = light text with a dark outline; "box" = text on a box in the theme's paper color.
PICK = {
    "modern":         dict(head="ArchivoBlack-Regular.ttf", caps="ArchivoBlack-Regular.ttf", list="Poppins-Bold.ttf", upper=True, mode="dark"),
    "minimal":        dict(head="Poppins-Bold.ttf", caps="Poppins-SemiBold.ttf", list="Poppins-SemiBold.ttf", upper=False, mode="dark"),
    "gta6":           dict(head="BowlbyOne-Regular.ttf", caps="Poppins-Bold.ttf", list="Poppins-Bold.ttf", upper=True, mode="pop"),
    "editorial":      dict(head="InstrumentSerif-Regular.ttf", caps="Poppins-SemiBold.ttf", list="DMSerifDisplay-Regular.ttf", upper=False, mode="box"),
    "glass":          dict(head="Poppins-Bold.ttf", caps="Poppins-Bold.ttf", list="Poppins-SemiBold.ttf", upper=False, mode="box"),
    "fashion":        dict(head="Anton-Regular.ttf", caps="ArchivoBlack-Regular.ttf", list="Poppins-Bold.ttf", upper=True, mode="dark"),
    "futuristic":     dict(head="Audiowide-Regular.ttf", caps="Rajdhani-Bold.ttf", list="Rajdhani-Bold.ttf", upper=True, mode="dark"),
    "comic":          dict(head="Bangers-Regular.ttf", caps="Bangers-Regular.ttf", list="ComicNeue-Bold.ttf", upper=True, mode="pop"),
    "lifestyle":      dict(head="ArchivoBlack-Regular.ttf", caps="Poppins-SemiBold.ttf", list="Poppins-SemiBold.ttf", upper=False, mode="box"),
    "historical":     dict(head="OldStandardTT-Bold.ttf", caps="BarlowCondensed-SemiBold.ttf", list="OldStandardTT-Bold.ttf", upper=True, mode="box"),
    "grunge":         dict(head="ArchivoBlack-Regular.ttf", caps="ArchivoBlack-Regular.ttf", list="SpecialElite-Regular.ttf", upper=True, mode="dark"),
    "horror":         dict(head="BebasNeue-Regular.ttf", caps="BarlowCondensed-SemiBold.ttf", list="BarlowCondensed-SemiBold.ttf", upper=True, mode="dark"),
    "lines-of-light": dict(head="Michroma-Regular.ttf", caps="IBMPlexMono-Medium.ttf", list="IBMPlexMono-Medium.ttf", upper=True, mode="dark"),
    "psychedelic":    dict(head="Poppins-Bold.ttf", caps="Poppins-Bold.ttf", list="Poppins-Bold.ttf", upper=True, mode="pop"),
    "chalkboard":     dict(head="PermanentMarker-Regular.ttf", caps="Kalam-Bold.ttf", list="Kalam-Bold.ttf", upper=False, mode="board"),
    "tech":           dict(head="ArchivoBlack-Regular.ttf", caps="Poppins-Bold.ttf", list="Poppins-Bold.ttf", upper=True, mode="dark"),
    "collage":        dict(head="DMSerifDisplay-Regular.ttf", caps="Poppins-SemiBold.ttf", list="DMSerifDisplay-Regular.ttf", upper=False, mode="box"),
}
REF = {"caps": "Poppins-Bold.ttf", "head": "Poppins-ExtraBold.ttf", "list": "Poppins-Bold.ttf"}  # what our sizes are tuned for


def _theme(tid):
    return json.loads((THEMES / tid / "theme.json").read_text(encoding="utf-8"))


def _scale(font, ref):
    """Size factor so a font's capital letters come out as tall as the reference font's.
    (Titles too wide for the frame are shrunk to fit when drawn, by the font's real letter widths.)"""
    a, b = graphics.font_info(font), graphics.font_info(ref)
    return b["cap"] / a["cap"] if a.get("cap") else 1.0


def catalog():
    out = []
    for tid in json.loads((THEMES / "index.json").read_text(encoding="utf-8")):
        if tid not in PICK:
            continue
        t, p = _theme(tid), PICK[tid]
        look = t["look"]
        out.append({"id": tid, "title": t.get("title", tid), "summary": t.get("summary", "")[:220],
                    "swatches": [look["surface"], look["ink"], look["accent"], look["accent2"]],
                    "head": p["head"], "caps": p["caps"], "upper": p["upper"]})
    return out


def style_from(tid):
    """A new style's fields (no id) in this theme's look."""
    t, p = _theme(tid), PICK[tid]
    lk = t["look"]
    surface, ink, acc, acc2 = lk["surface"], lk["ink"], lk["accent"], lk["accent2"]
    base = json.loads(json.dumps(graphics.FALLBACK_STYLE))
    c, h, ls, st = base["captions"], base["hook"], base["list"], base["stat"]
    kc, kh, kl = _scale(p["caps"], REF["caps"]), _scale(p["head"], REF["head"]), _scale(p["list"], REF["list"])
    c.update(font=p["caps"], size=round(84 * kc), uppercase=p["upper"], highlight=acc, emphasis=acc2)
    h.update(font=p["head"], sizes={k: round(v * kh) for k, v in h["sizes"].items()})
    st.update(size=round(480 * kh))
    ls.update(font=p["list"], headingSize=round(116 * kl), itemSize=round(96 * kl))
    mode = p["mode"]
    if mode == "box":  # light paper themes: dark ink on a box in the theme's paper color
        c.update(color=ink, lineBox=True, lineBoxColor=surface, lineBoxOpacity=92, outline=0, shadow=0)
        h.update(color=surface, edge=ink)
        ls.update(color=surface, edge=ink)
    elif mode == "board":  # chalkboard: chalk-white on a green board
        c.update(color=ink, lineBox=True, lineBoxColor=surface, lineBoxOpacity=88, outline=0, shadow=0, highlight=acc)
        h.update(color=ink, edge=surface)
        ls.update(color=ink, edge=surface)
    elif mode == "pop":  # loud themes: white text outlined in the theme's ink, titles in its accent
        dark = ink if _lum(ink) < 0.3 else surface
        c.update(color="#FFFFFF", edge=dark, highlight=acc2 if _lum(acc2) > 0.5 else acc, emphasis=acc)
        h.update(color=acc2 if _lum(acc2) > 0.5 else acc, edge=dark)
        ls.update(color="#FFFFFF", edge=dark)
    else:  # dark themes: the theme's light ink, black-ish outline from its surface
        edge = surface if _lum(surface) < 0.3 else "#000000"
        c.update(color=ink if _lum(ink) > 0.5 else "#FFFFFF", edge=edge)
        h.update(color=ink if _lum(ink) > 0.5 else "#FFFFFF", edge=edge)
        ls.update(color=ink if _lum(ink) > 0.5 else "#FFFFFF", edge=edge)
    return {"name": f"{t.get('title', tid)} theme", "theme": tid, "status": "ready", "reference": "", "sheets": [],
            "notes": f"Started from the ContentSkills '{tid}' theme (Blotato): its colors and fonts. Adjust with Quick tweaks.",
            "captions": c, "hook": h, "stat": st, "list": ls}


STARTERS = Path(__file__).resolve().parent.parent / "presets" / "styles"   # the maintainer's own styles and default


def add_starters():
    """Give a studio without any style (a new install) the ones in presets/styles, with the same default.
    Never touches existing styles. Videos made before there was any style keep the look they had (ref-01's)."""
    if graphics.list_styles():
        return False
    files = [f for f in sorted(STARTERS.glob("*.json")) if f.name != "settings.json"]
    if not files:
        return False
    import cut
    for name in cut.list_projects():
        _, edit = cut.load(name)
        if not edit.get("style"):
            edit["style"] = "ref-01"
            cut.save_edit(name, edit)
    s = graphics.settings()
    if not (STARTERS / f"{s.get('defaultStyle')}.json").exists():
        s["defaultStyle"] = json.loads((STARTERS / "settings.json").read_text(encoding="utf-8"))["defaultStyle"]
    graphics.STYLES.mkdir(parents=True, exist_ok=True)
    (graphics.STYLES / "settings.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
    for f in files:
        (graphics.STYLES / f.name).write_bytes(f.read_bytes())
    return True


def _lum(hex_color):
    x = hex_color.lstrip("#")
    r, g, b = (int(x[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b
