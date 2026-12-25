import { stex } from "@codemirror/legacy-modes/mode/stex";

/** LaTeX with chunks of R code (<<…>>= to @): their $ and % are not TeX's. */
export const latex = {
  ...stex,
  startState: () => ({ tex: stex.startState(), chunk: false }),
  copyState: (s) => ({ tex: stex.copyState(s.tex), chunk: s.chunk }),
  blankLine: (s) => s.chunk || stex.blankLine?.(s.tex),
  token(stream, s) {
    if (stream.sol()) {
      if (!s.chunk && stream.match(/^\s*<<.*>>=\s*$/)) return (s.chunk = true), "keyword";
      if (s.chunk && stream.match(/^@\s*$/)) return (s.chunk = false), "keyword";
    }
    if (!s.chunk) return stex.token(stream, s.tex);
    if (stream.match(/#.*/)) return "comment";
    if (stream.match(/"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'/)) return "string";
    if (stream.match(/(?:function|if|else|for|while|repeat|in|next|break|TRUE|FALSE|NULL|NA)\b/)) return "atom";
    if (stream.match(/\d+(?:\.\d+)?/)) return "number";
    if (stream.match(/[{}()[\]]/)) return "bracket";
    stream.match(/[\w.]+/) || stream.next();
    return null;
  },
};
