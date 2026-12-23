// Draws one Render Lab clip. The clip is program code that the person's own AI wrote, so this runs in a worker inside a
// sandboxed frame (player.html): no page, no network, no files, no storage, no studio. It gets Three.js, a size and a time,
// and hands back pictures. The page stops the whole worker when a clip hangs.
let port, draw, canvas, info, now = 0;
const say = (m, move) => port.postMessage(m, move || []);
const why = e => String(e && e.message || e || 'unknown error').slice(0, 600) + (/\d+:\d+/.exec(String(e && e.stack || '').split('\n').find(l => l.includes('blob:')) || '') || []).slice(0, 1).map(x => ` (line ${x.split(':')[0]} of the clip)`).join('');
const mod = src => import(URL.createObjectURL(new Blob([src], { type: 'text/javascript' })));

self.onmessage = async e => {
  self.onmessage = null; port = e.ports[0]; const { three, code, fonts, o } = e.data; info = o;
  self.onunhandledrejection = x => say({ error: why(x.reason) });
  try {
    for (const f of fonts) { const face = new FontFace(f.name, f.data); await face.load(); self.fonts.add(face); }
    // the same frame must always look the same: no real clock, no real randomness
    let seed = o.seed >>> 0 || 1;
    const rand = () => { seed = (seed + 0x6D2B79F5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
    Math.random = rand; Date.now = () => Math.round(now * 1000); performance.now = () => now * 1000;
    const T = await mod(three);
    canvas = new OffscreenCanvas(o.w, o.h);
    canvas.addEventListener('webglcontextlost', () => say({ error: 'lost' }));
    const renderer = new T.WebGLRenderer({ canvas, alpha: true, antialias: true, premultipliedAlpha: true });
    renderer.setPixelRatio(1); renderer.setSize(o.w, o.h, false); renderer.setClearColor(0, 0);
    renderer.shadowMap.enabled = true; renderer.shadowMap.type = T.PCFSoftShadowMap;
    const scene = new T.Scene(), short = Math.min(o.w, o.h), width = 10 * o.w / short, height = 10 * o.h / short;
    const camera = new T.PerspectiveCamera(30, o.w / o.h, .1, 500); camera.position.set(0, 0, height / 2 / Math.tan(Math.PI / 12));
    scene.environment = room(T, renderer); scene.environmentIntensity = .7;
    const make = (await mod(code)).default;
    if (typeof make !== 'function') throw new Error('The code has no "export default function".');
    const kit = tools(T, short, o);
    const out = await make({ THREE: T, scene, camera, renderer, width, height, seconds: o.seconds, clear: o.clear, colors: o.colors, rand, ...kit });
    const update = typeof out === 'function' ? out : out && out.update;
    if (typeof update !== 'function') throw new Error('The function has to return an update function: t => { ... }.');
    if (o.clear) scene.background = null; else if (!scene.background) scene.background = new T.Color(o.colors.paper);
    draw = t => { now = t; update(t); renderer.render(scene, out.camera && out.camera.isCamera ? out.camera : camera); };
    port.onmessage = m => {
      try { draw(m.data.t); const b = canvas.transferToImageBitmap(); say({ n: m.data.n, b }, [b]); }
      catch (x) { say({ error: why(x) }); }
    };
    say({ ready: true });
  } catch (x) { say({ error: why(x) }); }
};

// a soft studio around the scene, so metal, glass and glossy plastic have something to reflect
function room(T, renderer) {
  const s = new T.Scene(), box = new T.BoxGeometry(), pm = new T.PMREMGenerator(renderer);
  s.add(new T.Mesh(box, new T.MeshBasicMaterial({ color: 0x23262c, side: T.BackSide }))); s.children[0].scale.set(20, 14, 20);
  for (const [x, y, z, w, h, d, l] of [[0, 6.8, 0, 9, .1, 9, 9], [-9.8, 1, 2, .1, 7, 5, 6], [9.8, 2, -3, .1, 6, 4, 4], [0, 1, 9.8, 7, 4, .1, 3]]) {
    const m = new T.Mesh(box, new T.MeshBasicMaterial({ color: new T.Color(l, l, l) })); m.position.set(x, y, z); m.scale.set(w, h, d); s.add(m);
  }
  const t = pm.fromScene(s, .04).texture; pm.dispose(); return t;
}

function tools(T, short, o) {
  const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v)), lerp = (a, b, p) => a + (b - a) * p, px = Math.max(48, short / 10);   // px: canvas pixels for one unit
  const ease = {
    linear: p => p, in: p => p ** 3, out: p => 1 - (1 - p) ** 3, inOut: p => p < .5 ? 4 * p ** 3 : 1 - (2 - 2 * p) ** 3 / 2,
    back: p => 1 + 2.7 * (p - 1) ** 3 + 1.7 * (p - 1) ** 2, elastic: p => p <= 0 ? 0 : p >= 1 ? 1 : 2 ** (-10 * p) * Math.sin((p * 10 - .75) * 2.0944) + 1,
    bounce: p => { const n = 7.5625, d = 2.75; return p < 1 / d ? n * p * p : p < 2 / d ? n * (p -= 1.5 / d) * p + .75 : p < 2.5 / d ? n * (p -= 2.25 / d) * p + .9375 : n * (p -= 2.625 / d) * p + .984375; },
  };
  const step = (t, a, b, e = 'out') => (ease[e] || ease.out)(clamp((t - a) / Math.max(1e-6, b - a)));
  function picture(w, h, paint, scale = 1.5) {   // a texture you paint with canvas 2D, in the scene's units
    const k = Math.min(px * scale, 4096 / Math.max(w, h)), c = new OffscreenCanvas(Math.max(2, Math.ceil(w * k)), Math.max(2, Math.ceil(h * k))), x = c.getContext('2d'), tex = new T.CanvasTexture(c);
    tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = 8;
    tex.repaint = f => { x.setTransform(1, 0, 0, 1, 0, 0); x.clearRect(0, 0, c.width, c.height); x.setTransform(k, 0, 0, k, 0, 0); f(x, w, h); tex.needsUpdate = true; };
    if (paint) tex.repaint(paint); return tex;
  }
  const meter = new OffscreenCanvas(8, 8).getContext('2d');
  function text(str, { size = 1, color = o.colors.ink, font = 'title', maxWidth = 0, align = 'center', lineHeight = 1.15, italic = false, spacing = 0, gradient = null, outline = null, outlineWidth = .08 } = {}) {
    const face = `"${font === 'body' ? 'clip-body' : 'clip-title'}", sans-serif`, slant = italic ? 'italic ' : '', set = (x, n) => { x.font = `${slant}${n}px ${face}`; x.letterSpacing = `${spacing * n}px`; }, wide = s => { set(meter, 100); return meter.measureText(s).width / 100 * size; }, edge = size * (.15 + (outline ? outlineWidth : 0) + (italic ? .12 : 0));
    const lay = s => String(s).split('\n').flatMap(l => { if (!maxWidth) return [l]; const out = []; let cur = ''; for (const w of l.split(/\s+/)) { const n = cur ? cur + ' ' + w : w; if (cur && wide(n) > maxWidth) { out.push(cur); cur = w; } else cur = n; } return [...out, cur]; });
    const mat = new T.MeshBasicMaterial({ transparent: true, depthWrite: false, toneMapped: false }), mesh = new T.Mesh(new T.PlaneGeometry(1, 1), mat); let last = null;
    mesh.setText = (s, c = color) => {
      if (last === s + '|' + c) return mesh; last = s + '|' + c;
      const lines = lay(s), w = Math.max(.05, ...lines.map(wide)) + edge * 2, h = lines.length * lineHeight * size + edge * 2;
      mat.map?.dispose(); mat.map = picture(w, h, x => { set(x, size); x.textAlign = align; x.textBaseline = 'middle'; x.lineJoin = 'round';
        lines.forEach((l, i) => {
          const at = align === 'left' ? edge : align === 'right' ? w - edge : w / 2, y = (i + .5) * size * lineHeight + edge;
          if (outline) { x.strokeStyle = outline; x.lineWidth = outlineWidth * size * 2; x.strokeText(l, at, y); }
          if (gradient) { const g = x.createLinearGradient(0, y - size * .42, 0, y + size * .42); gradient.forEach((k, n) => g.addColorStop(n / Math.max(1, gradient.length - 1), k)); x.fillStyle = g; } else x.fillStyle = c;
          x.fillText(l, at, y);
        }); }); mat.needsUpdate = true;
      mesh.geometry.dispose(); mesh.geometry = new T.PlaneGeometry(w, h); mesh.size = { w, h }; return mesh;
    };
    return mesh.setText(str);
  }
  function rounded(w, h, depth = .2, r = .2, bevel = .03) {   // a rounded slab, centered
    r = Math.min(r, w / 2 - 1e-3, h / 2 - 1e-3); const s = new T.Shape(), x = -w / 2, y = -h / 2, b = Math.min(bevel, depth / 2 - 1e-3);
    s.moveTo(x + r, y); s.lineTo(x + w - r, y); s.absarc(x + w - r, y + r, r, -Math.PI / 2, 0); s.lineTo(x + w, y + h - r); s.absarc(x + w - r, y + h - r, r, 0, Math.PI / 2);
    s.lineTo(x + r, y + h); s.absarc(x + r, y + h - r, r, Math.PI / 2, Math.PI); s.lineTo(x, y + r); s.absarc(x + r, y + r, r, Math.PI, Math.PI * 1.5);
    const g = new T.ExtrudeGeometry(s, { depth: Math.max(.001, depth - 2 * Math.max(0, b)), bevelEnabled: b > 0, bevelSize: b, bevelThickness: b, bevelOffset: -b, bevelSegments: 4, curveSegments: 20 }); g.center(); return g;
  }
  function plate(w, h, depth = .3, { cut = 0, lean = 0, bevel = .03, corners = 'all' } = {}) {   // an angular slab, centered: corners cut off by `cut`, leaning right by `lean`
    const s = new T.Shape(), x = w / 2, y = h / 2, k = Math.min(cut, w / 2 - 1e-3, h / 2 - 1e-3), L = v => v / h * lean, b = Math.max(0, Math.min(bevel, depth / 2 - 1e-3)), on = c => corners === 'all' || (corners === 'diagonal' && c % 2 === 0);
    const pts = []; [[-x, -y, 0, 1, 1, 0], [x, -y, -1, 0, 0, 1], [x, y, 0, -1, -1, 0], [-x, y, 1, 0, 0, -1]].forEach(([a, c, i, j, m, n], q) => { const z = on(q) ? k : 0; if (z > 0) pts.push([a + i * z, c + j * z], [a + m * z, c + n * z]); else pts.push([a, c]); });
    pts.forEach(([a, c], i) => i ? s.lineTo(a + L(c), c) : s.moveTo(a + L(c), c)); s.closePath();
    const g = new T.ExtrudeGeometry(s, { depth: Math.max(.001, depth - 2 * b), bevelEnabled: b > 0, bevelSize: b, bevelThickness: b, bevelOffset: -b, bevelSegments: 3 }); g.center(); g.userData.outline = pts.map(([a, c]) => new T.Vector3(a + L(c), c, 0)); return g;
  }
  let soft = null;   // a round soft dot, white: tint it with the material's color, use AdditiveBlending for glows and particles
  const dot = () => soft = soft || picture(2, 2, x => { const g = x.createRadialGradient(1, 1, 0, 1, 1, 1); g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(.25, 'rgba(255,255,255,.55)'); g.addColorStop(.6, 'rgba(255,255,255,.12)'); g.addColorStop(1, 'rgba(255,255,255,0)'); x.fillStyle = g; x.fillRect(0, 0, 2, 2); }, 1);
  return { ease, step, clamp, lerp, picture, text, rounded, plate, dot };
}
