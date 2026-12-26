// A scroll bar that is there for as long as there is something to scroll to. iPadOS shows its own only during the movement.
import { el } from "./dom.js";

/** For a box inside a parent that has a position. The bar goes beside the box, or it would scroll away with it. */
export function barred(box) {
  const thumb = el("i", { className: "bar" });
  const track = el("i", { className: "track" }, thumb); // a pill in a capsule
  track.ariaHidden = "true";
  box.classList.add("barred");
  box.after(track);
  const place = () => {
    const [seen, all] = [box.clientHeight, box.scrollHeight];
    track.hidden = !seen || all <= seen + 1;
    if (track.hidden) return;
    track.style.height = `${seen}px`;
    track.style.left = `${box.offsetLeft + box.offsetWidth - 13}px`;
    track.style.top = `${box.offsetTop + box.clientTop}px`;
    const room = seen - 6; // the capsule's edge and the gap within
    const tall = Math.max(28, (room * seen) / all);
    thumb.style.height = `${tall}px`;
    thumb.style.top = `${2 + (room - tall) * Math.max(0, Math.min(1, box.scrollTop / (all - seen)))}px`;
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
  track.onpointerdown = (e) => { // a tap beside the pill goes a page further
    if (e.target !== track) return;
    e.preventDefault();
    box.scrollBy({ top: Math.sign(e.clientY - thumb.getBoundingClientRect().top) * box.clientHeight * 0.9, behavior: "smooth" });
  };
  thumb.onpointerdown = (e) => {
    e.preventDefault();
    held = { y: e.clientY, top: box.scrollTop };
    thumb.setPointerCapture(e.pointerId);
  };
  thumb.onpointermove = (e) => {
    if (held) box.scrollTop = held.top + ((e.clientY - held.y) * (box.scrollHeight - box.clientHeight)) / (box.clientHeight - 6 - thumb.offsetHeight);
  };
  thumb.onpointerup = thumb.onpointercancel = () => (held = null);
}

/** A row that scrolls sideways has a chevron at each end where it goes on. For a row in a parent of its own. */
export function ended(row) {
  const end = (className, way) => {
    const b = el("button", { type: "button", className: `end ${className}`, tabIndex: -1, hidden: true });
    b.ariaHidden = "true"; // the tabs themselves can all be reached without it
    b.onpointerdown = (e) => e.preventDefault(); // the screen keyboard stays
    b.onclick = () => row.scrollBy({ left: way * row.clientWidth * 0.7, behavior: "smooth" });
    row.parentElement.append(b);
    return b;
  };
  const [back, on] = [end("back", -1), end("on", 1)];
  const look = () => {
    back.hidden = row.scrollLeft < 2;
    on.hidden = row.scrollLeft + row.clientWidth > row.scrollWidth - 2;
  };
  row.addEventListener("scroll", look, { passive: true });
  new ResizeObserver(look).observe(row);
  new MutationObserver(look).observe(row, { childList: true });
  look();
}
