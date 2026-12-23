"""Render Lab in the real page, start to finish: a hidden browser clicks through it on a generated take, and the
finished videos are checked frame by frame. Skipped when neither Edge nor Chrome is installed.
Set SFS_SMOKE_OUT to a folder to keep the videos and pictures it makes."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

import browser
import clips
import fixture

ENV = fixture.env()
sys.path.insert(0, str(fixture.APP / "scripts"))
import numpy as np  # noqa: E402

import cut  # noqa: E402
import renders  # noqa: E402

NAME = "b-roll é test"
BEEP = fixture.BROLL_WORDS[4][1]
KEEP = os.environ.get("SFS_SMOKE_OUT")


def frames(f, w, h, a=0, n=None, fmt="bgr24"):
    sel = ["-vf", f"select=between(n\\,{a}\\,{a + n - 1}),scale={w}:{h}"] if n else ["-vf", f"scale={w}:{h}"]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), *sel, "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", fmt, "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, len(raw) // max(1, w * h * (len(raw) // (w * h * (4 if fmt == "bgra" else 3)))) or 3)


def info(f):
    r = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(f)], capture_output=True).stdout)
    v, a = (next(s for s in r["streams"] if s["codec_type"] == t) for t in ("video", "audio"))
    return {"w": v["width"], "h": v["height"], "fps": v["r_frame_rate"], "frames": int(v["nb_frames"]), "v": float(v["duration"]), "a": float(a["duration"])}


def beep_at(f):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-af", "bandpass=f=1000:w=200", "-f", "s16le", "-ac", "1", "-ar", "48000", "-"], capture_output=True).stdout
    x = np.abs(np.frombuffer(raw, np.int16).astype(float))
    e = np.convolve(x, np.ones(240) / 240, "same")
    return int(np.argmax(e > e.max() * .5)) / 48000


@unittest.skipUnless(browser.find(), "needs Edge or Chrome")
class Smoke(unittest.TestCase):
    PORT = 8792
    FLAGS = ()

    def setUp(self):
        shutil.rmtree(Path(ENV["SFS_TEST_ROOT"]) / "data" / "renders", ignore_errors=True)   # no clips left from the test before
        fixture.add_broll_project(NAME)
        self.server = fixture.start_server(self.PORT)
        self.addCleanup(fixture.stop_server, self.server)
        self.b = browser.Browser(f"http://127.0.0.1:{self.PORT}/", *self.FLAGS)
        self.addCleanup(self.b.close)
        self.open()

    def open(self):
        self.b.js("localStorage.tourOff = '1'; localStorage.welcomeSeen = '1'")
        self.b.go(f"http://127.0.0.1:{self.PORT}/")
        self.b.js(f"""window.ERR = []; addEventListener('error', e => ERR.push(e.message)); addEventListener('unhandledrejection', e => ERR.push(String(e.reason && e.reason.stack || e.reason)));
            document.querySelectorAll('.modal.show').forEach(m => m.classList.remove('show')); video.muted = true; await loadProject({json.dumps(NAME)}, true); setStep(3);
            window.until = async (f, s = 60) => {{ for (let i = 0; i < s * 20; i++) {{ if (await f()) return true; await new Promise(r => setTimeout(r, 50)); }} throw new Error('waited too long for ' + f); }}; 0""")

    def saved(self):
        return cut.load(NAME)[1]

    def render(self, mode):
        t = time.time()
        old = cut.paths(NAME)[mode]
        was = old.stat().st_mtime_ns if old.exists() else 0
        self.b.js(f"await startRender('{mode}'); 0")
        drawn = time.time() - t
        for _ in range(1200):
            time.sleep(.2)
            job = self.b.js("(await api('/api/status?' + q())).data.job") or {}
            if job.get("state") == "error" and mode == "final" and "snapshot folder" in job["message"]:
                break               # the videos are done; only the word check couldn't run (no speech model in the test studio)
            if job.get("state") == "error":
                self.fail(job["message"])
            if job.get("state") == "done" and job["finished"] > t:
                self.assertNotEqual(old.stat().st_mtime_ns, was)
                break
        else:
            self.fail("the render never finished: " + str(self.b.js("[ERR, document.querySelector('#toast')?.textContent]")))
        return old, drawn, time.time() - t

    def keep(self, f, name):
        if KEEP:
            Path(KEEP).mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, Path(KEEP) / name)


# stands in for the AI: the page's own request, answered here (each test sets window.REPLIES)
FAKE = """window.ASKED = []; window.realFetch = window.realFetch || fetch; window.fetch = async (u, o) => { if (u !== '/api/lab/ask') return realFetch(u, o); if (window.HOLD) await until(() => !window.HOLD);
    ASKED.push(JSON.parse(o.body)); const r = REPLIES.shift(); return new Response(JSON.stringify(r.error ? r : { ok: true, assistant: 'Test', ...r }), { status: r.error ? 400 : 200, headers: { 'Content-Type': 'application/json' } }); }; 0"""


class Phone(Smoke):
    def lab(self, *replies, request="a card", **pick):
        """Fill in the form and press Create."""
        b = self.b
        b.js(FAKE + f"; window.REPLIES = {json.dumps(list(replies))}; if (!$('#lab').classList.contains('show')) {{ $('#labOpen').click(); await until(() => LB.styles.length); }} 0")
        for k, v in pick.items():
            b.js(f"document.querySelector('#lab input[name={k}][value={json.dumps(v)}]').click(); 0")
        return b.js(f"$('#labAsk').value = {json.dumps(request)}; $('#labGo').click(); await until(() => LB.busy); await until(() => !LB.busy, 60); $('#labMsg').textContent")

    def shot(self, name):
        if KEEP:
            Path(KEEP).mkdir(parents=True, exist_ok=True)
            self.b.picture(Path(KEEP) / name)

    def test_request_to_finished_video(self):
        b, before = self.b, self.saved()
        # nothing ready-made; the six looks and the tick boxes are there, with a picture of the picked one
        b.js("$('#labOpen').click(); await until(() => LB.styles.length); 0")
        got = b.js("({n: LB.list.length, styles: [...document.querySelectorAll('#labStyles label')].map(l => l.textContent), secs: [...document.querySelectorAll('[name=labSecs]')].map(i => i.value)})")
        self.assertEqual((got["n"], got["secs"]), (0, ["3", "5", "7"]))
        self.assertEqual(got["styles"][:6], ["Particle Energy", "The Throwback", "Neo Brutalism", "Cinematic Metallic", "Holographic HUD", "Liquid Glass"])
        self.shot("lab-empty.png")
        for k in ("liquid-glass", "the-throwback"):
            self.assertTrue(b.js(f"document.querySelector('#lab input[value={k}]').click(); await until(() => $('#labLook figcaption').textContent.includes(labStyle().name) && $('#labLook canvas')); labStyle().id === '{k}'"), k)
        self.assertIn("YOUR TITLE", b.js("document.querySelector('#lab input[name=labStyle][value=\"\"]').click(); await until(() => $('#labLook .own')); $('#labLook').textContent"))
        # a part, a color and an animation, all in the sketch
        got = b.js("""const pick = (n, v) => document.querySelector(`#lab input[name=${n}][value="${v}"]`).click(), mean = () => { const c = $('#labLook canvas'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let r = 0, b = 0; for (let i = 0; i < d.length; i += 4) { r += d[i]; b += d[i + 2]; } return r / b; };
            pick('labStyle', 'particle-energy'); pick('labType', 'name'); await until(() => $('#labLook figcaption').textContent.startsWith('Name Tag')); const was = mean(); pick('labTone', 'fire'); pick('labMove', 'orbit-reveal'); await until(() => $('#labLook .orbit'));
            ({was, now: mean(), back: labPicked('labBack'), fields: [...document.querySelectorAll('#labFields [data-f]')].map(e => e.dataset.f), cap: $('#labLook figcaption').textContent})""")
        self.assertTrue(got["was"] < 1 < got["now"], got)                            # blue and violet, then fire
        self.assertEqual((got["back"], got["fields"]), ("clear", ["name", "role"]))
        self.assertIn("Name Tag · Particle Energy · Fire · Orbit Reveal", got["cap"])
        self.shot("lab-choices.png")
        b.js("document.querySelector('#lab input[name=labType][value=\"\"]').click(); 0")
        # the first answer doesn't draw: it's sent back with the reason, and the fixed one is kept
        bad = clips.clip(code=clips.CODE.replace("scene.add(card);", "scene.add(nothing);"))
        msg = self.lab({"clip": bad}, {"clip": clips.clip()}, request="a card with a number", labSecs="3", labStyle="neo-brutalism")
        asked = b.js("ASKED")
        self.assertIn("Ready", msg)
        self.assertEqual((len(asked), asked[0]["seconds"], asked[0]["style"], asked[0]["sound"], asked[0]["problem"]), (2, 3, "neo-brutalism", True, None))
        self.assertIn("nothing", asked[1]["problem"]["error"])
        self.assertEqual(self.saved(), before)                                       # the video isn't touched yet
        self.assertTrue(b.js("await until(() => LB.scene && LB.t > .3); labPlay(false); LB.list.length === 1 && $('#labCan').width > 100"))
        self.shot("lab-ready.png")
        # insert it, on a lane above the video
        b.js("seekOut(3); await until(() => Math.abs(headT - 3) < .1); $('#labIn').click(); await flushSave(); 0")
        (v,) = self.saved()["visuals"]
        self.assertEqual((v["secs"], v["skip"], v["volume"], v["box"]), (3, 0, 1, {"x": .5, "y": .5, "scale": 1}))
        self.assertTrue(b.js("$('#lab').classList.contains('show') === false && $('#trB .clip').getBoundingClientRect().bottom <= $('#trV').getBoundingClientRect().top + 1"))
        self.assertTrue(b.js("await until(() => visCan.style.display === 'block' && [...brLive.values()].some(s => s.at >= 0)); true"))
        self.shot("studio.png")
        # undo, redo, reopen
        b.js("undo(); await flushSave(); 0")
        self.assertEqual(self.saved()["visuals"], [])
        self.assertEqual(b.js("$('#trB').children.length"), 0)                       # and the lane goes with it
        b.js("redo(); await flushSave(); 0")
        self.assertEqual(self.saved()["visuals"], [v])
        self.open()
        self.assertEqual(b.js("await until(() => labGot.size); edit.visuals"), [v])
        # preview, then every shape in one export
        out, *_ = self.render("preview")
        self.check(out, "preview")
        b.js("edit.alsoExport = ['16:9', '1:1']; changed(); await flushSave(); 0")
        out, drawn, total = self.render("final")
        print("\n   ", {"3 shapes: drawing (s)": round(drawn, 1), "3 shapes: everything (s)": round(total, 1), "cache (MB)": round(renders.cache_size()["bytes"] / 1e6)})
        self.check(out, "final")
        for w, h in ((1920, 1080), (1080, 1080)):
            got = [p for p in out.parent.glob("*.mp4") if p.stem.startswith(NAME) and (info(p)["w"], info(p)["h"]) == (w, h)]
            self.assertTrue(got, f"no {w}x{h} export")
            self.keep(got[0], f"render {w}x{h}.mp4")
            self.assertEqual(info(got[0])["frames"], info(out)["frames"])
        _, drawn, _ = self.render("final")
        self.assertLess(drawn, 6)                                                    # the second time nothing is drawn again
        self.assertEqual(b.js("ERR"), [])

    def check(self, out, mode):
        (it,), i = cut.animations(NAME, mode), info(out)
        self.keep(out, f"render {mode}.mp4")
        self.assertEqual((i["w"], i["h"]), (it["w"], it["h"]))
        self.assertLess(abs(i["v"] - i["a"]), .15)
        n, w, h = it["f1"] - it["f0"], 90, 160
        clip, a = frames(renders.asset(it), w, h)[..., :3].astype(int), it["f0"] - 2
        vid = frames(out, w, h, a, n + 4).astype(int)
        top = slice(0, 105)                                                          # above the captions
        far = [float(np.abs(x[top] - clip[min(max(k - 2, 0), len(clip) - 1)][top]).mean()) for k, x in enumerate(vid)]
        if KEEP:
            np.savez(Path(KEEP) / f"{mode}.npz", vid=vid, clip=clip, far=far)
        self.assertLess(max(far[2:2 + n]), 9)                                        # every frame of it, in step
        self.assertGreater(min(far[1], far[2 + n]), 14)                              # and none before or after
        self.assertLess(abs(beep_at(out) - self.said), .05)                          # the voice underneath hasn't moved

    @property
    def said(self):
        words, edit = cut.load(NAME)
        import graphics
        return graphics.Timeline(cut.render_segments(NAME, words, edit)).out(BEEP)


class Lane(Phone):
    PORT = 8793
    test_request_to_finished_video = None

    def put(self, **k):
        c = json.dumps(clips.clip(**k))
        self.b.js(f"await labReady(); const r = await api('/api/lab/save', {{ method: 'POST', body: JSON.stringify({{ clip: {c}, thumb: {json.dumps(clips.PIC)} }}) }}); await openLab(); await labLoad(r.data.clip); labPlay(false); $('#labIn').click(); await flushSave(); 0")

    def drag(self, sel, dx, dy=0):
        self.b.js(f"""const e = {sel}, r = e.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2, o = (x, y) => ({{ bubbles: true, cancelable: true, clientX: x, clientY: y, pointerId: 1, button: 0, buttons: 1 }});
            const cap = Element.prototype.setPointerCapture; Element.prototype.setPointerCapture = () => {{}};
            e.dispatchEvent(new PointerEvent('pointerdown', o(x, y))); for (const k of [.3, .7, 1]) e.dispatchEvent(new PointerEvent('pointermove', o(x + {dx} * k, y + {dy} * k))); e.dispatchEvent(new PointerEvent('pointerup', o(x + {dx}, y + {dy}))); Element.prototype.setPointerCapture = cap; await flushSave(); 0""")

    def test_move_size_trim_stack_edit_replace(self):
        b = self.b
        b.js("edit.preciseCuts = false; seekOut(3); changed(); await until(() => Math.abs(headT - 3) < .1); 0")
        self.put(clear=True)
        self.put(title="Second")                                                     # overlapping: it gets a lane of its own, on top
        self.assertEqual(b.js("[$('#trB').children.length, $('#trB').children[0].textContent.includes('Second'), $('#nmB').children.length]"), [2, True, 2])
        b.js("picked = new Set(['b1']); deletePicked(); await flushSave(); 0")
        self.assertEqual((len(self.saved()["visuals"]), b.js("$('#trB').children.length")), (1, 1))
        # on the picture: select, move, size, fill
        b.js("const c = $('#trB .clip'); rnPick(edit.visuals[0].id); await until(() => $('#rnBox').style.display === 'block'); 0")
        self.drag("$('#rnBox')", 40, 60)
        box = self.saved()["visuals"][0]["box"]
        self.assertTrue(box["x"] > .55 and box["y"] > .55, box)
        self.drag("$('#rnBox').children[0]", 60, 100)
        self.assertLess(self.saved()["visuals"][0]["box"]["scale"], .95)
        self.shot("moved.png")
        b.js("$('#rnFill').click(); await flushSave(); 0")
        self.assertEqual(self.saved()["visuals"][0]["box"], {"x": .5, "y": .5, "scale": 1})
        # on the lane: trim, move
        was = self.saved()["visuals"][0]
        self.drag("$('#trB .clip .hdl.r') || $('#trB .clip').querySelectorAll('.hdl')[1]", -30)
        v = self.saved()["visuals"][0]
        self.assertTrue(.1 < v["secs"] < was["secs"] and v["at"] == was["at"], v)
        self.drag("$('#trB .clip')", 60)
        w = self.saved()["visuals"][0]
        self.assertTrue(w["at"] > v["at"] and w["secs"] == v["secs"], w)
        # edit it: a new version, swapped in where the old one is
        b.js("rnPick(edit.visuals[0].id); await rnEdit(); 0")
        self.assertTrue(b.js("$('#labHead').textContent.startsWith('✎ Edit')"))
        self.assertIn("Ready", self.lab({"clip": clips.clip(title="Newer", clear=True)}, request="bigger"))
        self.assertEqual(b.js("ASKED[0].from"), w["clip"])
        self.assertEqual(b.js("LB.list.length"), 3)                                  # the old one is kept
        b.js("labPlay(false); $('#labSwap').click(); await flushSave(); 0")
        n = self.saved()["visuals"][0]
        self.assertEqual((n["id"], n["at"], n["title"], n["clip"] != w["clip"]), (w["id"], w["at"], "Newer", True))
        self.assertEqual(b.js("ERR"), [])

    def test_when_it_cannot(self):
        b = self.b
        had = b.js("(await api('/api/lab/list')).data.clips.length")
        self.assertIn("I can't film", self.lab({"answer": "I can't film real footage."}))
        bad = {"clip": clips.clip(code=clips.CODE.replace("scene.add(card);", "scene.add(nothing);"))}
        self.assertIn("three tries", self.lab(bad, bad, bad))
        self.assertIn("Open ⚙ Settings", self.lab({"error": "No AI is connected.", "needsAi": True}))
        self.assertEqual(b.js("LB.list.length"), had)
        b.js("window.HOLD = true; REPLIES = [{clip: 1}]; $('#labGo').click(); await until(() => $('#labStop')); $('#labStop').click(); window.HOLD = false; await until(() => !LB.busy); 0")
        self.assertIn("Nothing was made", b.js("$('#labMsg').textContent"))
        self.assertEqual(b.js("ERR"), [])


class NoWebGL(Smoke):
    PORT, FLAGS = 8794, ("--disable-3d-apis",)

    def test_says_so(self):
        self.assertIn("graphics card", self.b.js("$('#labOpen').click(); await until(() => $('#labMsg').textContent); $('#labMsg').textContent"))
        self.assertIsNone(self.b.js("$('#labAsk').value = 'x'; $('#labGo').click(); await new Promise(r => setTimeout(r, 300)); LB.busy"))


del Smoke
if __name__ == "__main__":
    unittest.main()
