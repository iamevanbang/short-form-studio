"""Slices, removed areas and gaps on the timeline (scripts/timeline.py)."""
import subprocess
import sys
import unittest

import fixture

fixture.env()
sys.path.insert(0, str(fixture.APP / "scripts"))
import cut  # noqa: E402
import effects  # noqa: E402
import graphics  # noqa: E402
import operations  # noqa: E402
import timeline  # noqa: E402


def total(segs):
    return sum(s["end"] - s["start"] for s in segs)


def words_in(segs):
    return [i for s in segs for i in s["words"]]


class Timeline(unittest.TestCase):
    def setUp(self):
        self.words, self.edit = cut.load(fixture.add_project("timeline"))
        self.base = cut.build_segments(self.words, self.edit)

    def build(self, **changes):
        self.edit.update(changes)
        return cut.build_segments(self.words, self.edit)

    def test_nothing_set_changes_nothing(self):
        self.assertEqual(self.base, cut.word_segments(self.words, self.edit))

    def test_slice_keeps_length_and_words(self):
        segs = self.build(splits=[1.41])
        self.assertEqual(len(segs), len(self.base) + 1)
        self.assertAlmostEqual(total(segs), total(self.base), places=3)
        self.assertEqual(words_in(segs), words_in(self.base))
        self.assertEqual(segs[0]["end"], segs[1]["start"])
        self.assertEqual(len(timeline.join(segs, self.edit)), len(self.base))   # no real cut in the render

    def test_removed_area_moves_the_rest_left_in_sync(self):
        self.edit["graphics"] = [{"type": "stat", "text": "0", "word": 7, "until": 8}]
        self.edit["effects"] = [{"fx": sorted(effects.KIND)[0], "word": 7, "until": 8}]
        def times():
            segs = cut.build_segments(self.words, self.edit)
            ev = graphics.build_events(self.words, self.edit, segs)
            g = next(e["a"] for e in ev if e["kind"] == "gfx")
            return total(segs), g, effects.spans(self.words, self.edit, segs)[0][0], graphics.Timeline(segs).out(4.7)
        before = times()
        self.edit["cutRanges"] = [[0.71, 1.41]]
        for b, a in zip(before, times()):
            self.assertAlmostEqual(b - a, 0.70, places=2)

    def test_gap_holds_the_space_until_closed(self):
        s = self.base[1]
        segs = self.build(cutRanges=[[s["start"], s["end"]]], gaps=[[s["start"], s["end"]]])
        self.assertAlmostEqual(total(segs), total(self.base), places=2)
        self.assertTrue(segs[1]["gap"])
        self.assertNotIn(5, words_in(segs))
        closed = self.build(gaps=[])
        self.assertAlmostEqual(total(self.base) - total(closed), s["end"] - s["start"], places=2)

    def test_no_gap_at_the_very_end_or_without_a_cut(self):
        s = self.base[-1]
        segs = self.build(cutRanges=[[s["start"], s["end"]]], gaps=[[s["start"], s["end"]]])
        self.assertFalse(any(x.get("gap") for x in segs))
        self.assertEqual(self.build(cutRanges=[], gaps=[[1, 2]]), self.base)

    def test_removed_words_can_come_back(self):
        self.edit["cutRanges"], self.edit["gaps"] = [[2.4, 4.2]], [[2.4, 4.2]]
        self.assertEqual(timeline.gone(self.words["words"], self.edit), {4, 5, 6})
        plan = {"schema_version": operations.SCHEMA_VERSION, "base_version": self.edit["version"], "description": "",
                "operations": [{"op": "restore_phrase", "phrase": 2}]}
        new, _, errors = operations.run_plan(plan, self.words, self.edit)
        self.assertEqual(errors, [])
        self.assertEqual(timeline.gone(self.words["words"], new), set())
        timeline.restore(self.words["words"], self.edit, 2.6, 4.0)
        self.assertEqual(timeline.gone(self.words["words"], self.edit), set())
        self.assertEqual((self.edit["cutRanges"], self.edit["gaps"]), ([], []))

    def test_effect_on_removed_words_is_dropped(self):
        self.edit["effects"] = [{"fx": sorted(effects.KIND)[0], "word": 5, "until": 6}]
        self.assertEqual(effects.spans(self.words, self.edit, self.build(cutRanges=[[2.4, 4.2]])), [])

    def test_render_gap_is_black_and_silent_and_closing_shortens(self):
        s = self.base[1]
        for precise in (True, False):
            self.build(preciseCuts=precise, captions=False, holdSec=0, cutRanges=[[s["start"], s["end"]]],
                       gaps=[[s["start"], s["end"]]])
            cut.save_edit("timeline", self.edit)
            f = cut.render("timeline")
            at = self.base[0]["end"] - self.base[0]["start"] + 0.5
            px = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at:.2f}", "-i", str(f), "-frames:v", "1", "-vf",
                                 "scale=8:8", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
            self.assertLess(max(px), 24)
            pcm = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at:.2f}", "-t", "0.5", "-i", str(f), "-f", "s16le",
                                  "-ac", "1", "-"], capture_output=True).stdout
            self.assertLess(max(abs(int.from_bytes(pcm[k:k + 2], "little", signed=True)) for k in range(0, len(pcm) - 1, 2)), 60)
            held = self.length(f)
            self.edit["gaps"] = []
            cut.save_edit("timeline", self.edit)
            self.assertAlmostEqual(held - self.length(cut.render("timeline")), s["end"] - s["start"], delta=0.12)

    def length(self, f):
        return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                                    capture_output=True, text=True).stdout)


if __name__ == "__main__":
    unittest.main()
