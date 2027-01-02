"""Figures, tables, and ornaments in a LaTeX source: where they are, and how one detail of them changes.

The source stays in charge. Every change is a list of edits `(start, end, new text)` that touches only what it is about,
so spacing, comments, and whatever OpenTeX does not know stay as they were. Offsets count code points."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from typing import Tuple  # noqa: UP035 - Python 3.8 has no tuple[…]

from .latex import mask_latex

Edit = Tuple[int, int, str]  # noqa: UP006

PLACES = ("float", "here", "left", "right", "wide", "inline")
SPREAD = True  # a figure may stand on the left, in the middle, or on the right

FIGURES = ("figure", "figure*", "wrapfigure", "SCfigure", "sidewaysfigure", "sidewaysfigure*")
TABLES = ("table", "table*", "wraptable", "sidewaystable", "sidewaystable*")
GRIDS = ("tabular", "tabular*", "tabularx", "tabulary", "longtable")
WRAPS = {"wrapfigure": "figure", "wraptable": "table"}
PACKAGES = {"wrapfigure": "wrapfig", "wraptable": "wrapfig", "SCfigure": "sidecap", "sidewaysfigure": "rotating", "sidewaystable": "rotating"}
ALIGN = {"center": "\\centering", "left": "\\raggedright", "right": "\\raggedleft"}
# What the fourier-orns, pifont, and similar packages call their ornaments: data/ornaments.json has the pictures.
_ORNAMENT = re.compile(
    r"\\(?:lettrine|pgfornament|adforn|ding|(?:adf[a-z]{3,}|adfS|(?:deco(?:one|two|six|three|four)|flowerone|leaf|aldine|oldpilcrow)[a-zA-Z]*|(?:left|right)hand|starredbullet|noway|warning|caution|bomb)(?![A-Za-z@]))"
)


def apply(text: str, edits: list[Edit]) -> str:
    for a, b, new in sorted(edits, reverse=True):
        text = text[:a] + new + text[b:]
    return text


# ───────────────────────────── reading ─────────────────────────────


def _close(s: str, i: int, pair: str = "{}") -> int:
    """The end of the group that begins at `i`; -1 if it has none."""
    depth, n = 0, i
    while n < len(s):
        ch = s[n]
        if ch == "\\":
            n += 2
            continue
        if ch == pair[0] and (pair == "{}" or depth == 0 or s[i] == ch):
            depth += 1
        elif ch == pair[1]:
            depth -= 1
            if depth == 0:
                return n + 1
        elif ch == "{" and pair != "{}":  # a brace hides the bracket in it
            n = _close(s, n)
            if n < 0:
                return -1
            continue
        n += 1
    return -1


def _space(s: str, i: int) -> int:
    while i < len(s) and s[i] in " \t\n":
        i += 1
    return i


@dataclass(frozen=True)
class Span:
    """What is between two brackets, without them"""

    start: int
    end: int

    def of(self, text: str) -> str:
        return text[self.start : self.end]


def _optional(s: str, i: int) -> tuple[Span | None, int]:
    k = _space(s, i)
    if k < len(s) and s[k] == "[" and (e := _close(s, k, "[]")) > 0:
        return Span(k + 1, e - 1), e
    return None, i


def _argument(s: str, i: int) -> tuple[Span | None, int]:
    k = _space(s, i)
    if k < len(s) and s[k] == "{" and (e := _close(s, k)) > 0:
        return Span(k + 1, e - 1), e
    return None, i


def _split(s: str, span: Span, by: str = ",") -> list[Span]:
    out, at, i = [], span.start, span.start
    while i < span.end:
        if s[i] == "\\":
            i += 2
            continue
        if s[i] == "{":
            i = max(_close(s, i), i + 1)
            continue
        if s[i] == by:
            out.append(Span(at, i))
            at = i + 1
        i += 1
    return [*out, Span(at, span.end)]


@dataclass
class Options:
    """The `key=value` list in the brackets of a command. `after`: where brackets would go if there are none."""

    text: str
    span: Span | None
    after: int
    own: dict[str, tuple[Span, str]] = field(default_factory=dict)

    def __post_init__(self):
        if self.span:
            for part in _split(self.text, self.span):
                key, eq, value = part.of(self.text).partition("=")
                if key.strip():
                    value = value.strip()
                    if value.startswith("{") and _close(value, 0) == len(value):
                        value = value[1:-1]
                    self.own[key.strip()] = (part, value if eq else "true")

    def get(self, key: str, default: str = "") -> str:
        return self.own[key][1] if key in self.own else default

    def change(self, new: dict[str, str | None]) -> list[Edit]:
        """`None` or "" takes a key out, and "true" is a key without a value. The order of the others stays."""
        edits: list[Edit] = []
        kept = [k for k in self.own if new.get(k, "x")]
        added = [_pair(k, v) for k, v in new.items() if v and k not in self.own]
        if not self.span:
            return [(self.after, self.after, f"[{','.join(added)}]")] if added else []
        if not kept:
            if added:
                return [(self.span.start, self.span.end, ",".join(added))]
            return [(self.span.start - 1, self.span.end + 1, "")]
        parts = [p for p, _ in self.own.values()]
        for i, (key, (part, value)) in enumerate(self.own.items()):
            if key not in new:
                continue
            if new[key]:
                if new[key] != value:
                    raw = part.of(self.text)
                    lead = raw[: len(raw) - len(raw.lstrip())]
                    edits.append((part.start, part.end, lead + _pair(key, new[key]) + raw[len(raw.rstrip()) :]))
            else:  # with the comma before it, or after it if it was the first
                a = part.start - 1 if i else part.start
                b = part.end if i else min(parts[1].start, self.span.end) if len(parts) > 1 else part.end
                edits.append((a, b, ""))
        if edits and edits[0][0] == self.span.start and not edits[0][2]:  # several of the first ones go
            first = next(p for k, (p, _) in self.own.items() if k in kept)
            edits = [(self.span.start, first.start, ""), *(e for e in edits if e[0] >= first.start)]
        if added:
            comma = "" if self.span.of(self.text).rstrip().endswith(",") else ","
            edits.append((self.span.end, self.span.end, comma + ",".join(added)))
        return edits


def _pair(key: str, value: str) -> str:
    if value == "true":
        return key
    return f"{key}={{{value}}}" if re.search(r"[,=\[\]]", value) else f"{key}={value}"


@dataclass
class Image:
    start: int
    end: int
    options: Options
    file: Span
    part: Asset | None = None  # the subfigure around it, with a caption and a label of its own


@dataclass
class Asset:
    kind: str  # figure, table, or ornament
    env: str  # figure, wrapfigure …; "" for a picture or grid by itself; an ornament's command
    start: int
    end: int
    line: int
    inner: Span
    images: list[Image] = field(default_factory=list)
    caption: Span | None = None
    label: Span | None = None
    placement: Span | None = None
    grid: tuple[int, int] | None = None  # a table's tabular, with \\begin and \\end
    wrap: tuple[Span, Span] | None = None  # the side and the width
    options: Options | None = None  # of an ornament
    values: tuple[Span, ...] = ()  # an ornament's arguments

    def title(self, text: str) -> str:
        """What a list shows of it."""
        if self.caption and (said := _plain(self.caption.of(text))):
            return said
        if self.images:
            return self.images[0].file.of(text).strip().rsplit("/", 1)[-1]
        if self.kind == "table" and self.grid:
            g = read_grid(text, self)
            cells = [c.text for c in g.rows[0] if not c.table] if g else []
            return " · ".join(filter(None, map(_plain, cells)))
        if self.env == "lettrine" and len(self.values) == 2:
            return self.values[0].of(text) + self.values[1].of(text)
        if self.kind == "field":
            from . import fields

            return fields.title(text, self)
        return text[self.start : self.end] if self.kind == "ornament" else ""


def _plain(tex: str) -> str:
    tex = re.sub(r"\\(?:label|ref|cite\w*|footnote)\s*(?:\[[^\]]{0,1000}\])*\{[^{}]*\}", "", tex)
    return " ".join(re.sub(r"\\[A-Za-z@]+\*?|[{}$~]", " ", tex).split())


def _command(s: str, name: str, span: Span) -> tuple[int, Span | None, Span, int] | None:
    """The first \\name[…]{…} in a span, not within another figure's part: its start, both arguments, and its end"""
    for m in re.compile(rf"\\{name}\*?(?![A-Za-z@])").finditer(s, span.start, span.end):
        short, i = _optional(s, m.end())
        body, e = _argument(s, i)
        if body:
            return m.start(), short, body, e
    return None


def _without_parts(s: str, span: Span) -> str:
    """Pictures side by side have captions and labels of their own: these are not the figure's."""
    out = s
    for m in re.finditer(r"\\begin\{(subfigure|subtable|minipage)\}", s[span.start : span.end]):
        a = span.start + m.start()
        b = _end_of(s, m[1], a, span.end)
        if b > 0 and ("\\label" in s[a:b] or "\\caption" in s[a:b]) and m[1] != "minipage":
            out = out[:a] + " " * (b - a) + out[b:]
    return out


def _end_of(s: str, env: str, start: int, limit: int | None = None) -> int:
    depth = 0
    for m in re.compile(rf"\\(begin|end)\s*\{{{re.escape(env)}\}}").finditer(s, start, limit if limit is not None else len(s)):
        depth += 1 if m[1] == "begin" else -1
        if depth == 0:
            return m.end()
    return -1


def find_assets(text: str) -> list[Asset]:
    s = mask_latex(text)
    out: list[Asset] = []
    taken: list[Span] = []
    lines = [0, *(m.end() for m in re.finditer("\n", text))]

    def line(at: int) -> int:
        import bisect

        return bisect.bisect_right(lines, at)

    def free(at: int) -> bool:
        return not any(t.start <= at < t.end for t in taken)

    for m in re.finditer(r"\\begin\s*\{([A-Za-z]+\*?)\}", s):
        env = m[1]
        if env not in (*FIGURES, *TABLES, *GRIDS) or not free(m.start()):
            continue
        end = _end_of(s, env, m.start())
        if end < 0:
            continue
        inner = Span(m.end(), s.rindex("\\end", 0, end))
        kind = "figure" if env in FIGURES else "table"
        a = Asset(kind, "" if env in GRIDS else env, m.start(), end, line(m.start()), inner)
        if env in GRIDS:
            a.grid = (m.start(), end)
        else:
            i = m.end()
            if env in WRAPS:
                _lines, i = _optional(s, i)
                side, i = _argument(s, i)
                _over, i = _optional(s, i)
                wide, i = _argument(s, i)
                a.wrap = (side, wide) if side and wide else None
            else:
                a.placement, i = _optional(s, i)
            a.inner = Span(i, inner.end)
            if g := re.compile(r"\\begin\s*\{(" + "|".join(map(re.escape, GRIDS)) + r")\}").search(s, i, inner.end):
                e = _end_of(s, g[1], g.start(), inner.end)
                a.grid = (g.start(), e) if e > 0 else None
        if env not in GRIDS or env == "longtable":
            own = _without_parts(s, a.inner)
            for name in ("caption", "label"):
                if found := _command(own, name, a.inner):
                    setattr(a, name, found[2])
        a.images = _images(text, s, a.inner)
        _parts(s, a, line)
        taken.append(Span(a.start, a.end))
        out.append(a)
    for img in _images(text, s, Span(0, len(s))):
        if free(img.start) and not _defines(s, img.start):
            out.append(Asset("figure", "", img.start, img.end, line(img.start), Span(img.start, img.end), [img]))
    for m in _ORNAMENT.finditer(s):
        name = m[0][1:]
        if _defines(s, m.start()) or s[max(0, m.start() - 1)] == "\\":
            continue
        i = m.end()
        opts, i = _optional(s, i) if name in ("lettrine", "pgfornament") else (None, i)
        o = Options(text, opts, m.end())
        values = []
        for _ in range({"lettrine": 2, "pgfornament": 1, "adforn": 1, "ding": 1}.get(name, 0)):
            v, i = _argument(s, i)
            if v:
                values.append(v)
        out.append(Asset("ornament", name, m.start(), i, line(m.start()), Span(m.start(), i), options=o, values=tuple(values)))
    from . import fields

    out += [f for f in fields.find(text) if not _defines(s, f.start)]
    return sorted(out, key=lambda a: a.start)


def _parts(s: str, a: Asset, line) -> None:
    for m in re.compile(r"\\begin\s*\{subfigure\}").finditer(s, a.inner.start, a.inner.end):
        end = _end_of(s, "subfigure", m.start(), a.inner.end)
        if end < 0:
            continue
        _at, i = _optional(s, m.end())
        wide, i = _argument(s, i)
        part = Asset("figure", "subfigure", m.start(), end, line(m.start()), Span(i, s.rindex("\\end", 0, end)))
        part.wrap = (Span(i, i), wide) if wide else None
        for name in ("caption", "label"):
            if found := _command(s, name, part.inner):
                setattr(part, name, found[2])
        for img in a.images:
            if part.start < img.start < part.end:
                img.part = part
                part.images = [img]


def _defines(s: str, at: int) -> bool:
    """In a line that defines a command: that is not a place in the document."""
    begin = s.rfind("\n", 0, at) + 1
    return bool(re.match(r"\s*\\(?:(?:re|provide)?newcommand|providecommand|def|NewDocumentCommand|usepackage|DeclareRobustCommand)\b", s[begin:at]))


def _images(text: str, s: str, span: Span) -> list[Image]:
    out = []
    for m in re.compile(r"\\includegraphics\*?(?![A-Za-z@])").finditer(s, span.start, span.end):
        opts, i = _optional(s, m.end())
        file, e = _argument(s, i)
        if file:
            out.append(Image(m.start(), e, Options(text, opts, m.end()), file))
    return out


# ───────────────────────────── changing ─────────────────────────────


def _whole_line(text: str, a: int, b: int) -> tuple[int, int]:
    """With its line, if nothing else is on it"""
    begin, end = text.rfind("\n", 0, a) + 1, text.find("\n", b)
    end = len(text) if end < 0 else end
    return (begin, min(end + 1, len(text))) if not text[begin:a].strip() and not text[b:end].strip() else (a, b)


def _indent(text: str, a: Asset) -> str:
    begin = text.rfind("\n", 0, a.start) + 1
    return re.match(r"[ \t]*", text[begin:])[0] + "  "


def _remove(text: str, a: Asset, name: str) -> list[Edit]:
    found = _command(_without_parts(mask_latex(text), a.inner), name, a.inner)
    if not found:
        return []
    start, _short, _body, end = found
    if name == "caption" and a.label and (m := re.match(r"\s*\\label\s*\{", text[end:])) and "\n" not in m[0]:
        return [(start, end, "")]
    x, y = _whole_line(text, start, end)
    return [(x, y, "")]


def set_caption(text: str, a: Asset, new: str) -> list[Edit]:
    new = new.strip()
    if a.caption:
        return [(a.caption.start, a.caption.end, new)] if new else _remove(text, a, "caption")
    if not new or not a.env:
        return []
    made = f"\\caption{{{new}}}"
    if a.label:
        at = text.rindex("\\label", 0, a.label.start)
        return [(at, at, made)]
    return [_new_line(text, a, made, above=a.kind == "table")]


def set_label(text: str, a: Asset, new: str) -> list[Edit]:
    """The references in the same file go along."""
    new = re.sub(r"[\s{}\\%#~,]+", "-", new.strip()).strip("-")
    if a.label:
        old = a.label.of(text)
        if not new:
            return _remove(text, a, "label")
        s, edits = mask_latex(text), [(a.label.start, a.label.end, new)]
        for m in re.finditer(r"\\(?:page|name|auto|[cC]|eq|v|sub|full)?ref(?:range)?\*?\s*(?:\[[^\]]*\])?\s*\{", s):
            e = _close(s, m.end() - 1)
            for part in _split(s, Span(m.end(), e - 1)) if e > 0 else ():
                if part.of(s).strip() == old.strip():
                    edits.append((part.start, part.end, new))
        return edits
    if not new or not a.env:
        return []
    made = f"\\label{{{new}}}"
    if a.caption:
        return [(a.caption.end + 1, a.caption.end + 1, made)]
    return [_new_line(text, a, made)]


def _new_line(text: str, a: Asset, made: str, above: bool = False) -> Edit:
    """Before the end of the environment, or above a table's grid"""
    at = a.grid[0] if above and a.grid else a.inner.end
    begin = text.rfind("\n", 0, at) + 1
    if text[begin:at].strip():
        return at, at, f"\n{_indent(text, a)}{made}\n"
    return begin, begin, f"{_indent(text, a)}{made}\n"


def alignment(text: str, a: Asset) -> str:
    s = mask_latex(text)[a.inner.start : a.inner.end]
    return next((k for k, c in ALIGN.items() if re.search(re.escape(c) + r"(?![A-Za-z])", s)), "")


def set_alignment(text: str, a: Asset, new: str) -> list[Edit]:
    s, have = mask_latex(text), alignment(text, a)
    if have:
        at = s.index(ALIGN[have], a.inner.start)
        end = at + len(ALIGN[have])
        return [(at, end, ALIGN[new])] if new else [(*_whole_line(text, at, end), "")]
    return [(a.inner.start, a.inner.start, f"\n{_indent(text, a)}{ALIGN[new]}")] if new and a.env else []


def position(text: str, a: Asset) -> str:
    """inline, float, here (just there), wide (over both columns), left, right (text beside it), or other"""
    if not a.env:
        return "inline"
    if a.env in WRAPS:
        return {"l": "left", "r": "right", "i": "left", "o": "right"}.get(a.wrap[0].of(text).strip()[:1].lower(), "other") if a.wrap else "other"
    if a.env in ("figure*", "table*"):
        return "wide"
    if a.env not in ("figure", "table"):
        return "other"
    return "here" if a.placement and a.placement.of(text).strip() == "H" else "float"


def set_position(text: str, a: Asset, new: str, where: str = "") -> list[Edit]:
    """`where`: the letters that say where a float may go, such as `tb`"""
    old = position(text, a)
    if new == old and (new not in ("float", "wide") or where == (a.placement.of(text) if a.placement else "")) or new in ("other", ""):
        return []
    if old == "inline":
        if new == "inline":
            return []
        return [(a.start, a.end, _around(text[a.start : a.end], a, new, where))]
    if new == "inline":  # what is in it goes on by itself: a caption needs a figure
        body = [text[i.start : i.end] for i in a.images] or ([text[a.grid[0] : a.grid[1]]] if a.grid else [])
        return [(a.start, a.end, " ".join(body))] if body else []
    base = WRAPS.get(a.env, a.env.rstrip("*"))
    head, tail = _head(base, new, where, _width(text, a))
    edits = [(a.start, a.inner.start, head), (a.inner.end, a.end, f"\\end{{{tail}}}")]
    if len(a.images) == 1:
        o = a.images[0].options
        if new in ("left", "right") and old not in ("left", "right"):
            edits += o.change({"width": "\\linewidth"})
        elif old in ("left", "right") and new not in ("left", "right") and o.get("width") == "\\linewidth":
            edits += o.change({"width": _width(text, a)})
    return edits


def _width(text: str, a: Asset) -> str:
    if a.wrap:
        return a.wrap[1].of(text)
    wide = a.images[0].options.get("width") if len(a.images) == 1 else ""
    return re.sub(r"\\linewidth|\\columnwidth", lambda _m: "\\textwidth", wide) if wide and wide not in ("\\linewidth", "\\textwidth", "\\columnwidth") else "0.4\\textwidth"


def _head(base: str, new: str, where: str, width: str) -> tuple[str, str]:
    if new in ("left", "right"):
        return f"\\begin{{wrap{base}}}{{{new[0]}}}{{{width}}}", f"wrap{base}"
    env = base + "*" * (new == "wide")
    return f"\\begin{{{env}}}" + ("[H]" if new == "here" else f"[{where}]" if where else ""), env


def _around(code: str, a: Asset, new: str, where: str) -> str:
    head, tail = _head(a.kind, new, where, "0.4\\textwidth")
    return f"{head}\n  \\centering\n  {code}\n\\end{{{tail}}}"


def set_wrap_width(text: str, a: Asset, new: str) -> list[Edit]:
    return [(a.wrap[1].start, a.wrap[1].end, new)] if a.wrap and new.strip() else []


def set_file(a: Asset, n: int, new: str) -> list[Edit]:
    f = a.images[n].file
    return [(f.start, f.end, new)]


_SHARE = r"[\d.]*\\(?:line|text|column)width"


def each(a: Asset) -> bool:
    """Whether each picture has a caption of its own"""
    return any(i.part for i in a.images)


def set_each(text: str, a: Asset, on: bool) -> list[Edit]:
    """A caption for each of the pictures, or one for all. No words are lost: those of the pictures go into the common one."""
    if on:
        pad, edits = _indent(text, a), []
        for i in a.images:
            if i.part:
                continue
            wide = i.options.get("width") or f"{int(100 * 0.96 / len(a.images)) / 100:g}\\linewidth"
            inner = apply(text[i.start : i.end], [(x - i.start, y - i.start, new) for x, y, new in i.options.change({"width": "\\linewidth"})])
            edits.append((i.start, i.end, f"\\begin{{subfigure}}{{{wide}}}\n{pad}  {inner}\n{pad}  \\caption{{}}\n{pad}\\end{{subfigure}}"))
        return edits
    edits, said = [], []
    for n, i in enumerate(a.images):
        if not i.part:
            continue
        wide = i.part.wrap[1].of(text) if i.part.wrap else ""
        change = {"width": wide} if wide and re.fullmatch(_SHARE, i.options.get("width", "\\linewidth")) else {}
        inner = apply(text[i.start : i.end], [(x - i.start, y - i.start, new) for x, y, new in i.options.change(change)])
        edits.append((i.part.start, i.part.end, inner))
        if i.part.caption and (words := i.part.caption.of(text).strip()):
            said.append((n, words))
    if said:
        common = a.caption.of(text).strip() if a.caption else ""
        listed = "; ".join(f"({chr(97 + n)}) {w}" for n, w in said)
        edits += set_caption(text, a, f"{common}{'' if common.endswith(('.', '!', '?')) else '.'} {listed}" if common else listed)
    return edits


def add_beside(text: str, a: Asset, file: str) -> list[Edit]:
    """Another picture to the right of the last one; all of them share the width."""
    n = len(a.images) + 1
    share = f"{int(100 * 0.96 / n) / 100:g}\\linewidth"
    if last := a.images[-1].part:
        pad = _indent(text, a)
        edits = [(i.part.wrap[1].start, i.part.wrap[1].end, share) for i in a.images if i.part and i.part.wrap and re.fullmatch(_SHARE, i.part.wrap[1].of(text))]
        new = f"\\hfill\n{pad}\\begin{{subfigure}}{{{share}}}\n{pad}  \\includegraphics[width=\\linewidth]{{{file}}}\n{pad}  \\caption{{}}\n{pad}\\end{{subfigure}}"
        return [*edits, (last.end, last.end, new)]
    edits = [e for i in a.images if re.fullmatch(_SHARE, i.options.get("width", "\\linewidth")) for e in i.options.change({"width": share})]
    at = a.images[-1].end
    return [*edits, (at, at, f"\\hfill\n{_indent(text, a)}\\includegraphics[width={share}]{{{file}}}")]


def remove(text: str, a: Asset) -> list[Edit]:
    if a.env == "lettrine" and len(a.values) == 2:  # the letters stay
        return [(a.start, a.end, a.values[0].of(text) + a.values[1].of(text))]
    if a.kind == "field":  # it stands within a line, which stays
        return [(a.start, a.end, "")]
    return [(*_whole_line(text, a.start, a.end), "")]


def packages(text: str, assets: list[Asset] | None = None) -> list[str]:
    """What the figures and tables of this code need in the preamble."""
    s, need = mask_latex(text), []
    for name, rx in (
        ("graphicx", r"\\includegraphics"),
        ("wrapfig", r"\\begin\{wrap(?:figure|table)\}"),
        ("float", r"\\begin\{(?:figure|table)\}\[H\]"),
        ("rotating", r"\\begin\{sideways(?:figure|table)"),
        ("sidecap", r"\\begin\{SC(?:figure|table)"),
        ("subcaption", r"\\begin\{sub(?:figure|table)\}"),
        ("booktabs", r"\\(?:top|mid|bottom|cmid)rule"),
        ("tabularx", r"\\begin\{tabularx\}"),
        ("longtable", r"\\begin\{longtable\}"),
        ("multirow", r"\\multirow"),
        ("lettrine", r"\\lettrine"),
        ("pgfornament", r"\\pgfornament"),
        ("pifont", r"\\ding\b"),
        ("adforn", r"\\adf(?:orn|[a-zS]+)"),
        ("fourier-orns", r"\\(?:deco(?:one|two|six|three|four)|flowerone|leaf(?:[NS][EW]|left|right)|aldine|oldpilcrow|(?:left|right)hand|starredbullet|noway|warning|caution|bomb)[a-z]*(?![A-Za-z])"),
    ):
        if re.search(rx, s):
            need.append(name)
    from . import fields

    return need + [n for n in fields.needs(text, fields.find(text)) if n not in need]


# ───────────────────────────── new ones ─────────────────────────────


def figure(files: list[str], position: str = "float", where: str = "htbp", width: str = "", caption: str = "", label: str = "", own: list[str] | None = None) -> str:
    """`own`: a caption for each of several pictures"""
    wrap = position in ("left", "right")
    width = width or ("0.4\\textwidth" if wrap else "0.8\\linewidth" if len(files) == 1 else "")
    if position == "inline":
        return " ".join(f"\\includegraphics[width={width or '0.8' + chr(92) + 'linewidth'}]{{{f}}}" for f in files)
    head, tail = _head("figure", position, where, width)
    if len(files) == 1:
        body = f"  \\includegraphics[width={chr(92) + 'linewidth' if wrap else width}]{{{files[0]}}}\n"
    else:
        share = f"{int(100 * 0.96 / len(files)) / 100:g}\\linewidth"
        if own:
            parts = [f"  \\begin{{subfigure}}{{{share}}}\n    \\includegraphics[width=\\linewidth]{{{f}}}\n    \\caption{{{c}}}\n  \\end{{subfigure}}" for f, c in zip(files, own)]  # noqa: B905 - Python 3.8
        else:
            parts = [f"  \\includegraphics[width={share}]{{{f}}}" for f in files]
        body = "\\hfill\n".join(parts) + "\n"
    said = f"  \\caption{{{caption}}}" if caption else "  " if label else ""
    said += f"\\label{{{label}}}" if label else ""
    return f"{head}\n  \\centering\n{body}{said + chr(10) if said.strip() else ''}\\end{{{tail}}}"


# ───────────────────────────── grids ─────────────────────────────

_RULE = re.compile(r"\s*\\(?:hline|toprule|midrule|bottomrule|(?:cmidrule|cline)|addlinespace|specialrule|endhead|endfirsthead|endfoot|endlastfoot)(?![A-Za-z])")
RULES = {  # above the first row, below it, between the others, below the last
    "booktabs": ("\\toprule", "\\midrule", "", "\\bottomrule"),
    "lines": ("\\hline", "\\hline", "\\hline", "\\hline"),
    "none": ("", "", "", ""),
}


@dataclass
class Cell:
    text: str
    span: int = 1
    align: str = ""  # of a merged one
    at: Span | None = None  # where the text is in the source
    table: tuple[int, int] | None = None  # a table within the cell, and nothing else


@dataclass
class Column:
    kind: str = "l"
    before: str = ""  # a line, or @{…}
    after: str = ""

    def __str__(self) -> str:
        return self.before + self.kind + self.after


@dataclass
class Grid:
    columns: list[Column]
    rows: list[list[Cell]]
    rules: list[str]  # one more than rows
    ends: list[str]  # \\\\ or \\\\[2pt]
    env: str = "tabular"
    width: str = ""  # tabularx, tabular*
    option: str = ""
    spec: Span | None = None
    body: Span | None = None

    def style(self) -> str:
        have = [" ".join(r.split()) for r in self.rules]
        n = len(self.rows)
        return next((k for k, v in RULES.items() if have == _rules(v, n)), "own")


def _rules(style: tuple[str, str, str, str], n: int) -> list[str]:
    top, head, between, last = style
    return [top, *([head] if n > 1 else []), *([between] * (n - 2)), last][: n + 1]


def read_spec(spec: str) -> list[Column] | None:
    out, before, i = [], "", 0
    while i < len(spec):
        ch = spec[i]
        if ch.isspace():
            i += 1
        elif ch in "|":
            before += ch
            i += 1
        elif ch in "@!><":
            e = _close(spec, _space(spec, i + 1)) if spec[_space(spec, i + 1) : _space(spec, i + 1) + 1] == "{" else -1
            if e < 0:
                return None
            if ch == "<" and out:
                out[-1].after += spec[i:e]
            else:
                before += spec[i:e]
            i = e
        elif ch.isalpha():
            e = i + 1
            if ch in "pmbPMBLCRSwW" and spec[_space(spec, e) : _space(spec, e) + 1] == "{":
                e = _close(spec, _space(spec, e))
            elif ch in "wW" or ch == "S" and spec[e : e + 1] == "[":
                e = _close(spec, e, "[]") if spec[e : e + 1] == "[" else -1
            if e < 0:
                return None
            out.append(Column(spec[i:e], before))
            before, i = "", e
        else:
            return None  # *{3}{c} and the like
    if before and out:
        out[-1].after += before
    return out or None


def read_grid(text: str, a: Asset) -> Grid | None:
    """The table's cells, or None if it has something that a plain grid cannot show: then it is edited in the source."""
    if not a.grid:
        return None
    s, (start, end) = mask_latex(text), a.grid
    m = re.compile(r"\\begin\s*\{([A-Za-z]+\*?)\}").match(s, start)
    i, width = m.end(), None
    if m[1] in ("tabularx", "tabular*", "tabulary"):
        width, i = _argument(s, i)
        if not width:
            return None
    option, i = _optional(s, i)
    spec, i = _argument(s, i)
    if not spec or not (columns := read_spec(spec.of(text))):
        return None
    body = Span(i, s.rindex("\\end", 0, end))
    # What is in an environment within a cell belongs to the cell, and a table there is read by itself.
    for e in re.compile(r"\\begin\s*\{([A-Za-z]+\*?)\}").finditer(s, body.start, body.end):
        if s[e.start()] == "\\" and (z := _end_of(s, e[1], e.start(), body.end)) > 0:
            s = s[: e.start()] + "\\relax".ljust(z - e.start(), "x")[: z - e.start()] + s[z:]
    if re.search(r"(?<!\\)(?:\\\\)*%|\\begin\s*\{|\\verb|\\caption|\\label", s[body.start : body.end]):
        return None
    g = Grid(columns, [], [], [], m[1], width.of(text) if width else "", option.of(text) if option else "", spec, body)
    at = body.start
    while True:
        rule = at
        while r := _RULE.match(s, at):
            at = r.end()
            if s[at : at + 1] == "(":
                at = max(s.find(")", at) + 1, at)
            opt, at = _optional(s, at) if s[at : at + 1] == "[" else (None, at)
            while s[at : at + 1] == "{" and (e := _close(s, at)) > 0:
                at = e
        g.rules.append(text[rule:at].strip())
        if not s[at : body.end].strip():
            return g if g.rows and all(sum(c.span for c in row) <= len(columns) for row in g.rows) else None
        row, cell, i, sep = [], at, at, ""
        while i < body.end:
            if s.startswith("\\\\", i) or re.compile(r"\\tabularnewline(?![A-Za-z])").match(s, i):
                e = i + 2 if s[i + 1] == "\\" else i + len("\\tabularnewline")
                e += s[e : e + 1] == "*"
                opt, after = _optional(s, e) if re.match(r"[ \t]*\[\s*-?[\d.]+\s*[a-z]{2}\s*\]", s[e:]) else (None, e)
                sep, e = text[i:after], after
                break
            if s[i] == "\\":
                i += 2
            elif s[i] == "{":
                i = _close(s, i)
                if i < 0:
                    return None
            elif s[i] == "&":
                row.append(_cell(text, s, cell, i))
                cell = i = i + 1
            else:
                i += 1
        else:
            e = body.end
        row.append(_cell(text, s, cell, min(i, body.end)))
        g.rows.append(row)
        g.ends.append(sep)
        at = e


def _cell(text: str, s: str, a: int, b: int) -> Cell:
    raw = text[a:b]
    a += len(raw) - len(raw.lstrip())
    b = max(a, b - (len(raw) - len(raw.rstrip())))
    if m := re.compile(r"\\multicolumn\s*\{\s*(\d+)\s*\}\s*").match(s, a):
        align, i = _argument(s, m.end())
        inside, e = _argument(s, i)
        if align and inside and e == b:
            return Cell(inside.of(text), int(m[1]), align.of(text), inside, _table_in(text, inside))
    return Cell(text[a:b], at=Span(a, b), table=_table_in(text, Span(a, b)))


def _table_in(text: str, at: Span) -> tuple[int, int] | None:
    raw = at.of(text)
    a, b = at.start + len(raw) - len(raw.lstrip()), at.end - (len(raw) - len(raw.rstrip()))
    m = re.compile(r"\\begin\s*\{([A-Za-z]+\*?)\}").match(text, a, b)
    return (a, b) if m and m[1] in GRIDS and _end_of(mask_latex(text[a:b]), m[1], 0) == b - a else None


def within(text: str, a: Asset, path: list[tuple[int, int]]) -> Asset | None:
    """The table in a cell of a table, and so on: `path` has a row and a cell for each step."""
    for r, c in path:
        g = read_grid(text, a)
        if not g or r >= len(g.rows) or c >= len(g.rows[r]) or not (t := g.rows[r][c].table):
            return None
        a = Asset("table", "", *t, a.line + text.count("\n", a.start, t[0]), Span(*t), grid=t)
    return a


def nested(text: str, a: Asset) -> list[list[tuple[int, int]]]:
    """The paths of all tables within this one, each before those that are in it"""
    out, g = [], read_grid(text, a)
    for r, row in enumerate(g.rows if g else ()):
        for c, cell in enumerate(row):
            if cell.table and (inner := within(text, a, [(r, c)])):
                out += [[(r, c)], *([(r, c), *deeper] for deeper in nested(text, inner))]
    return out


def put_table(text: str, a: Asset, r: int, c: int, rows: int = 2, columns: int = 2) -> list[Edit]:
    """A table into a cell; what was there becomes its first cell."""
    g = read_grid(text, a)
    inner = new_grid(rows, columns, "none")
    inner.rows[0][0].text = g.rows[r][c].text
    inner.columns[0].before, inner.columns[-1].after = "@{}", "@{}"  # as wide as the cell
    begin = text.rfind("\n", 0, a.grid[0]) + 1
    return set_cell(g, r, c, grid_whole(inner, re.match(r"[ \t]*", text[begin:])[0] + "    "))


def dissolve(text: str, a: Asset, r: int, c: int) -> list[Edit]:
    """The words of a table within a cell, without the table"""
    cell = read_grid(text, a).rows[r][c]
    inner = within(text, a, [(r, c)])
    g = read_grid(text, inner) if inner else None
    return [(cell.at.start, cell.at.end, " ".join(x.text for row in g.rows for x in row if x.text))] if g else []


def grid_code(g: Grid, indent: str = "") -> str:
    """The grid as LaTeX, with its columns one below the other"""
    shown = [[f"\\multicolumn{{{c.span}}}{{{c.align or 'c'}}}{{{c.text}}}" if c.span > 1 else c.text for c in row] for row in g.rows]
    wide = [0] * len(g.columns)
    for row, cells in zip(g.rows, shown):  # noqa: B905 - Python 3.8
        at = 0
        for c, t in zip(row, cells):  # noqa: B905 - Python 3.8
            if c.span == 1 and at < len(wide) and "\n" not in t:
                wide[at] = max(wide[at], min(len(t), 40))
            at += c.span
    lines = []
    for n, (row, cells) in enumerate(zip(g.rows, shown)):  # noqa: B905 - Python 3.8
        if g.rules[n]:
            lines.append(g.rules[n])
        at, parts = 0, []
        for c, t in zip(row, cells):  # noqa: B905 - Python 3.8
            room = sum(wide[at : at + c.span]) + 3 * (c.span - 1)
            parts.append(t.ljust(room))
            at += c.span
        last = n == len(g.rows) - 1
        end = g.ends[n] or ("\\\\" if not last or g.rules[-1] else "")
        lines.append((" & ".join(parts).rstrip() + " " + end).rstrip())
    if g.rules[-1]:
        lines.append(g.rules[-1])
    return "".join(f"\n{indent}  {line}" for line in lines) + f"\n{indent}"


def grid_whole(g: Grid, indent: str = "") -> str:
    head = f"\\begin{{{g.env}}}" + (f"{{{g.width}}}" if g.width else "") + (f"[{g.option}]" if g.option else "")
    return f"{head}{{{''.join(map(str, g.columns))}}}{grid_code(g, indent)}\\end{{{g.env}}}"


def set_cell(g: Grid, r: int, c: int, new: str) -> list[Edit]:
    at = g.rows[r][c].at
    return [(at.start, at.end, new)] if at and new != g.rows[r][c].text else []


def write_grid(text: str, a: Asset, g: Grid) -> list[Edit]:
    """After rows, columns, or lines have changed"""
    begin = text.rfind("\n", 0, a.grid[0]) + 1
    indent = re.match(r"[ \t]*", text[begin:])[0]
    return [(g.spec.start, g.spec.end, "".join(map(str, g.columns))), (g.body.start, g.body.end, grid_code(g, indent))]


def new_grid(rows: int, columns: int, style: str = "booktabs") -> Grid:
    cells = [[Cell("") for _ in range(columns)] for _ in range(rows)]
    return Grid([Column() for _ in range(columns)], cells, _rules(RULES[style], rows), ["\\\\"] * rows)


def set_style(g: Grid, style: str) -> None:
    g.rules = _rules(RULES[style], len(g.rows))
    lined = style == "lines"
    for n, col in enumerate(g.columns):
        col.before = ("|" if lined else "") + col.before.replace("|", "")
        col.after = col.after.replace("|", "") + ("|" if lined and n == len(g.columns) - 1 else "")


def add_row(g: Grid, at: int) -> None:
    style = g.style()
    g.rows.insert(at, [Cell("") for _ in g.columns])
    g.ends.insert(at, "\\\\")
    if style != "own":
        g.rules = _rules(RULES[style], len(g.rows))
    else:
        g.rules.insert(at + (at == 0), "")
    if not g.ends[-1]:
        g.ends[-1] = "\\\\"


def drop_row(g: Grid, at: int) -> None:
    if len(g.rows) < 2:
        return
    style = g.style()
    del g.rows[at], g.ends[at]
    if style != "own":
        g.rules = _rules(RULES[style], len(g.rows))
    else:
        gone = g.rules.pop(at + 1 if at + 1 < len(g.rules) - 1 else at)
        if gone and not g.rules[at]:
            g.rules[at] = gone


def _which(row: list[Cell], column: int) -> tuple[int, int]:
    """The cell that covers a column, and where it begins"""
    at = 0
    for n, c in enumerate(row):
        if at <= column < at + c.span:
            return n, at
        at += c.span
    return len(row), at


def add_column(g: Grid, at: int, kind: str = "l") -> None:
    lined = g.columns[0].before.startswith("|") and g.style() == "lines"
    g.columns.insert(at, Column(kind, "|" if lined else ""))
    if lined and at == len(g.columns) - 1:
        g.columns[at].after, g.columns[at - 1].after = g.columns[at - 1].after, ""
    for row in g.rows:
        n, begins = _which(row, at)
        if n < len(row) and begins < at:
            row[n].span += 1
        else:
            row.insert(n, Cell(""))


def drop_column(g: Grid, at: int) -> None:
    if len(g.columns) < 2:
        return
    last = at == len(g.columns) - 1
    gone = g.columns.pop(at)
    if last and "|" in gone.after:
        g.columns[-1].after += "|"
    for row in g.rows:
        n, _ = _which(row, at)
        if n < len(row):
            if row[n].span > 1:
                row[n].span -= 1
            else:
                del row[n]


def merge(g: Grid, r: int, first: int, last: int) -> None:
    """The columns `first` to `last` of a row in one cell"""
    row = g.rows[r]
    while sum(c.span for c in row) < len(g.columns):
        row.append(Cell(""))
    a, begins = _which(row, first)
    b, _ = _which(row, last)
    if b >= len(row) or a == b:
        return
    text = " ".join(c.text for c in row[a : b + 1] if c.text)
    row[a : b + 1] = [Cell(text, sum(c.span for c in row[a : b + 1]), "c")]


def split(g: Grid, r: int, column: int) -> None:
    n, _ = _which(g.rows[r], column)
    if n < len(g.rows[r]) and (c := g.rows[r][n]).span > 1:
        g.rows[r][n : n + 1] = [Cell(c.text), *(Cell("") for _ in range(c.span - 1))]


def table(g: Grid, position: str = "float", where: str = "htbp", caption: str = "", label: str = "") -> str:
    if position == "inline":
        return grid_whole(g)
    head, tail = _head("table", position, where, "0.4\\textwidth")
    said = f"  \\caption{{{caption}}}" if caption else "  " if label else ""
    said += f"\\label{{{label}}}" if label else ""
    return f"{head}\n  \\centering\n{said + chr(10) if said.strip() else ''}  {grid_whole(g, '  ')}\n\\end{{{tail}}}"


_SPECIAL = {"\\": "\\textbackslash{}", "~": "\\textasciitilde{}", "^": "\\textasciicircum{}", **{c: "\\" + c for c in "&%$#_{}"}}


def from_spreadsheet(copied: str) -> list[list[str]] | None:
    """The cells of what a spreadsheet, or a file with commas, puts on the clipboard; None if it is something else"""
    copied = copied.strip("\n")
    if "\t" in copied:
        rows = list(csv.reader(io.StringIO(copied), delimiter="\t"))
    else:
        try:
            sort = csv.Sniffer().sniff(copied if len(copied) < 20000 else copied[:20000].rpartition("\n")[0] or copied[:20000], delimiters=",;")
        except csv.Error:
            return None
        rows = list(csv.reader(io.StringIO(copied), sort))
        if len(rows) < 2 or len({len(r) for r in rows}) != 1:
            return None
    wide = max(map(len, rows), default=0)
    if wide < 2 and len(rows) < 2:
        return None
    return [["".join(_SPECIAL.get(ch, ch) for ch in c.strip()) for c in r] + [""] * (wide - len(r)) for r in rows]


# ───────────────────────────── ornaments ─────────────────────────────


def lettrine_at(text: str, caret: int) -> list[Edit] | None:
    """Make the first letter of the caret's paragraph a large one. None if it begins with something else than a word."""
    s = mask_latex(text)
    begin = max((m.end() for m in re.finditer(r"\n[ \t]*\n", s[:caret])), default=0)
    if (m := re.search(r"\\begin\s*\{document\}", s[:caret])) and m.end() > begin:
        begin = m.end()
    while m := re.compile(r"\s*(?:\\(?:(?:sub)*section|chapter|part|paragraph)\*?\s*(?:\[[^\]]*\])?\{[^{}]*\}|\\label\{[^{}]*\}|\\noindent(?![A-Za-z])|\\begin\{document\}|%[^\n]*)").match(s, begin):
        begin = m.end()
    m = re.compile(r"\s*([^\W\d_])((?:[^\W\d_]|['’])*)").match(s, begin)
    if not m:
        return None
    return [(m.start(1), m.end(2), f"\\lettrine{{{m[1]}}}{{{m[2]}}}")]


def ornament(code: str, how: str = "line", size: str = "") -> str:
    """`how`: in the line, or as a break between two paragraphs. `size`: LaTeX's word for it, such as `Large`"""
    big = f"\\{size} " if size else ""
    if how == "line":
        return f"{{{big}{code}}}" if big else code
    return f"\n\\begin{{center}}\n  {big}{code}\n\\end{{center}}\n"


def where(text: str, a: Asset) -> str:
    return a.placement.of(text) if a.placement else ""


def draft(g: Grid) -> str:
    return grid_whole(g)


def room(all_: list[Asset], text: str, caret: int, in_line: bool) -> int:
    """Where a new one can go: a figure within a figure stops TeX. In a line, only the very beginning of a figure or table
    is no place, where the wizard itself puts the cursor when somebody looks at it."""
    for a in all_:
        begin = text.rfind("\n", 0, a.start) + 1
        if a.kind != "ornament" and (a.env or a.kind == "table") and (caret == a.start if in_line else begin <= caret <= a.end):
            return a.end
    return caret


def of(dialect: str):
    """The module for a dialect: this one, or that for Typst"""
    if dialect == "typst":
        from . import assets_typst

        return assets_typst
    import sys

    return sys.modules[__name__]
