"""Effects in the real page: click a clip, click an effect, and it's on and plays by itself, with nothing rendered.
Skipped when neither Edge nor Chrome is installed. Set SFS_SMOKE_OUT to a folder to keep pictures."""
import json
import os
import unittest
from pathlib import Path

import clips
import test_lab_browser as base

import cut  # noqa: E402  (its folder is on the path once the line above has run)
import lab  # noqa: E402

PLAY = """await (async () => { let on = 0, all = 0; await until(() => !video.paused, 25);
    while (!video.paused) { const T = outTime(video.currentTime), s = fxSpan(edit.effects.at(-1)); if (T > s[0] + .07 && T < s[1] - .07) { all++; if (fxCan.style.display === 'block') on++; } await new Promise(r => setTimeout(r, 25)); }
    await until(() => !video.seeking && seekT == null); await new Promise(r => setTimeout(r, 250)); return { on, all, at: outTime(video.currentTime), span: fxSpan(edit.effects.at(-1)), shown: fxCan.style.display, note: $('#fxBadge').style.display }; })()"""


class LiveEffects(base.Phone.__base__):
    PORT = int(os.environ.get("SFS_TEST_PORT", 8795))     # set it to run these side by side

    def played(self, r):
        self.assertGreater(r["all"], 3)
        self.assertGreaterEqual(r["on"] / r["all"], .9, r)
        self.assertEqual((r["shown"], r["note"]), ("block", "none"))
        self.assertTrue(r["span"][0] <= r["at"] < r["span"][1], "it rests on the effect")

    def test_click_and_it_plays(self):
        js = self.b.js
        js("document.querySelector('#trV .clip[data-ph=\"2\"]').click(); $('#addFx').click(); await until(() => document.querySelector('#fxGrid .fxc')); 0")
        self.assertIn("Then I put it away", js("$('#fxLead').textContent"))
        r = js("$('#fxTabs [data-tab=Moments]').click(); document.querySelector('#fxGrid [data-fx=glitch]').click(); " + PLAY)
        self.played(r)
        self.assertEqual(self.saved()["effects"], [{"fx": "glitch", "word": 8, "amount": .8}])
        self.assertEqual(js("[view, P.renders.preview, document.querySelectorAll('#liveLayer .lv').length]"), ["live", None, 1])    # nothing rendered, and the caption is on top
        # another click swaps it, and a look covers the whole clip
        self.played(js("$('#fxTabs [data-tab=Looks]').click(); document.querySelector('#fxGrid [data-fx=vhs]').click(); " + PLAY))
        self.assertEqual(self.saved()["effects"], [{"fx": "vhs", "word": 8, "until": 12, "amount": .8}])
        # strength
        self.played(js("$('#fxAmt').value = .4; $('#fxAmt').dispatchEvent(new Event('input')); $('#fxAmt').dispatchEvent(new Event('change')); " + PLAY))
        self.assertEqual(self.saved()["effects"][0]["amount"], .4)
        if base.KEEP:
            self.b.picture(Path(base.KEEP) / "effects.png")
        # another one on top, then undo; another clip gets its own
        js("$('#fxMore').click(); document.querySelector('#fxGrid [data-fx=grain]').click(); await until(() => !video.paused, 25); video.pause(); await flushSave(); 0")
        self.assertEqual([e["fx"] for e in self.saved()["effects"]], ["vhs", "grain"])
        js("undo(); await flushSave(); 0")
        self.assertEqual([e["fx"] for e in self.saved()["effects"]], ["vhs"])
        js("document.querySelector('#trV .clip[data-ph=\"1\"]').click(); document.querySelector('#fxGrid [data-fx=vignette]').click(); await until(() => !video.paused, 25); video.pause(); await flushSave(); 0")
        self.assertEqual([(e["fx"], e["word"]) for e in self.saved()["effects"]], [("vhs", 8), ("vignette", 0)])
        # clicking an effect's block picks it; removing it leaves the other
        js("document.querySelector('#trF [data-fx=\"0\"]').click(); await until(() => fxCur === 0); $('#fxDel').click(); await flushSave(); 0")
        self.assertEqual([e["fx"] for e in self.saved()["effects"]], ["vignette"])
        js("$('#fxDone').click(); 0")
        self.assertEqual(js("[$('#right').classList.contains('fxOpen'), getComputedStyle($('#phrases')).display !== 'none']"), [False, True])
        # opened again later, it's just there: every step, playing or not
        self.open()
        for step in (2, 3, 4, 5):
            js(f"setStep({step}); seekOut((fxSpan(edit.effects[0])[0] + fxSpan(edit.effects[0])[1]) / 2); await until(() => fxCan.style.display === 'block', 25); 0")
        js("seekOut(12); await until(() => fxCan.style.display === 'none'); 0")
        self.assertEqual(js("ERR"), [])

    def test_a_slow_effect_waits_then_plays(self):
        r = self.b.js("""edit.effects = [{ fx: 'sun_bloom', word: 8, until: 18, amount: .8 }]; changed(); await flushSave(); seekOut(fxSpan(edit.effects[0])[0] - .3); await new Promise(r => setTimeout(r, 200)); $('#play').click();
            let held = 0, went = 0, note = ''; for (let i = 0; i < 400 && !went; i++) { await new Promise(r => setTimeout(r, 25)); if (video.playbackRate === 0) { held++; note = $('#fxBadge').textContent; } else if (held) went = outTime(video.currentTime); }
            const T = outTime(video.currentTime); await new Promise(r => setTimeout(r, 600)); const on = outTime(video.currentTime) > T; video.pause(); await new Promise(r => setTimeout(r, 100)); ({ held, went, note, on, rate: video.playbackRate, ERR })""")
        self.assertGreater(r["held"], 0)
        self.assertTrue(r["went"] and r["on"], r)
        self.assertIn("Sun bloom", r["note"])
        self.assertEqual((r["rate"], r["ERR"]), (1, []))

    def test_over_an_animation(self):
        """The animation under an effect is drawn first by itself, and the effect goes over it, as in the export."""
        js = self.b.js
        clip = {"id": None, "v": 2, "clip": lab.save(clips.clip(), clips.PIC)["id"], "title": "Card", "at": 2.0, "secs": 3, "skip": 0, "box": {"x": .5, "y": .5, "scale": 1}, "volume": 1, "enabled": True}
        js(f"edit.visuals = [{json.dumps(clip)}]; changed(); await flushSave(); 0")
        js("""edit.effects = [{ fx: 'duotone', word: 3, until: 5, amount: 1 }]; changed(); await flushSave(); seekOut(fxSpan(edit.effects[0])[0] + .5); await until(() => fxCan.style.display === 'block', 60); 0""")
        n = js("+fxCan.dataset.n")
        live = js("(() => { const c = document.createElement('canvas'); c.width = 27; c.height = 48; const x = c.getContext('2d'); x.drawImage(fxCan, 0, 0, 27, 48); return [...x.getImageData(0, 0, 27, 48).data].filter((_, i) => i % 4 < 3); })()")
        import numpy as np
        from test_text_browser import picture
        name = base.NAME
        js("edit.preciseCuts = false; edit.captions = false; changed(); await flushSave(); 0")
        out, *_ = self.render("preview")
        real = picture(out, n / 30 + .01, 27, 48)
        self.assertLess(np.abs(np.array(live).reshape(48, 27, 3) - real).mean(), 9)
        self.assertEqual(js("ERR"), [])
        self.assertFalse(cut.load(name)[1].get("captions"))


if __name__ == "__main__":
    unittest.main()
