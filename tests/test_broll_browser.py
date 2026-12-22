"""Animated b-roll in the real page, start to finish: a hidden browser clicks through it on a generated take, and the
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
import fixture

ENV = fixture.env()
sys.path.insert(0, str(fixture.APP / "scripts"))
import numpy as np  # noqa: E402

import broll  # noqa: E402
import cut  # noqa: E402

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
        fixture.add_broll_project(NAME)
        self.server = fixture.start_server(self.PORT)
        self.addCleanup(fixture.stop_server, self.server)
        self.b = browser.Browser(f"http://localhost:{self.PORT}/", *self.FLAGS)
        self.addCleanup(self.b.close)
        self.open()

    def open(self):
        self.b.js("localStorage.tourOff = '1'; localStorage.welcomeSeen = '1'")
        self.b.go(f"http://localhost:{self.PORT}/")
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


class Phone(Smoke):
    def test_from_selection_to_every_export(self):
        b = self.b
        # pick the sentence, open the dialog, change things, cancel: nothing happens
        before = self.saved()
        b.js("selected = new Set([1]); renderPhrases(); renderTarget(); $('#addBroll').click(); await until(() => BD && BD.scene); $('#brp-headline').value = 'zzz'; $('#brp-headline').dispatchEvent(new Event('input', {bubbles: true})); $('#brCancel').click(); await flushSave(); 0")
        self.assertEqual(self.saved(), before)
        # again: it already found "three hours"; set the clock and notifications, pick a color, apply
        got = b.js("""$('#addBroll').click(); await until(() => BD && BD.scene); const first = structuredClone(BD.v);
            for (const [k, v] of [['headline', '3 hours'], ['notifications', '2'], ['accent', '#168bff']]) { const e = $('#brp-' + k); e.value = v; e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); }
            await until(() => BD.scene); const speed = BD.ready, engine = $('#brEngine').textContent; $('#brApply').click(); await until(() => !BD); await flushSave(); ({first, speed, engine})""")
        self.assertEqual((got["first"]["emph"], got["first"]["params"]["headline"]), (4, "three hours"))
        self.assertEqual(got["engine"], "3D version")
        v = self.saved()["visuals"][0]
        self.assertEqual((v["word"], v["until"], v["emph"], v["params"]["headline"], v["params"]["accent"].lower()), (0, 7, 4, "3 hours", "#168bff"))
        # undo and redo
        b.js("undo(); await flushSave(); 0")
        self.assertEqual(self.saved()["visuals"], [])
        b.js("redo(); await flushSave(); 0")
        self.assertEqual(self.saved()["visuals"], [v])
        # reopen: same thing, drawn on the live draft
        self.open()
        self.assertEqual(b.js("video.currentTime = 3.6; await until(() => visCan.style.display === 'block'); edit.visuals"), [v])
        if KEEP:
            Path(KEEP).mkdir(parents=True, exist_ok=True)
            b.picture(Path(KEEP) / "studio.png")
        # preview, then every shape in one export
        out, *_ = self.render("preview")
        self.check(out, "preview", "9:16")
        b.js("edit.alsoExport = ['16:9', '1:1']; changed(); await flushSave(); 0")
        out, drawn, total = self.render("final")
        stats = {"dialog preview ready (ms)": got["speed"], "3 shapes: drawing (s)": round(drawn, 1), "3 shapes: everything (s)": round(total, 1), "cache (MB)": round(broll.cache_size()["bytes"] / 1e6)}
        print("\n   ", stats)
        self.check(out, "final", "9:16")
        for f, (w, h) in (("16:9", (1920, 1080)), ("1:1", (1080, 1080))):
            x = out.with_name(f"{out.stem}{cut.suffix(f) if hasattr(cut, 'suffix') else ''}{out.suffix}")
            got = [p for p in out.parent.glob("*.mp4") if p.stem.startswith(NAME) and (info(p)["w"], info(p)["h"]) == (w, h)]
            self.assertTrue(got, f"no {f} export ({x})")
            self.keep(got[0], f"phone {w}x{h}.mp4")
            self.assertEqual(info(got[0])["frames"], info(out)["frames"])
        # the second time nothing is drawn again
        _, drawn, _ = self.render("final")
        self.assertLess(drawn, 6)
        self.assertEqual(b.js("ERR"), [])

    def check(self, out, mode, shape):
        (it,), i = cut.animations(NAME, mode), info(out)
        self.keep(out, f"phone {mode}.mp4")
        self.assertEqual((i["w"], i["h"]), (it["w"], it["h"]))
        self.assertLess(abs(i["v"] - i["a"]), .15)
        w, h = 90, 160
        clip, a = frames(broll.asset(it), w, h)[..., :3].astype(int), max(0, it["f0"] - 2)
        vid = frames(out, w, h, a, it["frames"] + 4).astype(int)
        top = slice(0, 110)             # above the captions
        far = [float(np.abs(x[top] - clip[min(max(n - (it["f0"] - a), 0), len(clip) - 1)][top]).mean()) for n, x in enumerate(vid)]
        s = it["f0"] - a
        self.assertEqual(len(clip), it["frames"])
        self.assertLess(max(far[s:s + it["frames"]]), 9)                            # every frame of it, in step
        if s:
            self.assertGreater(far[s - 1], 14)                                      # and none before
        self.assertGreater(far[s + it["frames"]], 14)                               # or after
        e = it["emph"]
        best = min(range(e - 6, e + 7), key=lambda k: np.abs(vid[s + e][top] - clip[k][top]).mean())
        self.assertLessEqual(abs(best - e), 1)
        self.assertLessEqual(abs(beep_at(out) - (it["f0"] + e) / it["fps"]), 1.6 / it["fps"], "the number lands when it's said")


class Everything(Smoke):
    PORT = 8793

    def test_scenes_cancel_plans_and_conflicts(self):
        b = self.b
        # every template, shape and mode draws, the same way twice, moves, and keeps overlays see-through
        r = b.js("""await brReady(); const bad = [], sum = async (t, mode, [w, h], order, extra) => { const cv = document.createElement('canvas'), n = 90;
              const s = await BRM.prepare({ template: t, mode, box: { x: .5, y: .5, scale: .7 }, seed: 7, params: { ...brDefaults(t), ...(BRC.templates[t].example || {}), ...extra } }, { canvas: cv, w: w / 4, h: h / 4, fps: 30, frames: n, emph: 45, ctx: P.brollCtx, read: true });
              const out = {}; for (const f of order) { s.drawFrame(f); out[f] = cv.getContext('2d').getImageData(0, 0, w / 4, h / 4).data; } s.dispose(); return out; };
            const px = (d, i) => i % 4 === 3 ? d[i] : d[i] * d[i | 3] / 255, off = (a, b) => a.reduce((m, _, i) => Math.max(m, Math.abs(px(a, i) - px(b, i))), 0), same = (a, b) => off(a, b) === 0, many = (a, b) => a.reduce((n, _, i) => n + (Math.abs(px(a, i) - px(b, i)) > 2), 0) / a.length, solid = d => { let n = 0; for (let i = 3; i < d.length; i += 4) n += d[i] === 255; return n / (d.length / 4); };
            for (const t of Object.keys(BRC.templates).filter(t => t !== 'custom')) for (const [k, size] of Object.entries(FRAMES)) for (const mode of ['cutaway', 'overlay']) for (const motion of ['smooth', 'snappy']) {
              const a = await sum(t, mode, size, [0, 20, 45, 89], { motion }), c = await sum(t, mode, size, [89, 45, 0], { motion }), id = [t, k, mode, motion].join(' ');
              for (const f of [0, 45, 89]) if (off(a[f], c[f]) > (t === 'phone_scroll' ? 12 : 1) || many(a[f], c[f]) > .001) bad.push([id, 'frame', f, 'depends on the order, by', off(a[f], c[f]), many(a[f], c[f])].join(' '))   /* 3D edges may round differently on the graphics card, on a few pixels */; if (same(a[0], a[45])) bad.push(id + ' stands still');
              if (mode === 'cutaway' && solid(a[45]) < 1) bad.push(id + ' has holes'); if (mode === 'overlay' && (a[45][3] !== 0 || solid(a[45]) > .97)) bad.push(id + ' hides the picture'); }
            bad""")
        self.assertEqual(r, [])
        # copied JSON (no AI connected): a bad plan is refused, a good one shows its card; an edited card is what gets applied
        ver = self.saved()["version"]
        plan = {"schema_version": "1.0", "base_version": ver, "description": "d", "operations": [
            {"op": "add_animated_broll", "template": "stat", "word": 0, "until": 7, "emphasis_word": 4, "reason": "<img src=x onerror=ERR.push('x')>", "params": {"value": 3, "suffix": " hours"}},
            {"op": "add_animated_broll", "template": "steps", "word": 8, "until": 12, "params": {}}]}
        r = b.js(f"""openPlan(); const plan = {json.dumps(plan)}, put = async p => {{ $('#planIn').value = typeof p === 'string' ? p : JSON.stringify(p); $('#planCheck').click(); await new Promise(r => setTimeout(r, 900)); }};
            const res = []; for (const p of ['{{oops', {{ ...plan, operations: [{{ op: 'run_code' }}] }}, {{ ...plan, operations: [{{ ...plan.operations[0], template: 'nope' }}] }}, {{ ...plan, operations: [plan.operations[0], plan.operations[0]] }}]) {{ await put(p); res.push($('#planApply').disabled); }}
            await put(plan); await until(() => document.querySelectorAll('.planCard').length === 2); document.querySelector('[data-pk="1"]').click(); await until(() => !$('#planApply').disabled);
            document.querySelector('[data-pe="0"]').click(); await until(() => BD && BD.scene); $('#brp-suffix').value = ' h'; $('#brp-suffix').dispatchEvent(new Event('input', {{bubbles: true}})); $('#brApply').click(); await until(() => !BD); await new Promise(r => setTimeout(r, 900));
            await until(() => !$('#planApply').disabled); $('#planApply').click(); await until(() => !$('#planModal').classList.contains('show')); await until(() => edit.visuals.length); res""")
        self.assertEqual(r, [True] * 4)
        v = self.saved()["visuals"]
        self.assertEqual([(x["template"], x["params"]["value"], x["params"]["suffix"]) for x in v], [("stat", 3, " h")])
        # a second one on the same words: said, not swallowed; replacing is a separate click
        r = b.js("""selected = new Set([1]); renderPhrases(); renderTarget(); $('#addBroll').click(); await until(() => $('#brSwap')); $('#brApply').click(); await new Promise(r => setTimeout(r, 700)); const still = !!BD, n = edit.visuals.length;
            await until(() => $('#brSwap')); $('#brSwap').click(); await until(() => !BD); await flushSave(); [still, n, edit.visuals.length, edit.visuals[0].template]""")
        self.assertEqual(r, [True, 1, 1, "phone_scroll"])
        # Cancel while drawing: nothing half-made is left, and the last video stays
        out, *_ = self.render("preview")
        was = out.read_bytes()
        b.js("edit.visuals[0].params.headline = 'new'; changed(); await flushSave(); const p = prepareAnimations('final'); await until(() => /Drawing/.test($('#brPrepMsg').textContent)); $('#brPrepX').click(); window.ANS = await p; await new Promise(r => setTimeout(r, 800)); 0")
        self.assertEqual((b.js("ANS"), out.read_bytes() == was, [f.name for f in broll.folder().glob("*.part*")]), (False, True, []))
        # the graphics driver restarts while the 3D scene is on screen: it comes back by itself
        r = b.js("video.currentTime = 3.6; await until(() => visCan.style.display === 'block'); BRM.loseContextForTest(); video.currentTime = 3.9; await new Promise(r => setTimeout(r, 1500)); await until(() => visCan.style.display === 'block'); visCan.style.display")
        self.assertEqual(r, "block")
        self.assertEqual(b.js("ERR"), [])


class NoWebGL(Smoke):
    PORT, FLAGS = 8794, ("--disable-3d-apis",)

    def test_flat_version(self):
        r = self.b.js("selected = new Set([1]); renderPhrases(); renderTarget(); $('#addBroll').click(); await until(() => BD && BD.scene); const e = $('#brEngine').textContent; $('#brApply').click(); await until(() => !BD); await flushSave(); e")
        self.assertIn("Flat version", r)
        out, *_ = self.render("preview")
        self.assertIn("flat version", self.b.asked)             # it asks before using it
        (it,) = cut.animations(NAME, "preview", flat=True)
        self.assertTrue(broll.asset(it))
        self.keep(out, "phone flat preview.mp4")


del Smoke
if __name__ == "__main__":
    unittest.main()
