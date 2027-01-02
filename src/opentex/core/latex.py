"""LaTeX source analysis for the outline, completion, AI context, word count, and linter.

The source is first *masked*: comments and the bodies of verbatim-like
constructs are replaced by spaces, keeping every offset and newline, so the
analysers can scan with plain regular expressions and map offsets back to
1-based lines.

`mask_latex` and `parse_magic_comments` are ported from TexIt's
`packages/core/src/latex.ts`; the rest is a compact re-implementation.
"""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass, field

from .calm import spans, without

VERBATIM_ENVIRONMENTS = frozenset(
    """verbatim verbatim* Verbatim Verbatim* BVerbatim BVerbatim* LVerbatim LVerbatim* SaveVerbatim VerbatimOut
    spverbatim lstlisting minted comment filecontents filecontents* luacode luacode* pycode pyblock pyverbatim
    pyconsole sageblock sagesilent sageverbatim sagecommandline asy asydef gnuplot tcblisting markdown codeblock
    dot2tex verbatimtab listingcont boxedverbatim framedverbatim""".split()
)
_VERB_LIKE = {"verb", "Verb", "spverb", "lstinline", "mintinline"}
_URL_LIKE = {"url", "nolinkurl", "path", "href"}


_SIGNS = {o: re.compile(rf"\\.|[{re.escape(o + c)}]", re.S) for o, c in ("{}", "[]", "()")}


def _blank(s: str) -> str:
    return re.sub(r"[^\n]+", lambda m: " " * len(m[0]), s)


def _read_group(src: str, k: int, open_c: str, close_c: str) -> int | None:
    """Index just past the group starting at `k` (which must hold `open_c`), or None."""
    if k >= len(src) or src[k] != open_c:
        return None
    depth = 0
    for m in _SIGNS[open_c].finditer(src, k):
        c = m[0]
        if c == open_c:
            depth += 1
        elif c == close_c:
            depth -= 1
            if depth == 0:
                return m.end()
    return None


class _Groups:
    """Where groups end. To look for each of them from its beginning takes ages in a text with thousands that never end, or that are
    within each other: then, all of them are found at once."""

    def __init__(self, src: str):
        self.src = src
        self._left = 4 * len(src) + 100_000  # how much may be read one by one
        self._all: dict[str, dict[int, int]] = {}

    def end(self, k: int, open_c: str, close_c: str) -> int | None:
        """As _read_group"""
        if k >= len(self.src) or self.src[k] != open_c:
            return None
        if self._left > 0:
            end = _read_group(self.src, k, open_c, close_c)
            self._left -= (end or len(self.src)) - k
            return end
        if open_c not in self._all:
            found: dict[int, int] = {}
            opened: list[int] = []
            for m in re.finditer(rf"\\.|[{re.escape(open_c + close_c)}]", self.src, re.S):
                if m[0] == open_c:
                    opened.append(m.start())
                elif m[0] == close_c and opened:
                    found[opened.pop()] = m.end()
            self._all[open_c] = found
        return self._all[open_c].get(k)


def _skip_ws(src: str, k: int) -> int:
    while k < len(src) and src[k] in " \t":
        k += 1
    return k


_ASCII = re.compile(r"[A-Za-z]*")


def mask_latex(src: str) -> str:
    """Copy of `src` (same length and lines) with comments and verbatim bodies blanked."""
    n = len(src)
    parts: list[str] = []
    last = 0

    def mask(a: int, b: int) -> None:
        nonlocal last
        if b <= a:
            return
        parts.append(src[last:a])
        parts.append(_blank(src[a:b]))
        last = b

    i = 0
    groups = _Groups(src)
    rx = re.compile(r"[\\%]")
    while i < n:
        m = rx.search(src, i)
        if not m:
            break
        i = m.start()
        if src[i] == "%":
            e = src.find("\n", i)
            e = n if e == -1 else e
            mask(i + 1, e)
            i = e
            continue
        j = _ASCII.match(src, i + 1).end()
        while j < n and src[j].isalpha():
            j += 1
        if j == i + 1:
            i += 2
            continue
        name = src[i + 1 : j]
        if name == "begin":
            k = _skip_ws(src, j)
            if k < n and src[k] == "{":
                close = src.find("}", k)
                if close != -1 and close - k < 64:
                    env = src[k + 1 : close]
                    if env in VERBATIM_ENVIRONMENTS:
                        end_tok = "\\end{" + env + "}"
                        e = src.find(end_tok, close + 1)
                        e = n if e == -1 else e
                        mask(close + 1, e)
                        i = n if e == n else e + len(end_tok)
                        continue
            i = j
            continue
        if name in _VERB_LIKE:
            k = j
            if name in ("verb", "Verb", "spverb") and k < n and src[k] == "*":
                k += 1
            if name in ("lstinline", "mintinline", "Verb"):
                e = groups.end(_skip_ws(src, k), "[", "]")
                if e:
                    k = e
            if name == "mintinline":
                e = groups.end(_skip_ws(src, k), "{", "}")
                if e:
                    k = e
            if name not in ("verb", "spverb"):
                k = _skip_ws(src, k)
            if k >= n or src[k] == "\n" or src[k].isalpha():
                i = j
                continue
            if src[k] == "{" and name not in ("verb", "spverb"):
                e = groups.end(k, "{", "}")
                if e:
                    mask(k + 1, e - 1)
                    i = e
                    continue
                i = j
                continue
            d = src[k]
            nl = src.find("\n", k + 1)
            e = src.find(d, k + 1, n if nl == -1 else nl)
            if e == -1:
                e = n if nl == -1 else nl
            mask(k + 1, e)
            i = min(n, e + 1)
            continue
        if name in _URL_LIKE:
            k = _skip_ws(src, j)
            if k < n and src[k] == "{":
                e = groups.end(k, "{", "}")
                if e:
                    mask(k + 1, e - 1)
                    i = e
                    continue
        i = j
    if last == 0:
        return src
    parts.append(src[last:])
    return "".join(parts)


_BARE = re.compile(r"[ \t]*![ \t]*(?:TEX|BIB)[ \t]+[^=\n]+=", re.I)
_MAGIC = re.compile(r"^\ufeff?[ \t]*%+[ \t]*![ \t]*(TEX|BIB)[ \t]+([^=\n]+?)[ \t]*=[ \t]*([^\n]*?)[ \t]*$", re.I | re.M)


def comment_out_magic(source: str) -> str:
    """Put the % before lines such as `!TEX program = lualatex` that a document begins with: some editors take them without,
    but TeX would print them. No line moves."""
    if "!" not in source[:4000]:
        return source
    at = 1 if source.startswith("\ufeff") else 0
    while at < len(source):
        end = source.find("\n", at)
        end = len(source) if end < 0 else end
        line = source[at:end].strip()
        if _BARE.match(line):
            source, end = source[:at] + "%" + source[at:], end + 1
        elif line and not line.startswith("%"):
            break
        at = end + 1
    return source


def parse_magic_comments(source: str) -> dict[str, str]:
    """`% !TEX program = xelatex`, `% !TeX root = ../main.tex`, `% !BIB program = biber` …

    Keys are lower-cased with spaces turned into '-'; `ts-program` is also
    exposed as `program`; BIB keys get a `bib-` prefix. First occurrence wins.
    At the very beginning, the % may be missing.
    """
    magic: dict[str, str] = {}
    if "!" not in source:
        return magic
    for m in _MAGIC.finditer(comment_out_magic(source)):
        prefix = "bib-" if m.group(1).upper() == "BIB" else ""
        key = prefix + re.sub(r"\s+", "-", m.group(2).lower())
        value = m.group(3).rstrip("\r")
        magic.setdefault(key, value)
        alias = re.sub(r"(^|-)ts-program$", r"\1program", key)
        if alias != key:
            magic.setdefault(alias, value)
    return magic


# ═══════════════════════════════ analysis ═══════════════════════════════

SECTION_LEVELS = {
    "part": 0,
    "chapter": 1,
    "section": 2,
    "subsection": 3,
    "subsubsection": 4,
    "paragraph": 5,
    "subparagraph": 6,
}


@dataclass
class OutlineItem:
    level: int  # 0 part … 6 subparagraph; -1 beamer frame
    kind: str
    title: str
    line: int
    starred: bool = False


@dataclass
class LatexAnalysis:
    outline: list[OutlineItem] = field(default_factory=list)
    labels: list[tuple[str, int]] = field(default_factory=list)
    refs: list[tuple[str, int]] = field(default_factory=list)
    citations: list[tuple[str, int]] = field(default_factory=list)
    includes: list[tuple[str, str, int]] = field(default_factory=list)  # (command, path, line)
    packages: list[tuple[str, int]] = field(default_factory=list)
    commands: list[tuple[str, int]] = field(default_factory=list)
    environments: list[tuple[str, int]] = field(default_factory=list)
    document_class: str | None = None
    title: str | None = None
    magic: dict[str, str] = field(default_factory=dict)


def _balanced_arg(groups: _Groups, k: int) -> tuple[str, int] | None:
    """Read `{…}` at `k` (after optional `*` / `[…]` / blanks); returns (inner, end)."""
    src = groups.src
    k = _skip_ws(src, k)
    while k < len(src) and src[k] == "[":
        e = groups.end(k, "[", "]")
        if not e:
            return None
        k = _skip_ws(src, e)
    e = groups.end(k, "{", "}")
    if not e:
        return None
    return src[k + 1 : e - 1], e


_CMD = re.compile(r"\\([A-Za-z@]+)(\*?)")
_REF_CMDS = {"ref", "eqref", "pageref", "autoref", "cref", "Cref", "nameref", "vref", "Vref", "labelcref"}
_CITE = re.compile(r"^(?:[a-zA-Z]*cite[a-zA-Z]*|nocite|bibentry)$")
_INCLUDE_CMDS = {
    "input",
    "include",
    "subfile",
    "includegraphics",
    "bibliography",
    "addbibresource",
    "includepdf",
    "import",
    "subimport",
    "lstinputlisting",
    "includestandalone",
}


def latex_to_plain(s: str) -> str:
    """Rough plain-text version of a short LaTeX snippet (titles, captions)."""
    s = re.sub(r"\\(?:label|index|footnote|thanks)\s*\{[^{}]*\}", "", s)
    s = re.sub(r"\\[A-Za-z]+\*?\s*(?:\[[^\]]{0,1000}\])?", "", s)
    s = s.replace("{", "").replace("}", "").replace("~", " ")
    return re.sub(r"\s+", " ", s).strip()


def analyze_latex(source: str) -> LatexAnalysis:
    masked = mask_latex(source)
    starts = [0] + [m.end() for m in re.finditer("\n", masked)]

    def line_of(off: int) -> int:
        return bisect.bisect_right(starts, off)

    a = LatexAnalysis(magic=parse_magic_comments(source))
    groups = _Groups(masked)
    for m in _CMD.finditer(masked):
        name, star = m.group(1), m.group(2)
        end = m.end()
        line = line_of(m.start())
        if name in SECTION_LEVELS:
            arg = _balanced_arg(groups, end)
            if arg:
                a.outline.append(
                    OutlineItem(SECTION_LEVELS[name], name, latex_to_plain(source[arg[1] - len(arg[0]) - 1 : arg[1] - 1][:2000]), line, bool(star))
                )
        elif name == "begin":
            arg = _balanced_arg(groups, end)
            if arg and arg[0].strip() == "frame":
                rest = masked[arg[1] : arg[1] + 300]
                t = re.match(r"\s*(?:<[^>]*>)?\s*(?:\[[^\]]*\])?\s*\{([^{}]*)\}", rest)
                if not t:
                    nl = re.search(r"\\frametitle\s*\{([^{}]*)\}", masked[arg[1] : arg[1] + 2000])
                    t = nl
                a.outline.append(OutlineItem(-1, "frame", latex_to_plain(t.group(1)) if t else "(frame)", line))
        elif name == "label":
            arg = _balanced_arg(groups, end)
            if arg:
                a.labels.append((arg[0].strip(), line))
        elif name in _REF_CMDS:
            arg = _balanced_arg(groups, end)
            if arg:
                a.refs.extend((r.strip(), line) for r in arg[0].split(",") if r.strip())
        elif _CITE.match(name):
            arg = _balanced_arg(groups, end)
            if arg:
                a.citations.extend((c.strip(), line) for c in arg[0].split(",") if c.strip())
        elif name in _INCLUDE_CMDS:
            arg = _balanced_arg(groups, end)
            if arg:
                for p in arg[0].split(",") if name in ("bibliography",) else [arg[0]]:
                    if p.strip():
                        a.includes.append((name, p.strip(), line))
        elif name in ("usepackage", "RequirePackage"):
            arg = _balanced_arg(groups, end)
            if arg:
                a.packages.extend((p.strip(), line) for p in arg[0].split(",") if p.strip())
        elif name == "documentclass":
            arg = _balanced_arg(groups, end)
            if arg:
                a.document_class = arg[0].strip()
        elif name == "title" and a.title is None:
            arg = _balanced_arg(groups, end)
            if arg:
                a.title = latex_to_plain(arg[0][:2000])
        elif name in ("newcommand", "renewcommand", "providecommand", "DeclareMathOperator", "NewDocumentCommand", "DeclareRobustCommand"):
            t = re.match(r"\*?\s*\{?\s*\\([A-Za-z@]+)", masked[end : end + 80])
            if t:
                a.commands.append((t.group(1), line))
        elif name in ("newenvironment", "renewenvironment", "newtheorem", "NewDocumentEnvironment"):
            arg = _balanced_arg(groups, end)
            if arg:
                a.environments.append((arg[0].strip(), line))
    return a


# ═══════════════════════════════ BibTeX ═══════════════════════════════


@dataclass
class BibEntry:
    key: str
    type: str
    fields: dict[str, str]
    line: int


_BIB_BEGIN = re.compile(r"@\s*([A-Za-z]+)\s*([{(])")
_BIB_NEXT = re.compile(r"\n[^\S\n]*@")
_BIB_NAME = re.compile(r"\s*(?:,\s*)?([A-Za-z][\w:.+-]*)\s*=\s*")
_BIB_WORD = re.compile(r"[\w:.+-]+")
_BIB_AND = re.compile(r"\s*#\s*")


def parse_bibtex(source: str) -> list[BibEntry]:
    """Small tolerant BibTeX parser: entries with braced/quoted/bare values, @string, @comment."""
    entries: list[BibEntry] = []
    macros: dict[str, str] = {}
    i, n = 0, len(source)
    groups, line, counted = _Groups(source), 1, 0
    while True:
        at = source.find("@", i)
        if at == -1:
            break
        m = _BIB_BEGIN.match(source, at)
        if not m:
            i = at + 1
            continue
        typ = m.group(1).lower()
        open_c = m.group(2)
        close_c = "}" if open_c == "{" else ")"
        start = m.end() - 1
        end = groups.end(start, open_c, close_c)
        if end is None:
            nxt = _BIB_NEXT.search(source, start)
            end = n
            if nxt:  # with the first line break after what is there
                end = start + len(source[start : nxt.start()].rstrip())
                end = source.index("\n", end) + 1
        body = source[start + 1 : end - 1]
        line += source.count("\n", counted, at)
        counted = at
        i = end
        if typ in ("comment", "preamble"):
            continue
        if typ == "string":
            for k, v in _bib_fields(body, macros).items():
                macros[k] = v
            continue
        km = re.match(r"\s*([^,\s]+)\s*,", body)
        if not km:
            continue
        entries.append(BibEntry(km.group(1), typ, _bib_fields(body[km.end() :], macros), line))
    return entries


def _bib_fields(body: str, macros: dict[str, str]) -> dict[str, str]:
    fields: dict[str, str] = {}
    i, n = 0, len(body)
    while i < n:
        m = _BIB_NAME.match(body, i)
        if not m:
            break
        name = m.group(1).lower()
        i = m.end()
        parts: list[str] = []
        while i < n:
            c = body[i]
            if c == "{":
                e = _read_group(body, i, "{", "}") or n
                parts.append(body[i + 1 : e - 1])
                i = e
            elif c == '"':
                j = i + 1
                depth = 0
                while j < n and not (body[j] == '"' and depth == 0):
                    depth += body[j] == "{"
                    depth -= body[j] == "}"
                    j += 1
                parts.append(body[i + 1 : j])
                i = j + 1
            else:
                bm = _BIB_WORD.match(body, i)
                if not bm:
                    break
                word = bm.group(0)
                parts.append(macros.get(word.lower(), word))
                i = bm.end()
            hm = _BIB_AND.match(body, i)
            if hm:
                i = hm.end()
                continue
            break
        fields[name] = re.sub(r"\s+", " ", "".join(parts)).strip()
    return fields


# ═══════════════════════════════ word count ═══════════════════════════════


@dataclass
class WordCount:
    words: int = 0
    characters: int = 0
    math_inline: int = 0
    math_display: int = 0
    headers: int = 0
    floats: int = 0


_MATH_ENVS = r"(?:equation|align|gather|multline|flalign|eqnarray|displaymath|math)\*?"
_DISPLAY = re.compile(r"\\\[|\$\$|\\begin\{(" + _MATH_ENVS + r")\}")
_INLINE = re.compile(r"\$(?=[^$])|\\\(")


def count_words(source: str) -> WordCount:
    """Approximate texcount-style word count of the document body."""
    from .todos import comment_out_todos

    s = mask_latex(comment_out_todos(source))
    b = s.find("\\begin{document}")
    if b != -1:
        s = s[b + len("\\begin{document}") :]
    e = s.find("\\end{document}")
    if e != -1:
        s = s[:e]
    wc = WordCount()
    wc.headers = len(re.findall(r"\\(?:part|chapter|section|subsection|subsubsection|paragraph)\*?\s*[\[{]", s))
    wc.floats = len(re.findall(r"\\begin\{(?:figure|table|algorithm|listing)\*?\}", s))
    display = spans(s, _DISPLAY, lambda m: f"\\end{{{m[1]}}}" if m[1] else {"\\[": "\\]"}.get(m[0], m[0]))
    wc.math_display = len(display)
    s = without(s, display)
    inline = spans(s, _INLINE, lambda m: {"\\(": "\\)"}.get(m[0], m[0]))
    wc.math_inline = len(inline)
    s = without(s, inline)
    s = s.replace("%", " ")
    s = re.sub(
        r"\\(?:label|ref|eqref|cite\w*|includegraphics|input|include|usepackage|begin|end|vspace|hspace|bibliography\w*)\*?\s*(?:\[[^\]]{0,1000}\])?\s*\{[^{}]*\}",
        " ",
        s,
    )
    s = re.sub(r"\\[A-Za-z@]+\*?", " ", s)
    s = re.sub(r"\\.", " ", s)
    s = re.sub(r"[{}\[\]&~^_]", " ", s)
    words = re.findall(r"[^\W\d_][\w'’-]*|\d+(?:[.,]\d+)*", s)
    wc.words = len(words)
    wc.characters = sum(len(w) for w in words)
    return wc


# ═══════════════════════════════ quick lint ═══════════════════════════════


def lint_latex(source: str) -> list[tuple[int, str]]:
    """Cheap as-you-type checks: unbalanced environments and braces. Returns (line, message)."""
    masked = mask_latex(source)
    starts = [0] + [m.end() for m in re.finditer("\n", masked)]
    out: list[tuple[int, str]] = []
    stack: list[tuple[str, int]] = []
    within: dict[str, int] = {}  # how many of each are in it
    for m in re.finditer(r"\\(begin|end)\s*\{([^{}]+)\}", masked):
        line = bisect.bisect_right(starts, m.start())
        kind, env = m.group(1), m.group(2).strip()
        if kind == "begin":
            stack.append((env, line))
            within[env] = within.get(env, 0) + 1
        elif within.get(env):
            while stack[-1][0] != env:
                e, l = stack.pop()
                within[e] -= 1
                out.append((l, f"\\begin{{{e}}} is never closed"))
            stack.pop()
            within[env] -= 1
        else:
            out.append((line, f"\\end{{{env}}} without a matching \\begin"))
    for env, line in stack:
        out.append((line, f"\\begin{{{env}}} is never closed"))
    depth = 0
    for m in re.finditer(r"[{}]", masked):
        i, c = m.start(), m[0]
        if i > 0 and masked[i - 1] == "\\" and not (i > 1 and masked[i - 2] == "\\"):
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth < 0:
                out.append((bisect.bisect_right(starts, i), "Unmatched closing brace }"))
                depth = 0
    if depth > 0:
        out.append((len(starts), f"{depth} unclosed brace{'s' if depth > 1 else ''} {{"))
    return sorted(out)
