// A little shadow at the top and bottom of what one scrolls, where it goes on. As in the desktop app's shade.py; the look is in style.css.
const FULL = 40; // pixels away from the end: from there on it is as dark as it gets

/** How dark it is above and below, from 0 to 1. Beyond an end, where iPadOS lets one pull, there is nothing more. */
export function much({ scrollTop, scrollHeight, clientHeight }) {
  const part = (n) => (n < 1 ? 0 : Math.min(1, n / FULL)); // places between pixels are no more of the text
  return [part(scrollTop), part(scrollHeight - clientHeight - scrollTop)];
}

const watched = new Map();
/** `area` scrolls in `frame`, which shows the shadows. Whatever scrolled there before is forgotten. */
export function shade(frame, area) {
  watched.get(frame)?.();
  const show = () => {
    const [up, down] = much(area);
    const now = { "--up": up.toFixed(2), "--down": down.toFixed(2), "--from": `${area.offsetTop}px`, "--high": `${area.clientHeight}px` };
    for (const [k, v] of Object.entries(now)) if (frame.style.getPropertyValue(k) !== v) frame.style.setProperty(k, v);
  };
  const sizes = new ResizeObserver(show);
  const measure = () => {
    sizes.disconnect();
    for (const x of [area, ...area.children]) sizes.observe(x); // which calls `show`, too
  };
  const pages = new MutationObserver(measure);
  pages.observe(area, { childList: true });
  area.addEventListener("scroll", show, { passive: true });
  measure();
  watched.set(frame, () => {
    sizes.disconnect();
    pages.disconnect();
    area.removeEventListener("scroll", show);
  });
}
