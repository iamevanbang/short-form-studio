// Runs the gl-transitions collection's shaders (third_party/gl-transitions, MIT) on two pictures, for the live view, the little
// pictures in the panel and the clips a render needs. The shaders follow https://github.com/gl-transitions/gl-transitions: this
// file is our own small runner for them.
const VERT = 'attribute vec2 p; varying vec2 _uv; void main() { _uv = p * .5 + .5; gl_Position = vec4(p, 0., 1.); }';
const head = `precision highp float; precision highp int; varying vec2 _uv; uniform sampler2D _from, _to; uniform float progress, ratio;
vec4 getFromColor(vec2 uv) { return texture2D(_from, vec2(uv.x, 1. - uv.y)); }
vec4 getToColor(vec2 uv) { return texture2D(_to, vec2(uv.x, 1. - uv.y)); }
`;
const tail = '\nvoid main() { gl_FragColor = vec4(transition(_uv).rgb, 1.); }';

// each setting's own default is written beside it in the shader:  uniform float blur; // = 0.4
function defaults(code) {
  const out = {};
  for (const m of code.matchAll(/^\s*uniform\s+(\w+)\s+(\w+)\s*(?:;\s*\/\/\s*=\s*|\/\*\s*=\s*)([^;*\n]+)/gm)) {
    const [, type, name, raw] = m, size = { vec2: 2, vec3: 3, vec4: 4, ivec2: 2 }[type];
    const nums = (raw.replace(/i?vec\d/g, '').match(/-?\d*\.?\d+(?:e-?\d+)?/gi) || []).map(Number);
    out[name] = { type, value: type === 'bool' ? /true/.test(raw) : size ? (nums.length >= size ? nums.slice(0, size) : Array(size).fill(nums[0])) : nums[0] };
  }
  return out;
}

export function mixer(code) {   // code: { file name: shader }
  const cv = document.createElement('canvas'), gl = cv.getContext('webgl', { alpha: false, antialias: false, preserveDrawingBuffer: true });
  if (!gl) return null;
  const progs = {}, shader = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(s)); return s; };
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const tex = [0, 1].map(i => { gl.activeTexture(gl.TEXTURE0 + i); const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
    for (const [k, v] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, k, v); return t; });
  function program(file) {
    if (progs[file]) return progs[file];
    const p = gl.createProgram(); gl.attachShader(p, shader(gl.VERTEX_SHADER, VERT)); gl.attachShader(p, shader(gl.FRAGMENT_SHADER, head + code[file] + tail));
    gl.bindAttribLocation(p, 0, 'p'); gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS) && !gl.isContextLost()) throw new Error(gl.getProgramInfoLog(p));
    return progs[file] = { p, defs: defaults(code[file]) };
  }
  let shown = [];
  return {
    canvas: cv, lost: () => gl.isContextLost(),
    draw(file, params, from, to, progress, w, h) {
      if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
      const { p, defs } = program(file), at = n => gl.getUniformLocation(p, n);
      gl.viewport(0, 0, w, h); gl.useProgram(p); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
      [from, to].forEach((pic, i) => { if (shown[i] === pic) return; gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, tex[i]); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, pic); shown[i] = pic; });
      gl.uniform1i(at('_from'), 0); gl.uniform1i(at('_to'), 1); gl.uniform1f(at('progress'), progress); gl.uniform1f(at('ratio'), w / h);
      for (const [name, d] of Object.entries(defs)) {
        const v = params?.[name] ?? d.value, u = at(name); if (!u) continue;
        if (d.type === 'float') gl.uniform1f(u, v); else if (d.type === 'int') gl.uniform1i(u, v); else if (d.type === 'bool') gl.uniform1i(u, v ? 1 : 0);
        else if (d.type === 'ivec2') gl.uniform2iv(u, v); else gl[`uniform${v.length}fv`](u, v);
      }
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      return cv;
    },
    forget() { shown = []; },   // the pictures were thrown away
  };
}
