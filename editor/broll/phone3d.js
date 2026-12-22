// The 3D phone (Three.js, bundled in editor/vendor/three). One WebGL renderer is shared by every scene on the page.
import * as T from '/vendor/three/three.module.min.js';
import { canvas, alpha } from './kit.js';

let gl = null, lost = false, failed = false;
export function webglReady() {
  if (gl && !lost) return true;
  if (failed && !lost) return false;
  try {
    const c = canvas(16, 16);
    c.addEventListener('webglcontextlost', e => { e.preventDefault(); lost = true; });
    gl = new T.WebGLRenderer({ canvas: c, antialias: true, alpha: true, premultipliedAlpha: true, powerPreference: 'high-performance' });
    gl.outputColorSpace = T.SRGBColorSpace; gl.toneMapping = T.ACESFilmicToneMapping; gl.toneMappingExposure = 1.05; gl.setClearColor(0, 0);
    lost = false; failed = false;
  } catch (e) { gl = null; failed = true; }
  return !!gl;
}
export const webglLost = () => lost;
export function loseContextForTest() { if (gl) { gl.forceContextLoss(); lost = true; } }

const shape = (w, h, r) => { const s = new T.Shape(), x = -w / 2, y = -h / 2; s.moveTo(x + r, y); s.lineTo(x + w - r, y); s.absarc(x + w - r, y + r, r, -Math.PI / 2, 0); s.lineTo(x + w, y + h - r); s.absarc(x + w - r, y + h - r, r, 0, Math.PI / 2); s.lineTo(x + r, y + h); s.absarc(x + r, y + h - r, r, Math.PI / 2, Math.PI); s.lineTo(x, y + r); s.absarc(x + r, y + r, r, Math.PI, Math.PI * 1.5); return s; };
function flat(w, h, r) { const g = new T.ShapeGeometry(shape(w, h, r), 24), p = g.attributes.position, uv = g.attributes.uv; for (let i = 0; i < p.count; i++) uv.setXY(i, p.getX(i) / w + .5, p.getY(i) / h + .5); return g; }
function tex(c) { const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 8; t.generateMipmaps = true; t.minFilter = T.LinearMipmapLinearFilter; return t; }

// screen: a canvas (kept, redrawn by the caller). body: a color. W, H: the frame in design units.
export function makePhone(screen, W, H, body, accent) {
  if (!webglReady()) throw new Error('WebGL is not available');
  const junk = [], keep = x => (junk.push(x), x);
  const scene = new T.Scene(), fov = 26, dist = H / 2 / Math.tan(fov * Math.PI / 360);
  const cam = new T.PerspectiveCamera(fov, W / H, dist * .2, dist * 3); cam.position.z = dist;
  // a little studio of light panels to reflect
  const room = new T.Scene(); room.background = new T.Color('#0b0d12');
  const panel = (x, y, z, w, h, col, k) => { const m = new T.Mesh(keep(new T.PlaneGeometry(w, h)), keep(new T.MeshBasicMaterial({ color: new T.Color(col).multiplyScalar(k), side: T.DoubleSide }))); m.position.set(x, y, z); m.lookAt(0, 0, 0); room.add(m); };
  panel(-6, 5, 5, 5, 7, '#ffffff', 5); panel(7, 1, 3, 2, 9, '#ffffff', 4); panel(0, 8, 0, 9, 3, '#dfe8ff', 3); panel(5, -6, 4, 6, 2, accent, 3); panel(-7, -3, -2, 3, 6, accent, 2);
  const pm = new T.PMREMGenerator(gl), env = keep(pm.fromScene(room, 0.03)); pm.dispose(); scene.environment = env.texture;

  const h = 1000, w = 487, r = 76, d = 34, bev = 9;
  const phone = new T.Group(); scene.add(phone);
  const metal = keep(new T.MeshPhysicalMaterial({ color: body, metalness: .92, roughness: .28, clearcoat: .6, clearcoatRoughness: .2 }));
  const g = keep(new T.ExtrudeGeometry(shape(w - 2 * bev, h - 2 * bev, r - bev), { depth: d, bevelEnabled: true, bevelThickness: bev, bevelSize: bev, bevelSegments: 8, curveSegments: 32 }));
  g.translate(0, 0, -d / 2); phone.add(new T.Mesh(g, metal));
  const z = d / 2 + bev;
  const glass = new T.Mesh(keep(flat(w - 8, h - 8, r - 4)), keep(new T.MeshPhysicalMaterial({ color: '#050609', metalness: 0, roughness: .12, clearcoat: 1 }))); glass.position.z = z + .6; phone.add(glass);
  const st = keep(tex(screen)), scr = new T.Mesh(keep(flat(w - 30, h - 30, r - 15)), keep(new T.MeshBasicMaterial({ map: st, toneMapped: false }))); scr.position.z = z + 1.4; phone.add(scr);
  // soft window reflection that slides as the phone turns
  const rc = canvas(256, 512), rx = rc.getContext('2d'), gr = rx.createLinearGradient(0, 0, 256, 300);
  gr.addColorStop(.30, 'rgba(255,255,255,0)'); gr.addColorStop(.42, 'rgba(255,255,255,.16)'); gr.addColorStop(.52, 'rgba(255,255,255,.05)'); gr.addColorStop(.60, 'rgba(255,255,255,0)'); rx.fillStyle = gr; rx.fillRect(0, 0, 256, 512);
  const rt = keep(tex(rc)); rt.wrapS = T.ClampToEdgeWrapping;
  const sheen = new T.Mesh(keep(flat(w - 30, h - 30, r - 15)), keep(new T.MeshBasicMaterial({ map: rt, transparent: true, toneMapped: false, depthWrite: false }))); sheen.position.z = z + 2.2; phone.add(sheen);
  for (const [x, y, len] of [[w / 2 + 1.5, 150, 110], [-w / 2 - 1.5, 210, 70], [-w / 2 - 1.5, 115, 70]]) { const b = new T.Mesh(keep(new T.BoxGeometry(6, len, 13)), metal); b.position.set(x, y, 0); phone.add(b); }
  const sc = canvas(256, 256), sx = sc.getContext('2d'), sg = sx.createRadialGradient(128, 128, 10, 128, 128, 126);
  sg.addColorStop(0, 'rgba(0,0,0,.62)'); sg.addColorStop(.55, 'rgba(0,0,0,.34)'); sg.addColorStop(1, 'rgba(0,0,0,0)'); sx.fillStyle = sg; sx.fillRect(0, 0, 256, 256);
  const shade = new T.Mesh(keep(new T.PlaneGeometry(w * 1.75, h * 1.32)), keep(new T.MeshBasicMaterial({ map: keep(tex(sc)), transparent: true, toneMapped: false, depthWrite: false }))); scene.add(shade);
  const key = new T.DirectionalLight('#ffffff', 1.6); key.position.set(-.5, .8, 1); scene.add(key);
  const rim = new T.DirectionalLight(accent, 2.2); rim.position.set(1, -.2, .35); scene.add(rim);

  return {
    // at: { x, y (design units), h (height), ry, rx, rz, opacity }
    draw(at, pw, ph) {
      if (lost || !gl) throw new Error('The 3D view was lost');
      if (gl.domElement.width !== pw || gl.domElement.height !== ph) gl.setSize(pw, ph, false);
      const k = at.h / h; st.needsUpdate = true;
      phone.scale.setScalar(k); phone.position.set(at.x - W / 2, H / 2 - at.y, 0); phone.rotation.set(at.rx, at.ry, at.rz);
      shade.scale.setScalar(k); shade.position.set(phone.position.x + 26 * k, phone.position.y - 44 * k, -120 * k);
      rt.offset.x = at.ry * .9;
      gl.render(scene, cam);
      if (lost || gl.getContext().isContextLost()) { lost = true; throw new Error('The 3D view was lost'); }
      return gl.domElement;
    },
    dispose() { junk.forEach(x => x.dispose()); scene.clear(); room.clear(); },
  };
}
