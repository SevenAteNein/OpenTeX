// Colours by lightness, chroma, and hue as the eye sees them, in bins to choose from, and the gradient that goes with an
// accent. As the desktop app's core/oklch.py; both have to say the same about tests/oklch.json.
export const LEVELS = Array.from({ length: 13 }, (_, i) => Math.round(30 + 5 * i) / 100);
export const HUES = Array.from({ length: 24 }, (_, i) => 15 * i);
export const CHROMAS = [0.28, 0.24, 0.2, 0.16, 0.12, 0.08, 0.04];
export const ACCENT = "#8b7cf6";
const GRADIENT = ["#5cd1f6", "#7146e5", "#240d75"];

const parts = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
const linear = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const curved = (c) => (c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055);
function rgb(l, chroma, hue) {
  const [a, b] = [chroma * Math.cos((hue * Math.PI) / 180), chroma * Math.sin((hue * Math.PI) / 180)];
  const x = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const y = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const z = (l - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [
    4.0767416621 * x - 3.3077115913 * y + 0.2309699292 * z,
    -1.2684380046 * x + 2.6097574011 * y - 0.3413193965 * z,
    -0.0041960863 * x - 0.7034186147 * y + 1.707614701 * z,
  ];
}
/** Whether screens can show it */
export const shown = (l, chroma, hue) => rgb(l, chroma, hue).every((c) => c >= -0.0005 && c <= 1.0005);
/** The colour, or the strongest that there is of its lightness and hue */
export function toHex(l, chroma, hue) {
  if (!shown(l, chroma, hue)) {
    let [low, high] = [0, chroma];
    for (let i = 0; i < 20; i++) {
      const mid = (low + high) / 2;
      if (shown(l, mid, hue)) low = mid;
      else high = mid;
    }
    chroma = low;
  }
  const two = (c) => Math.floor(255 * curved(Math.min(1, Math.max(0, c))) + 0.5).toString(16).padStart(2, "0");
  return `#${rgb(l, chroma, hue).map(two).join("")}`;
}
export function fromHex(hex) {
  const [r, g, b] = parts(hex).map(linear);
  const x = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const y = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const z = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  const [u, v] = [1.9779984951 * x - 2.428592205 * y + 0.4505937099 * z, 0.0259040371 * x + 0.7827717662 * y - 0.808675766 * z];
  return [0.2104542553 * x + 0.793617785 * y - 0.0040720468 * z, Math.hypot(u, v), ((Math.atan2(v, u) * 180) / Math.PI + 360) % 360];
}
const least = (list, far) => list.reduce((best, x) => (far(x) < far(best) ? x : best));
/** The bin of a colour: its place in LEVELS, in CHROMAS (one more for gray), and in HUES */
export function nearest(hex) {
  const [l, chroma, hue] = fromHex(hex);
  const level = least([...LEVELS.keys()], (i) => Math.abs(LEVELS[i] - l));
  const col = Math.round(hue / 15) % HUES.length;
  const rows = [...CHROMAS.keys()].filter((i) => shown(LEVELS[level], CHROMAS[i], HUES[col]));
  const row = least([...rows, CHROMAS.length], (i) => Math.abs((CHROMAS[i] ?? 0) - chroma));
  return [level, row, row < CHROMAS.length ? col : 0];
}
/** OpenTeX's gradient for another accent: its colours are as far from each other as in the original. */
export function gradient(accent) {
  if (!accent || accent.toLowerCase() === ACCENT) return GRADIENT;
  const [[l0, c0, h0], [l, chroma, hue]] = [fromHex(ACCENT), fromHex(accent)];
  const bounds = [[0.6, 0.86], [0.36, 0.6], [0.16, 0.34]];
  return GRADIENT.map((of, i) => {
    const [gl, gc, gh] = fromHex(of);
    return toHex(Math.min(bounds[i][1], Math.max(bounds[i][0], gl + 0.5 * (l - l0))), (gc * chroma) / c0, (gh + hue - h0 + 360) % 360);
  });
}
/** What turns every colour of the original gradient into that of another accent: nine factors, row by row. Every colour of
 * the splash is a mixture of the three, so this is all it takes. */
export function tint(accent) {
  const [a, b, c] = GRADIENT.map(parts);
  const cross = (u, v) => [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
  const all = a[0] * cross(b, c)[0] + a[1] * cross(b, c)[1] + a[2] * cross(b, c)[2];
  const back = [cross(b, c), cross(c, a), cross(a, b)]; // how much of each of the three, times `all`
  const to = gradient(accent).map(parts);
  return [0, 1, 2].flatMap((row) => [0, 1, 2].map((col) => to.reduce((sum, t, i) => sum + (t[row] * back[i][col]) / all, 0)));
}

const light = (hex) => { const [r, g, b] = parts(hex).map(linear); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
export function contrast(a, b) {
  const [x, y] = [light(a), light(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}
/** The colour, a little lighter or darker where it could hardly be seen */
export function readable(hex, ground, enough = 2.6) {
  const [l, chroma, hue] = fromHex(hex);
  const way = light(ground) < 0.18 ? 0.02 : -0.02;
  let out = hex;
  for (let i = 1; contrast(out, ground) < enough && i < 50; i++) out = toHex(Math.min(1, Math.max(0, l + way * i)), chroma, hue);
  return out;
}
