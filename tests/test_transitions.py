"""Transitions between clips (scripts/transitions.py): where they sit, what they're made of, and that nothing else moves."""
import json
import os
import re
import sys
import unittest

import fixture

os.environ.update(fixture.env())
sys.path.insert(0, str(fixture.APP / "scripts"))
import cv2  # noqa: E402
import numpy as np  # noqa: E402

import renders  # noqa: E402
import cut  # noqa: E402
import live_fx  # noqa: E402
import transitions as tr  # noqa: E402


class Transitions(unittest.TestCase):
    def setUp(self):
        self.name = fixture.add_broll_project("joins")
        self.words, self.edit = cut.load(self.name)
        self.edit.update(preciseCuts=False, transitions={"8": {"t": "WhipPan", "dur": .6}})

    def items(self, **more):
        e = {**self.edit, **more}
        self.segs = cut.build_segments(self.words, e)
        return tr.items(self.words, e, self.segs, 30, (540, 960))

    def test_every_file_is_there_with_its_author_and_license(self):
        c = tr.catalog()
        for f, code in c["code"].items():
            self.assertTrue(tr._head(code, "authors?"), f)
            self.assertEqual(tr._head(code, "license"), "MIT", f)
        credits = (fixture.APP / "CREDITS.md").read_text(encoding="utf-8")
        for g in c["groups"]:
            for t in g["items"]:
                self.assertIn(t["label"] if t["file"] in tr.OURS else t["author"], credits)
        self.assertIn("gl-transitions contributors", (tr.HOME / "LICENSE").read_text(encoding="utf-8"))

    def test_centered_on_the_join(self):
        (it,) = self.items()
        at = next(a for a, _, s in live_fx.frames_of(self.segs, 30) if s["words"] and s["words"][0] == 8)
        self.assertEqual((it["f0"], it["f1"], it["frames"]), (at - 9, at + 9, 18))

    def test_fades_keep_to_their_side(self):
        at = self.items()[0]["f0"] + 9
        where = lambda t: [(i["f0"] - at, i["f1"] - at) for i in self.items(transitions={"8": {"t": t, "dur": .6}})]
        self.assertEqual((where("ToBlack"), where("FromWhite")), ([(-18, 0)], [(0, 18)]))
        drawn = {}
        for t in ("ToBlack", "FromWhite"):
            it = {**self.items(transitions={"8": {"t": t, "dur": .6}})[0], "flat": True, "browser": False}
            f = tr.draw_flat(it)
            cap = cv2.VideoCapture(str(f))
            drawn[t] = [cap.read()[1].mean() for _ in range(18)]
        self.assertLess(drawn["ToBlack"][-1], 12)
        self.assertGreater(drawn["ToBlack"][0], 80)
        self.assertGreater(drawn["FromWhite"][0], 245)
        self.assertLess(drawn["FromWhite"][-1], 180)

    def test_stays_on_its_join(self):
        self.assertEqual(self.items(cutWords=[8])[0]["word"], 9)            # the first word after it was cut
        self.assertEqual(self.items(cutWords=[7])[0]["word"], 8)            # or the last one before
        self.assertEqual(self.items(cutPhrases=[1]), [])                    # now the video starts there
        self.assertEqual(self.items(transitions={"9": {"t": "WhipPan"}}), [])       # no join between those words
        self.assertEqual(self.items(transitions={"8": {"t": "nope"}, "x": 3, "11": None}), [])

    def test_short_clips_make_it_shorter(self):
        (it,) = self.items(transitions={"14": {"t": "Crossfade", "dur": 2}})
        j = next(j for j, _, after in tr.joins(self.segs) if after == 14)
        parts = live_fx.frames_of(self.segs, 30)
        self.assertLessEqual(it["frames"], min(parts[j - 1][1] - parts[j - 1][0], parts[j][1] - parts[j][0]) + 1)

    def test_footage_carries_on_past_the_cut(self):
        """Both clips' frames are the take's own, at the right moments (testsrc2 changes on every frame)."""
        (it,) = self.items(captions=False)
        fd = it["feed"]
        self.assertEqual(fd["n"], 18)
        raw = np.array(list(tr._frames({**fd, "w": 270, "h": 480}, "from")))
        take = lambda t: next(iter(tr._frames({**fd, "w": 270, "h": 480, "n": 1, "from": [t, 0, 1.0, False]}, "from")))
        a = next(s for s in self.segs if s["words"] and s["words"][-1] == 7)
        n = round((a["end"] - a["start"]) * 30)
        for k in (0, 8, 17):
            t = a["start"] + (n - 9 + k) / 30
            near = [np.abs(raw[k].astype(int) - take(round(t + d / 30, 3))).mean() for d in (-2, -1, 0, 1, 2)]
            self.assertIn(int(np.argmin(near)), (1, 2, 3), (k, near))
        # at the very start and end of the take the nearest frame is held
        self.assertEqual(len(list(tr._frames({**fd, "to": [0.1, -9, 1.0, False]}, "to"))), 18)
        self.assertEqual(len(list(tr._frames({**fd, "from": [23.8, 0, 1.0, False]}, "from"))), 18)
        self.assertLess(np.array(next(iter(tr._frames({**fd, "from": [3, 0, 1.0, True]}, "from")))).max(), 20)     # an open gap is black

    def test_without_webgl_it_crossfades_and_nothing_moves(self):
        self.edit["zoom"] = {"2": 1.6}          # so the two clips look different
        cut.save_edit(self.name, {**self.edit, "transitions": {}})
        length = lambda: json.loads(cut.paths(self.name)["preview"].with_suffix(".segs.json").read_text(encoding="utf-8"))["segments"]
        cut.render(self.name, "preview")
        was, plain = length(), self.movie()
        cut.save_edit(self.name, self.edit)
        with self.assertRaises(renders.Missing):
            cut.render(self.name, "preview")
        cut.render(self.name, "preview", flat=True)
        now = self.movie()
        self.assertEqual((length(), len(now)), (was, len(plain)))
        (it,) = self.items()
        far = np.abs(now.astype(int) - plain).mean((1, 2, 3))
        inside = far[it["f0"]:it["f1"]]
        self.assertGreater(inside.max(), 4, inside)
        self.assertLess(max(far[:it["f0"] - 1].max(), far[it["f1"] + 1:].max()), 2.5)

    def movie(self):
        import subprocess
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(cut.paths(self.name)["preview"]), "-vf", "scale=90:160", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(-1, 160, 90, 3)


if __name__ == "__main__":
    unittest.main()
