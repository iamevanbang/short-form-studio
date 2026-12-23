"""Gate 3: transcribe the exported final and compare it to the approved words.

Usage:
  python scripts/check_final.py "test footage"
Writes final/<name>.check.json  {score, passed, threshold, problems: [...]}
A problem is a stretch of approved words missing or garbled in the final
(usually a cut that clipped a word), with its time in the final video.
"""
import argparse
import difflib
import json
import re

from faster_whisper import WhisperModel

import cut
import graphics
from transcribe import load_audio

THRESHOLD = 0.93
_model = None


SAME = {"gonna": "going to", "wanna": "want to", "gotta": "got to", "kinda": "kind of",
        "ok": "okay", "y'all": "you all"}


def norm(w):
    return re.sub(r"[^a-z0-9']", "", w.lower())


FILLERS = {"um", "umm", "uhm", "uh", "uhh", "er", "erm", "ah", "ahh", "hmm", "hm", "mm", "mhm"}


def tokens(raw_words):
    """Normalized tokens, with casual forms expanded so 'gonna' == 'going to'.
    Filler sounds are skipped: Whisper keeps or drops them unpredictably."""
    out = []
    for w in raw_words:
        n = norm(w)
        out.extend(t for t in (SAME.get(n, n).split() if n else []) if t not in FILLERS)
    return out


def check(name, model_name="small.en"):
    global _model
    words_data, edit = cut.load(name)
    segs = cut.render_segments(name, words_data, edit)
    tl = graphics.Timeline(segs)
    words = words_data["words"]
    kept = [i for i in range(len(words)) if i in tl.kept]
    final = cut.paths(name)["final"]
    if not kept:        # a video without speech: nothing to compare
        result = {"score": 1.0, "threshold": THRESHOLD, "passed": True, "expected_words": 0, "heard_words": 0, "problems": []}
        final.with_suffix(".check.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
        return result
    if _model is None:
        _model = WhisperModel(model_name, device="cpu", compute_type="int8")
    # no initial_prompt: feeding the script makes Whisper skip words it "already heard"
    segments, _ = _model.transcribe(load_audio(final), word_timestamps=True)
    heard = [w for s in segments for w in (s.words or [])]


    exp_f, exp_idx = [], []   # token -> kept word index, for timing
    for k in kept:
        for t in tokens(graphics.word_text(words, k, edit).split()):
            exp_f.append(t)
            exp_idx.append(k)
    got_f, got_src = [], []   # token -> heard word, for reporting
    for h in heard:
        for t in tokens([h.word]):
            got_f.append(t)
            got_src.append(h.word.strip())
    sm = difflib.SequenceMatcher(None, exp_f, got_f, autojunk=False)
    score = round(sm.ratio(), 3)

    problems = []
    for op, a0, a1, b0, b1 in sm.get_opcodes():
        if op == "equal" or a1 == a0:
            continue  # extra heard words (b side only) are usually harmless
        idxs = sorted(set(exp_idx[a0:a1]))
        problems.append({
            "type": "missing" if op == "delete" else "changed",
            "at": round(tl.out(words[idxs[0]]["start"]), 2),
            "expected": " ".join(words[i]["w"] for i in idxs),
            "heard": " ".join(dict.fromkeys(got_src[b0:b1])) if op == "replace" else "",
            "phrase": next((p["id"] for p in words_data["phrases"] if idxs[0] in p["words"]), None),
        })
    result = {"score": score, "threshold": THRESHOLD, "passed": score >= THRESHOLD,
              "expected_words": len(exp_f), "heard_words": len(got_f), "problems": problems}
    out = final.with_suffix(".check.json")
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    r = check(ap.parse_args().name)
    print(f"Match {r['score']:.1%} (needs {r['threshold']:.0%}) -> {'PASS' if r['passed'] else 'CHECK'}")
    for p in r["problems"]:
        print(f"  {p['at']:6.2f}s  phrase #{p['phrase']}  {p['type']}: '{p['expected']}'"
              + (f"  heard '{p['heard']}'" if p["heard"] else ""))


if __name__ == "__main__":
    main()
