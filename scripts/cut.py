"""Turn a take + its edit file into a vertical (9:16), wide (16:9) or square (1:1) video.

Usage:
  python scripts/cut.py "test footage" --mode preview   # 540x960 (wide: 960x540), fast
  python scripts/cut.py "test footage" --mode final     # 1080x1920 (wide: 1920x1080), source fps, high quality
  python scripts/cut.py "test footage" --mode final --frame 16:9   # the same edit in another shape: final/<name>.wide.mp4

Reads  edits/<name>.words.json  (from transcribe.py)
       edits/<name>.edit.json   (from the editor; created with defaults if missing)
Writes review/<name>-preview.mp4  or  final/<name>.mp4  (other shapes: final/<name>.wide.mp4, .square.mp4, .vertical.mp4)
"""
import argparse
import copy
import hashlib
import json
import subprocess
from pathlib import Path

import contentskills
import color
import effects
import graphics

ROOT = Path(__file__).resolve().parent.parent
import media
import timeline
import renders
import settings  # noqa: E402  (the projects folder you chose)
EDITS = DATA = None


def _repoint():
    global EDITS, DATA
    DATA = settings.data_dir()
    EDITS = DATA / "edits"

DEFAULT_EDIT = {
    "version": 1,
    "frame": "9:16",    # "9:16" vertical short, "16:9" wide video or "1:1" square (graphics.FRAMES)
    "fill": None,       # a take of another shape: "crop" (or None) fills the frame, "blur" shows the whole shot on a blurred copy
    "alsoExport": [],   # other frames the final export also makes, e.g. ["16:9"] (final/<name>.wide.mp4)
    "srt": False,       # the final export also saves a caption file next to the video (scripts/srt.py)
    "cutPhrases": [],   # phrase ids removed entirely
    "cutWords": [],     # word indexes removed
    "zoom": {},         # {"<phrase id>": 1.15}  punch-in per phrase
    "color": {},        # {"b", "c", "s", "w"}: brightness, contrast, saturation, warmth, -100 to 100 (scripts/color.py)
    "clipColors": [],   # the same for one clip, instead of the whole video's
    "cropX": 0.5,       # 0 = left edge, 1 = right edge of the frame
    "cropY": 0.4,       # only matters when zoomed in
    "pauseMax": 0.35,   # longer silences between kept words get shrunk
    "lead": 0.08,       # seconds kept before a word after a cut
    "tail": 0.15,       # seconds kept after a word before a cut
    "holdSec": 0.8,     # freeze on the last frame at the end
    "transitions": {},  # {"<first word after a join>": {"t": "WhipPan", "dur": 0.5}} between clips (scripts/transitions.py)
    "effects": [],  # video effects on words (scripts/effects.py, ContentSkills effects engine)
    "keepTiming": False,  # True = keep the video's own pacing: no pause shortening or trimming, only cut what you cut
    "captionX": None,   # caption left-right spot for the whole video (0.5 = centered); None = centered
    "captionY": None,   # caption height override (0 = top, 1 = bottom); None = the style's
    "style": None,      # styles/<id>.json; None = the default style
    "capPos": {},       # {"<phrase id>": {"x": 0.5, "y": 0.6}} caption position per phrase
    "look": {},         # {"captions": {...}} this video's own caption font, size and colors (graphics.py LOOKS)
    "capLook": {},      # {"<phrase id>": {...}} the same for one phrase's captions
    "captions": True,   # running word-by-word captions (style in graphics.py / styles/)
    "graphics": [],     # hook titles, stats, lists: see graphics.py
    "visuals": [],      # clips from 🧪 Render Lab on the lane above the video (scripts/renders.py)
    "notes": [],        # notes from the editor for Claude
    "fixes": {},        # {"<word index>": "Spelling"} caption spelling fixes
    "emph": [],         # word indexes drawn bigger in the emphasis color
    "hideCaps": [],     # phrase ids with no captions
    "capRange": {},     # phrase id -> [first word, last word] that gets captions (the timeline's caption handles)
    "splits": [],       # source seconds where a clip was sliced on the timeline (scripts/timeline.py)
    "cutRanges": [],    # [[start, end], ...] source seconds removed on the timeline
    "gaps": [],         # the parts of cutRanges whose space is still held open (black, silent) until closed
    "cutSounds": [],    # [[start, end], ...] source seconds: coughs/clicks/breaths removed (Clean up)
    "preciseCuts": True,  # cut points from the sound (ContentSkills cut.py) in renders
    "audio": {"level": True, "loudness": True, "polish": False, "sfx": True},
    "autoCuts": [],     # Clean up's cuts: [{"id", "kind", "words", "phrase", "label"}], so each can be undone
}
FONTS = ROOT / "fonts"

SIZES = {"preview": (540, 960), "final": (1080, 1920)}  # vertical; size() gives any frame's


def size(edit, mode):
    """Output width and height for this project's frame: final = full size, preview = half."""
    w, h = graphics.FRAMES[graphics.frame_of(edit)]
    return (w, h) if mode == "final" else (w // 2, h // 2)


def ratio(edit):
    w, h = graphics.FRAMES[graphics.frame_of(edit)]
    return w / h


def in_frame(edit, frame):
    """The same edit in another shape (for "also export")."""
    return {**edit, "frame": frame} if frame in graphics.FRAMES else edit


def shape_path(name, frame):
    """Where a final export in another shape goes: final/<name>.wide.mp4 (.square / .vertical)."""
    return DATA / "final" / f"{name}.{graphics.FRAME_NAMES[frame]}.mp4"


def blurred(edit, W, H):
    """True when this take is shown whole on a blurred copy of itself (a take of another shape, fill "blur")."""
    return edit.get("fill") == "blur" and abs((W / H) / ratio(edit) - 1) > 0.02


def picture(edit, info, zoom, w, h, src, out, tint=None):
    """The take's picture in the frame (framed, below), with its color settings (tint, from a segment's "color") on it."""
    if not tint:
        return framed(edit, info, zoom, w, h, src, out)
    return framed(edit, info, zoom, w, h, src, f"{out}t") + f";[{out}t]{color.filters(tint, info)}[{out}]"


def framed(edit, info, zoom, w, h, src, out):
    """ffmpeg filters from a video stream (src: "[0:v]" plus any filters ending in ",") to a w x h picture [out]:
    cropped to the frame, or (fill "blur") the whole shot fitted in, on a blurred, darkened copy that fills it."""
    W, H = info["width"], info["height"]
    if not blurred(edit, W, H):
        x, y, cw, ch = crop_box(W, H, edit["cropX"], edit["cropY"], zoom, ratio(edit))
        return f"{src}crop={cw}:{ch}:{x}:{y},scale={w}:{h}:flags=lanczos,setsar=1[{out}]"
    x, y, cw, ch = crop_box(W, H, edit["cropX"], edit["cropY"], zoom, W / H)   # a zoom punches in on the shot itself
    bw, bh = max(2, w // 8 * 2), max(2, h // 8 * 2)   # the blur works on a quarter-size copy: fast and soft
    return (f"{src}split[{out}a][{out}b];"
            f"[{out}a]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},boxblur=10:2,"
            f"eq=brightness=-0.08,scale={w}:{h},setsar=1[{out}g];"
            f"[{out}b]crop={cw}:{ch}:{x}:{y},scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2"
            f":flags=lanczos,setsar=1[{out}p];"
            f"[{out}g][{out}p]overlay=(W-w)/2:(H-h)/2[{out}]")
FADE = 0.03
BLACK = "drawbox=color=black:t=fill,"  # the picture of a gap held open on the timeline
settings.on_change(_repoint)


def paths(name):
    return {
        "words": EDITS / f"{name}.words.json",
        "edit": EDITS / f"{name}.edit.json",
        "preview": DATA / "review" / f"{name}-preview.mp4",
        "final": DATA / "final" / f"{name}.mp4",
    }


def list_projects():
    return sorted(p.name[: -len(".words.json")] for p in EDITS.glob("*.words.json"))


def load(name):
    p = paths(name)
    words = json.loads(p["words"].read_text(encoding="utf-8"))
    if not Path(words["video"]).exists():  # the projects folder moved: the take is in its takes folder
        moved = DATA / "takes" / Path(words["video"]).name
        if moved.exists():
            words["video"] = str(moved)
    if p["edit"].exists():
        edit = {**copy.deepcopy(DEFAULT_EDIT), **json.loads(p["edit"].read_text(encoding="utf-8"))}
        edit["audio"] = {**DEFAULT_EDIT["audio"], **(edit.get("audio") or {})}
    else:
        edit = copy.deepcopy(DEFAULT_EDIT)
        edit["style"] = graphics.settings().get("defaultStyle")
        save_edit(name, edit)
    return words, edit


def save_edit(name, edit):
    """Write to a temp file, then swap it in, so a read at the same moment never sees a half-written file."""
    import os, time
    dst = paths(name)["edit"]
    tmp = dst.with_name(dst.name + ".tmp")
    tmp.write_text(json.dumps(edit, indent=1), encoding="utf-8")
    for attempt in range(20):
        try:
            os.replace(tmp, dst)
            return
        except PermissionError:   # Windows: someone is reading it right now
            time.sleep(0.02)
    dst.write_text(tmp.read_text(encoding="utf-8"), encoding="utf-8")
    tmp.unlink(missing_ok=True)


def probe(video):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate,color_space", "-of", "json", str(video)],
        capture_output=True, text=True, check=True,
    ).stdout
    s = json.loads(out)["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    return {"width": s["width"], "height": s["height"], "fps": round(int(num) / int(den), 3), "matrix": s.get("color_space") or "unknown"}


def as_players_do(info):
    """A filter that turns the picture into RGB. Many phone and screen videos don't say which kind of color they use: players
    take HD ones for bt709, FFmpeg takes them for bt601, and the colors would come out a little different."""
    return "scale=in_color_matrix=bt709,format=bgr24" if info.get("matrix", "unknown") == "unknown" and info["height"] >= 720 else "null"


def drawn_colors(info):
    """The start of the filters that lay a drawn clip over the take: the same kind of color as the take, tag included.
    With a tag the take doesn't have, FFmpeg would convert the clip once more and its colors would come out too strong."""
    known = info.get("matrix", "unknown") != "unknown"
    matrix = "bt709" if known or info["height"] >= 720 else "bt601"
    return f"scale=out_color_matrix={matrix}:out_range=tv:flags=accurate_rnd+full_chroma_int,{'' if known else 'setparams=colorspace=unknown,'}"


def crop_box(W, H, cropX, cropY, zoom, ratio=9 / 16):
    """The biggest crop of the source in the frame's shape (width / height = ratio; 9:16 unless given),
    shrunk by zoom. Returns x, y, w, h in source pixels."""
    if W / H > ratio:
        cw, ch = H * ratio, H
    else:
        cw, ch = W, W / ratio
    cw, ch = cw / zoom, ch / zoom
    x, y = (W - cw) * cropX, (H - ch) * cropY
    even = lambda v: int(v) // 2 * 2
    return even(x), even(y), even(cw), even(ch)


def build_segments(words_data, edit):
    """The clips of the video: the kept words, then the timeline's slices, removed areas and gaps."""
    return color.tint(timeline.apply(word_segments(words_data, edit), words_data["words"], edit), words_data["words"], edit)


def word_segments(words_data, edit):
    words = words_data["words"]
    duration = words_data["duration"]
    phrase_of = {}
    for ph in words_data["phrases"]:
        for i in ph["words"]:
            phrase_of[i] = ph["id"]
    cut_p, cut_w = set(edit["cutPhrases"]), set(edit["cutWords"])
    zoom_of = lambda i: float(edit["zoom"].get(str(phrase_of[i]), 1.0))
    kept = [i for i in range(len(words)) if phrase_of[i] not in cut_p and i not in cut_w]
    if edit.get("keepTiming") or not words:      # nobody speaks: there are no pauses to shorten, so all of it is the video
        return keep_timing_segments(words, duration, kept, zoom_of)

    runs = []
    for i in kept:
        if runs:
            prev = runs[-1][-1]
            gap = words[i]["start"] - words[prev]["end"]
            if i == prev + 1 and gap <= edit["pauseMax"] and zoom_of(i) == zoom_of(prev):
                runs[-1].append(i)
                continue
        runs.append([i])

    segs = []
    for run in runs:
        a, b = run[0], run[-1]
        s = words[a]["start"] - edit["lead"]
        s = max(s, words[a - 1]["end"] if a > 0 else 0.0)
        e = words[b]["end"] + edit["tail"]
        e = min(e, words[b + 1]["start"] if b + 1 < len(words) else duration)
        if segs and segs[-1]["words"][-1] == a - 1:
            # split only for a zoom change: butt-join exactly, no lost or doubled audio
            s = segs[-1]["end"] = min(segs[-1]["end"], max(s, words[a - 1]["end"]))
        segs.append({"start": round(s, 3), "end": round(e, 3), "zoom": zoom_of(a), "words": run})
    return [s for s in segs if s["end"] - s["start"] > 0.05]


def keep_timing_segments(words, duration, kept, zoom_of):
    """The whole video as filmed (pauses, silent transitions, intro and outro), minus only the
    words the user cut. Splits only where the zoom changes, halfway between two words."""
    keep = set(kept)
    spans, i = [], 0
    while i < len(words):  # each run of cut words is removed as spoken, nothing around it
        if i in keep:
            i += 1
            continue
        j = i
        while j + 1 < len(words) and j + 1 not in keep:
            j += 1
        spans.append((words[i]["start"], words[j]["end"]))
        i = j + 1
    pieces, t = [], 0.0
    for a, b in spans:
        if a > t:
            pieces.append((t, a))
        t = max(t, b)
    if duration > t:
        pieces.append((t, duration))
    segs, last_zoom = [], 1.0
    for a, b in pieces:
        ws = [i for i in kept if words[i]["start"] >= a - 1e-3 and words[i]["end"] <= b + 1e-3]
        cur, run = a, []
        for i in ws:
            if run and zoom_of(i) != zoom_of(run[-1]):
                at = (words[run[-1]]["end"] + words[i]["start"]) / 2
                segs.append({"start": round(cur, 3), "end": round(at, 3), "zoom": zoom_of(run[0]), "words": run})
                cur, run = at, []
            run.append(i)
        last_zoom = zoom_of(run[0]) if run else last_zoom
        segs.append({"start": round(cur, 3), "end": round(b, 3), "zoom": last_zoom, "words": run})
    return [s for s in segs if s["end"] - s["start"] > 0.05]


def render_segments(name, words_data, edit):
    """What a render cuts: precise (sound-aware) cut points unless turned off; word timings if that fails."""
    live = build_segments(words_data, edit)

    def timed(segs):
        if not edit.get("cutRanges"):
            return color.tint(segs, words_data["words"], edit)   # slices alone change nothing in the picture
        whole = {(s["start"], s["end"]) for s in segs}
        segs = color.tint(timeline.apply(segs, words_data["words"], edit), words_data["words"], edit)
        # sound-aware cuts can reach a little past a removed clip: drop a wordless scrap the timeline doesn't show
        shown = lambda s: sum(max(0.0, min(s["end"], v["end"]) - max(s["start"], v["start"]))
                              for v in live if not v.get("gap")) >= (s["end"] - s["start"]) / 2
        segs = [s for s in segs if s["words"] or s.get("gap") or (s["start"], s["end"]) in whole or shown(s)]
        while segs and segs[-1].get("gap"):
            segs.pop()
        return timeline.join(segs, edit)

    if edit.get("preciseCuts", True) and not edit.get("keepTiming") and words_data["words"]:
        try:
            return timed(contentskills.precise_segments(name, words_data, edit))
        except Exception as e:  # never block a render on it
            print(f"precise cuts unavailable ({e}); using word timings")
    return timeline.join(live, edit)


def overlays(words_data, edit, segs, fps, wh, flat=False):
    """What goes over the joined clips, in order: transitions, then renders."""
    import transitions
    return [*transitions.items(words_data, edit, segs, fps, wh, flat), *renders.items(edit, segs, fps, wh, strict=True)]


def animations(name, mode, frame=None, flat=False):
    """The animations one render needs (scripts/renders.py items): the same cut points, size and frame rate it will use."""
    words_data, edit = load(name)
    if not edit.get("visuals") and not edit.get("transitions"):
        return []
    if frame:
        edit = in_frame(edit, frame)
    segs = render_segments(name, words_data, edit)
    return overlays(words_data, edit, segs, probe(words_data["video"])["fps"], size(edit, mode), flat)


# what only changes the text. The page draws text live over the preview, so these never make a preview out of date
TEXT_ONLY = ("version", "notes", "alsoExport", "srt", "autoCuts", "captions", "capPos", "captionX", "captionY", "fixes", "emph",
             "hideCaps", "capRange", "look", "capLook", "style")


def picture_mark(edit):
    """Changes when the picture or the sound of a preview would. Kept with each preview."""
    e = {k: v for k, v in {**DEFAULT_EDIT, **edit}.items() if k not in TEXT_ONLY and (v or k not in ("color", "clipColors"))}
    e["graphics"] = [{k: ([{"word": x.get("word")} for x in v] if k in ("lines", "items") else v) for k, v in g.items()
                      if k not in ("dx", "dy", "look", "text", "heading")} for g in e["graphics"]]      # their sounds are in it
    return hashlib.sha1(json.dumps(e, sort_keys=True).encode()).hexdigest()


def preview_state(name, edit):
    """"none", "old" (something in the picture or sound changed since) or "ok". A preview with text burned in
    (from version 1.0.2 and before) counts as none: its captions would sit under the live ones."""
    f = paths(name)["preview"]
    try:
        d = json.loads(f.with_suffix(".segs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "none"
    if not f.exists() or d.get("text", True):
        return "none"
    return "ok" if d.get("mark") == picture_mark(edit) else "old"


def frame_shot(name, view, t, out, drawn=None):
    """One frame exactly as the viewer would see it, saved as a JPEG for a note to Claude.
    view 'live': t is a time in the source take; the frame gets the crop, zoom, captions and graphics
    the render would give it. 'preview'/'final': t is a time in that rendered file.
    drawn: a PNG of the animation showing right now, from the studio's page."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    words_data, edit = load(name)
    if view in ("preview", "final"):
        src, draw, ass = paths(name)[view], [], out.with_suffix(".ass")
        if view == "preview" and preview_state(name, edit) != "none":     # its text is drawn live, so draw it here too
            style = graphics.style_for(edit)
            ass.write_text(graphics.events_to_ass(graphics.build_events(words_data, edit, render_segments(name, words_data, edit), style), style), encoding="utf-8")
            esc = lambda p: p.resolve().as_posix().replace(":", "\\:")
            draw = ["-vf", f"setpts=PTS-STARTPTS+{t:.3f}/TB,ass=filename='{esc(ass)}':fontsdir='{esc(FONTS)}'"]
        try:
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", str(src), *draw, "-frames:v", "1",
                            "-q:v", "3", str(out)], check=True, capture_output=True)
        finally:
            ass.unlink(missing_ok=True)
        return out
    src = words_data["video"]
    info = probe(src)
    segs = build_segments(words_data, edit)
    seg = next((s for s in segs if s["start"] - 0.02 <= t < s["end"]), None) or min(
        segs, key=lambda s: min(abs(t - s["start"]), abs(t - s["end"])))
    t = min(max(t, seg["start"]), seg["end"] - 0.01)
    t_out = graphics.Timeline(segs).out(t)
    style = graphics.style_for(edit)
    ass = out.with_suffix(".ass")
    ass.write_text(graphics.events_to_ass(graphics.build_events(words_data, edit, segs, style), style), encoding="utf-8")
    esc = lambda p: p.resolve().as_posix().replace(":", "\\:")
    (fw, fh), (pw, ph) = size(edit, "final"), size(edit, "preview")
    pic, more, under = out.with_suffix(".visual.png"), [], ";"
    on = bool(drawn)
    if on:      # an animation covers the picture here
        pic.write_bytes(drawn)
        more, under = ["-i", str(pic)], f";[1:v]scale={fw}:{fh}[an];[pv][an]overlay=eof_action=repeat[pw];"
    fc = (picture(edit, info, seg["zoom"], fw, fh, f"[0:v]setpts=PTS-STARTPTS+{t_out:.3f}/TB,{BLACK if seg.get('gap') else ''}", "pv", seg.get("color"))
          + under + f"[{'pw' if on else 'pv'}]ass=filename='{esc(ass)}':fontsdir='{esc(FONTS)}',scale={pw}:{ph}[o]")
    try:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", str(src), *more, "-frames:v", "1",
                        "-filter_complex", fc, "-map", "[o]", "-q:v", "3", str(out)], check=True, capture_output=True)
    finally:
        ass.unlink(missing_ok=True)
        pic.unlink(missing_ok=True)
    return out


def render(name, mode="preview", progress=None, frame=None, flat=False, text=False):
    """Render the preview or final. Only the final has captions and titles in it: the studio draws them live over a
    preview, where they can still be edited (text=True burns them into a preview too, for looking at it elsewhere). frame: the final in another shape (final/<name>.wide.mp4 and so on).
    flat: 3D animations in their flat version (this computer can't show 3D)."""
    words_data, edit = load(name)
    if frame and frame != graphics.frame_of(edit):
        edit = in_frame(edit, frame)
    else:
        frame = None
    src = words_data["video"]
    info = probe(src)
    audio = edit.get("audio") or {}
    prog = (lambda f: progress(f * 0.8)) if progress else None
    segs = render_segments(name, words_data, edit)
    voice = str(contentskills.levelled_audio(name, words_data)) if audio.get("level", True) and words_data["words"] else src   # it levels speech
    if not segs:
        raise ValueError("Nothing kept: every phrase is cut.")
    out_w, out_h = size(edit, mode)
    final_out = shape_path(name, frame) if frame else paths(name)[mode]
    final_out.parent.mkdir(parents=True, exist_ok=True)
    out = final_out.with_name(final_out.stem + ".raw.mp4")

    cmd = ["ffmpeg", "-y", "-v", "error"]
    chains = []
    k = len(segs)
    for sg in segs:
        cmd += ["-ss", f"{sg['start']:.3f}", "-to", f"{sg['end']:.3f}", "-i", src]
    for sg in segs if voice != src else []:  # the levelled voice, cut at the same points
        cmd += ["-ss", f"{sg['start']:.3f}", "-to", f"{sg['end']:.3f}", "-i", voice]
    at, f0 = 0.0, 0
    for n, sg in enumerate(segs):
        # each piece is a whole number of frames, counted from the start of the video, and its sound is exactly as long:
        # otherwise every cut could add a frame, and the words would slowly drift away from the captions and animations
        at += sg["end"] - sg["start"]
        f1 = max(f0 + 1, int(at * info["fps"] + 0.5))
        nf, d, f0 = f1 - f0, (f1 - f0) / info["fps"], f1
        chains.append(picture(edit, info, sg["zoom"], out_w, out_h, f"[{n}:v]setpts=PTS-STARTPTS,fps={info['fps']},tpad=stop_mode=clone:stop=2,trim=end_frame={nf},{BLACK if sg.get('gap') else ''}", f"v{n}", sg.get("color")))
        chains.append(
            f"[{n + k if voice != src else n}:a]asetpts=PTS-STARTPTS,{'volume=0,' if sg.get('gap') else ''}aformat=sample_rates=48000:channel_layouts=stereo,"
            f"atrim=duration={d:.6f},apad=whole_dur={d:.6f},"
            f"afade=t=in:d={FADE},afade=t=out:st={max(0, d - FADE):.3f}:d={FADE}[a{n}]"
        )
    joined = "".join(f"[v{n}][a{n}]" for n in range(len(segs)))
    hold = 0.0 if edit.get("keepTiming") or not words_data["words"] else edit["holdSec"]  # an already-edited video has its own ending
    style = graphics.style_for(edit)
    shown = renders.ready(overlays(words_data, edit, segs, info["fps"], (out_w, out_h), flat))   # stops here if one isn't drawn yet
    heard = [n for n, (it, _) in enumerate(shown) if it.get("sound")]        # videos someone added, with their sound on
    chains.append(f"{joined}concat=n={len(segs)}:v=1:a=1[{'vj' if shown else 'vc'}][{'av' if heard else 'ac'}]")
    ass = final_out.with_suffix(".ass")
    first, under = (2 * k if voice != src else k), "vj"
    if shown:      # over the joined picture, under effects, captions and titles; the voice isn't touched
        chains.append(f"[vj]fps={info['fps']}[vk]")
        under = "vk"
    for n, (it, clip) in enumerate(shown):
        xy, top = "", "vc" if n == len(shown) - 1 else f"vj{n}"
        if it.get("media"):         # someone's own photo or video: read straight from its file
            count = it["f1"] - it["f0"]
            how, fit, x, y = media.layer(clip, it["media"]["kind"], it["media"]["rect"], (out_w, out_h), it["skip"], count, info["fps"])
            cmd += how
            chains.append(f"[{first + n}:v]{fit}{color.layer(it.get('color'))}{drawn_colors(info)}format=yuva420p,setsar=1,settb=1/90000,setpts=(N+{it['f0']}-0.25)/{info['fps']}/TB[mg{n}]")
            chains.append(f"[{under}][mg{n}]overlay={x}:{y}:eof_action=pass:enable='between(n,{it['f0']},{it['f1'] - 1})'[{top}]")
            under = top
            if n in heard:
                d, at = count / info["fps"], it["f0"] / info["fps"]
                chains.append(f"[{first + n}:a]asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo,atrim=duration={d:.6f},"
                              f"afade=t=in:d={FADE},afade=t=out:st={max(0, d - FADE):.3f}:d={FADE},volume={it['sound']:.3f},adelay={round(at * 1000)}:all=1[ma{n}]")
            continue
        cmd += ["-i", str(clip)]
        # frame numbers, not seconds: f0 is the first frame it covers, f1 the first it doesn't. The quarter frame makes
        # sure frame k of the clip is there when frame f0 + k of the video is drawn, whatever the rounding.
        piece = f"trim=start_frame={it['skip']}:end_frame={it['skip'] + it['f1'] - it['f0']}," if "skip" in it else ""     # sliced
        chains.append(f"[{first + n}:v]{piece}{color.layer(it.get('color'))}{drawn_colors(info)}"
                      f"format={'yuva420p' if it['entry']['mode'] == 'overlay' else 'yuv420p'},setsar=1,settb=1/90000,setpts=(N+{it['f0']}-0.25)/{info['fps']}/TB[mg{n}]")
        chains.append(f"[{under}][mg{n}]overlay=eof_action=pass:enable='between(n,{it['f0']},{it['f1'] - 1})'[{top}]")
        under = top
    if heard:
        chains.append("[av]" + "".join(f"[ma{n}]" for n in heard) + f"amix=inputs={len(heard) + 1}:duration=first:normalize=0[ac]")
    events = graphics.build_events(words_data, edit, segs, style)
    burn = mode == "final" or text
    ass.write_text(graphics.events_to_ass(events if burn else [], style), encoding="utf-8")
    esc = lambda p: p.resolve().as_posix().replace(":", "\\:")
    quality = (["-preset", "veryfast", "-crf", "28", "-b:a", "96k"] if mode == "preview"
               else ["-preset", "slow", "-crf", "17", "-b:a", "192k"])
    encode = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(info["fps"]),
              "-c:a", "aac", *quality, "-movflags", "+faststart"]
    total = sum(s["end"] - s["start"] for s in segs) + hold
    graph = final_out.with_suffix(".filter.txt")
    fx_spans = effects.spans(words_data, edit, segs) if edit.get("effects") else []
    if fx_spans:  # effects (ContentSkills effects engine): frames go through Python before captions are drawn
        render_with_effects(cmd, [*chains, f"[vc]{as_players_do(info)}[vr]"], fx_spans, ass, hold, out_w, out_h, info["fps"], encode, total, graph, out, prog)
    else:
        chains.append(f"[vc]ass=filename='{esc(ass)}':fontsdir='{esc(FONTS)}'[vg]")
        chains.append(f"[vg]tpad=stop_mode=clone:stop_duration={hold}[vo]")
        chains.append(f"[ac]apad=pad_dur={hold}[ao]")
        graph.write_text(";\n".join(chains), encoding="utf-8")
        cmd += ["-/filter_complex", str(graph), "-map", "[vo]", "-map", "[ao]", *encode,
                "-progress", "pipe:1", "-nostats", str(out)]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for line in proc.stdout:
            if line.startswith("out_time_us=") and prog:
                try:
                    prog(min(1.0, int(line.split("=")[1]) / 1e6 / total))
                except ValueError:
                    pass
        err = proc.stderr.read()
        if proc.wait() != 0:
            raise RuntimeError(err.strip()[-1500:])
    graph.unlink(missing_ok=True)

    # sound: loudness, optional voice polish and sound effects (ContentSkills sounds.py); the picture is copied
    cues = contentskills.sound_cues(events, edit.get("graphics", [])) if audio.get("sfx", True) else []
    cues += renders.cues([i for i, _ in shown])
    if cues or audio.get("loudness", True) or audio.get("polish"):
        contentskills.mix(out, final_out, cues, audio.get("loudness", True), audio.get("polish", False))
        out.unlink(missing_ok=True)
    else:
        out.replace(final_out)
    # the render's real cut points, so the studio's playhead and markers line up with what plays
    final_out.with_suffix(".segs.json").write_text(json.dumps(
        {"segments": [[round(s["start"], 4), round(s["end"], 4)] for s in segs], "hold": hold,
         "text": burn, "mark": picture_mark(edit)}), encoding="utf-8")
    if progress:
        progress(1.0)
    return final_out


def render_with_effects(cmd, chains, fx_spans, ass, hold, w, h, fps, encode, total, graph, out, prog):
    """Two ffmpegs with Python between them: the first cuts and joins the clips and hands over raw frames
    (and writes the joined sound to a file); Python runs the frames through the effects; the second draws
    captions and titles on top and encodes."""
    import tempfile
    esc = lambda p: p.resolve().as_posix().replace(":", "\\:")
    graph.write_text(";\n".join(chains), encoding="utf-8")
    tmp = Path(tempfile.mkdtemp(prefix="fx-"))
    wav, err1, err2 = tmp / "sound.wav", tmp / "cut.log", tmp / "draw.log"
    first = [*cmd, "-/filter_complex", str(graph), "-map", "[vr]", "-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:1",
             "-map", "[ac]", "-c:a", "pcm_s16le", str(wav)]
    draw = (f"[0:v]ass=filename='{esc(ass)}':fontsdir='{esc(FONTS)}',"
            f"tpad=stop_mode=clone:stop_duration={hold}[vo]")
    try:
        with open(err1, "w") as e1, open(err2, "w") as e2:
            p1 = subprocess.Popen(first, stdout=subprocess.PIPE, stderr=e1)
            # the sound file is only complete once the first ffmpeg ends, so the frames go to a near-lossless file first
            mid = tmp / "fx.mkv"
            p2 = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
                                   "-s", f"{w}x{h}", "-r", str(fps), "-i", "pipe:0",
                                   # back from RGB: say which kind of color this is, or players show it a little too strong
                                   "-vf", "scale=out_color_matrix=bt709:out_range=tv,setparams=colorspace=bt709:range=tv",
                                   "-c:v", "libx264", "-preset", "ultrafast", "-crf", "8", "-pix_fmt", "yuv420p", str(mid)],
                                  stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=e2)
            frames = int(round((total - hold) * fps))
            effects.filter_frames(p1, p2, w, h, fps, fx_spans, frames,
                                  (lambda f: prog(f * 0.85)) if prog else None)
            r1, r2 = p1.wait(), p2.wait()
        if r1 or r2:
            raise RuntimeError((err1.read_text() + err2.read_text()).strip()[-1500:] or "effects render failed")
        last = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(mid), "-i", str(wav), "-filter_complex",
                               draw + f";[1:a]apad=pad_dur={hold}[ao]", "-map", "[vo]", "-map", "[ao]", *encode,
                               str(out)], capture_output=True, text=True)
        if last.returncode:
            raise RuntimeError(last.stderr.strip()[-1500:])
        if prog:
            prog(1.0)
    finally:
        for f in tmp.iterdir():
            f.unlink(missing_ok=True)
        tmp.rmdir()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--mode", choices=SIZES, default="preview")
    ap.add_argument("--frame", choices=list(graphics.FRAMES), help="final export in another shape")
    ap.add_argument("--flat", action="store_true", help="3D animations in their flat version")
    ap.add_argument("--text", action="store_true", help="draw captions and titles into a preview (the studio draws them live instead)")
    args = ap.parse_args()
    try:
        out = render(args.name, args.mode, lambda f: print(f"\r{f:5.0%}", end=""), args.frame, args.flat, args.text)
    except renders.Missing as e:
        raise SystemExit("\n" + str(e).replace("✨ ", "").replace("“", '"').replace("”", '"'))   # any console can print this
    print(f"\n-> {out}")


if __name__ == "__main__":
    main()
