"""Colors of a render as a player shows them, for takes that say which kind of color they use and takes that don't."""
import os
import subprocess
import sys
import unittest
from pathlib import Path

import fixture

os.environ.update(fixture.env())
sys.path.insert(0, str(fixture.APP / "scripts"))
import cut  # noqa: E402

WANT = (200, 100, 50)       # what's drawn, in RGB


class Colors(unittest.TestCase):
    def run_one(self, tag, size, matrix):
        """A drawn clip laid over a take with the studio's own filters, then turned into RGB with them, then read as a player does."""
        root = Path(os.environ["SFS_TEST_ROOT"])
        take, clip, out = (root / f"{tag}-{size}-{n}" for n in ("take.mp4", "clip.mkv", "out.mp4"))
        ff = lambda *a: subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True, capture_output=True).stdout
        color = f"s={size}:r=30:d=0.2"
        ff("-f", "lavfi", "-i", f"color=c=0xC86432:{color}", "-vf", f"scale=out_color_matrix={matrix},setparams=colorspace={tag}", "-pix_fmt", "yuv420p", str(take))
        ff("-f", "lavfi", "-i", f"color=c=0xC86432:{color}", "-pix_fmt", "bgr0", "-c:v", "ffv1", str(clip))
        info = cut.probe(take)
        self.assertEqual(info["matrix"], tag)
        lay = f"[1:v]{cut.drawn_colors(info)}format=yuv420p[a];[0:v]scale=270:480[s];[a]scale=270:480[b];[s][b]overlay[o]"
        ff("-i", str(take), "-i", str(clip), "-filter_complex", lay, "-map", "[o]", "-c:v", "libx264", "-crf", "5", "-pix_fmt", "yuv420p", str(out))
        shown = {"drawn": ff("-i", str(out), "-vf", f"scale=in_color_matrix={matrix},format=rgb24", "-frames:v", "1", "-f", "rawvideo", "-")[:3],
                 "to RGB": ff("-i", str(take), "-vf", f"scale=270:480,{cut.as_players_do(info)}", "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-")[:3]}
        for what, got in shown.items():
            self.assertLess(max(abs(a - b) for a, b in zip(got, WANT)), 6, (what, tag, size, tuple(got)))

    def test_says_bt709(self):
        self.run_one("bt709", "1080x1920", "bt709")

    def test_says_nothing(self):
        self.run_one("unknown", "1080x1920", "bt709")

    def test_small_and_says_nothing(self):
        self.run_one("unknown", "360x640", "bt601")


if __name__ == "__main__":
    unittest.main()
