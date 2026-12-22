"""One-click Clean up: find filler words, stutters and restarted lines to cut.

Returns suggestions only; the editor applies them as ordinary cuts (each one revertable).
  python scripts/cleanup.py "test footage"
"""
import difflib
import re
import sys

import cut
import timeline

FILLERS = {"um", "umm", "uhm", "uh", "uhh", "er", "erm", "ah", "ahh", "hmm", "hm", "mm", "mhm"}
# only when set off by a comma, so "I like it" and "you know the answer" are left alone
COMMA_FILLERS = [("you", "know"), ("i", "mean"), ("like",), ("basically",), ("literally",)]
SKIP_IN_CHECK = FILLERS  # check_final ignores these either way


def norm(w):
    return re.sub(r"[^a-z0-9']", "", w.lower())


def suggest(words_data, edit):
    words, phrases = words_data["words"], words_data["phrases"]
    cut_w, cut_p = set(edit.get("cutWords", [])) | timeline.gone(words, edit), set(edit.get("cutPhrases", []))
    phrase_of = {i: ph["id"] for ph in phrases for i in ph["words"]}
    live = lambda i: i not in cut_w and phrase_of.get(i) not in cut_p
    toks = [norm(w["w"]) for w in words]
    out, taken = [], set()

    def add(kind, idx, label, reason):
        idx = [i for i in idx if live(i) and i not in taken]
        if idx:
            taken.update(idx)
            out.append({"id": f"{kind}-{idx[0]}", "kind": kind, "words": idx, "label": label, "reason": reason,
                        "at": words[idx[0]]["start"], "phrase": phrase_of.get(idx[0])})

    # 1. restarted lines: a phrase whose start is repeated by one of the next two phrases
    live_ph = [ph for ph in phrases if ph["id"] not in cut_p]
    for n, ph in enumerate(live_ph):
        a = [toks[i] for i in ph["words"] if live(i)]
        if len(a) < 2:
            continue
        for nxt in live_ph[n + 1:n + 3]:
            b = [toks[i] for i in nxt["words"]]
            k = min(len(a), len(b))
            same_start = a[:3] == b[:3] if k >= 3 else a == b[:len(a)]
            close = difflib.SequenceMatcher(None, a, b[:len(a) + 1]).ratio() >= 0.75
            if len(b) >= len(a) * 0.6 and (same_start or close):
                add("retake", ph["words"], f"#{ph['id']}: “{ph['text'][:40]}”",
                    f"You said this again in #{nxt['id']}. Keeping the later take.")
                break

    # 2. filler sounds
    for i, t in enumerate(toks):
        if t in FILLERS:
            add("filler", [i], f"“{words[i]['w']}”", "Filler sound")

    # 3. comma fillers: "you know," / "like," / "I mean,"
    for i in range(len(words)):
        for pat in COMMA_FILLERS:
            j = i + len(pat) - 1
            if j < len(words) and tuple(toks[i:j + 1]) == pat and words[j]["w"].endswith(","):
                prev_end = i == 0 or re.search(r"[,.!?]$", words[i - 1]["w"]) or words[i]["start"] - words[i - 1]["end"] > 0.25
                if prev_end:
                    add("filler", list(range(i, j + 1)), "“" + " ".join(w["w"] for w in words[i:j + 1]) + "”",
                        "Filler phrase")

    # 4. stutters: the same word twice in a row ("the the", "I- I")
    for i in range(len(words) - 1):
        if toks[i] and toks[i] == toks[i + 1] and words[i + 1]["start"] - words[i]["end"] < 0.6 \
                and phrase_of.get(i) == phrase_of.get(i + 1):
            add("stutter", [i], f"“{words[i]['w']} {words[i + 1]['w']}”", "Repeated word")

    out.sort(key=lambda s: s["at"])
    return out


if __name__ == "__main__":
    w, e = cut.load(sys.argv[1])
    for s in suggest(w, e):
        print(f"{s['at']:7.2f}  {s['kind']:8} {s['label']}  ({s['reason']})")
