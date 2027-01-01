"""Formulas from where their signs stand on the page.

A PDF says nothing about a formula except which sign is where. That is enough, though: what is small and raised is an exponent,
what is above and below a rule is a fraction, and what a large bracket reaches over is a matrix. So this is TeX's work the other
way around. Nothing is guessed: what does not fit is reported (`doubt`), and the document then shows a picture of it."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .pdfread import Box, Char

WORDS = frozenset(
    "arccos arcsin arctan arg cos cosh cot coth csc deg det dim exp gcd hom inf ker lg lim liminf limsup ln log max min Pr sec sin sinh sup tan tanh".split()
)
LIMITS = frozenset("det gcd inf lim liminf limsup max min Pr sup".split())
_NAMED = {
    **dict(zip("αβγδϵζηθικλμνξπρστυϕχψω", "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau upsilon phi chi psi omega".split())),  # noqa: B905 - Python 3.8
    **dict(zip("εϑϖϱςφ", "varepsilon vartheta varpi varrho varsigma varphi".split())),  # noqa: B905 - Python 3.8
    **dict(zip("ΓΔΘΛΞΠΣΥΦΨΩ", "Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega".split())),  # noqa: B905 - Python 3.8
    "∆": "Delta", "Ω": "Omega", "µ": "mu", "≤": "le", "≥": "ge", "≠": "neq", "≡": "equiv", "∼": "sim", "≃": "simeq", "≈": "approx", "≅": "cong", "∝": "propto", "≪": "ll", "≫": "gg",
    "⩽": "leqslant", "⩾": "geqslant", "≺": "prec", "≻": "succ", "⪯": "preceq", "⪰": "succeq", "≲": "lesssim", "≳": "gtrsim", "≜": "triangleq", "≍": "asymp",
    "⊂": "subset", "⊃": "supset", "⊆": "subseteq", "⊇": "supseteq", "⊊": "subsetneq", "⊑": "sqsubseteq", "⊒": "sqsupseteq", "∈": "in", "∋": "ni", "∉": "notin", "∅": "emptyset", "∪": "cup", "∩": "cap", "∖": "setminus",
    "∧": "wedge", "∨": "vee", "¬": "neg", "∀": "forall", "∃": "exists", "∄": "nexists", "⊥": "perp", "⊤": "top", "⊢": "vdash", "⊣": "dashv", "⊨": "vDash", "⊩": "Vdash", "∥": "parallel", "∦": "nparallel",
    "±": "pm", "∓": "mp", "×": "times", "÷": "div", "·": "cdot", "⋅": "cdot", "∗": "ast", "⋆": "star", "◦": "circ", "∘": "circ", "•": "bullet", "∙": "bullet", "⊕": "oplus", "⊖": "ominus", "⊗": "otimes", "⊘": "oslash", "⊙": "odot",
    "†": "dagger", "‡": "ddagger", "⊎": "uplus", "⊓": "sqcap", "⊔": "sqcup", "⋄": "diamond", "≀": "wr", "∐": "coprod", "⨿": "amalg", "△": "triangle", "▽": "triangledown", "□": "square", "■": "blacksquare", "◇": "lozenge", "♦": "blacklozenge",
    "→": "to", "←": "leftarrow", "↔": "leftrightarrow", "⇒": "Rightarrow", "⇐": "Leftarrow", "⇔": "Leftrightarrow", "↑": "uparrow", "↓": "downarrow", "⇑": "Uparrow", "⇓": "Downarrow", "↦": "mapsto", "⟶": "longrightarrow", "⟵": "longleftarrow",
    "⟹": "Longrightarrow", "⟸": "Longleftarrow", "⟺": "Longleftrightarrow", "⟼": "longmapsto", "↗": "nearrow", "↘": "searrow", "↖": "nwarrow", "↙": "swarrow", "⇀": "rightharpoonup", "⇌": "rightleftharpoons", "↪": "hookrightarrow", "⇝": "rightsquigarrow", "↠": "twoheadrightarrow",
    "∞": "infty", "∂": "partial", "∇": "nabla", "ℏ": "hbar", "ℓ": "ell", "ℜ": "Re", "ℑ": "Im", "ℵ": "aleph", "℘": "wp", "∠": "angle", "√": "surd", "′": "prime", "…": "ldots", "⋯": "cdots", "⋮": "vdots", "⋱": "ddots", "ı": "imath", "ȷ": "jmath",
    "∑": "sum", "∏": "prod", "∫": "int", "∬": "iint", "∭": "iiint", "∮": "oint", "⋃": "bigcup", "⋂": "bigcap", "⋁": "bigvee", "⋀": "bigwedge", "⨁": "bigoplus", "⨂": "bigotimes", "⨀": "bigodot", "⨄": "biguplus", "⨆": "bigsqcup",
    "⟨": "langle", "⟩": "rangle", "〈": "langle", "〉": "rangle", "⌈": "lceil", "⌉": "rceil", "⌊": "lfloor", "⌋": "rfloor", "‖": "|", "∣": "mid", "♯": "sharp", "♭": "flat", "♮": "natural", "∴": "therefore", "∵": "because", "⊲": "triangleleft", "⊳": "triangleright", "∁": "complement", "♠": "spadesuit", "♥": "heartsuit", "♣": "clubsuit", "✓": "checkmark",
    "§": "S", "£": "pounds",
}  # fmt: skip
_PLAIN = {"−": "-", "–": "-", "‐": "-", "—": "-", "∶": ":", "’": "'", "{": "\\{", "}": "\\}", "#": "\\#", "%": "\\%", "&": "\\&", "_": "\\_", "$": "\\$", "\\": "\\backslash ", "⁄": "/", "∕": "/", "⁢": "", "⁡": "", "˙": "\\cdot "}
_OVER = {"ˆ": "hat", "^": "hat", "̂": "hat", "˜": "tilde", "~": "tilde", "̃": "tilde", "¯": "bar", "̄": "bar", "‾": "bar", "⃗": "vec", "˙": "dot", "̇": "dot", "¨": "ddot", "̈": "ddot", "ˇ": "check", "̌": "check", "˘": "breve", "̆": "breve", "´": "acute", "`": "grave", "˚": "mathring"}
# TeX's extension font by number
_EX_OPS = {
    **dict.fromkeys((80, 88), "sum"), **dict.fromkeys((81, 89), "prod"), **dict.fromkeys((82, 90), "int"), **dict.fromkeys((83, 91), "bigcup"), **dict.fromkeys((84, 92), "bigcap"), **dict.fromkeys((85, 93), "biguplus"), **dict.fromkeys((86, 94), "bigwedge"),
    **dict.fromkeys((87, 95), "bigvee"), **dict.fromkeys((96, 97), "coprod"), **dict.fromkeys((72, 73), "oint"), **dict.fromkeys((70, 71), "bigsqcup"), **dict.fromkeys((74, 75), "bigodot"), **dict.fromkeys((76, 77), "bigoplus"), **dict.fromkeys((78, 79), "bigotimes"),
}  # fmt: skip
_EX_DELIMITERS = {
    "(": (0, 16, 18, 32), ")": (1, 17, 19, 33), "[": (2, 104, 20, 34), "]": (3, 105, 21, 35), "\\lfloor ": (4, 106, 22, 36), "\\rfloor ": (5, 107, 23, 37), "\\lceil ": (6, 108, 24, 38), "\\rceil ": (7, 109, 25, 39),
    "\\{": (8, 110, 26, 40), "\\}": (9, 111, 27, 41), "\\langle ": (10, 68, 28, 42), "\\rangle ": (11, 69, 29, 43), "/": (14, 46, 30, 44), "\\backslash ": (15, 47, 31, 45),
}  # fmt: skip
_EX_SIGN = {n: (sign, size) for sign, codes in _EX_DELIMITERS.items() for size, n in enumerate(codes, 1)}
_EX_PIECES = {**dict.fromkeys((48, 64, 66), "("), **dict.fromkeys((49, 65, 67), ")"), **dict.fromkeys((50, 52, 54), "["), **dict.fromkeys((51, 53, 55), "]"), **dict.fromkeys((56, 58, 60, 62), "\\{"), **dict.fromkeys((57, 59, 61), "\\}"), 12: "|", 13: "\\|"}
_LEFT = ("(", "[", "\\{", "\\langle ", "\\lfloor ", "\\lceil ")
_RIGHT = (")", "]", "\\}", "\\rangle ", "\\rfloor ", "\\rceil ")
_BIG = ("", "\\big", "\\Big", "\\bigg", "\\Bigg")
OPERATORS = frozenset("sum prod coprod int iint iiint oint bigcup bigcap bigvee bigwedge bigoplus bigotimes bigodot biguplus bigsqcup".split())
_SIDE = frozenset("int iint iiint oint".split())  # whose limits stand beside them
RELATIONS = frozenset("=<>≤≥≠≡∼≃≈≅∝≪≫⩽⩾≺≻⪯⪰≲≳≜≍⊂⊃⊆⊇⊊∈∋∉→←↔⇒⇐⇔↦⟶⟵⟹⟸⟺⊢⊨:")


@dataclass
class Item:
    """A sign, or what several of them have become"""

    tex: str
    x0: float
    x1: float
    y: float
    top: float
    bottom: float
    size: float
    kind: str = ""  # op, word, left, right, bar (a rule), over (an accent), root, piece
    char: Char | None = None
    big: int = 0
    limits: bool = False
    axis: float | None = None  # of a fraction: where its rule is. Its own size says little: TeX sets those within a line smaller

    @property
    def mid(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def middle(self) -> float:
        return (self.top + self.bottom) / 2


@dataclass
class Formula:
    tex: str
    doubts: list[str] = field(default_factory=list)


def is_math(c: Char) -> bool:
    return c.font.math or c.c in _NAMED and c.c not in "·§…•†‡µ£√" or 0x1D400 <= ord(c.c) <= 0x1D7FF or c.c in "−"


def _letter(c: Char) -> str:
    """A letter of a certain alphabet"""
    s, name = c.c, c.font.name
    code = ord(s)
    if 0x1D400 <= code <= 0x1D7FF:  # the alphabets of Unicode, as Word uses them
        import unicodedata

        plain = unicodedata.normalize("NFKC", s)
        said = unicodedata.name(s, "")
        if plain in _NAMED:
            plain = f"\\{_NAMED[plain]} "
            return f"\\boldsymbol{{{plain.strip()}}}" if "BOLD" in said else plain
        for word, command in (("DOUBLE-STRUCK", "mathbb"), ("FRAKTUR", "mathfrak"), ("SCRIPT", "mathcal"), ("MONOSPACE", "mathtt"), ("SANS-SERIF", "mathsf")):
            if word in said:
                return f"\\{command}{{{plain}}}"
        if "BOLD ITALIC" in said:
            return f"\\boldsymbol{{{plain}}}"
        return f"\\mathbf{{{plain}}}" if "BOLD" in said else plain
    if s in "ℝℕℤℚℂℙℍ":
        return f"\\mathbb{{{'RNZQCPH'['ℝℕℤℚℂℙℍ'.index(s)]}}}"
    if s in "ℒℱℋℐℳℛℬℰ":
        return f"\\mathcal{{{'LFHIMRBE'['ℒℱℋℐℳℛℬℰ'.index(s)]}}}"
    if s.isalpha() and s.isascii():
        if re.search(r"MSBM|BBOLD|dsrom|bbm|DoubleStruck", name, re.I):
            return f"\\mathbb{{{s}}}"
        if re.search(r"EUF[MB]|fraktur", name, re.I):
            return f"\\mathfrak{{{s}}}"
        if re.search(r"RSFS|EUS[MB]", name, re.I):
            return f"\\mathscr{{{s}}}" if "RSFS" in name.upper() else f"\\mathcal{{{s}}}"
        if re.search(r"CMSY|CMBSY|MathSymbols|MTSY|txsy|pxsy", name, re.I):
            return f"\\mathcal{{{s}}}"
        if re.search(r"CMMIB", name, re.I):
            return f"\\boldsymbol{{{s}}}"
    if s in _NAMED:
        said = f"\\{_NAMED[s]} "
        return f"\\boldsymbol{{{said.strip()}}}" if c.font.bold and s.isalpha() else said
    return _PLAIN.get(s, s)


def _upright(c: Char) -> bool:
    return c.c.isalpha() and c.c.isascii() and not c.font.italic and not c.font.math


def items_of(chars: list[Char], rules: list[Box]) -> tuple[list[Item], list[str]]:
    out: list[Item] = []
    doubts: list[str] = []
    for c in chars:
        it = Item("", c.x0, c.x1, c.y, c.top, c.bottom, c.size, char=c)
        code = ord(c.c)
        if c.font.extension:
            if code in _EX_OPS:
                it.tex, it.kind = f"\\{_EX_OPS[code]}", "op"
            elif code in _EX_SIGN:
                sign, it.big = _EX_SIGN[code]
                it.tex, it.kind = sign, "left" if sign in _LEFT else "right" if sign in _RIGHT else ""
            elif code in _EX_PIECES:
                it.tex, it.kind = _EX_PIECES[code], "piece"
            elif 112 <= code <= 118:
                it.kind = "root"
            elif 98 <= code <= 103:
                it.tex, it.kind = "widehat" if code < 101 else "widetilde", "over"
            elif 122 <= code <= 125:
                it.tex, it.kind = "brace", "brace"
            elif c.c in "∑∏∫⋃⋂⋁⋀∐∮⨁⨂⨀⨄⨆" or c.c in _NAMED or c.c.isprintable() and c.c in "()[]{}|":
                it.tex, it.kind = _letter(c), "op" if _NAMED.get(c.c) in OPERATORS else ""
            else:
                doubts.append(f"a sign of {c.font.name} with the number {code}")
                it.tex = "?"
        elif c.c == "\ufffd" or ord(c.c) < 32:
            doubts.append(f"a sign of {c.font.name} that has no name")
            it.tex = "?"
        elif c.c == "√":
            it.kind = "root"
        elif _NAMED.get(c.c) in OPERATORS:
            it.tex, it.kind = _letter(c), "op"
        elif c.c in _OVER and (c.c not in "^~`´" or c.font.math) and c.c != "˙" or c.c in "ˆ˜¯ˇ˘˙¨´`" and not c.font.mono:
            it.tex, it.kind = _OVER.get(c.c, "hat"), "over"
        elif c.c == "̸":
            it.kind = "not"
        elif c.c in "([{⟨⌊⌈〈":
            it.tex, it.kind = _letter(c), "left"
        elif c.c in ")]}⟩⌋⌉〉":
            it.tex, it.kind = _letter(c), "right"
        else:
            it.tex = _letter(c)
        out.append(it)
    out += [Item("", r.x0, r.x1, (r.y0 + r.y1) / 2, r.y0, r.y1, 0, "bar") for r in rules if r.w > r.h]
    return out, doubts


def formula(chars: list[Char], rules: list[Box], display: bool = True) -> Formula:
    """One formula, or one line of several"""
    items, doubts = items_of(chars, rules)
    p = _Parser(doubts)
    tex = p.lined(items, display)[0] if items else ""
    tex = re.sub(r" +", " ", tex).strip()
    tex = re.sub(r"(?<=[\w}']) (?=[(\[])|(?<!\\) (?=[}\]),;])", "", tex)
    if tex.count("{") - tex.count("\\{") != tex.count("}") - tex.count("\\}"):
        p.doubts.append("braces that do not match")
    return Formula(tex, p.doubts)


class _Parser:
    def __init__(self, doubts: list[str]):
        self.doubts = doubts
        self.at = 0.0  # the line of the row that was read last

    def whole(self, items: list[Item]) -> str:
        return self.lined(items)[0]

    def lined(self, items: list[Item], top: bool = False) -> tuple[str, float]:
        """The formula, and the line that it stands on"""
        items = self._pieces(self._dots(self._arrows(items)))
        items = self._roots(items)
        items = self._fractions(items)
        items = self._grids(items)
        tex = self._row(items, top)
        return tex, self.at

    # ── what holds other things ──

    @staticmethod
    def _arrows(items: list[Item]) -> list[Item]:
        """TeX's long arrows are two signs that touch."""
        pairs = {("7", "→"): "\\mapsto ", ("-", "→"): "\\longrightarrow ", ("=", "⇒"): "\\Longrightarrow ", ("←", "-"): "\\longleftarrow ", ("⇐", "="): "\\Longleftarrow ", ("⇐", "⇒"): "\\Longleftrightarrow ", ("←", "→"): "\\longleftrightarrow "}
        out: list[Item] = []
        for i in items:  # in the order in which they were printed, which accents need
            last = out[-1] if out and i.char and out[-1].char and abs(out[-1].y - i.y) < 0.1 * i.size else None
            if last and last.x0 <= i.x0 + 0.01 < last.x1 + 0.01 * i.size and (last.char.c != "7" or last.char.font.math):
                a, b = ("-" if x.char.c == "−" else x.char.c for x in (last, i))
                if (a, b) in pairs:
                    long = last.tex == "MAPS"
                    last.tex, last.x1, last.char = "\\longmapsto " if long else pairs[a, b], i.x1, i.char
                    continue
                if (a, b) == ("7", "-"):
                    last.tex, last.x1, last.char = "MAPS", i.x1, i.char
                    continue
            out.append(i)
        return out

    @staticmethod
    def _dots(items: list[Item]) -> list[Item]:
        """Three dots that belong together, in whatever direction"""
        dots = [i for i in items if i.char and i.char.c in ".·⋅" and i.kind == ""]
        used: set[int] = set()
        made = []
        for a in sorted(dots, key=lambda i: (i.x0, i.y)):
            if id(a) in used:
                continue
            for dx, dy, tex in ((0.445, 0, ""), (0, 0.4, "\\vdots "), (0.33, 0.3, "\\ddots "), (0, -0.4, "\\vdots ")):
                row = [a]
                for _ in range(2):
                    row += [i for i in dots if id(i) not in used and i not in row and i.char.c == a.char.c and abs(i.x0 - row[-1].x0 - dx * a.size) < 0.09 * a.size and abs(i.y - row[-1].y - dy * a.size) < 0.13 * a.size][:1]
                if len(row) < 3:
                    continue
                tex = tex or ("\\ldots " if a.char.c == "." else "\\cdots ")
                used |= {id(i) for i in row}
                # Vertical ones reach from the line up to the height of a letter.
                made.append(Item(tex, min(i.x0 for i in row), max(i.x1 for i in row), max(i.y for i in row), min(i.top for i in row), max(i.bottom for i in row), a.size, "done"))
                break
        return [i for i in items if id(i) not in used] + made

    @staticmethod
    def _pieces(items: list[Item]) -> list[Item]:
        """Tall brackets are made of several pieces, one above the other."""
        out = [i for i in items if i.kind != "piece"]
        for p in sorted((i for i in items if i.kind == "piece"), key=lambda i: (round(i.x0), i.top)):
            last = out[-1] if out else None
            if last and last.kind in ("left", "right", "fence") and last.big == 5 and last.tex == p.tex and abs(last.x0 - p.x0) < 0.3 * p.size and p.top - last.bottom < p.size:
                last.bottom = max(last.bottom, p.bottom)
                last.y = last.middle
            else:
                kind = "left" if p.tex in _LEFT else "right" if p.tex in _RIGHT else "fence"
                out.append(Item(p.tex, p.x0, p.x1, p.middle, p.top, p.bottom, p.size, kind, p.char, 5))
        return out

    def _roots(self, items: list[Item]) -> list[Item]:
        while roots := [i for i in items if i.kind == "root"]:
            root = min(roots, key=lambda i: i.x1 - i.x0 + 1000 * (i.bottom - i.top))  # those inside first
            depth = root.bottom
            bars = [b for b in items if b.kind == "bar" and abs(b.x0 - root.x1) < 0.35 * root.size and root.top - 0.5 * root.size < b.y < root.bottom - 0.3 * root.size]
            if not bars:
                self.doubts.append("a root without its line")
                root.kind, root.tex = "", "\\surd "
                continue
            bar = min(bars, key=lambda b: abs(b.y - root.top))
            inside = [i for i in items if i is not root and i is not bar and bar.x0 - 0.1 * root.size <= i.mid <= bar.x1 + 0.1 * root.size and i.middle > bar.y - 0.05 * root.size and i.y < depth + 0.6 * root.size and not (i.kind == "bar" and (i.x1 > bar.x1 + 1 or i.y > depth))]
            index = [i for i in items if i.kind == "" and i.size < 0.65 * root.size and root.x0 - 0.5 * root.size < i.mid < root.x0 + 0.62 * (root.x1 - root.x0) and i.y < root.middle and i.y > root.top - 0.6 * root.size]
            gone = {id(i) for i in (root, bar, *inside, *index)}
            degree = f"[{self._row(index)}]" if index else ""
            body, line = self.lined(inside)
            made = Item(f"\\sqrt{degree}{{{body}}}", min([root.x0, *(i.x0 for i in index)]), bar.x1, line, bar.y, max([depth, *(i.bottom for i in inside)]), root.size, "done")
            items = [i for i in items if id(i) not in gone] + [made]
        return items

    def _fractions(self, items: list[Item]) -> list[Item]:
        while bars := [i for i in items if i.kind == "bar"]:
            bar = max(bars, key=lambda b: b.x1 - b.x0)
            rest = [i for i in items if i is not bar]
            near = [i for i in rest if bar.x0 - 1 <= i.mid <= bar.x1 + 1]
            above = self._reach([i for i in near if i.middle < bar.y], bar.y, -1)
            below = self._reach([i for i in near if i.middle > bar.y], bar.y, 1)
            if above and below:
                size = max([i.size for i in (*above, *below) if i.size] or [10])
                a, b = self.whole(above), self.whole(below)
                # The rule stands on the axis, a quarter of an em above the line.
                made = Item(f"\\frac{{{a}}}{{{b}}}", bar.x0, bar.x1, bar.y + 0.25 * size, min(i.top for i in above), max(i.bottom for i in below), size, "done", axis=bar.y)
                gone = {id(i) for i in (bar, *above, *below)}
            elif below and bar.y > min(i.top for i in below) - 0.6 * max(i.size for i in below):
                name = "bar" if len(below) == 1 else "overline"
                size = max(i.size for i in below)
                line = min(below, key=lambda i: (-i.size, i.x0)).y
                made = Item(f"\\{name}{{{self.whole(below)}}}", bar.x0, bar.x1, line, bar.y, max(i.bottom for i in below), size, "done")
                gone = {id(i) for i in (bar, *below)}
            elif above and bar.y < max(i.bottom for i in above) + 0.5 * max(i.size for i in above):
                size = max(i.size for i in above)
                line = min(above, key=lambda i: (-i.size, i.x0)).y
                made = Item(f"\\underline{{{self.whole(above)}}}", bar.x0, bar.x1, line, min(i.top for i in above), bar.y, size, "done")
                gone = {id(i) for i in (bar, *above)}
            else:
                self.doubts.append("a line that belongs to nothing")
                items = rest
                continue
            items = [i for i in items if id(i) not in gone] + [made]
        return items

    @staticmethod
    def _reach(items: list[Item], y: float, way: int) -> list[Item]:
        """Those that follow each other from the rule on, without a gap as between two rows"""
        out: list[Item] = []
        edge = y
        first = min(items, key=lambda i: abs(i.middle - y), default=None)
        if first and first.size:  # what is much larger than the fraction is in the next row, with its exponents
            its = max(i.size for i in items if abs(i.middle - first.middle) < 0.8 * first.size)
            others = [i.y - 0.9 * i.size if way > 0 else i.y + 0.25 * i.size for i in items if i.size > 1.2 * its]
            if others:
                limit = min(others) if way > 0 else max(others)
                items = [i for i in items if (i.middle < limit if way > 0 else i.middle > limit)]
        for i in sorted(items, key=lambda i: way * (i.top if way > 0 else i.bottom)):
            gap = i.top - edge if way > 0 else edge - i.bottom
            if gap > 0.62 * max(i.size, 6) and i.kind != "bar":
                break
            out.append(i)
            edge = max(edge, i.bottom) if way > 0 else min(edge, i.top)
        return out

    def _grids(self, items: list[Item]) -> list[Item]:
        """What stands in several rows between two tall brackets, or to the right of one"""
        while True:
            tall = sorted((i for i in items if i.big and i.kind in ("left", "fence") and i.bottom - i.top > 1.9 * i.size), key=lambda i: i.bottom - i.top)
            for left in tall:
                right = self._partner(left, items)
                inside = [i for i in items if i is not left and i is not right and i.x0 >= left.x1 - 1 and i.x1 <= (right.x0 + 1 if right else 1e9) and left.top - 0.4 * left.size < i.middle < left.bottom + 0.4 * left.size]
                rows = self._rows(inside)
                if len(rows) < 2:
                    left.big = -abs(left.big)  # only a tall bracket: looked at
                    continue
                cells = self._cells(rows, left.size, cases=right is None)
                body = " \\\\ ".join(" & ".join(self.whole(c) for c in row) for row in cells)
                name = {("(", ")"): "pmatrix", ("[", "]"): "bmatrix", ("|", "|"): "vmatrix", ("\\|", "\\|"): "Vmatrix", ("\\{", "\\}"): "Bmatrix"}.get((left.tex, right.tex if right else ""))
                if len(cells) == 2 and max(map(len, cells)) == 1 and name == "pmatrix" and left.big <= 3:
                    tex = f"\\binom{{{self.whole(cells[0][0])}}}{{{self.whole(cells[1][0])}}}"
                elif left.tex == "\\{" and right is None and max(map(len, cells)) <= 2:
                    tex = f"\\begin{{cases}} {body} \\end{{cases}}"
                elif name and max(map(len, cells)) <= 10:
                    tex = f"\\begin{{{name}}} {body} \\end{{{name}}}"
                else:
                    tex = f"\\left{left.tex}\\begin{{matrix}} {body} \\end{{matrix}}\\right{right.tex if right else '.'}"
                gone = {id(i) for i in (left, right, *inside)}
                made = Item(tex, left.x0, right.x1 if right else max(i.x1 for i in inside), left.middle + 0.25 * left.size, left.top, left.bottom, left.size, "done")
                items = [i for i in items if id(i) not in gone] + [made]
                break
            else:
                for i in items:
                    i.big = abs(i.big)
                return items

    @staticmethod
    def _partner(left: Item, items: list[Item]) -> Item | None:
        want = {"(": ")", "[": "]", "\\{": "\\}", "\\langle ": "\\rangle ", "\\lfloor ": "\\rfloor ", "\\lceil ": "\\rceil "}.get(left.tex, left.tex)
        after = sorted((i for i in items if i is not left and i.big and i.x0 > left.x0 and i.kind in ("right", "fence")), key=lambda i: i.x0)
        fits = [i for i in after if abs((i.bottom - i.top) - (left.bottom - left.top)) < 0.4 * left.size and abs(i.middle - left.middle) < 0.4 * left.size]
        return next((i for i in fits if i.tex == want), fits[0] if fits and fits[0].tex != left.tex else None)

    @staticmethod
    def _rows(items: list[Item]) -> list[list[Item]]:
        """Items by the line that they stand on; what is small goes to the nearest."""
        size = max((i.size for i in items), default=10)
        large = sorted((i for i in items if i.size > 0.8 * size and i.kind not in ("op", "over")), key=lambda i: i.y)
        rows: list[list[Item]] = []
        lines: list[float] = []
        for i in large:
            if lines and abs(i.y - lines[-1]) < 0.45 * size:
                rows[-1].append(i)
            else:
                rows.append([i])
                lines.append(i.y)
        taken = {id(i) for r in rows for i in r}
        for i in items if rows else ():
            if id(i) not in taken:
                y = i.middle + (0.25 * size if i.kind != "over" else 0.6 * size)
                rows[min(range(len(rows)), key=lambda k: abs(lines[k] - y))].append(i)
        return rows

    @staticmethod
    def _cells(rows: list[list[Item]], size: float, cases: bool) -> list[list[list[Item]]]:
        """The columns are where all rows have a gap."""
        spans = sorted((i.x0, i.x1) for r in rows for i in r)
        gaps: list[float] = []
        end = spans[0][1]
        for a, b in spans[1:]:
            if a - end > 0.75 * size:
                gaps.append((a + end) / 2)
            end = max(end, b)
        if cases:
            gaps = gaps[:1]
        out = []
        for r in rows:
            cells: list[list[Item]] = [[] for _ in range(len(gaps) + 1)]
            for i in r:
                cells[sum(i.mid > g for g in gaps)].append(i)
            out.append(cells)
        return out

    # ── one line ──

    def _row(self, items: list[Item], top: bool = False) -> str:
        if not items:
            return ""
        items = self._over(items)
        items = self._negated(items)
        items.sort(key=lambda i: i.x0)
        size = max(i.size for i in items if i.kind not in ("op", "left", "right", "fence")) if any(i.kind not in ("op", "left", "right", "fence") for i in items) else max(i.size for i in items)
        line = self._line(items, size)
        if top:
            for i in items:
                if i.axis is not None and i.size < 0.85 * size and self._is_base(i, line, size):
                    i.tex = "\\t" + i.tex[1:]
        base = [i for i in items if self._is_base(i, line, size)]
        if not base:
            base = [max(items, key=lambda i: i.size)]
        ids = {id(i) for i in base}
        small = [i for i in items if id(i) not in ids]
        base = self._words(base)
        groups: dict[int, tuple[list[Item], list[Item]]] = {}
        shared: dict[int, int | None] = {}  # what belongs together under or above a sign goes there together
        for part in self._clusters(small, size):
            box = Item("", min(i.x0 for i in part), max(i.x1 for i in part), part[0].y, min(i.top for i in part), max(i.bottom for i in part), part[0].size)
            if (at := self._limited(base, box, size)) is not None:
                shared.update(dict.fromkeys(map(id, part), at))
        for s in small:
            up = s.y < line - 0.12 * size if s.size < 0.85 * size else s.middle < line - 0.25 * size
            at = shared.get(id(s), self._holder(base, s, size))
            if id(s) in shared:
                up = s.middle < base[at].middle
            if at is None:
                groups.setdefault(-1, ([], []))[0 if up else 1].append(s)
            else:
                groups.setdefault(at, ([], []))[0 if up else 1].append(s)
        out = []
        if -1 in groups:
            out.append("{}" + self._scripts(*groups[-1], False))
        for n, b in enumerate(base):
            if n:
                before = base[n - 1]
                last = max([before.x1, *(i.x1 for part in groups.get(n - 1, ()) for i in part)])
                gap = (b.x0 - last) / size
                out.append("\\qquad " if gap > 1.75 else "\\quad " if gap > 0.78 else " " if re.search(r"\\[A-Za-z]+$", out[-1]) and b.tex[:1].isalpha() else "")
            tex = b.tex
            if tex == "|" and 0 < n < len(base) - 1 and b.x0 - base[n - 1].x1 > 0.2 * size and base[n + 1].x0 - b.x1 > 0.2 * size:
                tex = "\\mid "
            if b.kind in ("left", "right", "fence") and b.big:
                tex = self._sized(b, base, n)
            elif b.kind == "op":
                tex = b.tex + " "
            if n in groups:
                tex = tex.rstrip() + self._scripts(*groups[n], b.limits) + " "
            out.append(tex)
        self.at = line
        return "".join(out).strip()

    @staticmethod
    def _sized(b: Item, base: list[Item], n: int) -> str:
        if b.kind == "fence" and sum(i.kind == "fence" for i in base) == 1 and any(i.kind in ("left", "right") and i.big for i in base):  # between two parts
            tall = (b.bottom - b.top) / b.size
            return f"\\;{_BIG[1 if tall < 1.3 else 2 if tall < 1.9 else 3 if tall < 2.5 else 4]}{b.tex}\\;"
        if b.big < 5:
            side = {"left": "l", "right": "r"}.get(b.kind, "")
            return f"{_BIG[b.big]}{side}{b.tex}"
        opened = [i for i in base[:n] if i.big == 5 and i.kind in ("left", "fence")]
        closed = [i for i in base[:n] if i.big == 5 and i.kind == "right"]
        if b.kind == "left" or b.kind == "fence" and len(opened) % 2 == 0:
            return f"\\left{b.tex}" if any(i.big == 5 and i.kind in ("right", "fence") for i in base[n + 1 :]) else f"\\Biggl{b.tex}"
        return f"\\right{b.tex}" if len(opened) > len(closed) else f"\\Biggr{b.tex}"

    @staticmethod
    def _line(items: list[Item], size: float) -> float:
        for i in items:
            if i.axis is not None:
                i.y = i.axis + 0.25 * size
        there = [i for i in items if (i.size > 0.85 * size or i.axis is not None) and i.kind not in ("op", "left", "right", "fence", "over")] or [i for i in items if i.size > 0.85 * size and i.kind not in ("op", "left", "right", "fence", "over")] or items
        lines: dict[float, float] = {}
        for i in there:
            key = next((k for k in lines if abs(k - i.y) < 0.12 * size), i.y)
            lines[key] = lines.get(key, 0) + (i.x1 - i.x0) * (0.6 if i.kind == "done" else 1) + 0.01
        # The first one counts for more: nothing begins with an exponent.
        first = min(there, key=lambda i: i.x0)
        return max(lines, key=lambda k: lines[k] + (0.4 * size if abs(k - first.y) < 0.12 * size else 0))

    @staticmethod
    def _is_base(i: Item, line: float, size: float) -> bool:
        if i.kind == "op" or i.kind in ("left", "right", "fence") and i.big:
            return i.top - 0.3 * size < line - 0.25 * size < i.bottom + 0.3 * size
        if i.axis is not None:
            return i.size > 0.6 * size and abs(i.y - line) < 0.2 * size
        return i.size > 0.85 * size and abs(i.y - line) < 0.2 * size

    @staticmethod
    def _holder(base: list[Item], s: Item, size: float) -> int | None:
        """Whose exponent or index it is"""
        found = [n for n, b in enumerate(base) if b.x0 < s.x0 + 0.15 * size and b.mid < s.mid]
        return found[-1] if found else None

    @staticmethod
    def _clusters(small: list[Item], size: float) -> list[list[Item]]:
        out: list[list[Item]] = []
        for i in sorted(small, key=lambda i: i.x0):
            for part in out:
                if i.x0 - max(k.x1 for k in part) < 0.24 * size and any(abs(i.middle - k.middle) < 0.75 * size for k in part):
                    part.append(i)
                    break
            else:
                out.append([i])
        return out

    @staticmethod
    def _limited(base: list[Item], s: Item, size: float) -> int | None:
        """The sum, or the like, that it stands above or below of"""
        found = []
        for n, b in enumerate(base):
            if (b.kind == "op" and b.tex[1:].strip() not in _SIDE or b.kind == "word" and b.tex.strip().lstrip("\\") in LIMITS) and (s.top > b.bottom - 0.15 * size or s.bottom < b.top + 0.15 * size):
                if abs(s.mid - b.mid) < max(0.6 * size, 0.6 * (b.x1 - b.x0)):
                    found.append((abs(s.mid - b.mid), n))
        if not found:
            return None
        n = min(found)[1]
        base[n].limits = True
        return n

    def _scripts(self, up: list[Item], down: list[Item], limits: bool) -> str:
        primes = [i for i in up if i.char and i.char.c in "′'’"]
        up = [i for i in up if i not in primes]
        out = "'" * len(primes)
        for sign, part in (("_", down), ("^", up)):
            if part:
                tex = self._stacked(part) if limits else self.whole(part)
                out += f"{sign}{{{tex}}}" if len(tex) != 1 else f"{sign}{tex}"
        return out

    def _stacked(self, part: list[Item]) -> str:
        rows = self._rows(part) if all(i.kind not in ("bar", "done") for i in part) else [part]
        if len(rows) > 1:
            return "\\substack{" + " \\\\ ".join(self.whole(r) for r in rows) + "}"
        return self.whole(part)

    def _over(self, items: list[Item]) -> list[Item]:
        """Accents go to what stands below them."""
        for a in [i for i in items if i.kind == "over"]:
            wide = a.tex.startswith("wide")
            below = [i for i in items if i is not a and i.kind not in ("over", "bar") and (a.x0 - 1 <= i.mid <= a.x1 + 1 if wide else abs(i.mid - a.mid) < max(0.5 * a.size, 0.55 * (i.x1 - i.x0)) and i.x0 - 0.3 * a.size < a.mid < i.x1 + 0.35 * a.size) and -0.3 * a.size < i.y - a.y < 0.75 * a.size]
            if not below:
                if a.char and a.char.c == "~":
                    a.kind, a.tex = "", "\\sim "
                    continue
                self.doubts.append("an accent above nothing")
                items = [i for i in items if i is not a]
                continue
            if not wide:  # TeX prints the letter right after its accent
                after = next((i for i in items[items.index(a) + 1 :] if i.char), None)
                below = [after] if after in below else [min(below, key=lambda i: abs(i.mid - a.mid) + (0 if i.tex[-1:].isalnum() or i.tex[-2:] == "} " else a.size))]
            size = max(i.size for i in below)
            line = min(below, key=lambda i: (-i.size, i.x0)).y
            body = self._row(list(below)) if len(below) > 1 else below[0].tex.strip()
            made = Item(f"\\{a.tex}{{{body}}}", min(i.x0 for i in below), max(i.x1 for i in below), line, min(i.top for i in below) - 0.2 * size, max(i.bottom for i in below), size, "done")
            gone = {id(i) for i in (a, *below)}
            items = [i for i in items if id(i) not in gone] + [made]
        return items

    @staticmethod
    def _negated(items: list[Item]) -> list[Item]:
        for a in [i for i in items if i.kind == "not"]:
            rest = [i for i in items if i is not a]
            near = [i for i in rest if abs(i.y - a.y) < 0.3 * a.size and i.x0 - 0.2 * a.size <= max(a.mid, a.x0 + 0.38 * a.size) <= i.x1 + 0.3 * a.size]
            if near:
                b = min(near, key=lambda i: abs(i.mid - a.x0 - 0.39 * a.size))
                b.tex = {"=": "\\neq ", "\\in ": "\\notin "}.get(b.tex, f"\\not{b.tex}")
            items = rest
        return items

    @staticmethod
    def _words(base: list[Item]) -> list[Item]:
        """Upright letters beside each other are a word: sin, or a name."""
        out: list[Item] = []
        n = 0
        while n < len(base):
            b = base[n]
            if not (b.char and b.kind == "" and _upright(b.char)):
                out.append(b)
                n += 1
                continue
            run = [b]
            while n + len(run) < len(base):
                nxt = base[n + len(run)]
                if not (nxt.char and nxt.kind == "" and (_upright(nxt.char) or nxt.char.c in "-‐" and not nxt.char.font.math) and nxt.x0 - run[-1].x1 < 0.75 * b.size and nxt.char.font.name == b.char.font.name):
                    break
                run.append(nxt)
            while run[-1].char.c in "-‐":
                run.pop()
            said = "".join((" " if i and r.x0 - run[i - 1].x1 > 0.18 * b.size else "") + r.char.c for i, r in enumerate(run))
            if said.replace(" ", "") in ("liminf", "limsup"):
                said = said.replace(" ", "")
            font = b.char.font
            if said in WORDS and not font.bold:
                tex = f"\\{said} "
            elif " " in said:
                tex = f"\\text{{{said}}}"
            elif font.bold:
                tex = f"\\mathbf{{{said}}}"
            else:
                tex = f"\\{'mathsf' if font.sans else 'mathtt' if font.mono else 'mathrm'}{{{said}}}"
            parts = said.split(" ")
            if len(parts) > 1 and all(p in WORDS for p in parts) and not font.bold:  # arg max: what stands below belongs to the last
                k = 0
                for p in parts:
                    those = run[k : k + len(p)]
                    k += len(p)
                    out.append(Item(f"\\{p} ", those[0].x0, those[-1].x1, b.y, min(r.top for r in those), max(r.bottom for r in those), b.size, "word"))
                n += len(run)
                continue
            out.append(Item(tex, b.x0, run[-1].x1, b.y, min(r.top for r in run), max(r.bottom for r in run), b.size, "word"))
            n += len(run)
        return out
