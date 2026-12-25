"""Your own photos and videos on the lane above the main video, next to the renders (scripts/renders.py places both).

A file is kept once, under a name made from its content, in `media` in the projects folder: photos as PNG (the page turns them
upright and into screen colors first), videos as H.264 the page can play and step through. FFmpeg lays them over the picture
itself, so nothing has to be drawn ahead of time. The files people picked are never touched."""
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

import settings

ID = re.compile(r"m[0-9a-f]{20}")
SIDE = 2160                 # a photo's longest side; a video's short side is 1080, like a take's
PHOTO_SECONDS = 3600.0      # a photo can stay as long as anyone wants
NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}


class MediaError(ValueError):
    """Something wrong with a file someone added, in words they can act on."""


def folder():
    d = settings.data_dir() / "media"
    d.mkdir(parents=True, exist_ok=True)
    return d


@lru_cache(256)
def _read(f, mtime):
    return json.loads(Path(f).read_text(encoding="utf-8"))


def load(i):
    """{id, kind: "photo" | "video", title, file, w, h, seconds, fps, audio}, or None. Don't change what it returns."""
    if not isinstance(i, str) or not ID.fullmatch(i):
        return None
    f = folder() / f"{i}.json"
    try:
        m = _read(str(f), f.stat().st_mtime_ns)
        return m if (folder() / m["file"]).is_file() else None
    except (OSError, ValueError, KeyError):
        return None


def path(m):
    return folder() / m["file"]


def _probe(src):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", "-protocol_whitelist", "file", str(src)], capture_output=True, text=True, encoding="utf-8", errors="replace", **NO_WINDOW)
    try:
        d = json.loads(r.stdout or "{}")
    except ValueError:
        d = {}
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")), None)
    if r.returncode or not v or not v.get("width") or not v.get("height"):
        raise MediaError("That file isn't a photo or video this computer can read.")
    return v, any(s.get("codec_type") == "audio" for s in d["streams"]), float((d.get("format") or {}).get("duration") or v.get("duration") or 0)


def add(src, title, progress=None):
    """Bring in one file (src is moved or deleted). Returns what load() does."""
    try:
        with open(src, "rb") as f:
            i = "m" + hashlib.file_digest(f, "sha1").hexdigest()[:20]
        got = load(i)
        if got:                 # the same file again
            return got
        v, sound, seconds = _probe(src)
        still = v.get("codec_name") in ("png", "mjpeg", "webp", "bmp", "tiff", "gif") and int(v.get("nb_frames") or 1) <= 1 and seconds < .15
        need = os.path.getsize(src) * 2 + 200 * 1024 ** 2
        if shutil.disk_usage(folder()).free < need:
            raise MediaError(f"Not enough disk space: this needs about {need / 1024 ** 3:.1f} GB free.")
        out = folder() / f"{i}.{'png' if still else 'mp4'}"
        tmp = folder() / f"{i}.{secrets.token_hex(4)}.part{out.suffix}"
        try:
            if still:
                _run(["-protocol_whitelist", "file", "-i", str(src), "-frames:v", "1", "-vf", f"scale='min({SIDE},iw)':'min({SIDE},ih)':force_original_aspect_ratio=decrease:flags=lanczos", "-pix_fmt", "rgba" if "a" in v.get("pix_fmt", "").replace("gray", "") else "rgb24", str(tmp)])
            else:
                _video(src, v, sound, seconds, tmp, progress)
            w, _, long = _probe(tmp)
            num, den = (w.get("avg_frame_rate") or "0/1").split("/")
            m = {"id": i, "kind": "photo" if still else "video", "title": re.sub(r"\s+", " ", title).strip()[:60] or "Untitled", "file": out.name, "w": w["width"], "h": w["height"],
                 "seconds": PHOTO_SECONDS if still else round(float(w.get("duration") or long), 3), "fps": 0 if still else round(int(num) / max(1, int(den)), 3), "audio": sound and not still}
            tmp.replace(out)
        finally:
            tmp.unlink(missing_ok=True)
        j = folder() / f"{i}.json.part"
        j.write_text(json.dumps(m), encoding="utf-8")
        j.replace(folder() / f"{i}.json")
        return m
    finally:
        Path(src).unlink(missing_ok=True)


def _run(args, progress=None, seconds=0):
    import tempfile
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as log:
        p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-progress", "pipe:1", "-nostats", *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log, text=True, **NO_WINDOW)
        for line in p.stdout:
            if progress and seconds and line.startswith("out_time_us="):
                try:
                    progress(min(1.0, int(line.split("=")[1]) / 1e6 / seconds))
                except ValueError:
                    pass
        if p.wait():
            log.seek(0)
            print("media:", log.read()[-600:])
            raise MediaError("That file couldn't be converted. It may be damaged, or a kind this computer can't read.")


def _video(src, v, sound, seconds, out, progress):
    import importer
    w, h = v["width"], v["height"]
    if round(abs(float(next((x["rotation"] for x in v.get("side_data_list", []) if "rotation" in x), 0)))) % 180 == 90:
        w, h = h, w
    k = min(1, 1080 / min(w, h))
    num, den = (v.get("avg_frame_rate") or "30/1").split("/")
    fps = int(num) / int(den) if int(den) and int(num) else 30
    fps = min((24, 25, 30, 50, 60), key=lambda f: abs(f - fps))
    tag = v.get("color_space") or "unknown"
    vf = [f"scale={max(2, round(w * k / 2) * 2)}:{max(2, round(h * k / 2) * 2)}"]
    if v.get("color_transfer") in ("arib-std-b67", "smpte2084"):
        vf.append(importer.TONEMAP)
    else:                       # say which kind of color it is, so the page and the export agree
        vf[0] += f":in_color_matrix={'auto' if tag != 'unknown' else 'bt709' if min(w, h) >= 720 else 'bt601'}:out_color_matrix=bt709:out_range=tv"
    vf += [f"fps={fps}", "format=yuv420p", "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv"]
    args = ["-protocol_whitelist", "file", "-i", str(src), "-map", "0:v:0", *(["-map", "0:a:0", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"] if sound else []), "-vf", ",".join(vf),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-g", str(max(6, fps // 3)), "-movflags", "+faststart", str(out)]   # many key frames: scrubbing is quick
    try:
        _run(["-hwaccel", "auto", *args], progress, seconds)
    except MediaError:
        _run(args, progress, seconds)


# ================= where it goes on the picture =================
def place(m, box, fill, W, H):
    """[x, y, width, height] in pixels of a W x H picture. Size 1 is as big as fits whole; fill covers the picture."""
    k = max(W / m["w"], H / m["h"]) if fill else min(W / m["w"], H / m["h"]) * box["scale"]
    w, h = max(2, round(m["w"] * k / 2) * 2), max(2, round(m["h"] * k / 2) * 2)
    x, y = (.5, .5) if fill else (box["x"], box["y"])
    return [round(x * W - w / 2), round(y * H - h / 2), w, h]


def layer(file, kind, rect, size, first, n, fps):
    """How FFmpeg reads n frames of it from frame `first`: (input arguments, filters, x, y). Only the part inside the picture is kept."""
    (x, y, w, h), (W, H) = rect, size
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x1 - x0 < 2 or y1 - y0 < 2:
        x0, y0, x1, y1 = 0, 0, 2, 2         # outside the picture: nothing to see
        crop = "crop=2:2:0:0,colorchannelmixer=aa=0"
    else:
        crop = f"crop={x1 - x0}:{y1 - y0}:{x0 - x}:{y0 - y}:exact=1"
    if kind == "photo":
        return ["-i", str(file)], f"scale={w}:{h}:flags=lanczos,format=rgba,{crop},loop=loop={n - 1}:size=1:start=0,", x0, y0
    return (["-ss", f"{max(0, first / fps - .001):.6f}", "-t", f"{n / fps + 1:.3f}", "-i", str(file)],
            f"setpts=PTS-STARTPTS,fps={fps},tpad=stop_mode=clone:stop={n},trim=end_frame={n},scale={w}:{h}:flags=lanczos,"
            + ("format=yuv444p," if "colorchannelmixer" not in crop else "format=rgba,") + crop + ",", x0, y0)


# ================= tidying up =================
def used_in(texts):
    return {i for t in texts for i in ID.findall(t)}


def drop(ids):
    """Delete these (nothing uses them any more)."""
    for i in ids:
        for f in folder().glob(f"{i}.*"):
            try:
                f.unlink()
            except OSError:
                pass
