"""Overlay effects, available in every theme. Original OpenCV/numpy work.

  handheld_drift     slow organic wobble and breathing, like a phone held in the hand (not a hit like camera_shake)
  bokeh_drift        soft out-of-focus light discs drift slowly over the picture
  anamorphic_streak  a horizontal lens streak grows out of the highlights and sweeps across the frame
  rolling_jello      rolling-shutter wobble: rows lag each other after a hit and settle
  camcorder_hud      viewfinder: corner brackets, blinking REC, running timecode, battery, focus cross

Contract (same as signature.py): fn(img, progress, amount, frame, seed, props=None) -> img, BGR uint8, source never
modified, deterministic, no state between frames. Time is `progress * props['seconds']` (the effect's own clock),
never the absolute frame, so the same effect looks the same wherever it is placed. Every option has a default.
HUD items stay inside the app safe zone (top 250, bottom 1450, sides 70, battery left of x 945).
Registered in effects_engine.py as group "Overlay" in each theme's catalog.
"""
import math
import cv2
import numpy as np


def _p(props, key, default): return (props or {}).get(key, default)
def _secs(props): return float(_p(props, 'seconds', 2.0))
def _clock(p, props): return p * _secs(props)
def _mix(img, fx, a):
    if a >= .999: return fx
    return np.clip(img.astype(np.float32) + (fx.astype(np.float32) - img) * a, 0, 255).astype(np.uint8)


def _noise1(t, seed, k):
    """Smooth 1-D value in -1..1: a sum of three sines with seeded phases (no state, no randomness at draw time)."""
    r = np.random.default_rng([int(seed), int(k)])
    f = r.uniform(.35, 1.1, 3); ph = r.uniform(0, 2 * math.pi, 3)
    return float(sum(math.sin(2 * math.pi * f[i] * t * (1 + i * .9) + ph[i]) / (1 + i * .8) for i in range(3)) / 1.9)


# ---------------------------------------------------------------- handheld_drift
def handheld_drift(img, p, a, frame, seed, props=None):
    """Hand-held feel. Options: sway (share of width, .007), roll (degrees, .35), breathe (zoom swing, .006),
    speed (1), seed offset via `seed`."""
    H, W = img.shape[:2]; t = _clock(p, props) * float(_p(props, 'speed', 1))
    sway = float(_p(props, 'sway', .007)) * a; roll = float(_p(props, 'roll', .35)) * a; br = float(_p(props, 'breathe', .006)) * a
    dx = _noise1(t, seed, 1) * sway * W; dy = _noise1(t, seed, 2) * sway * W * .8
    ang = _noise1(t, seed, 3) * roll
    zoom = 1 + sway * 2.6 + math.radians(abs(roll)) * .6 + br * (1 + _noise1(t, seed, 4)) * .5
    M = cv2.getRotationMatrix2D((W / 2, H / 2), ang, zoom); M[0, 2] += dx; M[1, 2] += dy
    return cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


# ---------------------------------------------------------------- bokeh_drift
_TINTS = {'warm': (.55, .82, 1.), 'cool': (1., .85, .6), 'rose': (.85, .65, 1.), 'white': (1., 1., 1.)}   # BGR


def bokeh_drift(img, p, a, frame, seed, props=None):
    """Out-of-focus light discs drifting upward and sideways. Options: n (22), size (largest radius, share of width, .13),
    tint ('warm' | 'cool' | 'rose' | 'white' or [b, g, r] 0-1), strength (.8), speed (1)."""
    H, W = img.shape[:2]; t = _clock(p, props) * float(_p(props, 'speed', 1))
    n = int(_p(props, 'n', 22)); rmax = float(_p(props, 'size', .13)) * W; strength = float(_p(props, 'strength', .8)) * a
    tint = _p(props, 'tint', 'warm'); col = np.array(_TINTS.get(tint, tint) if isinstance(tint, str) else tint, np.float32)
    r = np.random.default_rng([int(seed), 77]); sc = .5
    canvas = np.zeros((int(H * sc), int(W * sc), 3), np.float32)
    for i in range(n):
        x0, y0 = r.uniform(0, 1), r.uniform(0, 1); rad = rmax * r.uniform(.28, 1) ; vx, vy = r.uniform(-.018, .018), -r.uniform(.012, .04)
        ph = r.uniform(0, 2 * math.pi); br = r.uniform(.35, 1)
        x = ((x0 + vx * t) % 1.12 - .06) * W; y = ((y0 + vy * t) % 1.12 - .06) * H
        glow = br * (.55 + .45 * math.sin(t * 1.3 + ph))
        layer = np.zeros(canvas.shape[:2], np.float32)
        cv2.circle(layer, (int(x * sc), int(y * sc)), max(2, int(rad * sc)), 1., -1, cv2.LINE_AA)
        edge = np.zeros_like(layer); cv2.circle(edge, (int(x * sc), int(y * sc)), max(2, int(rad * sc)), 1., max(1, int(rad * sc * .12)), cv2.LINE_AA)
        d = (layer * .55 + edge * .45) * glow
        canvas += d[..., None] * col * (.8 + .8 * br)
    canvas = cv2.GaussianBlur(canvas, (0, 0), max(1.5, rmax * sc * .1))
    over = cv2.resize(np.clip(canvas, 0, 1.5), (W, H), interpolation=cv2.INTER_LINEAR)
    f = img.astype(np.float32) / 255
    out = 1 - (1 - f) * (1 - np.clip(over * strength, 0, 1))                       # screen blend
    return np.clip(out * 255, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- anamorphic_streak
def anamorphic_streak(img, p, a, frame, seed, props=None):
    """Horizontal lens streak. Options: threshold (.55, luminance above which light streaks), length (share of width,
    .7), tint ('blue' | 'amber' | 'white', blue), strength (1.8), sweep (true: the streak travels left to right over
    the effect and peaks mid-way; false: steady)."""
    H, W = img.shape[:2]
    thr = float(_p(props, 'threshold', .55)); length = float(_p(props, 'length', .7)); strength = float(_p(props, 'strength', 1.8)) * a
    f = img.astype(np.float32) / 255; lum = f[..., 0] * .114 + f[..., 1] * .587 + f[..., 2] * .299
    hot = np.clip((lum - thr) / max(1e-3, 1 - thr), 0, 1) ** 1.4
    if _p(props, 'sweep', True):
        cx = -.2 + 1.4 * p; x = (np.arange(W, dtype=np.float32) / W)[None, :]
        gate = np.exp(-((x - cx) ** 2) / (2 * .16 ** 2)); hot = hot * gate; strength *= math.sin(math.pi * p) ** .5
    small = cv2.resize(hot, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
    k = max(3, int(W / 4 * length)) | 1
    streak = cv2.GaussianBlur(small, (k, 1), 0) * (k ** .5 * .35)                 # wide, one pixel tall
    streak = cv2.GaussianBlur(streak, (0, 0), sigmaX=1.2, sigmaY=2.2)
    streak = cv2.resize(streak, (W, H), interpolation=cv2.INTER_LINEAR)
    col = {'blue': (1., .62, .22), 'amber': (.3, .65, 1.), 'white': (1., 1., 1.)}.get(_p(props, 'tint', 'blue'), (1., .62, .22))
    glow = cv2.GaussianBlur(hot, (0, 0), 6)[..., None] * np.array(col, np.float32) * .35
    out = f + streak[..., None] * np.array(col, np.float32) * strength + glow * strength
    return np.clip(out * 255, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- rolling_jello
def rolling_jello(img, p, a, frame, seed, props=None):
    """Rolling-shutter wobble. Options: amp (share of width, .03), cycles (waves down the frame, 1.4), freq (Hz, 7),
    decay (1/s, 5), hits (seconds into the effect where a new jolt lands, [0])."""
    H, W = img.shape[:2]; t = _clock(p, props)
    amp = float(_p(props, 'amp', .03)) * W * a; cyc = float(_p(props, 'cycles', 1.4)); fr = float(_p(props, 'freq', 7)); dec = float(_p(props, 'decay', 5))
    env = 0.
    for h in _p(props, 'hits', [0]):
        u = t - float(h)
        if u >= 0: env += math.exp(-dec * u) * (1 if int(round(h * 7)) % 2 == 0 else -1) * .9 + 0
    y = (np.arange(H, dtype=np.float32) / H)
    shift = amp * env * np.sin(2 * math.pi * (cyc * y - fr * t)) + amp * env * .35 * (y - .5)   # wobble plus a lean
    mx = (np.arange(W, dtype=np.float32)[None, :] + shift[:, None]).astype(np.float32)
    my = np.repeat(np.arange(H, dtype=np.float32)[:, None], W, axis=1)
    return cv2.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


# ---------------------------------------------------------------- camcorder_hud
def camcorder_hud(img, p, a, frame, seed, props=None):
    """Viewfinder overlay. Options: start (timecode start, seconds, 0), label ('REC'), mode ('SP' shown bottom left),
    date (text bottom right, none by default), battery (0-1, .8), cross (false), brackets (true), jitter (px of HUD wobble, 0)."""
    H, W = img.shape[:2]; k = W / 1080.; t = _clock(p, props) + float(_p(props, 'start', 0)); fps = float(_p(props, 'fps', 30))
    out = img.copy(); lay = np.zeros_like(img); white = (245, 245, 245); red = (40, 40, 235)
    jit = float(_p(props, 'jitter', 0)) * k
    ox = int(round(_noise1(t, seed, 5) * jit)); oy = int(round(_noise1(t, seed, 6) * jit))
    def S(v): return int(round(v * k))
    font = cv2.FONT_HERSHEY_DUPLEX
    def text(s, x, y, scale, color=white, th=2):
        cv2.putText(lay, s, (x + ox, y + oy), font, scale * k, (6, 6, 6), th + S(3), cv2.LINE_AA)   # near-black, so the mask below keeps it
        cv2.putText(lay, s, (x + ox, y + oy), font, scale * k, color, th, cv2.LINE_AA)
    x0, y0, x1, y1 = S(70), S(250), W - S(70), S(1450); arm = S(64); th = max(2, S(4))
    if _p(props, 'brackets', True):
        for (cx, cy, sx, sy) in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
            cv2.line(lay, (cx + ox, cy + oy), (cx + sx * arm + ox, cy + oy), white, th, cv2.LINE_AA)
            cv2.line(lay, (cx + ox, cy + oy), (cx + ox, cy + sy * arm + oy), white, th, cv2.LINE_AA)
    blink = (t % 1.0) < .62
    if blink: cv2.circle(lay, (x0 + S(46) + ox, y0 + S(52) + oy), S(15), red, -1, cv2.LINE_AA)
    text(str(_p(props, 'label', 'REC')), x0 + S(76), y0 + S(68), 1.3)
    ss = int(t); tc = f'{ss // 3600:02d}:{ss // 60 % 60:02d}:{ss % 60:02d}:{int((t - ss) * fps) % int(fps):02d}'
    text(tc, x0 + S(26), y0 + S(128), .95)
    bx, by, bw, bh = x1 - S(130), y0 + S(34), S(86), S(38); lvl = float(_p(props, 'battery', .8))
    cv2.rectangle(lay, (bx + ox, by + oy), (bx + bw + ox, by + bh + oy), white, max(2, S(3)), cv2.LINE_AA)
    cv2.rectangle(lay, (bx + bw + ox, by + S(11) + oy), (bx + bw + S(7) + ox, by + bh - S(11) + oy), white, -1, cv2.LINE_AA)
    nb = 4
    for i in range(nb):
        if (i + 1) / nb <= lvl + .01:
            cv2.rectangle(lay, (bx + S(6) + i * S(19) + ox, by + S(6) + oy), (bx + S(6) + i * S(19) + S(14) + ox, by + bh - S(6) + oy), white, -1)
    text(str(_p(props, 'mode', 'SP')), x0 + S(26), y1 - S(24), .9)
    date = _p(props, 'date', '')
    if date:
        (tw, _), _ = cv2.getTextSize(str(date), font, .9 * k, 2)
        text(str(date), x1 - S(26) - tw, y1 - S(24), .9)
    cx, cy = W // 2 + ox, int(H * .44) + oy; c = S(30)                           # focus cross: opt-in, it sits where a face usually is
    for dx, dy in (() if not _p(props, 'cross', False) else ((c, 0), (-c, 0), (0, c), (0, -c))):
        cv2.line(lay, (cx + dx // 3 * 2, cy + dy // 3 * 2), (cx + dx, cy + dy), white, max(2, S(3)), cv2.LINE_AA)
    mask = lay.max(axis=2) > 0
    hud = out.copy(); hud[mask] = lay[mask]
    return _mix(img, hud, a)


for _fn in (handheld_drift, bokeh_drift, anamorphic_streak, rolling_jello, camcorder_hud): _fn.takes_props = True
OVERLAY = {f.__name__: f for f in (handheld_drift, bokeh_drift, anamorphic_streak, rolling_jello, camcorder_hud)}
