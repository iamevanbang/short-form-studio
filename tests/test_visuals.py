"""Custom animated scenes: checking and drawing them (scripts/visuals.py)."""
import sys
import unittest

import fixture

ENV = fixture.env()
sys.path.insert(0, str(fixture.APP / "scripts"))
import numpy as np  # noqa: E402

import cut  # noqa: E402
import graphics  # noqa: E402
import visuals  # noqa: E402

RED = {"background": {"color": "#ff0000"}, "layers": [{"type": "circle", "r": 100, "color": "#00ff00", "enter": "none"}]}
SIZE = (1080, 1920)


class Visuals(unittest.TestCase):
    def setUp(self):
        fixture.add_project("vis")
        self.words, self.edit = cut.load("vis")
        self.style = graphics.style_for(self.edit)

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
            for sc in (visuals.check_scene(extra, size), visuals.check_scene(visuals.GUIDE["example"], size)):
                self.assertEqual(visuals.check_scene(sc, sc["size"]), sc)       # saved scenes stay valid
                s = visuals.Scene(sc, pal, (size[0] // 2, size[1] // 2))
                a, b = s.frame(0.6), s.frame(1.9)
                self.assertEqual(a.shape, (size[1] // 2, size[0] // 2, 3))
                self.assertGreater(int(np.abs(a.astype(int) - b).max()), 40)    # something moved
        visuals.check_scene(visuals.GUIDE["example"], SIZE)


if __name__ == "__main__":
    unittest.main()
