// Two people have changed the same text without seeing each other: one text with the changes of both, as in the desktop app's
// core/merge.py. Nothing that somebody wrote is lost: where both changed the same words, both versions are there.

/** What to replace to get from one list to the other: [from, to, from', to'] */
function hunks(old, now) {
  let a = 0;
  while (a < old.length && a < now.length && old[a] === now[a]) a++;
  let b = 0;
  while (b < old.length - a && b < now.length - a && old[old.length - 1 - b] === now[now.length - 1 - b]) b++;
  const x = old.slice(a, old.length - b);
  const y = now.slice(a, now.length - b);
  if (!x.length && !y.length) return [];
  if (!x.length || !y.length || x.length * y.length > 4e6) return [[a, a + x.length, a, a + y.length]];
  // the longest common part, from a table
  const w = y.length + 1;
  const t = new Uint32Array((x.length + 1) * w);
  for (let i = x.length - 1; i >= 0; i--) for (let j = y.length - 1; j >= 0; j--) t[i * w + j] = x[i] === y[j] ? t[(i + 1) * w + j + 1] + 1 : Math.max(t[(i + 1) * w + j], t[i * w + j + 1]);
  const out = [];
  let [i, j] = [0, 0];
  while (i < x.length || j < y.length) {
    if (i < x.length && j < y.length && x[i] === y[j]) {
      i++;
      j++;
      continue;
    }
    const [p, q] = [i, j];
    while ((i < x.length || j < y.length) && !(i < x.length && j < y.length && x[i] === y[j])) {
      if (j >= y.length || (i < x.length && t[(i + 1) * w + j] >= t[i * w + j + 1])) i++;
      else j++;
    }
    out.push([a + p, a + i, a + q, a + j]);
  }
  return out;
}
const lines = (text) => text.match(/[^\n]*\n|[^\n]+$/g) ?? [];
const words = (text) => text.match(/[\p{L}\p{N}_]+|\s|[^\p{L}\p{N}_\s]/gu) ?? [];
const places = (parts) => parts.reduce((at, p) => (at.push(at.at(-1) + p.length), at), [0]);

/** What to replace in `old` to get `now`: [from, to, what is there instead] */
export function changes(old, now) {
  const [a, b] = [lines(old), lines(now)];
  const at = places(a);
  const out = [];
  for (const [i, j, k, n] of hunks(a, b)) {
    const [was, is] = [a.slice(i, j).join(""), b.slice(k, n).join("")];
    const [x, y] = [words(was), words(is)];
    if (!x.length || !y.length || x.length * y.length > 4e6) {
      out.push([at[i], at[j], is]);
      continue;
    }
    const inner = places(x);
    for (const [p, q, r, s] of hunks(x, y)) out.push([at[i] + inner[p], at[i] + inner[q], y.slice(r, s).join("")]);
  }
  return out;
}
function made(base, start, end, some) {
  let out = "";
  let at = start;
  for (const [i, j, said] of some) [out, at] = [out + base.slice(at, i) + said, j];
  return out + base.slice(at, end);
}

/** `base`: what both began with */
export function merge(base, mine, theirs) {
  if (mine === theirs || mine === base) return theirs;
  if (theirs === base) return mine;
  const [a, b] = [changes(base, mine), changes(base, theirs)];
  let out = "";
  let [at, i, k] = [0, 0, 0];
  while (i < a.length || k < b.length) {
    const start = Math.min(a[i]?.[0] ?? Infinity, b[k]?.[0] ?? Infinity);
    let end = start;
    const [first, other] = [i, k];
    const fresh = (h) => h && h[0] === start && h[1] === start; // something new before this place says nothing about what stands there
    if (fresh(a[i]) || fresh(b[k])) {
      while (fresh(a[i])) i++;
      while (fresh(b[k])) k++;
    } else
      for (let grown = true; grown; ) {
        grown = false;
        while (a[i] && (a[i][0] < end || a[i][0] === start)) [end, grown] = [Math.max(end, a[i++][1]), true];
        while (b[k] && (b[k][0] < end || b[k][0] === start)) [end, grown] = [Math.max(end, b[k++][1]), true];
      }
    out += base.slice(at, start);
    const [x, y, was] = [made(base, start, end, a.slice(first, i)), made(base, start, end, b.slice(other, k)), base.slice(start, end)];
    if (i === first || x === y || x === was) out += y;
    else if (k === other || y === was) out += x;
    else if (x.startsWith(y) || y.startsWith(x) || (Math.min(x.length, y.length) > 11 && (x.includes(y) || y.includes(x)))) out += x.length > y.length ? x : y;
    else out += x + y;
    at = end;
  }
  return out + base.slice(at);
}

/** Both, where nobody knows what both began with: nothing that only one of them has is taken for deleted */
export function union(mine, theirs) {
  if (mine === theirs) return mine;
  const [a, b] = [lines(mine), lines(theirs)];
  let out = "";
  let at = 0;
  for (const [i, j, k, n] of hunks(a, b)) {
    let [was, is] = [a.slice(i, j).join(""), b.slice(k, n).join("")];
    const inner = was && is ? changes(was, is) : [];
    if (was && is && inner.every(([x, y, said]) => x === y || !said)) {
      // only added here and taken away there
      let whole = "";
      let last = 0;
      for (const [x, , said] of inner) [whole, last] = [whole + was.slice(last, x) + said, x];
      [was, is] = [whole + was.slice(last), ""];
    } else if (was && is && !was.endsWith("\n")) was += "\n";
    out += a.slice(at, i).join("") + was + is;
    at = j;
  }
  return out + a.slice(at).join("");
}
