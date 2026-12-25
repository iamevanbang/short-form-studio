"""What you did on the timeline itself, on top of the word cuts: slices, removed areas and open gaps.
All three are kept in seconds of the original take, so text, effects, captions and sounds (which hang on words)
stay in sync whatever is removed before them.

  edit["splits"]     [t, ...]        where a clip was sliced (✂ Slice); the picture doesn't change
  edit["cutRanges"]  [[a, b], ...]   removed from the video
  edit["gaps"]       [[a, b], ...]   removed, but the space is still held open: black and silent until it's closed

editor/index.html has the same rules (applyTimeline) so the page redraws at once: change both together."""

MIN_PIECE = 0.05    # shorter than this isn't a clip
SLIVER = 0.15       # a leftover this short with no word in it is dropped


def part_of(x):
    """A text, effect or animation that was sliced keeps the words of the whole one in "part": [first, last], so its pieces
    carry on where the one before stops instead of starting over. None when it wasn't sliced, or was moved elsewhere since."""
    p, w, u = x.get("part"), x.get("word"), x.get("until")
    if x.get("lines"):
        w = min(l["word"] for l in x["lines"])
    whole = isinstance(p, list) and len(p) == 2 and all(isinstance(i, int) and not isinstance(i, bool) for i in (*p, w, u))
    return p if whole and p[0] <= w <= u <= p[1] else None


def merge(ranges):
    out = []
    for a, b in sorted((float(r[0]), float(r[1])) for r in ranges or []):
        if b <= a:
            continue
        if out and a <= out[-1][1] + 1e-6:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def subtract(ranges, holes):
    """ranges with every hole taken out."""
    out = [[float(a), float(b)] for a, b in ranges or []]
    for ha, hb in holes:
        out = [p for a, b in out for p in ([a, min(b, ha)], [max(a, hb), b]) if p[1] - p[0] > 1e-6]
    return out


def mid(w):
    return (w["start"] + w["end"]) / 2


def gone(words, edit):
    """Indexes of the words inside a removed area."""
    cuts = merge(edit.get("cutRanges"))
    return {i for i, w in enumerate(words) if any(a <= mid(w) < b for a, b in cuts)} if cuts else set()


def restore(words, edit, a, b):
    """Bring source seconds a..b back (a word or phrase the person wants again)."""
    for key in ("cutRanges", "gaps"):
        if not edit.get(key):
            continue
        kept = []
        for ra, rb in merge(edit[key]):
            for p in subtract([[ra, rb]], [[a, b]]):
                beside = abs(p[1] - a) < 1e-6 or abs(p[0] - b) < 1e-6
                if beside and p[1] - p[0] < 0.6 and not any(p[0] <= mid(w) < p[1] for w in words):
                    continue   # just the breath next to it: comes back too
                kept.append([round(p[0], 3), round(p[1], 3)])
        edit[key] = kept


def apply(segs, words, edit):
    """Segments with the slices, removed areas and gaps applied. A gap is a segment with "gap": True that still
    covers the removed source seconds, so every time mapping works unchanged."""
    cuts = merge(edit.get("cutRanges"))
    splits = sorted(float(t) for t in edit.get("splits") or [])
    if not cuts and not splits:
        return segs
    lost = gone(words, edit)
    out = []
    for sg in segs:
        pieces = []
        for a, b in subtract([[sg["start"], sg["end"]]], cuts):
            for t in splits:
                if a + MIN_PIECE <= t <= b - MIN_PIECE:
                    pieces.append([a, t])
                    a = t
            pieces.append([a, b])
        if len(pieces) == 1 and pieces[0] == [sg["start"], sg["end"]]:
            out.append(sg)
            continue
        if not pieces:
            continue
        held = [[] for _ in pieces]
        for i in sg["words"]:
            if i not in lost:
                m = mid(words[i])
                held[min(range(len(pieces)), key=lambda k: max(pieces[k][0] - m, m - pieces[k][1], 0))].append(i)
        for (a, b), ws in zip(pieces, held):
            sliced = any(abs(t - a) < 1e-6 or abs(t - b) < 1e-6 for t in splits)
            if b - a < (MIN_PIECE if ws or sliced else SLIVER) - 1e-9:
                continue
            out.append({"start": round(a, 4), "end": round(b, 4), "zoom": sg["zoom"], "words": ws})
    # a gap only exists where something is removed
    inside = subtract(merge(edit.get("gaps")), subtract([[0.0, 1e9]], cuts))
    out += [{"start": round(a, 4), "end": round(b, 4), "zoom": 1.0, "words": [], "gap": True}
            for a, b in inside if b - a >= MIN_PIECE]
    out.sort(key=lambda s: s["start"])
    while out and out[-1].get("gap"):   # nothing after it to hold the space for
        out.pop()
    return out


def join(segs, edit):
    """For renders: a slice with nothing removed there is one continuous shot, so don't cut the picture or sound."""
    splits = [float(t) for t in edit.get("splits") or []]
    out = []
    for sg in segs:
        p = out[-1] if out else None
        if (p and not p.get("gap") and not sg.get("gap") and p["zoom"] == sg["zoom"] and p.get("color") == sg.get("color")
                and abs(p["end"] - sg["start"]) < 1e-3 and any(abs(t - sg["start"]) < 1e-3 for t in splits)):
            out[-1] = {**p, "end": sg["end"], "words": p["words"] + sg["words"]}
        else:
            out.append(sg)
    return out
