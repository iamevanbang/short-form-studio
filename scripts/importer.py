"""Bring a phone video into the project in a form every other step can trust.

Phones record things that break precise editing: sideways pixels with a rotation flag,
variable frame rate, HEVC/.mov that browsers can't play, and HDR that looks washed out
when converted naively. So every import is re-encoded once to an upright, constant
frame rate, SDR, H.264 .mp4 in takes/. The untouched original goes to takes/originals/.

Usage:
  python scripts/importer.py "C:/path/IMG_1234.MOV" [--prompt "names, product words"]
"""
import argparse
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import cut
import graphics
import transcribe

ROOT = Path(__file__).resolve().parent.parent
import settings  # noqa: E402
TAKES = ORIGINALS = INCOMING = None


def _repoint():
    global TAKES, ORIGINALS, INCOMING
    TAKES = settings.data_dir() / "takes"
    ORIGINALS = TAKES / "originals"
    INCOMING = TAKES / "incoming"


settings.on_change(_repoint)

TONEMAP = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
           "tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv")


def safe_name(filename):
    stem = re.sub(r"[^A-Za-z0-9 _-]+", "", Path(filename).stem).strip() or "take"
    name, n = stem, 2
    existing = {p.stem for p in TAKES.glob("*.mp4")} | set(cut.list_projects())
    while name in existing:
        name = f"{stem}-{n}"
        n += 1
    return name


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    data = json.loads(out)
    v = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    if not v:
        raise ValueError("That file has no video track.")
    if not a:
        raise ValueError("That file has no audio track, so it can't be transcribed.")
    w, h = v["width"], v["height"]
    turn = next((x["rotation"] for x in v.get("side_data_list", []) if "rotation" in x), 0)
    if round(abs(float(turn))) % 180 == 90:
        w, h = h, w
    num, den = (v.get("avg_frame_rate") or "30/1").split("/")
    fps = int(num) / int(den) if int(den) else 30.0
    fps = min((24, 25, 30, 50, 60), key=lambda f: abs(f - fps))
    return {
        "width": w, "height": h,   # as shown: a phone's sideways pixels already turned upright
        "duration": float(data["format"].get("duration", 0)),
        "fps": fps,
        "hdr": v.get("color_transfer") in ("arib-std-b67", "smpte2084"),
        "codec": v.get("codec_name"),
    }


def working_size(w, h, frame="auto"):
    """(width, height) of the editable copy. Exports are 1080 pixels across their short side, so a 4K clip is brought
    down to that: converting it takes about a third of the time, and nothing in the export gets softer. A sideways clip
    that will be cropped to a vertical video keeps 1920 lines, because the crop only uses a narrow strip of it."""
    short = 1920 if frame == "9:16" and w > h else 1080
    if min(w, h) <= short:
        return w, h
    k = short / min(w, h)
    return round(w * k / 2) * 2, round(h * k / 2) * 2


def normalize(src, dest, progress=None, frame="auto"):
    info = probe(src)
    w, h = working_size(info["width"], info["height"], frame)
    vf = [f"scale={w}:{h}"] if (w, h) != (info["width"], info["height"]) else []   # first: HDR conversion is per pixel
    if info["hdr"]:
        vf.append(TONEMAP)
    vf += [f"fps={info['fps']}", "format=yuv420p"]
    # the graphics chip reads the phone's video when it can; if that goes wrong, the processor does it all
    try:
        _convert(src, dest, vf, info, progress, ["-hwaccel", "auto"])
    except RuntimeError:
        _convert(src, dest, vf, info, progress, [])
    return info


def _convert(src, dest, vf, info, progress, decode):
    cmd = ["ffmpeg", "-y", "-v", "error", *decode, "-i", str(src), "-vf", ",".join(vf),
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
           "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(dest)]
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as log:   # not a pipe: a full one would stall it
        _run(cmd, log, info, progress)


def _run(cmd, log, info, progress):
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=log, text=True)
    for line in proc.stdout:
        if line.startswith("out_time_us=") and progress and info["duration"]:
            try:
                progress(min(1.0, int(line.split("=")[1]) / 1e6 / info["duration"]))
            except ValueError:
                pass
    if proc.wait() != 0:
        log.seek(0)
        raise RuntimeError(log.read().strip()[-1500:])


def suggest_frame(video):
    """Wide (16:9) for a landscape clip, vertical (9:16) for anything else."""
    info = cut.probe(video)
    return "16:9" if info["width"] / max(1, info["height"]) >= 1.2 else "9:16"


def import_video(src, name, prompt="", progress=None, frame="auto"):
    """progress(stage, fraction) with stage in: converting, model (first time only: downloading it), transcribing.
    frame: "9:16", "16:9", "1:1", or "auto" (from the clip's shape). A clip much taller than the frame
    (a phone clip in a wide video) is shown whole on blurred sides instead of being cropped to a thin strip."""
    src = Path(src)
    ORIGINALS.mkdir(parents=True, exist_ok=True)
    original = ORIGINALS / f"{name}{src.suffix.lower()}"
    if src.resolve() != original.resolve():
        shutil.move(str(src), original) if src.parent == INCOMING else shutil.copy2(src, original)
    dest = TAKES / f"{name}.mp4"
    info = normalize(original, dest, lambda f: progress and progress("converting", f), frame)
    if progress and not transcribe.model_ready():
        progress("model", 0.0)
    transcribe.transcribe(dest, cut.EDITS / f"{name}.words.json", prompt,
                          progress=lambda f: progress and progress("transcribing", f))
    _, edit = cut.load(name)  # creates the default edit file
    edit["frame"] = frame if frame in graphics.FRAMES else suggest_frame(dest)
    v = cut.probe(dest)
    if cut.ratio(edit) / (v["width"] / v["height"]) > 2:   # a tall clip in a much wider frame (phone clip, wide video)
        edit["fill"] = "blur"
    cut.save_edit(name, edit)
    return {"name": name, "hdr": info["hdr"], "fps": info["fps"], "frame": edit["frame"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--prompt", default="")
    ap.add_argument("--frame", choices=("auto", *graphics.FRAMES), default="auto")
    args = ap.parse_args()
    name = safe_name(args.video)
    r = import_video(args.video, name, args.prompt,
                     lambda stage, f: print(f"\r{stage} {f:5.0%}   ", end=""), args.frame)
    print(f"\nImported as '{r['name']}'" + (" (HDR converted to SDR)" if r["hdr"] else ""))


if __name__ == "__main__":
    main()
