// Colours for Typst: what the desktop app's TypstHighlighter marks (gui/editor.py).
export const typst = {
  name: "typst",
  startState: () => ({ comment: false, raw: false }),
  copyState: (s) => ({ ...s }),
  token(stream, state) {
    if (state.comment) {
      state.comment = !stream.skipTo("*/");
      state.comment ? stream.skipToEnd() : stream.match("*/");
      return "comment";
    }
    if (state.raw) {
      state.raw = !stream.skipTo("```");
      state.raw ? stream.skipToEnd() : stream.match("```");
      return "string";
    }
    if (stream.sol() && stream.match(/^\s*=+ .*/)) return "heading";
    if (stream.match(/^https?:\/\/\S*/)) return null;
    if (stream.match("//")) return stream.skipToEnd(), "comment";
    if (stream.match("/*")) return (state.comment = true), "comment";
    if (stream.match("```")) return (state.raw = true), "string";
    if (stream.match(/^`[^`]*`/) || stream.match(/^"(?:\\.|[^"\\])*"/)) return "string";
    if (stream.match(/^\\./)) return null;
    if (stream.match(/^\$(?:\\.|[^$\\])*\$/)) return "keyword";
    if (stream.match(/^#[A-Za-z_][\w.-]*/)) return "tagName";
    if (stream.match(/^@[\w:.-]*\w/) || stream.match(/^<[\w:.-]+>/)) return "atom";
    if (stream.match(/^\d+(?:\.\d+)?(?:pt|em|cm|mm|in|fr|deg|%)?/)) return "number";
    if (stream.match(/^[{}[\]]/)) return "bracket";
    stream.eatWhile(/\w/) || stream.next();
    return null;
  },
};
