"""Grid of frames from a video, with timestamps, for studying a style.

Usage:
  python scripts/contact_sheet.py reference/ref-01.mp4 review/ref-01-sheet --every 0.5
Writes review/ref-01-sheet-1.jpg, -2.jpg, ... (24 frames per sheet).
"""
import argparse
import subprocess
from pathlib import Path

FONT = "C\\:/Windows/Fonts/arialbd.ttf"


def make(video, out_prefix, every=0.5, cols=6, rows=4, width=240):
    """Write <out_prefix>-1.jpg, -2.jpg, ... and return their paths."""
    out = Path(out_prefix)
    out.parent.mkdir(parents=True, exist_ok=True)
    for old in out.parent.glob(out.name + "-*.jpg"):
        old.unlink()
    vf = (
        f"fps=1/{every},setpts=N*{every}/TB,scale={width}:-2,"
        f"drawtext=fontfile='{FONT}':text='%{{pts\\:hms}}':x=6:y=6:fontsize=16:"
        f"fontcolor=yellow:box=1:boxcolor=black@0.7:boxborderw=3,"
        f"tile={cols}x{rows}:padding=4:margin=4:color=0x222222"
    )
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vf", vf, "-q:v", "3", f"{out}-%d.jpg"],
                   check=True)
    return sorted(out.parent.glob(out.name + "-*.jpg"), key=lambda q: int(q.stem.rsplit("-", 1)[1]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("out_prefix")
    ap.add_argument("--every", type=float, default=0.5)
    ap.add_argument("--cols", type=int, default=6)
    ap.add_argument("--rows", type=int, default=4)
    ap.add_argument("--width", type=int, default=240)
    a = ap.parse_args()
    for q in make(a.video, a.out_prefix, a.every, a.cols, a.rows, a.width):
        print(q)


if __name__ == "__main__":
    main()
