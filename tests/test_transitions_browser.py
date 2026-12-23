"""Transitions in the real page: click a join, click a transition, it plays; and a render shows the same thing.
Skipped when neither Edge nor Chrome is installed. Set SFS_SMOKE_OUT to a folder to keep pictures."""
import base64
import os
import subprocess
import unittest
from pathlib import Path

import cv2
import numpy as np
import test_broll_browser as base

SMALL = "(el => { const c = document.createElement('canvas'); c.width = 27; c.height = 48; const x = c.getContext('2d'); x.drawImage(el, 0, 0, 27, 48); return [...x.getImageData(0, 0, 27, 48).data].filter((_, i) => i % 4 < 3); })"
JOIN = "document.querySelector('.join[data-join=\"8\"]').click(); await until(() => trOpen && trPics); "


def frame(f, n):
    """Frame n of a video, counted from its start (seeking by time can land on its neighbor)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vf", f"select=eq(n\\,{n}),scale=540:960", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8)[:540 * 960 * 3].reshape(960, 540, 3).astype(int)


class Transitions(base.Phone.__base__):
    PORT = int(os.environ.get("SFS_TEST_PORT", 8789))

    def small(self, what):
        return np.array(self.b.js(f"{SMALL}({what})")).reshape(48, 27, 3)

    def shown(self, what):
        return cv2.imdecode(np.frombuffer(base64.b64decode(self.b.js(f"{what}.toDataURL('image/png').split(',')[1]")), np.uint8), 1)

    def test_click_and_it_plays(self):
        js = self.b.js
        # the square shows when the pointer is between two clips, also beside a very short one, and a click opens the list
        spot = js("document.querySelector('.join[data-join=\"8\"]').scrollIntoView({ inline: 'center' }); (() => { const r = document.querySelector('.join[data-join=\"8\"]').getBoundingClientRect(), v = $('#trV').getBoundingClientRect(); return [r.left + r.width / 2, v.top + v.height / 2, r.top + r.height / 2]; })()")
        mouse = lambda kind, x, y, **k: self.b.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, **k)
        see = "[...document.querySelectorAll('#trV .join')].filter(b => getComputedStyle(b).opacity > .5).map(b => b.dataset.join)"
        mouse("mouseMoved", spot[0] + 60, spot[1])
        self.assertEqual(js("await new Promise(r => setTimeout(r, 300)); " + see), [])
        mouse("mouseMoved", spot[0] + 4, spot[1])
        self.assertEqual(js("await new Promise(r => setTimeout(r, 300)); " + see), ["8"])
        if base.KEEP:
            self.b.picture(Path(base.KEEP) / "square.png")
        mouse("mouseMoved", spot[0], spot[2])
        for kind in ("mousePressed", "mouseReleased"):
            mouse(kind, spot[0], spot[2], button="left", clickCount=1)
        js("await until(() => trOpen && trPics); 0")
        self.assertIn("to scrolling.", js("$('#trLead').textContent"))
        play = """await until(() => !video.paused, 25); const ks = new Set(); while (!video.paused) { if (trCan.style.display === 'block') ks.add(trCan.dataset.k); await new Promise(r => setTimeout(r, 8)); }
            await new Promise(r => setTimeout(r, 400)); ({ seen: ks.size, all: P.trans[0].f1 - P.trans[0].f0, shown: trCan.style.display, at: outTime(video.currentTime), a: P.trans[0].a, b: P.trans[0].b })"""
        r = js("document.querySelector('#trGrid [data-tr=Crossfade]').click(); " + play)
        self.assertGreater(r["seen"], r["all"] * .5, r)
        self.assertEqual(r["shown"], "block")
        self.assertTrue(r["a"] < r["at"] < r["b"], r)
        self.assertEqual(self.saved()["transitions"], {"8": {"t": "Crossfade", "dur": .5}})
        js("$('#trTabs [data-tab=Move]').click(); document.querySelector('#trGrid [data-tr=WhipPan]').click(); await until(() => !video.paused, 25); video.pause(); await flushSave(); 0")
        self.assertEqual(self.saved()["transitions"], {"8": {"t": "WhipPan", "dur": .4}})
        js("$('#trDur').value = 1; $('#trDur').dispatchEvent(new Event('change')); await until(() => !video.paused, 25); video.pause(); await flushSave(); 0")
        self.assertEqual(self.saved()["transitions"]["8"]["dur"], 1)
        if base.KEEP:
            self.b.picture(Path(base.KEEP) / "transitions.png")
        js("$('#trDel').click(); await flushSave(); 0")
        self.assertEqual(self.saved()["transitions"], {})
        js("undo(); await flushSave(); 0")
        self.assertEqual(list(self.saved()["transitions"]), ["8"])
        js("$('#trDone').click(); 0")
        self.assertEqual(js("[$('#right').classList.contains('trOpen'), document.querySelectorAll('.join.has').length]"), [False, 1])
        self.open()         # opened again later, it's there
        js("await until(() => TR); seekOut(P.trans[0].a + .4); await until(() => trCan.style.display === 'block', 25); seekOut(P.trans[0].b + .5); await until(() => trCan.style.display === 'none'); 0")
        self.assertEqual(js("ERR"), [])

    def test_a_render_shows_the_same(self):
        js = self.b.js
        js("""edit.preciseCuts = false; edit.captions = false; edit.transitions = { 8: { t: 'Push' + 'Left', dur: .8 }, 14: { t: 'ToBlack', dur: .6 }, 15: { t: 'FromWhite', dur: .6 }, 16: { t: 'FilmBurn', dur: .8 } };
              edit.effects = [{ fx: 'duotone', word: 15, until: 16, amount: 1 }]; changed(); await flushSave(); await trReady(); 0""")
        live = {}
        for i, it in enumerate(js("P.trans")):
            for part in (.15, .5, .85):
                n = it["f0"] + int(part * (it["f1"] - it["f0"]))
                js(f"seekOut({(n + .5) / it['fps']}); await until(() => trCan.style.display === 'block' && +trCan.dataset.k === {n - it['f0']}, 25); 0")
                live[n] = self.shown("trCan")
        # the last one has an effect over it: what shows there is the effect, drawn on top of the transition
        covered = js("P.fx.chunks.map(c => [c.f0, c.f0 + c.n])")
        self.assertTrue(any(a <= js("P.trans.at(-1).f0") < b for a, b in covered))
        for n in [n for n in live if any(a <= n < b for a, b in covered)]:
            js(f"seekOut({n + .5} / 30); await until(() => fxCan.style.display === 'block' && +fxCan.dataset.n === {n}, 60); 0")
            bare, live[n] = live[n], self.shown("fxCan")
            self.assertGreater(np.abs(live[n].astype(int) - bare).mean(), 5)
        out, *_ = self.render("preview")
        for n, pic in live.items():
            self.assertLess(np.abs(frame(out, n) - pic).mean(), 8, f"frame {n}")
        js("edit.alsoExport = ['16:9']; changed(); await flushSave(); 0")
        final, *_ = self.render("final")
        i = base.info(final)
        self.assertEqual((i["w"], i["h"]), (1080, 1920))
        self.assertLess(abs(i["v"] - i["a"]), .15)
        for n in list(live)[::2]:
            self.assertLess(np.abs(frame(final, n) - live[n]).mean(), 8, f"frame {n} of the export")
        self.assertEqual(js("ERR"), [])

    def test_an_effect_keeps_the_colors(self):
        """A render with an effect in it has the take's own colors everywhere else, as a browser shows them."""
        js = self.b.js
        js("edit.captions = false; edit.preciseCuts = false; changed(); await flushSave(); 0")
        look = "await loadProject(P.name, false); setView('preview'); await new Promise(r => setTimeout(r, 800)); video.currentTime = 1.01; await until(() => !video.seeking && video.readyState > 1); await new Promise(r => setTimeout(r, 500)); 0"
        self.render("preview")
        js(look)
        plain = self.small("video").astype(int)
        js("setView('live'); edit.effects = [{ fx: 'vignette', word: 13, amount: .5 }]; changed(); await flushSave(); 0")
        self.render("preview")
        js(look)
        self.assertLess(np.abs(self.small("video") - plain).mean(), 4)


if __name__ == "__main__":
    unittest.main()
