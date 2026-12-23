// The studio's side of Render Lab: hands a clip to the sealed frame and gets pictures back. Nothing a clip sends is trusted:
// only pictures of the expected size and short error texts are used.
const START = 25000, FRAME = 8000, AHEAD = 5;
let frame = null, assets = null, count = 0;
const texts = u => fetch(u).then(r => { if (!r.ok) throw new Error('The Render Lab files didn\'t load. Reload the page.'); return r.text(); });
const fontData = new Map();
const font = f => { if (!/^[\w-]+\.ttf$/.test(f)) f = 'Poppins-Bold.ttf'; if (!fontData.has(f)) fontData.set(f, fetch('/fonts/' + f).then(r => r.ok ? r.arrayBuffer() : fetch('/fonts/Poppins-Bold.ttf').then(x => x.arrayBuffer()))); return fontData.get(f); };

export function webgl() {
  try { const g = document.createElement('canvas').getContext('webgl2'); g?.getExtension('WEBGL_lose_context')?.loseContext(); return !!g; } catch { return false; }
}
function open() {
  return frame = frame || (async () => {
    assets = assets || await Promise.all([texts('/vendor/three/three.module.min.js'), texts('/lab/worker.js')]);
    const f = document.createElement('iframe'); f.setAttribute('sandbox', 'allow-scripts'); f.setAttribute('aria-hidden', 'true'); f.tabIndex = -1; f.src = '/lab/player.html';
    f.style.cssText = 'position:fixed;width:2px;height:2px;right:0;bottom:0;border:0;opacity:0;pointer-events:none';
    await new Promise((ok, no) => {
      const t = setTimeout(() => no(new Error('The Render Lab player didn\'t start.')), 15000);
      addEventListener('message', function on(e) { if (e.source !== f.contentWindow) return; removeEventListener('message', on); clearTimeout(t); ok(); });
      document.body.append(f);
    });
    f.contentWindow.postMessage({ worker: assets[1] }, '*'); return f;
  })().catch(e => { frame = null; throw e; });
}

// clip: { code, seconds, clear, seed, colors, fonts: { title, body } } · out: { canvas, w, h, fps, frames, box }
export async function prepare(clip, out) {
  const f = await open(), id = ++count, box = out.box || { x: .5, y: .5, scale: 1 }, w = Math.max(2, Math.round(out.w * box.scale)), h = Math.max(2, Math.round(out.h * box.scale));
  const [title, body] = await Promise.all([font(clip.fonts.title), font(clip.fonts.body)]);
  const { port1: port, port2 } = new MessageChannel(), have = new Map(), asked = new Set(); let waiting = [], dead = null, timer = 0, on = -1;
  const stop = () => { clearTimeout(timer); removeEventListener('message', broke); f.contentWindow?.postMessage({ stop: id }, '*'); port.close(); have.forEach(b => b.close()); have.clear(); };
  const fail = e => { if (dead) return; dead = e instanceof Error ? e : new Error(e); stop(); waiting.forEach(x => x.no(dead)); waiting = []; };
  const watch = ms => { clearTimeout(timer); timer = setTimeout(() => fail('This clip is too heavy: it took too long to draw.'), ms); };
  const broke = e => { if (e.source === f.contentWindow && e.data && e.data.failed === id) fail(String(e.data.error).slice(0, 700)); }; addEventListener('message', broke);
  await new Promise((ok, no) => {
    waiting.push({ no }); watch(START);
    port.onmessage = ({ data: m }) => {
      if (dead) return m && m.b instanceof ImageBitmap && m.b.close();
      if (m && m.ready === true) { clearTimeout(timer); waiting = []; ok(); }
      else if (m && typeof m.error === 'string') fail(m.error.slice(0, 700));
      else if (m && asked.has(m.n) && m.b instanceof ImageBitmap && m.b.width === w && m.b.height === h) {
        asked.delete(m.n); have.get(m.n)?.close(); have.set(m.n, m.b); asked.size ? watch(FRAME) : clearTimeout(timer);
        waiting = waiting.filter(x => x.n !== m.n || void x.ok());
      }
    };
    f.contentWindow.postMessage({ start: id, three: assets[0], code: clip.code, fonts: [{ name: 'clip-title', data: title }, { name: 'clip-body', data: body }],
      o: { w, h, seconds: clip.seconds, clear: !!clip.clear, seed: clip.seed || 1, colors: { ...clip.colors } } }, '*', [port2]);
  });
  const cv = out.canvas; cv.width = out.w; cv.height = out.h; const c = cv.getContext('2d', { willReadFrequently: !!out.read });
  const ask = n => { if (n < 0 || n >= out.frames || have.has(n) || asked.has(n)) return; if (!asked.size) watch(FRAME); asked.add(n); port.postMessage({ n, t: n / out.fps }); };
  const paint = n => { c.clearRect(0, 0, out.w, out.h); c.drawImage(have.get(n), Math.round(box.x * out.w - w / 2), Math.round(box.y * out.h - h / 2)); };
  const forget = n => { for (const [k, b] of have) if (k < n || k > n + AHEAD + 2) { b.close(); have.delete(k); } };
  return {
    // live: draws the frame if it's here, else the nearest one before it; asks for the next few. Returns the frame now on the canvas (-1: none yet)
    show(n) {
      if (dead) throw dead; const best = have.has(n) ? n : Math.max(-1, ...[...have.keys()].filter(k => k < n && k > n - 6));
      if (asked.size < AHEAD) for (let i = n; i <= n + AHEAD; i++) ask(i);
      if (best < 0) return on; if (best !== on) { paint(best); on = best; } forget(best); return on;
    },
    async drawFrame(n) {   // exact: for exports and checks
      if (dead) throw dead; ask(n); for (let i = 1; i < 4; i++) if (out.read) ask(n + i);
      if (!have.has(n)) await new Promise((ok, no) => waiting.push({ n, ok, no }));
      paint(n); on = n; forget(n + (out.read ? 1 : 0));
    },
    get dead() { return dead; },
    dispose() { fail('closed'); },
  };
}

// Is a new clip fit to use? Drawn small, in every shape. Throws with a sentence the AI can act on.
export async function check(clip, shapes) {
  let main = null;
  for (const [i, [w, h]] of shapes.entries()) {
    const k = 270 / Math.min(w, h), cv = document.createElement('canvas'), fps = 30, frames = Math.round(clip.seconds * fps), W = Math.round(w * k), H = Math.round(h * k);
    const s = await prepare(clip, { canvas: cv, w: W, h: H, fps, frames });
    try {
      const c = cv.getContext('2d'), take = async n => { await s.drawFrame(n); return c.getImageData(0, 0, W, H).data; };
      const differ = (a, b) => { let n = 0; for (let j = 0; j < a.length; j += 4) if (Math.abs(a[j] - b[j]) + Math.abs(a[j + 1] - b[j + 1]) + Math.abs(a[j + 2] - b[j + 2]) + Math.abs(a[j + 3] - b[j + 3]) > 24) n++; return n / (a.length / 4); };
      const mid = Math.round(frames * .55), a = await take(mid), at = `in the ${w}x${h} shape`;
      let lo = 765, hi = 0, seen = 0; for (let j = 0; j < a.length; j += 4) if (a[j + 3] > 20) { seen++; const v = a[j] + a[j + 1] + a[j + 2]; lo = Math.min(lo, v); hi = Math.max(hi, v); }
      if (seen < a.length / 4 * .002 || (!clip.clear && hi - lo < 24)) throw new Error(`Nothing can be seen halfway through ${at}: check the positions, the lights and the camera.`);
      if (clip.clear && seen > a.length / 4 * .97) throw new Error(`The background must stay see-through, but the clip covers the whole picture ${at}.`);
      if (i === 0) {
        const quarters = []; for (const p of [.08, .3, .8, .97]) quarters.push(await take(Math.round((frames - 1) * p)));
        if (Math.max(...quarters.map(q => differ(q, a))) < .002) throw new Error('Nothing moves: the picture is the same from start to end.');
        const again = await take(mid); if (differ(again, a) > .01) throw new Error('The picture at a given time depends on what was drawn before. The update function must work everything out from t alone, because frames are drawn in any order.');
        await s.drawFrame(mid); main = document.createElement('canvas'); const m = 320 / Math.max(W, H); main.width = W * m; main.height = H * m; const x = main.getContext('2d'); x.fillStyle = clip.clear ? '#2a2d33' : '#000'; x.fillRect(0, 0, main.width, main.height); x.drawImage(cv, 0, 0, main.width, main.height);
      }
    } finally { s.dispose(); }
  }
  return main.toDataURL('image/jpeg', .85);
}
