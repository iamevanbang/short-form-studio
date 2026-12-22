"""Visuals: checking scenes, drawing them, where they sit in time, renders and plans (scripts/visuals.py)."""
import copy
import json
import subprocess
import sys
import unittest

import fixture

ENV = fixture.env()
sys.path.insert(0, str(fixture.APP / "scripts"))
import numpy as np  # noqa: E402

import cut  # noqa: E402
import graphics  # noqa: E402
import operations  # noqa: E402
import visuals  # noqa: E402

RED = {"background": {"color": "#ff0000"}, "layers": [{"type": "circle", "r": 100, "color": "#00ff00", "enter": "none"}]}
SIZE = (1080, 1920)


class Visuals(unittest.TestCase):
    def setUp(self):
        fixture.add_project("vis")
        self.words, self.edit = cut.load("vis")
        self.style = graphics.style_for(self.edit)

    def plan(self, *ops):
        e, _, errors = operations.run_plan({"schema_version": "1.0", "base_version": self.edit["version"], "description": "t", "operations": list(ops)},
                                           self.words, self.edit, ["glitch"], ["pop"], ["ref-01"])
        return {"ok": not errors, "edit": e, "errors": errors}

    def test_bad_scenes_are_refused(self):
        lay = lambda **k: {"layers": [k]}
        for bad in (None, [], "x", {}, {"layers": []}, {"layers": ["x"]}, lay(type="script"), lay(type="rect", w=1), lay(type="rect", w=float("nan"), h=5),
                    lay(type="rect", w=10**9, h=5), lay(type="rect", w=True, h=5), lay(type="text", text="a" * 999, size=50),
                    lay(type="text", text="a", size=50, font="C:/x.ttf"), lay(type="icon", icon="../x", size=50), lay(type="circle", r=5, color="url(http://x)"),
                    lay(type="circle", r=5, src="file.png"), lay(type="phone", h=900, screen={"type": "web"}), lay(type="phone", h=900, screen={"type": "chat"}),
                    lay(type="bars", w=500, h=500, items=[{"label": "a"}]), lay(type="line", points=[[1, 2]]), {**RED, "code": "x"},
                    {"layers": RED["layers"] * 25}, lay(type="circle", r=5, keys=[{"x": 5}])):
            with self.assertRaises(visuals.SceneError, msg=str(bad)[:80]):
                visuals.check_scene(bad, SIZE)

    def test_every_layer_draws(self):
        pal = visuals.palette(self.style)
        extra = {"background": "paper", "camera": [{"t": 0, "zoom": 1}, {"t": 2, "zoom": 1.4, "x": 500, "y": 700}], "layers": [
            {"type": "text", "text": "Hello “you” é 😀 wide words", "size": 90, "leave": "pop", "end": 2}, {"type": "icon", "icon": "bell", "size": 200, "rotate": 30, "shadow": True},
            {"type": "line", "points": [[100, 100], [500, 900]], "draw": 1, "arrow": True}, {"type": "rising", "icon": "heart"}, {"type": "hand", "gesture": "tap"},
            {"type": "rect", "w": 300, "h": 200, "stroke": "accent", "radius": 30}, {"type": "feed", "w": 400, "h": 700}, {"type": "counter", "from": 5, "to": -2000.5, "size": 100, "decimals": 1},
            *[{"type": "icon", "icon": i, "size": 60} for i in visuals.ICONS[:14]]]}
        for size in graphics.FRAMES.values():
            for sc in [t["scene"] for t in visuals.templates(size)] + [visuals.check_scene(extra, size)]:
                self.assertEqual(visuals.check_scene(sc, sc["size"]), sc)       # saved scenes stay valid
                self.assertTrue(visuals.stored(sc))
                s = visuals.Scene(sc, pal, visuals.live_size(size))
                a, b = s.frame(0.6), s.frame(1.9)
                self.assertEqual(a.shape, (size[1] // 2, size[0] // 2, 3))
                self.assertGreater(int(np.abs(a.astype(int) - b).max()), 40)    # something moved
        visuals.check_scene(visuals.GUIDE["example"], SIZE)

    def test_words_decide_when_it_shows(self):
        r = self.plan({"op": "add_visual", "word": 1, "until": 3, "title": "T", "scene": RED})
        self.assertTrue(r["ok"], r)
        e = r["edit"]
        segs = cut.build_segments(self.words, e)
        tl = graphics.Timeline(segs)
        (n, a, b, _), = visuals.spans(self.words, e, segs)
        self.assertAlmostEqual(a, tl.out(self.words["words"][1]["start"]), 2)
        self.assertAlmostEqual(b, max(a + .5, tl.out(self.words["words"][3]["end"])), 2)
        for hurt in ({"word": 9999}, {"word": "1"}, {"scene": {"layers": 5}}, {"scene": None}):     # a file changed by hand never breaks a render
            e2 = copy.deepcopy(e)
            e2["visuals"][0].update(hurt)
            self.assertEqual(visuals.spans(self.words, e2, segs), [])

    def test_plan_changes_and_removes(self):
        self.edit = self.plan({"op": "add_visual", "word": 1, "until": 3, "scene": RED})["edit"]
        blue = {**RED, "background": {"color": "#0000ff"}}
        r = self.plan({"op": "update_visual", "visual": 0, "scene": blue, "until": 4})
        self.assertEqual((r["edit"]["visuals"][0]["scene"]["background"]["color"], r["edit"]["visuals"][0]["until"]), ("#0000ff", 4))
        self.assertEqual(self.plan({"op": "remove_visual", "visual": 0})["edit"]["visuals"], [])
        for bad in ({"op": "remove_visual", "visual": 5}, {"op": "update_visual", "visual": 0, "scene": {"layers": []}}, {"op": "add_visual", "word": 1, "until": 2, "scene": "x"}):
            self.assertFalse(self.plan(bad)["ok"], bad)

    def test_render_covers_only_its_words_and_keeps_the_voice(self):
        self.edit["graphics"], self.edit["captions"] = [], False
        e = self.plan({"op": "add_visual", "word": 1, "until": 3, "scene": RED})["edit"]
        (cut.EDITS / "vis.edit.json").write_text(json.dumps(e), encoding="utf-8")
        words, e = cut.load("vis")
        segs = cut.build_segments(words, e)
        (_, a, b, _), = visuals.spans(words, e, segs)
        out = cut.render("vis", "preview")

        def corner(t):
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(out), "-frames:v", "1", "-vf", "crop=40:40:10:10,scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
            return raw[0] > 200 and raw[1] < 70 and raw[2] < 70
        self.assertTrue(corner((a + b) / 2) and corner(a + 0.08) and corner(b - 0.08))
        total = sum(s["end"] - s["start"] for s in segs)
        for t in (a - 0.12, b + 0.12):
            if 0 <= t < total - 0.1:
                self.assertFalse(corner(t), t)
        vol = subprocess.run(["ffmpeg", "-v", "info", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(out), "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
        self.assertGreater(float(vol.split("max_volume:")[1].split("dB")[0]), -60)


if __name__ == "__main__":
    unittest.main()
