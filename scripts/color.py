"""Brightness, contrast, saturation and warmth of the main video, and of a photo, video or render on the lanes above it.

  edit["color"]       {"b", "c", "s", "w"}, each -100 to 100: all of the video
  edit["clipColors"]  [{"from", "to", "b", "c", "s", "w"}, ...]: one clip's own, instead of that. In seconds of the original
                      take, like slices, so it stays on the same shot whatever is cut around it
  edit["visuals"][n]["color"]  the same four for one thing on the lanes above (layer, below)

Two plain steps on the RGB values, so the page's live view (an SVG filter with the same numbers: colorSteps, tintSegs in
editor/index.html; change both together) and FFmpeg come out the same: saturation and warmth, then contrast and brightness."""

KEYS = ("b", "c", "s", "w")
LUM = (.2126, .7152, .0722)
NEAR = .12      # a clip's edges can move this much between the page's cut points and a render's


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e6     # (never true for "not a number")


def clean(v):
    """[b, c, s, w] as whole numbers, or None when nothing is changed."""
    out = [max(-100, min(100, round(v[k]))) if isinstance(v, dict) and _num(v.get(k)) else 0 for k in KEYS]
    return out if any(out) else None


def ranges(edit):
    return [(r["from"], r["to"], clean(r)) for r in edit.get("clipColors") or [] if isinstance(r, dict) and _num(r.get("from")) and _num(r.get("to")) and r["to"] > r["from"]]


def tint(segs, words, edit):
    """The segments with "color" on them (left out when there's none), split where one clip's own color starts or ends."""
    whole, own = clean(edit.get("color")), ranges(edit)
    if not whole and not own:
        return segs
    at = lambda t: next((c for a, b, c in reversed(own) if a <= t < b), whole)
    edges = sorted({t for a, b, _ in own for t in (a, b)})
    out = []
    for s in segs:
        if s.get("gap"):
            out.append(s)
            continue
        cuts = [s["start"]]
        for t in edges:
            if cuts[-1] + NEAR < t < s["end"] - NEAR:
                cuts.append(t)
        cuts.append(s["end"])
        pieces = []
        for a, b in zip(cuts, cuts[1:]):
            c = at((a + b) / 2)
            if pieces and pieces[-1][2] == c:
                pieces[-1][1] = b
            else:
                pieces.append([a, b, c])
        for k, (a, b, c) in enumerate(pieces):
            m = lambda i: (words[i]["start"] + words[i]["end"]) / 2
            ws = [i for i in s["words"] if (k == 0 or m(i) >= a) and (k == len(pieces) - 1 or m(i) < b)]
            out.append({**s, "start": round(a, 4) if k else s["start"], "end": round(b, 4) if k < len(pieces) - 1 else s["end"], "words": ws, **({"color": c} if c else {})})
    return out


def steps(v):
    """The two steps: ([[rr, rg, rb], [gr, ...], [br, ...]], (scale, offset)). Kept inside what FFmpeg's filter takes (-2 to 2)."""
    b, c, s, w = v
    k = 1 + s / 100 * (.75 if s > 0 else 1)
    warm = (1 + .15 * w / 100, 1, 1 - .15 * w / 100)
    mix = [[((1 - k) * LUM[j] + (k if i == j else 0)) * warm[i] for j in range(3)] for i in range(3)]
    scale = 1 + c / 200
    return mix, (scale, .5 * (1 - scale) + .25 * b / 100)


def filters(v, info):
    """FFmpeg filters: to RGB as players do it, the two steps, and back to the take's own kind of color."""
    known = info.get("matrix", "unknown") != "unknown"
    was = "auto" if known else "bt709" if info["height"] >= 720 else "bt601"
    back = {"bt2020nc": "bt2020", "bt2020c": "bt2020"}.get(info.get("matrix"), info.get("matrix")) if known else was
    if back not in ("bt709", "bt601", "smpte170m", "bt470bg", "bt2020", "fcc", "smpte240m"):
        back = "bt709"
    mix, (k, off) = steps(v)
    one = ":".join(f"{a}{b}={mix[i][j]:.5f}" for i, a in enumerate("rgb") for j, b in enumerate("rgb"))
    two = f"rr={k:.5f}:gg={k:.5f}:bb={k:.5f}:ra={off:.5f}:ga={off:.5f}:ba={off:.5f}"        # the alpha channel is full: it carries the offset
    return (f"scale=in_color_matrix={was}:flags=accurate_rnd+full_chroma_int,format=gbrap10le,colorchannelmixer={one},colorchannelmixer={two},"
            f"scale=out_color_matrix={back}:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p" + ("" if known else ",setparams=colorspace=unknown"))


def layer(v):
    """FFmpeg filters for a picture that goes over the video, see-through parts and all. Empty when nothing is changed."""
    v = v if isinstance(v, list) else clean(v)
    if not v:
        return ""
    mix, (k, off) = steps(v)
    one = ":".join(f"{a}{b}={mix[i][j]:.5f}" for i, a in enumerate("rgb") for j, b in enumerate("rgb"))
    two = ":".join(f"{x}='clip(val*{k:.5f}+{off:.5f}*maxval,0,maxval)'" for x in "rgb")
    return f"format=gbrap10le,colorchannelmixer={one},lutrgb={two},"
