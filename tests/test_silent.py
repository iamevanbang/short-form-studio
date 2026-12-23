"""Videos nobody speaks in (a product shot, a clip with music, a silent one) import, preview and export."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

import fixture

ENV = fixture.env()
sys.path.insert(0, str(fixture.APP / "scripts"))
import check_final  # noqa: E402
import cut  # noqa: E402
import importer  # noqa: E402
import transcribe  # noqa: E402

SOUND = {"music": ["-f", "lavfi", "-i", "sine=frequency=440:duration=3.4"], "quiet": ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=3.4"]}


class Silent(unittest.TestCase):
    def make(self, kind):
        src, name = Path(ENV["SFS_TEST_ROOT"]) / f"{kind}-src.mp4", f"silent {kind}"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=24:duration=3.333", *SOUND[kind],
                        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True)
        real = transcribe.transcribe

        def nobody_speaks(video, out, prompt="", *a, **k):      # the real one needs its speech model; it hears nothing here
            transcribe.load_audio(video)
            data = {"video": str(Path(video).resolve()), "duration": 3.371, "prompt": prompt, "words": [], "phrases": []}
            Path(out).write_text(json.dumps(data), encoding="utf-8")
            return data
        transcribe.transcribe = nobody_speaks
        self.addCleanup(setattr, transcribe, "transcribe", real)
        importer.import_video(src, name, "", lambda *a: None, "auto")
        return name

    def test_import_preview_and_export(self):
        for kind in SOUND:
            for keep in (False, True):
                with self.subTest(sound=kind, keepTiming=keep):
                    name = self.make(kind)
                    words, edit = cut.load(name)
                    edit["keepTiming"] = keep
                    cut.save_edit(name, edit)
                    self.assertEqual([(s["start"], s["words"]) for s in cut.build_segments(*cut.load(name))], [(0.0, [])])
                    for mode in ("preview", "final"):
                        cut.render(name, mode)
                        got = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(cut.paths(name)[mode])], capture_output=True, text=True, check=True).stdout)["streams"]
                        self.assertEqual({s["codec_type"] for s in got}, {"video", "audio"})
                        self.assertAlmostEqual(float(got[0]["duration"]), 3.37, delta=.1)
                    c = check_final.check(name)
                    self.assertTrue(c["passed"])
                    self.assertEqual(c["expected_words"], 0)


if __name__ == "__main__":
    unittest.main()
