"""Formulas as something to edit piece by piece, read from TeX and written back as TeX.

A `Row` holds the pieces that stand beside each other, and each `Node` has rows of its own in its slots: the numerator and
the denominator of a fraction, the cells of a matrix. What this module does not know stays as it was written, as a piece of
its own ("raw"), so that no formula loses anything by being opened."""

from __future__ import annotations

import re
from functools import lru_cache

from .calm import calm
from .latex_data import symbol_groups


class FormulaError(ValueError):
    """The TeX is not finished: a brace is missing, for example."""


class Node:
    __slots__ = ("kind", "tex", "slots", "cols", "row", "room")

    def __init__(self, kind: str, tex: str = "", slots: list | None = None, cols: int = 1):
        self.kind, self.tex, self.cols = kind, tex, cols
        self.slots: list[Row] = [s if isinstance(s, Row) else Row(s) for s in (slots or [])]
        self.row: Row | None = None
        self.room: tuple[bool, bool] | None = None  # from Typst: whether there was a space before it and after it
        for s in self.slots:
            s.owner = self

    def __repr__(self):
        return f"{self.kind}:{self.tex}{self.slots or ''}"


class Row(list):
    """Compared by identity where it matters: two empty slots are not the same place."""

    def __init__(self, items=()):
        super().__init__()
        self.owner: Node | None = None
        self.put(0, items)

    def put(self, at: int, items) -> int:
        """Insert pieces; returns where they end."""
        for n in items:
            n.row = self
        self[at:at] = items
        return at + len(items)

    def place(self, node: Node) -> int:
        return next(i for i, n in enumerate(self) if n is node)


FRACTIONS = {"\\frac": 2, "\\dfrac": 2, "\\tfrac": 2, "\\cfrac": 2, "\\binom": 2, "\\dbinom": 2, "\\tbinom": 2}
STACKS = {"\\overset": 2, "\\underset": 2, "\\stackrel": 2}
ACCENTS = {
    "\\hat": "ˆ", "\\widehat": "ˆ", "\\bar": "¯", "\\overline": "line", "\\vec": "→", "\\overrightarrow": "→", "\\overleftarrow": "←",
    "\\dot": "˙", "\\ddot": "¨", "\\dddot": "…", "\\tilde": "˜", "\\widetilde": "˜", "\\check": "ˇ", "\\breve": "˘", "\\acute": "´",
    "\\grave": "`", "\\mathring": "˚", "\\overbrace": "brace", "\\underline": "under", "\\underbrace": "underbrace",
}  # fmt: skip
STYLES = ("\\mathbf", "\\boldsymbol", "\\mathrm", "\\mathit", "\\mathsf", "\\mathtt", "\\mathbb", "\\mathcal", "\\mathfrak", "\\mathscr", "\\operatorname", "\\operatorname*", "\\bm")
TEXTS = ("\\text", "\\textrm", "\\mbox", "\\hbox", "\\textbf", "\\textit")
MATRICES = {
    "matrix": ("", ""), "pmatrix": ("(", ")"), "bmatrix": ("[", "]"), "Bmatrix": ("\\{", "\\}"), "vmatrix": ("|", "|"), "Vmatrix": ("\\|", "\\|"),
    "smallmatrix": ("", ""), "cases": ("\\{", ""), "aligned": ("", ""), "gathered": ("", ""), "split": ("", ""),
}  # fmt: skip
FUNCTIONS = (
    "arccos", "arcsin", "arctan", "arg", "cos", "cosh", "cot", "coth", "csc", "deg", "det", "dim", "exp", "gcd", "hom", "inf", "ker",
    "lg", "lim", "liminf", "limsup", "ln", "log", "max", "min", "Pr", "sec", "sin", "sinh", "sup", "tan", "tanh",
)  # fmt: skip
LIMITS = {"\\" + f for f in ("lim", "liminf", "limsup", "max", "min", "sup", "inf", "det", "gcd", "Pr")}  # what goes below these
SUMS = {
    "\\sum": "∑", "\\prod": "∏", "\\coprod": "∐", "\\bigcup": "⋃", "\\bigcap": "⋂", "\\bigoplus": "⨁", "\\bigotimes": "⨂", "\\bigodot": "⨀",
    "\\biguplus": "⨄", "\\bigsqcup": "⨆", "\\bigvee": "⋁", "\\bigwedge": "⋀",
}  # fmt: skip
INTEGRALS = {"\\int": "∫", "\\iint": "∬", "\\iiint": "∭", "\\oint": "∮"}
SPACES = {"\\,": 0.17, "\\:": 0.22, "\\;": 0.28, "\\!": -0.1, "\\ ": 0.3, "~": 0.3, "\\quad": 1.0, "\\qquad": 2.0, "\\enspace": 0.5, "\\thinspace": 0.17}
CHARS = {
    "\\{": "{", "\\}": "}", "\\|": "‖", "\\$": "$", "\\%": "%", "\\&": "&", "\\#": "#", "\\_": "_", "-": "−", "*": "∗", "'": "′",
    "\\lbrace": "{", "\\rbrace": "}", "\\langle": "⟨", "\\rangle": "⟩", "\\lfloor": "⌊", "\\rfloor": "⌋", "\\lceil": "⌈", "\\rceil": "⌉",
    "\\vert": "|", "\\Vert": "‖", "\\lvert": "|", "\\rvert": "|", "\\lVert": "‖", "\\rVert": "‖", "\\lbrack": "[", "\\rbrack": "]",
    "\\colon": ":", "\\ldots": "…", "\\dots": "…", "\\cdots": "⋯", "\\vdots": "⋮", "\\ddots": "⋱", "\\prime": "′", "\\backslash": "\\",
    "\\le": "≤", "\\ge": "≥", "\\ne": "≠", "\\to": "→", "\\gets": "←", "\\land": "∧", "\\lor": "∨", "\\lnot": "¬", "\\iff": "⟺", "\\implies": "⟹",
}  # fmt: skip
AMSMATH = {"\\dfrac", "\\tfrac", "\\cfrac", "\\binom", "\\dbinom", "\\tbinom", "\\overset", "\\underset", "\\text", "\\boldsymbol", "\\operatorname",
           "\\operatorname*", "\\iint", "\\iiint", "\\dddot", "\\overleftarrow", "\\implies", "\\lvert", "\\rvert", "\\lVert", "\\rVert"}  # fmt: skip


@lru_cache(maxsize=None)
def characters() -> dict[str, str]:
    """How a symbol looks, by its command."""
    found = {s["cmd"]: s["char"] for g in symbol_groups() for s in g["symbols"] if s.get("char") and re.fullmatch(r"\\(?:[A-Za-z]+|.)", s["cmd"])}
    return {**found, **SUMS, **INTEGRALS, **CHARS}


@lru_cache(maxsize=None)
def _packages() -> dict[str, str]:
    return {s["cmd"]: s["package"] for g in symbol_groups() for s in g["symbols"] if s.get("package")}


def look(tex: str) -> str:
    """The characters that stand for a symbol on the screen."""
    if tex[1:] in FUNCTIONS and tex[0] == "\\":
        return {"liminf": "lim inf", "limsup": "lim sup"}.get(tex[1:], tex[1:])
    return characters().get(tex, tex)


def packages(row: Row) -> list[str]:
    """What LaTeX has to load for this."""
    need = set()

    def walk(r: Row) -> None:
        for n in r:
            if n.tex in AMSMATH or (n.kind == "matrix" and n.tex):
                need.add("amsmath")
            if n.tex in ("\\mathbb", "\\mathfrak"):
                need.add("amssymb")
            if n.tex in ("\\mathscr", "\\bm"):
                need.add({"\\mathscr": "mathrsfs", "\\bm": "bm"}[n.tex])
            if n.kind == "sym" and n.tex in _packages():
                need.add(_packages()[n.tex])
            for s in n.slots:
                walk(s)

    walk(row)
    return sorted(need)


# ── reading ──

_TOKEN = re.compile(r"\\[A-Za-z]+\*?|\\.|%[^\n]*(?:\n|$)|\s+|.", re.S)


class _Reader:
    def __init__(self, tex: str):
        self.tex = tex
        self.tokens = [(m[0], m.start(), m.end()) for m in _TOKEN.finditer(tex)]
        for i, (word, a, _) in enumerate(self.tokens):  # a star belongs to few commands
            if len(word) > 2 and word.endswith("*") and word[0] == "\\" and word != "\\operatorname*":
                self.tokens[i : i + 1] = [(word[:-1], a, a + len(word) - 1), ("*", a + len(word) - 1, a + len(word))]
        self.at = 0

    def peek(self) -> str:
        return self.tokens[self.at][0] if self.at < len(self.tokens) else ""

    def next(self) -> str:
        word = self.peek()
        if not word:
            raise FormulaError("end")
        self.at += 1
        return word

    def skip(self) -> None:
        while self.peek().isspace():
            self.at += 1

    def where(self) -> int:
        return self.tokens[self.at][1] if self.at < len(self.tokens) else len(self.tex)

    def group(self) -> str:
        """The text of the {…} that comes now, braces included."""
        start, depth = self.where(), 0
        while True:
            word = self.next()
            depth += (word == "{") - (word == "}")
            if depth == 0:
                return self.tex[start : self.where()]

    def row(self, stop: tuple = ()) -> Row:
        """Up to one of the words in `stop`, which is left to be read."""
        out, over = Row(), None
        while True:
            word = self.peek()
            if not word:
                if stop and "" not in stop:
                    raise FormulaError(stop[0])
                break
            if word in stop:
                break
            if word in ("}", "\\right", "\\end"):
                raise FormulaError(word)
            if word in ("\\over", "\\choose"):
                self.next()
                over, out = (word, out), Row()
                continue
            node = self.piece(out)
            if node:
                out.put(len(out), [node])
        if over:
            return Row([Node("frac", "\\frac" if over[0] == "\\over" else "\\binom", [over[1], out])])
        return out

    def argument(self) -> Row:
        self.skip()
        if self.peek() == "{":
            self.next()
            inside = self.row(("}",))
            self.next()
            return inside
        out = Row()
        if self.peek() in ("", "}", "&", "^", "_", "\\\\", "\\right", "\\end"):
            raise FormulaError("argument")
        node = self.piece(out)
        out.put(0, [node] if node else [])
        return out

    def text(self) -> Row:
        self.skip()
        if self.peek() != "{":
            raise FormulaError("{")
        inside = self.group()[1:-1]
        if re.search(r"[\\$%{}]", inside):
            raise _Unsure
        return Row([Node("sym", c) for c in re.sub(r"\s+", " ", inside)])

    def delimiter(self) -> str:
        self.skip()
        return self.next()

    def cells(self, stop: str) -> tuple[list[Row], int]:
        rows: list[list[Row]] = [[]]
        while True:
            rows[-1].append(self.row(("&", "\\\\", stop) if stop else ("&", "\\\\", "")))
            word = self.peek()
            if word == stop or not word:
                break
            self.next()
            if word == "\\\\":
                if self.peek() in ("*", "[") or (self.peek().isspace() and self.tokens[self.at + 1 :] and self.tokens[self.at + 1][0] == "["):
                    raise _Unsure
                rows.append([])
        if len(rows) > 1 and len(rows[-1]) == 1 and not rows[-1][0]:
            rows.pop()
        cols = max(len(r) for r in rows)
        return [cell for r in rows for cell in (*r, *(Row() for _ in range(cols - len(r))))], cols

    def raw_environment(self, start: int, name: str) -> Node:
        depth = 1
        while depth:
            word = self.next()
            if word in ("\\begin", "\\end") and self.peek() == "{" and self.group()[1:-1] == name:
                depth += 1 if word == "\\begin" else -1
        return Node("raw", self.tex[start : self.where()])

    def piece(self, before: Row) -> Node | None:
        start, back = self.where(), self.at
        word = self.next()
        if word.isspace():
            return None
        try:
            return self._piece(word, before, start)
        except _Unsure:
            self.at = back + 1
            if word == "\\begin":
                return self.raw_environment(start, self.group()[1:-1])
            return self.raw(start)

    def raw(self, start: int) -> Node:
        """A command that is not known here, with its arguments."""
        while self.peek() in ("{", "["):
            if self.peek() == "{":
                self.group()
            elif "]" in self.tex[self.where() :]:
                while self.next() != "]":
                    pass
            else:
                break
        return Node("raw", self.tex[start : self.where()])

    def _piece(self, word: str, before: Row, start: int) -> Node | None:
        if word == "{":
            inside = self.row(("}",))
            self.next()
            return inside[0] if len(inside) == 1 and inside[0].kind == "frac" else Node("group", "", [inside])
        if word in ("^", "_"):
            slot = self.argument()
            last = before[-1] if before else None
            if last and last.kind == "script" and len(last.slots) == 1 and last.tex != word:
                add_script(last, word, slot)
                return None
            return Node("script", word, [slot])
        if word in FRACTIONS or word in STACKS:
            kind = "frac" if word in FRACTIONS else "stack"
            if self.peek() == "[":
                raise _Unsure
            return Node(kind, word, [self.argument(), self.argument()])
        if word == "\\sqrt":
            self.skip()
            if self.peek() != "[":
                return Node("sqrt", word, [self.argument()])
            self.next()
            index = self.row(("]",))
            self.next()
            return Node("root", word, [index, self.argument()])
        if word in ACCENTS:
            return Node("accent", word, [self.argument()])
        if word in STYLES:
            return Node("style", word, [self.argument()])
        if word in TEXTS:
            return Node("text", word, [self.text()])
        if word == "\\left":
            left = self.delimiter()
            inside = self.row(("\\right",))
            self.next()
            return Node("fence", f"{left} {self.delimiter()}", [inside])
        if word == "\\begin":
            name = self.group()[1:-1]
            if name not in MATRICES:
                raise _Unsure
            cells, cols = self.cells("\\end")
            self.next()
            if self.group()[1:-1] != name:
                raise FormulaError("\\end")
            return Node("matrix", name, cells, cols)
        if word[0] == "%":
            return Node("raw", word)
        if word[0] != "\\" or word in characters() or word in SPACES or word[1:] in FUNCTIONS:
            return Node("sym", word)
        return self.raw(start)


class _Unsure(Exception):
    """This is TeX that would change if it were taken apart."""


def add_script(node: Node, which: str, slot: Row) -> None:
    """Give a subscript a superscript too, or the reverse."""
    slot.owner = node
    node.slots.insert(0 if which == "_" else 1, slot)
    node.tex = "_^"


def parse(tex: str, lines: bool = False, dialect: str = "latex") -> Row:
    """`lines`: the inside of align and the like, with & and \\\\ of its own. Of the dialects, only Typst is read in another way."""
    if dialect == "typst":
        from . import typst_math

        return typst_math.parse(tex)
    reader = _Reader(tex.strip())
    try:
        if not lines:
            return reader.row()
        cells, cols = reader.cells("")
    except (_Unsure, RecursionError) as e:  # hundreds of braces within each other
        if not lines and isinstance(e, _Unsure):
            raise
        return Row([Node("raw", tex.strip())])
    return Row([Node("matrix", "", cells, cols)])


# ── writing ──


def _join(parts: list[str]) -> str:
    out = ""
    for p in parts:
        if p and out and re.search(r"\\[A-Za-z]+$", out) and p[0].isalpha():
            out += " "
        out += p
    return out


def _braced(row: Row, dialect: str) -> str:
    return "{" + to_tex(row, dialect) + "}"


def _script(row: Row, dialect: str) -> str:
    one = len(row) == 1 and row[0].kind == "sym" and len(row[0].tex) == 1
    return row[0].tex if one else _braced(row, dialect)


_SPACED = {"=", "+", "-", "<", ">"}
_PLAIN_STYLE = {"\\mathbf": "\\bf", "\\boldsymbol": "\\bf", "\\mathrm": "\\rm", "\\mathit": "\\it", "\\mathtt": "\\tt", "\\mathcal": "\\cal"}


def _node(n: Node, dialect: str) -> str:
    s = [to_tex(x, dialect) for x in n.slots]
    plain = dialect == "plain"
    if n.kind in ("sym", "raw"):
        return n.tex
    if n.kind == "group":
        return "{" + s[0] + "}"
    if n.kind == "script":
        return "".join(w + _script(x, dialect) for w, x in ((n.tex[i], n.slots[i]) for i in range(len(n.slots))))
    if n.kind == "frac":
        if plain:
            return "{" + s[0] + (" \\choose " if "binom" in n.tex else " \\over ") + s[1] + "}"
        name = "\\frac" if dialect == "context" and n.tex in ("\\cfrac",) else n.tex
        return f"{name}{{{s[0]}}}{{{s[1]}}}"
    if n.kind == "stack":
        if plain:
            over, base = (s[0], s[1]) if n.tex != "\\underset" else ("", s[1])
            return f"\\mathop{{{base}}}\\limits" + (f"^{{{over}}}" if over else f"_{{{s[0]}}}")
        return f"{n.tex}{{{s[0]}}}{{{s[1]}}}"
    if n.kind == "sqrt":
        return f"\\sqrt{{{s[0]}}}"
    if n.kind == "root":
        return f"\\root {s[0]} \\of {{{s[1]}}}" if plain else f"\\sqrt[{s[0]}]{{{s[1]}}}"
    if n.kind == "text":
        words = "".join(x.tex for x in n.slots[0])
        face = {"\\textbf": "\\bf ", "\\textit": "\\it ", "\\emph": "\\it ", "\\texttt": "\\tt ", "\\textsf": "\\ss "}.get(n.tex, "")
        if plain:
            return f"\\hbox{{{face.replace(chr(92) + 'ss ', '')}{words}}}"
        return f"\\text{{{face}{words}}}" if dialect == "context" else f"{n.tex}{{{words}}}"
    if n.kind == "style" and plain:
        if n.tex.startswith("\\operatorname"):
            return f"\\mathop{{\\rm {s[0]}}}"
        if n.tex in _PLAIN_STYLE:
            return f"{{{_PLAIN_STYLE[n.tex]} {s[0]}}}"
    if n.kind == "style" and dialect == "context" and n.tex.startswith("\\operatorname"):
        return f"\\mfunction{{{s[0]}}}" + ("\\limits" if n.tex.endswith("*") else "")
    if n.kind in ("accent", "style"):
        return f"{n.tex}{{{s[0]}}}"
    if n.kind == "fence":
        left, right = n.tex.split(" ")
        return _join(["\\left" + left, *([" "] if left[-1].isalpha() else []), s[0], "\\right" + right])
    lines = [s[i : i + n.cols] for i in range(0, len(s), n.cols)]
    if not n.tex:
        return " \\\\\n".join(" & ".join(x) for x in lines)
    left, right = MATRICES[n.tex]
    if n.tex in ("aligned", "split", "gathered") and dialect != "latex":
        name = "displaylines" if n.tex == "gathered" else "eqalign"
        if plain:
            return f"\\{name}{{" + " ".join(" & ".join(x) + " \\cr" for x in lines) + "}"
        return "\\startalign " + " ".join("\\NC " + " \\NC ".join(x) + " \\NR" for x in lines) + " \\stopalign"
    if plain:
        if n.tex == "cases":  # what stands in its second column is text
            lines = [[_words(n.slots[r * n.cols + c]) if c == 1 else x for c, x in enumerate(line)] for r, line in enumerate(lines)]
        inside = " ".join(" & ".join(x) + " \\cr" for x in lines)
        if n.tex in ("cases", "pmatrix", "matrix"):
            return f"\\{n.tex}{{{inside}}}"
        inside = f"\\matrix{{{inside}}}"
        return f"\\left{left}{inside}\\right{right}" if left else inside
    if dialect == "context":
        inside = " ".join("\\NC " + " \\NC ".join(x) + " \\NR" for x in lines)
        if n.tex == "cases":
            return f"\\startcases {inside} \\stopcases"
        around = f"[left={{\\left{left}}},right={{\\right{right}}}]" if left else ""
        return f"\\startmatrix{around} {inside} \\stopmatrix"
    return f"\\begin{{{n.tex}}} " + " \\\\ ".join(" & ".join(x) for x in lines) + f" \\end{{{n.tex}}}"


def _words(row: Row) -> str:
    """A row of a formula where TeX expects text: only what is no text goes between dollars."""
    out, rest = [], []

    def flush() -> None:
        if tex := to_tex(rest, "plain"):
            out.append(f"${tex}$")
        rest.clear()

    for n in row:
        if n.kind == "text":
            flush()
            out.append("".join(x.tex for x in n.slots[0]))
        else:
            rest.append(n)
    flush()
    return "".join(out)


def to_tex(row: Row, dialect: str = "latex") -> str:
    if dialect == "typst":
        from . import typst_math

        return typst_math.write(row)
    parts = []
    for i, n in enumerate(row):
        tex = _node(n, dialect)
        spaced = n.kind == "sym" and (n.tex in _SPACED or n.tex in _relations()) and 0 < i < len(row) - 1 and row[i - 1].tex != "="
        parts.append(f" {tex} " if spaced else tex)
    return re.sub(r"(?<!\\) {2,}", " ", _join(parts)).strip(" ") if not any(n.kind == "raw" for n in row) else _join(parts)


@lru_cache(maxsize=None)
def _relations() -> frozenset:
    """Symbols that TeX sets with room on both sides: the source has it too then."""
    found = {s["cmd"] for g in symbol_groups() if re.search("relation|arrow", g["group"], re.I) for s in g["symbols"]}
    return frozenset(found | {"\\le", "\\ge", "\\ne", "\\to", "\\approx", "\\equiv", "\\in", "\\cdot", "\\times", "\\pm"})


# ── formulas within a document ──

LINED = ("align", "align*", "gather", "gather*", "multline", "multline*", "eqnarray", "eqnarray*", "alignat", "alignat*", "flalign", "flalign*")
_ENVS = "|".join(re.escape(e) for e in ("equation", "equation*", "displaymath", "math", *(x for x in LINED if not x.startswith("alignat"))))
_FORMULAS = re.compile(
    r"(?P<skip>(?<!\\)(?:\\\\)*%[^\n]*|\\begin\{(?P<verb>verbatim\*?|lstlisting|minted|comment)\}.*?\\end\{(?P=verb)\}|\\verb\*?(?P<bar>[^A-Za-z\s*]).*?(?P=bar)|\\\$)"
    r"|\$\$(?P<display>.+?)\$\$"
    r"|\$(?P<inline>(?:\\.|(?!\n[ \t]*\n)[^$\\])+)\$"
    r"|(?<!\\)\\\[(?P<bracket>.+?)\\\]"
    r"|(?<!\\)\\\((?P<paren>.+?)\\\)"
    rf"|\\begin\{{(?P<env>{_ENVS})\}}(?P<body>.*?)\\end\{{(?P=env)\}}"
    r"|\\startformula(?![A-Za-z])(?P<context>.*?)\\stopformula(?![A-Za-z])",
    re.S,
)


class Found:
    """A formula in a text: where it is, where its inside is, and how it is set off."""

    def __init__(self, start: int, end: int, inner: tuple[int, int], kind: str, body: str):
        self.start, self.end, self.inner, self.kind, self.body = start, end, inner, kind, body

    @property
    def lines(self) -> bool:
        return self.kind in LINED


LONGEST = 20_000  # characters. Two signs that are further apart do not belong together, or nobody would edit what is between them


def formula_at(text: str, at: int, dialect: str = "latex") -> Found | None:
    """The formula that the cursor is in, or at an edge of."""
    found = _formula_at(text, at, dialect)
    return found if found and len(found.body) <= LONGEST else None


def _formula_at(text: str, at: int, dialect: str) -> Found | None:
    if dialect == "typst":
        from .places import mark

        dollars: list[int] = []
        mark(text, 0, [], dollars=dollars)
        for a, b in zip(dollars[::2], dollars[1::2]):  # noqa: B905
            if a <= at <= b + 1:
                body = text[a + 1 : b]
                return Found(a, b + 1, (a + 1, b), "display" if body[:1].isspace() and body[-1:].isspace() else "inline", body)
        return None
    for m in _FORMULAS.finditer(calm(text)):
        if m.start() > at:
            break
        if m.end() < at or m["skip"]:
            continue
        for name, kind in (("inline", "inline"), ("paren", "inline"), ("display", "display"), ("bracket", "display"), ("context", "display"), ("body", "")):
            if m[name] is not None:
                kind = kind or {"displaymath": "display", "math": "inline"}.get(m["env"], m["env"])
                return Found(m.start(), m.end(), m.span(name), kind, text[slice(*m.span(name))])
    return None


KINDS = {"latex": ("inline", "display", "equation"), "plain": ("inline", "display"), "context": ("inline", "display", "equation"), "typst": ("inline", "display")}


def wrap(tex: str, kind: str, dialect: str = "latex") -> str:
    """A formula as it goes into the document."""
    if dialect == "typst":
        end = "\n" if "//" in tex.rsplit("\n", 1)[-1] else ""  # a comment would swallow the dollar
        if kind == "inline":
            return f"${tex}{end}$"
        if "\n" not in tex and not end:
            return f"$ {tex} $"
    if kind == "inline":
        return f"${tex}$"
    inside = "\n".join("  " + line for line in tex.split("\n"))
    if dialect == "typst":
        return f"$\n{inside}\n$"
    if dialect == "plain":
        return f"$$\n{inside}\n$$"
    if dialect == "context":
        formula = f"\\startformula\n{inside}\n\\stopformula"
        return formula if kind == "display" else f"\\startplaceformula\n{formula}\n\\stopplaceformula"
    if kind == "display":
        return f"\\[\n{inside}\n\\]"
    return f"\\begin{{{kind}}}\n{inside}\n\\end{{{kind}}}"
