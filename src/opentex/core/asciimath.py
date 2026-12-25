"""Formulas in ASCIIMath (asciimath.org), written from the pieces that core/formula.py reads.

What ASCIIMath has no word for is written as its character, which it takes as it is. What this module cannot say at all is
given as the TeX, in quotation marks, and named, so that nobody takes it for done."""

from __future__ import annotations

import re

from .formula import FUNCTIONS, INTEGRALS, MATRICES, SPACES, FormulaError, Node, Row, look, parse

WORDS = {
    **{"\\" + g: g for g in (
        "alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu xi pi rho sigma tau upsilon phi varphi "
        "chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi Omega sum prod int oint aleph quad cdots vdots ddots").split()},
    "\\cdot": "*", "*": "**", "\\ast": "**", "\\star": "***", "/": "//", "\\backslash": "\\\\", "\\setminus": "\\\\", "\\times": "xx",
    "\\ltimes": "|><", "\\rtimes": "><|", "\\bowtie": "|><|", "\\div": "-:", "\\circ": "@", "\\oplus": "o+", "\\otimes": "ox", "\\odot": "o.",
    "\\wedge": "^^", "\\land": "^^", "\\bigwedge": "^^^", "\\vee": "vv", "\\lor": "vv", "\\bigvee": "vvv", "\\cap": "nn", "\\bigcap": "nnn",
    "\\cup": "uu", "\\bigcup": "uuu", "\\ne": "!=", "\\neq": "!=", "<": "lt", ">": "gt", "\\lt": "lt", "\\gt": "gt", "\\le": "le", "\\leq": "le",
    "\\ge": "ge", "\\geq": "ge", "\\leqslant": "le", "\\geqslant": "ge", "\\ll": "mlt", "\\gg": "mgt", "\\prec": "-<", "\\preceq": "-<=",
    "\\succ": ">-", "\\succeq": ">-=", "\\in": "in", "\\notin": "!in", "\\subset": "sub", "\\supset": "sup", "\\subseteq": "sube",
    "\\supseteq": "supe", "\\equiv": "-=", "\\cong": "~=", "\\approx": "~~", "\\propto": "prop", "\\neg": "not", "\\lnot": "not",
    "\\Rightarrow": "=>", "\\implies": "=>", "\\Leftrightarrow": "<=>", "\\iff": "<=>", "\\forall": "AA", "\\exists": "EE", "\\bot": "_|_",
    "\\perp": "_|_", "\\top": "TT", "\\vdash": "|--", "\\models": "|==", "\\partial": "del", "\\nabla": "grad", "\\pm": "+-", "\\mp": "-+",
    "\\emptyset": "O/", "\\varnothing": "O/", "\\infty": "oo", "\\therefore": ":.", "\\because": ":'", "\\ldots": "...", "\\dots": "...",
    "\\angle": "/_", "\\triangle": "/_\\", "\\qquad": "qquad", "\\diamond": "diamond", "\\square": "square", "\\Box": "square",
    "\\uparrow": "uarr", "\\downarrow": "darr", "\\rightarrow": "->", "\\to": "->", "\\leftarrow": "larr", "\\gets": "larr",
    "\\leftrightarrow": "harr", "\\Leftarrow": "lArr", "\\rightarrowtail": ">->", "\\twoheadrightarrow": "->>", "\\mapsto": "|->",
    "\\lfloor": "|__", "\\rfloor": "__|", "\\lceil": "|~", "\\rceil": "~|", "\\langle": "(:", "\\rangle": ":)", "\\{": "{", "\\}": "}",
    "\\lbrace": "{", "\\rbrace": "}", "\\mid": "|", "\\vert": "|", "\\lvert": "|", "\\rvert": "|", "\\bmod": "mod", "\\prime": "'",
    "\\lbrack": "[", "\\rbrack": "]",
}  # fmt: skip
KNOWN = {"arccos", "arcsin", "arctan", "cos", "cosh", "cot", "coth", "csc", "det", "dim", "exp", "gcd", "lim", "ln", "log", "max", "min", "sec",
         "sin", "sinh", "tan", "tanh"}  # fmt: skip
FACES = {"\\mathbf": "bb", "\\boldsymbol": "bb", "\\bm": "bb", "\\mathbb": "bbb", "\\mathcal": "cc", "\\mathscr": "cc", "\\mathtt": "tt",
         "\\mathfrak": "fr", "\\mathsf": "sf"}  # fmt: skip
ACCENTS = {"\\hat": "hat", "\\widehat": "hat", "\\bar": "bar", "\\overline": "bar", "\\vec": "vec", "\\overrightarrow": "vec", "\\dot": "dot",
           "\\ddot": "ddot", "\\tilde": "tilde", "\\widetilde": "tilde", "\\underline": "ul", "\\underbrace": "ubrace", "\\overbrace": "obrace"}  # fmt: skip
PAIRS = {("|", "|"): "abs", ("\\lvert", "\\rvert"): "abs", ("\\vert", "\\vert"): "abs", ("\\|", "\\|"): "norm", ("\\lVert", "\\rVert"): "norm",
         ("\\Vert", "\\Vert"): "norm", ("\\lfloor", "\\rfloor"): "floor", ("\\lceil", "\\rceil"): "ceil"}  # fmt: skip
QUIET = {"\\displaystyle", "\\textstyle", "\\scriptstyle", "\\limits", "\\nolimits", "\\big", "\\Big", "\\bigg", "\\Bigg", "\\bigl", "\\bigr",
         "\\Bigl", "\\Bigr", "\\biggl", "\\biggr", "\\Biggl", "\\Biggr", "\\bigm", "\\Bigm", "\\middle", "\\nonumber", "\\notag"}  # fmt: skip


def _quoted(text: str) -> str:
    return '"' + text.replace('"', "″") + '"'


class _Writer:
    def __init__(self):
        self.unsaid: list[str] = []  # the TeX that found no words

    def row(self, row: Row, cell: bool = False) -> str:
        """`cell`: within a matrix a comma would begin the next cell."""
        parts: list[str] = []
        i = 0
        while i < len(row):
            n = row[i]
            if n.kind == "sym" and n.tex.isdigit():  # the digits of a number belong together
                number = ""
                while i < len(row) and row[i].kind == "sym" and (
                    row[i].tex.isdigit() or (row[i].tex == "." and i + 1 < len(row) and row[i + 1].tex.isdigit())
                ):
                    number += row[i].tex
                    i += 1
                parts.append(number)
                continue
            if n.kind == "sym" and n.tex == ",":
                between = 0 < i < len(row) - 1 and row[i - 1].tex in (")", "]", "\\}") and row[i + 1].tex in ("(", "[", "\\{")
                parts.append('","' if cell or between else ",")
            elif n.kind == "raw" and n.tex.strip() == "\\not" and i + 1 < len(row):
                i += 1
                after = self.node(row[i])
                parts.append({"in": "!in", "=": "!="}.get(after, f"cancel({after})"))
            elif n.kind == "script":
                said = self.node(n)
                if parts and parts[-1] not in ("(", "[", "{", ","):
                    parts[-1] += said
                else:
                    parts.append("{::}" + said)
            else:
                said = self.node(n)
                if said:
                    parts.append(said)
            i += 1
        text = " ".join(parts)
        text = re.sub(r"(?<![\w:|])([(\[{]) (?=\w)", r"\1", text)
        text = re.sub(r"(?<=\w)([(\[{]) (?=\w)", r"\1", text)
        return re.sub(r"(?<=[\w)\]]) (?=[)\]},](?:\s|$|[\^_]))", "", text)

    def around(self, row: Row) -> str:
        return f"({self.row(row)})"

    def short(self, row: Row) -> str:
        """After ^ and _."""
        said = self.row(row)
        return said if re.fullmatch(r"[A-Za-z]|\d+|oo", said) or (len(row) == 1 and said in WORDS.values() and said.isalpha()) else f"({said})"

    def node(self, n: Node) -> str:
        if n.kind == "sym":
            return self.sign(n.tex)
        if n.kind == "raw":
            return self.raw(n.tex)
        if n.kind == "group":
            said = self.row(n.slots[0])
            return said if len(n.slots[0]) < 2 else f"{{:{said}:}}"
        if n.kind == "script":
            return "".join(n.tex[i] + self.short(s) for i, s in enumerate(n.slots))
        if n.kind == "frac":
            if "binom" in n.tex:
                return f"(({self.row(n.slots[0], True)}),({self.row(n.slots[1], True)}))"
            return f"{self.around(n.slots[0])}/{self.around(n.slots[1])}"
        if n.kind == "stack":
            return ("underset" if n.tex == "\\underset" else "overset") + self.around(n.slots[0]) + self.around(n.slots[1])
        if n.kind == "sqrt":
            return "sqrt" + self.around(n.slots[0])
        if n.kind == "root":
            return "root" + self.around(n.slots[0]) + self.around(n.slots[1])
        if n.kind == "text":
            return _quoted("".join(x.tex for x in n.slots[0]))
        if n.kind == "style":
            if n.tex in FACES:
                return FACES[n.tex] + self.around(n.slots[0])
            if n.tex != "\\mathit" and all(x.kind == "sym" and len(x.tex) == 1 or x.tex in SPACES for x in n.slots[0]):
                return _quoted("".join(" " if x.tex in SPACES else x.tex for x in n.slots[0]))
            return f"{{:{self.row(n.slots[0])}:}}"
        if n.kind == "accent":
            if n.tex in ACCENTS:
                return ACCENTS[n.tex] + self.around(n.slots[0])
            return self.over(n)
        if n.kind == "fence":
            left, right = n.tex.split(" ")
            if (left, right) in PAIRS:
                return PAIRS[left, right] + self.around(n.slots[0])
            return f"{self.edge(left, True)} {self.row(n.slots[0])} {self.edge(right, False)}"
        return self.matrix(n)

    def over(self, n: Node) -> str:
        sign = {"\\overleftarrow": "larr", "\\dddot": "...", "\\check": "ˇ", "\\breve": "˘", "\\acute": "´", "\\grave": "ˋ", "\\mathring": "@"}
        return f"overset({sign.get(n.tex) or look(n.tex)})" + self.around(n.slots[0])

    def edge(self, sign: str, left: bool) -> str:
        if sign == ".":
            return "{:" if left else ":}"
        if sign in ("|", "\\vert", "\\lvert", "\\rvert"):
            return "|:" if left else ":|"
        return self.sign(sign)

    def matrix(self, n: Node) -> str:
        cells = [self.row(s, True) for s in n.slots]
        rows = ["(" + ",".join(cells[i : i + n.cols]) + ")" for i in range(0, len(cells), n.cols)]
        left, right = MATRICES.get(n.tex, ("", ""))
        if n.cols == 1 and len(rows) == 1:
            return cells[0]
        opening = {"": "{:", "\\{": "{", "|": "|:", "\\|": "||:"}.get(left, left)
        closing = {"": ":}", "\\}": "}", "|": ":|", "\\|": ":||"}.get(right, right)
        return opening + ",".join(rows) + closing

    def sign(self, tex: str) -> str:
        if tex in WORDS:
            return WORDS[tex]
        if tex in SPACES:
            return ""
        if tex[0] == "\\" and tex[1:] in FUNCTIONS:
            return tex[1:] if tex[1:] in KNOWN else _quoted(look(tex))
        if tex in INTEGRALS or tex[0] == "\\":
            said = look(tex)
            if said == tex:
                self.unsaid.append(tex)
                return _quoted(tex)
            return said
        return tex

    def raw(self, tex: str) -> str:
        tex = tex.strip()
        if tex in QUIET or not tex or tex[0] == "%":
            return ""
        if m := re.fullmatch(r"\\(?:label|tag\*?)\{([^{}]*)\}", tex):
            return "" if "label" in tex else f'quad "({m[1]})"'
        if m := re.fullmatch(r"\\(p?mod|pod)\{(.*)\}", tex, re.S):
            return f"quad (mod {self.row(parse(m[2]))})"
        if m := re.fullmatch(r"\\(?:text\w*|mbox|hbox)\{(.*)\}", tex, re.S):  # words with formulas among them
            parts = re.split(r"(?<!\\)\$(.*?)(?<!\\)\$", m[1], flags=re.S)
            said = [self.row(parse(p)) if i % 2 else _quoted(re.sub(r"\\([$%&#_{}])", r"\1", p)) if p else "" for i, p in enumerate(parts)]
            if not any(re.search(r"\\[A-Za-z]", p) for p in parts[::2]):
                return " ".join(s for s in said if s)
        if m := re.fullmatch(r"\\(?:mathop|mathrel|mathbin|mathord|ensuremath|boxed|substack|smash)\{(.*)\}", tex, re.S):
            return f"{{:{self.row(parse(m[1].replace(chr(92) * 2, ' , ')))}:}}"
        self.unsaid.append(tex)
        return _quoted(tex)


def from_tex(tex: str) -> tuple[str, list[str]]:
    """A formula in ASCIIMath, on one line, and what of it could only be quoted."""
    tex = re.sub(r"\\begin\{array\}\s*(?:\[\w\])?\s*\{[^{}]*\}", r"\\begin{matrix}", tex).replace("\\end{array}", "\\end{matrix}")
    tex = re.sub(r"\\begin\{(aligned|gathered)\}\s*\[\w\]", r"\\begin{\1}", tex)
    tex = re.sub(r"\\(?:hline|toprule|midrule|bottomrule)(?![A-Za-z])|(?<=\\\\)\s*\[-?[\d.]+\w\w\]", "", tex)
    writer = _Writer()
    try:
        said = writer.row(parse(tex))
    except FormulaError:
        return _quoted(re.sub(r"\s+", " ", tex)), [tex]
    return re.sub(r"\s+", " ", said).strip(), writer.unsaid
