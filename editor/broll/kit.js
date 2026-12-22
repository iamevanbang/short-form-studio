// Drawing helpers for ✨ Animated B-roll. Everything here is a pure function of its inputs: no clock, no unseeded randomness,
// no network. Positions are in design units: the frame's short side is 1080, whatever size is being drawn.
export const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
export const lerp = (a, b, p) => a + (b - a) * p;
export const outCubic = p => 1 - (1 - clamp(p)) ** 3;
export const inCubic = p => clamp(p) ** 3;
export const inOut = p => { p = clamp(p); return p * p * (3 - 2 * p); };
export const outBack = (p, s = 1.5) => { p = clamp(p) - 1; return 1 + (s + 1) * p ** 3 + s * p ** 2; };
export function rng(seed) {   // mulberry32: the same seed always gives the same numbers
  let a = (seed >>> 0) || 1;
  return () => { a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
export const lum = h => { const [r, g, b] = rgb(h); return 0.3 * r + 0.59 * g + 0.11 * b; };
export const mix = (a, b, f) => { const x = rgb(a), y = rgb(b); return '#' + x.map((v, i) => Math.round(lerp(v, y[i], f)).toString(16).padStart(2, '0')).join(''); };
export const alpha = (h, a) => `rgba(${rgb(h).join(',')},${a})`;
export const on = h => lum(h) > 140 ? '#101216' : '#ffffff';   // readable text on a color

export function canvas(w, h) { const c = document.createElement('canvas'); c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h)); return c; }
export function rr(c, x, y, w, h, r) { c.beginPath(); c.roundRect(x, y, Math.max(0, w), Math.max(0, h), Math.max(0, Math.min(r, w / 2, h / 2))); return c; }
export function box(c, x, y, w, h, r, fill) { rr(c, x, y, w, h, r); c.fillStyle = fill; c.fill(); }
export function shadow(c, blur, dy, a = .35) { c.shadowColor = `rgba(0,0,0,${a})`; c.shadowBlur = blur * scaleOf(c); c.shadowOffsetY = dy * scaleOf(c); }
export function noShadow(c) { c.shadowColor = 'transparent'; c.shadowBlur = 0; c.shadowOffsetY = 0; }
const scaleOf = c => { const m = c.getTransform(); return Math.hypot(m.a, m.b); };
export function around(c, x, y, s, rot, fn) { c.save(); c.translate(x, y); if (rot) c.rotate(rot); c.scale(s, s); fn(); c.restore(); }

// ---- fonts: the studio's own files, loaded once each ----
const fonts = new Map();
export function loadFont(file) {
  if (!/^[\w-]+\.ttf$/.test(file)) return Promise.reject(new Error('Unknown font'));
  if (!fonts.has(file)) {
    const f = new FontFace(fam(file), `url("/fonts/${file}")`);
    fonts.set(file, f.load().then(x => { document.fonts.add(x); }).catch(e => { fonts.delete(file); throw e; }));
  }
  return fonts.get(file);
}
export const fam = file => 'sfs-' + file.replace(/\.ttf$/, '');
export const setFont = (c, file, size) => { c.font = `${size}px "${fam(file)}", "sfs-Poppins-Bold", sans-serif`; };
export function width(c, s, file, size) { setFont(c, file, size); return c.measureText(s).width; }
export function wrap(c, s, file, size, w) {
  const out = []; let cur = '';
  for (const word of String(s).split(/\s+/).filter(Boolean)) {
    const t = cur ? cur + ' ' + word : word;
    if (cur && width(c, t, file, size) > w) { out.push(cur); cur = word; } else cur = t;
  }
  return cur ? [...out, cur] : out;
}
// The biggest size (up to `max`) at which the text fits the box. Text is never cut off: it only gets smaller.
export function fit(c, s, file, max, w, h, lines = 3, lh = 1.14) {
  for (let size = max; size > 14; size *= 0.94) {
    const ls = wrap(c, s, file, size, w);
    if (ls.length <= lines && ls.length * size * lh <= h && ls.every(l => width(c, l, file, size) <= w)) return { size, lines: ls, h: ls.length * size * lh, lh };
  }
  const ls = wrap(c, s, file, 14, w); return { size: 14, lines: ls, h: ls.length * 14 * lh, lh };
}
export function text(c, s, x, y, file, size, color, align = 'left') {   // y: the middle of the line
  setFont(c, file, size); c.fillStyle = color; c.textAlign = align; c.textBaseline = 'alphabetic';
  const m = c.measureText('H'); c.fillText(s, x, y + m.actualBoundingBoxAscent / 2);
}
export function block(c, f, x, y, file, color, align = 'center') { f.lines.forEach((l, i) => text(c, l, x, y + f.size * f.lh * (i + .5), file, f.size, color, align)); }

// ---- original icons, drawn in a 100 x 100 square ----
const P = {
  heart: 'M50 88C18 66 8 48 8 32 8 18 18 9 30 9c9 0 16 5 20 13 4-8 11-13 20-13 12 0 22 9 22 23 0 16-10 34-42 56z',
  chat: 'M26 14h48a18 18 0 0 1 18 18v22a18 18 0 0 1-18 18H48L26 90V72a18 18 0 0 1-18-18V32a18 18 0 0 1 18-18z',
  share: 'M6 46 94 8 62 94 46 58z', play: 'M26 14 88 50 26 86z',
  bell: 'M50 8c-18 0-29 13-29 30v20L11 72v6h78v-6L79 58V38C79 21 68 8 50 8zM38 84a12 12 0 0 0 24 0z',
  star: 'M50 6l13 29 32 3-24 21 7 31-28-16-28 16 7-31L5 38l32-3z', bolt: 'M58 4 16 56h28l-8 40 48-56H54z',
  user: 'M50 48a21 21 0 1 0 0-42 21 21 0 0 0 0 42zM12 94c0-24 16-36 38-36s38 12 38 36z',
  mail: 'M12 18h76a6 6 0 0 1 6 6L50 56 6 24a6 6 0 0 1 6-6zM6 35l44 32 44-32v41a6 6 0 0 1-6 6H12a6 6 0 0 1-6-6z',
};
export const ICONS = Object.keys(P);
export function icon(c, name, x, y, s, color) { c.save(); c.translate(x - s / 2, y - s / 2); c.scale(s / 100, s / 100); c.fillStyle = color; c.fill(new Path2D(P[name] || P.star)); c.restore(); }
export function check(c, x, y, s, color) { c.save(); c.strokeStyle = color; c.lineWidth = s * .16; c.lineCap = c.lineJoin = 'round'; c.beginPath(); c.moveTo(x - s * .32, y + s * .02); c.lineTo(x - s * .08, y + s * .26); c.lineTo(x + s * .34, y - s * .24); c.stroke(); c.restore(); }
export function dial(c, x, y, r, hours, face, ink, accent) {   // an analog clock showing `hours` (12-hour, may pass 12)
  c.save(); shadow(c, r * .35, r * .1); c.beginPath(); c.arc(x, y, r, 0, 7); c.fillStyle = face; c.fill(); noShadow(c);
  c.lineWidth = r * .09; c.strokeStyle = accent; c.beginPath(); c.arc(x, y, r * .955, 0, 7); c.stroke();
  c.strokeStyle = ink; c.lineCap = 'round';
  for (let i = 0; i < 12; i++) { const a = i * Math.PI / 6, k = i % 3 ? .76 : .68; c.lineWidth = r * (i % 3 ? .03 : .055); c.beginPath(); c.moveTo(x + Math.sin(a) * r * k, y - Math.cos(a) * r * k); c.lineTo(x + Math.sin(a) * r * .82, y - Math.cos(a) * r * .82); c.stroke(); }
  const hand = (turn, len, w, col) => { const a = turn * Math.PI * 2; c.strokeStyle = col; c.lineWidth = r * w; c.beginPath(); c.moveTo(x, y); c.lineTo(x + Math.sin(a) * r * len, y - Math.cos(a) * r * len); c.stroke(); };
  hand(hours / 12, .42, .1, ink); hand(hours % 1, .64, .07, accent);
  c.beginPath(); c.arc(x, y, r * .08, 0, 7); c.fillStyle = accent; c.fill(); c.restore();
}
export const places = v => Math.min(3, (String(v).split('.')[1] || '').length);   // decimals as typed, so values show exactly
export const number = (v, d = 0) => (Math.abs(v) < 1e-9 ? 0 : Number(v)).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
