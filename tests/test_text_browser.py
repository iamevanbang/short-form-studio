"""Text on the video in the real page: it follows the playhead, a real mouse picks, drags and retypes it, the bar under the
video restyles it, previews have no text burned in, and the export shows the same thing the page did.
Skipped when neither Edge nor Chrome is installed. Set SFS_SMOKE_OUT to a folder to keep pictures."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

import browser
import fixture
import test_lab_browser as base

sys.path.insert(0, str(fixture.APP / "scripts"))
import numpy as np  # noqa: E402

import cut  # noqa: E402

NAME = base.NAME


def picture(f, t, w=540, h=960):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(f), "-frames:v", "1", "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(h, w, 3).astype(int)


class LiveText(base.Phone.__base__):   # just its tools, not its tests
    PORT = 8794

    def mouse(self, kind, x, y, n=1):
        self.b.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", buttons=0 if kind == "mouseReleased" else 1, clickCount=n)

    def on_screen(self):
        return self.b.js("""(() => { const s = stage.getBoundingClientRect(); return [...document.querySelectorAll('#liveLayer .lv')].map(e => { const r = e.getBoundingClientRect();
            return { text: e.textContent, x: (r.left + r.right) / 2, y: (r.top + r.bottom) / 2, fx: ((r.left + r.right) / 2 - s.left) / s.width, fy: ((r.top + r.bottom) / 2 - s.top) / s.height, w: r.width / s.width, sel: e.classList.contains('sel') }; }); })()""")

    def at(self, t):
        self.b.js(f"video.pause(); seekOut({t}); await until(() => !video.seeking && (view !== 'live' || seekT == null)); await new Promise(r => setTimeout(r, 150)); 0")
        return self.on_screen()

    def test_edit_text_on_the_video(self):
        b, js = self.b, self.b.js
        out = lambda i: js(f"outTime(P.words[{i}].start) + .1")
        t0, t8, t11 = out(0), out(8), out(11)
        # a selected phrase never freezes the caption: it follows the playhead, and so does the bar
        js("selected = new Set([1]); renderPhrases(); renderTarget(); 0")
        first, later = self.at(t0), self.at(t8)
        self.assertEqual(len(later), 1)
        self.assertNotEqual(first[0]["text"], later[0]["text"])
        self.assertIn("THEN", later[0]["text"].upper())
        self.assertIn("Then I put it away", js("$('#txWho').textContent"))
        # clicking picks its phrase; dragging moves it, and only that phrase
        c = later[0]
        self.mouse("mousePressed", c["x"], c["y"]); self.mouse("mouseReleased", c["x"], c["y"])
        self.assertEqual(js("[...selected]"), [2])
        self.assertTrue(self.at(t8)[0]["sel"])
        self.mouse("mousePressed", c["x"], c["y"]); self.mouse("mouseMoved", c["x"] + 20, c["y"] + 40); self.mouse("mouseMoved", c["x"], c["y"] + 75); self.mouse("mouseReleased", c["x"], c["y"] + 75)
        moved = self.on_screen()[0]
        self.assertAlmostEqual(moved["y"], c["y"] + 75, delta=3)
        js("await flushSave(); await new Promise(r => setTimeout(r, 200)); 0")
        self.assertAlmostEqual(self.on_screen()[0]["y"], moved["y"], delta=2)     # the studio agrees with the page
        self.assertEqual(list(self.saved()["capPos"]), ["2"])
        # restyle it with the bar: seen at once, before anything is saved
        js("$('#txColor').value = '#00ff00'; $('#txColor').dispatchEvent(new Event('input')); await new Promise(r => setTimeout(r, 60)); 0")
        self.assertEqual(js("$('#liveLayer .lv').style.color"), "rgb(0, 255, 0)")
        js("""$('#txColor').dispatchEvent(new Event('change')); $('#txHi').value = '#ff00ff'; $('#txHi').dispatchEvent(new Event('change'));
              $('#txFont').value = 'Anton-Regular.ttf'; $('#txFont').dispatchEvent(new Event('change'));
              $('#txSize').value = 150; $('#txSize').dispatchEvent(new Event('input')); $('#txSize').dispatchEvent(new Event('change')); await flushSave(); await new Promise(r => setTimeout(r, 250)); 0""")
        self.assertEqual(self.saved()["capLook"], {"2": {"color": "#00ff00", "highlight": "#ff00ff", "font": "Anton-Regular.ttf", "scale": 1.5}})
        self.assertEqual(js("$('#txSizeV').textContent"), "150%")
        js("undo(); await flushSave(); 0"); self.assertNotIn("scale", self.saved()["capLook"]["2"])
        js("redo(); await flushSave(); 0"); self.assertEqual(self.saved()["capLook"]["2"]["scale"], 1.5)
        # double-click retypes it; the words still land when they're said
        c = self.at(t11)[0]
        for n in (1, 2):
            self.mouse("mousePressed", c["x"], c["y"], n); self.mouse("mouseReleased", c["x"], c["y"], n)
        self.assertEqual(js("$('#txInput')?.value"), c["text"])
        self.assertTrue(js("$('#txInput').value = $('#txInput').value.replace(/IT/i, 'my phone'); $('#txInput').dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true})); !$('#txInput')"))
        js("await flushSave(); 0")
        self.assertEqual(self.saved()["fixes"], {"11": "my phone"})
        self.assertIn("MY PHONE", self.at(t11)[0]["text"].upper())
        # a title: picked, dragged, restyled and retyped the same way; its dialog keeps all that
        js("edit.graphics = [{type: 'stat', text: '3H', word: 4, until: 7}]; changed(); await flushSave(); await new Promise(r => setTimeout(r, 200)); 0")
        ts = out(4) + .5
        c = self.at(ts)[0]
        self.assertEqual(c["text"], "3H")
        self.mouse("mousePressed", c["x"], c["y"]); self.mouse("mouseMoved", c["x"] + 10, c["y"] - 60); self.mouse("mouseMoved", c["x"] + 40, c["y"] - 90); self.mouse("mouseReleased", c["x"] + 40, c["y"] - 90)
        js("$('#txColor').value = '#ff0000'; $('#txColor').dispatchEvent(new Event('change')); $('#txSize').value = 60; $('#txSize').dispatchEvent(new Event('change')); await flushSave(); 0")
        g = self.saved()["graphics"][0]
        self.assertTrue(g["dx"] > 0 and g["dy"] < 0)
        self.assertEqual(g["look"], {"color": "#ff0000", "scale": 0.6})
        js("openGraphic(null, 0); $('#fText').value = '4H'; $('#gSave').click(); await flushSave(); 0")
        self.assertEqual({k: self.saved()["graphics"][0].get(k) for k in ("text", "dx", "dy", "look")}, {"text": "4H", "dx": g["dx"], "dy": g["dy"], "look": g["look"]})
        self.assertEqual(self.at(ts)[0]["text"], "4H")
        if base.KEEP:
            Path(base.KEEP).mkdir(parents=True, exist_ok=True)
            b.picture(Path(base.KEEP) / "text title.png"); self.at(t11); b.picture(Path(base.KEEP) / "text caption.png")
        # Play plays the live view; a preview has no text in it, and the live text sits on top
        prev, *_ = self.render("preview")
        js("await until(() => view === 'preview' && video.readyState >= 2); 0")
        self.assertEqual(js("P.previewState"), "ok")
        plain = self.at(t11)
        self.assertEqual(len(plain), 1)
        self.assertIn("MY PHONE", plain[0]["text"].upper())
        js("$('#txEdge').value = '#112233'; $('#txEdge').dispatchEvent(new Event('change')); await flushSave(); 0")   # text changes don't make it old
        self.assertEqual(js("[view, P.previewState, previewStale]"), ["preview", "ok", False])
        live = self.at(t11)[0]
        js("edit.zoom[2] = 1.3; changed(); await flushSave(); await until(() => view === 'live' && video.readyState >= 2); 0")   # picture changes do
        self.assertEqual(js("previewStale"), True)
        js("undo(); await flushSave(); 0")
        self.assertEqual(js("[previewStale, view]"), [False, "live"])
        js("setStep(3); $('#play').click(); await until(() => !video.paused); const v = [view, step]; video.pause(); v")
        self.assertEqual(js("[view, step]"), ["live", 3])
        # the export: same words, place, size and colors as on the page, and only there
        final, *_ = self.render("final")
        if base.KEEP:
            self.keep(final, "text final.mp4"); self.keep(prev, "text preview.mp4")
        a, z = picture(final, t11), picture(prev, t11)
        ink = lambda p: np.where(np.abs(p - np.array((17, 34, 51))).max(axis=2) < 30)        # its outline, a color nothing else has
        self.assertLess(len(ink(z)[0]), 50, "no caption burned into the preview")
        ys, xs = map(np.sort, ink(a))
        self.assertGreater(len(xs), 500, "the export has the caption")
        k = len(xs) // 200
        cx, cy, wide = (xs[k] + xs[-k - 1]) / 2 / 540, (ys[k] + ys[-k - 1]) / 2 / 960, (xs[-k - 1] - xs[k]) / 540
        self.assertAlmostEqual(cx, live["fx"], delta=.02)
        self.assertAlmostEqual(cy, live["fy"], delta=.02)
        self.assertAlmostEqual(wide, live["w"], delta=.06)
        box = a[ys[k]:ys[-k - 1], xs[k]:xs[-k - 1]]
        for color in ((0, 255, 0), (255, 0, 255)):       # the words, and the one being said
            self.assertGreater((np.abs(box - np.array(color)).max(axis=2) < 40).sum(), 400)
        # editing while the export is showing goes back to the live view
        js("await loadProject(P.name, false); setView('final'); changed(); await until(() => view === 'live'); await flushSave(); 0")
        # one look for every caption, then back to the style
        js("setStep(3); 0"); self.at(t11)
        js("$('#txAll').click(); await flushSave(); await new Promise(r => setTimeout(r, 200)); 0")
        e = self.saved()
        self.assertEqual((e["capLook"], e["look"]["captions"]["color"], e["look"]["captions"]["scale"]), ({}, "#00ff00", 1.5))
        self.at(out(16))          # another sentence
        self.assertEqual(js("[$('#liveLayer .lv').style.color, $('#txSizeV').textContent]"), ["rgb(0, 255, 0)", "150%"])
        js("$('#txReset').click(); await flushSave(); 0")
        self.assertEqual(self.saved()["look"], {})
        # the export has its own captions: the live ones on screen when it opens must not stay over it
        js("await loadProject(P.name, false); setStep(5); 0"); self.at(t11)
        self.assertEqual(js("const n = document.querySelectorAll('#liveLayer .lv').length; setView('final'); await new Promise(r => setTimeout(r, 400)); [n > 0, view, $('#liveLayer').children.length]"), [True, "final", 0])
        self.assertEqual(js("ERR"), [])

    def test_text_is_always_on_the_video(self):
        b, js = self.b, self.b.js
        js("localStorage.liveText = '0'; 0")        # an old "hide text" setting must not hide it any more
        self.open()
        at = js("(P.overlay.find(i => i.phrase === 2).a + .1)")
        for step in (2, 3, 4, 5):                    # every step, with nothing rendered
            js(f"setStep({step}); 0")
            self.assertIn("THEN", " ".join(x["text"] for x in self.at(at)).upper(), f"step {step + 1}")
            self.assertIn("Then I put it away", js("$('#txWho').textContent"))
        js("setStep(4); $('#play').click(); await until(() => !video.paused && outTime(video.currentTime) > %f); const t = $('#liveLayer').textContent; video.pause(); window.T = t; 0" % (at + .3))
        self.assertTrue(js("T"), "and while it plays")
        # switched off for the whole video: the bar says so and turns them back on
        js("edit.captions = false; changed(); await flushSave(); 0")
        self.assertEqual(self.at(at), [])
        js("$('#txOn').click(); await flushSave(); 0")
        self.assertEqual(len(self.at(at)), 1)
        self.assertEqual(js("ERR"), [])

    def test_a_preview_from_an_older_version_is_never_shown(self):
        prev, *_ = self.render("preview")
        f = prev.with_suffix(".segs.json")
        d = json.loads(f.read_text(encoding="utf-8"))
        for k in ("text", "mark"):
            d.pop(k)
        f.write_text(json.dumps(d), encoding="utf-8")
        self.open()
        self.assertEqual(self.b.js("setStep(4); [view, P.previewState, P.renders.preview]"), ["live", "none", None])


    def test_play_always_shows_the_captions(self):
        js = self.b.js
        js("edit.captions = true; edit.graphics = []; changed(); await flushSave(); setStep(0); 0")
        js("await loadProject(P.name, true); await until(() => video.readyState > 1); 0")
        self.assertEqual(js("step"), 4)         # left on Style: it opens where you can watch it
        for start in range(6):
            r = js(f"""setStep({start}); seekOut(P.overlay.find(i => i.kind === 'cap').a); await until(() => !video.seeking); video.muted = true; $('#play').click();
                await until(() => !video.paused && [...document.querySelectorAll('#liveLayer .lv')].some(e => e.offsetWidth), 8); const at = step; video.pause(); at""")
            self.assertEqual(r, start or 4)
        self.assertEqual(js("ERR"), [])


if __name__ == "__main__":
    unittest.main()
