"""Your own photos and videos on the lane above the video, and the color sliders (scripts/media.py, scripts/color.py): the files,
the rules, real FFmpeg renders, the server, and the page next to a render. Everything is generated here; nothing personal."""
import json
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

import browser
import fixture

ENV = fixture.env()
sys.path.insert(0, str(fixture.APP / "scripts"))
import color  # noqa: E402
import cut  # noqa: E402
import cv2  # noqa: E402
import media  # noqa: E402
import numpy as np  # noqa: E402
import operations  # noqa: E402
import renders  # noqa: E402
import timeline  # noqa: E402

ROOT = Path(ENV["SFS_TEST_ROOT"])
FILES = ROOT / "my files é"
PORT = 8790


def ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)], check=True)


def made(name, *a):
    FILES.mkdir(exist_ok=True)
    f = FILES / name
    if not f.exists():
        ff(*a, f)
    return f


def photo():        # left half red, right half blue
    return made("photo one.png", "-f", "lavfi", "-i", "color=c=0xE02020:s=600x400,format=rgb24", "-vf", "drawbox=x=300:w=300:h=400:color=0x2040E0:t=fill", "-frames:v", "1")


def clip():         # 3 seconds: green, yellow, purple; a loud high tone
    return made("clip.mp4", "-f", "lavfi", "-i", "color=c=0x20C040:s=640x360:r=30:d=1,format=yuv420p[a];color=c=0xE0D020:s=640x360:r=30:d=1,format=yuv420p[b];color=c=0x9020C0:s=640x360:r=30:d=1,format=yuv420p[c];[a][b][c]concat=n=3",
                "-f", "lavfi", "-i", "sine=frequency=3000:duration=3:sample_rate=48000", "-af", "volume=6", "-c:v", "libx264", "-c:a", "aac")


def bring(f):
    tmp = media.folder() / "x.upload"
    tmp.write_bytes(f.read_bytes())
    return media.add(tmp, f.stem)


def item(m, **k):
    return {"id": "b00000001", "v": 2, "media": m["id"], "title": m["title"], "at": 0, "secs": 2, "skip": 0, "box": {"x": .5, "y": .5, "scale": 1}, "fill": True, "volume": 0, "enabled": True, **k}


def project(name, **edit):
    fixture.add_project(name)
    _, e = cut.load(name)
    e.update({"captions": False, "keepTiming": True, **edit})
    cut.save_edit(name, e)
    return name


def shot(f, t):
    """The frame at t seconds with the colors a player gives it."""
    info = cut.probe(str(f))
    vf = f"select=eq(n\\,{round(t * 30)}),{cut.as_players_do(info)},format=bgr24"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vf", vf, "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(info["height"], info["width"], 3)


def rgb(p, x, y, r=8):
    h, w = p.shape[:2]
    X, Y = int(x * w), int(y * h)
    return p[max(0, Y - r):Y + r, max(0, X - r):X + r].reshape(-1, 3).mean(0)[::-1]


def tone(f, a, b, hz):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(a), "-t", str(b - a), "-i", str(f), "-ac", "1", "-ar", "48000", "-f", "f32le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32)
    return abs((x * np.exp(-2j * np.pi * hz * np.arange(len(x)) / 48000)).mean())


class Files(unittest.TestCase):
    def test_a_photo(self):
        m = bring(photo())
        self.assertEqual((m["kind"], m["w"], m["h"], m["audio"], m["title"]), ("photo", 600, 400, False, "photo one"))
        self.assertEqual(bring(photo())["id"], m["id"])                 # the same file is kept once
        self.assertFalse(list(media.folder().glob("*.upload")) + list(media.folder().glob("*.part*")))

    def test_a_video(self):
        m = bring(clip())
        self.assertEqual((m["kind"], m["w"], m["h"], m["audio"], m["fps"]), ("video", 640, 360, True, 30))
        self.assertAlmostEqual(m["seconds"], 3, delta=.05)

    def test_big_odd_and_sideways(self):
        big = made("big.mp4", "-f", "lavfi", "-i", "testsrc2=s=2880x1620:r=29.97:d=0.5", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast")
        m = bring(big)
        self.assertEqual((m["w"], m["h"], m["fps"], m["audio"]), (1920, 1080, 30, False))
        base = made("flat.mp4", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=0.5", "-pix_fmt", "yuv420p", "-c:v", "libx264")
        side = made("side.mp4", "-display_rotation", "90", "-i", base, "-c", "copy")
        m = bring(side)
        self.assertEqual((m["w"], m["h"]), (360, 640))
        gif = made("move.gif", "-f", "lavfi", "-i", "testsrc2=s=101x77:r=10:d=1")
        m = bring(gif)
        self.assertEqual((m["kind"], m["w"] % 2, m["h"] % 2), ("video", 0, 0))

    def test_what_isnt_a_picture_is_refused(self):
        FILES.mkdir(exist_ok=True)
        for name, data in (("a.mp4", b"hello"), ("b.png", b""), ("c.jpg", b"<svg onload=alert(1)>")):
            (FILES / name).write_bytes(data)
            with self.assertRaises(media.MediaError):
                bring(FILES / name)
        snd = made("only sound.m4a", "-f", "lavfi", "-i", "sine=d=1")
        with self.assertRaises(media.MediaError):
            bring(snd)
        self.assertFalse(list(media.folder().glob("*.upload")))
        for bad in ("../x", "m1", None, 5, "m" + "0" * 20, "m" + "g" * 20):
            self.assertIsNone(media.load(bad))


class Placing(unittest.TestCase):
    def test_boxes(self):
        m = {"w": 600, "h": 400}
        self.assertEqual(media.place(m, {"x": .5, "y": .5, "scale": 1}, True, 1080, 1920), [-900, 0, 2880, 1920])
        self.assertEqual(media.place(m, {"x": .5, "y": .5, "scale": 1}, False, 1080, 1920), [0, 600, 1080, 720])
        self.assertEqual(media.place(m, {"x": .75, "y": .25, "scale": .5}, False, 1080, 1920), [540, 300, 540, 360])

    def test_untrusted_entries(self):
        m = bring(photo())
        good = renders.check(item(m))
        self.assertEqual((good["media"], good["fill"], good["volume"]), (m["id"], True, 0))
        for bad in ({"media": "../../x"}, {"media": 5}, {"box": {"x": "1", "y": 0, "scale": 1}}, {"box": {"x": .5, "y": .5, "scale": "9"}}, {"volume": "loud"}, {"secs": None}, {"skip": float("nan")}, {"evil": 1}):
            with self.assertRaises(renders.RenderError, msg=str(bad)):
                renders.check({**item(m), **bad})

    def test_missing_file_stops_an_export(self):
        n = project("gone", visuals=[item({"id": "m" + "1" * 20, "title": "Beach"})])
        with self.assertRaisesRegex(renders.RenderError, "Beach.*isn't on this computer"):
            cut.render(n, "preview")


class Color(unittest.TestCase):
    words = json.loads((ROOT / "data" / "edits" / "fixture.words.json").read_text(encoding="utf-8"))["words"]

    def test_nothing_set_changes_nothing(self):
        segs = [{"start": 0, "end": 6.0, "zoom": 1, "words": list(range(9))}]
        for e in ({}, {"color": {}}, {"color": {"b": 0}, "clipColors": []}, {"color": "x", "clipColors": [None, 5, {"from": 2, "to": 1}, {"from": "a", "to": 3}]}):
            self.assertIs(color.tint(segs, self.words, e), segs)
        old = dict(cut.DEFAULT_EDIT)
        for k in ("color", "clipColors"):
            old.pop(k)
        self.assertEqual(cut.picture_mark(old), cut.picture_mark(cut.DEFAULT_EDIT))
        self.assertNotEqual(cut.picture_mark(old), cut.picture_mark({**old, "color": {"b": 5}}))

    def test_one_clip(self):
        segs = [{"start": 0, "end": 6.0, "zoom": 1, "words": list(range(9))}]
        got = color.tint(segs, self.words, {"color": {"w": 20}, "clipColors": [{"from": 2.2, "to": 4.3, "s": -100}]})
        self.assertEqual([(s["start"], s["end"], s["words"], s.get("color")) for s in got],
                         [(0, 2.2, [0, 1, 2, 3], [0, 0, 0, 20]), (2.2, 4.3, [4, 5, 6], [0, 0, -100, 0]), (4.3, 6.0, [7, 8], [0, 0, 0, 20])])
        near = color.tint([{"start": 2.25, "end": 4.2, "zoom": 1, "words": [4, 5, 6]}], self.words, {"clipColors": [{"from": 2.2, "to": 4.3, "s": -100}]})
        self.assertEqual((len(near), near[0]["color"]), (1, [0, 0, -100, 0]))
        same = color.tint(segs, self.words, {"color": {"b": 9}, "clipColors": [{"from": 2.2, "to": 4.3, "b": 9}]})
        self.assertEqual(len(same), 1)
        two = color.tint([{**segs[0], "end": 3.0}, {**segs[0], "start": 3.0, "words": []}], self.words, {"splits": [3.0], "color": {"b": 9}})
        self.assertEqual(len(timeline.join(two, {"splits": [3.0]})), 1)

    def test_ffmpeg_takes_every_setting(self):
        for info in ({"matrix": "bt709", "height": 1080}, {"matrix": "unknown", "height": 1080}, {"matrix": "unknown", "height": 480}, {"matrix": "smpte170m", "height": 480}):
            for v in ([100] * 4, [-100] * 4, [100, -100, 100, -100]):
                ff("-f", "lavfi", "-i", "color=c=gray:s=64x64:d=0.1", "-vf", color.filters(v, info), "-f", "null", "-")

    def test_see_through_pictures(self):
        v, src = [30, 20, -40, 50], (200, 80, 40)
        mix, (k, off) = color.steps(v)
        want = [np.clip(np.clip(np.dot(row, src) / 255, 0, 1) * k + off, 0, 1) * 255 for row in mix]
        for alpha in (255, 128, 3):
            raw = bytes([*src, alpha]) * 64
            got = subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", "8x8", "-i", "-", "-vf", color.layer(v) + "format=rgba", "-f", "rawvideo", "-"], input=raw, capture_output=True, check=True).stdout[:4]
            self.assertLessEqual(max(abs(got[i] - want[i]) for i in range(3)), 2, (alpha, list(got), want))
            self.assertLessEqual(abs(got[3] - alpha), 1)
        self.assertEqual((color.layer(None), color.layer({"b": 0}), color.layer("x")), ("", "", ""))

    def test_an_assistant_can_set_it(self):
        words, edit = cut.load(project("op"))
        new, said, errors = operations.run_plan({"base_version": 1, "operations": [{"op": "set_color", "warmth": 30}, {"op": "set_color", "phrase": 2, "saturation": -100}]}, words, edit)
        self.assertEqual((errors, new["color"]), ([], {"b": 0, "c": 0, "s": 0, "w": 30}))
        self.assertEqual([s.get("color") for s in cut.build_segments(words, new)], [[0, 0, 0, 30], [0, 0, -100, 0], [0, 0, 0, 30]])
        self.assertTrue(operations.run_plan({"operations": [{"op": "set_color", "warmth": 300}]}, words, edit)[2])


class Rendered(unittest.TestCase):
    """Real files out of FFmpeg."""

    def out(self, name, **edit):
        n = project(name, audio={"level": False, "loudness": False, "polish": False, "sfx": False}, **edit)
        cut.render(n, "preview")
        return cut.paths(n)["preview"]

    def near(self, a, b, d=9, msg=None):
        self.assertTrue(np.all(np.abs(np.array(a) - np.array(b)) <= d), (np.round(a), b, msg))

    def test_overlays(self):
        p, c = bring(photo()), bring(clip())
        plain = self.out("plain")
        f = self.out("lane", visuals=[item(p, at=.5, secs=1), item(c, id="b00000002", at=2, secs=1.5, skip=.5, fill=False, volume=1, box={"x": .7, "y": .2, "scale": .5}), item(c, id="b00000003", at=4.5, secs=1)])
        self.near(rgb(shot(f, 1), .4, .5), (0xE0, 0x20, 0x20))
        self.near(rgb(shot(f, 1), .6, .1), (0x20, 0x40, 0xE0))
        for t in (.3, 1.7, 4.2, 5.7):                                       # around them: the video itself
            self.near(rgb(shot(f, t), .3, .3), rgb(shot(plain, t), .3, .3), 3, t)
        self.near(rgb(shot(f, 2.3), .7, .2), (0x20, 0xC0, 0x40))            # half a second in: still its first color...
        self.near(rgb(shot(f, 2.7), .7, .2), (0xE0, 0xD0, 0x20))            # ...then its second
        self.near(rgb(shot(f, 2.3), .7, .7), rgb(shot(plain, 2.3), .7, .7), 3)
        self.assertGreater(tone(f, 2.1, 3.4, 3000), .05)                    # its sound: on for one, off for the other
        self.assertLess(tone(f, 4.6, 5.4, 3000), .002)
        self.assertLess(tone(f, .5, 1.9, 3000), .002)
        for a, b in ((.5, 1.4), (2.1, 3.4), (4.6, 5.4)):                    # the voice never changes
            self.assertAlmostEqual(tone(f, a, b, 220) / tone(plain, a, b, 220), 1, delta=.03)
        frames = lambda x: int(cv2.VideoCapture(str(x)).get(cv2.CAP_PROP_FRAME_COUNT))
        self.assertEqual(frames(f), frames(plain))

    def test_exact_frames(self):
        p = bring(photo())
        f, plain = self.out("exact", visuals=[item(p, at=1.0, secs=1.0)]), self.out("plain")
        for n, on in ((29, False), (30, True), (59, True), (60, False)):
            self.assertEqual(abs(rgb(shot(f, n / 30), .4, .5) - (0xE0, 0x20, 0x20)).max() < 12, on, n)

    def test_a_transition_between_two_colors(self):
        e = dict(cutRanges=[[2.2, 2.5]], clipColors=[{"from": 0, "to": 2.35, "s": -100}])
        n = project("cross", audio={"sfx": False}, transitions={"4": {"t": "Crossfade", "dur": 1.0}}, **e)
        words, edit = cut.load(n)
        import transitions
        segs = cut.render_segments(n, words, edit)
        got = transitions.items(words, edit, segs, 30, (540, 960), True)
        self.assertEqual(len(got), 1)
        cut.render(n, "preview", flat=True)
        f = cut.paths(n)["preview"]
        spread = lambda t: float(np.abs(shot(f, t).astype(int) - shot(f, t).astype(int).mean(2, keepdims=True)).mean())
        a, m, b = spread(.5), spread(got[0]["a"] + .5), spread(4)
        self.assertTrue(a < 2 < m < b, (a, m, b))

    def test_color(self):
        gray = self.out("bw", clipColors=[{"from": 2.2, "to": 4.3, "s": -100}])
        plain = self.out("plain")
        spread = lambda p: float(np.abs(p.astype(int) - p.astype(int).mean(2, keepdims=True)).mean())
        self.assertLess(spread(shot(gray, 3)), 2)
        self.assertGreater(spread(shot(gray, 1)), 20)
        self.near(rgb(shot(gray, 1), .4, .4), rgb(shot(plain, 1), .4, .4), 3)
        warm = shot(self.out("warm", color={"w": 80, "b": 30}), 1).reshape(-1, 3).mean(0) - shot(plain, 1).reshape(-1, 3).mean(0)
        self.assertGreater(warm[2], warm[0] + 5)
        self.assertGreater(warm[1], 5)


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = fixture.start_server(PORT)
        cls.b = browser.Browser(f"http://127.0.0.1:{PORT}/", "--autoplay-policy=no-user-gesture-required")
        cls.b.js("localStorage.tourOff = '1'; localStorage.welcomeSeen = '1'")
        cls.b.go(f"http://127.0.0.1:{PORT}/")
        cls.b.js("window.said = []; new MutationObserver(() => said.push(document.querySelector('#toast').textContent)).observe(document.querySelector('#toast'), { childList: true, characterData: true, subtree: true }); 1")

    @classmethod
    def tearDownClass(cls):
        cls.b.close()
        fixture.stop_server(cls.proc)

    def open(self, name, **edit):
        project(name, **edit)
        self.b.js(f"await loadProject({json.dumps(name)}, true); endTour(); setStep(3); if (view !== 'live') setView('live'); video.muted = true; coOn = false; 1")
        self.wait("video.readyState >= 2")

    def wait(self, what, sec=40):
        end = time.time() + sec
        while time.time() < end:
            if self.b.js(f"!!({what})"):
                return
            time.sleep(.1)
        self.fail(f"never happened: {what}; {self.b.js('said.slice(-3)')}")

    def add(self, f, name=None):
        import base64
        data = base64.b64encode(f.read_bytes()).decode()
        kind = "image/png" if f.suffix == ".png" else "video/mp4"
        n = self.b.js("(edit.visuals || []).length")
        self.b.js(f"addMedia(new File([Uint8Array.from(atob('{data}'), c => c.charCodeAt(0))], {json.dumps(name or f.name)}, {{ type: '{kind}' }})); 1")
        self.wait(f"(edit.visuals || []).length === {n + 1} && !mediaBusy")

    def at(self, t):
        self.b.js(f"video.pause(); seekOut({t}); 1")
        self.wait("!video.seeking && video.readyState >= 2")
        self.wait("[...brLive.values()].every(s => !s.own || s.err || s.at >= 0 || !s.scene)")
        time.sleep(.5)

    def stage(self):
        r = self.b.js("(() => { document.querySelector('#rnBox').style.visibility = 'hidden'; $('#safe').classList.remove('on'); $('#badge').style.display = 'none'; const r = stage.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")
        f = ROOT / "stage.png"
        self.b.picture(f)
        self.b.js("document.querySelector('#rnBox').style.visibility = ''; 1")
        p, (x, y, w, h) = cv2.imread(str(f)), r
        return p[round(y):round(y + h), round(x):round(x + w)]

    def same(self, name, times, d=7):
        """The live view next to a real render, as soft small pictures."""
        self.b.js("await save(); 1")
        self.wait("!dirty")
        cut.render(name, "preview")
        for t in times:
            self.at(t)
            live = self.stage()
            made = cv2.resize(shot(cut.paths(name)["preview"], t), live.shape[1::-1], interpolation=cv2.INTER_AREA)
            soft = lambda p: cv2.resize(cv2.GaussianBlur(p, (0, 0), 6), (18, 32), interpolation=cv2.INTER_AREA)[2:-2, 1:-1].astype(int)
            off = np.abs(soft(live) - soft(made)).mean()
            if off >= d:
                cv2.imwrite(str(ROOT.parent / f"differs-{name}-{t}.png"), np.hstack([live, made]))
            self.assertLess(off, d, (name, t))

    def test_add_move_size_and_match(self):
        self.open("page")
        self.at(.5)
        self.add(photo())
        v = self.b.js("edit.visuals[0]")
        self.assertEqual((v["title"], v["fill"], v["secs"], v["volume"]), ("photo one", True, 4, 0))
        self.assertAlmostEqual(v["at"], .5, delta=.05)
        self.assertEqual(self.b.js("[$('#rnBar').classList.contains('on'), $('#rnEditBtn').style.display, $('#rnVolL').style.display, $('#nmB').textContent]"), [True, "none", "none", "🖼 Overlays"])
        self.at(1)
        self.assertLess(abs(rgb(self.stage(), .4, .5) - (0xE0, 0x20, 0x20)).max(), 14)
        self.b.js("$('#rnCorner').click(); 1")
        a = self.b.js("rnRect(edit.visuals[0])")
        self.assertTrue(a[0] > .5 and a[1] < .1 and a[0] + a[2] < 1, a)
        self.b.js("$('#rnCorner').click(); $('#rnCorner').click(); 1")
        a = self.b.js("rnRect(edit.visuals[0])")
        self.assertTrue(a[0] < .1 and a[1] + a[3] > .9, a)
        self.b.js("$('#rnFit').click(); 1")
        self.assertEqual(self.b.js("rnRect(edit.visuals[0]).map(x => +x.toFixed(3))"), [0, .313, 1, .375])
        self.same("page", (1, 3))
        self.b.js("$('#rnFill').click(); 1")
        self.b.js("const z = $('#rnSize'); z.value = 60; z.oninput({ target: z }); z.onchange(); 1")
        self.assertEqual(self.b.js("[edit.visuals[0].fill, edit.visuals[0].box.scale]"), [False, .6])
        self.b.js("$('#undoBtn').click(); 1")
        self.assertTrue(self.b.js("edit.visuals[0].fill"))

    def test_a_video_overlay_plays_in_step(self):
        self.open("moving")
        self.at(1)
        self.add(clip())
        self.assertNotEqual(self.b.js("$('#rnVolL').style.display"), "none")
        for t, want in ((1.5, (0x20, 0xC0, 0x40)), (2.5, (0xE0, 0xD0, 0x20)), (3.6, (0x90, 0x20, 0xC0)), (1.2, (0x20, 0xC0, 0x40))):
            self.at(t)
            self.assertLess(abs(rgb(self.stage(), .5, .5) - want).max(), 14, t)
        self.at(1.1)
        self.b.js("video.play(); 1")
        time.sleep(1.5)
        off = self.b.js("(() => { const v = edit.visuals[0], el = [...brLive.values()][0]; return [headT, video.paused, el.at]; })()")
        self.assertFalse(off[1])
        self.assertAlmostEqual(off[2], off[0] - 1, delta=.25)
        self.b.js("video.pause(); 1")
        # sliced: the second half carries on where the first stops
        self.at(2.5)
        self.b.js("doSlice(false, [sliceable('b', 0)]); 1")
        v = self.b.js("edit.visuals.map(v => [v.secs, v.skip, v.media])")
        self.assertEqual((len(v), v[0][2] == v[1][2]), (2, True))
        self.assertAlmostEqual(v[1][1], 1.5, delta=.05)
        self.same("moving", (1.5, 3.6))

    def test_color_matches_the_export(self):
        self.open("tinted")
        self.b.js("$('#coOpen').click(); 1")
        self.wait("$('#coBar').classList.contains('on')")
        drag = "((k, x) => { const i = document.querySelector(`[data-cs=${k}]`); i.value = x; i.dispatchEvent(new Event('input', { bubbles: true })); i.dispatchEvent(new Event('change', { bubbles: true })); })"
        for name, sets in (("strong", {"b": 40, "c": 50, "s": 60, "w": 70}), ("cold", {"b": -40, "c": -50, "s": -60, "w": -70})):
            for k, x in sets.items():
                self.b.js(f"{drag}('{k}', {x}); 1")
            self.assertEqual(self.b.js("edit.color"), sets)
            self.same("tinted", (1, 3), 6)
        # one clip: slice it out, then only that one goes black and white
        for t in (2, 4):
            self.at(t)
            self.b.js("sliceClip(); changed(); 1")
        self.at(3)
        self.tap("#trV .clip.v", 1)
        self.at(3)
        self.b.js(f"{drag}('s', -100); 1")
        self.assertEqual(self.b.js("segs.map(s => s.color[2])"), [-60, -100, -60])
        spread = lambda p: float(np.abs(p.astype(int) - p.astype(int).mean(2, keepdims=True))[10:-10, 10:-10].mean())
        self.at(1)
        a = spread(self.stage())
        self.at(3)
        self.assertLess(spread(self.stage()), a)
        self.b.js("document.querySelector('[data-cs=w]').value = 0; " + f"{drag}('w', 0); 1")
        self.same("tinted", (1, 3, 5), 6)
        self.at(3)
        self.assertEqual(self.b.js("[vSeg(), document.querySelectorAll('#tlInner .clip.cur').length]"), [1, 1])     # still the active one
        self.b.js("$('#coReset').click(); 1")
        self.assertEqual(self.b.js("[edit.clipColors.length, edit.color.s]"), [0, -60])
        self.b.js("document.querySelector('[data-co=all]').click(); $('#coReset').click(); 1")
        self.assertEqual(self.b.js("[edit.color, video.style.filter]")[0], {})
        time.sleep(.2)
        self.assertEqual(self.b.js("video.style.filter"), "")

    def tap(self, what, n=0):
        """A real mouse click on the n-th one."""
        x, y = self.b.js(f"(() => {{ const r = document.querySelectorAll({json.dumps(what)})[{n}].getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()")
        for t in ("mousePressed", "mouseReleased"):
            self.b.call("Input.dispatchMouseEvent", type=t, x=x, y=y, button="left", clickCount=1)
        time.sleep(.3)

    def test_color_changes_the_active_item(self):
        a, b = bring(photo()), bring(clip())
        self.open("active", splits=[3.0], visuals=[item(a, at=.5, secs=1.5, fill=False), item(b, id="b00000002", at=4, secs=1.5)])
        drag = "((k, x) => { const i = document.querySelector(`[data-cs=${k}]`); i.value = x; i.dispatchEvent(new Event('input', { bubbles: true })); i.dispatchEvent(new Event('change', { bubbles: true })); })"
        now = lambda: self.b.js("[activeKey(), [...document.querySelectorAll('#tlInner .clip.cur')].map(clipKey).join(), document.querySelector('[data-co].on').textContent]")
        self.b.js("$('#coOpen').click(); 1")
        time.sleep(.3)
        self.assertEqual(now(), [None, "", "🎬 Whole video"])
        self.tap("#trB .clip", 0)
        self.assertEqual(now(), ["b0", "b0", "🖼 photo one"])
        self.assertEqual(self.b.js("['#coBar', '#rnBar'].map(x => $(x).classList.contains('on'))"), [True, False])
        self.b.js(f"{drag}('s', -100); 1")
        self.b.js(f"{drag}('b', 20); 1")
        self.assertEqual(self.b.js("[edit.visuals[0].color, edit.visuals[1].color || null, edit.color, edit.clipColors]"), [{"b": 20, "c": 0, "s": -100, "w": 0}, None, {}, []])
        self.assertEqual(now(), ["b0", "b0", "🖼 photo one"])                       # still marked after the change
        self.tap("#trB .clip", 1)
        self.assertEqual(self.b.js("[...document.querySelectorAll('[data-cs]')].map(i => +i.value)"), [0, 0, 0, 0])
        self.b.js(f"{drag}('w', 90); 1")
        self.tap("#trV .clip.v", 1)
        self.assertEqual(now()[:2], ["v1", "v1"])
        self.assertIn("change", now()[2])
        self.b.js("seekOut(.2); 1")                                              # the playhead elsewhere: a slider brings it to the clip
        time.sleep(.4)
        self.b.js(f"{drag}('s', -100); 1")
        time.sleep(.5)
        self.assertGreater(self.b.js("headT"), 2.9)
        self.assertEqual(self.b.js("[edit.color, edit.clipColors.map(r => r.from)]"), [{}, [3]])
        self.same("active", (1, 2.5, 3.5, 5), 6)
        self.at(1)
        p = self.stage()
        self.assertLess(np.ptp(rgb(p, .4, .5)), 6)                               # the photo is black and white, the video around it isn't
        self.assertGreater(np.ptp(rgb(p, .1, .15)), 60)
        # an effect on top draws it with its color too
        import live_fx
        words, edit = cut.load("active")
        segs = cut.build_segments(words, {**edit, "effects": [{"fx": "vhs", "word": 0, "until": 3}]})
        plan = live_fx.plan(words, {**edit, "effects": [{"fx": "vhs", "word": 0, "until": 3}]}, segs, renders.items(edit, segs, 30, (540, 960)))
        c = next(c for c in plan if c["over"] and c["over"][0]["at"] == 0 or c["over"])
        o = c["over"][0]
        q = np.asarray(list(live_fx.base_frames(c))[o["at"] + 2])
        self.assertLess(np.ptp(rgb(q, .4, .5, 4)), 6)
        # Whole video lets go of it; Delete removes what's marked; Escape unselects
        self.b.js("document.querySelector('[data-co=all]').click(); 1")
        time.sleep(.2)
        self.assertEqual(now(), [None, "", "🎬 Whole video"])
        self.tap("#trB .clip", 0)
        self.b.js("$('#coReset').click(); 1")
        self.assertIsNone(self.b.js("edit.visuals[0].color || null"))
        self.b.js("document.activeElement.blur(); document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Delete', bubbles: true })); 1")
        self.assertEqual(self.b.js("edit.visuals.map(v => v.id)"), ["b00000002"])
        self.tap("#trV .clip.v", 0)
        self.b.js("document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); 1")
        self.assertEqual(now()[:2], [None, ""])

    def test_nothing_stays_from_the_video_before(self):
        self.open("first", visuals=[item(bring(photo()), at=0, secs=6)])
        self.at(0)
        self.assertEqual(self.b.js("visCan.style.display"), "block")
        self.open("second")
        time.sleep(.3)
        self.assertEqual(self.b.js("visCan.style.display"), "none")

    def test_row_names_line_up(self):
        m = bring(photo())
        for n in range(3):
            self.open("rows", visuals=[item(m, id=f"b0000000{k}") for k in range(n)])
            off = self.b.js("(() => { const y = e => e.getBoundingClientRect().top, names = [...document.querySelectorAll('#nmB > div, #tlNames > div:not(.rh):not(#nmB)')], rows = [...document.querySelectorAll('#tlInner .track')]; return [names.length, rows.length, Math.max(...names.map((x, i) => Math.abs(y(x) - y(rows[i]))))]; })()")
            self.assertEqual(off[:2], [5 + n, 5 + n])
            self.assertLess(off[2], 4, n)

    def test_switching_right_after_a_change_keeps_it(self):
        project("other", hideCaps=[2])
        for n in range(4):
            self.open("quick")
            self.b.js(f"edit.color = {{ b: {10 + n}, c: 0, s: 0, w: 0 }}; changed(); " + ("save(); " if n % 2 else "") + f"edit.hideCaps = [{n % 3 + 1}]; changed(); await loadProject('other', true); const e = JSON.stringify(segs); 1")
            _, saved = cut.load("quick")
            self.assertEqual((saved["color"]["b"], saved["hideCaps"]), (10 + n, [n % 3 + 1]))
            self.b.js("said.length = 0; edit.hideCaps = [3]; changed(); await saveNow(); 1")        # and the next one takes changes at once
            self.assertEqual((cut.load("other")[1]["hideCaps"], self.b.js("[edit.hideCaps, said.length]")), ([3], [[3], 0]))

    def test_effects_on_top(self):
        """A live effect draws the footage itself: colors and overlays have to be in it."""
        self.open("fx")
        self.at(.2)
        self.add(photo())
        self.b.js("$('#rnCorner').click(); edit.color = { b: 0, c: 0, s: -100, w: 0 }; edit.effects = [{ fx: 'vhs', word: 0, until: 3 }]; changed(); await save(); 1")
        self.assertFalse(self.b.js("edit.effects.length === 0"))
        words, edit = cut.load("fx")
        import live_fx
        segs = cut.build_segments(words, edit)
        plan = live_fx.plan(words, edit, segs, renders.items(edit, segs, 30, (540, 960)))
        self.assertTrue(plan and plan[0]["over"][0]["media"], plan[:1])
        frames = list(live_fx.base_frames(plan[0]))
        p = np.asarray(frames[len(frames) // 2])
        red = rgb(p, *[(lambda r: (r[0] + r[2] * .25, r[1] + r[3] * .5))(self.b.js("rnRect(edit.visuals[0])"))][0], r=3)
        self.assertGreater(red[0], red[2] + 100)
        self.assertLess(float(np.abs(p[p.shape[0] // 2:].astype(int) - p[p.shape[0] // 2:].astype(int).mean(2, keepdims=True)).mean()), 3)

    def test_bad_files_say_so(self):
        self.open("bad")
        FILES.mkdir(exist_ok=True)
        self.b.js("said.length = 0; await addMedia(new File(['nope'], 'x.heic', { type: '' })); await addMedia(new File(['nope'], 'x.mp4', { type: 'video/mp4' })); 1")
        self.assertEqual(self.b.js("[said.some(x => /HEIC/.test(x)), said.some(x => /isn't a photo or video/.test(x)), (edit.visuals || []).length, $('#addMedia').disabled]"), [True, True, 0, False])


class Tidy(unittest.TestCase):
    def test_deleting_a_video_keeps_what_others_use(self):
        sys.path.insert(0, str(fixture.APP / "editor"))
        import server as s
        a, b = bring(photo()), bring(made("only one.png", "-f", "lavfi", "-i", "color=c=green:s=50x40", "-frames:v", "1"))
        project("one", visuals=[item(a), item(b, id="b00000002")])
        project("two", visuals=[item(a)])
        s.remove_project("one", "delete")
        self.assertTrue(media.load(a["id"]))
        self.assertIsNone(media.load(b["id"]))
        self.assertTrue(photo().exists())
        s.remove_project("two", "archive")
        self.assertTrue(media.load(a["id"]))


if __name__ == "__main__":
    unittest.main()
