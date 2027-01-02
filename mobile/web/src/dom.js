export const $ = (id) => document.getElementById(id);
export const el = (tag, set = {}, ...children) => {
  const e = Object.assign(document.createElement(tag), set);
  e.append(...children);
  return e;
};
/** For the picture of a page: one that is wider than high, such as a slide, is shown whole. */
export const lying = ({ target }) => target.classList.toggle("wide", target.naturalWidth > target.naturalHeight);
