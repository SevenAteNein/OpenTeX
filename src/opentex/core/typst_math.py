"""Formulas in Typst's own notation: read into the pieces of formula.py, and written from them.

Inside, the pieces keep the names that they have in TeX, so that the formula editor is the same for both. What has no
counterpart there stays as it was written, as a piece of its own. mobile/web/src/formula-typst.js does the same on
tablets, and tests/formulas.json is there for both: what one of them changes, the other has to follow."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from importlib import resources

from .formula import FUNCTIONS, FormulaError, Node, Row, add_script, characters, look


@lru_cache(maxsize=None)
def _names() -> dict:
    return json.loads((resources.files("opentex") / "data" / "typst_math.json").read_text(encoding="utf-8"))


OPEN, CLOSE = "([{⟨⌊⌈⟦⟮⌜⌞", ")]}⟩⌋⌉⟧⟯⌝⌟"
_AROUND = {("|", "|"): "abs", ("‖", "‖"): "norm", ("⌊", "⌋"): "floor", ("⌈", "⌉"): "ceil"}
_DELIMITERS = {"pmatrix": "", "bmatrix": '"["', "Bmatrix": '"{"', "vmatrix": '"|"', "Vmatrix": '"‖"'}
_ALIGNED = ("aligned", "split", "gathered")
_STACKED = ("\\overset", "\\stackrel")
_BARS = "|‖"  # with quoted text and code, what Typst keeps the spaces around

# ── writing ──

NUMBER, WORD, LETTER, SIGN, OPENING, CLOSING, POINT, SCRIPT, FENCE, PRIME = range(10)


def _closed(row: list) -> set[int]:
    """The brackets of a row that belong together: Typst wants the others marked as signs."""
    found, waiting = set(), []
    for i, n in enumerate(row):
        char = look(n.tex) if n.kind == "sym" else ""
        if char and char in OPEN:
            waiting.append(i)
        elif char and char in CLOSE and waiting:
            found |= {waiting.pop(), i}
    return found


def _symbol(tex: str, paired: bool) -> tuple[str, int]:
    names = _names()
    if tex in names["spaces"]:
        return names["spaces"][tex], WORD
    if tex[1:] in FUNCTIONS and tex[0] == "\\":
        return tex[1:], WORD
    if tex in names["symbols"]:
        return names["symbols"][tex], WORD
    char = look(tex)
    if tex == "'":
        return "'", PRIME
    if len(char) > 1 or (len(tex) > 1 and tex not in characters()):  # a command without a character: a name of one's own
        return tex.lstrip("\\"), WORD
    if char in OPEN or char in CLOSE:
        return (char, OPENING if char in OPEN else CLOSING) if paired else ("\\" + char, WORD)
    if char.isdigit() and char.isascii():
        return char, NUMBER
    if char == ".":
        return ".", SIGN
    if char in ",;!":
        return char, POINT
    if char in '#$"&_^/\\`@√∛∜':
        return "\\" + char, WORD
    if tex in "-*":
        return tex, SIGN
    return char, LETTER if char.isalpha() else SIGN


def _text(row: Row) -> str:
    return '"' + "".join(n.tex for n in row).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _argument(text: str) -> str:
    """Text for between the brackets of a function, where a comma or a semicolon would begin the next argument."""
    out, depth, i = [], 0, 0
    while i < len(text):
        c = text[i]
        if c == "\\":
            out.append(text[i : i + 2])
            i += 2
            continue
        if c == '"' or c == "#":
            end = _string(text, i) if c == '"' else _code(text, i)
            out.append(text[i:end])
            i = end
            continue
        depth += (c in OPEN) - (c in CLOSE)
        out.append("\\" + c if c in ",;" and depth == 0 else c)
        i += 1
    text = "".join(out).strip()
    text = re.sub(r"^([^\W\d][\w-]*)(?=:)", r"\1 ", text)
    return "\\." + text[1:] if text.startswith("..") and not text.startswith("...") else text or '""'


def _slot(row: list) -> str:
    return _argument(write(row))


def _operand(row: Row, slash: bool = False) -> str:
    """What stands after ^ or _, or beside a slash: something that is one already, or brackets, which do not get printed."""
    text = write(row)
    if not text:
        return "()" if slash else '""'
    if all(n.kind == "sym" for n in row) and re.fullmatch(r"\d+(\.\d+)?|[^\W\d_]|[a-zA-Z]+(\.[a-z]+)*|[*+-]", text):
        return text
    base = list(row)
    while slash and len(base) > 1 and base[-1].kind == "script":
        base.pop()
    first = base[0]
    called = len(base) == 2 and first.kind == "sym" and (_symbol(first.tex, False)[1] == LETTER or first.tex[1:] in FUNCTIONS) and base[1].tex == "( )"
    alone = len(base) == 1 and (first.kind in ("sqrt", "root", "accent", "style", "text") or (first.kind == "sym" and len(row) > 1 and _symbol(first.tex, False)[1] in (LETTER, WORD)))
    return text if (called and slash) or (alone and len(row) - len(base) < 2) else f"({text})"


def _aligned(cells: list) -> str:
    texts = [write(c) for c in cells]
    while len(texts) > 1 and not texts[-1]:
        texts.pop()
    out = texts[0]
    for text in texts[1:]:
        out += " &" + (" " if text and (text[0].isalnum() or text[0] in "\"([{|&") else "") + text
    return out.strip()


def _mat(n: Node) -> str:
    cells = [n.slots[i : i + n.cols] for i in range(0, len(n.slots), n.cols)]
    if n.tex == "cases":
        return "cases(" + ", ".join(_argument(_aligned(line)) for line in cells) + ")"
    if n.tex in _ALIGNED:
        return "mat(delim: #none, " + "; ".join(_argument(_aligned(line)) for line in cells) + ")"
    delim = _DELIMITERS.get(n.tex, "#none")
    set_ = f"delim: {delim}, " if delim else ""
    if n.cols == 1 and len(cells) > 1:
        return f"vec({set_}" + ", ".join(_slot(line[0]) for line in cells) + ")"
    return f"mat({set_}" + "; ".join(", ".join(_slot(c) for c in line) for line in cells) + ")"


def _fence(n: Node) -> tuple[str, int]:
    left, right = ("" if d == "." else look(d) for d in n.tex.split(" "))
    if (left, right) in _AROUND:
        return f"{_AROUND[left, right]}({_slot(n.slots[0])})", WORD
    inside = write(n.slots[0])
    if left and right and left in OPEN and right in CLOSE:
        if inside.startswith("|") and left == "[":
            inside = " " + inside
        return left + inside + (" " if inside.endswith("|") and right == "]" else "") + right, FENCE
    marked = [("\\" + d if d and d in OPEN + CLOSE + "/\\" else d) for d in (left, right)]
    return "lr(" + " ".join(x for x in (marked[0], _argument(inside) if inside else "", marked[1]) if x) + ")", WORD


def _piece(n: Node) -> tuple[str, int]:
    s, names = n.slots, _names()
    if n.kind == "raw":
        tex = n.tex.strip()
        if tex.startswith("%"):
            return "", WORD
        return (tex[1:] if re.match(r"\\[A-Za-z]{2}", tex) else tex) + ("\n" if "//" in tex else ""), WORD
    if n.kind == "group":
        return write(s[0]), WORD
    if n.kind == "frac":
        inside = f"binom({_slot(s[0])}, {_slot(s[1])})" if "binom" in n.tex else f"frac({_slot(s[0])}, {_slot(s[1])})"
        size = {"\\d": "display", "\\c": "display", "\\t": "inline"}.get(n.tex[:2])
        return f"{size}({inside})" if size else inside, WORD
    if n.kind == "stack":
        return f"limits({_slot(s[1])})" + ("^" if n.tex in _STACKED else "_") + _operand(s[0]), WORD
    if n.kind == "sqrt":
        return f"sqrt({_slot(s[0])})", WORD
    if n.kind == "root":
        return f"root({_slot(s[0])}, {_slot(s[1])})", WORD
    if n.kind == "text":
        text = _text(s[0])
        style = {"\\textbf": "bold", "\\textit": "italic"}.get(n.tex)
        return f"{style}({text})" if style else text, WORD
    if n.kind == "accent":
        return f"{names['accents'][n.tex]}({_slot(s[0])})", WORD
    if n.kind == "fence":
        return _fence(n)
    if n.kind == "matrix":
        return _mat(n), WORD
    if n.tex.startswith("\\operatorname"):
        words = _text(s[0]) if all(x.kind == "sym" and re.fullmatch(r"[\w -]", x.tex) for x in s[0]) else f"upright({_slot(s[0])})"
        return f"op({words}{', limits: #true' if n.tex.endswith('*') else ''})", WORD
    if n.tex == "\\mathbb" and len(s[0]) == 1 and re.fullmatch("[A-Z]", s[0][0].tex):
        return s[0][0].tex * 2, WORD
    if n.tex == "\\mathbf":
        return f"bold(upright({_slot(s[0])}))", WORD
    return f"{names['styles'][n.tex]}({_slot(s[0])})", WORD


def _bars(row: list) -> dict[int, int]:
    """Which vertical bars open (0) and which close (1), if there is one for each."""
    found = {}
    for bar in _BARS:
        at = [i for i, n in enumerate(row) if n.kind == "sym" and look(n.tex) == bar]
        if len(at) % 2 == 0:
            found.update({i: k % 2 for k, i in enumerate(at)})
    return found


def _keeps(n: Node) -> bool:
    return n.kind in ("text", "raw") or (n.kind == "sym" and look(n.tex) in _BARS)


def _merge(before: str, text: str) -> bool:
    """Whether two things would be read as something else without a space between them."""
    a, b = before[-1:], text[:1]
    return ((a.isalnum() or a == ".") and (b.isalnum() or b in ".(")) or (a in "-<>=~|*:.!/[&" and b in "-<>=~|*:.!/]&") or a == "#"


def write(row: list) -> str:
    """The pieces in Typst's notation, without the dollars."""
    if len(row) == 1 and row[0].kind == "matrix" and row[0].tex in ("", "aligned", "gathered"):  # lines of the formula itself
        n = row[0]
        return " \\\n".join(_aligned(n.slots[i : i + n.cols]) for i in range(0, len(n.slots), n.cols))
    row = _primes_first(row)
    paired, bars = _closed(row), _bars(row)
    out, before, i = "", None, 0  # `before`: the kind of what was written last
    while i < len(row):
        n = row[i]
        after = row[i + 1] if i + 1 < len(row) else None
        script = after if after is not None and after.kind == "script" else None
        i += 1
        if n.kind == "script":
            if before in (None, OPENING, SCRIPT):
                out += (" " if before == SCRIPT else "") + '""'
            text, kind = "".join(w + _operand(s) for w, s in zip(n.tex, n.slots)), SCRIPT  # noqa: B905
        elif n.kind == "group" and script and n.slots[0]:
            text = f"attach({_slot(n.slots[0])}, " + ", ".join(f"{'t' if w == '^' else 'b'}: {_slot(s)}" for w, s in zip(script.tex, script.slots)) + ")"  # noqa: B905
            kind, i = WORD, i + 1
        elif n.kind == "group" and script:
            text, kind = '""', WORD
        elif n.tex in ("\\overbrace", "\\underbrace") and script and script.tex == ("^" if n.tex == "\\overbrace" else "_"):
            text, kind, i = f"{n.tex[1:]}({_slot(n.slots[0])}, {_slot(script.slots[0])})", WORD, i + 1
        elif n.kind == "frac" and n.tex == "\\frac" and not script and not (after is not None and after.tex in ("'", "!")):
            text, kind = f"{_operand(n.slots[0], True)}/{_operand(n.slots[1], True)}", WORD
        elif n.kind == "sym":
            text, kind = _symbol(n.tex, i - 1 in paired)
        else:
            text, kind = _piece(n)
        if not text:
            continue
        called = row[i - 2] if i > 1 else None
        close = (
            before is None
            or kind in (SCRIPT, PRIME, CLOSING)
            or before == OPENING
            or (kind == POINT and (text != "!" or before in (NUMBER, LETTER, CLOSING, FENCE)))
            or (kind == NUMBER and (before == NUMBER or out.endswith(".") and (len(out) == 1 or not out[-2].isdigit() or before == NUMBER)))
            or (text == "." and before == NUMBER)
            or (kind == FENCE and text[0] == "(" and text[-1] == ")" and called is not None and called.kind == "sym" and (before in (LETTER, PRIME) or called.tex[1:] in FUNCTIONS))
        )
        if called is not None and (_keeps(called) or _keeps(n)):
            said = called.room[1] if called.room else n.room[0] if n.room else not (bars.get(i - 2) == 0 or bars.get(i - 1) == 1)
            close = not said and not _merge(out, text)
        elif called is not None and called.tex in ("+", "-") and called.kind == "sym" and (i < 3 or row[i - 3].kind == "sym" and _symbol(row[i - 3].tex, True)[1] in (OPENING, SIGN)):
            close = not _merge(out, text)  # the sign of a number
        elif n.tex == ":" and n.room:
            close = not n.room[0] and not _merge(out, text)
        out += text if close else " " + text
        before = NUMBER if text == "." and close and before == NUMBER else kind
        if out.endswith("\n"):
            before = None
    return out.strip()


# ── reading ──

_SPACE = re.compile(r"\s+")
_WORD = re.compile(r"[^\W\d_][^\W_]+(?:\.[^\W\d_][^\W_]*)*")
_NUMBER = re.compile(r"\d+(?:\.\d+)?", re.ASCII)
_NAMED = re.compile(r"([^\W\d][\w-]*):(?!=)\s*")
_CODE_NAME = re.compile(r"[^\W\d][\w-]*(?:\.[^\W\d][\w-]*)*")
_STATEMENT = re.compile(r"(?:let|set|show|import|include|if|for|while|context|return)\b(?!-)")
_ACCENTED = ("arrow", "harpoon", "harpoons", "dot", "tilde", "circle", "hat", "macron", "caron", "breve", "acute", "grave", "dash", "quote", "dots")


class _Unsure(Exception):
    """This would change if it were taken apart."""


def _string(text: str, at: int) -> int:
    """Where the string that begins here ends."""
    m = re.compile(r'"(?:\\.|[^"\\])*"', re.S).match(text, at)
    if not m:
        raise FormulaError('"')
    return m.end()


def _bracket(text: str, at: int) -> int:
    """Where the code bracket that opens here ends."""
    depth, i = 0, at
    while i < len(text):
        c = text[i]
        if c == '"':
            i = _string(text, i)
            continue
        i += 2 if c == "\\" else 1
        depth += (c in "([{") - (c in ")]}")
        if depth == 0:
            return i
    raise FormulaError(text[at])


def _code(text: str, at: int) -> int:
    """Where the code after a hash ends."""
    i = at + 1
    if _STATEMENT.match(text, i):
        raise _Unsure
    if text[i : i + 1] == '"':
        return _string(text, i)
    if m := _CODE_NAME.match(text, i) or re.compile(r"-?[\d.]+(?:[a-z]+|%)?").match(text, i):
        i = m.end()
    elif text[i : i + 1] not in ("(", "[", "{"):
        raise _Unsure
    while i < len(text) and text[i] in "([" + ("{" if i == at + 1 else ""):
        i = _bracket(text, i)
        if m := re.compile(r"\.[^\W\d][\w-]*").match(text, i):
            i = m.end()
    return i + (text[i : i + 1] == ";")


def _comment(text: str, at: int) -> int:
    if text.startswith("//", at):
        end = text.find("\n", at)
        return len(text) if end < 0 else end + 1
    end = text.find("*/", at)
    return len(text) if end < 0 else end + 2


def to_symbol(name: str) -> str | None:
    """What a name means, as a symbol's command."""
    names = _names()
    if name in FUNCTIONS:
        return "\\" + name
    return _by_name().get(name) or names["also"].get(name)


@lru_cache(maxsize=None)
def _by_name() -> dict[str, str]:
    found: dict[str, str] = {}
    for table in ("symbols", "spaces"):
        for tex, name in _names()[table].items():
            found.setdefault(name, tex)
    return found


@lru_cache(maxsize=None)
def _by_character() -> dict[str, str]:
    found: dict[str, str] = {}
    for tex, char in characters().items():
        if not char.isascii():
            found.setdefault(char, tex)
    return {**found, "−": "-", "∗": "*", "′": "'"}


@lru_cache(maxsize=None)
def _shorthands() -> re.Pattern:
    return re.compile("|".join(map(re.escape, sorted(_names()["shorthands"], key=len, reverse=True))))


def _delimiter(char: str) -> str:
    return {"{": "\\{", "}": "\\}", "‖": "\\|"}.get(char) or (_by_character().get(char, char) if not char.isascii() else char)


class _Reader:
    def __init__(self, text: str):
        self.text, self.at = text, 0
        self.open: set[int] = set()  # where brackets open that nothing closes

    def rest(self, sign: str) -> bool:
        return self.text.startswith(sign, self.at)

    def skip(self) -> None:
        if m := _SPACE.match(self.text, self.at):
            self.at = m.end()

    def row(self, stop: str = "") -> Row:
        """Up to a closing bracket, with `stop`, which is left to be read; else to the end, or to & or a new line."""
        out = Row()
        while True:
            self.skip()
            if self.at >= len(self.text):
                if stop:
                    raise _Open
                return out
            c = self.text[self.at]
            if c == "&" or (c == "\\" and re.compile(r"\\(?:\s|$)").match(self.text, self.at)):
                if stop:
                    raise _Unsure
                return out
            if stop and (c in CLOSE or self.rest("|]")) and not (c == "\\"):
                return out
            out.put(len(out), self.fraction())

    def lines(self) -> tuple[list[Row], int]:
        rows: list[list[Row]] = [[]]
        while True:
            rows[-1].append(self.row())
            if self.at >= len(self.text):
                break
            self.at += 1
            if self.text[self.at - 1] == "\\":
                rows.append([])
        if len(rows) > 1 and len(rows[-1]) == 1 and not rows[-1][0]:
            rows.pop()
        cols = max(len(r) for r in rows)
        return [cell for r in rows for cell in (*r, *(Row() for _ in range(cols - len(r))))], cols

    def fraction(self) -> list[Node]:
        nodes = self.attached()
        while True:
            back = self.at
            self.skip()
            if not self.rest("/") or self.rest("//") or self.rest("/*"):
                self.at = back
                return nodes
            self.at += 1
            nodes = [Node("frac", "\\frac", [_bare(nodes), _bare(self.operand())])]

    def operand(self) -> list[Node]:
        self.skip()
        if self.at >= len(self.text) or self.text[self.at] == "&" or self.text[self.at] in CLOSE:
            raise FormulaError("argument")
        return self.attached()

    def attached(self, within: bool = False) -> list[Node]:
        start = self.at
        nodes = self.atom()
        if len(nodes) == 1:
            nodes[0].room = (self.text[start - 1 : start].isspace(), self.text[self.at : self.at + 1].isspace())
        while True:
            if self.rest("!") and not self.rest("!="):
                self.at += 1
                nodes.append(Node("sym", "!"))
                continue
            if self.rest("'"):
                self.at += 1
                nodes.append(Node("sym", "'"))
                continue
            back = self.at
            self.skip()
            sign = self.text[self.at : self.at + 1]
            if sign not in ("^", "_"):
                self.at = back
                return nodes
            if within:  # x^a_b: both belong to x, unless what is raised has its own
                self.at = back
                return nodes
            self.at += 1
            slot = _bare(self.script(sign))
            last = nodes[-1] if nodes else None
            if last is not None and last.kind == "script" and len(last.slots) == 1 and last.tex != sign:
                add_script(last, sign, Row(slot))
            elif last is not None and last.kind == "script":
                raise _Unsure
            elif last is not None and last.kind == "limits":
                nodes[-1] = Node("stack", "\\overset" if sign == "^" else "\\underset", [slot, last.slots[0]])
            else:
                nodes.append(Node("script", sign, [slot]))

    def script(self, sign: str) -> list[Node]:
        """What is raised or lowered: the other sign after it belongs to the base, the same sign to this."""
        self.skip()
        if self.at >= len(self.text) or self.text[self.at] == "&" or self.text[self.at] in CLOSE:
            raise FormulaError("argument")
        nodes = self.attached(within=True)
        back = self.at
        self.skip()
        if self.rest(sign):
            self.at += 1
            return [*nodes, Node("script", sign, [_bare(self.script(sign))])]
        self.at = back
        return nodes

    def raw(self, start: int, end: int) -> list[Node]:
        self.at = end
        return [Node("raw", self.text[start:end])]

    def atom(self) -> list[Node]:
        text, start = self.text, self.at
        c = text[start]
        if self.rest("//") or self.rest("/*"):
            return self.raw(start, _comment(text, start))
        if c == '"':
            self.at = _string(text, start)
            words = re.sub(r"\\(.)", r"\1", text[start + 1 : self.at - 1])
            if re.search(r"\\[^\"\\]", text[start : self.at]):
                return self.raw(start, self.at)
            return [Node("text", "\\text", [[Node("sym", x) for x in words]])] if words else []
        if c == "#":
            end = _code(text, start)
            known = _by_name().get(text[start:end])
            self.at = end
            return [Node("sym", known)] if known else self.raw(start, end)
        if c == "\\":
            if m := re.compile(r"\\u\{([0-9a-fA-F]+)\}").match(text, start):
                self.at = m.end()
                return [_sign(chr(int(m[1], 16)))]
            self.at += 2
            return [_sign(text[start + 1])]
        if m := _shorthands().match(text, start):
            if m[0] == "[|":
                return self.brackets("[|")
            self.at = m.end()
            return [Node("sym", _names()["shorthands"][m[0]])]
        if m := _NUMBER.match(text, start):
            self.at = m.end()
            return [Node("sym", x) for x in m[0]]
        if m := _WORD.match(text, start):
            self.at = m.end()
            return self.word(m[0], start)
        if c in OPEN:
            return self.brackets(c)
        if c in "√∛∜":
            self.at += 1
            index = {"∛": "3", "∜": "4"}.get(c)
            self.skip()
            inside = _bare(self.operand())
            return [Node("root", "\\sqrt", [[Node("sym", index)], inside]) if index else Node("sqrt", "\\sqrt", [inside])]
        if c in "^_/":
            raise FormulaError("argument")
        self.at += 1
        node = [_sign(c)]
        return self.applied(node) if c.isalpha() else node

    def applied(self, nodes: list[Node]) -> list[Node]:
        """f(x) is one thing: f(x)/2 has all of it above the line."""
        if self.at < len(self.text) and self.text[self.at] in OPEN:
            nodes += self.brackets(self.text[self.at])
        return nodes

    def brackets(self, sign: str) -> list[Node]:
        back = self.at
        self.at += len(sign)
        try:
            if back in self.open:
                raise _Open
            inside = self.row(stop=")")
        except _Open:
            self.open.add(back)
            self.at = back + len(sign)
            return [_sign("⟦" if sign == "[|" else sign)]
        close = "|]" if self.rest("|]") else self.text[self.at]
        self.at += len(close)
        left, right = (_delimiter({"[|": "⟦", "|]": "⟧"}.get(x, x)) for x in (sign, close))
        return [Node("fence", f"{left} {right}", [inside])]

    def word(self, name: str, start: int) -> list[Node]:
        text = self.text
        called = text[self.at : self.at + 1] == "("
        if called:
            end = self.closing()
            made = self.call(name, end) if end else None
            if made is not None:
                self.at = end
                return made
            if end and not (name in FUNCTIONS or (to_symbol(name) and name.split(".")[0] not in _ACCENTED)):
                return self.raw(start, end)
        if re.fullmatch(r"([A-Z])\1", name):
            return self.applied([Node("style", "\\mathbb", [[Node("sym", name[0])]])])
        symbol = to_symbol(name)
        nodes = [Node("sym", symbol)] if symbol else [Node("raw", name)]
        return self.applied(nodes)

    def closing(self) -> int:
        """Where the arguments that open here end; 0 if they do not."""
        depth, i, text = 0, self.at, self.text
        while i < len(text):
            c = text[i]
            if c == '"':
                i = _string(text, i)
            elif c == "\\":
                i += 2
            elif c == "#":
                i = _code(text, i)
            elif text.startswith(("//", "/*"), i):
                i = _comment(text, i)
            else:
                depth += (c in OPEN) - (c in CLOSE)
                i += 1
                if depth == 0:
                    return i if c == ")" else 0
        raise FormulaError(")")

    def arguments(self, end: int) -> tuple[list[list[str]], dict[str, str]]:
        """The lines of arguments between the brackets, and those that have names."""
        text, i = self.text, self.at + 1
        lines, named, depth, begin = [[]], {}, 0, i

        def take(to: int) -> None:
            word = text[begin:to].strip()
            if m := _NAMED.match(word):
                named[m[1]] = word[m.end() :].strip()
            elif word.startswith("..") and not word.startswith("..."):
                raise _Unsure
            else:
                lines[-1].append(word)

        while i < end - 1:
            c = text[i]
            if c == '"':
                i = _string(text, i)
                continue
            if c == "\\":
                i += 2
                continue
            if c == "#":
                i = _code(text, i)
                continue
            if text.startswith(("//", "/*"), i):
                raise _Unsure
            depth += (c in OPEN) - (c in CLOSE)
            if c in ",;" and depth == 0:
                take(i)
                begin = i + 1
                if c == ";":
                    lines.append([])
            i += 1
        if text[begin : end - 1].strip():
            take(end - 1)
        if len(lines) > 1 and not lines[-1]:
            lines.pop()
        return lines, named

    def call(self, name: str, end: int) -> list[Node] | None:
        """A function that has a piece of its own, or None."""
        try:
            lines, named = self.arguments(end)
            return self.known(name, lines, named)
        except _Unsure:
            return None

    def known(self, name: str, lines: list[list[str]], named: dict[str, str]) -> list[Node] | None:
        if name in ("mat", "vec", "cases"):
            return self.matrix(name, lines, named)
        if len(lines) > 1:
            return None
        args = lines[0]
        if name == "op" and len(args) == 1 and args[0].startswith('"') and _string(args[0], 0) == len(args[0]) and not set(named) - {"limits"}:
            if "\\" in args[0] or named.get("limits", "#false") not in ("#true", "#false"):
                return None
            return [Node("style", "\\operatorname*" if named.get("limits") == "#true" else "\\operatorname", [[Node("sym", x) for x in args[0][1:-1]]])]
        if name == "attach" and len(args) == 1 and named and not set(named) - {"t", "b"}:
            out = [Node("group", "", [parse(args[0])])]
            for which, key in (("_", "b"), ("^", "t")):
                if key in named and out[-1].kind == "script":
                    add_script(out[-1], which, parse(named[key]))
                elif key in named:
                    out.append(Node("script", which, [parse(named[key])]))
            return out
        if named:
            return None
        if name in ("frac", "binom", "root") and len(args) == 2:
            kind, tex = {"frac": ("frac", "\\frac"), "binom": ("frac", "\\binom"), "root": ("root", "\\sqrt")}[name]
            return [Node(kind, tex, [parse(args[0]), parse(args[1])])]
        if name in ("underbrace", "overbrace") and len(args) == 2:
            return [Node("accent", "\\" + name, [parse(args[0])]), Node("script", "^" if name == "overbrace" else "_", [parse(args[1])])]
        if len(args) != 1:
            return None
        if name == "sqrt":
            return [Node("sqrt", "\\sqrt", [parse(args[0])])]
        if name in ("display", "inline"):
            inside = parse(args[0])
            if len(inside) == 1 and inside[0].tex in ("\\frac", "\\binom"):
                return [Node("frac", f"\\{name[0] if name == 'display' else 't'}{inside[0].tex[1:]}", list(inside[0].slots))]
            return None
        if name in _AROUND.values():
            left, right = next(k for k, v in _AROUND.items() if v == name)
            return [Node("fence", f"{_delimiter(left)} {_delimiter(right)}", [parse(args[0])])]
        if name == "lr":
            return self.lr(args[0])
        if name == "limits":
            return [Node("limits", "", [parse(args[0])])] if re.compile(r"\s*[\^_]").match(self.text, self.closing()) else None
        accent = next((k for k, v in _names()["accents"].items() if v == name), None)
        if accent:
            inside = parse(args[0])
            wide = {"\\hat": "\\widehat", "\\tilde": "\\widetilde", "\\vec": "\\overrightarrow"}.get(accent)
            return [Node("accent", wide if wide and len(inside) > 1 else accent, [inside])]
        style = next((k for k, v in _names()["styles"].items() if v == name), None)
        if style:
            inside = parse(args[0])
            if len(inside) == 1 and inside[0].kind == "text" and inside[0].tex == "\\text" and name in ("bold", "italic"):
                return [Node("text", {"bold": "\\textbf", "italic": "\\textit"}[name], list(inside[0].slots))]
            if len(inside) == 1 and {name, inside[0].tex} in ({"bold", "\\mathrm"}, {"upright", "\\boldsymbol"}):
                return [Node("style", "\\mathbf", list(inside[0].slots))]
            return [Node("style", style, [inside])]
        return None

    def matrix(self, name: str, lines: list[list[str]], named: dict[str, str]) -> list[Node] | None:
        if set(named) - {"delim"}:
            return None
        if name == "cases":
            if named or len(lines) > 1:
                return None
            cells, cols = _each(lines[0])
            return [Node("matrix", "cases", cells, cols)]
        delim = {**{v: k for k, v in _DELIMITERS.items()}, '"("': "pmatrix", '"||"': "Vmatrix", "#none": "matrix"}.get(named.get("delim", ""))
        if not delim:
            return None
        if name == "vec":
            if len(lines) > 1:
                return None
            lines = [[x] for x in lines[0]]
        if lines and delim == "matrix" and all(len(line) == 1 and "&" in line[0] for line in lines):
            cells, cols = _each([line[0] for line in lines])
            return [Node("matrix", "split", cells, cols)]
        cols = max((len(line) for line in lines), default=0)
        if not cols:
            return None
        return [Node("matrix", delim, [parse(c) for line in lines for c in (*line, *[""] * (cols - len(line)))], cols)]

    def lr(self, inside: str) -> list[Node] | None:
        row = parse(inside)
        if len(row) == 1 and row[0].kind == "fence":
            return list(row)
        ends = [n.kind == "sym" and look(n.tex) in OPEN + CLOSE + "|‖/\\" for n in (row[0], row[-1])] if row else [False]
        if not any(ends):
            return None
        a, b = _delimiter(look(row[0].tex)) if ends[0] else ".", _delimiter(look(row[-1].tex)) if ends[-1] and len(row) > 1 else "."
        return [Node("fence", f"{a} {b}", [list(row[a != "." : len(row) - (b != ".")])])]


class _Open(Exception):
    """A bracket that nothing closes."""


def _sign(char: str) -> Node:
    if char in "{}#$%&_":
        return Node("sym", "\\" + char)
    if char == "\\":
        return Node("sym", "\\backslash")
    return Node("sym", _by_character().get(char, char))


def _bare(nodes: list[Node]) -> list[Node]:
    """Brackets around all of it only hold it together."""
    return list(nodes[0].slots[0]) if len(nodes) == 1 and nodes[0].kind == "fence" and nodes[0].tex == "( )" else nodes


def _finish(row: Row) -> Row:
    for n in list(row):
        if n.kind == "limits":  # nothing went above or below
            raise _Unsure
    return row


def parse_lines(text: str) -> tuple[list[Row], int]:
    cells, cols = _Reader(text.strip()).lines()
    return [_finish(c) for c in cells], cols


def _each(texts: list[str]) -> tuple[list[Row], int]:
    """Lines that are arguments of their own."""
    lines = []
    for text in texts:
        cells, cols = parse_lines(text)
        if len(cells) != cols:
            raise _Unsure
        lines.append(cells)
    cols = max(map(len, lines), default=1)
    return [cell for line in lines for cell in (*line, *(Row() for _ in range(cols - len(line))))], cols


def _primes_first(row: list) -> list:
    """x_1' would lower the prime: it goes before what is raised or lowered."""
    out = list(row)
    for i in range(1, len(out)):
        k = i
        while out[k].tex == "'" and k > 0 and out[k - 1].kind == "script":
            out[k - 1], out[k] = out[k], out[k - 1]
            k -= 1
    return out


def parse(text: str) -> Row:
    """The pieces of a formula in Typst's notation. Several lines, or places that are aligned, become a matrix without a name."""
    text = text.strip()
    try:
        cells, cols = parse_lines(text)
    except (_Unsure, RecursionError):
        return Row([Node("raw", text)])
    return cells[0] if len(cells) == 1 else Row([Node("matrix", "", cells, cols)])


