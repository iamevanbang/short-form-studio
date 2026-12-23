"""Render Lab without a browser: kept clips, asking the AI, the lane above the video, drawing jobs and the server
(scripts/lab.py, scripts/renders.py)."""
import copy
import json
import os
import subprocess
import sys
import unittest
import urllib.error
import urllib.request
from types import SimpleNamespace
from unittest import mock
from urllib.parse import quote

import clips
import fixture

ENV = fixture.env()
sys.path.insert(0, str(fixture.APP / "scripts"))
import cut  # noqa: E402
import graphics  # noqa: E402
import lab  # noqa: E402
import renders  # noqa: E402

NAME = fixture.add_broll_project()


class Base(unittest.TestCase):
    def setUp(self):
        fixture.add_broll_project()
        self.words, self.edit = cut.load(NAME)
        self.clip = lab.save(clips.clip(), clips.PIC)

    def on(self, **k):
        return {"id": "b00000001", "v": 2, "clip": self.clip["id"], "title": "T", "at": 2.0, "secs": 3, "skip": 0, "box": {"x": .5, "y": .5, "scale": 1}, "volume": 1, "enabled": True, **k}

    def where(self, *vs, fps=30.0, size=(540, 960), strict=False, **edit):
        e = {**self.edit, **edit, "visuals": list(vs)}
        segs = cut.build_segments(self.words, e)
        return renders.items(e, segs, fps, size, strict), graphics.Timeline(segs)


class Kept(Base):
    def test_keep_list_hide(self):
        c = lab.load(self.clip["id"])
        self.assertEqual((c["title"], c["seconds"], c["code"], c["parent"]), ("Test card", 3, clips.CODE, None))
        two = lab.save(clips.clip(title="Two"), clips.PIC, parent=c["id"], by="Claude Code")
        self.assertEqual((two["parent"], lab.listing()[0]["id"]), (c["id"], two["id"]))
        self.assertNotIn("code", lab.listing()[0])
        lab.hide(two["id"])
        self.assertNotIn(two["id"], [x["id"] for x in lab.listing()])
        self.assertTrue(lab.load(two["id"]))                    # a video that uses it still finds it
        for bad in ("../x", "r1", None, 5, "r" + "0" * 12):
            self.assertIsNone(lab.load(bad))

    def test_bad_clips_are_refused(self):
        for bad in ({"code": ""}, {"code": "let x"}, {"code": "import x from 'y'\n" + clips.CODE}, {"code": clips.CODE + "\nimport('x')"}, {"code": clips.CODE + " " * lab.MAX_CODE}, {"seconds": 4}, {"seconds": "3"},
                    {"colors": {}}, {"colors": {**clips.COLORS, "ink": "url(x)"}}, {"fonts": {"title": "../a.ttf", "body": "b.ttf"}}):
            with self.assertRaises(lab.LabError, msg=str(bad)[:60]):
                lab.save(clips.clip(**bad), clips.PIC)
        for pic in ("", None, "data:image/svg+xml;base64,AAAA", "data:image/jpeg;base64,AAAA"):
            with self.assertRaises(lab.LabError):
                lab.save(clips.clip(), pic)
        s = lab.sounds([{"name": "ding", "at": 1}, {"name": "nope", "at": 1}, {"name": "ding", "at": 9}, {"name": "ding", "at": float("nan")}, {"name": "ding", "at": True}, "x", {"name": "ding", "at": .5, "gain": 99}], 3)
        self.assertEqual(s, [{"name": "ding", "at": .5, "gain": 6.0}, {"name": "ding", "at": 1.0, "gain": 0}])


class Asking(Base):
    def ask(self, **k):
        return lab.prompt({"request": "a big number", "style": "", "seconds": 5, "clear": False, "sound": True, "shape": "9:16", **k}, graphics.style_for(self.edit))

    def test_every_style_sends_its_own_sheet_and_notes(self):
        self.assertEqual([s["name"] for s in lab.styles()], ["Particle Energy", "The Throwback", "Neo Brutalism", "Cinematic Metallic", "Holographic HUD", "Liquid Glass"])
        for k, s in lab.STYLES.items():
            text, base, sheet = self.ask(style=k)
            self.assertTrue(sheet.is_file(), k)
            self.assertEqual((base["style"], base["colors"], base["fonts"]), (k, s["colors"], s["fonts"]))
            self.assertIn(s["guide"][0], text)
            self.assertEqual(set(s["parts"]), {t["id"] for t in lab.TYPES}, k)
            for x, y, w, h in [*s["parts"].values(), *(m["box"] for m in s["moves"])]:
                self.assertTrue(x >= 0 and y >= 0 and w > 20 and h > 20 and x + w <= 1670 and y + h <= 941, (k, x, y, w, h))
            for t in s["tones"]:
                self.assertTrue(all(len(a) == len(b) == 7 for a, b in t["map"].items()))
            for f in s["fonts"].values():
                self.assertTrue((fixture.APP / "fonts" / f).is_file(), f)
            lab.check(clips.clip(style=k, colors=s["colors"], fonts=s["fonts"]))
        text, base, sheet = self.ask(style="made-up")
        self.assertEqual((sheet, base["style"]), (None, ""))

    def test_type_color_and_animation(self):
        text, base, _ = self.ask(request="", type="stat", fields={"number": " 68% ", "label": "quit", "code": "x"}, style="particle-energy", tone="fire", move="orbit-reveal")
        for part in ("WHAT TO MAKE: a big stat", "Number: 68%. Label: quit", "HOW IT ANIMATES: Orbit Reveal", "COLOR VARIATION: Fire"):
            self.assertIn(part, text)
        self.assertEqual((base["type"], base["tone"], base["move"], base["colors"]["accent"]), ("stat", "fire", "orbit-reveal", "#ff4d1f"))
        self.assertNotIn("electric violet #a640ff", text)
        kept = lab.save({**clips.clip(), **base, "code": clips.CODE}, clips.PIC)
        self.assertEqual([lab.load(kept["id"])[k] for k in ("type", "tone", "move")], ["stat", "fire", "orbit-reveal"])
        for t in lab.TYPES:                                                     # every type works with its own examples, in every style
            fields = {f["id"]: (f.get("options") or [f["hint"]])[0] for f in t["fields"]}
            for st in ("", *lab.STYLES):
                self.assertIn(t["guide"], self.ask(request="", type=t["id"], fields=fields, style=st)[0])
        with self.assertRaisesRegex(lab.LabError, "Number"):
            self.ask(type="stat", fields={"label": "x"})
        _, base, _ = self.ask(type="nope", tone="nope", move="nope", style="liquid-glass")
        self.assertEqual((base["type"], base["tone"], base["move"]), ("", "", ""))
        _, base, _ = self.ask(style="neo-brutalism", tone="video")
        self.assertEqual(base["colors"]["accent"], graphics.style_for(self.edit)["captions"]["highlight"])
        # an edit may only change choices
        old = {"from": kept["id"], "request": "", "type": "quote", "style": "particle-energy", "tone": "ice", "move": "orbit-reveal", "seconds": 5, "sound": True}
        text, base, _ = self.ask(**old)
        self.assertIn("different now, follow THIS CLIP and the notes above for them: the colors", text)
        self.assertEqual((base["type"], base["colors"]["accent"]), ("stat", "#8fb4ff"))
        with self.assertRaises(lab.LabError):
            self.ask(**{**old, "tone": "fire"})

    def test_choices_reach_the_ai(self):
        text, base, _ = self.ask(seconds=7, clear=True, sound=False, shape="16:9")
        for part in ("7 seconds", "1920x1080", "see-through", "Sound: none", "a big number"):
            self.assertIn(part, text)
        self.assertEqual((base["seconds"], base["clear"]), (7, True))
        self.assertIn("ding", self.ask()[0])
        for bad in ({"request": "  "}, {"seconds": 4}, {"seconds": None}, {"from": "r" + "0" * 12}):
            with self.assertRaises(lab.LabError):
                self.ask(**bad)

    def test_an_edit_sends_the_old_clip_and_keeps_its_look(self):
        text, base, _ = self.ask(**{"from": self.clip["id"], "request": "make it red"})
        self.assertIn(clips.CODE, text)
        self.assertTrue(text.endswith("make it red"))
        self.assertEqual(base["colors"], clips.COLORS)
        self.assertIn("it broke", self.ask(problem={"code": "x", "error": "it broke"})[0])

    def test_reading_the_reply(self):
        _, base, _ = self.ask(seconds=3)
        reply = '```json\n{"title": "Hi", "sounds": [{"name": "ding", "at": 1}]}\n```\n```js\n' + clips.CODE + "\n```"
        c, words = lab.parse(reply, base, True)
        self.assertEqual((c["title"], c["code"], len(c["sounds"]), words), ("Hi", clips.CODE, 1, ""))
        lab.check(c)
        self.assertEqual(lab.parse(reply, base, False)[0]["sounds"], [])
        self.assertEqual(lab.parse("I can't film that.", base, True), (None, "I can't film that."))


class Lane(Base):
    def test_check(self):
        v = renders.check(self.on(secs=99, skip=1, volume=9, box={"x": 9, "y": -9, "scale": 0}))
        self.assertEqual((v["secs"], v["volume"], v["box"]), (2, 2, {"x": 1.5, "y": -.5, "scale": .1}))
        for bad in ({"clip": "r" + "0" * 12}, {"at": "2"}, {"at": float("nan")}, {"secs": True}, {"box": [1]}, {"enabled": 1}, {"v": 1}, {"html": "x"}):
            with self.assertRaises(renders.RenderError, msg=str(bad)):
                renders.check(self.on(**bad))

    def test_saving(self):
        new = {"visuals": [self.on(id=None), self.on(), self.on()]}
        renders.accept(new, {})
        self.assertEqual(len({v["id"] for v in new["visuals"]}), 3)
        odd = {"template": "from-2030"}
        new = {"visuals": [odd, self.on()]}
        renders.accept(new, {"visuals": [odd]})                 # an odd old entry blocks nothing
        self.assertIs(new["visuals"][0], odd)
        with self.assertRaises(renders.RenderError):
            renders.accept({"visuals": [odd]}, {})
        with self.assertRaises(renders.RenderError):
            renders.accept({"visuals": [self.on()] * 61}, {})
        new = {}
        renders.accept(new, {})
        self.assertEqual(new["visuals"], [])

    def test_stays_with_its_footage(self):
        (a,), tl = self.where(self.on(at=7.5))
        self.assertEqual((a["f0"], a["f1"] - a["f0"], a["frames"], a["skip"]), (round(tl.out(7.5) * 30), 90, 90, 0))
        (b,), tl = self.where(self.on(at=7.5), cutWords=[0, 1, 2])
        self.assertEqual(b["f0"], round(tl.out(7.5) * 30))
        self.assertLess(b["f0"], a["f0"])                       # words cut before it: it moves along
        self.assertEqual((b["f1"] - b["f0"], b["key"]), (90, a["key"]))      # same length, nothing to draw again
        (c,), tl = self.where(self.on(at=22.4))
        self.assertLess(c["b"], tl.total + 1 / 60)           # never makes the video longer
        self.assertEqual(self.where(self.on(enabled=False))[0], [])

    def test_two_halves_play_like_the_whole(self):
        (w,), tl = self.where(self.on())
        a, b = self.where(self.on(secs=1.2), self.on(at=3.2, secs=1.8, skip=1.2))[0]
        self.assertEqual((a["f0"], a["f1"], b["f1"], b["skip"]), (w["f0"], b["f0"], w["f1"], 36))
        self.assertEqual({a["key"], b["key"]}, {w["key"]})

    def test_drawn_again_only_when_it_looks_different(self):
        key = lambda *a, **k: self.where(self.on(*a, **k.pop("on", {})), **k)[0][0]["key"]
        a = key()
        for same in ({"volume": 0}, {"at": 5.0}, {"secs": 1}, {"skip": 1}, {"title": "x"}):
            self.assertEqual(a, key(on=same), same)
        other = lab.save(clips.clip(seconds=5), clips.PIC)["id"]
        diff = [key(fps=60.0), key(size=(1080, 1920)), key(on={"box": {"x": .4, "y": .5, "scale": 1}}), key(on={"clip": other})]
        with mock.patch.object(renders, "DRAWING", 999):
            diff.append(key())
        self.assertEqual(len({a, *diff}), 6)

    def test_covering_or_floating(self):
        see = lab.save(clips.clip(clear=True), clips.PIC)["id"]
        mode = lambda **k: self.where(self.on(**k))[0][0]["entry"]["mode"]
        self.assertEqual((mode(), mode(clip=see), mode(box={"x": .5, "y": .5, "scale": .5})), ("cutaway", "overlay", "overlay"))

    def test_sounds(self):
        two = lab.save(clips.clip(sounds=[{"name": "ding", "at": .5}, {"name": "ding", "at": 2.0, "gain": 6}]), clips.PIC)["id"]
        at = lambda **k: (lambda i: [round(c["at"] - i[0]["a"], 2) for c in renders.cues(i)])(self.where(self.on(clip=two, **k))[0])
        self.assertEqual((at(), at(skip=1, secs=2), at(secs=1), at(volume=0)), ([.5, 2.0], [1.0], [.5], []))
        loud, soft = (renders.cues(self.where(self.on(clip=two, volume=v))[0])[1] for v in (1, .5))
        self.assertAlmostEqual(loud["gain"] - soft["gain"], 6, delta=.15)
        self.assertAlmostEqual(loud["level"], 2, delta=.01)

    def test_a_lost_clip_is_never_left_out_silently(self):
        lost = self.on(clip="r" + "0" * 12)
        self.assertEqual(self.where(lost)[0], [])
        with self.assertRaisesRegex(renders.RenderError, "isn't on this computer"):
            self.where(lost, strict=True)
        self.assertEqual(self.where({**lost, "enabled": False}, {"template": "old"}, strict=True)[0], [])


class Jobs(Base):
    def item(self, **k):
        return {"key": "%024x" % abs(hash(self.id())) .__mod__(16 ** 24), "w": 16, "h": 32, "fps": 30.0, "frames": 4, "title": "T", "browser": True, "entry": {"mode": "overlay"}, **k}

    def test_alpha_and_order(self):
        i, px = self.item(), bytes((200, 100, 50, 128)) * 16 * 32
        j = renders.start_job(i)
        self.assertEqual(j.push(0, px), 1)
        self.assertEqual(j.push(0, px), 1)                      # the same one again (its answer got lost): fine, not added
        for first, data in ((2, px), (1, px[:-4]), (1, b""), (1, px * 4)):
            with self.assertRaises(renders.RenderError):
                j.push(first, data)
        with self.assertRaises(renders.RenderError):
            j.finish()                                          # not all there: not usable
        self.assertIsNone(renders.asset(i))
        j.push(1, px * 3)
        f = j.finish()
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-f", "rawvideo", "-pix_fmt", "rgba", "-"], capture_output=True).stdout
        self.assertEqual(raw, px * 4)                           # lossless, transparency included
        with self.assertRaises(renders.RenderError):
            renders.job(j.token)

    def test_cancel_timeout_disk_and_cleanup(self):
        i, px = self.item(), bytes(16 * 32 * 4)
        j = renders.start_job(i)
        j.push(0, px)
        j.cancel()
        self.assertFalse(j.tmp.exists())
        j = renders.start_job(i)                                  # the page went away
        j.push(0, px)
        j.used -= renders.IDLE_SEC + 1
        renders.sweep()
        self.assertEqual((j.state, j.tmp.exists(), renders.asset(i)), ("cancelled", False, None))
        with mock.patch.object(renders.shutil, "disk_usage", lambda p: SimpleNamespace(free=10 ** 6)):
            with self.assertRaisesRegex(renders.RenderError, "disk space"):
                renders.start_job(i)
        j = renders.start_job(i)
        j.push(0, px * 4)
        f = j.finish()
        other = renders.folder() / "my own file.mkv"
        other.write_bytes(b"x")
        renders.tidy()
        self.assertTrue(f.exists())
        os.utime(f, (1, 1))
        renders.tidy()
        self.assertEqual((f.exists(), other.exists()), (False, True))   # only ever its own clips
        other.unlink()


class Sync(Base):
    def test_cuts_never_add_up_to_a_drift(self):
        e = {**copy.deepcopy(self.edit), "cutWords": [1, 3, 9, 11, 14], "graphics": [], "captions": False}
        cut.save_edit(NAME, e)
        words, e = cut.load(NAME)
        segs = cut.render_segments(NAME, words, e)
        out = cut.render(NAME, "preview")
        n = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=nb_frames", "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout
        self.assertEqual(int(n), round((sum(s["end"] - s["start"] for s in segs) + e["holdSec"]) * 30))
        self.assertGreater(len(segs), 6)


class Server(Base):
    @classmethod
    def setUpClass(cls):
        cls.proc = fixture.start_server(8791)

    @classmethod
    def tearDownClass(cls):
        fixture.stop_server(cls.proc)

    def req(self, path, body=None, post=False):
        r = urllib.request.Request("http://127.0.0.1:8791" + path, data=json.dumps(body).encode() if body is not None else b"" if post else None, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=30) as x:
                return x.status, x.headers.get_content_type(), x.read()
        except urllib.error.HTTPError as x:
            return x.code, x.headers.get_content_type(), x.read()

    def test_files_and_health(self):
        for p in ("/api/health", "/api/projects", "/api/lab/list", "/api/clips/cache"):
            self.assertEqual(self.req(p)[0], 200, p)
        for p in ("/lab/worker.js", "/lab/player.js", "/vendor/three/three.module.min.js"):
            self.assertEqual(self.req(p)[:2], (200, "text/javascript"), p)
        for p in ("/lab/../server.py", "/lab/..%2fserver.py", "/vendor/three/../../server.py", "/lab/none.js", "/lab/styles.json", "/lab_styles/liquid-glass.webp", "/scripts/lab_styles/liquid-glass.webp"):
            self.assertNotEqual(self.req(p)[0], 200, p)
        self.assertEqual(self.req("/lab/styles/liquid-glass.webp")[:2], (200, "image/webp"))

    def test_the_player_is_sealed(self):
        with urllib.request.urlopen("http://127.0.0.1:8791/lab/player.html", timeout=30) as r:
            policy = r.headers["Content-Security-Policy"]
        for part in ("sandbox allow-scripts;", "default-src 'none'", "frame-ancestors 'self'"):
            self.assertIn(part, policy)
        self.assertNotIn("allow-same-origin", policy)
        with urllib.request.urlopen("http://127.0.0.1:8791/", timeout=30) as r:
            self.assertIn("frame-src http://127.0.0.1:8791/lab/player.html", r.headers["Content-Security-Policy"])

    def test_keep_and_hide(self):
        s, _, b = self.req("/api/lab/save", {"clip": clips.clip(title="Mine"), "thumb": clips.PIC})
        c = json.loads(b)["clip"]
        self.assertEqual((s, c["title"]), (200, "Mine"))
        self.assertEqual(json.loads(self.req("/api/lab/clip?id=" + c["id"])[2])["code"], clips.CODE)
        self.assertEqual(self.req("/api/lab/thumb?id=" + c["id"])[:2], (200, "image/jpeg"))
        for p in ("/api/lab/clip?id=../../x", "/api/lab/thumb?id=../../x"):
            self.assertNotEqual(self.req(p)[0], 200)
        self.assertEqual(self.req("/api/lab/hide", {"id": c["id"]})[0], 200)
        self.assertNotIn(c["id"], [x["id"] for x in json.loads(self.req("/api/lab/list")[2])["clips"]])
        self.assertEqual(self.req("/api/lab/save", {"clip": clips.clip(seconds=4), "thumb": clips.PIC})[0], 400)
        self.assertEqual(self.req("/api/lab/ask", {"request": ""})[0], 400)

    def test_a_missing_clip_stops_the_render_and_says_so(self):
        n = "name=" + quote(NAME)
        cut.save_edit(NAME, {**self.edit, "visuals": [self.on()]})
        s, _, b = self.req(f"/api/render?{n}&mode=final", post=True)
        self.assertEqual((s, json.loads(b)["needsAnimations"]), (409, 1))
        m = json.loads(self.req(f"/api/clips/manifest?{n}&mode=final", post=True)[2])
        self.assertEqual((len(m["items"]), m["items"][0]["w"], m["items"][0]["ready"]), (1, 1080, False))
        self.assertEqual(self.req("/api/clips/start?" + n + "&key=" + "0" * 24, post=True)[0], 409)
        self.assertEqual(self.req("/api/clips/frames?job=x&first=0", post=True)[0], 400)
        r = subprocess.run([sys.executable, str(fixture.APP / "scripts" / "cut.py"), NAME, "--mode", "final"], capture_output=True, env=os.environ, cwd=fixture.APP)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(b"isn't drawn yet", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
