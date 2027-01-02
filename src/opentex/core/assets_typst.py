"""The same as assets.py for Typst, whose figures and tables are calls of functions: `#figure(image("a.png"), caption: [A])
<label>`. Whoever asks takes the module that `assets.of(dialect)` returns; both have the same functions."""

from __future__ import annotations

import re
from bisect import bisect_left
from dataclasses import dataclass, field
from functools import lru_cache

from .assets import RULES, Asset, Cell, Column, Edit, Grid, Span, _rules, apply, drop_column, drop_row, merge, new_grid, split
from .assets import add_column as _add_column
from .assets import add_row as _add_row

WIDTH = "100%"  # of the line
PLACES = ("here", "float", "wide", "inline")
SPREAD = False  # nothing but the middle for a figure
FOLDER = "ornaments"
_ORNAMENT = re.compile(rf'#box\(\s*image\(\s*"(?:[^"]*/)?{FOLDER}/[\w-]+\.svg"')
_NAMES = {"l": "left", "c": "center", "r": "right"}
_KINDS = {v: k for k, v in _NAMES.items()}


class Thing(Asset):
    def title(self, text: str) -> str:
        if self.caption and (said := _plain(self.caption.of(text))):
            return said
        if self.images:
            return self.images[0].file.of(text).rsplit("/", 1)[-1]
        if self.kind == "table" and self.grid:
            g = read_grid(text, self)
            return " · ".join(filter(None, (_plain(c.text) for c in g.rows[0] if not c.table))) if g else ""
        if self.env == "lettrine" and self.call.args:
            return " ".join(_plain(_content(text, self.call.args[-1].value).of(text)).split()[:4])
        return text[self.start : self.end] if self.kind == "ornament" else ""


def _plain(said: str) -> str:
    return " ".join(re.sub(r"#[a-z][\w.-]*|[*_`$\[\]\\]|[@<][\w:.-]+>?", " ", said).split())


def mask_typst(src: str) -> str:
    """Comments, raw text, and strings blanked, with the same length. Strings keep their quotation marks."""
    out = list(src)
    for m in re.finditer(r"//[^\n]*|/\*.*?\*/|(`{3,}).*?\1|`[^`\n]*`|\"(?:\\.|[^\"\\])*\"|\\.", src, re.S):
        if m[0].startswith("//") and src[max(0, m.start() - 1)] == ":":  # https://…
            continue
        a, b = (m.start() + 1, m.end() - 1) if m[0][0] == '"' else (m.start(), m.end())
        if m[0][0] == "\\":
            a = b = m.start()
            out[m.start() : m.end()] = "xx"[: m.end() - m.start()]
        out[a:b] = [c if c == "\n" else " " for c in src[a:b]]
    return "".join(out)


_PAIRS = {"(": ")", "[": "]", "{": "}"}


def _close(s: str, i: int) -> int:
    """Behind the bracket that closes the one at `i`, or -1"""
    end = _closed(s).get(i)
    return _look(s, i) if end is None else end


@lru_cache(maxsize=4)
def _closed(s: str) -> dict[int, int]:
    """Where every bracket of a text is closed, in one go. To look from each of them anew takes for ever if many are never closed."""
    ends: dict[int, int] = {}
    open_: list[tuple[str, int]] = []
    for m in _BRACKET.finditer(s):
        ch, n = m[0], m.start()
        if ch in _PAIRS:
            if ch == "(" and open_ and open_[-1][0] == "]" and not _CALLS.search(s, max(0, n - 2), n):
                continue
            open_.append((_PAIRS[ch], n))
            ends[n] = -1
        elif open_ and ch == open_[-1][0]:
            ends[open_.pop()[1]] = n + 1
    return ends


_BRACKET = re.compile(r"[()\[\]{}]")
_CALLS = re.compile(r"[#\w.\])-]\n?\Z")


def _look(s: str, i: int) -> int:
    stack = [_PAIRS[s[i]]]
    n = i + 1
    while n < len(s):
        ch = s[n]
        if ch == stack[-1]:
            stack.pop()
            if not stack:
                return n + 1
        elif ch in _PAIRS and not (ch == "(" and stack[-1] == "]" and not re.search(r"[#\w.\])-]$", s[max(0, n - 40) : n])):
            stack.append(_PAIRS[ch])
        elif ch == ")" and stack[-1] == "]":
            pass  # a bracket of the text
        n += 1
    return -1


@dataclass
class Arg:
    span: Span  # all of it, without the spaces around it
    name: str = ""
    value: Span | None = None


@dataclass
class Call:
    name: str
    start: int
    end: int
    args: list[Arg] = field(default_factory=list)
    inner: Span | None = None  # between the parentheses

    def get(self, name: str) -> Arg | None:
        return next((a for a in self.args if a.name == name), None)


def _strip(text: str, a: int, b: int) -> Span:
    while a < b and text[a].isspace():
        a += 1
    while b > a and text[b - 1].isspace():
        b -= 1
    return Span(a, b)


def _call(text: str, s: str, at: int) -> Call | None:
    """The call whose name begins at `at`"""
    m = re.compile(r"[A-Za-z][\w.-]*").match(s, at)
    if not m or s[m.end() : m.end() + 1] not in ("(", "["):
        return None
    c, i = Call(m[0], at, m.end()), m.end()
    if s[i] == "(":
        end = _close(s, i)
        if end < 0:
            return None
        c.inner = Span(i + 1, end - 1)
        a = n = i + 1
        while n < end:
            if s[n] in _PAIRS and n != i:
                n = _close(s, n)
                if n < 0:
                    return None
                continue
            if s[n] == "$":
                n = max(s.find("$", n + 1), n) + 1
                continue
            if s[n] == "," or n == end - 1:
                span = _strip(s, a, n)
                span = Span(span.start, span.end)
                if span.end > span.start:
                    k = re.compile(r"([a-z][\w-]*)\s*:\s*").match(s, span.start, span.end)
                    c.args.append(Arg(span, k[1], Span(k.end(), span.end)) if k else Arg(span, "", span))
                a = n + 1
            n += 1
        i = end
    while s[i : i + 1] == "[":
        end = _close(s, i)
        if end < 0:
            return None
        c.args.append(Arg(Span(i, end), "", Span(i, end)))
        i = end
    c.end = i
    return c


def _content(text: str, v: Span) -> Span:
    """Without the brackets of `[…]` or the marks of "…\""""
    raw = v.of(text)
    return Span(v.start + 1, v.end - 1) if raw[:1] + raw[-1:] in ("[]", '""') and len(raw) > 1 else v


class Options:
    """The named arguments of a call, with the names that LaTeX has for them"""

    def __init__(self, text: str, call: Call):
        self.text, self.call = text, call

    def get(self, key: str, default: str = "") -> str:
        a = self.call.get(key)
        if not a:
            return default
        said = a.value.of(self.text)
        return said[1:-1].replace('\\"', '"') if said.startswith('"') else said

    def change(self, new: dict[str, str | None]) -> list[Edit]:
        edits: list[Edit] = []
        for key, value in new.items():
            if value and key == "alt":
                value = '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
            edits += _set(self.text, self.call, key, value)
        return edits


def _set(text: str, c: Call, key: str, value: str | None) -> list[Edit]:
    have = c.get(key)
    if have and value:
        return [(have.value.start, have.value.end, value)] if have.value.of(text) != value else []
    if have:
        begin = text.rfind("\n", 0, have.span.start) + 1
        rest = re.compile(r"[ \t]*(?:,[ \t]*)?\n").match(text, have.span.end)
        if rest and not text[begin : have.span.start].strip() and begin > c.start:
            return [(begin, rest.end(), "")]  # with its line
        n = c.args.index(have)
        if n:
            return [(c.args[n - 1].span.end, have.span.end, "")]
        return [(have.span.start, c.args[1].span.start if len(c.args) > 1 else have.span.end, "")]
    if not value or not c.inner:
        return []
    own = [a for a in c.args if a.span.end <= c.inner.end]
    if not own:
        return [(c.inner.start, c.inner.start, f"{key}: {value}")]
    last = own[-1].span.end
    begin = text.rfind("\n", c.inner.start, own[-1].span.start)
    pad = "\n" + re.match(r"[ \t]*", text[begin + 1 :])[0] if begin >= 0 else " "
    return [(last, last, f",{pad}{key}: {value}")]


@dataclass
class Image:
    start: int
    end: int
    options: Options
    file: Span
    part: Asset | None = None


def find_assets(text: str) -> list[Asset]:
    s = mask_typst(text)
    out: list[Asset] = []
    taken = 0
    rules = [m.start() for m in re.finditer(r"#(?:let|show|set|import)\b", s)]

    def line(at: int) -> int:
        return text.count("\n", 0, at) + 1

    for m in re.finditer(r"#(figure|image|table|box|dropcap)(?=[(\[])", s):
        before = bisect_left(rules, m.start())
        if m.start() < taken or before and rules[before - 1] > s.rfind("\n", 0, m.start()):  # in the same line
            continue
        c = _call(text, s, m.start() + 1)
        if not c:
            continue
        if m[1] == "dropcap":
            out.append(_known(Thing("ornament", "lettrine", m.start(), c.end, line(m.start()), Span(m.start(), c.end)), c, Options(text, c)))
        elif m[1] == "box":
            if not _ORNAMENT.match(text, m.start()):
                continue
            inner = _call(text, s, c.args[0].value.start)
            a = Thing("ornament", "svg", m.start(), c.end, line(m.start()), Span(m.start(), c.end), values=(_content(text, inner.args[0].value),))
            out.append(_known(a, c, Options(text, inner)))
        else:
            out.append(_figure(text, s, m.start(), c, line) if m[1] == "figure" else _alone(text, s, m.start(), c, line))
        taken = out[-1].end
    from . import fields

    its = fields.find(text, "typst")
    starts = {f.start for f in its}
    return sorted([a for a in out if a.start not in starts] + its, key=lambda a: a.start)


def _known(a: Asset, call: Call, options: Options | None = None) -> Asset:
    a.call = call  # type: ignore[attr-defined]
    a.options = options  # type: ignore[assignment]
    return a


def _alone(text: str, s: str, start: int, c: Call, line) -> Asset:
    kind = "figure" if c.name == "image" else "table"
    a = _known(Thing(kind, "", start, c.end, line(start), Span(start, c.end)), c)
    if kind == "figure":
        a.images = _images(text, s, c.start, c.end)
    else:
        a.grid = (c.start, c.end)
    return a


def _figure(text: str, s: str, start: int, c: Call, line) -> Asset:
    end = c.end
    label = re.compile(r"[ \t]*(?:\n[ \t]*)?<([\w:.-]+)>").match(s, end)
    grid = re.compile(r"(?<![\w.-])table(?=\()").search(s, c.inner.start, c.inner.end) if c.inner else None
    a = _known(Thing("figure", "figure", start, label.end() if label else end, line(start), c.inner or Span(start, end)), c)
    if grid and not re.search(r"(?<![\w.-])image\(", s[c.inner.start : grid.start()]):
        a.kind = a.env = "table"
        t = _call(text, s, grid.start())
        a.grid = (t.start, t.end) if t else None
    if cap := c.get("caption"):
        a.caption = _content(text, cap.value)
    if label:
        a.label = Span(label.start(1), label.end(1))
    if place := c.get("placement"):
        a.placement = place.value
    if a.kind == "figure" and c.inner:
        a.images = _images(text, s, c.inner.start, c.inner.end)
        for m in re.compile(r"(?<![\w.-])figure(?=\()").finditer(s, c.inner.start, c.inner.end):  # each with a caption
            p = _call(text, s, m.start())
            if p:
                part = _known(Thing("figure", "subfigure", p.start, p.end, line(p.start), p.inner), p)
                if cap := p.get("caption"):
                    part.caption = _content(text, cap.value)
                for i in a.images:
                    if p.start < i.start < p.end:
                        i.part, part.images = part, [i]
    return a


def _images(text: str, s: str, a: int, b: int) -> list[Image]:
    out = []
    for m in re.compile(r"(?<![\w.-])image(?=\()").finditer(s, a, b):
        c = _call(text, s, m.start())
        if c and c.args and not c.args[0].name and text[c.args[0].value.start] == '"':
            out.append(Image(c.start, c.end, Options(text, c), _content(text, c.args[0].value)))
    return out


# ── changing ──


def _quoted(text: str) -> str:
    """As the content of a caption: a bracket that nobody closes would end it."""
    return text if text.count("[") == text.count("]") else text.replace("[", "\\[").replace("]", "\\]")


def set_caption(text: str, a: Asset, new: str) -> list[Edit]:
    new = _quoted(new.strip())
    if a.caption and new:
        return [(a.caption.start, a.caption.end, new)]
    if not a.env:
        return []
    return _set(text, a.call, "caption", f"[{new}]" if new else None)


def set_label(text: str, a: Asset, new: str) -> list[Edit]:
    new = re.sub(r"[^\w:.-]+", "-", new.strip()).strip("-")
    if a.env == "subfigure" or not a.env:
        return []  # only a whole figure can be referred to
    if a.label:
        if not new:
            return [(a.call.end, a.end, "")]
        old, s = a.label.of(text), mask_typst(text)
        return [(a.label.start, a.label.end, new), *((m.start(1), m.end(1), new) for m in re.finditer(rf"@({re.escape(old)})(?![\w:-]|\.\w)", s)),
                *((m.start(1), m.end(1), new) for m in re.finditer(rf"#ref\(\s*<({re.escape(old)})>", s))]  # fmt: skip
    return [(a.call.end, a.call.end, f" <{new}>")] if new else []


def alignment(text: str, a: Asset) -> str:
    return "center"


def set_alignment(text: str, a: Asset, new: str) -> list[Edit]:
    return []


def position(text: str, a: Asset) -> str:
    if not a.env:
        return "inline"
    if (scope := a.call.get("scope")) and "parent" in scope.value.of(text):
        return "wide"
    return "float" if a.placement and a.placement.of(text) != "none" else "here"


def where(text: str, a: Asset) -> str:
    """The letters that LaTeX has for it"""
    return {"top": "t", "bottom": "b"}.get(a.placement.of(text), "") if a.placement else ""


def _place(new: str, letters: str) -> str:
    return "top" if letters[:1] == "t" and "b" not in letters else "bottom" if letters[:1] == "b" and "t" not in letters else "auto"


def set_position(text: str, a: Asset, new: str, letters: str = "") -> list[Edit]:
    old = position(text, a)
    if new not in PLACES or new == old == "inline":
        return []
    if old == "inline":
        return [(a.start, a.end, _around(text[a.start + 1 : a.end], new, letters))]
    if new == "inline":
        body = [f"#{text[i.start : i.end]}" for i in a.images] or ([f"#{text[a.grid[0] : a.grid[1]]}"] if a.grid else [])
        return [(a.start, a.end, " ".join(body))] if body else []
    edits = _set(text, a.call, "placement", None if new == "here" else _place(new, letters))
    return edits + [e for e in _set(text, a.call, "scope", '"parent"' if new == "wide" else None) if e not in edits]


def _around(code: str, place: str, letters: str, caption: str = "", label: str = "") -> str:
    parts = [code]
    if place != "here":
        parts.append(f"placement: {_place(place, letters)}")
    if place == "wide":
        parts.append('scope: "parent"')
    if caption:
        parts.append(f"caption: [{_quoted(caption)}]")
    return "#figure(\n" + "".join(f"  {p},\n" for p in parts) + ")" + (f" <{label}>" if label else "")


def set_wrap_width(text: str, a: Asset, new: str) -> list[Edit]:
    return []


def set_file(a: Asset, n: int, new: str) -> list[Edit]:
    f = a.images[n].file
    return [(f.start, f.end, new)]


def each(a: Asset) -> bool:
    return any(i.part for i in a.images)


_OWN = "supplement: none, numbering: none"


def set_each(text: str, a: Asset, on: bool) -> list[Edit]:
    if on:
        return [(i.start, i.end, f"figure({text[i.start : i.end]}, caption: [], {_OWN})") for i in a.images if not i.part]
    edits, said = [], []
    for n, i in enumerate(a.images):
        if i.part:
            edits.append((i.part.start, i.part.end, text[i.start : i.end]))
            if i.part.caption and (words := i.part.caption.of(text).strip()):
                said.append(f"({chr(97 + n)}) {words}")
    if said:
        common = a.caption.of(text).strip() if a.caption else ""
        edits += set_caption(text, a, f"{common}{'' if common.endswith(('.', '!', '?')) else '.'} {'; '.join(said)}" if common else "; ".join(said))
    return edits


def add_beside(text: str, a: Asset, file: str) -> list[Edit]:
    """They stand in a grid, and share the width."""
    last = a.images[-1]
    own = each(a)
    new = f'image("{file}", width: 100%)'
    new = f"figure({new}, caption: [], {_OWN})" if own else new
    end = last.part.end if last.part else last.end
    s = mask_typst(text)
    around = next((c for m in re.compile(r"(?<![\w.-])grid(?=\()").finditer(s, a.start, last.start) if (c := _call(text, s, m.start())) and c.end > last.end), None)
    if around:
        n = len(a.images) + 1
        columns = around.get("columns")
        edits = [(columns.value.start, columns.value.end, _shares(n))] if columns else []
        return [*edits, (end, end, f", {new}")]
    if len(a.images) != 1:
        return [(end, end, f"\n  #{new}")]
    first = last.part or last
    wide = last.options.change({"width": "100%"})
    inner = apply(text[first.start : first.end], [(x - first.start, y - first.start, z) for x, y, z in wide])
    return [(first.start, first.end, f"grid(columns: {_shares(2)}, gutter: 1em, {inner}, {new})")]


def _shares(n: int) -> str:
    return "(" + ", ".join(["1fr"] * n) + ")"


def remove(text: str, a: Asset) -> list[Edit]:
    if a.kind == "field":
        return [(a.start, a.end, "")]
    if a.env == "lettrine" and a.call.args:
        return [(a.start, a.end, _content(text, a.call.args[-1].value).of(text))]
    begin, end = text.rfind("\n", 0, a.start) + 1, text.find("\n", a.end)
    end = len(text) if end < 0 else end
    whole = not text[begin : a.start].strip() and not text[a.end : end].strip()
    return [(begin, min(end + 1, len(text)), "")] if whole else [(a.start, a.end, "")]


def packages(text: str, assets: list[Asset] | None = None) -> list[str]:
    """What has to be imported at the beginning"""
    return ["droplet"] if "#dropcap" in mask_typst(text) else []


def loads(name: str) -> str:
    return {"droplet": '#import "@preview/droplet:0.3.1": dropcap\n'}[name]


# ── new ones ──


def figure(files: list[str], position: str = "here", where: str = "", width: str = "", caption: str = "", label: str = "", own: list[str] | None = None) -> str:
    say = lambda f, w: f'image("{f}"{f", width: {w}" if w else ""})'  # noqa: E731
    if position == "inline":
        return " ".join(f"#{say(f, width)}" for f in files)
    if len(files) == 1:
        inner = say(files[0], width)
    else:
        parts = [say(f, "100%") for f in files]
        if own:
            parts = [f"figure({p}, caption: [{_quoted(c)}], {_OWN})" for p, c in zip(parts, own)]  # noqa: B905 - Python 3.8
        inner = f"grid(columns: {_shares(len(files))}, gutter: 1em,\n    " + ",\n    ".join(parts) + ",\n  )"
    return _around(inner, position, where, caption, label)


# ── grids ──


def read_grid(text: str, a: Asset) -> Grid | None:
    if not a.grid:
        return None
    s = mask_typst(text)
    c = _call(text, s, a.grid[0])
    if not c or not c.inner or not (cols := c.get("columns")):
        return None
    said = cols.value.of(text)
    if re.fullmatch(r"\d+", said):
        n = int(said)
    elif said.startswith("("):
        n = len(_items(text, s, cols.value))
    else:
        n = 1
    if not 0 < n <= 60 or ".." in s[c.inner.start : c.inner.end] or "//" in text[c.inner.start : c.inner.end].replace("://", ""):
        return None
    align = c.get("align")
    words = [x.of(text).split("+")[0].strip() for x in _items(text, s, align.value)] if align and align.value.of(text).startswith("(") else [align.value.of(text).split("+")[0].strip()] * n if align else []
    if any(w not in _KINDS and w not in ("auto", "horizon") for w in words):
        return None
    columns = [Column(_KINDS.get(words[i % len(words)] if words else "", "l")) for i in range(n)]
    g = Grid(columns, [], [], [], "table", spec=c.inner, body=c.inner)
    row, room, rule = [], n, []

    def take(args: list[Arg], header: bool = False) -> bool:
        nonlocal row, room, rule
        for x in args:
            if x.name:
                if header:
                    return False
                continue
            raw = x.value.of(text)
            if raw.startswith(("table.hline", "table.vline")):
                if raw.startswith("table.vline"):
                    return False
                rule.append(raw)
                continue
            if raw.startswith(("table.header(", "table.footer(")):
                inner = _call(text, s, x.value.start)
                if not inner or not take(inner.args, True):
                    return False
                g.header = True  # type: ignore[attr-defined]
                continue
            if not row:
                g.rules.append("\n".join(rule))
                rule = []
            cell = _cell(text, s, x.value)
            if not cell or cell.span > room:
                return False
            row.append(cell)
            room -= cell.span
            if not room:
                g.rows.append(row)
                g.ends.append("")
                row, room = [], n
        return True

    if not take(c.args):
        return None
    if row:
        g.rows.append(row)
        g.ends.append("")
    g.rules.append("\n".join(rule))
    stroke = c.get("stroke")
    bare = bool(stroke) and stroke.value.of(text) == "none"
    if not bare and not stroke and not any(g.rules):
        g.rules = _rules(RULES["lines"], len(g.rows))
        g.columns[0].before = "|"
        for col in g.columns:
            col.after = ""
    elif bare and len(g.rows) > 0 and [bool(r) for r in g.rules] == [bool(r) for r in _rules(RULES["booktabs"], len(g.rows))]:
        g.rules = _rules(RULES["booktabs"], len(g.rows))
    return g if g.rows else None


def _items(text: str, s: str, span: Span) -> list[Span]:
    c = _call(text, "x" + s[span.start : span.end], 0) if s[span.start] == "(" else None
    return [Span(a.span.start + span.start - 1, a.span.end + span.start - 1) for a in c.args] if c else [span]


def _cell(text: str, s: str, v: Span) -> Cell | None:
    raw = v.of(text)
    if raw.startswith("table.cell"):
        c = _call(text, s, v.start)
        body = next((x for x in reversed(c.args) if not x.name), None) if c else None
        if not body or any(x.name not in ("colspan", "align", "") for x in c.args):
            return None
        span, align = c.get("colspan"), c.get("align")
        at = _content(text, body.value)
        return Cell(at.of(text), int(span.value.of(text)) if span else 1, _KINDS.get(align.value.of(text), "c") if align else "", at, _table_in(text, s, at))
    if raw.startswith("["):
        at = _content(text, v)
        return Cell(at.of(text).strip(), at=_strip(text, at.start, at.end), table=_table_in(text, s, at))
    if raw.startswith("table("):
        return Cell(raw, at=v, table=(v.start, v.end))
    return Cell(f"#{raw}" if not raw.startswith(("$", '"')) else raw.strip('"'), at=None)


def _table_in(text: str, s: str, at: Span) -> tuple[int, int] | None:
    at = _strip(text, at.start, at.end)
    k = at.start + (text[at.start : at.start + 1] == "#")
    if not s.startswith("table(", k):
        return None
    c = _call(text, s, k)
    return (c.start, c.end) if c and c.end == at.end else None


def set_cell(g: Grid, r: int, c: int, new: str) -> list[Edit] | None:
    at = g.rows[r][c].at
    return [(at.start, at.end, _quoted(new))] if at and new != g.rows[r][c].text else []


def _shown(c: Cell) -> str:
    said = _quoted(c.text)
    if c.span > 1:
        return f"table.cell(colspan: {c.span}, align: {_NAMES.get(c.align or 'c', 'center')})[{said}]"
    return f"[{said}]"


def grid_whole(g: Grid, indent: str = "", keep: str = "") -> str:
    """The whole call, without the # before it. `keep`: arguments that OpenTeX does not know"""
    style = g.style()
    n = len(g.columns)
    kinds = [c.kind if c.kind in _NAMES else "l" for c in g.columns]
    head = [f"columns: {n}"]
    if set(kinds) != {"l"}:
        head.append("align: " + (_NAMES[kinds[0]] if len(set(kinds)) == 1 else "(" + ", ".join(_NAMES[k] for k in kinds) + ")"))
    if style in ("booktabs", "none"):
        head.append("stroke: none")
    lines = [", ".join(head) + ","]
    if keep:
        lines.append(keep + ",")
    for y, row in enumerate(g.rows):
        if style == "booktabs" and g.rules[y]:
            lines.append("table.hline()," if y == 0 else "table.hline(stroke: 0.5pt),")
        elif style == "own" and g.rules[y]:
            lines += [r + "," for r in g.rules[y].split("\n") if r.startswith("table.")]
        cells = ", ".join(map(_shown, row)) + ", []" * (n - sum(c.span for c in row))
        lines.append(f"table.header({cells})," if y == 0 and (style == "booktabs" or getattr(g, "header", False)) else cells + ",")
    if style == "booktabs" and g.rules[-1]:
        lines.append("table.hline(),")
    elif style == "own" and g.rules[-1]:
        lines += [r + "," for r in g.rules[-1].split("\n") if r.startswith("table.")]
    return "table(\n" + "".join(f"{indent}  {line}\n" for line in lines) + f"{indent})"


def write_grid(text: str, a: Asset, g: Grid) -> list[Edit]:
    c = _call(text, mask_typst(text), a.grid[0])
    keep = ", ".join(x.span.of(text) for x in c.args if x.name and x.name not in ("columns", "align", "stroke") or x.name == "stroke" and g.style() == "own")
    if (cols := c.get("columns")) and cols.value.of(text).startswith("("):  # widths, as long as there are as many
        same = len(_items(text, mask_typst(text), cols.value)) == len(g.columns)
        new = grid_whole(g, _pad(text, a), keep)
        return [(a.grid[0], a.grid[1], new.replace(f"columns: {len(g.columns)},", f"columns: {cols.value.of(text)},", 1) if same else new)]
    return [(a.grid[0], a.grid[1], grid_whole(g, _pad(text, a), keep))]


def _pad(text: str, a: Asset) -> str:
    return re.match(r"[ \t]*", text[text.rfind("\n", 0, a.grid[0]) + 1 :])[0]


def set_style(g: Grid, style: str) -> None:
    g.rules = _rules(RULES[style], len(g.rows))
    g.columns[0].before = "|" if style == "lines" else ""


def add_row(g: Grid, at: int) -> None:
    _add_row(g, at)


def add_column(g: Grid, at: int, kind: str = "l") -> None:
    _add_column(g, at, kind)


def table(g: Grid, position: str = "here", where: str = "", caption: str = "", label: str = "") -> str:
    code = grid_whole(g, "" if position == "inline" else "  ")
    return f"#{code}" if position == "inline" else _around(code, position, where, caption, label)


def draft(g: Grid) -> str:
    return "#" + grid_whole(g)


def within(text: str, a: Asset, path: list[tuple[int, int]]) -> Asset | None:
    for r, c in path:
        g = read_grid(text, a)
        if not g or r >= len(g.rows) or c >= len(g.rows[r]) or not (t := g.rows[r][c].table):
            return None
        a = Thing("table", "", *t, a.line + text.count("\n", a.start, t[0]), Span(*t), grid=t)
    return a


def nested(text: str, a: Asset) -> list[list[tuple[int, int]]]:
    out, g = [], read_grid(text, a)
    for r, row in enumerate(g.rows if g else ()):
        for c, cell in enumerate(row):
            if cell.table and (inner := within(text, a, [(r, c)])):
                out += [[(r, c)], *([(r, c), *deeper] for deeper in nested(text, inner))]
    return out


def put_table(text: str, a: Asset, r: int, c: int, rows: int = 2, columns: int = 2) -> list[Edit]:
    g = read_grid(text, a)
    inner = new_grid(rows, columns, "none")
    inner.rows[0][0].text = g.rows[r][c].text
    at = g.rows[r][c].at
    return [(at.start, at.end, "#" + grid_whole(inner, _pad(text, a) + "    "))] if at else []


def dissolve(text: str, a: Asset, r: int, c: int) -> list[Edit]:
    cell, inner = read_grid(text, a).rows[r][c], within(text, a, [(r, c)])
    g = read_grid(text, inner) if inner else None
    if not g:
        return []
    words = " ".join(x.text for row in g.rows for x in row if x.text)
    bare = text[cell.at.start : cell.at.start + 6] == "table("
    return [(cell.at.start, cell.at.end, f"[{words}]" if bare else words)]


# ── ornaments ──


def file_of(entry: dict) -> str:
    """The name of the picture that an ornament becomes"""
    m = re.search(r"\\([A-Za-z]+)(?:\[[^\]]*\])?(?:\{(\d+)\})?", entry["code"])
    return f"{FOLDER}/{m[1]}{'-' + m[2] if m[2] else ''}.svg"


def svg_of(entry: dict) -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {entry["w"]} {entry["h"]}" width="{entry["w"] / 50:g}pt" height="{entry["h"] / 50:g}pt"><path d="{entry["d"]}"/></svg>\n'


def ornament(code: str, how: str = "line", size: str = "") -> str:
    """`code`: a file. `size`: a height or width, such as `height: 1.5em`"""
    box = f'#box(image("{code}", {size or "height: 0.8em"}))'
    return box if how == "line" else f"\n#align(center, {box[1:]})\n"


def lettrine_at(text: str, caret: int) -> list[Edit] | None:
    s = mask_typst(text)
    begin = max((m.end() for m in re.finditer(r"\n[ \t]*\n", s[:caret])), default=0)
    end = re.compile(r"\n[ \t]*\n|\Z").search(s, max(begin, caret)).start()
    while m := re.compile(r"[ \t]*(?:=+ |#(?:set|show|import|let|include)\b)[^\n]*\n\s*").match(s, begin):
        begin = m.end()
    m = re.compile(r"\s*([^\W\d_])").match(s, begin)
    if not m or begin >= end:
        return None
    a = m.start(1)
    return [(a, end, f"#dropcap(height: 2, gap: 4pt)[{text[a:end].rstrip()}]")]


__all__ = ["drop_column", "drop_row", "merge", "split"]
