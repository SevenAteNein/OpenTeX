// A scroll bar that is there for as long as there is something to scroll to. iPadOS shows its own only during the movement.
import { el } from "./dom.js";

/** For a box inside a parent that has a position. The bar goes beside the box, or it would scroll away with it. */
export function barred(box) {
  const thumb = el("i", { className: "bar" });
  thumb.ariaHidden = "true";
  box.classList.add("barred");
  box.after(thumb);
  const place = () => {
    const [seen, all] = [box.clientHeight, box.scrollHeight];
    thumb.hidden = !seen || all <= seen + 1;
    if (thumb.hidden) return;
    const room = seen - 4;
    const tall = Math.max(28, (room * seen) / all);
    thumb.style.height = `${tall}px`;
    thumb.style.left = `${box.offsetLeft + box.offsetWidth - 14}px`;
    thumb.style.top = `${box.offsetTop + box.clientTop + 2 + ((room - tall) * Math.max(0, Math.min(1, box.scrollTop / (all - seen))))}px`;
  };
  box.addEventListener("scroll", place, { passive: true });
  const sizes = new ResizeObserver(place);
  sizes.observe(box);
  const watch = () => { // what is in it may grow by itself: a font arrives, a picture loads
    sizes.disconnect();
    for (const one of [box, box.parentElement, ...box.children]) sizes.observe(one);
    place();
  };
  new MutationObserver(watch).observe(box, { childList: true });
  watch();
  let held = null;
  thumb.onpointerdown = (e) => {
    e.preventDefault();
    held = { y: e.clientY, top: box.scrollTop };
    thumb.setPointerCapture(e.pointerId);
  };
  thumb.onpointermove = (e) => {
    if (held) box.scrollTop = held.top + ((e.clientY - held.y) * (box.scrollHeight - box.clientHeight)) / (box.clientHeight - 4 - thumb.offsetHeight);
  };
  thumb.onpointerup = thumb.onpointercancel = () => (held = null);
}
