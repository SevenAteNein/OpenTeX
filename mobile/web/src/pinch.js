// Two fingers make the pages larger or smaller. Two taps fit them into the window again, or go to the source.
export const MOST = 5;

/** The pages in `pane`. `frame` gets the class "zoomed", and `settled` is called when the fingers are gone.
 * `pointed`: two taps on pages that fit the window already, as in the desktop app */
export function pinchable(pane, frame, settled, pointed) {
  let by = 1; // 1: as wide as the window
  let resting;
  let top = { page: 0, past: -16 }; // what is at the upper edge: a place on a page, or some pixels above it
  const zoom = {
    fit: 0, // the width of a page that is not zoomed
    get by() {
      return by;
    },
    lay() {
      for (const c of pane.querySelectorAll("canvas")) {
        const wide = zoom.fit * by;
        c.style.width = `${wide}px`;
        c.style.height = `${wide * c.shape}px`;
      }
      frame.classList.toggle("zoomed", by > 1);
    },
    /** Remember what is at the upper edge. While the pane is hidden, it can't be asked. */
    mark() {
      if (!pane.clientWidth) return;
      const pages = [...pane.querySelectorAll("canvas")];
      const page = pages.findIndex((c) => c.offsetTop + c.offsetHeight > pane.scrollTop);
      if (page < 0) return;
      const past = pane.scrollTop - pages[page].offsetTop;
      top = { page, past: past > 0 ? past / pages[page].offsetHeight : past };
    },
    /** The pages in a pane that is `width` wide now, with the same words at its upper edge */
    refit(width) {
      const same = width === zoom.fit;
      const across = pane.scrollLeft / zoom.fit;
      zoom.fit = width;
      if (!same) zoom.lay();
      const page = pane.querySelectorAll("canvas")[top.page];
      if (page) pane.scrollTop = page.offsetTop + top.past * (top.past > 0 ? page.offsetHeight : 1);
      if (same) return;
      pane.scrollLeft = across * width;
      clearTimeout(resting);
      resting = setTimeout(settled, 300);
    },
    /** `x`, `y`: the place in the pane that stays where it is. */
    to(next, x, y) {
      next = Math.min(MOST, Math.max(1, next));
      if (next < 1.02) next = 1;
      const pages = [...pane.querySelectorAll("canvas")];
      if (!pages.length || next === by) return;
      const down = y + pane.scrollTop;
      const page = pages.find((c) => c.offsetTop + c.offsetHeight >= down) ?? pages.at(-1);
      const across = (x + pane.scrollLeft - page.offsetLeft) / page.offsetWidth;
      const along = (down - page.offsetTop) / page.offsetHeight;
      by = next;
      zoom.lay();
      pane.scrollLeft = page.offsetLeft + across * page.offsetWidth - x;
      pane.scrollTop = page.offsetTop + along * page.offsetHeight - y;
      clearTimeout(resting);
      resting = setTimeout(settled, 160);
    },
    reset() {
      by = 1;
      frame.classList.remove("zoomed");
    },
  };

  const place = (x, y) => {
    const r = pane.getBoundingClientRect();
    return [x - r.left, y - r.top];
  };
  const between = ([a, b]) => ({ apart: Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY), x: (a.clientX + b.clientX) / 2, y: (a.clientY + b.clientY) / 2 });
  const twice = (x, y) => (by > 1 ? zoom.to(1, ...place(x, y)) : pointed(x, y));
  pane.addEventListener("scroll", zoom.mark, { passive: true });
  let start = null; // of a pinch
  let last = null; // tap
  let down = null;
  pane.addEventListener("touchstart", (e) => {
    if (e.touches.length === 2) {
      e.preventDefault();
      const t = between(e.touches);
      start = { ...t, by };
      down = last = null;
    } else down = e.touches.length === 1 ? { x: e.touches[0].clientX, y: e.touches[0].clientY, at: e.timeStamp } : null;
  }, { passive: false });
  pane.addEventListener("touchmove", (e) => {
    if (!start || e.touches.length !== 2) return;
    e.preventDefault();
    const t = between(e.touches);
    pane.scrollLeft -= t.x - start.x; // both fingers can move the page, too
    pane.scrollTop -= t.y - start.y;
    [start.x, start.y] = [t.x, t.y];
    zoom.to((start.by * t.apart) / start.apart, ...place(t.x, t.y));
  }, { passive: false });
  const ends = (e) => {
    if (start) {
      if (e.touches.length < 2) start = null;
      return;
    }
    const t = e.changedTouches[0];
    const tap = down && e.type === "touchend" && e.timeStamp - down.at < 300 && Math.hypot(t.clientX - down.x, t.clientY - down.y) < 12;
    down = null;
    if (!tap) return void (last = null);
    if (last && e.timeStamp - last.at < 350 && Math.hypot(t.clientX - last.x, t.clientY - last.y) < 40) {
      e.preventDefault();
      last = null;
      twice(t.clientX, t.clientY);
    } else last = { x: t.clientX, y: t.clientY, at: e.timeStamp };
  };
  pane.addEventListener("touchend", ends, { passive: false });
  pane.addEventListener("touchcancel", ends);
  pane.addEventListener("dblclick", (e) => twice(e.clientX, e.clientY)); // a mouse or trackpad
  pane.addEventListener("wheel", (e) => {
    if (!e.ctrlKey) return; // what a trackpad's pinch is, in Chrome
    e.preventDefault();
    zoom.to(by * Math.exp(-e.deltaY / 100), ...place(e.clientX, e.clientY));
  }, { passive: false });
  let from = null;
  pane.addEventListener("gesturestart", (e) => { // and in WebKit, where fingers on the screen send it as well
    e.preventDefault();
    from = start ? null : by;
  });
  pane.addEventListener("gesturechange", (e) => {
    e.preventDefault();
    if (from && !start) zoom.to(from * e.scale, ...place(e.clientX, e.clientY));
  });
  return zoom;
}
