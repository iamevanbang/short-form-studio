"""Wide (16:9) and vertical (9:16) frames: crop, style conversion, the set_frame operation and real renders."""
import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixture  # noqa: E402

ENV = fixture.env()
sys.path.insert(0, str(fixture.APP / "scripts"))
import cut  # noqa: E402
import graphics  # noqa: E402
import importer  # noqa: E402
import operations  # noqa: E402

DATA = Path(ENV["SFS_TEST_ROOT"]) / "data"


def wide_take():
    """A landscape copy of the fixture take (same words), as project "wide"."""
    take = DATA / "takes" / "wide.mp4"
    if not take.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-y",
                        "-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=30:duration={fixture.DURATION}",
                        "-f", "lavfi", "-i", f"sine=frequency=220:duration={fixture.DURATION}",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(take)], check=True)
    fixture.add_project("wide")
    f = DATA / "edits" / "wide.words.json"
    w = json.loads(f.read_text(encoding="utf-8"))
    w["video"] = str(take)
    f.write_text(json.dumps(w), encoding="utf-8")
    return take


class Geometry(unittest.TestCase):
    def test_crop_box(self):
        # vertical frame (the default) on a landscape take: a full-height 9:16 window
        self.assertEqual(cut.crop_box(1920, 1080, 0.5, 0.4, 1.0), (656, 0, 606, 1080))
        # wide frame on a landscape take: the whole picture
        self.assertEqual(cut.crop_box(1920, 1080, 0.5, 0.4, 1.0, 16 / 9), (0, 0, 1920, 1080))
        # wide frame on a phone take: a full-width strip, placed by cropY
        x, y, w, h = cut.crop_box(1080, 1920, 0.5, 0.4, 1.0, 16 / 9)
        self.assertEqual((x, w), (0, 1080))
        self.assertAlmostEqual(w / h, 16 / 9, delta=0.02)

    def test_old_edits_are_vertical(self):
        self.assertEqual(graphics.frame_of({}), "9:16")
        self.assertEqual(graphics.frame_of({"frame": "bogus"}), "9:16")
        self.assertEqual(cut.size({}, "final"), (1080, 1920))
        self.assertEqual(cut.size({"frame": "16:9"}, "preview"), (960, 540))

    def test_vertical_style_is_unchanged(self):
        base = copy.deepcopy(graphics.FALLBACK_STYLE)
        s = graphics.for_frame(base, "9:16")
        for part in ("captions", "hook", "stat", "list"):
            self.assertEqual(s[part], base[part])
        self.assertEqual(graphics.dims(s), (1080, 1920))

    def test_wide_style_fits_the_frame(self):
        s = graphics.for_frame(copy.deepcopy(graphics.FALLBACK_STYLE), "16:9")
        W, H = graphics.dims(s)
        self.assertEqual((W, H), (1920, 1080))
        self.assertGreater(s["captions"]["y"], 0.7)   # lower third
        g = {"type": "hook", "lines": [{"text": "POST", "word": 0, "size": "xl"},
                                       {"text": "EVERYTHING YOU MAKE TODAY, EVERY DAY", "word": 1, "size": "md"}]}
        for el in graphics.layout(g, s):
            self.assertEqual(el["x"], W // 2)
            self.assertLess(el["y"] + el["fs"] / 2, H)
            self.assertLessEqual(graphics.text_width(s["hook"]["font"], el["text"], el["fs"]), W - 80 + 1)
        self.assertIn("PlayResX: 1920", graphics.header(s))

    def test_wide_block_overrides(self):
        base = copy.deepcopy(graphics.FALLBACK_STYLE)
        base["wide"] = {"captions": {"size": 70, "y": 0.9}, "hook": {"y": 300}}
        s = graphics.for_frame(base, "16:9")
        self.assertEqual((s["captions"]["size"], s["captions"]["y"], s["hook"]["y"]), (70, 0.9, 300))
        self.assertEqual(graphics.for_frame(base, "9:16")["captions"]["size"], base["captions"]["size"])


class FrameOperation(unittest.TestCase):
    def test_set_frame(self):
        name = fixture.add_project("frame-op")
        words, edit = cut.load(name)
        plan = {"schema_version": "1.0", "base_version": edit["version"], "description": "wide",
                "operations": [{"op": "set_frame", "frame": "16:9"}]}
        new, summary, errors = operations.run_plan(plan, words, edit, [], [], [])
        self.assertEqual(errors, [])
        self.assertEqual(new["frame"], "16:9")
        plan["operations"] = [{"op": "set_frame", "frame": "4:3"}]
        _, _, errors = operations.run_plan(plan, words, edit, [], [], [])
        self.assertTrue(errors)


class Renders(unittest.TestCase):
    """Real (preview-size) renders through FFmpeg."""

    def size_of(self, video):
        info = cut.probe(video)
        return info["width"], info["height"]

    def render(self, name, frame, graphics_=None):
        words, edit = cut.load(name)
        edit["frame"] = frame
        edit["graphics"] = graphics_ or [{"type": "hook", "lines": [{"text": "IMAGINE", "word": 0, "size": "xl"}]}]
        cut.save_edit(name, edit)
        return cut.render(name, "preview")

    def test_suggested_frame(self):
        self.assertEqual(importer.suggest_frame(wide_take()), "16:9")
        self.assertEqual(importer.suggest_frame(DATA / "takes" / "fixture.mp4"), "9:16")

    def test_wide_take_wide_frame(self):
        wide_take()
        out = self.render("wide", "16:9")
        self.assertEqual(self.size_of(out), (960, 540))

    def test_phone_take_wide_frame(self):
        name = fixture.add_project("phone-wide")
        self.assertEqual(self.size_of(self.render(name, "16:9")), (960, 540))

    def test_wide_take_vertical_frame(self):
        wide_take()
        name = fixture.add_project("wide-vertical")
        f = DATA / "edits" / f"{name}.words.json"
        w = json.loads(f.read_text(encoding="utf-8"))
        w["video"] = str(DATA / "takes" / "wide.mp4")
        f.write_text(json.dumps(w), encoding="utf-8")
        self.assertEqual(self.size_of(self.render(name, "9:16")), (540, 960))

    def test_frame_shot_matches_frame(self):
        wide_take()
        self.render("wide", "16:9")
        shot = cut.frame_shot("wide", "live", 1.0, DATA / "review" / "notes" / "wide-shot.jpg")
        self.assertEqual(self.size_of(shot), (960, 540))


if __name__ == "__main__":
    unittest.main()
