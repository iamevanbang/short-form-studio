"""Our glue around the ContentSkills scripts in third_party/contentskills/ (MIT, Copyright (c) 2026 Blotato,
https://github.com/blotato/contentskills). Those files are unmodified copies; everything in this file is ours: it
converts our edit (cut words, cut phrases, zoom per phrase) into their command-line options, runs them, caches the
results, and converts their output back into our segments.

  precise_segments()  pipeline/cut.py      cut points moved to where the voice really starts and stops
  scan_noises()       pipeline/cut_scan.py coughs, clicks and breaths with no word of their own
  levelled_audio()    pipeline/level.py    the voice evened out phrase by phrase
  mix()               pipeline/sounds.py   loudness, optional voice polish, sound effects under the voice
"""
import hashlib
import functools
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CS = ROOT / "third_party" / "contentskills"
PIPE = CS / "pipeline"
SFX = CS / "library" / "_shared" / "sfx"
SAFE_ZONE = CS / "library" / "_shared" / "safe-zone.json"
import settings  # noqa: E402
WORK = None


def _repoint():
    global WORK
    WORK = settings.data_dir() / "cuts"


settings.on_change(_repoint)

# Which effect plays when a graphic appears (a graphic's own "sound" overrides it; "none" = silent)
DEFAULT_SFX = {"hook": "pop", "stat": "impact", "list-heading": "swish", "list-item": "pop_hi"}
# Airy noise sweeps vanish under a talking voice at the default -14 dB, so they play 4 dB louder (-10 hits the mixer's cap).
SFX_GAIN = {"impact": -10, "swish": -10, "whoosh": -10, "whoosh_fast": -10, "whoosh_low": -10}


def sfx_catalog():
    return json.loads((SFX / "catalog.json").read_text(encoding="utf-8"))["items"]


# The studio runs under pythonw.exe (no console). A script started with pythonw gives every ffmpeg it
# launches its own console window, which flashes on screen. So run the scripts with console python.exe
# in a hidden console (CREATE_NO_WINDOW): their ffmpeg calls share that hidden console instead.
_PY = Path(sys.executable)
if _PY.name.lower() == "pythonw.exe" and _PY.with_name("python.exe").exists():
    _PY = _PY.with_name("python.exe")
_QUIET = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


def _run(args):
    r = subprocess.run([str(_PY), *map(str, args)], capture_output=True, text=True, cwd=str(CS), **_QUIET)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[-1500:])
    return r.stdout


def _key(*parts):
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _words_file(name, words_data):
    """Their scripts read {"words": [{"text", "start", "end"}]}."""
    WORK.mkdir(exist_ok=True)
    f = WORK / f"{name}.cs-words.json"
    data = {"words": [{"text": w["w"], "start": w["start"], "end": w["end"]} for w in words_data["words"]]}
    text = json.dumps(data)
    if not f.exists() or f.read_text(encoding="utf-8") != text:
        f.write_text(text, encoding="utf-8")
    return f


def _spans(ids):
    """[1, 2, 3, 7] -> "1-3,7" (their --drop / --keep format)."""
    ids, out = sorted(ids), []
    for i in ids:
        if out and i == out[-1][1] + 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return ",".join(f"{a}-{b}" if a != b else f"{a}" for a, b in out)


def _cached(path, key, make):
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("key") == key:
                return data["value"]
        except ValueError:
            pass
    value = make()
    path.write_text(json.dumps({"key": key, "value": value}), encoding="utf-8")
    return value


# ---------------- cut points ----------------
def precise_segments(name, words_data, edit):
    """Our segments ({start, end, zoom, words}) with in/out points from ContentSkills' cut.py.
    Every word we keep is passed as --keep and every word we cut as --drop, so cut.py's own automatic choices
    (fillers, repeats) never override ours: it only decides where, in the sound, each cut falls."""
    words, video = words_data["words"], words_data["video"]
    phrase_of = {i: ph["id"] for ph in words_data["phrases"] for i in ph["words"]}
    cut_p, cut_w = set(edit["cutPhrases"]), set(edit["cutWords"])
    kept = [i for i in range(len(words)) if phrase_of.get(i) not in cut_p and i not in cut_w]
    if not kept:
        return []
    dropped = [i for i in range(len(words)) if i not in set(kept)]
    sounds = [(float(a), float(b)) for a, b in edit.get("cutSounds") or [] if float(b) > float(a)]
    key = _key("cut-v1", video, Path(video).stat().st_mtime, kept, edit["pauseMax"], edit["lead"], edit["tail"], sounds,
               (PIPE / "cut.py").stat().st_size)

    def make():
        plan_file = WORK / f"{name}.cs-plan.json"
        args = [PIPE / "cut.py", video, _words_file(name, words_data), plan_file,
                "--gap", edit["pauseMax"], "--pad-in", edit["lead"], "--pad-out", edit["tail"], "--keep", _spans(kept)]
        if dropped:
            args += ["--drop", _spans(dropped)]
        if sounds:
            args += ["--sounds", ",".join(f"{a:.2f}-{b:.2f}" for a, b in sounds)]
        _run(args)
        plan = json.loads(plan_file.read_text(encoding="utf-8"))
        plan_file.unlink(missing_ok=True)
        return [[s["in"], s["out"]] for s in plan["segments"]]

    pieces = _cached(WORK / f"{name}.cs-cut.json", key, make)
    zoom_of = lambda i: float(edit["zoom"].get(str(phrase_of.get(i)), 1.0))
    # each kept word goes to the piece where most of it is heard (a recogniser often starts a word a little before
    # its sound, which cut.py's in point follows)
    owner = {}
    for i in kept:
        ov = [max(0.0, min(b, words[i]["end"]) - max(a, words[i]["start"])) for a, b in pieces]
        if max(ov) > 0:
            owner[i] = ov.index(max(ov))
        else:
            mid = (words[i]["start"] + words[i]["end"]) / 2
            owner[i] = min(range(len(pieces)), key=lambda k: min(abs(mid - pieces[k][0]), abs(mid - pieces[k][1])))
    segs = []
    for k, (a, b) in enumerate(pieces):
        ws = [i for i in kept if owner[i] == k]
        if not ws:  # a tail with no word starting in it: keep it, same zoom as before
            segs.append({"start": round(a, 4), "end": round(b, 4), "zoom": segs[-1]["zoom"] if segs else 1.0, "words": []})
            continue
        start, run = a, [ws[0]]
        for i in ws[1:]:
            if zoom_of(i) != zoom_of(run[-1]):  # split for a zoom change, between the two words
                cut_at = min(max((words[run[-1]]["end"] + words[i]["start"]) / 2, start + 0.04), b - 0.04)
                segs.append({"start": round(start, 4), "end": round(cut_at, 4), "zoom": zoom_of(run[0]), "words": run})
                start, run = cut_at, []
            run.append(i)
        segs.append({"start": round(start, 4), "end": round(b, 4), "zoom": zoom_of(run[0]), "words": run})
    return [s for s in segs if s["end"] - s["start"] > 0.03]


# ---------------- noises ----------------
def scan_noises(name, words_data):
    """Coughs, clicks and breaths with no word (cut_scan.py 'sounds'), cached per take."""
    video = words_data["video"]
    key = _key("scan-v1", video, Path(video).stat().st_mtime, len(words_data["words"]))

    def make():
        report = WORK / f"{name}.cs-scan.json"
        _run([PIPE / "cut_scan.py", video, _words_file(name, words_data), report])
        data = json.loads(report.read_text(encoding="utf-8"))
        report.unlink(missing_ok=True)
        return data.get("sounds", [])

    return _cached(WORK / f"{name}.cs-scan-cache.json", key, make)


# ---------------- voice ----------------
def levelled_audio(name, words_data):
    """The take's audio with every phrase brought to an even level (level.py), as a WAV, cached."""
    video = words_data["video"]
    out = WORK / f"{name}.levelled.wav"
    stamp = WORK / f"{name}.levelled.key"
    key = _key("level-v1", video, Path(video).stat().st_mtime, len(words_data["words"]))
    if out.exists() and stamp.exists() and stamp.read_text() == key:
        return out
    report = WORK / f"{name}.levelled.json"
    _run([PIPE / "level.py", video, _words_file(name, words_data), out, "--report", report])
    stamp.write_text(key)
    return out


def sound_cues(events, graphics_list):
    """Sound effects for the graphics: one when each hook/stat/list piece appears (output seconds)."""
    first_el, cues = {}, []
    for it in events:
        if it["kind"] != "gfx":
            continue
        g = graphics_list[it["g"]]
        own = g.get("sound")
        if own == "none":
            continue
        if it["type"] == "list":
            role = "list-heading" if it["align"] == "center" else "list-item"
        else:
            role = it["type"]
            if it["g"] in first_el and it["type"] == "stat":
                continue
        if it["g"] in first_el and abs(it["a"] - first_el[it["g"]]) < 0.15:
            continue  # two pieces of one graphic appearing together: one sound
        first_el[it["g"]] = it["a"]
        name = own or DEFAULT_SFX[role]
        at = max(0.0, it["a"] + float(g.get("soundShift") or 0))   # dragged on the Sounds row of the timeline
        cues.append({"name": name, "at": round(at, 3), "gain": SFX_GAIN.get(name, -14), "g": it["g"], "dur": sound_length(name)})
    return cues


@functools.lru_cache(maxsize=None)
def sound_length(name):
    """Seconds, for drawing the sound on the timeline."""
    import wave
    try:
        with wave.open(str(SFX / f"{name}.wav")) as w:
            return round(w.getnframes() / w.getframerate(), 3)
    except Exception:
        return 0.3


def mix(src, out, sounds=(), loudness=True, polish=False):
    """sounds.py: voice to -14 LUFS (apps' level), optional voice polish, effects under the voice. Picture copied."""
    plan = {"sfxDir": str(SFX), "sounds": list(sounds), "report": str(Path(out).with_suffix(".mix.json"))}
    if loudness or polish:
        plan["voiceLufs"] = -14
    if polish:
        plan["voiceEq"] = "voice"
    plan_file = Path(out).with_suffix(".mix-plan.json")
    plan_file.write_text(json.dumps(plan), encoding="utf-8")
    part = Path(out).with_suffix(".part.mp4")      # the last good video stays until this one is complete
    try:
        _run([PIPE / "sounds.py", src, part, plan_file])
        part.replace(out)
    finally:
        part.unlink(missing_ok=True)
        plan_file.unlink(missing_ok=True)
    rep = Path(plan["report"])
    return json.loads(rep.read_text(encoding="utf-8")) if rep.exists() else {}
