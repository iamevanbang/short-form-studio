"""Effects on the live view (scripts/live_fx.py): the same pictures, on the same frames, as a real preview render, for every
effect; drawn again only when something in them changes; and a helper process that recovers when something goes wrong."""
import json
import os
import subprocess
import sys
import time
import unittest

import fixture

os.environ.update(fixture.env())
sys.path.insert(0, str(fixture.APP / "scripts"))
import cv2  # noqa: E402
import numpy as np  # noqa: E402

import cut  # noqa: E402
import effects  # noqa: E402
import live_fx  # noqa: E402

ALL = list(effects.KIND)


def plan(words, edit):
    return live_fx.plan(words, edit, cut.build_segments(words, edit))


class SameAsARender(unittest.TestCase):
    """Every effect, spread over four renders: each shape, a zoom, a cut, blurred sides."""

    def check(self, part, frame, **more):
        name = fixture.add_broll_project(f"same {part}")
        words, edit = cut.load(name)
        mine = ALL[part::4]
        edit.update(preciseCuts=False, captions=False, frame=frame, effects=[{"fx": fx, "word": n, "until": n, "amount": .8} for n, fx in enumerate(mine)], **more)
        cut.save_edit(name, edit)
        real = cut.render_with_effects

        def clean(*a):      # nearly lossless, so what's compared is the picture and not the compression
            enc = [("4" if v == "28" else v) for v in a[8]]
            return real(*a[:8], enc, *a[9:])
        cut.render_with_effects = clean
        try:
            f = cut.render(name, "preview")
        finally:
            cut.render_with_effects = real
        w, h = cut.size(edit, "preview")
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
        movie = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)
        small = lambda x: cv2.resize(x, (w // 4, h // 4), interpolation=cv2.INTER_AREA).astype(int)
        chunks, seen = plan(words, edit), set()
        for c in chunks:
            pics = live_fx.unpack(live_fx.pack(live_fx.draw(c)))
            self.assertEqual(len(pics), c["n"])
            for i in {0, c["n"] // 2, c["n"] - 1}:
                n = c["f0"] + i
                on = [s[2] for s in c["fx"] if s[0] <= n / c["fps"] < s[1]]
                got = small(cv2.imdecode(np.frombuffer(pics[i], np.uint8), 1))
                self.assertEqual(len(on), 1)
                self.assertLess(np.abs(got - small(movie[n])).mean(), 5, f"{on} at frame {n}")
                seen.update(on)
        self.assertEqual(seen, set(mine))
        # nothing is planned where there's no effect, and no frame of one is missing
        planned = {c["f0"] + i for c in chunks for i in range(c["n"])}
        spans = effects.spans(words, edit, cut.build_segments(words, edit))
        self.assertEqual(planned, {n for n in range(len(movie)) if any(a <= n / 30 < b for a, b, *_ in spans)})

    def test_vertical(self):
        self.check(0, "9:16")

    def test_zoomed_with_a_cut(self):
        self.check(1, "9:16", zoom={"2": 1.3}, splits=[8.0])

    def test_wide_on_blurred_sides(self):
        self.check(2, "16:9", fill="blur")

    def test_square(self):
        self.check(3, "1:1")


class Redrawing(unittest.TestCase):
    def setUp(self):
        self.name = fixture.add_broll_project("redraw")
        self.words, self.edit = cut.load(self.name)
        self.edit["effects"] = [{"fx": "vignette", "word": 1, "until": 3, "amount": .5}, {"fx": "vhs", "word": 8, "until": 12, "amount": .8}]

    def keys(self, **more):
        return [c["key"] for c in plan(self.words, {**self.edit, **more})]

    def test_only_what_changed(self):
        was = self.keys()
        self.assertEqual(was, self.keys(captions=False, capPos={"1": [10, 20]}, fixes={"1": "night"}, look={"captions": {"scale": 2}}))     # text never redraws an effect
        two = [dict(e) for e in self.edit["effects"]]
        two[1]["amount"] = .4
        now = self.keys(effects=two)
        same = [k for k in was if k in now]
        self.assertTrue(same)
        self.assertLess(len(same), len(was))
        self.assertEqual(self.keys(effects=[]), [])
        self.assertFalse(set(was) & set(self.keys(cropX=.1, zoom={"1": 1.2, "2": 1.2})))

    def test_helper_draws_and_recovers(self):
        chunks = plan(self.words, self.edit)
        d = live_fx.Drawer()
        try:
            broken = {**chunks[0], "key": "0" * 24, "base": "x", "src": "nothing-here.mp4"}
            d.want([broken, *chunks])
            time.sleep(.3)
            d.proc.kill()           # it stops halfway: the rest is still drawn
            end = time.time() + 60
            while (d.todo or d.doing) and time.time() < end:
                time.sleep(.05)
            self.assertEqual(list(d.errors), ["0" * 24])
            have = {c["key"] for c in live_fx.public(chunks)["chunks"] if c["ready"]}
            self.assertEqual(have, {c["key"] for c in chunks})
            self.assertGreater(live_fx.cache_size()["bytes"], 0)
        finally:
            d.close()
        live_fx.tidy(everything=True)
        self.assertEqual(live_fx.cache_size(), {"clips": 0, "bytes": 0})


if __name__ == "__main__":
    unittest.main()
