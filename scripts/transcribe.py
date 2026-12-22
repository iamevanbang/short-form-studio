"""Transcribe a take into word-level timestamps, grouped into numbered phrases.

Usage:
  python scripts/transcribe.py takes/take-01.mp4 --prompt "your name, product names"

Writes edits/<take-name>.words.json with:
  words:   [{w, start, end}]
  phrases: [{id, text, start, end, words: [index, ...]}]
"""
import argparse
import json
import os
import re
import subprocess
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
import numpy as np

from faster_whisper import WhisperModel

# Whisper drops "um"/"uh" unless its prompt shows them; keeping them lets Clean up cut them.
FILLER_PROMPT = "Umm, uh, so, like, you know, I mean, okay. "
PHRASE_GAP = 0.45  # a pause this long (seconds) starts a new phrase
END_PUNCT = re.compile(r"[.!?]$")


def load_audio(video, sr=16000):
    """Decode audio with ffmpeg (avoids PyAV version mismatches)."""
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(video), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
        capture_output=True, check=True,
    ).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0


_model = None


def model_ready(model_name="small.en"):
    """False when the first transcription will have to download the speech model (about 470 MB)."""
    if _model is not None:
        return True
    from faster_whisper.utils import download_model
    try:
        return bool(download_model(model_name, local_files_only=True))
    except Exception:
        return False


def transcribe(video, out, prompt="", model_name="small.en", progress=None):
    """Transcribe video -> words.json at out. progress(fraction) is called as it goes."""
    global _model
    if _model is None:
        here = model_ready(model_name)
        try:
            _model = WhisperModel(model_name, device="cpu", compute_type="int8")
        except Exception as e:
            if here:
                raise
            raise RuntimeError("The speech model (about 470 MB) couldn't be downloaded. Check your internet connection, "
                               f"then import the video again. ({str(e)[:160]})") from e
    segments, info = _model.transcribe(
        load_audio(video),
        word_timestamps=True,
        initial_prompt=FILLER_PROMPT + (prompt or ""),
        vad_filter=False,  # keep every pause so cuts are exact
    )
    if progress:
        progress(0.0)
    words = []
    for seg in segments:
        for w in seg.words or []:
            words.append({"w": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3)})
        if progress and info.duration:
            progress(min(1.0, seg.end / info.duration))

    phrases, cur = [], []
    for i, w in enumerate(words):
        if cur:
            gap = w["start"] - words[cur[-1]]["end"]
            if gap >= PHRASE_GAP or END_PUNCT.search(words[cur[-1]]["w"]):
                phrases.append(cur)
                cur = []
        cur.append(i)
    if cur:
        phrases.append(cur)

    data = {
        "video": str(Path(video).resolve()),
        "duration": round(info.duration, 3),
        "prompt": prompt,
        "words": words,
        "phrases": [
            {
                "id": n + 1,
                "text": " ".join(words[i]["w"] for i in idx),
                "start": words[idx[0]]["start"],
                "end": words[idx[-1]]["end"],
                "words": idx,
            }
            for n, idx in enumerate(phrases)
        ],
    }
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--model", default="small.en")
    ap.add_argument("--prompt", default="", help="names/words Whisper should spell right")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    video = Path(args.video)
    import settings
    out = Path(args.out) if args.out else settings.data_dir() / "edits" / f"{video.stem}.words.json"
    print(f"Loading model {args.model} (first run downloads ~500 MB)...")
    data = transcribe(video, out, args.prompt, args.model,
                      lambda f: print(f"\r{f:5.0%}", end=""))
    print(f"\n{len(data['words'])} words in {len(data['phrases'])} phrases -> {out}")
    for p in data["phrases"]:
        print(f"  [{p['id']:>3}] {p['start']:6.1f}s  {p['text']}")


if __name__ == "__main__":
    main()
