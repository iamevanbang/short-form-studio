"""What someone with a brand-new install meets first: styles to pick from, and a phone clip that imports quickly."""
import json
import subprocess
import unittest
from unittest import mock

import fixture

ENV = fixture.env()
import sys  # noqa: E402
sys.path.insert(0, str(fixture.APP / "scripts"))
import cut  # noqa: E402
import graphics  # noqa: E402
import importer  # noqa: E402
import themes  # noqa: E402
import transcribe  # noqa: E402


class StarterStyles(unittest.TestCase):
    def setUp(self):
        self.old = {p: p.read_bytes() for p in graphics.STYLES.glob("*.json")}
        for p in self.old:
            p.unlink()

    def tearDown(self):
        for p in graphics.STYLES.glob("*.json"):
            p.unlink()
        for p, b in self.old.items():
            p.write_bytes(b)

    def test_new_install_gets_the_shipped_styles(self):
        _, edit = cut.load("fixture")
        edit["style"] = None
        cut.save_edit("fixture", edit)
        self.assertTrue(themes.add_starters())
        shipped = {f.name: json.loads(f.read_text(encoding="utf-8")) for f in themes.STARTERS.glob("*.json")}
        got = {f.name: json.loads(f.read_text(encoding="utf-8")) for f in graphics.STYLES.glob("*.json")}
        self.assertEqual(got, shipped)                                   # the same styles and the same default
        self.assertEqual([s["name"] for s in graphics.list_styles()],
                         ["Bold Poppins, yellow word", "Glass theme", "Historical theme", "Tech theme",
                          "Psychedelic theme", "Futuristic theme"])
        self.assertEqual(graphics.load_style()["id"], "ref-06")          # what a new video starts with
        for f, raw in shipped.items():
            if f == "settings.json":
                continue
            s = graphics.load_style(raw["id"])
            self.assertEqual((s["status"], s["reference"], s["sheets"]), ("ready", "", []))
            for part in ("captions", "hook", "list"):
                self.assertTrue((graphics.FONTS / s[part]["font"]).exists(), (f, part))
        # a video made before there were styles looks the same as it did
        old = graphics.load_style(cut.load("fixture")[1]["style"])
        for part in ("captions", "hook", "stat", "list"):
            self.assertEqual(old[part], graphics.FALLBACK_STYLE[part])

    def test_your_styles_are_left_alone(self):
        graphics.save_style({**themes.style_from("comic"), "id": "ref-01"})
        self.assertFalse(themes.add_starters())
        self.assertEqual([s["id"] for s in graphics.list_styles()], ["ref-01"])


class PhoneClips(unittest.TestCase):
    def test_working_size(self):
        size = importer.working_size
        self.assertEqual(size(2160, 3840), (1080, 1920))            # 4K upright
        self.assertEqual(size(3840, 2160, "16:9"), (1920, 1080))    # 4K sideways
        self.assertEqual(size(3840, 2160, "9:16"), (3414, 1920))    # cropped to a strip: keeps the export's height
        self.assertEqual(size(1080, 1920), (1080, 1920))
        self.assertEqual(size(640, 480), (640, 480))                # never enlarged

    def make(self, name, vf, *extra):
        out = importer.TAKES / name
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=3840x2160:rate=30:duration=1",
                        "-f", "lavfi", "-i", "sine=duration=1", "-vf", vf, *extra, "-preset", "ultrafast", "-c:a", "aac",
                        str(out)], check=True)
        self.addCleanup(out.unlink)
        return out

    def convert(self, src, frame="auto"):
        dest = src.with_name(src.stem + "-copy.mp4")
        self.addCleanup(dest.unlink, True)
        info = importer.normalize(src, dest, frame=frame)
        return info, importer.probe(dest)

    def test_hdr_mov(self):
        src = self.make("hdr.MOV", "format=yuv420p10le,setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace="
                        "bt2020nc:range=tv", "-c:v", "libx265", "-tag:v", "hvc1", "-x265-params", "log-level=error")
        info, out = self.convert(src)
        self.assertTrue(info["hdr"])
        self.assertEqual((out["codec"], out["width"], out["height"], out["hdr"]), ("h264", 1920, 1080, False))
        self.assertAlmostEqual(out["duration"], 1.0, delta=0.1)

    def test_turned_phone_mov(self):
        flat = self.make("flat.mov", "format=yuv420p", "-c:v", "libx264")
        src = flat.with_name("turned.mov")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", "-90", "-i", str(flat), "-c", "copy", str(src)],
                       check=True)
        self.addCleanup(src.unlink)
        info, out = self.convert(src)
        self.assertEqual((info["width"], info["height"]), (2160, 3840))
        self.assertEqual((out["width"], out["height"]), (1080, 1920))

    def test_falls_back_to_the_processor(self):
        real, tries = importer._convert, []

        def convert(src, dest, vf, info, progress, decode):
            tries.append(decode)
            if decode:
                raise RuntimeError("the graphics chip gave up")
            real(src, dest, vf, info, progress, decode)
        with mock.patch.object(importer, "_convert", convert):
            info, out = self.convert(importer.TAKES / "fixture.mp4")
        self.assertEqual(len(tries), 2)
        self.assertEqual(out["codec"], "h264")

    def test_says_when_the_model_is_missing(self):
        with mock.patch.object(transcribe, "_model", None), \
             mock.patch("faster_whisper.utils.download_model", side_effect=OSError("not here")):
            self.assertFalse(transcribe.model_ready())


if __name__ == "__main__":
    unittest.main()
