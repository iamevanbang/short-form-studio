"""Baseline: what the studio does today, so later changes can't quietly break it.
Run from the app folder:  python -m unittest discover -s tests -v
Uses only the standard library, FFmpeg and the studio's own packages. Never touches a real install's data."""
import json
import os
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixture  # noqa: E402

ENV = fixture.make()
os.environ.update(ENV)
import atexit, shutil  # noqa: E402
atexit.register(shutil.rmtree, ENV["SFS_TEST_ROOT"], True)  # remove the throwaway studio afterwards
sys.path.insert(0, str(fixture.APP / "scripts"))
import settings  # noqa: E402
import cut  # noqa: E402
import graphics  # noqa: E402
import cleanup  # noqa: E402

PORT = 8799
BASE = f"http://127.0.0.1:{PORT}"


def call(path, body=None, method=None):
    data = json.dumps(body).encode() if body is not None else (b"" if method == "POST" else None)
    req = urllib.request.Request(BASE + path, data=data, method=method or ("POST" if data is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


class Engine(unittest.TestCase):
    def setUp(self):
        cut.paths("fixture")["edit"].unlink(missing_ok=True)

    def test_uses_the_test_folders(self):
        self.assertEqual(Path(settings.data_dir()), Path(ENV["SFS_TEST_ROOT"]) / "data")
        self.assertIn("fixture", cut.list_projects())

    def test_new_edit_gets_defaults(self):
        words, edit = cut.load("fixture")
        self.assertEqual(edit["version"], 1)
        for k in ("cutPhrases", "cutWords", "graphics", "effects", "notes", "capRange", "audio"):
            self.assertIn(k, edit)
        self.assertEqual(len(words["words"]), 9)

    def test_save_round_trip(self):
        words, edit = cut.load("fixture")
        edit["cutWords"] = [4]
        cut.save_edit("fixture", edit)
        self.assertEqual(cut.load("fixture")[1]["cutWords"], [4])
        self.assertFalse(cut.paths("fixture")["edit"].with_name("fixture.edit.json.tmp").exists())

    def test_segments_follow_cuts(self):
        words, edit = cut.load("fixture")
        kept = lambda segs: [i for s in segs for i in s["words"]]
        self.assertEqual(kept(cut.build_segments(words, edit)), list(range(9)))
        edit["cutPhrases"] = [2]
        self.assertEqual(kept(cut.build_segments(words, edit)), [0, 1, 2, 3, 7, 8])
        edit["cutPhrases"], edit["cutWords"] = [], [4]
        self.assertNotIn(4, kept(cut.build_segments(words, edit)))
        segs = cut.build_segments(words, edit)
        self.assertTrue(all(b["start"] >= a["end"] for a, b in zip(segs, segs[1:])))

    def test_cleanup_finds_the_filler(self):
        words, edit = cut.load("fixture")
        found = [w for s in cleanup.suggest(words, edit) for w in s.get("words", [])]
        self.assertIn(4, found)  # "Um,"

    def test_captions_and_hook_in_subtitles(self):
        words, edit = cut.load("fixture")
        edit["graphics"] = [{"type": "hook", "until": 3, "lines": [{"text": "GREATEST", "word": 0, "size": "xl"},
                                                                   {"text": "SINGER", "word": 3, "size": "md"}]}]
        ass = graphics.build_ass(words, edit, cut.build_segments(words, edit))
        self.assertIn("[Events]", ass)
        self.assertIn("GREATEST", ass)
        self.assertGreater(ass.count("Dialogue:"), 3)


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cut.paths("fixture")["edit"].unlink(missing_ok=True)
        env = {**os.environ, "SFS_PORT": str(PORT)}
        root = Path(ENV["SFS_TEST_ROOT"])
        cls.log = open(root / "server.log", "w")
        cls.proc = subprocess.Popen([sys.executable, str(fixture.APP / "editor" / "server.py")], cwd=fixture.APP,
                                    env=env, stdout=cls.log, stderr=subprocess.STDOUT)
        for _ in range(60):
            try:
                call("/api/projects")
                return
            except OSError:
                time.sleep(0.25)
        raise RuntimeError("test server did not start; see " + str(root / "server.log"))

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(10)
        cls.log.close()

    def test_1_lists_and_loads(self):
        self.assertEqual(call("/api/projects"), (200, ["fixture"]))
        code, p = call("/api/project?name=fixture")
        self.assertEqual(code, 200)
        self.assertEqual(len(p["words"]), 9)
        self.assertEqual([ph["id"] for ph in p["phrases"]], [1, 2, 3])
        self.assertEqual(p["edit"]["version"], 1)

    def test_2_edit_versions_and_conflicts(self):
        _, p = call("/api/project?name=fixture")
        edit = p["edit"]
        code, r = call("/api/edit?name=fixture", {**edit, "cutWords": [4]})
        self.assertEqual(code, 200)
        self.assertEqual(call("/api/status?name=fixture")[1]["version"], edit["version"] + 1)
        code, r = call("/api/edit?name=fixture", {**edit, "cutWords": [5]})  # stale version
        self.assertEqual(code, 409)
        self.assertEqual(r["edit"]["cutWords"], [4])

    def test_3_history_snapshot(self):
        self.assertEqual(call("/api/snapshot?name=fixture&label=Baseline", method="POST")[0], 200)
        code, h = call("/api/history?name=fixture")
        self.assertEqual(code, 200)
        self.assertTrue(any(x["label"] == "Baseline" for x in h))

    def test_4_preview_render(self):
        self.assertEqual(call("/api/render?name=fixture&mode=preview", method="POST")[0], 200)
        for _ in range(240):
            job = call("/api/status?name=fixture")[1]["job"] or {}
            if job.get("state") not in ("running", "checking"):
                break
            time.sleep(0.5)
        self.assertEqual(job.get("state"), "done", job)
        out = cut.paths("fixture")["preview"]
        self.assertTrue(out.exists())
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(out)], capture_output=True, text=True).stdout)
        self.assertGreater(dur, 3.0)
        self.assertLess(dur, fixture.DURATION + 1.5)
        self.assertTrue(out.with_suffix(".segs.json").exists())

    def test_5_unknown_project(self):
        code, _ = call("/api/project?name=nope")
        self.assertIn(code, (400, 404))


if __name__ == "__main__":
    unittest.main(verbosity=2)
