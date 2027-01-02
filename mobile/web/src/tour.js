// The guided walkthrough, as in the desktop app (gui/tour.py): everything is dark but what a step is about, and a popover with
// a long point says what that is. The opening can be used where a step is about trying something.
import { el } from "./dom.js";

const POINT = 64; // how long the popover's point is
const SHORT = 24; // and where there is less room
const MARGIN = 14;
const ROUND = 16;

/**
 * Where the popover goes: beside `hole`, in `area` (both { x, y, w, h }), at `side` of it if there is room.
 * → { x, y, side, tip: [x, y] }; without a hole, or without room, there is no side and no point.
 */
export function place(hole, [w, h], area, side = "below") {
  const within = (at, size, from, room) => Math.max(from, Math.min(at, from + room - size));
  if (!hole) return { x: area.x + (area.w - w) / 2, y: area.y + (area.h - h) / 2, side: "", tip: null };
  const [cx, cy] = [hole.x + hole.w / 2, hole.y + hole.h / 2];
  for (const far of [POINT, SHORT])
    for (const s of [side, ...["below", "above", "right", "left"].filter((s) => s !== side)]) {
      const upright = s === "below" || s === "above";
      const x = upright ? within(cx - w / 2, w, area.x, area.w) : s === "right" ? hole.x + hole.w + far : hole.x - far - w;
      const y = !upright ? within(cy - h / 2, h, area.y, area.h) : s === "below" ? hole.y + hole.h + far : hole.y - far - h;
      if (x < area.x || y < area.y || x + w > area.x + area.w || y + h > area.y + area.h) continue;
      const [tx, ty] = [within(x + w / 2, 0, hole.x + 6, Math.max(0, hole.w - 12)), within(y + h / 2, 0, hole.y + 6, Math.max(0, hole.h - 12))];
      const tip = { below: [tx, hole.y + hole.h + 4], above: [tx, hole.y - 4], right: [hole.x + hole.w + 4, ty], left: [hole.x - 4, ty] }[s];
      return { x, y, side: s, tip };
    }
  return { x: within(cx - w / 2, w, area.x, area.w), y: within(hole.y + hole.h - h - MARGIN, h, area.y, area.h), side: "", tip: null }; // it fills everything: inside of it
}

/** The popover's outline as an SVG path, with its point */
export function shape({ x, y, side, tip }, [w, h]) {
  const r = ROUND;
  const half = 15;
  const [X, Y] = [x + w, y + h];
  const along = (at, from, to) => Math.max(from + r + half, Math.min(at, to - r - half));
  const point = (s) => {
    if (s !== side) return "";
    if (s === "below" || s === "above") {
      const [c, edge, d] = [along(tip[0], x, X), s === "below" ? y : Y, s === "below" ? 1 : -1];
      const mid = edge + (tip[1] - edge) * 0.3;
      return `L${c - half * d} ${edge}Q${c - 4 * d} ${mid} ${tip[0]} ${tip[1]}Q${c + 4 * d} ${mid} ${c + half * d} ${edge}`;
    }
    const [c, edge, d] = [along(tip[1], y, Y), s === "left" ? X : x, s === "left" ? 1 : -1];
    const mid = edge + (tip[0] - edge) * 0.3;
    return `L${edge} ${c - half * d}Q${mid} ${c - 4 * d} ${tip[0]} ${tip[1]}Q${mid} ${c + 4 * d} ${edge} ${c + half * d}`;
  };
  return `M${x + r} ${y}${point("below")}L${X - r} ${y}Q${X} ${y} ${X} ${y + r}${point("left")}L${X} ${Y - r}Q${X} ${Y} ${X - r} ${Y}${point("above")}L${x + r} ${Y}Q${x} ${Y} ${x} ${Y - r}${point("right")}L${x} ${y + r}Q${x} ${y} ${x + r} ${y}Z`;
}
const box = ({ x, y, w, h }, r) => `M${x + r} ${y}h${w - 2 * r}a${r} ${r} 0 0 1 ${r} ${r}v${h - 2 * r}a${r} ${r} 0 0 1 ${-r} ${r}h${2 * r - w}a${r} ${r} 0 0 1 ${-r} ${-r}v${2 * r - h}a${r} ${r} 0 0 1 ${r} ${-r}z`;

/** The place of what is seen of some elements: { x, y, w, h }, or null */
export function around(...parts) {
  const seen = parts.filter((e) => e?.checkVisibility?.() ?? e?.offsetWidth).map((e) => e.getBoundingClientRect()).filter((r) => r.width && r.height);
  if (!seen.length) return null;
  const [x, y] = [Math.min(...seen.map((r) => r.left)), Math.min(...seen.map((r) => r.top))];
  return { x, y, w: Math.max(...seen.map((r) => r.right)) - x, h: Math.max(...seen.map((r) => r.bottom)) - y };
}

const svg = (tag, set) => {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(set)) e.setAttribute(k, v);
  return e;
};
const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * `steps`: [{ title, text, target(), side, before(), use, action, then(), here() }]. `here()` says whether what the step is about is
 * still open. → { end(), over }; `ended()` is called once.
 */
export function tour(steps, ended) {
  const rest = [document.getElementById("home"), document.getElementById("work")];
  const dark = svg("path", { class: "dark", "fill-rule": "evenodd" });
  const lid = svg("path", { class: "lid" }); // over the opening, where it is only to be looked at
  const ring = svg("path", { class: "ring" });
  const bubble = svg("path", { class: "bubble" });
  const picture = svg("svg", { "aria-hidden": "true" });
  picture.append(dark, lid, ring, bubble);
  const title = el("h1", { id: "tour-title" });
  const text = el("p", { id: "tour-text" });
  const count = el("small", { className: "muted" });
  const quit = el("button", { type: "button", className: "plain", textContent: "End" });
  const back = el("button", { type: "button", textContent: "Back" });
  const next = el("button", { type: "button", className: "primary" });
  const card = el("div", { className: "card-of-tour" }, title, text, el("div", { className: "row" }, count, el("span", { className: "grow" }), quit, back, next));
  const all = el("div", { id: "tour", role: "dialog", ariaModal: "true" }, picture, card);
  all.setAttribute("aria-labelledby", "tour-title");
  all.setAttribute("aria-describedby", "tour-text");
  document.body.append(all);
  const me = { over: false, end };
  let at = -1;
  let hole = null; // as it is drawn
  let goal = null;
  let frame = 0;
  let moving = false;

  function end() {
    if (me.over) return;
    me.over = true;
    cancelAnimationFrame(frame);
    clearInterval(watch);
    for (const [on, kind, f] of heard) on?.removeEventListener(kind, f, true);
    for (const r of rest) r.inert = false;
    all.remove();
    ended?.();
  }
  /** What is free of the keyboard on the screen */
  const room = () => {
    const v = globalThis.visualViewport;
    const [w, h] = [v?.width ?? innerWidth, v?.height ?? innerHeight];
    return { x: MARGIN, y: MARGIN + (v?.offsetTop ?? 0), w: w - 2 * MARGIN, h: h - 2 * MARGIN };
  };
  const wider = (r) => {
    if (!r) return null;
    const [x, y] = [Math.max(2, r.x - 4), Math.max(2, r.y - 4)];
    return { x, y, w: Math.min(innerWidth - 2, r.x + r.w + 4) - x, h: Math.min(innerHeight - 2, r.y + r.h + 4) - y };
  };
  function draw() {
    const edge = hole ? box(hole, Math.min(10, hole.w / 2, hole.h / 2)) : "";
    dark.setAttribute("d", `M0 0H${innerWidth}V${innerHeight}H0Z${edge}`);
    ring.setAttribute("d", edge);
    lid.setAttribute("d", steps[at]?.use ? "" : edge);
  }
  function settle() {
    moving = false;
    hole = goal;
    draw();
    card.style.visibility = "";
    const size = [card.offsetWidth, card.offsetHeight];
    const where = place(goal, size, room(), steps[at].side);
    card.style.translate = `${where.x}px ${where.y}px`;
    bubble.setAttribute("d", shape(where, size));
    bubble.style.visibility = "";
  }
  function go(to) {
    goal = to;
    cancelAnimationFrame(frame);
    if (!goal || still()) return settle();
    const from = hole ?? { x: goal.x + goal.w / 2, y: goal.y + goal.h / 2, w: 0, h: 0 };
    const began = performance.now();
    moving = true;
    card.style.visibility = bubble.style.visibility = "hidden";
    const turn = (now) => {
      const t = Math.min(1, Math.max(0, now - began) / 260);
      const k = 1 - (1 - t) ** 3;
      if (t === 1) {
        settle();
        if (!steps[at].use) next.focus({ preventScroll: true });
        return;
      }
      hole = Object.fromEntries(["x", "y", "w", "h"].map((n) => [n, from[n] + (goal[n] - from[n]) * k]));
      draw();
      frame = requestAnimationFrame(turn);
    };
    frame = requestAnimationFrame(turn);
  }
  let going = false; // opening a project takes a moment: a second tap must not skip a step
  async function turn(by) {
    if (going || me.over) return;
    going = true;
    try {
      if (by > 0) await steps[at]?.then?.();
      let to = at + by;
      for (; to >= 0 && to < steps.length && !me.over; to += by) {
        const s = steps[to];
        if (s.here && !s.here()) return end();
        await s.before?.();
        if (!s.target || s.target()) break;
      }
      if (me.over || to < 0) return;
      if (to >= steps.length) return end();
      at = to;
      const s = steps[at];
      title.textContent = s.title;
      text.textContent = s.text;
      count.textContent = `${at + 1} of ${steps.length}`;
      next.textContent = s.action ?? (at === steps.length - 1 ? "Done" : "Next");
      back.hidden = at === 0 || Boolean(s.here) !== Boolean(steps[at - 1].here); // not back out of the practice project
      quit.hidden = at === steps.length - 1;
      for (const r of rest) r.inert = !s.use;
      go(wider(s.target?.()));
      next.focus({ preventScroll: true });
    } catch (e) {
      end();
      throw e;
    } finally {
      going = false;
    }
  }
  /** What a step is about can move: the tablet is turned, or the keyboard comes. */
  function follow() {
    const s = steps[at];
    if (!s || moving || going || me.over) return;
    if (s.here && !s.here()) return end();
    const now = wider(s.target?.());
    const same = (a, b) => a === b || (a && b && ["x", "y", "w", "h"].every((k) => Math.abs(a[k] - b[k]) < 1));
    if (!same(now, goal) || follow.room !== JSON.stringify(room())) {
      goal = now;
      settle();
    }
    follow.room = JSON.stringify(room());
  }
  const watch = setInterval(follow, 200);
  quit.onclick = end;
  back.onclick = () => turn(-1);
  next.onclick = () => turn(1);
  const keys = (e) => {
    if (document.querySelector("dialog:modal")) return;
    const ours = all.contains(document.activeElement) || document.activeElement === document.body;
    if (e.key === "Escape" && ours) end();
    else if (e.key === "ArrowRight" && ours) turn(1);
    else if (e.key === "ArrowLeft" && ours && !back.hidden) turn(-1);
    else return;
    e.preventDefault();
    e.stopPropagation();
  };
  const heard = [[globalThis, "resize", follow], [globalThis.visualViewport, "resize", follow], [document, "keydown", keys]];
  for (const [on, kind, f] of heard) on?.addEventListener(kind, f, true);
  turn(1);
  return me;
}
