// While the app starts: lava in the colours of OpenTeX rises, uncovers the white logo on the white page, flows on, and
// sinks back when app.js says that everything is there. A script of its own, so that it is there before the app is.
(() => {
  const RISE = 0.9; // seconds
  const LEAST = 1.5; // before it sinks, however fast the app was
  const MOST = 15; // if app.js never says anything
  const box = document.getElementById("splash");
  const canvas = box.firstElementChild;
  let ready = false;
  let sink = null;
  globalThis.opentexReady = () => {
    ready = true;
    sink?.();
  };

  const still = () => {
    box.className = "still";
    sink = () => {
      box.classList.add("gone");
      setTimeout(() => box.remove(), 450);
    };
    if (ready) sink();
    else setTimeout(() => sink(), MOST * 1000);
  };
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return still();
  const gl = canvas.getContext("webgl", { antialias: false, depth: false, powerPreference: "low-power" });
  if (!gl) return still();

  const shader = `
precision highp float;
uniform vec2 size;
uniform float time, level; // level: how far the lava has risen, 0 to 1
uniform sampler2D logo;
float some(float n) { return fract(sin(n * 12.9898) * 43758.5453); }
float join(float a, float b, float k) { float h = max(k - abs(a - b), 0.0) / k; return min(a, b) - h * h * k * 0.25; }
void main() {
  float unit = min(size.x, size.y);
  vec2 p = gl_FragCoord.xy / unit, all = size / unit;
  // The surface, with drops that hurry ahead and melt into it.
  float top = mix(-0.75, all.y + 0.15, level);
  float d = p.y - top - 0.05 * sin(p.x * 3.1 + time * 1.7) - 0.03 * sin(p.x * 6.7 - time * 2.3);
  for (float i = 0.0; i < 7.0; i++) {
    vec2 c = vec2(all.x * (i + 0.2 + 0.6 * some(i + 1.0)) / 7.0 + 0.04 * sin(time * 1.3 + i * 2.0), top + 0.04 + 0.42 * some(i + 9.0) + 0.04 * sin(time * 2.0 + i));
    d = join(d, length((p - c) * vec2(1.0, 0.85)) - (0.06 + 0.08 * some(i + 4.0)), 0.2);
  }
  float there = smoothstep(0.75, -0.75, d * unit);
  if (there == 0.0) { gl_FragColor = vec4(0.0); return; }
  // The gradient of the design, which the bubbles inside push around.
  vec2 at = gl_FragCoord.xy / size;
  float shade = 0.916 * at.x + 0.465 * (1.0 - at.y) - 0.03;
  float light = 0.0, dark = 0.0;
  for (float i = 0.0; i < 8.0; i++) {
    float speed = 0.16 + 0.14 * some(i + 20.0), phase = some(i + 30.0) * 6.28;
    vec2 c = vec2(all.x * (0.5 + 0.5 * sin(time * speed * 1.7 + phase * 3.0)), all.y * (0.5 + 0.62 * sin(time * speed * 3.2 + phase)));
    vec2 to = p - c;
    float r = 0.13 + 0.12 * some(i + 40.0), near = r * r / (dot(to, to) + 0.002);
    if (mod(i, 2.0) < 0.5) light += near; else dark += near;
  }
  float grown = smoothstep(0.2, 1.6, time);
  shade += grown * (0.55 * smoothstep(0.55, 1.4, dark) - 0.5 * smoothstep(0.55, 1.4, light));
  vec3 colour = mix(vec3(0.361, 0.820, 0.965), vec3(0.443, 0.275, 0.898), clamp(shade, 0.0, 1.0));
  colour += (some(dot(gl_FragCoord.xy, vec2(0.071, 0.113))) - 0.5) / 255.0;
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
  gl.attachShader(program, part(gl.VERTEX_SHADER, "attribute vec2 a; void main() { gl_Position = vec4(a, 0.0, 1.0); }"));
  gl.attachShader(program, part(gl.FRAGMENT_SHADER, shader));
  gl.bindAttribLocation(program, 0, "a");
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return still();
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  const [size, time, level] = ["size", "time", "level"].map((n) => gl.getUniformLocation(program, n));

  let now = 0; // seconds of the animation: it waits when the app keeps the tablet busy, rather than jump
  let before = null;
  let sinking = null; // since when
  const smooth = (x) => x * x * (3 - 2 * x);
  const end = () => {
    box.remove();
    gl.getExtension("WEBGL_lose_context")?.loseContext();
  };
  const frame = (at) => {
    if (!box.isConnected) return;
    now += before === null ? 0 : Math.min((at - before) / 1000, 0.034);
    before = at;
    if (sinking === null && ((ready && now > LEAST) || now > MOST)) {
      sinking = now;
      box.className = "full gone";
    }
    const up = sinking === null ? smooth(Math.min(now / RISE, 1)) : smooth(1 - (now - sinking) / RISE);
    if (sinking !== null && now - sinking >= RISE) return end();
    const sharp = Math.min(devicePixelRatio, 2);
    const [w, h] = [Math.round(box.clientWidth * sharp), Math.round(box.clientHeight * sharp)];
    if (canvas.width !== w || canvas.height !== h) {
      [canvas.width, canvas.height] = [w, h];
      gl.viewport(0, 0, w, h);
      gl.uniform2f(size, w, h);
    }
    gl.uniform1f(time, now);
    gl.uniform1f(level, up);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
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
