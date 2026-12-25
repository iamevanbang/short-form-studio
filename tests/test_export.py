"""Exporting: the save window's answer decides where the video goes, and the caption file that can go with it.
The window itself is replaced by a file with its answer (SFS_TEST_SAVE)."""
import json
import os
import re
import shutil
import sys
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import browser
import fixture

ENV = fixture.env()
sys.path.insert(0, str(fixture.APP / "scripts"))
import cut  # noqa: E402
import srt  # noqa: E402

ROOT = Path(ENV["SFS_TEST_ROOT"])
ANSWER = ROOT / "save-answer.json"
WORDS = json.loads((ROOT / "data" / "edits" / "fixture.words.json").read_text(encoding="utf-8"))


def captions(**edit):
    e = {**cut.DEFAULT_EDIT, "preciseCuts": False, **edit}
    segs = cut.build_segments(WORDS, e)
    return srt.cues(WORDS, e, segs), srt.build(WORDS, e, segs), sum(s["end"] - s["start"] for s in segs)


class CaptionFile(unittest.TestCase):
    def test_format_and_times(self):
        got, text, total = captions()
        self.assertEqual([t for *_, t in got], ["Imagine the greatest singer.", "Um, perfect pitch.", "Zero change."])
        self.assertTrue(re.match(r"1\n00:00:00,\d{3} --> 00:00:0\d,\d{3}\nImagine the greatest singer\.\n\n2\n", text))
        for (a, b, _), nxt in zip(got, [*got[1:], (total + 1, 0, "")]):
            self.assertLess(a, b)
            self.assertLessEqual(b, nxt[0])

    def test_follows_the_cuts_and_fixes(self):
        whole = captions()[0]
        got, *_ = captions(cutPhrases=[1], cutWords=[4], fixes={"5": "Perfect", "8": ""})
        self.assertEqual([t for *_, t in got], ["Perfect pitch.", "Zero"])
        self.assertLess(got[0][0], .3)                      # moved to the start, where it is in the finished video
        self.assertGreater(whole[1][0], 1)
        self.assertEqual(len(captions(hideCaps=[1], captions=False)[0]), 3)      # still said

    def test_long_talk_is_split_and_wrapped(self):
        words = [{"w": "wonderful", "start": i * .3, "end": i * .3 + .28} for i in range(60)]
        data = {"words": words, "phrases": [{"id": 1, "text": "", "start": 0, "end": 18, "words": list(range(60))}]}
        got = srt.cues(data, {}, [{"start": 0, "end": 18.0, "words": list(range(60))}])
        self.assertEqual(sum(len(t.split()) for *_, t in got), 60)
        for a, b, t in got:
            self.assertLessEqual(len(t.split("\n")), 2)
            self.assertTrue(all(len(x) <= 50 for x in t.split("\n")), t)
            self.assertLessEqual(b - a, 6.5)

    def test_nothing_said(self):
        self.assertEqual(srt.build({"words": [], "phrases": []}, {}, [{"start": 0, "end": 3, "words": []}]), "")

    def test_clock(self):
        self.assertEqual((srt._time(0), srt._time(3661.0456), srt._time(59.9996)), ("00:00:00,000", "01:01:01,046", "00:01:00,000"))


class Studio(unittest.TestCase):
    PORT = 8788

    @classmethod
    def setUpClass(cls):
        os.environ["SFS_TEST_SAVE"] = str(ANSWER)
        cls.proc = fixture.start_server(cls.PORT)

    @classmethod
    def tearDownClass(cls):
        fixture.stop_server(cls.proc)
        os.environ.pop("SFS_TEST_SAVE")

    def setUp(self):
        self.out = ROOT / "chosen ü 日本"
        shutil.rmtree(self.out, ignore_errors=True); self.out.mkdir()
        self.edit()

    def edit(self, **e):
        cut.paths("fixture")["edit"].unlink(missing_ok=True)
        _, edit = cut.load("fixture")
        cut.save_edit("fixture", {**edit, "preciseCuts": False, "audio": {"level": False, "loudness": False, "polish": False, "sfx": False}, **e})

    def answer(self, path):
        ANSWER.write_text(json.dumps(str(path) if path else None), encoding="utf-8")

    def post(self, path, body=b""):
        try:
            with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{self.PORT}{path}", data=body, method="POST"), timeout=60) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def pick(self, path, extra=""):
        self.answer(path)
        return self.post("/api/pick-save?name=fixture" + extra)[1]

    def export(self, picked=True):
        s, d = self.post("/api/render?name=fixture&mode=final" + ("&picked=1" if picked else ""))
        self.assertEqual(s, 200, d)
        for _ in range(600):
            time.sleep(.1)
            job = json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.PORT}/api/status?name=fixture"))["job"]
            if job["state"] in ("done", "error"):
                if job["state"] == "error":       # no speech model in the test studio: the word check comes after the saving
                    self.assertIn("snapshot folder", job["message"])
                return job
        self.fail("never finished")

    def test_saved_where_chosen_with_shapes_and_captions(self):
        self.edit(alsoExport=["16:9"], srt=True)
        r = self.pick(self.out / "My reel v1.2")                 # ".mp4" is added, and ".2" isn't taken for a file type
        self.assertEqual((r["path"], r["replaces"]), (str(self.out / "My reel v1.2.mp4"), []))
        job = self.export()
        self.assertEqual(sorted(f.name for f in self.out.iterdir()), ["My reel v1.2 (wide).mp4", "My reel v1.2.mp4", "My reel v1.2.srt"])
        self.assertEqual(job["exported"], r["path"])
        self.assertIn("greatest singer", (self.out / "My reel v1.2.srt").read_text(encoding="utf-8"))
        self.assertEqual((self.out / "My reel v1.2.mp4").read_bytes(), cut.paths("fixture")["final"].read_bytes())
        # the next one starts in the same folder; everything it would replace is named, and saying no changes nothing
        r = self.pick(self.out / "My reel v1.2.mp4")
        self.assertEqual(r["replaces"], ["My reel v1.2 (wide).mp4", "My reel v1.2.srt"])
        saved = json.loads((ROOT / "studio-settings.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["lastExportDir"], str(self.out))
        self.assertTrue(saved["exportDir"])                      # the old setting is kept for going back a version
        # no caption file this time: the studio's own old one goes, yours stays
        self.edit()
        self.pick(self.out / "second.mp4"); self.export()
        self.assertFalse(cut.paths("fixture")["final"].with_suffix(".srt").exists())
        self.assertTrue((self.out / "My reel v1.2.srt").exists())
        r = self.pick(None, "&auto=1")                            # no window on this computer: a free name
        self.assertEqual(Path(r["path"]).name, "second (2).mp4")

    def test_cancel(self):
        self.assertEqual(self.pick(None), {"ok": True, "cancelled": True})
        self.assertEqual(self.post("/api/render?name=fixture&mode=final&picked=1")[0], 409)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_folder_gone(self):
        self.assertIn("isn't there", self.pick(self.out / "no" / "x.mp4")["error"])
        self.assertEqual(self.post("/api/render?name=fixture&mode=final&picked=1")[0], 409)

    def test_a_script_exports_without_a_window(self):
        job = self.export(picked=False)
        self.assertNotIn("exported", job); self.assertNotIn("exportError", job)
        self.assertTrue(cut.paths("fixture")["final"].exists())

    @unittest.skipUnless(os.name == "nt", "Windows locks open files")
    def test_the_old_file_is_open_somewhere(self):
        old = self.out / "open.mp4"; old.write_bytes(b"the one from before")
        self.assertEqual(self.pick(old)["replaces"], [])          # the window itself asks about this one
        with open(old, "rb"):
            job = self.export()
        self.assertIn("open in another program", job["exportError"])
        self.assertEqual([f.name for f in self.out.iterdir()], ["open.mp4"])
        self.assertEqual(old.read_bytes(), b"the one from before")
        self.assertTrue(cut.paths("fixture")["final"].exists())

    def test_settings_without_an_exports_folder(self):
        s = json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.PORT}/api/settings"))
        self.assertNotIn("exportDir", s)
        self.assertEqual(self.post("/api/settings", json.dumps({"dataDir": s["dataDir"]}).encode())[0], 200)

    @unittest.skipUnless(browser.find(), "needs Edge or Chrome")
    def test_page(self):
        b = browser.Browser(f"http://127.0.0.1:{self.PORT}/"); self.addCleanup(b.close)
        b.js("localStorage.tourOff = '1'; localStorage.welcomeSeen = '1'"); b.go(f"http://127.0.0.1:{self.PORT}/")
        b.js("""window.ERR = []; addEventListener('unhandledrejection', e => ERR.push(String(e.reason))); addEventListener('error', e => ERR.push(e.message));
            document.querySelectorAll('.modal.show').forEach(m => m.classList.remove('show')); video.muted = true; await loadProject('fixture', true); setStep(5);
            window.SAID = []; new MutationObserver(() => SAID.push($('#toast').textContent)).observe($('#toast'), { childList: true, characterData: true, subtree: true });
            window.until = async f => { for (let i = 0; i < 900; i++) { if (await f()) return true; await new Promise(r => setTimeout(r, 100)); } throw new Error('waited too long for ' + f); }; 0""")
        self.assertEqual(b.js("[$('#alsoSrt').checked, !!$('#setExp')]"), [False, False])
        self.answer(None)
        b.js("$('#gExport').click(); await until(() => SAID.some(s => s.startsWith('Cancelled'))); await until(() => !choosing); 0")
        self.assertEqual(b.js("[$('#gExport').disabled, lastJobState === 'running']"), [False, False])
        (self.out / "page.srt").write_text("old")
        self.answer(self.out / "page.mp4")
        b.js("$('#alsoSrt').click(); $('#gExport').click(); await until(() => lastJobState === 'running'); await until(() => ['done', 'error'].includes(lastJobState)); 0")
        self.assertIn("page.srt", b.asked)                        # asked before replacing it
        self.assertTrue(cut.load("fixture")[1]["srt"])
        self.assertIn("singer", (self.out / "page.srt").read_text(encoding="utf-8"))
        self.assertTrue((self.out / "page.mp4").exists())
        if os.environ.get("SFS_SMOKE_OUT"):
            b.js("setStep(5); 0"); b.picture(Path(os.environ["SFS_SMOKE_OUT"]) / "export.png")
        # the live view happens to be drawing something: a render waits for it instead of being turned away; Cancel still cancels
        self.assertEqual(b.js("""brJob = { mode: 'live', cancelled: false }; let r = 'waiting'; const p = prepareAnimations('final').then(x => r = x); await new Promise(r => setTimeout(r, 400));
            const a = r; brJob = null; await p; const b1 = r; const j = brJob = { mode: 'live', cancelled: false }; const p2 = prepareAnimations('final'); j.cancelled = true; brJob = null; [a, b1, await p2]"""), ["waiting", True, False])
        self.assertEqual(b.js("ERR"), [])


if __name__ == "__main__":
    unittest.main()
