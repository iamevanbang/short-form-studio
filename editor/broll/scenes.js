// ✨ Animated B-roll: the scenes. The live draft, the previews and the exports all draw with this file.
//   const s = await prepare(entry, output);  s.drawFrame(i);  s.dispose();
// entry: what the edit stores ({template, mode, box, seed, params}; scripts/broll.py holds the catalog and checks it).
// output: { canvas, w, h, fps, frames, emph (frame), ctx: { colors, title, body, cap } }.
// A frame depends only on its number: time = i / fps. To add a template: README in this folder.
import * as K from './kit.js';
import { makePhone, webglReady } from './phone3d.js';
export { webglReady, webglLost, loseContextForTest } from './phone3d.js';
export const NEEDS_3D = e => e.template === 'phone_scroll' && (e.params.look || '3d') === '3d';

const { clamp, lerp, outCubic, inCubic, inOut, outBack, box, rr, text, block, fit, icon, alpha, mix, on } = K;
const SPEED = { gentle: .8, smooth: 1, snappy: 1.35 };

export async function prepare(entry, out) {
  const p = entry.params || {}, ctx = out.ctx, short = Math.min(out.w, out.h), k = short / 1080, W = out.w / k, H = out.h / k;
  await Promise.all([...new Set([ctx.title, ctx.body, 'Poppins-Bold.ttf'])].map(K.loadFont));
  const cv = out.canvas; cv.width = out.w; cv.height = out.h;
  const c = cv.getContext('2d', { willReadFrequently: !!out.read });
  const dur = out.frames / out.fps, overlay = entry.mode === 'overlay';
  const sp = SPEED[p.motion] || 1, ein = Math.min(.7 / sp, dur * .28), eout = Math.min(.35 / sp, dur * .14);
  const T = { dur, ein, eout, sp, emph: clamp(out.emph / out.fps, 0, dur), in: (t, d = 0) => outCubic((t - Math.min(d, dur * .5)) / ein) };
  const S = { c, W, H, k, T, p, ctx, overlay, F: { title: ctx.title, body: ctx.body }, rand: K.rng(entry.seed || 1), entry, out, tall: H > W * 1.2, wide: W > H * 1.2 };
  S.C = colors(p, ctx); S.A = area(S); S.bg = overlay ? null : backdrop(S);
  const make = SCENES[entry.template]; if (!make) throw new Error(`Unknown animation "${entry.template}"`);
  const scene = make(S), b = entry.box || { x: .5, y: .5, scale: .6 };
  return {
    drawFrame(i) {
      const t = clamp(i, 0, out.frames - 1) / out.fps, leave = overlay ? 1 - inCubic((t - (dur - T.eout)) / T.eout) : 1;
      c.setTransform(1, 0, 0, 1, 0, 0); c.globalAlpha = 1; c.clearRect(0, 0, out.w, out.h);
      c.setTransform(k, 0, 0, k, 0, 0);
      if (S.bg) S.bg(t);
      if (overlay) { c.translate(b.x * W, b.y * H); c.scale(b.scale, b.scale); c.translate(-W / 2, -H / 2); }
      c.globalAlpha = leave; S.leave = leave;
      scene.draw(t); K.noShadow(c); c.globalAlpha = 1;
    },
    dispose() { scene.dispose && scene.dispose(); },
  };
}

function colors(p, ctx) {
  const kind = p.background || 'style', accent = p.accent || (kind === 'neon' ? '#168BFF' : ctx.colors.accent);
  const base = { dark: ['#0c0e13', '#1a1e28', '#f5f7fb'], light: ['#f4f5f8', '#dfe3ec', '#12151b'], neon: ['#030611', '#071a3d', '#eaf4ff'] }[kind] || [ctx.colors.paper, ctx.colors.panel, ctx.colors.ink];
  const [paper, panel, ink] = base, dark = K.lum(paper) < 128;
  return { accent, accent2: kind === 'style' ? ctx.colors.accent2 : mix(accent, dark ? '#ffffff' : '#000000', .35), paper, panel, ink, dark, card: dark ? mix(panel, '#ffffff', .07) : '#ffffff', soft: mix(ink, paper, .42), kind };
}
// Where text may go: inside the safe margins and clear of the captions (the roomier side of them).
function area(S) {
  const { W, H, ctx, overlay, tall } = S, mx = W * .075;
  if (overlay) return { x: mx, y: H / 2 - Math.min(H * .38, 400), w: W - 2 * mx, h: Math.min(H * .76, 800) };
  let a = H * (tall ? .1 : .08), b = H * (tall ? .86 : .92);
  if (ctx.cap) { const c0 = ctx.cap.y * H - ctx.cap.h * H / 2 - 24, c1 = ctx.cap.y * H + ctx.cap.h * H / 2 + 24; if (c0 - a >= b - c1) b = Math.min(b, c0); else a = Math.max(a, c1); }
  return { x: mx, y: a, w: W - 2 * mx, h: b - a };
}
function backdrop(S) {
  const { W, H, k, C, T, c } = S, still = K.canvas(W * k, H * k), x = still.getContext('2d'); x.scale(k, k);
  const g = x.createLinearGradient(0, 0, W * .3, H); g.addColorStop(0, C.paper); g.addColorStop(1, C.panel); x.fillStyle = g; x.fillRect(0, 0, W, H);
  if (C.kind === 'neon') { x.strokeStyle = alpha(C.accent, .13); x.lineWidth = 2; for (let i = 45; i < W; i += 90) { x.beginPath(); x.moveTo(i, 0); x.lineTo(i, H); x.stroke(); } for (let i = 45; i < H; i += 90) { x.beginPath(); x.moveTo(0, i); x.lineTo(W, i); x.stroke(); } }
  const glow = (gx, gy, r, col, a) => { const q = c.createRadialGradient(gx, gy, 0, gx, gy, r); q.addColorStop(0, alpha(col, a)); q.addColorStop(1, alpha(col, 0)); c.fillStyle = q; c.fillRect(0, 0, W, H); };
  const m = Math.max(W, H), a = C.dark ? .3 : .16;
  return t => { c.save(); c.setTransform(1, 0, 0, 1, 0, 0); c.drawImage(still, 0, 0); c.restore();
    const u = t / 9 * T.sp; glow(W * (.25 + .12 * Math.sin(u * 6.28)), H * (.2 + .05 * Math.cos(u * 6.28)), m * .55, C.accent, a); glow(W * (.85 - .1 * Math.sin(u * 5)), H * .86, m * .5, C.accent2, a * .7); };
}
// Over your footage, content sits on a card so it stays readable.
function plate(S, x, y, w, h, q = 1) { if (!S.overlay) return; const { c, C } = S; c.save(); c.globalAlpha *= q; K.shadow(c, 40, 14); box(c, x, y, w, h, 44, alpha(C.paper, .92)); K.noShadow(c); rr(c, x + 1.5, y + 1.5, w - 3, h - 3, 43); c.strokeStyle = alpha(C.ink, .14); c.lineWidth = 3; c.stroke(); c.restore(); }
// Something landing on the spoken word: 0 before, 1 when it's down.
const land = (T, t) => (t - (T.emph - Math.min(.1, T.emph))) / Math.min(.42 / T.sp, Math.max(.12, (T.dur - T.emph) * .5));

// ================= phone_scroll =================
function feedStrip(S, sw, sh) {   // fictional posts with drawn pictures; words are left as bars, so nothing reads as filler
  const r = S.rand, n = 6, ch = Math.round(sh * .74), cv = K.canvas(sw, ch * n), c = cv.getContext('2d'), dark = S.p.screen !== 'light';
  const hues = ['#ff6b5e', '#7b61ff', '#19b79c', '#ffb02e', '#2d9cff', '#e255a1', S.C.accent], pick = () => hues[Math.floor(r() * hues.length)];
  const bg = dark ? '#0f1116' : '#ffffff', bar = dark ? '#2b303b' : '#dde1e8', ink = dark ? '#f3f5f9' : '#15181e';
  c.fillStyle = bg; c.fillRect(0, 0, sw, ch * n);
  for (let i = 0; i < n; i++) {
    const y = i * ch, pad = sw * .055, col = pick(), ih = ch * .62, iy = y + ch * .135;
    c.fillStyle = mix(col, '#ffffff', .2); c.beginPath(); c.arc(pad + sw * .05, y + ch * .07, sw * .05, 0, 7); c.fill(); icon(c, 'user', pad + sw * .05, y + ch * .072, sw * .055, '#fff');
    box(c, pad + sw * .13, y + ch * .043, sw * (.22 + r() * .2), ch * .022, 9, ink); box(c, pad + sw * .13, y + ch * .078, sw * .16, ch * .016, 7, bar);
    c.save(); rr(c, pad, iy, sw - 2 * pad, ih, sw * .05); c.clip(); picture(c, ['hills', 'person', 'sun', 'plate', 'city'][Math.floor(r() * 5)], pad, iy, sw - 2 * pad, ih, col, r); c.restore();
    ['heart', 'chat', 'share'].forEach((q, j) => icon(c, q, pad + sw * (.045 + .13 * j), y + ch * .82, sw * .075, q === 'heart' && i % 2 === 0 ? '#ff4d67' : ink));
    box(c, pad, y + ch * .875, sw * (.6 + r() * .25), ch * .02, 8, bar); box(c, pad, y + ch * .912, sw * (.3 + r() * .3), ch * .02, 8, bar);
  }
  return { cv, h: ch * n, step: ch };
}
function picture(c, kind, x, y, w, h, col, r) {
  const g = c.createLinearGradient(x, y, x, y + h); g.addColorStop(0, mix(col, '#ffffff', .35)); g.addColorStop(1, mix(col, '#0b0d18', .35)); c.fillStyle = g; c.fillRect(x, y, w, h);
  const deep = mix(col, '#0b0d18', .55), pale = mix(col, '#ffffff', .72), disc = (a, b, q, f) => { c.fillStyle = f; c.beginPath(); c.arc(a, b, q, 0, 7); c.fill(); };
  if (kind === 'hills' || kind === 'sun') {
    disc(x + w * (.3 + .4 * r()), y + h * .34, w * (kind === 'sun' ? .17 : .09), '#fff3cf');
    for (let j = 0; j < 3; j++) { c.fillStyle = mix(col, '#0b0d18', .3 + .2 * j); c.beginPath(); c.moveTo(x, y + h); const b = y + h * (.55 + .14 * j), o = r() * 6; for (let q = 0; q <= 24; q++) c.lineTo(x + w * q / 24, b - Math.sin(q / 24 * (4 + j) + o) * h * .09); c.lineTo(x + w, y + h); c.fill(); }
  } else if (kind === 'person') {
    disc(x + w * .5, y + h * .4, w * .37, alpha('#ffffff', .18)); disc(x + w * .5, y + h * .4, w * .13, pale); c.fillStyle = pale; rr(c, x + w * .27, y + h * .6, w * .46, h * .7, w * .22).fill(); disc(x + w * .86, y + h * .1, w * .045, '#ffffff'); icon(c, 'play', x + w * .862, y + h * .1, w * .04, deep);
  } else if (kind === 'plate') {
    disc(x + w * .5, y + h * .5, w * .33, '#fbfbf8'); disc(x + w * .5, y + h * .5, w * .25, mix(col, '#ffffff', .82));
    for (let j = 0; j < 9; j++) { const a = r() * 6.28, q = r() * w * .17; disc(x + w * .5 + Math.cos(a) * q, y + h * .5 + Math.sin(a) * q, w * (.03 + r() * .04), ['#e2574c', '#58a55c', '#f2b43c'][j % 3]); }
  } else { for (let j = 0; j < 9; j++) { const bw = w / 9, bh = h * (.25 + r() * .5); c.fillStyle = mix(col, '#0b0d18', .35 + r() * .35); c.fillRect(x + bw * j, y + h - bh, bw + 1, bh); c.fillStyle = alpha('#ffe9a8', .8); for (let q = 0; q < 6; q++) if (r() > .45) c.fillRect(x + bw * (j + .25 + .32 * (q % 2)), y + h - bh + 12 + Math.floor(q / 2) * h * .07, bw * .18, h * .025); } }
}
function phone_scroll(S) {
  const { c, W, H, T, p, C, F, tall, wide, overlay } = S, sw = 520, sh = 1104, scr = K.canvas(sw, sh), x = scr.getContext('2d');
  const strip = feedStrip(S, sw, sh), dark = p.screen !== 'light', hours = p.clock_hours ?? 3, start = p.clock_start ?? 9;
  const every = 1.05 / T.sp, flick = .62 / T.sp, t0 = T.ein * .8, stop = Math.max(t0 + .3, Math.min(T.emph + .35, T.dur * .8));
  const scroll = t => { let v = 0; for (let j = 0, a = t0; a < stop && j < 80; j++, a += every) v += outCubic((t - a) / flick); return v * strip.step + Math.max(0, t) * 6; };   // quick flicks that slow down, then it rests
  const hoursAt = t => start + hours * inOut((t - T.ein * .4) / Math.max(.3, T.emph - T.ein * .4));
  const head = p.headline || '', sub = p.subline || '';
  const capY = S.ctx.cap && !overlay ? S.ctx.cap.y * H - S.ctx.cap.h * H / 2 : H;
  const L = tall ? { ph: H * .6, cx: W / 2, cy: H * .635, y0: H * .5, hx: W * .5, hw: W * .86, hy: H * .085, hh: Math.min(H * .2, capY - H * .1), al: 'center' }
    : { ph: H * .86, cx: W * (wide ? .7 : .73), cy: H * .5, y0: H * .5, hx: W * .07, hw: W * (wide ? .42 : .34), hy: H * .2, hh: Math.min(H * .5, capY - H * .26), al: 'left' };
  if (!head && !sub) { L.cy = L.y0; if (!tall) L.cx = W / 2; }
  const subF = sub ? fit(c, sub, F.body, tall ? 58 : 54, L.hw, L.hh * .4, 2) : null, headF = head ? fit(c, head, F.title, tall ? 190 : 170, L.hw, L.hh - (subF ? subF.h + 16 : 0), 2, 1.08) : null;
  const block0 = (subF ? subF.h + 16 : 0) + (headF ? headF.h : 0), top = L.hy + Math.max(0, (L.hh - block0) / 2);
  let three = null; const want3d = (p.look || '3d') === '3d' && !S.out.flat;
  if (want3d) three = makePhone(scr, W, H, { dark: '#23262e', light: '#e6e8ee', accent: C.accent }[p.phone || 'dark'], C.accent);
  const nb = Math.round(p.notifications ?? 0), seen = Array.from({ length: nb }, (_, j) => ({ at: Math.min(T.ein + .25 + j * Math.min(.55 / T.sp, (T.dur * .65) / nb), T.dur * .85), side: j % 2 && tall ? -1 : 1, y: [-.27, -.06, .12, .27][j], ic: ['chat', 'heart', 'bell', 'mail'][(j + (S.entry.seed || 0)) % 4], w: .8 + S.rand() * .25 }));
  function screen(t) {
    const off = scroll(t) % strip.h; x.drawImage(strip.cv, 0, -off); if (off > strip.h - sh) x.drawImage(strip.cv, 0, strip.h - off);
    x.fillStyle = dark ? 'rgba(15,17,22,.9)' : 'rgba(255,255,255,.92)'; x.fillRect(0, 0, sw, 74);
    const h = hoursAt(t) + 1e-6, hh = ((Math.floor(h) + 11) % 12) + 1, mm = Math.floor((h % 1) * 60); text(x, `${hh}:${String(mm).padStart(2, '0')}`, 46, 40, 'Poppins-Bold.ttf', 27, dark ? '#fff' : '#111'); box(x, sw - 88, 29, 44, 22, 6, dark ? '#fff' : '#111');
    box(x, sw / 2 - 62, 20, 124, 36, 18, '#000'); box(x, sw / 2 - 80, sh - 20, 160, 7, 4, dark ? 'rgba(255,255,255,.75)' : 'rgba(0,0,0,.6)');
  }
  return {
    draw(t) {
      screen(t);
      const a = T.in(t), lift = head || sub ? inOut((t - (sub ? 0 : T.emph - .55 / T.sp)) / (.6 / T.sp)) : 0, cy = lerp(L.y0, L.cy, tall ? lift : 1), drift = Math.sin(t * .9) * .035;
      const at = { x: L.cx, y: cy + (1 - a) * H * .5 + Math.sin(t * 1.4) * 5, h: L.ph, ry: lerp(-1.15, -.3, a) + drift, rx: lerp(.5, .1, a), rz: lerp(-.22, .035, a) };
      if (three) { const q = 1.4, img = three.draw(at, Math.round(S.out.w * q), Math.round(S.out.h * q)); c.imageSmoothingQuality = 'high'; c.drawImage(img, 0, 0, W, H); }
      else {   // flat version: the same screen and movement on a drawn phone
        const h = at.h, w = h * .487; c.save(); c.translate(at.x, at.y); c.rotate(at.rz); c.transform(Math.cos(at.ry), Math.sin(at.ry) * .1, 0, 1, 0, 0);
        K.shadow(c, 60, 30, .5); box(c, -w / 2, -h / 2, w, h, h * .076, { dark: '#30343e', light: '#e6e8ee', accent: C.accent }[p.phone || 'dark']); K.noShadow(c); box(c, -w / 2 + 5, -h / 2 + 5, w - 10, h - 10, h * .071, '#050609');
        const m = h * .015; rr(c, -w / 2 + m, -h / 2 + m, w - 2 * m, h - 2 * m, h * .061); c.clip(); c.drawImage(scr, -w / 2 + m, -h / 2 + m, w - 2 * m, h - 2 * m); c.restore();
      }
      const pw = L.ph * .487 * .95;
      if (p.clock) { const r = L.ph * .098, e = outBack((t - T.ein * .5) / (.5 / T.sp)); if (t > T.ein * .5) K.around(c, L.cx - pw * .56, cy - L.ph * .33 + (1 - a) * H * .4, Math.max(.01, e), 0, () => K.dial(c, 0, 0, r, hoursAt(t), C.dark ? '#f6f8fc' : '#12151b', C.dark ? '#14171d' : '#f4f6fa', C.accent)); }
      seen.forEach((n, j) => { const q = (t - n.at) / (.42 / T.sp); if (q <= 0) return; const s = L.ph / 1152, w = 330 * n.w * s, h = 104 * s, edge = W * .03, nx = clamp(L.cx + n.side * pw * .62, edge + w / 2, W - edge - w / 2);
        c.save(); c.globalAlpha *= clamp(q * 2.5); K.around(c, nx, cy + L.ph * n.y + Math.sin(t * 1.7 + j * 2) * 5, Math.max(.01, lerp(.6, 1, outBack(q))), 0, () => { K.shadow(c, 34, 12); box(c, -w / 2, -h / 2, w, h, 30 * s, C.dark ? '#ffffff' : '#1a1e27'); K.noShadow(c);
          box(c, -w / 2 + 18 * s, -34 * s, 68 * s, 68 * s, 19 * s, C.accent); icon(c, n.ic, -w / 2 + 52 * s, 0, 38 * s, on(C.accent)); const bc = C.dark ? '#1a1e27' : '#ffffff'; box(c, -w / 2 + 104 * s, -20 * s, w * .32, 14 * s, 7 * s, bc); box(c, -w / 2 + 104 * s, 8 * s, w - 134 * s, 12 * s, 6 * s, alpha(bc, .25)); }); c.restore(); });
      if (overlay && (headF || subF)) plate(S, (L.al === 'center' ? L.hx - L.hw / 2 : L.hx) - 24, top - 22, L.hw + 48, block0 + 44, subF ? a : clamp(land(T, t) * 2));
      if (subF) { c.save(); c.globalAlpha *= a; block(c, subF, L.hx, top + (1 - a) * 40, F.body, C.soft, L.al); c.restore(); }
      if (headF) { const q = land(T, t); if (q > 0) { c.save(); c.globalAlpha *= clamp(q * 3); const hy = top + (subF ? subF.h + 16 : 0); K.around(c, L.hx, hy + headF.h / 2, lerp(1.35, 1, outBack(q, .9)), 0, () => { if (C.dark && !overlay) { c.shadowColor = alpha(C.accent, .55); c.shadowBlur = 46 * S.k; } block(c, headF, 0, -headF.h / 2, F.title, C.accent, L.al); }); c.restore(); } }
    },
    dispose() { three && three.dispose(); scr.width = strip.cv.width = 1; },
  };
}
// ================= notifications =================
function notifications(S) {
  const { c, T, p, C, F, A, W } = S, L = p.messages, n = L.length, gap = 26, h = Math.min(210, (A.h - gap * (n - 1)) / n), w = Math.min(A.w, 940), x = W / 2 - w / 2, y0 = A.y + (A.h - (h * n + gap * (n - 1))) / 2;
  const names = ['chat', 'bell', 'heart', 'mail', 'star', 'bolt'], hues = [C.accent, '#7b61ff', '#19b79c', '#ff6b5e', '#ffb02e', '#2d9cff'], k = h / 210;
  // the one landing on the spoken word is the last; the others arrive before it, evenly
  const last = Math.max(T.ein * .4, Math.min(T.emph, T.dur - T.ein)), step = n > 1 ? Math.min(p.stagger / T.sp, last / (n - 1)) : 0, at = i => Math.max(0, last - (n - 1 - i) * step);
  const rows = L.map((m, i) => ({ ...m, f: fit(c, m.text, F.body, 46 * k, w - 250 * k, h * .5, 2, 1.1), ic: names[(i + (S.entry.seed || 0)) % names.length], hue: hues[i % hues.length] }));
  return { draw(t) {
    rows.forEach((m, i) => {
      const q = (t - at(i)) / (.5 / T.sp); if (q <= 0) return;
      const e = outBack(q, 1.1), y = y0 + i * (h + gap) + (1 - outCubic(q)) * 130 + Math.sin(t * 1.2 + i) * 3;
      c.save(); c.globalAlpha *= clamp(q * 2.5);
      K.around(c, W / 2, y + h / 2, lerp(.86, 1, e), 0, () => { c.translate(-W / 2, -h / 2); K.shadow(c, 44, 16, .3); box(c, x, 0, w, h, 46 * k, C.dark ? '#ffffff' : '#ffffff'); K.noShadow(c);
        const s = 112 * k, ix = x + 42 * k + s / 2; c.fillStyle = m.hue; if (p.icon_style === 'round') { c.beginPath(); c.arc(ix, h / 2, s / 2, 0, 7); c.fill(); } else box(c, ix - s / 2, h / 2 - s / 2, s, s, 30 * k, m.hue);
        icon(c, m.ic, ix, h / 2, s * .56, on(m.hue));
        const tx = x + 190 * k, th = m.app ? 44 * k + m.f.h : m.f.h, ty = (h - th) / 2; if (m.app) text(c, m.app, tx, ty + 19 * k, F.body, 36 * k, '#7a808c');
        block(c, m.f, tx, ty + (m.app ? 44 * k : 0), F.body, '#14171d', 'left'); });
      c.restore();
    }); } };
}
// ================= clock =================
function clock(S) {
  const { c, T, p, C, F, A, W } = S, units = { seconds: ['second', 'seconds'], minutes: ['minute', 'minutes'], hours: ['hour', 'hours'], days: ['day', 'days'] }[p.unit], r = Math.min(A.w * .36, A.h * .32), side = A.w > A.h * 1.35;
  const lf = p.label ? fit(c, p.label, F.body, 62, side ? A.w * .46 : A.w, A.h * .16, 2) : null, d = Number.isInteger(p.start) && Number.isInteger(p.end) ? 0 : 1;
  const cx = side ? A.x + A.w * .27 : W / 2, tx = side ? A.x + A.w * .73 : W / 2, bh = r * .62 + (lf ? lf.h + 14 : 0), cy = side ? A.y + A.h / 2 : A.y + (A.h - (2 * r + 60 + bh)) / 2 + r, ty = side ? A.y + (A.h - bh) / 2 : cy + r + 60;
  return { draw(t) {
    const a = T.in(t), q = inOut((t - T.ein * .5) / Math.max(.3, T.emph - T.ein * .5)), v = lerp(p.start, p.end, q), done = land(T, t);
    plate(S, A.x - 10, Math.min(cy - r, ty) - 50, A.w + 20, (side ? Math.max(2 * r, bh) : 2 * r + 60 + bh) + 100, a);
    c.save(); c.globalAlpha *= a; K.around(c, cx, cy, lerp(.8, 1, outBack(t / (T.ein * 1.4))), 0, () => {
      if (p.show === 'ring') { c.lineWidth = r * .16; c.lineCap = 'round'; c.strokeStyle = alpha(C.ink, .14); c.beginPath(); c.arc(0, 0, r * .9, 0, 7); c.stroke(); const top = Math.max(p.start, p.end) || 1, f = clamp(v / top); if (f > .002) { c.strokeStyle = C.accent; c.beginPath(); c.arc(0, 0, r * .9, -Math.PI / 2, -Math.PI / 2 + f * Math.PI * 2); c.stroke(); } text(c, K.number(p.end < p.start ? Math.ceil(v - 1e-6) : Math.floor(v + 1e-6), 0), 0, 0, F.title, r * .7, C.ink, 'center'); }
      else K.dial(c, 0, 0, r, p.unit === 'hours' ? 9 + v : p.unit === 'days' ? v * 12 : v / 60 * (p.unit === 'minutes' ? 1 : .2), C.dark ? '#f6f8fc' : '#14171d', C.dark ? '#14171d' : '#f4f6fa', C.accent); });
    const shown = q >= 1 ? p.end : v, s = `${K.number(d ? shown : p.end < p.start ? Math.ceil(shown - 1e-6) : Math.floor(shown + 1e-6), d)} ${Math.abs(p.end) === 1 && q >= 1 ? units[0] : units[1]}`, full = `${K.number(Math.max(Math.abs(p.start), Math.abs(p.end)), d)} ${units[1]}`, f = fit(c, full, F.title, r * .62, side ? A.w * .5 : A.w, r * .62, 1);
    const pop = 1 + .09 * Math.sin(Math.PI * clamp(done)); K.around(c, tx, ty + r * .31, pop, 0, () => text(c, s, 0, 0, F.title, f.size, done > 0 ? C.accent : C.ink, 'center'));
    if (lf) block(c, lf, tx, ty + r * .62 + 14, F.body, C.soft); c.restore();
  } };
}
// ================= stat =================
function stat(S) {
  const { c, T, p, C, F, A, W } = S, dec = Math.max(p.decimals, K.places(p.value)), suffix = /^[a-z]{3}/i.test(p.suffix) ? ' ' + p.suffix : p.suffix, full = `${p.prefix}${K.number(p.value, dec)}${suffix}`, lf = p.label ? fit(c, p.label, F.body, 72, A.w * .92, A.h * .28, 2) : null;
  const room = A.h - (lf ? lf.h + 60 : 20), f = fit(c, full.replace(/\s/g, '\u00a0'), F.title, 400, A.w, Math.min(room, 460), 1), h = f.size * 1.1 + (lf ? lf.h + 66 : 0), y = A.y + (A.h - h) / 2, ww = Math.min(A.w, width1(S, full, f.size));
  return { draw(t) {
    const a = T.in(t), t1 = Math.max(T.ein * .5, T.emph), q = p.count_up ? outCubic((t - Math.max(0, t1 - 1.1 / T.sp)) / Math.min(1.1 / T.sp, Math.max(.2, t1))) : 1, d = land(T, t);
    const v = q >= 1 ? p.value : lerp(p.from, p.value, q), s = `${p.prefix}${K.number(v, dec)}${suffix}`;
    plate(S, W / 2 - Math.max(ww, lf ? A.w * .6 : 0) / 2 - 60, y - 40, Math.max(ww, lf ? A.w * .6 : 0) + 120, h + 80, a);
    c.save(); c.globalAlpha *= p.count_up ? a : clamp(d * 3); const z = p.count_up ? lerp(.9, 1, a) + .07 * Math.sin(Math.PI * clamp(d)) : lerp(1.5, 1, outBack(d, .8));
    if (C.dark && !S.overlay) { c.shadowColor = alpha(C.accent, .2 + .35 * clamp(d)); c.shadowBlur = 60 * S.k; } K.around(c, W / 2, y + f.size * .55, z, 0, () => text(c, s, 0, 0, F.title, f.size, C.accent, 'center')); K.noShadow(c); c.restore();
    c.save(); c.globalAlpha *= a; const bw = Math.min(ww, A.w * .7) * outCubic((t - t1 + .1) / .6); if (lf && bw > 1) box(c, W / 2 - bw / 2, y + f.size * 1.1 + 14, bw, 9, 5, alpha(C.ink, .8)); if (lf) block(c, lf, W / 2, y + f.size * 1.1 + 58 + (1 - a) * 40, F.body, C.ink); c.restore();
  } };
}
const width1 = (S, s, size) => K.width(S.c, s, S.F.title, size);
// ================= chart =================
function chart(S) {
  const { c, T, p, C, F, A } = S, L = p.items, n = L.length, max = Math.max(...L.map(r => r.value), 0), min = Math.min(...L.map(r => r.value), 0), span = max - min || 1, fmtv = (v, r) => `${p.prefix}${K.number(v, K.places(r.value))}${p.unit && !/^[%°]/.test(p.unit) ? ' ' : ''}${p.unit}`;
  const tf = p.title ? fit(c, p.title, F.title, 76, A.w, A.h * .2, 2) : null, y0 = A.y + (tf ? tf.h + 50 : 20), H0 = Math.min(A.y + A.h - y0 - 10, 900), hot = p.highlight ? p.highlight - 1 : L.findIndex(r => r.value === max), rows = p.kind === 'rows';
  const labels = Math.min(...L.map(r => fit(c, r.label, F.body, 48, rows ? A.w * .27 : A.w / n * .94, 110, 2).size)), vals = Math.min(...L.map(r => fit(c, fmtv(r.value, r), F.title, 58, rows ? A.w * .24 : A.w / n * .96, 70, 1).size));
  const grow = (t, i) => outCubic((t - T.ein * .4 - i * Math.min(.14, T.dur * .05)) / Math.max(.35, Math.min(.9 / T.sp, T.dur * .35)));
  return { draw(t) {
    const a = T.in(t), pulse = Math.sin(Math.PI * clamp(land(T, t)));
    plate(S, A.x - 40, A.y - 30, A.w + 80, y0 - A.y + H0 + 70, a); c.save(); c.globalAlpha *= a; if (tf) block(c, tf, A.x + A.w / 2, A.y + 10, F.title, C.ink);
    L.forEach((r, i) => { const g = grow(t, i), col = i === hot ? C.accent : mix(C.accent, C.paper, .58), v = g >= 1 ? r.value : r.value * g, lab = wrap2(c, r.label, F.body, labels, rows ? A.w * .27 : A.w / n * .94);
      if (rows) { const rh = Math.min(H0 / n, 170), y = y0 + (H0 - rh * n) / 2 + rh * i + rh / 2, bx = A.x + A.w * .3, bw = A.w * .44, zero = bx + bw * (-min / span), len = bw * Math.abs(v) / span, bh = rh * .5 * (i === hot ? 1 + .12 * pulse : 1);
        lab.forEach((l, q) => text(c, l, A.x + A.w * .27, y + (q - (lab.length - 1) / 2) * labels * 1.05, F.body, labels, C.ink, 'right')); box(c, v < 0 ? zero - len : zero, y - bh / 2, Math.max(4, len), bh, 14, col); text(c, fmtv(v, r), (v < 0 ? zero : zero + len) + 18, y, F.title, vals, i === hot ? C.accent : C.ink);
        if (!i) { c.fillStyle = alpha(C.ink, .7); c.fillRect(zero - 2.5, y0 + (H0 - rh * n) / 2, 5, rh * n); } }
      else { const lh = labels * 2.3, ph = H0 - lh - vals * (min < 0 ? 3 : 1.5), base = y0 + vals * 1.5 + ph * (max / span), slot = A.w / n, bw = Math.min(slot * .62, 230) * (i === hot ? 1 + .06 * pulse : 1), x = A.x + slot * (i + .5), len = ph * Math.abs(v) / span, yb = v < 0 ? base : base - len;
        box(c, x - bw / 2, yb, bw, Math.max(4, len), Math.min(22, len / 2), col); text(c, fmtv(v, r), x, v < 0 ? yb + len + vals * .75 : yb - vals * .75, F.title, vals, i === hot ? C.accent : C.ink, 'center');
        lab.forEach((l, q) => text(c, l, x, y0 + H0 - lh + labels * (.9 + q * 1.05), F.body, labels, C.ink, 'center')); if (i === n - 1) { c.fillStyle = alpha(C.ink, .7); c.fillRect(A.x, base - 2.5, A.w, 5); } }
    }); c.restore();
  } };
}
const wrap2 = (c, s, f, size, w) => K.wrap(c, s, f, size, w * 1.02).slice(0, 3);
// ================= search =================
function search(S) {
  const { c, T, p, C, F, A, W } = S, w = Math.min(A.w, 960), bh = 150, x = W / 2 - w / 2, res = p.results, ff = fit(c, p.query, F.body, 62, w - 250, 72, 1), rh = 118, h = bh + (res.length ? 34 + rh * res.length : 0), y = A.y + (A.h - h) / 2, chars = [...p.query];
  // typing ends on the spoken word when there's time for it, otherwise it simply types faster
  const t0 = T.ein * .8, want = chars.length / (p.pace * T.sp), t1 = Math.min(Math.max(t0 + Math.min(want, .25), T.emph), T.dur * .85), from = Math.max(t0, t1 - want), rnd = S.rand, w8 = chars.map(ch => .6 + rnd() * .8 + (ch === ' ' ? .5 : 0)), sum = w8.reduce((a, b) => a + b, 0) || 1; let acc = 0; const when = w8.map(v => from + (t1 - from) * ((acc += v) / sum));
  return { draw(t) {
    const a = T.in(t), k = when.filter(q => q <= t + 1e-9).length, s = chars.slice(0, k).join('');
    c.save(); c.globalAlpha *= a; c.translate(0, (1 - a) * 90); K.shadow(c, 50, 18, .32); box(c, x, y, w, bh, bh / 2, '#ffffff'); K.noShadow(c); rr(c, x + 3, y + 3, w - 6, bh - 6, bh / 2); c.strokeStyle = C.accent; c.lineWidth = 6; c.stroke();
    c.strokeStyle = '#5b616d'; c.lineWidth = 10; c.lineCap = 'round'; c.beginPath(); c.arc(x + 82, y + bh / 2 - 6, 24, 0, 7); c.moveTo(x + 100, y + bh / 2 + 13); c.lineTo(x + 118, y + bh / 2 + 32); c.stroke();
    if (!k && p.hint) text(c, p.hint, x + 150, y + bh / 2, F.body, Math.min(ff.size, 54), '#a4a9b3'); text(c, s, x + 150, y + bh / 2, F.body, ff.size, '#14171d');
    if (t > t1 + .4 ? Math.floor(t * 2) % 2 === 0 : true) box(c, x + 154 + K.width(c, s, F.body, ff.size), y + bh / 2 - ff.size * .5, 6, ff.size, 3, C.accent);
    if (res.length) { const o = outCubic((t - t1 - .12) / (.4 / T.sp)); if (o > 0) { c.globalAlpha *= o; K.shadow(c, 40, 16, .28); box(c, x + 20, y + bh + 24, w - 40, (rh * res.length + 10) * o, 40, '#ffffff'); K.noShadow(c); c.save(); rr(c, x + 20, y + bh + 24, w - 40, (rh * res.length + 10) * o, 40); c.clip();
      res.forEach((r, i) => { const q = outCubic((t - t1 - .2 - i * .1) / .35), yy = y + bh + 30 + rh * (i + .5); c.save(); c.globalAlpha *= q; if (!i) box(c, x + 32, yy - rh / 2 + 6, w - 64, rh - 12, 28, alpha(C.accent, .16)); box(c, x + 62, yy - 17, 34, 34, 10, i ? '#c9cdd5' : C.accent); const g = fit(c, r, F.body, 48, w - 200, 60, 1); text(c, r, x + 128, yy, F.body, g.size, '#22262e'); c.restore(); }); c.restore(); } }
    c.restore();
  } };
}
// ================= steps =================
function steps(S) {
  const { c, T, p, C, F, A } = S, L = p.steps, n = L.length, side = A.w > A.h * 1.5, tf = p.title ? fit(c, p.title, F.title, 80, A.w, A.h * .18, 2) : null, y0 = A.y + (tf ? tf.h + 50 : 0), H0 = A.y + A.h - y0, cur = p.current ? Math.min(p.current, n) : n;
  const size = Math.min(...L.map(s => fit(c, s, F.body, 62, side ? A.w / n - 36 : A.w - 210, side ? 200 : Math.min(H0 / n, 210) * .8, side ? 3 : 2).size)), last = Math.max(T.ein, Math.min(T.emph, T.dur * .85)), at = i => cur <= 1 ? T.ein * .3 : T.ein * .3 + (last - T.ein * .3) * i / (cur - 1);
  const rh = Math.min(H0 / n, 210), top = y0 + (H0 - (side ? 420 : rh * n)) / 2, R = side ? 62 : Math.min(56, rh * .33), pos = i => side ? [A.x + A.w / n * (i + .5), top + 90] : [A.x + R + 20, top + rh * (i + .5)];
  return { draw(t) {
    const a = T.in(t); plate(S, A.x - 30, A.y - 30, A.w + 60, A.h + 60, a); c.save(); c.globalAlpha *= a; if (tf) block(c, tf, A.x + A.w / 2, A.y + 10, F.title, C.ink);
    for (let i = 0; i < n - 1; i++) { const [x1, y1] = pos(i), [x2, y2] = pos(i + 1), q = i + 1 < cur ? inOut((t - at(i + 1) + .4) / .4) : 0, dx = Math.sign(x2 - x1) * (R + 10), dy = Math.sign(y2 - y1) * (R + 10); c.lineCap = 'round'; c.lineWidth = 9; c.strokeStyle = alpha(C.ink, .18); c.beginPath(); c.moveTo(x1 + dx, y1 + dy); c.lineTo(x2 - dx, y2 - dy); c.stroke(); if (q > 0) { c.strokeStyle = C.accent; c.beginPath(); c.moveTo(x1 + dx, y1 + dy); c.lineTo(lerp(x1 + dx, x2 - dx, q), lerp(y1 + dy, y2 - dy, q)); c.stroke(); } }
    L.forEach((s, i) => { const [x, y] = pos(i), q = i < cur ? (t - at(i)) / (.45 / T.sp) : 0, live = q > 0, past = live && i < cur - 1 && t > at(i + 1), ls = K.wrap(c, s, F.body, size, side ? A.w / n - 36 : A.w - 210);
      K.around(c, x, y, live ? lerp(.7, 1, outBack(q)) : 1, 0, () => { c.beginPath(); c.arc(0, 0, R, 0, 7); c.fillStyle = live ? C.accent : mix(C.paper, C.ink, .14); c.fill(); if (past) K.check(c, 0, 0, R * 1.1, on(C.accent)); else text(c, String(i + 1), 0, 0, F.title, R * .95, live ? on(C.accent) : C.soft, 'center'); });
      c.save(); c.globalAlpha *= live ? lerp(.45, 1, clamp(q)) : .45; ls.forEach((l, j) => side ? text(c, l, x, y + R + 58 + j * size * 1.12, F.body, size, C.ink, 'center') : text(c, l, x + R + 42, y + (j - (ls.length - 1) / 2) * size * 1.12, F.body, size, C.ink)); c.restore(); }); c.restore();
  } };
}
const SCENES = { phone_scroll, notifications, clock, stat, chart, search, steps };
