"""The caption file (.srt) a final export can save next to the video, for YouTube, LinkedIn and others that take one.

It says what's heard in the finished video, timed to its cuts: your spelling fixes are in it, words you took out of the
captions aren't. Phrases whose captions are hidden on screen are still in it, because they're still said."""
import re

import graphics

LINE, MOST, LONGEST, PAUSE = 42, 84, 6.0, 0.7      # letters in a line, in one caption (two lines); seconds one stays; a pause that ends it


def cues(words_data, edit, segs):
    """[(start, end, text)] in seconds of the finished video."""
    words, tl = words_data["words"], graphics.Timeline(segs)
    said = []
    for i in sorted(tl.kept):
        text = " ".join(str(graphics.word_text(words, i, edit)).replace("-->", "→").split())
        if text:
            a = tl.out(words[i]["start"])
            said.append((a, max(a, tl.out(words[i]["end"])), text))
    groups, cur = [], []
    for w in said:
        if cur:
            size = sum(len(x[2]) + 1 for x in cur)
            last = cur[-1][2].rstrip("\"'”’)")
            if (last[-1:] in ".!?…" or w[0] - cur[-1][1] > PAUSE or size + len(w[2]) > MOST or w[1] - cur[0][0] > LONGEST
                    or last[-1:] in ",;:" and size > LINE):
                groups.append(cur)
                cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    out = []
    for n, g in enumerate(groups):
        a = max(g[0][0], out[-1][1] if out else 0)
        b = max(g[-1][1] + 0.2, a + 0.7)                # long enough to read, but never over the next one
        if n + 1 < len(groups):
            b = min(b, max(groups[n + 1][0][0], a + 0.1))
        out.append((a, b, _wrap(" ".join(x[2] for x in g))))
    return out


def _wrap(text):
    """One line, or two of about the same length."""
    if len(text) <= LINE:
        return text
    spots = [m.start() for m in re.finditer(" ", text)]
    if not spots:
        return text
    at = min(spots, key=lambda p: abs(p - len(text) / 2))
    return text[:at] + "\n" + text[at + 1:]


def _time(t):
    ms = round(t * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def build(words_data, edit, segs):
    """The file's text, or "" when nothing is said."""
    return "\n".join(f"{n}\n{_time(a)} --> {_time(b)}\n{text}\n" for n, (a, b, text) in enumerate(cues(words_data, edit, segs), 1))
