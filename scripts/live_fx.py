"""Effects on the live view: the real ContentSkills effects, drawn in the background only where they play.

The edit is planned as short chunks of frames (CHUNK of them) that have an effect on them. Each chunk is cut, framed and run
through effects.apply() exactly like a preview render, and kept as pictures in the projects folder under a name made from
everything that went into it, so it's drawn again only when something in it changes. The page asks for the chunks around its
playhead first and lays them over the video; captions and titles are drawn by the page, on top.

One helper process (this file, run by itself) does the drawing at low priority, so the studio stays quick. It ends when idle.
Exports don't use any of this."""
import hashlib
import json
import os
import queue
import shutil
import struct
import subprocess
import sys
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import color
import media
import renders
import cut
import effects
import settings

VERSION = 2                 # change it when the same chunk would be drawn differently
CHUNK = 12                  # frames
WORKERS = max(1, min(4, (os.cpu_count() or 2) // 2))
KEEP_BYTES, KEEP_DAYS, NEED_FREE = 2 * 1024 ** 3, 30, 500 * 1024 ** 2
IDLE_SEC = 120
FLAGS = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS} if os.name == "nt" else {}


# ================= what has to be drawn =================
def _sha(x):
    return hashlib.sha1(json.dumps(x, sort_keys=True).encode()).hexdigest()[:24]


def frames_of(segs, fps):
    """[(first frame, end frame, segment)]: whole frames counted from the start of the video, like cut.render()."""
    out, at, f0 = [], 0.0, 0
    for sg in segs:
        at += sg["end"] - sg["start"]
        f1 = max(f0 + 1, int(at * fps + 0.5))
        out.append((f0, f1, sg))
        f0 = f1
    return out


def stretches(spans, fps, total):
    """The frames with at least one effect on them, as [first, end) runs."""
    runs = []
    for a, b, *_ in sorted(spans):
        lo, hi = max(0, int(a * fps) - 1), min(total, int(b * fps) + 2)
        while lo < hi and lo / fps < a:
            lo += 1
        while hi > lo and (hi - 1) / fps >= b:
            hi -= 1
        if hi <= lo:
            continue
        if runs and lo <= runs[-1][1]:
            runs[-1][1] = max(runs[-1][1], hi)
        else:
            runs.append([lo, hi])
    return runs


def plan(words_data, edit, segs, anims=()):
    """Every chunk of the live edit that has an effect on it, in order. anims: the live view's animations (renders.items)."""
    if not edit.get("effects") or not segs:
        return []
    src = words_data["video"]
    try:
        st = os.stat(src)
        info = cut.probe(src)
    except (OSError, subprocess.CalledProcessError):
        return []
    fps, (w, h) = info["fps"], cut.size(edit, "preview")
    spans, parts = effects.spans(words_data, edit, segs), frames_of(segs, fps)
    look = {"src": str(src), "file": [st.st_mtime_ns, st.st_size], "edit": {k: edit.get(k) for k in ("cropX", "cropY", "fill", "frame")}, "w": w, "h": h, "fps": fps, "info": info}
    out, first = [], 0
    for lo, hi in stretches(spans, fps, parts[-1][1]):
        for f0 in range(lo, hi, CHUNK):
            f1 = min(hi, f0 + CHUNK)
            while parts[first][1] <= f0:
                first += 1
            pieces = []
            for a, b, sg in parts[first:]:
                if a >= f1:
                    break
                k = max(f0, a)
                pieces.append([round(sg["start"], 3), round(sg["end"], 3), k - a, min(f1, b) - k, sg["zoom"], bool(sg.get("gap")), *([sg["color"]] if sg.get("color") else [])])
            over = [{"key": i["key"], "overlay": i["entry"]["mode"] == "overlay", "from": max(f0, i["f0"]) - i["f0"] + i.get("skip", 0), "at": max(f0, i["f0"]) - f0,
                     "n": min(f1, i["f1"]) - max(f0, i["f0"]), **({"media": {**i["media"], "file": str(media.folder() / i["media"]["file"])}} if i.get("media") else {}), **({"color": i["color"]} if i.get("color") else {})} for i in anims if i["f0"] < f1 and i["f1"] > f0]
            base = {**look, "pieces": pieces, "over": over}
            fx = [s for s in spans if s[0] < f1 / fps and s[1] > f0 / fps]
            out.append({**base, "base": _sha(base), "fx": fx, "f0": f0, "n": f1 - f0, "key": _sha([VERSION, base, fx, f0])})
    return out


def public(chunks):
    """What the page gets: where each chunk goes and whether it's there already."""
    if not chunks:
        return {"fps": 0, "chunks": []}
    have = {f.stem for f in folder().glob("*.fx")}
    c = chunks[0]
    return {"fps": c["fps"], "w": c["w"], "h": c["h"], "chunks": [{"key": c["key"], "f0": c["f0"], "n": c["n"], "ready": c["key"] in have} for c in chunks]}


# ================= the pictures on disk =================
def folder():
    d = settings.data_dir() / "cuts" / "livefx"
    d.mkdir(parents=True, exist_ok=True)
    return d


def pack(pics):
    return struct.pack(f"<{len(pics) + 1}I", len(pics), *map(len, pics)) + b"".join(pics)


def unpack(data):
    n = struct.unpack_from("<I", data)[0]
    sizes, at, out = struct.unpack_from(f"<{n}I", data, 4), 4 + 4 * n, []
    for s in sizes:
        out.append(data[at:at + s])
        at += s
    return out


def _files():
    return [f for f in folder().iterdir() if f.suffix in (".fx", ".part")]


def cache_size():
    fs = _files()
    return {"clips": len(fs), "bytes": sum(f.stat().st_size for f in fs if f.exists())}


def tidy(everything=False):
    """Remove pictures not used for a month, and the oldest ones over the size limit. They're drawn again when needed."""
    total, now = 0, time.time()
    for f in sorted(_files(), key=lambda f: f.stat().st_mtime, reverse=True):
        try:
            st = f.stat()
            total += st.st_size
            age = now - st.st_mtime
            if everything or age > KEEP_DAYS * 86400 or total > KEEP_BYTES or (f.suffix == ".part" and age > 3600):
                f.unlink()
        except OSError:
            pass


# ================= drawing (in the helper process) =================
_bases, _bases_lock = OrderedDict(), threading.Lock()     # the plain frames, kept a moment: trying another effect on them is quick


def base_frames(c):
    import numpy as np
    with _bases_lock:
        if c["base"] in _bases:
            _bases.move_to_end(c["base"])
            return _bases[c["base"]]
    fps, w, h = c["fps"], c["w"], c["h"]
    info, edit = c["info"], {**cut.DEFAULT_EDIT, **{k: v for k, v in c["edit"].items() if v is not None}}
    cmd, chains = ["ffmpeg", "-v", "error"], []
    for i, (start, end, k, n, zoom, gap, *tint) in enumerate(c["pieces"]):
        ss = max(0.0, min(start + k / fps, end - 1 / fps) - (1e-4 if k else 0))
        cmd += ["-ss", f"{ss:.6f}", "-to", f"{end:.3f}", "-i", c["src"]]
        chains.append(cut.picture(edit, info, zoom, w, h, f"[{i}:v]setpts=PTS-STARTPTS,fps={fps},tpad=stop_mode=clone:stop=2,trim=end_frame={n},{cut.BLACK if gap else ''}", f"v{i}", *tint))
    k = len(c["pieces"])
    chains.append("".join(f"[v{i}]" for i in range(k)) + f"concat=n={k}:v=1:a=0,fps={fps}[o0]")
    for i, o in enumerate(c["over"]):       # animations go under the effects, as in the export
        if o.get("media"):
            m = o["media"]
            how, fit, x, y = media.layer(m["file"], m["kind"], m["rect"], (w, h), o["from"], o["n"], fps)
            cmd += how
            chains.append(f"[{k + i}:v]{fit}{color.layer(o.get('color'))}{cut.drawn_colors(info)}format=yuva420p,setsar=1,settb=1/90000,setpts=(N+{o['at']}-0.25)/{fps}/TB[a{i}]")
            chains.append(f"[o{i}][a{i}]overlay={x}:{y}:eof_action=pass:enable='between(n,{o['at']},{o['at'] + o['n'] - 1})'[o{i + 1}]")
            continue
        cmd += ["-i", str(renders.folder() / f"{o['key']}.mkv")]
        chains.append(f"[{k + i}:v]trim=start_frame={o['from']}:end_frame={o['from'] + o['n']},{color.layer(o.get('color'))}{cut.drawn_colors(info)}"
                      f"format={'yuva420p' if o['overlay'] else 'yuv420p'},setsar=1,settb=1/90000,setpts=(N+{o['at']}-0.25)/{fps}/TB[a{i}]")
        chains.append(f"[o{i}][a{i}]overlay=eof_action=pass:enable='between(n,{o['at']},{o['at'] + o['n'] - 1})'[o{i + 1}]")
    chains.append(f"[o{len(c['over'])}]{cut.as_players_do(info)}[rgb]")
    cmd += ["-filter_complex", ";".join(chains), "-map", "[rgb]", "-frames:v", str(c["n"]), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, **FLAGS)     # never this helper's own input: FFmpeg would wait on it
    got = np.frombuffer(r.stdout, np.uint8)
    n = got.size // (w * h * 3)
    if not n:
        raise RuntimeError(r.stderr.decode(errors="replace").strip()[-300:] or "no picture there")
    got = got[:n * w * h * 3].reshape(n, h, w, 3)
    with _bases_lock:
        _bases[c["base"]] = got
        while len(_bases) > 16:
            _bases.popitem(last=False)
    return got


def draw(c):
    """One chunk: its JPEG pictures, one per frame."""
    import cv2
    got, out = base_frames(c), []
    for i in range(c["n"]):
        n = c["f0"] + i
        img = effects.apply(got[min(i, len(got) - 1)].copy(), n / c["fps"], n, c["fps"], c["fx"])
        out.append(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes())
    return out


def _draw_to_file(c, say):
    try:
        f = Path(c["file"])
        tmp = f.with_suffix(".part")
        tmp.write_bytes(pack(draw(c)))
        tmp.replace(f)
        say({"key": c["key"], "ok": True})
    except Exception as e:
        say({"key": c["key"], "ok": False, "error": str(e)[-300:] or type(e).__name__})


def main():
    effects.engine()
    lines, lock, busy = queue.Queue(), threading.Lock(), [0]
    out = sys.stdout

    def say(r):
        with lock:
            busy[0] -= 1
            out.write(json.dumps(r) + "\n")
            out.flush()

    def read():
        for line in sys.stdin:
            lines.put(line)
        os._exit(0)             # the studio closed

    threading.Thread(target=read, daemon=True).start()
    with ThreadPoolExecutor(WORKERS) as pool:
        while True:
            try:
                line = lines.get(timeout=IDLE_SEC)
            except queue.Empty:
                if not busy[0]:
                    os._exit(0)
                continue
            with lock:
                busy[0] += 1
            pool.submit(_draw_to_file, json.loads(line), say)


# ================= the studio's side =================
class Drawer:
    """Hands the helper process a few chunks at a time, always the ones the page wants most right now."""

    def __init__(self):
        self.lock = threading.RLock()
        self.proc, self.todo, self.doing, self.errors, self.crashes, self.done = None, [], {}, {}, 0, 0

    def want(self, chunks, paused=False):
        with self.lock:
            self.todo = [c for c in chunks if c["key"] not in self.doing and c["key"] not in self.errors]
            if not paused:
                self._pump()

    def wake(self):
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                self._start()

    def _pump(self):
        while self.todo and len(self.doing) < WORKERS:
            c = self.todo.pop(0)
            f = folder() / f"{c['key']}.fx"
            if f.is_file():
                continue
            if shutil.disk_usage(f.parent).free < NEED_FREE:
                self.errors[c["key"]] = "Not enough disk space."
                continue
            self.doing[c["key"]] = c
            try:
                if not self.proc or self.proc.poll() is not None:
                    self._start()
                self.proc.stdin.write(json.dumps({**c, "file": str(f)}) + "\n")
                self.proc.stdin.flush()
            except OSError:
                pass            # it just ended: _listen() starts it again

    def _start(self):
        if not self.done:
            tidy()
        self.proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve())], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, encoding="utf-8", **FLAGS)
        threading.Thread(target=self._listen, args=(self.proc,), daemon=True).start()

    def _listen(self, proc):
        for line in proc.stdout:
            r = json.loads(line)
            with self.lock:
                self.doing.pop(r["key"], None)
                self.crashes = 0
                self.done += 1
                if not r["ok"]:
                    self.errors[r["key"]] = r["error"]
                if self.done % 200 == 0:
                    tidy()
                self._pump()
        proc.wait()
        with self.lock:
            if self.proc is not proc:
                return
            self.proc = None
            left, self.doing = list(self.doing.values()), {}
            if not left:
                return
            self.crashes += 1
            if self.crashes >= 3:       # these make it stop every time: leave them out
                self.crashes = 0
                self.errors.update({c["key"]: "The effects engine stopped." for c in left})
            else:
                self.todo = left + self.todo
            self._pump()

    def close(self):
        with self.lock:
            p, self.proc, self.todo, self.doing = self.proc, None, [], {}
        if p:
            p.terminate()
            p.wait(10)


DRAWER = Drawer()

if __name__ == "__main__":
    main()
