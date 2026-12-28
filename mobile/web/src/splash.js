// While the app starts: a sheet in the colours of OpenTeX behind the white logo, folding like silk, that sweeps out along a
// diagonal when app.js says that everything is there. A script of its own, so that it is there before the app is; before
// it, the tablet's own code shows the same picture (sheet.png is its first moment). The sheet moves as the "waterPlane" of
// ShaderGradient does (github.com/ruucm/shadergradient, MIT): a plane that noise lifts, coloured by where it is and how high.
(() => {
  const SWEEP = 0.9; // seconds
  const LEAST = 1.5; // before it sweeps out, however fast the app was
  const MOST = 15; // if app.js never says anything
  const box = document.getElementById("splash");
  const canvas = box.firstElementChild;
  let ready = false;
  let sink = null;
  globalThis.opentexReady = () => {
    ready = true;
    sink?.();
  };

  // Once this is on the screen, the tablet's own picture may go.
  const shown = () =>
    requestAnimationFrame(() =>
      requestAnimationFrame(() => {
        const what = { op: "shown" };
        globalThis.webkit?.messageHandlers?.opentex?.postMessage(what);
        globalThis.opentexAndroid?.call(0, JSON.stringify(what));
      }),
    );
  // The accent's colours, if somebody has chosen another (oklch.js): nine factors for every colour of the sheet
  let tint = null;
  try {
    tint = JSON.parse(localStorage.getItem("opentex"))?.tint ?? null;
  } catch {
    // the original
  }
  if (tint?.length !== 9 || !tint.every(Number.isFinite)) tint = null;
  /** The still picture in the accent's colours */
  const recoloured = async () => {
    const sheet = new Image();
    sheet.src = "sheet.png";
    await sheet.decode();
    const c = Object.assign(document.createElement("canvas"), { width: 139, height: 199 });
    const p = c.getContext("2d");
    p.drawImage(sheet, 0, 0, c.width, c.height);
    const all = p.getImageData(0, 0, c.width, c.height);
    for (let i = 0; i < all.data.length; i += 4) {
      const [r, g, b] = all.data.subarray(i, i + 3);
      for (let k = 0; k < 3; k++) all.data[i + k] = tint[3 * k] * r + tint[3 * k + 1] * g + tint[3 * k + 2] * b;
    }
    p.putImageData(all, 0, 0);
    box.style.backgroundImage = `url(splash.svg), url(${c.toDataURL()})`;
  };
  const still = async () => {
    if (tint) await recoloured().catch(() => {});
    shown();
    box.className = "still";
    sink = () => {
      box.classList.add("gone");
      setTimeout(() => box.remove(), 450);
    };
    if (ready) sink();
    else setTimeout(() => sink(), MOST * 1000);
  };
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return still();
  const gl = canvas.getContext("webgl", { antialias: false, powerPreference: "low-power" });
  if (!gl) return still();

  const vertex = `
attribute vec2 a; // -1 to 1
uniform vec2 size;
uniform float time;
varying vec3 at;
vec4 mix4(vec4 x) { return mod((x * 34.0 + 1.0) * x, 289.0); }
vec3 slope(float h) { return normalize(vec3(mod(h, 7.0), mod(floor(h / 7.0), 7.0), mod(floor(h / 49.0), 7.0)) - 3.0 + 0.01); }
float noise(vec3 p) { // smooth, about -1 to 1
  vec3 i = mod(floor(p), 289.0), f = fract(p), u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  vec4 xy = mix4(mix4(vec4(i.x, i.x + 1.0, i.x, i.x + 1.0)) + vec4(i.y, i.y, i.y + 1.0, i.y + 1.0));
  vec4 lo = mix4(xy + i.z), hi = mix4(xy + i.z + 1.0);
  vec2 o = vec2(1.0, 0.0);
  vec4 l = vec4(dot(slope(lo.x), f), dot(slope(lo.y), f - o.xyy), dot(slope(lo.z), f - o.yxy), dot(slope(lo.w), f - o.xxy));
  vec4 h = vec4(dot(slope(hi.x), f - o.yyx), dot(slope(hi.y), f - o.xyx), dot(slope(hi.z), f - o.yxx), dot(slope(hi.w), f - o.xxx));
  vec4 z = mix(l, h, u.z);
  vec2 y = mix(z.xy, z.zw, u.y);
  return 1.7 * mix(y.x, y.y, u.x);
}
void main() {
  vec2 sheet = a * 8.0; // reaches the corners of any window, however high it folds
  at = vec3(sheet, 1.8 * noise(vec3(sheet * 0.086, 0.0) + 2.0 + time * 0.24));
  // Turned by 235 degrees, and seen from 3.9 away, 25 degrees from below.
  vec3 p = vec3(-0.5736 * at.x + 0.8192 * at.y - 0.5, -0.8192 * at.x - 0.5736 * at.y + 0.1, at.z);
  vec3 seen = vec3(-p.x, 0.9063 * p.y - 0.4226 * p.z, 3.9 + 0.4226 * p.y + 0.9063 * p.z);
  gl_Position = vec4(seen.xy * 2.4142 * vec2(size.y / size.x, 1.0), (seen.z - 0.2) * 1.02 - 0.2, seen.z);
}`;
  const shader = `
precision highp float;
uniform vec2 size;
uniform float time, level; // level: how much of the window the sheet covers, 0 to 1
uniform sampler2D logo;
uniform mat3 tint;
varying vec3 at;
float some(vec2 n) { return fract(sin(dot(n, vec2(12.9898, 78.233))) * 43758.5453); }
void main() {
  float unit = min(size.x, size.y);
  vec2 p = vec2(size.x - gl_FragCoord.x, gl_FragCoord.y) / unit, all = size / unit; // from the lower right corner
  float inside = mix(-0.01, all.x + all.y + 0.01, level) - p.x - p.y; // a straight diagonal
  float there = smoothstep(-0.75, 0.75, inside * unit);
  if (there == 0.0) discard;
  const vec3 purple = vec3(0.443, 0.275, 0.898), blue = vec3(0.361, 0.820, 0.965), deep = vec3(0.14, 0.05, 0.46);
  vec3 colour = mix(blue, purple, smoothstep(-3.0, 3.0, at.x));
  colour = mix(colour, deep, clamp(at.z, -0.25, 0.9));
  colour = clamp(tint * colour, 0.0, 1.0);
  colour += (some(gl_FragCoord.xy) - 0.5) / 255.0;
  // The lower right corner of a page of 768 by 1056, as large as fits.
  float scale = min(size.x / 768.0, size.y / 1056.0);
  vec2 l = vec2(1.0 - (size.x - gl_FragCoord.x) / (540.0 * scale), gl_FragCoord.y / (384.0 * scale));
  if (l.x > 0.0 && l.y < 1.0) colour = mix(colour, vec3(1.0), texture2D(logo, l).a);
  gl_FragColor = vec4(colour * there, there);
}`;
  const part = (type, text) => {
    const s = gl.createShader(type);
    gl.shaderSource(s, text);
    gl.compileShader(s);
    return s;
  };
  const program = gl.createProgram();
  gl.attachShader(program, part(gl.VERTEX_SHADER, vertex));
  gl.attachShader(program, part(gl.FRAGMENT_SHADER, shader));
  gl.bindAttribLocation(program, 0, "a");
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return still();
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  const strips = []; // the sheet, in rows that are joined by triangles without an area
  const N = 120;
  for (let y = 0; y < N; y++)
    for (let x = 0; x <= N; x++) {
      const [left, low, high] = [(2 * x) / N - 1, (2 * y) / N - 1, (2 * y + 2) / N - 1];
      if (x === 0) strips.push(left, low);
      strips.push(left, low, left, high);
      if (x === N) strips.push(left, high);
    }
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(strips), gl.STATIC_DRAW);
  gl.enable(gl.DEPTH_TEST);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  const [size, time, level] = ["size", "time", "level"].map((n) => gl.getUniformLocation(program, n));

  gl.uniformMatrix3fv(gl.getUniformLocation(program, "tint"), false, tint ? [0, 3, 6, 1, 4, 7, 2, 5, 8].map((i) => tint[i]) : [1, 0, 0, 0, 1, 0, 0, 0, 1]); // column by column

  let now = 0; // seconds of the animation: it waits when the app keeps the tablet busy, rather than jump
  let before = null;
  let leaving = null; // since when
  const smooth = (x) => x * x * (3 - 2 * x);
  const end = () => {
    box.remove();
    gl.getExtension("WEBGL_lose_context")?.loseContext();
  };
  const frame = (at) => {
    if (!box.isConnected) return;
    now += before === null ? 0 : Math.min((at - before) / 1000, 0.034);
    if (before === null) shown();
    before = at;
    if (leaving === null && ((ready && now > LEAST) || now > MOST)) {
      leaving = now;
      box.className = "gone";
    }
    if (leaving !== null && now - leaving >= SWEEP) return end();
    const up = leaving === null ? 1 : smooth(1 - (now - leaving) / SWEEP);
    const sharp = Math.min(devicePixelRatio, 2);
    const [w, h] = [Math.round(box.clientWidth * sharp), Math.round(box.clientHeight * sharp)];
    if (canvas.width !== w || canvas.height !== h) {
      [canvas.width, canvas.height] = [w, h];
      gl.viewport(0, 0, w, h);
      gl.uniform2f(size, w, h);
    }
    gl.uniform1f(time, now);
    gl.uniform1f(level, up);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, strips.length / 2);
    requestAnimationFrame(frame);
  };
  canvas.addEventListener("webglcontextlost", () => box.remove());
  const logo = new Image();
  logo.onload = () => {
    const flat = document.createElement("canvas");
    [flat.width, flat.height] = [1620, 1152];
    flat.getContext("2d").drawImage(logo, 0, 0, flat.width, flat.height);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, flat);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    requestAnimationFrame(frame);
  };
  logo.onerror = still;
  logo.src = "splash.svg";
})();
