"""Element effects: six full-frame "command" looks, each a designed set of elements around the person. Original work.

  coin_rain      the room goes dark gold; coins tumble past in three depths, the big ones in front of the speaker's edges
  chat_bubbles   a messenger thread above the speaker's face: header, bubbles, typing dots, seen avatar
  gold_type      a heavy gold 3D word drops in letter by letter with a shake, shine sweep and sparkles
  idea_bulb      a light bulb switches on above the speaker, rays burst out, the room warms up
  heart_burst    hearts float up behind and in front of the speaker on a wine-pink wash
  scribble_notes marker notes: highlighter swipe, handwritten headline, circle, arrow, stars, a hand-drawn heart

Each replaces the background (a dimmed, blurred, tinted copy of the shot) and keeps the speaker's cut-out in front, so the elements
sit around the speaker and never on the speaker's face. They live here so any video can use them.

Contract (same as signature.py): fn(img, progress, amount, frame, seed, props=None) -> img (BGR uint8, source never modified,
deterministic, no state carried between frames). `props` is the storyboard effect entry's "props"; the pipeline adds `seconds`
(the effect's length) and `fps`. Every option has a default.
Common props: label ("/coin-rain" style chip at the foot; "" or missing = none).
  gold_type      word ("VIRAL")
  scribble_notes lines (["this is", "INSANE"])
  chat_bubbles   name (contact in the header, "Maya"), messages ([{"text": "...", "mine": true|false}, ...] up to four)
Frames of any size work: the look is drawn at 1080x1920 and scaled to the frame.
The person is found with lighting.py's person segmenter. Fonts are in element-fx/fonts (Anton, Inter, Space Mono and
Permanent Marker, all OFL). Needs Pillow (pipeline/requirements-effects.txt).
"""
import json, math, random
from functools import lru_cache
from pathlib import Path
import cv2
import numpy as np
try: from PIL import Image, ImageDraw, ImageFont
except ModuleNotFoundError: Image = ImageDraw = ImageFont = None      # an effects environment from before Pillow was a requirement: every other effect still works, and these say what to run
import lighting as _L

HERE = Path(__file__).resolve().parent / 'element-fx'
FONTS = HERE / 'fonts'
ANTON, SANS, MONO, INK = (str(FONTS / n) for n in ('Anton-Regular.ttf', 'Inter-Bold.ttf', 'SpaceMono-Bold.ttf', 'PermanentMarker-Regular.ttf'))
W, H = 1080, 1920
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)


# ---------------------------------------------------------------- helpers (BGR float, 0..255)
def hx(h):
    h = h.lstrip('#'); return np.array([int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16)], np.float32)
def over(b, rgb, a): return b * (1 - a) + rgb * a
def blur(x, s):
    y = cv2.GaussianBlur(x, (0, 0), s); return y[..., None] if y.ndim == 2 else y
def clamp(x, a=0., b=1.): return max(a, min(b, x))
def sp01(t, a, d): return clamp((t - a) / d)
def back(x, k=1.9): x = clamp(x); return 1 + (k + 1) * (x - 1) ** 3 + k * (x - 1) ** 2
def outc(x): x = clamp(x); return 1 - (1 - x) ** 3
@lru_cache(maxsize=64)
def font(p, s): return ImageFont.truetype(p, max(4, int(s)))
def fit(p, txt, size, maxw):
    """The font at `size`, shrunk so `txt` is at most `maxw` wide."""
    d = ImageDraw.Draw(Image.new('L', (4, 4))); w = d.textlength(txt, font=font(p, size))
    return font(p, size * min(1, maxw / max(w, 1)))
def layer(draw_fn):
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0)); draw_fn(ImageDraw.Draw(im), im)
    a = np.asarray(im).astype(np.float32); return a[..., :3][..., ::-1].copy(), a[..., 3:] / 255
def ctext(d, txt, y, fnt, fill, x=None, stroke=0, sfill=None):
    w = d.textlength(txt, font=fnt); d.text(((W - w) / 2 if x is None else x, y), txt, font=fnt, fill=fill, stroke_width=stroke, stroke_fill=sfill); return w
def sparkle(d, cx, cy, r, fill=(255, 255, 255, 255)):
    if r < 2: return
    pts = []
    for i in range(8):
        a = i * math.pi / 4 - math.pi / 2; rr = r if i % 2 == 0 else r * .22; pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, fill=fill)
def twinkle(t, ph, hz=2.2): return .55 + .45 * math.sin(t * hz * 2 * math.pi + ph)
def rimlight(M2, col, width=7, k=1.0):
    mk = (M2 > .5).astype(np.uint8)
    inner = mk - cv2.erode(mk, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (width * 2 + 1, width * 2 + 1)))
    return blur(inner.astype(np.float32), 3.5) * hx(col) * k
def vign(strength=.5, cy=900): return 1 - strength * np.clip(np.sqrt((xx - W / 2) ** 2 + (yy - cy) ** 2) / 1300, 0, 1)[..., None]
def shadow_of(a, dx=10, dy=16, s=14, k=.4):
    a = a[..., 0] if a.ndim == 3 else a
    return np.roll(np.roll(blur(a, s)[..., 0], dy, 0), dx, 1)[..., None] * k
def paste_tile(canvas_bgr, canvas_a, tile_rgba, cx, cy):
    """alpha-composite an RGBA PIL tile centred at (cx, cy) into float canvases."""
    a = np.asarray(tile_rgba).astype(np.float32); h, w = a.shape[:2]
    x0, y0 = int(cx - w / 2), int(cy - h / 2)
    ys, xs = max(y0, 0), max(x0, 0); ye, xe = min(y0 + h, H), min(x0 + w, W)
    if ye <= ys or xe <= xs: return
    t = a[ys - y0:ye - y0, xs - x0:xe - x0]; ta = t[..., 3:] / 255; tc = t[..., :3][..., ::-1]
    cur_a = canvas_a[ys:ye, xs:xe]; out_a = ta + cur_a * (1 - ta)
    canvas_bgr[ys:ye, xs:xe] = (tc * ta + canvas_bgr[ys:ye, xs:xe] * cur_a * (1 - ta)) / np.maximum(out_a, 1e-4)
    canvas_a[ys:ye, xs:xe] = out_a
def scaled(tile, s, rot=0):
    if abs(s - 1) > .005: tile = tile.resize((max(2, int(tile.width * s)), max(2, int(tile.height * s))), Image.BICUBIC)
    if abs(rot) > .05: tile = tile.rotate(rot, expand=True, resample=Image.BICUBIC)
    return tile
def chip(out, label, y, fill):
    if not label: return out
    c, a = layer(lambda d, im: ctext(d, label, y, font(MONO, 40), fill)); return over(out, c, a)


# ================================================================ coin_rain
class CoinRain:
    def __init__(self, label=''):
        self.label = label; rr = random.Random(11)
        def mk(n, rmin, rmax, vmin, vmax):
            return [dict(x=rr.randrange(-40, W + 40), y0=rr.uniform(-700, H), r=rr.randint(rmin, rmax), v=rr.uniform(vmin, vmax), ph=rr.uniform(0, 6.28), w=rr.uniform(2.5, 6), rot=rr.uniform(-35, 35)) for _ in range(n)]
        self.far = mk(34, 16, 34, 420, 560); self.mid = mk(22, 40, 74, 700, 880)
        self.near = [c for c in mk(30, 120, 190, 1050, 1300) if (c['x'] < 170 or c['x'] > 910)][:9]
        self.cache = {}
        self.sp = [(rr.randrange(60, W - 60), rr.randrange(150, 1600), rr.choice([8, 12, 18, 26]), rr.uniform(0, 6.28)) for _ in range(26)]

    def coin_tile(self, r, sq):
        key = (r, int(sq * 20))
        if key in self.cache: return self.cache[key]
        tile = Image.new('RGBA', (int(r * 2.6), int(r * 2.6)), (0, 0, 0, 0)); td = ImageDraw.Draw(tile)
        c0 = r * 1.3; ry = max(3, r * sq); th = max(4, r * .16)
        td.ellipse((c0 - r, c0 - ry + th, c0 + r, c0 + ry + th), fill=(150, 88, 12, 255))
        td.ellipse((c0 - r, c0 - ry, c0 + r, c0 + ry), fill=(255, 205, 60, 255))
        td.ellipse((c0 - r * .84, c0 - ry * .84, c0 + r * .84, c0 + ry * .84), fill=(240, 170, 28, 255), outline=(255, 232, 140, 255), width=max(2, int(r * .05)))
        if sq > .5:
            fn = font(ANTON, r * 1.2 * sq + 4); w = td.textlength('$', font=fn); td.text((c0 - w / 2, c0 - r * .72 * sq - 4), '$', font=fn, fill=(255, 241, 170, 255))
        self.cache[key] = tile; return tile

    def draw(self, lst, t, blur_s=0, trail=0):
        bgr = np.zeros((H, W, 3), np.float32); a = np.zeros((H, W, 1), np.float32)
        for c in lst:
            y = ((c['y0'] + c['v'] * t + 300) % (H + 600)) - 300
            sq = abs(math.cos(c['ph'] + c['w'] * t)) * .85 + .15
            paste_tile(bgr, a, self.coin_tile(c['r'], sq).rotate(c['rot'] + 25 * t, expand=True, resample=Image.BICUBIC), c['x'], y)
        if blur_s: bgr, a = blur(bgr, blur_s), blur(a, blur_s)
        if trail:
            k = np.zeros((trail * 2 + 1, 1), np.float32); k[:trail + 1] = 1; k /= k.sum()
            bgr = cv2.filter2D(bgr, -1, k); a = cv2.filter2D(a[..., 0], -1, k)[..., None]
        return bgr, a

    def __call__(self, f, m, M2, t, dur):
        bg = cv2.GaussianBlur(f, (0, 0), 9) * .38 + hx('#120c05') * .62
        bg = bg + np.clip(1 - np.sqrt((xx - W / 2) ** 2 + (yy - 700) ** 2) / 900, 0, 1)[..., None] ** 1.7 * hx('#7a4a10') * .55
        out = bg; ent = outc(sp01(t, 0, .25))
        c, a = self.draw(self.far, t, 2.2); out = over(out, c, a * ent); out = out + blur(a[..., 0], 20) * hx('#ffb52e') * .4 * ent
        c, a = self.draw(self.mid, t, .6); out = over(out, c, a * ent)
        out = over(out, f * .97, m)
        c, a = self.draw(self.near, t, 9, 18)
        protect = np.clip(1 - np.exp(-(((xx - 540) / 330) ** 2 + ((yy - 900) / 560) ** 2) ** 2), 0, 1)[..., None]
        out = over(out, c, a * protect * ent)
        def gl(d, im_):
            for (x, y, r, ph) in self.sp:
                if not (200 < x < 880 and 520 < y < 1400): sparkle(d, x, y, r * twinkle(t, ph), (255, 244, 200, 255))
        c, a = layer(gl); out = over(out, c, a)
        return chip(out, self.label, 1700, (255, 226, 160, 255))


# ================================================================ chat_bubbles
class ChatBubbles:
    """A messenger thread in dark mode: a header row (back, avatar with an online dot, name, "Active now", call and video),
    grey incoming bubbles beside the contact's small avatar, outgoing bubbles in a blue-to-violet gradient, a typing
    indicator before the third message and a tiny "seen" avatar under the last one sent. The whole thread sits above the speaker
    face, between the same two side margins, inside the short-video safe area (x 75..945, from y 220)."""
    ACCENT, GRAY = (10, 124, 255, 255), (52, 53, 58, 255)
    SENT = ((150, 60, 250), (10, 124, 255))   # outgoing gradient, left to right
    DEFAULT = [{'text': 'wait... you can do THAT?', 'mine': False}, {'text': 'yep. one command.', 'mine': True},
               {'text': 'ok show me', 'mine': False}, {'text': 'watch this', 'mine': True}]
    LEFT, RIGHT = 75, 945             # outer edges of the thread
    INDENT = 68                       # incoming bubbles start after the small avatar
    HEAD, TOP, GAP = 226, 340, 12     # header top, first bubble top, space between bubbles
    SIZE, PADX, PADY, LINE, MAXW = 38, 34, 18, 48, 640
    PAD, SS = 40, 3                   # transparent margin around a tile; supersampling for smooth edges

    @staticmethod
    def face(size, weight):
        f = ImageFont.truetype(str(FONTS / 'Inter-Variable.ttf'), max(4, int(size))); f.set_variation_by_name(weight); return f

    def wrap(self, text):
        """(font size, lines, widest): up to two lines at the chat's size, smaller only when that is not enough."""
        probe = ImageDraw.Draw(Image.new('L', (4, 4))); size = self.SIZE
        while True:
            f = self.face(size, 'Regular'); lines = ['']
            for word in str(text).split():
                trial = f'{lines[-1]} {word}'.strip()
                if not lines[-1] or probe.textlength(trial, font=f) <= self.MAXW - 2 * self.PADX: lines[-1] = trial
                else: lines.append(word)
            widest = max(probe.textlength(s, font=f) for s in lines)
            if (len(lines) <= 2 and widest <= self.MAXW - 2 * self.PADX) or size <= 20: return size, lines[:2], widest
            size -= 2

    def bubble(self, w, h, mine):
        k, p = self.SS, self.PAD
        size = ((w + 2 * p) * k, (h + 2 * p) * k)
        mask = Image.new('L', size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((p * k, p * k, (p + w) * k, (p + h) * k), radius=min(42, h // 2) * k, fill=255)
        if mine:
            u = np.clip((np.arange(size[0]) / k - p) / max(w, 1), 0, 1)[:, None]
            row = np.array(self.SENT[0]) * (1 - u) + np.array(self.SENT[1]) * u
            fill = Image.fromarray(np.repeat(row[None], size[1], 0).astype(np.uint8), 'RGB').convert('RGBA')
        else: fill = Image.new('RGBA', size, self.GRAY)
        tile = Image.new('RGBA', size, (0, 0, 0, 0)); tile.paste(fill, (0, 0), mask)
        return tile

    def finish(self, tile): return tile.resize((tile.width // self.SS, tile.height // self.SS), Image.LANCZOS)

    def message(self, text, mine):
        size, lines, widest = self.wrap(text)
        w = int(max(110, widest + 2 * self.PADX)); h = int(2 * self.PADY + self.LINE * len(lines))
        tile = self.bubble(w, h, mine); d = ImageDraw.Draw(tile); k = self.SS
        f = self.face(size * k, 'Regular')
        for i, s in enumerate(lines):
            d.text(((self.PAD + self.PADX) * k, (self.PAD + self.PADY + self.LINE * (i + .5)) * k), s, font=f, fill=(255, 255, 255, 255), anchor='lm')
        return self.finish(tile), w, h

    def avatar(self, name, r, online=False):
        """A round initial on a warm gradient; `online` adds the green dot."""
        k = 4; n = 2 * r * k
        gy, gx = np.mgrid[0:n, 0:n] / n; u = ((gx + gy) / 2)[..., None]
        rgb = np.array((255, 168, 88)) * (1 - u) + np.array((232, 66, 128)) * u
        mask = Image.new('L', (n, n), 0); ImageDraw.Draw(mask).ellipse((0, 0, n - 1, n - 1), fill=255)
        tile = Image.new('RGBA', (n, n), (0, 0, 0, 0)); tile.paste(Image.fromarray(rgb.astype(np.uint8), 'RGB').convert('RGBA'), (0, 0), mask)
        d = ImageDraw.Draw(tile)
        d.text((n / 2, n / 2), (name.strip()[:1] or '?').upper(), font=self.face(r * k * 1.05, 'SemiBold'), fill=(255, 255, 255, 255), anchor='mm')
        if online:
            s = int(n * .34); d.ellipse((n - s, n - s, n - 1, n - 1), fill=(49, 204, 90, 255), outline=(20, 21, 26, 255), width=3 * k)
        return tile.resize((2 * r, 2 * r), Image.LANCZOS)

    def header(self, name):
        k, hh = 3, 88
        tile = Image.new('RGBA', (W * k, hh * k), (0, 0, 0, 0)); d = ImageDraw.Draw(tile); c = self.ACCENT
        def line(pts, width=6): d.line([(x * k, y * k) for x, y in pts], fill=c, width=width * k, joint='curve')
        line([(self.LEFT + 20, 24), (self.LEFT, 44), (self.LEFT + 20, 64)])                         # back
        x = self.LEFT + 148
        d.text((x * k, 30 * k), name, font=self.face(34 * k, 'SemiBold'), fill=(255, 255, 255, 255), anchor='lm')
        d.text((x * k, 66 * k), 'Active now', font=self.face(24 * k, 'Regular'), fill=(176, 178, 188, 255), anchor='lm')
        px = self.RIGHT - 150                                                                       # phone handset
        line([(px + 6, 27), (px + 4, 40), (px + 12, 51), (px + 23, 61), (px + 36, 62)], 9)
        for ex, ey in ((px + 7, 28), (px + 35, 61)): d.ellipse(((ex - 7) * k, (ey - 7) * k, (ex + 7) * k, (ey + 7) * k), fill=c)
        vx = self.RIGHT - 62                                                                        # video camera
        d.rounded_rectangle((vx * k, 28 * k, (vx + 40) * k, 60 * k), radius=9 * k, fill=c)
        d.polygon([((vx + 43) * k, 44 * k), ((vx + 62) * k, 30 * k), ((vx + 62) * k, 58 * k)], fill=c)
        tile = tile.resize((W, hh), Image.LANCZOS)
        face = self.avatar(name, 36, online=True); tile.alpha_composite(face, (self.LEFT + 54, 8))
        return tile

    def __init__(self, label='', messages=None, name='Maya'):
        self.label = label; name = str(name)
        msgs = [dict(self.DEFAULT[i], **(messages[i] if messages and i < len(messages) else {})) for i in range(4)]
        made = [self.message(m['text'], bool(m['mine'])) + (bool(m['mine']),) for m in msgs]
        tops = [self.TOP]
        for _, _, h, _ in made[:-1]: tops.append(tops[-1] + h + self.GAP)
        # (tile, width, height, mine, top, time it arrives)
        self.items = [(tile, w, h, mine, top, ti) for (tile, w, h, mine), top, ti in zip(made, tops, (.00, .30, .95, 1.35))]
        self.head = self.header(name); self.small = self.avatar(name, 26); self.seen = self.avatar(name, 14)

    def place(self, bgr, a, tile, w, h, mine, top, p):
        """Pop a bubble in from its sender's side; an incoming one brings the contact's avatar."""
        if p <= 0: return
        s = .6 + .4 * back(p, 1.6)
        tl = scaled(tile, s).copy(); tl.putalpha(tl.getchannel('A').point(lambda v: int(v * clamp(p * 2.5))))
        ax = self.RIGHT if mine else self.LEFT + self.INDENT; ay = top + h
        paste_tile(bgr, a, tl, ax + (-w / 2 if mine else w / 2) * s, ay - h / 2 * s)
        if not mine: paste_tile(bgr, a, self.small, self.LEFT + 26, ay - 28)

    def layer_for(self, idxs, t):
        bgr = np.zeros((H, W, 3), np.float32); a = np.zeros((H, W, 1), np.float32)
        for i in idxs:
            tile, w, h, mine, top, ti = self.items[i]; self.place(bgr, a, tile, w, h, mine, top, sp01(t, ti, .26))
        return bgr, a

    def typing(self, bgr, a, t):
        """Three dots where the third message is about to arrive."""
        _, _, h3, mine, top, ti = self.items[2]
        if not .5 <= t < ti: return
        w, h = 136, 84; tile = self.bubble(w, h, mine); d = ImageDraw.Draw(tile); k, p = self.SS, self.PAD
        for j in range(3):
            lit = .5 + .5 * math.sin(t * 10 - j * 1.3)
            tone = (255, 255, 255, int(110 + 140 * lit))
            x = (p + 38 + j * 30) * k; y = (p + h / 2) * k; d.ellipse((x - 10 * k, y - 10 * k, x + 10 * k, y + 10 * k), fill=tone)
        self.place(bgr, a, self.finish(tile), w, h, mine, top + h3 - h, sp01(t, .5, .2))

    def __call__(self, f, m, M2, t, dur):
        bg = cv2.GaussianBlur(f, (0, 0), 8) * .52 + hx('#0b0d14') * .48; out = over(bg * vign(.4), f, m)
        out = out * (1 - .62 * np.clip((920 - yy) / 460, 0, 1)[..., None])     # shade under the thread, gone by the speaker's eyes
        c, a = self.layer_for([0, 1, 2, 3], t); self.typing(c, a, t)
        paste_tile(c, a, self.head, W / 2, self.HEAD + 44)
        _, _, h, mine, top, ti = self.items[3]
        if mine and t >= ti + .3: paste_tile(c, a, self.seen, self.RIGHT - 14, top + h + 24)
        out = out * (1 - shadow_of(a, 0, 8, 12, .35)); out = over(out, c, a)
        return chip(out, self.label, 1790, (255, 255, 255, 255))


# ================================================================ gold_type
class GoldType:
    def __init__(self, label='', word='VIRAL'):
        self.label = label
        txt = str(word).upper()[:9] or 'VIRAL'; fnt = font(ANTON, 420)
        d = ImageDraw.Draw(Image.new('L', (W, H), 0))
        w = d.textlength(txt, font=fnt); s = min(1, W * .94 / w); fnt = font(ANTON, 420 * s)
        widths = [d.textlength(c, font=fnt) for c in txt]; total = sum(widths); x = (W - total) / 2 - 20; y0 = 95
        top, bot = y0 + 20, y0 + 20 + 360 * s
        self.letters = []
        for i, ch in enumerate(txt):
            lm = Image.new('L', (W, H), 0); ImageDraw.Draw(lm).text((x, y0), ch, font=fnt, fill=255)
            face = np.asarray(lm).astype(np.float32) / 255; cx = x + widths[i] / 2; x += widths[i]
            col = np.zeros((H, W, 3), np.float32); ext = np.zeros((H, W), np.float32); n = 46
            for k in range(n, 0, -1):
                dx, dy = k * .9, k * 1.35
                sh = cv2.warpAffine(face, np.float32([[1, 0, dx], [0, 1, dy]]), (W, H))
                kk = k / n; c = hx('#4a2a06') * kk + hx('#b8741a') * (1 - kk)
                col = over(col, c, sh[..., None]); ext = np.maximum(ext, sh)
            gv = np.clip((yy - top) / (bot - top), 0, 1)
            gold = hx('#fff4b0') * (1 - gv[..., None]) ** 1.2 + hx('#e49a1c') * gv[..., None] ** .9
            col = over(col, gold, face[..., None])
            edge = face - cv2.erode(face, np.ones((9, 9), np.uint8)); col = col + edge[..., None] * hx('#fffbe0') * .7
            self.letters.append(dict(col=col, a=np.clip(np.maximum(ext, face), 0, 1), face=face, cx=cx, cy=y0 + 230))
        self.bg = np.ones((H, W, 3), np.float32) * hx('#06141a')
        self.bg = self.bg + np.clip(1 - np.sqrt((xx - W / 2) ** 2 + (yy - 600) ** 2) / 1000, 0, 1)[..., None] ** 1.4 * hx('#12525e') * .9
        self.sp = [(210, 270, 40, 0), (930, 300, 54, 1.3), (640, 215, 30, 2.1), (80, 560, 24, .7), (1000, 560, 36, 3.0)]

    def __call__(self, f, m, M2, t, dur):
        kx = ky = 0.
        for i in range(len(self.letters)):
            dt = t - (.30 + .09 * i)
            if dt > 0: a_ = math.exp(-dt * 11) * 11; kx += math.sin(dt * 90) * a_; ky += math.cos(dt * 75) * a_ * .7
        out = self.bg.copy()
        shine = np.exp(-((xx * .55 + yy - (-200 + (t / dur) * 1900)) / 80) ** 2)[..., None]
        glow_total = np.zeros((H, W), np.float32)
        for i, Lt in enumerate(self.letters):
            p = sp01(t, i * .09, .34)
            if p <= 0: continue
            s = 1 + (1 - back(p, 1.5)) * .9; dy = -(1 - outc(p)) * 760
            M = np.float32([[s, 0, (1 - s) * Lt['cx'] + kx], [0, s, (1 - s) * Lt['cy'] + dy + ky]])
            col = cv2.warpAffine(Lt['col'], M, (W, H)); al = cv2.warpAffine(Lt['a'], M, (W, H)); fc = cv2.warpAffine(Lt['face'], M, (W, H))
            col = np.clip(col + shine * fc[..., None] * 75, 0, 255)
            out = over(out, col, al[..., None]); glow_total = np.maximum(glow_total, fc)
        out = out + blur(glow_total, 28) * hx('#ffb73a') * .35
        def spk(d, im_):
            for (x, y, r, ph) in self.sp:
                e = outc(sp01(t, .55, .3)); sparkle(d, x + kx, y + ky, r * e * twinkle(t, ph), (255, 248, 214, 255))
        c, a = layer(spk); out = over(out, c, a); out = out + blur(a[..., 0], 9) * hx('#ffd078') * .7
        out = over(out, np.clip(np.clip(f * 1.04 + 4, 0, 255) + rimlight(M2, '#ffd36a', 8, .5), 0, 255), m)
        return chip(out, self.label, 1600, (255, 236, 190, 255))


# ================================================================ idea_bulb
class IdeaBulb:
    CX, CY, R = 540, 330, 175
    def __init__(self, label=''):
        self.label = label
        cx, cy, R = self.CX, self.CY, self.R
        tile = Image.new('RGBA', (W, 900), (0, 0, 0, 0)); d = ImageDraw.Draw(tile)
        d.ellipse((cx - R, cy - R, cx + R, cy + R), fill=(255, 247, 214, 255), outline=(255, 255, 255, 255), width=8)
        d.polygon([(cx - 78, cy + R - 40), (cx + 78, cy + R - 40), (cx + 60, cy + R + 70), (cx - 60, cy + R + 70)], fill=(255, 240, 190, 255))
        d.ellipse((cx - 118, cy - 128, cx - 52, cy - 40), fill=(255, 255, 255, 220))
        pts = [(cx - 52, cy + R + 8), (cx - 52, cy + 40), (cx - 26, cy - 14), (cx, cy + 40), (cx + 26, cy - 14), (cx + 52, cy + 40), (cx + 52, cy + R + 8)]
        d.line(pts, fill=(255, 140, 30, 255), width=11, joint='curve')
        for i, y in enumerate((cy + R + 70, cy + R + 108, cy + R + 146)):
            w = 60 - i * 6; d.rounded_rectangle((cx - w, y, cx + w, y + 30), radius=12, fill=(150, 156, 176, 255), outline=(215, 220, 235, 255), width=3)
        d.ellipse((cx - 22, cy + R + 168, cx + 22, cy + R + 200), fill=(70, 74, 92, 255))
        self.tile = tile
        self.sp = [(250, 250, 36, 0), (850, 220, 30, 1.1), (180, 480, 22, 2.2), (930, 520, 28, 3.3), (700, 90, 22, 4.4), (390, 70, 20, 5.5)]
        self.bgbase = np.ones((H, W, 3), np.float32) * hx('#0a0b18')
        self.bgbase = self.bgbase + np.clip(1 - np.sqrt((xx - W / 2) ** 2 + (yy - 330) ** 2) / 900, 0, 1)[..., None] ** 1.6 * hx('#5a4410') * .9

    def __call__(self, f, m, M2, t, dur):
        cx, cy, R = self.CX, self.CY, self.R
        p = sp01(t, .0, .42); s = max(.05, back(p, 2.4)); flick = 1 + .35 * math.sin(t * 38) * math.exp(-t * 3.2)
        glow = np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (R * 1.6 * s) ** 2)).astype(np.float32)
        out = self.bgbase * (.25 + .75 * min(1, p * 1.5)) + blur(glow, 30) * hx('#ffd36a') * .9 * flick * min(1, p * 2)
        def rays(d, im_):
            for i in range(16):
                q = back(sp01(t, .25 + .018 * i, .22), 2.2)
                a_ = i / 16 * 2 * math.pi + .1; r1 = R + 55; r2 = r1 + ((R + (130 if i % 2 else 95)) - r1) * q
                if q <= .02: continue
                d.line((cx + r1 * math.cos(a_), cy + r1 * math.sin(a_), cx + r2 * math.cos(a_), cy + r2 * math.sin(a_)), fill=(255, 224, 120, 255), width=16)
                d.ellipse((cx + r2 * math.cos(a_) - 8, cy + r2 * math.sin(a_) - 8, cx + r2 * math.cos(a_) + 8, cy + r2 * math.sin(a_) + 8), fill=(255, 224, 120, 255))
        c, a = layer(rays); out = out + blur(a[..., 0], 24) * hx('#ffc94a') * 1.1; out = over(out, c, a)
        bgr = np.zeros((H, W, 3), np.float32); al = np.zeros((H, W, 1), np.float32)
        tl = self.tile.resize((max(2, int(self.tile.width * s)), max(2, int(self.tile.height * s))), Image.BICUBIC)   # the bulb centre stays at (cx, cy)
        paste_tile(bgr, al, tl, tl.width / 2 + cx - cx * s, tl.height / 2 + cy - cy * s)
        out = over(out, bgr, al); out = out + blur(al[..., 0], 14) * hx('#ffe39a') * .35 * flick
        def spk(d, im_):
            for (x, y, r, ph) in self.sp:
                sparkle(d, x, y, r * outc(sp01(t, .45 + ph * .03, .25)) * twinkle(t, ph), (255, 246, 214, 255))
        c, a = layer(spk); out = over(out, c, a); out = out + blur(a[..., 0], 8) * hx('#ffd36a') * .7
        out = over(out, np.clip(np.clip(f * .98, 0, 255) + rimlight(M2, '#ffd36a', 8, .6) * min(1, p * 2), 0, 255), m)
        return chip(out, self.label, 1700, (255, 236, 180, 255))


# ================================================================ heart_burst
class HeartBurst:
    HUES = [('#ff7a95', '#ff3b66', '#a1103a'), ('#ff9ab0', '#ff5c8a', '#b01a52'), ('#ff6a6a', '#ee2e3e', '#8f0f22')]
    def heart_tile(self, s, hue):
        n = int(s * 1.5); pts = []
        for t in np.linspace(0, 2 * math.pi, 220):
            x = 16 * math.sin(t) ** 3; y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)); pts.append((n / 2 + x * s / 38, n / 2 + y * s / 38 + s * .05))
        mk = np.zeros((n, n), np.float32); cv2.fillPoly(mk, [np.array(pts, np.int32)], 1.0, cv2.LINE_AA)
        y2, x2 = np.mgrid[0:n, 0:n].astype(np.float32)
        r = np.clip(np.sqrt((x2 - n * .38) ** 2 + (y2 - n * .34) ** 2) / (n * .72), 0, 1)[..., None]
        base = hx(hue[2])[None, None, :] * r ** 1.2 + hx(hue[0])[None, None, :] * (1 - r ** 1.2)
        d = cv2.distanceTransform((mk > .5).astype(np.uint8), cv2.DIST_L2, 5); e = np.clip(d / (s * .09), 0, 1)[..., None]
        base = base * (.62 + .38 * e)
        hl = np.exp(-(((x2 - n * .32) / (n * .11)) ** 2 + ((y2 - n * .27) / (n * .075)) ** 2)).astype(np.float32)
        base = np.clip(base + hl[..., None] * 235, 0, 255)
        hl2 = np.exp(-(((x2 - n * .62) / (n * .05)) ** 2 + ((y2 - n * .24) / (n * .035)) ** 2)).astype(np.float32)
        base = np.clip(base + hl2[..., None] * 160, 0, 255)
        return Image.fromarray(np.dstack([base[..., ::-1], mk * 255]).astype(np.uint8), 'RGBA')

    def __init__(self, label=''):
        self.label = label; rr = random.Random(3)
        behind = [(160, 330, 130, 1), (880, 270, 170, 0), (560, 180, 90, 2), (60, 700, 110, 0), (1010, 640, 100, 1), (330, 120, 70, 0)]
        front = [(900, 1500, 230, 0), (610, 1640, 110, 1), (960, 1180, 80, 2), (160, 1330, 150, 1), (520, 1640, 100, 0), (90, 1560, 90, 2)]
        self.hearts = []
        for k, (x, y, s, h) in enumerate(behind): self.hearts.append(dict(x=x, y=y, s=s, h=h, fr=False, ti=.05 + .07 * k, ph=rr.uniform(0, 6.28), rot=rr.uniform(-20, 20)))
        for k, (x, y, s, h) in enumerate(front): self.hearts.append(dict(x=x, y=y, s=s, h=h, fr=True, ti=.12 + .08 * k, ph=rr.uniform(0, 6.28), rot=rr.uniform(-18, 18)))
        for hh in self.hearts: hh['tile'] = self.heart_tile(hh['s'], self.HUES[hh['h']])
        self.sp = [(300, 520, 26, 0), (790, 520, 22, 1.2), (1010, 1010, 30, 2.4), (60, 1010, 24, 3.6), (560, 1560, 24, 4.8)]

    def place(self, o, t, front):
        for hh in self.hearts:
            if hh['fr'] != front: continue
            p = sp01(t, hh['ti'], .35)
            if p <= 0: continue
            s = back(p, 2.3); rise = (1 - outc(p)) * 260 + math.sin(t * 3 + hh['ph']) * 9
            x = hh['x'] + math.sin(t * 2.2 + hh['ph']) * 16; y = hh['y'] - (t * 38) + rise
            tl = scaled(hh['tile'], s, hh['rot'] + math.sin(t * 2.6 + hh['ph']) * 8)
            bgr = np.zeros((H, W, 3), np.float32); al = np.zeros((H, W, 1), np.float32)
            paste_tile(bgr, al, tl, x, y)
            o = o * (1 - np.roll(np.roll(blur(al[..., 0], 12)[..., 0], 14, 0), 8, 1)[..., None] * .4)
            o = o + blur(al[..., 0], 30) * hx('#ff4f7a') * .25
            o = over(o, bgr, al)
        return o

    def __call__(self, f, m, M2, t, dur):
        bg = cv2.GaussianBlur(f, (0, 0), 9) * .42 + hx('#1a0714') * .55
        bg = bg + np.clip(1 - np.sqrt((xx - 800) ** 2 + (yy - 1500) ** 2) / 1100, 0, 1)[..., None] ** 1.5 * hx('#a01d52') * .55
        out = bg * vign(.45)
        out = self.place(out, t, False); out = over(out, f, m); out = self.place(out, t, True)
        def spk(d, im_):
            for (x, y, r, ph) in self.sp: sparkle(d, x, y, r * outc(sp01(t, .5, .3)) * twinkle(t, ph), (255, 232, 238, 255))
        c, a = layer(spk); out = over(out, c, a)
        return chip(out, self.label, 1780, (255, 220, 230, 255))


# ================================================================ scribble_notes
class ScribbleNotes:
    def __init__(self, label='', lines=None):
        self.label = label
        ls = list(lines or []); self.l1 = str(ls[0]) if len(ls) > 0 else 'this is'; self.l2 = str(ls[1]) if len(ls) > 1 else 'INSANE'
        rr = random.Random(21)
        def wobble(pts, amp=3.5, n=8):
            res = []
            for i in range(len(pts) - 1):
                (x0, y0), (x1, y1) = pts[i], pts[i + 1]
                for k in range(n): tt = k / n; res.append((x0 + (x1 - x0) * tt + rr.uniform(-amp, amp), y0 + (y1 - y0) * tt + rr.uniform(-amp, amp)))
            res.append(pts[-1]); return res
        def bez(p0, p1, p2, p3, n=40):
            return [((1 - t) ** 3 * p0[0] + 3 * (1 - t) ** 2 * t * p1[0] + 3 * (1 - t) * t * t * p2[0] + t ** 3 * p3[0], (1 - t) ** 3 * p0[1] + 3 * (1 - t) ** 2 * t * p1[1] + 3 * (1 - t) * t * t * p2[1] + t ** 3 * p3[1]) for t in (i / n for i in range(n + 1))]
        self.hl = wobble([(110, 440), (980, 410), (990, 540), (120, 575)], 5, 14)
        self.circle = [(540 + (520 + i * .35) * math.cos(-2.4 + i / 100 * 2 * math.pi * 1.06) + rr.uniform(-3, 3), 485 + (120 + i * .15) * math.sin(-2.4 + i / 100 * 2 * math.pi * 1.06) + rr.uniform(-3, 3)) for i in range(118)]
        self.squig = [(300 + i * 18, 330 + math.sin(i * 1.2) * 9) for i in range(25)]
        self.arrow = wobble(bez((880, 650), (1010, 760), (980, 900), (860, 990)), 2, 1)
        def star(cx, cy, r):
            pts = []
            for i in range(10):
                a_ = i * math.pi / 5 - math.pi / 2; r_ = r if i % 2 == 0 else r * .42; pts.append((cx + r_ * math.cos(a_), cy + r_ * math.sin(a_)))
            return pts + [pts[0]]
        self.stars = [star(140, 700, 46), star(960, 330, 38)]
        self.bang = [wobble([(120, 600), (126, 670)], 2, 6), wobble([(158, 600), (164, 652)], 2, 6)]
        hp = []
        for t_ in np.linspace(0, 2 * math.pi, 90):
            x = 16 * math.sin(t_) ** 3; y = -(13 * math.cos(t_) - 5 * math.cos(2 * t_) - 2 * math.cos(3 * t_) - math.cos(4 * t_)); hp.append((880 + x * 6 + rr.uniform(-2, 2), 1420 + y * 6 + rr.uniform(-2, 2)))
        self.heart = hp + [hp[0]]

    @staticmethod
    def part(pts, q): n = max(2, int(len(pts) * clamp(q))); return pts[:n]

    def __call__(self, f, m, M2, t, dur):
        bg = cv2.GaussianBlur(f, (0, 0), 4) * .66 + hx('#0c0c14') * .3; out = bg * vign(.42)
        q = outc(sp01(t, 0, .28)); wipe = (xx < 110 + q * 900)[..., None].astype(np.float32)
        def hl(d, im_): d.polygon(self.hl, fill=(255, 226, 52, 230))
        c, a = layer(hl); out = over(out, c, a * wipe)
        def typ(d, im_):
            p1 = sp01(t, .08, .22); p2 = back(sp01(t, .26, .22), 2.0)
            if p1 > 0:
                tl = Image.new('RGBA', (W, 260), (0, 0, 0, 0)); td = ImageDraw.Draw(tl)
                ctext(td, self.l1, 20, fit(INK, self.l1, 130, 760), (255, 255, 255, 255), stroke=7, sfill=(20, 20, 28, 255))
                tl.putalpha(tl.getchannel('A').point(lambda v: int(v * clamp(p1 * 2)))); im_.alpha_composite(tl, (0, 170 + int((1 - outc(p1)) * -30)))
            if p2 > 0:
                s_ = .6 + .4 * p2; tl = Image.new('RGBA', (W, 340), (0, 0, 0, 0)); td = ImageDraw.Draw(tl)
                ctext(td, self.l2, 20, fit(INK, self.l2, 190, 800), (20, 20, 28, 255))
                tl = scaled(tl, s_); im_.alpha_composite(tl, (int((W - tl.width) / 2), int(370 - (tl.height - 340) / 2)))
        c, a = layer(typ); out = out * (1 - shadow_of(a, 4, 6, 6, .5)); out = over(out, c, a)
        def pen(d, im_):
            red, yel, wh = (255, 58, 76, 255), (255, 226, 52, 255), (255, 255, 255, 255)
            q1 = sp01(t, .42, .42)
            if q1 > 0: d.line(self.part(self.circle, q1), fill=red, width=11, joint='curve')
            q2 = sp01(t, .32, .22)
            if q2 > 0: d.line(self.part(self.squig, q2), fill=wh, width=8, joint='curve')
            q3 = sp01(t, .85, .3)
            if q3 > 0:
                d.line(self.part(self.arrow, q3), fill=yel, width=13, joint='curve')
                if q3 >= .98: d.polygon([(860, 990), (938, 975), (884, 925)], fill=yel)
            for k, sr in enumerate(self.stars):
                q = sp01(t, 1.0 + .12 * k, .22)
                if q > 0: d.line(self.part(sr, q), fill=yel, width=9, joint='curve')
            for k, bg_ in enumerate(self.bang):
                q = sp01(t, 1.1 + .08 * k, .15)
                if q > 0: d.line(self.part(bg_, q), fill=red, width=11)
            if sp01(t, 1.25, .1) > 0: d.ellipse((111, 683, 127, 699), fill=red)
        c, a = layer(pen); out = out * (1 - shadow_of(a, 3, 5, 5, .45)); out = over(out, c, a)
        out = over(out, f, m)
        def front(d, im_):
            q = sp01(t, 1.2, .45)
            if q > 0: d.line(self.part(self.heart, q), fill=(255, 58, 76, 255), width=11, joint='curve')
        c, a = layer(front); out = out * (1 - shadow_of(a, 3, 5, 5, .45)); out = over(out, c, a)
        return chip(out, self.label, 1760, (255, 255, 255, 255))


# ---------------------------------------------------------------- the effects (signature.py contract)
@lru_cache(maxsize=8)
def _build(cls_name, key):
    return {'coin_rain': CoinRain, 'chat_bubbles': ChatBubbles, 'gold_type': GoldType, 'idea_bulb': IdeaBulb, 'heart_burst': HeartBurst, 'scribble_notes': ScribbleNotes}[cls_name](**json.loads(key))

_OPTS = {'coin_rain': (), 'chat_bubbles': ('messages', 'name'), 'gold_type': ('word',), 'idea_bulb': (), 'heart_burst': (), 'scribble_notes': ('lines',)}

def _make(name):
    def fx(img, progress, amount, frame, seed, props=None):
        if Image is None: raise SystemExit(f'The {name} effect draws with Pillow, which the effects environment on this computer does not have yet. Run: npm run setup')
        o = dict(props or {})
        dur = max(.05, float(o.get('seconds', 1.7))); t = progress * dur
        kw = {'label': str(o.get('label', ''))}
        for k in _OPTS[name]:
            if k in o: kw[k] = o[k]
        eff = _build(name, json.dumps(kw, sort_keys=True))
        h0, w0 = img.shape[:2]
        src = img if (w0, h0) == (W, H) else cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA if w0 > W else cv2.INTER_CUBIC)
        M2 = _L.person_mask(img, frame)
        if M2.shape[:2] != (H, W): M2 = cv2.resize(M2, (W, H), interpolation=cv2.INTER_LINEAR)
        M2 = np.ascontiguousarray(M2, dtype=np.float32)
        res = np.clip(eff(src.astype(np.float32), M2[..., None], M2, t, dur), 0, 255)
        if (w0, h0) != (W, H): res = cv2.resize(res, (w0, h0), interpolation=cv2.INTER_AREA if w0 < W else cv2.INTER_CUBIC)
        out = np.rint(img.astype(np.float32) + (res - img.astype(np.float32)) * amount)
        return np.clip(out, 0, 255).astype(np.uint8)
    fx.__name__ = name; fx.takes_props = True
    return fx

ELEMENT = {n: _make(n) for n in _OPTS}
