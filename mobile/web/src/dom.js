export const $ = (id) => document.getElementById(id);
export const el = (tag, set = {}, ...children) => {
  const e = Object.assign(document.createElement(tag), set);
  e.append(...children);
  return e;
};
