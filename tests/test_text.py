"""A text's own font, size and colors (graphics.py LOOKS), words left out of the captions, and which changes make a preview old."""
import sys
import unittest

import fixture

fixture.env()
sys.path.insert(0, str(fixture.APP / "scripts"))
import cut  # noqa: E402
import graphics  # noqa: E402


class Looks(unittest.TestCase):
    def setUp(self):
        self.words, self.edit = cut.load(fixture.add_project("text looks"))
        self.segs = cut.build_segments(self.words, self.edit)

    def events(self, **k):
        e = {**self.edit, **k}
        return graphics.build_events(self.words, e, self.segs, graphics.style_for(e))

    def test_no_look_draws_exactly_what_it_always_did(self):
        plain = self.events()
        self.assertEqual(plain, self.events(look={}, capLook={}))
        self.assertFalse(any("look" in i for i in plain))

    def test_one_phrase_or_every_caption(self):
        look = {"font": "Anton-Regular.ttf", "scale": 1.5, "color": "#00ff00"}
        for i in self.events(capLook={"1": look}):
            self.assertEqual("look" in i, i["phrase"] == 1)
        e = {**self.edit, "look": {"captions": look}}
        c, base = graphics.style_for(e)["captions"], graphics.style_for(self.edit)["captions"]
        self.assertEqual((c["font"], c["color"], c["size"]), ("Anton-Regular.ttf", "#00ff00", round(base["size"] * 1.5)))

    def test_values_that_could_break_the_file_are_ignored(self):
        bad = {"font": "../x.ttf", "scale": float("nan"), "color": "#fff}{\\\\p1", "edge": 5, "highlight": "red"}
        for part in graphics.LOOKS:
            self.assertEqual(graphics.clean_look(bad, part), {})
        self.assertEqual(self.events(), self.events(look={"captions": bad}, capLook={"1": bad, "2": None}))
        self.assertEqual(graphics.clean_look({"scale": 99}, "list"), {"scale": 3.0})

    def test_big_text_never_leaves_the_frame(self):
        for frame, (w, _) in graphics.FRAMES.items():
            for i in self.events(frame=frame, look={"captions": {"scale": 3, "font": "Audiowide-Regular.ttf"}}):
                e = {**self.edit, "frame": frame, "look": {"captions": {"scale": 3}}}
                size = i.get("look", {}).get("size") or graphics.style_for(e)["captions"]["size"]
                self.assertLessEqual(graphics.text_width("Audiowide-Regular.ttf", " ".join(i["texts"]), size), w - 50)

    def test_a_phrase_never_loses_its_caption_halfway(self):
        self.words = {**self.words, "words": [dict(w) for w in self.words["words"]]}
        self.words["words"][2].update(start=1.2)      # a pause in the middle of the first phrase
        self.words["words"][1].update(end=0.8)
        mine = [i for i in self.events() if i["phrase"] == 1]
        for a, b in zip(mine, mine[1:]):
            self.assertAlmostEqual(a["b"], b["a"], delta=.011)

    def test_a_word_can_be_left_out(self):
        said = {t for i in self.events(fixes={"1": ""}) for t in i["texts"]}
        self.assertNotIn("THE", {t.upper() for t in said})
        self.assertIn("GREATEST", {t.upper() for t in said})

    def test_text_changes_keep_a_preview_and_picture_changes_do_not(self):
        g = [{"type": "stat", "text": "5X", "word": 5, "until": 6}]
        m = lambda **k: cut.picture_mark({**self.edit, "graphics": g, **k})
        same = m()
        for k in ({"capLook": {"1": {"scale": 2}}}, {"look": {"captions": {"color": "#00ff00"}}}, {"capPos": {"1": {"x": .5, "y": .2}}}, {"fixes": {"0": "x"}},
                  {"captions": False}, {"graphics": [{**g[0], "text": "6X", "dx": .1, "look": {"scale": 2}}]}):
            self.assertEqual(m(**k), same, k)
        for k in ({"cutWords": [1]}, {"zoom": {"1": 1.2}}, {"frame": "16:9"}, {"graphics": [{**g[0], "word": 6}]}, {"graphics": []}):
            self.assertNotEqual(m(**k), same, k)


if __name__ == "__main__":
    unittest.main()
