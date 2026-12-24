// Operations on plain text, for editing one document together: the desktop app's core/ot.py, which explains them.
// Positions count code points, while strings here count UTF-16 units; most texts have no character where that differs.
const ASTRAL = /[\ud800-\udbff][\udc00-\udfff]/;
export const size = (s) => (ASTRAL.test(s) ? [...s].length : s.length);
/** The index in `text` of the code point number `pos`, and the other way round */
export const unit = (text, pos) => (ASTRAL.test(text) ? [...text].slice(0, pos).join("").length : Math.min(pos, text.length));
export const point = (text, at) => size(text.slice(0, at));
export const slice = (text, from, to) => (ASTRAL.test(text) ? [...text].slice(from, to).join("") : text.slice(from, to));

const isText = (s) => typeof s === "string";

function push(op, step) {
  if (!step) return;
  const last = op.at(-1);
  if (op.length && isText(step)) {
    if (isText(last)) op[op.length - 1] += step;
    else if (last > 0) op.push(step);
    else if (isText(op.at(-2))) op[op.length - 2] += step; // insert before delete
    else op.splice(-1, 0, step);
  } else if (op.length && !isText(last) && last > 0 === step > 0) op[op.length - 1] += step;
  else op.push(step);
}

export function check(op) {
  if (!Array.isArray(op) || op.some((s) => !s || !(isText(s) || Number.isSafeInteger(s)))) throw new Error("malformed operation");
  return op;
}

/** From `before` to `after` as one replaced span; null if they are equal */
export function diff(before, after) {
  if (before === after) return null;
  const [x, y] = ASTRAL.test(before) || ASTRAL.test(after) ? [[...before], [...after]] : [before, after];
  const limit = Math.min(x.length, y.length);
  let a = 0;
  while (a < limit && x[a] === y[a]) a++;
  let b = 0;
  while (b < limit - a && x[x.length - 1 - b] === y[y.length - 1 - b]) b++;
  const middle = y.slice(a, y.length - b);
  const op = [];
  push(op, a);
  push(op, isText(middle) ? middle : middle.join(""));
  push(op, a + b - x.length);
  push(op, b);
  return op;
}

export function apply(op, text) {
  const all = ASTRAL.test(text) ? [...text] : text;
  if (op.reduce((n, s) => n + (isText(s) ? 0 : Math.abs(s)), 0) !== all.length) throw new Error("the operation does not fit the text");
  let i = 0;
  let out = "";
  for (const s of op) {
    if (isText(s)) out += s;
    else if (s < 0) i -= s;
    else {
      const kept = all.slice(i, i + s);
      out += isText(kept) ? kept : kept.join("");
      i += s;
    }
  }
  return out;
}

/** What `op` does to `text`, for the editor: [{ from, to, insert }] in UTF-16 units */
export function changes(op, text) {
  const all = ASTRAL.test(text) ? [...text] : null;
  const units = (from, to) => (all ? all.slice(from, to).join("").length : to - from);
  const out = [];
  let i = 0;
  let at = 0;
  for (const s of op) {
    if (isText(s)) out.push({ from: at, to: at, insert: s });
    else {
      const n = units(i, i + Math.abs(s));
      if (s < 0) out.push({ from: at, to: at + n, insert: "" });
      i += Math.abs(s);
      at += n;
    }
  }
  return out;
}

function reader(op) {
  let i = 0;
  const r = {
    cur: op[0],
    take(n) {
      const { cur } = r;
      if (n === undefined || isText(cur) || Math.abs(cur) === n) {
        r.cur = op[++i];
        return cur;
      }
      const part = cur > 0 ? n : -n;
      r.cur = cur - part;
      return part;
    },
  };
  return r;
}

/** One operation that does `a` and then `b` */
export function compose(a, b) {
  const out = [];
  const [x, y] = [reader(a), reader(b)];
  while (x.cur !== undefined || y.cur !== undefined) {
    if (!isText(x.cur) && x.cur < 0) push(out, x.take());
    else if (isText(y.cur)) push(out, y.take());
    else if (x.cur === undefined || y.cur === undefined) throw new Error("the operations do not follow each other");
    else if (isText(x.cur)) {
      const n = Math.min(size(x.cur), Math.abs(y.cur));
      const [piece, rest] = [slice(x.cur, 0, n), slice(x.cur, n)];
      if (rest) x.cur = rest;
      else x.take();
      if (y.take(n) > 0) push(out, piece);
    } else {
      const n = Math.min(x.cur, Math.abs(y.cur));
      x.take(n);
      push(out, y.take(n));
    }
  }
  return out;
}

/** [a', b'] such that a then b' does the same as b then a'. Where both insert, `a`'s text comes first. */
export function transform(a, b) {
  const [a2, b2] = [[], []];
  const [x, y] = [reader(a), reader(b)];
  while (x.cur !== undefined || y.cur !== undefined) {
    if (isText(x.cur)) {
      const s = x.take();
      push(a2, s);
      push(b2, size(s));
    } else if (isText(y.cur)) {
      const s = y.take();
      push(a2, size(s));
      push(b2, s);
    } else if (x.cur === undefined || y.cur === undefined) throw new Error("the operations are not for the same text");
    else {
      const n = Math.min(Math.abs(x.cur), Math.abs(y.cur));
      const [p, q] = [x.take(n), y.take(n)];
      if (p > 0 && q > 0) {
        push(a2, n);
        push(b2, n);
      } else if (p < 0 && q > 0) push(a2, -n);
      else if (q < 0 && p > 0) push(b2, -n);
    }
  }
  return [a2, b2];
}

/** Where a caret at `pos` ends up after `op` */
export function move(pos, op) {
  let i = 0;
  let to = 0;
  for (const s of op) {
    if (isText(s)) to += size(s);
    else if (s > 0) {
      if (i + s > pos) return to + pos - i;
      i += s;
      to += s;
    } else {
      if (i - s > pos) return to;
      i -= s;
    }
  }
  return to;
}
