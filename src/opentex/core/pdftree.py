"""What the pages of a PDF say, as a tree like Pandoc's (tree.py): headings, paragraphs, lists, tables, figures, notes, formulas.

A PDF has none of that, only signs in places (pdfread.py). It is read as people read a page whose words they cannot follow: by
its columns, indents, gaps, and sizes. Where the PDF itself says more, in its list of bookmarks or its links, that counts first."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import fields, pdfmath
from .pdfread import Box, Char, Font, Link, Page, Pdf
from .tree import el, plain_text, raw, reference

STOP = {
    "en": "the of and to in is that for with as are this we by on be", "de": "der die und das ist nicht mit den von zu ein eine auf für dem des",
    "fr": "le la les des et est une dans que pour qui sur pas par du", "es": "el la los las de que y en un una por con para del se",
    "it": "il di che e la per un una sono con non del della nel si", "nl": "de het een en van is dat op te in zijn met voor niet aan",
    "pt": "o a os as de que e do da em um uma para com não", "pl": "w i na z do się nie że jest to o od po jak",
}  # fmt: skip
CAPTION = re.compile(r"^(Figure|Fig\.?|Abbildung|Abb\.?|Figura|Table|Tabelle|Tab\.|Tableau|Tabla|Tabella|Algorithm|Listing)\s*((?:[A-Z]\.?)?\d+(?:[.-]\d+)*)?\s*[:.|–—]?\s+", re.I)
TABLES = ("tab",)
BULLETS = "•◦▪‣·–—∗*▸►○●■➢⋄⁃∙"
ENUM = re.compile(r"\(?(\d{1,3}|[a-zA-Z]|[ivxIVX]{1,5})[.)]\)?")
ABSTRACT = {"abstract", "zusammenfassung", "kurzfassung", "résumé", "resumen", "sommario", "resumo", "samenvatting", "streszczenie", "summary"}
REFERENCES = {"references", "bibliography", "literatur", "literaturverzeichnis", "referencias", "références", "bibliographie", "bibliografia", "referências", "works cited", "literature"}
LISTS = {"list of figures": "\\listoffigures", "list of tables": "\\listoftables", "abbildungsverzeichnis": "\\listoffigures", "tabellenverzeichnis": "\\listoftables", "table des figures": "\\listoffigures", "liste des tableaux": "\\listoftables", "índice de figuras": "\\listoffigures", "índice de tablas": "\\listoftables"}
CONTENTS = {"contents", "table of contents", "inhaltsverzeichnis", "inhalt", "table des matières", "índice", "indice", "sommaire", "inhoudsopgave", "spis treści"}
NUMBER = re.compile(r"^((?:chapter|kapitel|chapitre|capítulo|section|§|appendix|anhang)\s+)?((?:[A-Z]|\d{1,2})(?:\.\d{1,2})*|[IVX]{1,5})[.:]?\s+(?=\S)", re.I)


@dataclass
class Token:
    """A piece of a paragraph. what: text, space, math, note, ref, cite, picture"""

    what: str
    text: str = ""
    style: tuple = ()  # of: bold, italic, mono, caps, up, down, url:…
    n: int = -1  # of the formula


@dataclass
class Taken:
    """A formula as it was found, so that it can be looked at again."""

    tex: str
    page: int
    box: Box
    chars: list[Char]
    display: bool
    doubts: list[str]


@dataclass
class Line:
    page: int
    column: int
    chars: list[Char]
    rules: list[Box]
    y: float
    size: float
    x0: float = 0
    x1: float = 0
    top: float = 0
    bottom: float = 0
    text: str = ""
    left: float = 0  # of its column
    right: float = 0
    tight: bool = False  # it goes on in the next

    @property
    def w(self) -> float:
        return self.x1 - self.x0


@dataclass
class Block:
    """A table or a figure, in its place among the lines"""

    what: str
    page: int
    column: int
    box: Box
    chars: list[Char] = field(default_factory=list)
    rules: list[Box] = field(default_factory=list)
    left: float = 0
    right: float = 0

    @property
    def top(self) -> float:
        return self.box.y0

    @property
    def bottom(self) -> float:
        return self.box.y1


@dataclass
class Found:
    doc: dict
    formulas: list[Taken]
    pictures: list[tuple[int, Box, str]]  # page, place, name of the file
    size: float
    two: bool
    chapters: bool
    contents: bool
    paper: tuple[float, float]
    margins: tuple[float, float, float, float]  # left, right, top, bottom
    language: str
    strange: set[str]
    numbered: bool
    cites: bool = False


FIELD = 0xF0000  # signs from here on are fields, by their number
_PLAIN = Font("field", False, False, False, False, False, False, False)


def _tex(s: str) -> str:
    return re.sub(r"([&%$#_{}])", r"\\\1", s.replace("\\", ""))


def _norm(s: str) -> str:
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKD", s)).lower()


def _mode(pairs) -> float:
    count: Counter = Counter()
    for value, weight in pairs:
        count[value] += weight
    return count.most_common(1)[0][0] if count else 0


class Reader:
    def __init__(self, pdf: Pdf, folder: str = "figures"):
        self.pdf, self.folder = pdf, folder
        chars = [c for p in pdf.pages for c in p.chars]
        self.size = _mode((round(c.size * 2) / 2, 1) for c in chars if c.c.isalpha()) or 10
        self.formulas: list[Taken] = []
        self.pictures: list[tuple[int, Box, str]] = []
        self.strange: set[str] = set()
        self.words: Counter = Counter()
        self.notes: dict[tuple[int, str], list[Token]] = {}
        self.labels: dict[str, str] = {}  # what TeX called a place: what it is called now
        self.keys: dict[str, str] = {}  # of the bibliography: number → key
        self.lines_said: Counter = Counter()
        self.two = False
        self.contents = False
        self.fields: list[tuple[str, dict]] = []
        self.under: set[int] = set()  # signs that are underlined

    # ───────────────────────────── from signs to lines ─────────────────────────────

    def flow(self) -> list:
        """All lines, tables, and figures in the order of reading"""
        self._find_running()
        out = []
        columns = []
        for page in self.pdf.pages:
            made, two = self._page(page)
            out += made
            columns.append(two)
        self.two = sum(columns) * 2 > len(columns)
        return out

    def _rows(self, chars: list[Char]) -> list[list[Char]]:
        """Signs by the line that they stand on, whatever their size"""
        rows: list[list[Char]] = []
        for c in sorted(chars, key=lambda c: (c.y, c.x0)):
            for r in reversed(rows[-6:]):
                if abs(r[-1].y - c.y) < 0.12 * c.size:
                    r.append(c)
                    break
            else:
                rows.append([c])
        return rows

    @staticmethod
    def _said(row: list[Char]) -> str:
        out = ""
        last = None
        for c in sorted(row, key=lambda c: c.x0):
            out += (" " if last and (c.x0 - last.x1 > 0.17 * c.size or c.space) else "") + c.c
            last = c
        return out

    def _find_running(self) -> None:
        """Page numbers, and what stands at the top or the bottom of several pages"""
        self.running: list[set[int]] = []
        found: Counter = Counter()
        edges = []
        for p in self.pdf.pages:
            rows = self._rows(p.chars)
            rows.sort(key=lambda r: r[0].y)
            some = [(r, "top") for r in rows[:3] if r[0].y < 0.13 * p.h] + [(r, "end") for r in rows[-3:] if r[0].y > 0.87 * p.h]
            keyed = []
            for r, where in some:
                said = self._said(r).strip()
                key = (where, re.sub(r"\d+|\b[ivxlc]+\b", "#", said))
                keyed.append((r, said, key))
            for key in {k for _, _, k in keyed}:
                found[key] += 1
            edges.append(keyed)
        for page, keyed in zip(self.pdf.pages, edges):  # noqa: B905 - Python 3.8
            gone: set[int] = set()
            lines = [b for b in page.rules if b.w > 0.55 * page.w]
            for r, said, key in keyed:
                # A head or foot that a line across the page sets apart is one on a single page, too.
                if r[0].size < 1.05 * self.size and any((0 < b.y0 - r[0].y < 8 if key[0] == "top" else 0 < r[0].y - b.y0 < 2 * r[0].size) for b in lines) and not any(o[0].y < r[0].y - 1 if key[0] == "top" else o[0].y > r[0].y + 1 for o, _, _ in keyed if o is not r and (o[0].y < 0.5 * page.h) == (key[0] == "top")):
                    gone.update(map(id, r))
                    continue
                alone = bool(re.fullmatch(r"[-–—\s]*(?:page |seite )?(\d{1,4}|[ivxlc]{1,6})(?: ?(?:/|of|von) ?\d+)?[-–—\s]*", said, re.I))
                y, high = r[0].y, r[0].size
                alone = alone and not any(abs(o[0].y - y) < 1.25 * max(high, o[0].size) for o, _, _ in keyed if o is not r)  # and no exponent in the first line
                if alone or found[key] >= max(2, min(4, 0.3 * len(self.pdf.pages))) and re.sub(r"\W", "", key[1]):
                    gone.update(map(id, r))
            self.running.append(gone)

    def _page(self, page: Page) -> tuple[list, bool]:
        chars = [c for c in page.chars if id(c) not in self.running[page.n]]
        if not chars and not page.pictures and not page.drawings:
            return [], False
        rules = list(page.rules)
        blocks: list[Block] = []
        chars, rules = self._fields(page, chars, rules)
        for box in self._figures(page, chars, rules, {id(d) for d in self._used}):
            blocks.append(Block("figure", page.n, 0, box))
            chars = [c for c in chars if not box.holds(c.mid, c.y - 0.25 * c.size, 1)]
            rules = [r for r in rules if not box.near(r, 1)]
        for box, its in self._tables(page, chars, rules):
            t = Block("table", page.n, 0, box, [c for c in chars if box.holds(c.mid, c.y - 0.2 * c.size)], its)
            blocks.append(t)
            chars = [c for c in chars if not box.holds(c.mid, c.y - 0.2 * c.size)]
            rules = [r for r in rules if not box.near(r, 0.5)]
        gutter = self._gutter(page, chars)
        for box in self._in_rows(chars) if page.recognized and gutter is None else ():
            blocks.append(Block("table", page.n, 0, box, [c for c in chars if box.holds(c.mid, c.y - 0.2 * c.size)], []))
            chars = [c for c in chars if not box.holds(c.mid, c.y - 0.2 * c.size)]
        x0, x1 = self._edges(chars, page)
        cols = [(x0, x1)] if gutter is None else [(x0, gutter - 2), (gutter + 2, x1)]
        parts: list[list[Char]] = [[], [], []]  # left or only one, right, across
        across: list[tuple[float, float]] = []
        if gutter is None:
            parts[0] = chars
        else:
            for r in self._rows(chars):
                r.sort(key=lambda c: c.x0)
                cross = any(c.x0 < gutter + 1 and c.x1 > gutter - 1 for c in r)
                if not cross:
                    a = [c for c in r if c.mid < gutter]
                    b = r[len(a) :]
                    cross = bool(a and b and b[0].x0 - a[-1].x1 < 0.9 * a[-1].size)
                if cross:
                    parts[2] += r
                    across.append((min(c.top for c in r), max(c.bottom for c in r)))
                else:
                    for c in r:
                        parts[0 if c.mid < gutter else 1].append(c)
        lines: list = []
        for n, part in enumerate(parts):
            its = [r for r in rules if gutter is None or n == 2 or (r.x0 + r.x1) / 2 < gutter and n == 0 or (r.x0 + r.x1) / 2 > gutter and n == 1]
            made = self._lines(page, part, its)
            left, right = (x0, x1) if n == 2 or gutter is None else cols[n]
            if made:
                left = self._left(made, left)
                right = max(i.x1 for i in made) if n < 2 else x1
            for line in made:
                line.column, line.left, line.right = n, left, right
            lines += made
        for b in blocks:
            b.column = 0 if gutter is None else 2 if b.box.x0 < gutter - 8 and b.box.x1 > gutter + 8 else 0 if b.box.x0 < gutter - 8 else 1
            b.left, b.right = (x0, x1) if gutter is None or b.column == 2 else cols[b.column]
            lines.append(b)
        if gutter is None:
            return sorted(lines, key=lambda i: i.top), False
        out: list = []
        wide = sorted((i for i in lines if i.column == 2), key=lambda i: i.top)
        rest = [i for i in lines if i.column != 2]
        for w in wide:
            before = [i for i in rest if (i.top + i.bottom) / 2 < w.top]
            out += sorted(before, key=lambda i: (i.column, i.top)) + [w]
            gone = set(map(id, before))
            rest = [i for i in rest if id(i) not in gone]
        return out + sorted(rest, key=lambda i: (i.column, i.top)), True

    @staticmethod
    def _left(lines: list[Line], otherwise: float) -> float:
        """Where most lines begin: the rest is indented, or hangs"""
        count = Counter(round(i.x0) for i in lines)
        best = [x for x, n in count.items() if n >= 0.25 * max(count.values()) and n > 1]
        return min(best) if best else min([i.x0 for i in lines] or [otherwise])

    @staticmethod
    def _edges(chars: list[Char], page: Page) -> tuple[float, float]:
        return (min(c.x0 for c in chars), max(c.x1 for c in chars)) if chars else (0, page.w)

    def _gutter(self, page: Page, chars: list[Char]) -> float | None:
        rows = [sorted(r, key=lambda c: c.x0) for r in self._rows(chars) if len(r) > 5]
        if len(rows) < 8:
            return None
        lo, hi = min(r[0].x0 for r in rows), max(r[-1].x1 for r in rows)
        best = None
        for step in range(-20, 21):
            x = (lo + hi) / 2 + step * 0.006 * (hi - lo)
            crossing = left = right = 0
            for r in rows:
                if any(c.x0 < x + 3 and c.x1 > x - 3 for c in r) or any(a.x1 < x < b.x0 and b.x0 - a.x1 < 0.9 * a.size for a, b in zip(r, r[1:])):  # noqa: B905 - Python 3.8
                    crossing += 1
                left += r[0].x0 < x - 0.2 * (hi - lo)
                right += r[-1].x1 > x + 0.2 * (hi - lo)
            if min(left, right) >= 5 and crossing < 0.4 * len(rows) and (best is None or (crossing, abs(step)) < best[0]):
                best = ((crossing, abs(step)), x)
        if best is None:
            return None
        # In a list with short lines nothing crosses either: both sides have to be full.
        # And lines from edge to edge say nothing about columns.
        x = best[1]
        rows = [r for r in rows if not any(c.x0 < x + 3 and c.x1 > x - 3 for c in r) and not any(a.x1 < x < b.x0 and b.x0 - a.x1 < 0.9 * a.size for a, b in zip(r, r[1:]))]  # noqa: B905 - Python 3.8
        full = lambda side: sum(1 for r in rows if sum(c.x1 - c.x0 for c in r if (c.mid < x) == side) > 0.3 * (hi - lo))  # noqa: E731
        return x if min(full(True), full(False)) >= 4 else None

    # ── what is drawn ──

    # ── forms ──

    def _mark(self, page: Page, env: str, box: Box, y: float, **v) -> Char:
        """A field takes part in its line as if it were a sign. It is told from others by its number."""
        self.fields.append((env, {"width": f"{max(box.w - 1, 4) / 28.3465:.1f}cm", **v}))
        return Char(chr(FIELD + len(self.fields) - 1), _PLAIN, self.size, box.x0, box.x1, y, True, 0.7 * self.size, 0)

    def _fields(self, page: Page, chars: list[Char], rules: list[Box]) -> tuple[list[Char], list[Box]]:
        """What is to be filled in: fields of the PDF itself, and lines and boxes that are drawn for a pen"""
        self._used: list[Box] = []
        new: list[Char] = []
        gone: set[int] = set()
        rows = self._rows(chars)
        line_at = lambda box: next((r[0].y for r in sorted(rows, key=lambda r: abs(r[0].y - box.y1)) if box.y0 - 2 < r[0].y < box.y1 + 3 and min(abs(c.x1 - box.x0) for c in r) < 400), box.y1 - 0.25 * min(box.h, 16))  # noqa: E731
        names: Counter = Counter()
        for e in page.entries:
            names[e.name] += 1
            if names[e.name] > 1:  # several boxes of which one can be chosen
                e.name = f"{e.name}-{names[e.name]}"
            if e.env == "choice" and e.preset not in e.choices or re.search(r"[\x00-\x1f\ufeff\ufffd]", e.preset):
                e.preset = ""
            near = [d for d in page.drawings if d.near(e.box, 2) and abs(d.w - e.box.w) < 6 and abs(d.h - e.box.h) < 6]
            self._used += near
            rules = [r for r in rules if not (e.box.holds((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2, 2.5) and r.w < e.box.w + 6 and r.h < e.box.h + 6)]
            gone |= {id(c) for c in chars if e.box.holds(c.mid, c.y - 0.25 * c.size, 0.5)}  # what is filled in already, which is its value
            more = {"height": f"{e.box.h / 28.3465:.1f}cm"} if e.lines else {}
            y = line_at(e.box) if not e.lines else e.box.y0 + self.size
            new.append(self._mark(page, e.env, e.box, y, name=e.name, about=e.about, preset=e.preset, choices=",".join(e.choices), most=e.most, boxes=e.boxes, required=e.required, on=e.on, **more))
        left = [c for c in chars if id(c) not in gone]
        made, rules = self._boxes(page, left, rules)
        new += made
        made, rules, taken = self._lines_to_fill(page, left, rules)
        new += made
        out = [c for c in left if id(c) not in taken]
        return self._underscores(page, out) + new, rules

    def _boxes(self, page: Page, chars: list[Char], rules: list[Box]) -> tuple[list[Char], list[Box]]:
        """Empty boxes: small ones are to be ticked, and several beside each other take a letter each"""
        boxes = [d for d in page.drawings if 5 < d.w < 40 and 5 < d.h < 40 and not any(d.near(u, 1) for u in self._used)]
        up = sorted((r for r in rules if r.h > r.w and 6 < r.h < 40), key=lambda r: (round(r.y0), r.x0))
        flat = [r for r in rules if r.w > r.h]
        used: list[Box] = []
        for a, b in zip(up, up[1:]):  # noqa: B905 - Python 3.8
            if abs(a.y0 - b.y0) < 1.5 and abs(a.y1 - b.y1) < 1.5 and 5 < b.x0 - a.x0 < 40:
                sides = [r for r in flat if r.x0 < a.x0 + 2 and r.x1 > b.x1 - 2 and (abs(r.y0 - a.y0) < 2 or abs(r.y1 - a.y1) < 2)]
                if len({round(r.y0) for r in sides}) >= 2:
                    boxes.append(Box(a.x0, a.y0, b.x1, a.y1))
                    used += [a, b, *sides]
        empty = [b for b in boxes if not any(b.holds(c.mid, c.y - 0.3 * c.size) for c in chars)]
        empty.sort(key=lambda b: (round(b.y0 / 3), b.x0))
        groups: list[list[Box]] = []
        for b in empty:
            last = groups[-1][-1] if groups else None
            if last and abs(last.y0 - b.y0) < 2 and abs(last.w - b.w) < 2 and abs(last.h - b.h) < 2 and -2 < b.x0 - last.x1 < 3:
                if b.x0 - last.x0 > 2:
                    groups[-1].append(b)
            else:
                groups.append([b])
        rows = {}
        for g in groups:
            rows.setdefault((round(g[0].x0), round(g[-1].x1)), []).append(g)
        out: list[Char] = []
        for g in groups:
            whole = Box(g[0].x0, g[0].y0, g[-1].x1, g[0].y1)
            stacked = [o for o in rows[round(g[0].x0), round(g[-1].x1)] if o is not g and min(abs(o[0].y0 - g[0].y1), abs(o[0].y1 - g[0].y0)) < 3]
            if stacked and len(g) > 1:  # an empty table
                continue
            beside = any(abs(c.y - whole.y1) < 0.7 * c.size and -30 < c.x0 - whole.x1 < 30 or abs(c.y - whole.y1) < 0.9 * c.size and 0 <= whole.x0 - c.x1 < 60 for c in chars)
            if len(g) == 1 and (abs(g[0].w - g[0].h) > 4 or not beside or g[0].w > 24):
                continue
            y = whole.y1 - 0.2 * whole.h
            y = next((c.y for c in chars if abs(c.y - whole.y1) < 0.75 * c.size and min(abs(c.x0 - whole.x1), abs(whole.x0 - c.x1)) < 60), y)
            out.append(self._mark(page, "letters", whole, y, count=len(g)) if len(g) > 1 else self._mark(page, "tick", whole, y))
            self._used += [d for d in page.drawings if whole.holds((d.x0 + d.x1) / 2, (d.y0 + d.y1) / 2, 1)]
        ids = {id(r) for r in used if any(ord(c.c) - FIELD < len(self.fields) and c.x0 - 2 <= r.x0 and r.x1 <= c.x1 + 2 and abs(c.y - r.y1) < 40 for c in out)}
        return out, [r for r in rules if id(r) not in ids]

    def _lines_to_fill(self, page: Page, chars: list[Char], rules: list[Box]) -> tuple[list[Char], list[Box], set[int]]:
        """A line is a field if there is room above it and something says what goes there: words before it in the same line,
        or a few below it. Lines under words, above footnotes, below running heads, and of tables and fractions are none."""
        out: list[Char] = []
        taken: set[int] = set()
        kept: list[Box] = []
        flat: list[Box] = []
        small: list[Box] = []
        for r in sorted((r for r in rules if r.w > r.h), key=lambda r: (round(r.y0), r.x0)):
            if r.w > 9:
                flat.append(r)
            elif small and abs(small[-1].y0 - r.y0) < 1 and -1 < r.x0 - small[-1].x1 < 3:  # TeX draws \\_ as a short line: many are one
                small[-1] = small[-1].joined(r)
            else:
                small.append(r)
        flat += small
        running = [c for c in page.chars if id(c) in self.running[page.n]]
        body = max((c.x1 for c in chars), default=page.w) - min((c.x0 for c in chars), default=0)
        for r in sorted(flat, key=lambda r: (r.y0, r.x0)):
            twins = [o for o in flat if o is not r and abs(o.x0 - r.x0) < 3 and abs(o.x1 - r.x1) < 3]
            on = [c for c in chars if r.x0 - 1 < c.mid < r.x1 + 1 and -0.3 * c.size < r.y0 - c.y < 0.55 * c.size]
            over = sum(c.x1 - c.x0 for c in on) / r.w
            if r.w < 18 or any(abs(c.y - r.y0) < 22 for c in running) and r.w > 0.5 * page.w or len(twins) and any(
                c for c in chars if r.x0 < c.mid < r.x1 and min(abs(o.y0 - r.y0) for o in twins) > abs(c.y - 0.3 * c.size - r.y0) and 0 < (c.y - r.y0) * (1 if min(twins, key=lambda o: abs(o.y0 - r.y0)).y0 > r.y0 else -1)
            ):
                kept.append(r)
                continue
            if over > 0.55:  # underlined, unless it is a fraction
                if all(not pdfmath.is_math(c) for c in on) and not any(r.x0 - 2 < c.mid < r.x1 + 2 and 0.3 * c.size < c.y - 0.2 * c.size - r.y0 < 1.1 * c.size and len([k for k in chars if abs(k.y - c.y) < 1]) < 12 for c in chars) and any(c.c.isalpha() for c in on):
                    self.under |= {id(c) for c in on}
                    continue
                kept.append(r)
                continue
            beside = [c for c in chars if id(c) not in {id(o) for o in on} and -0.5 * c.size < r.y0 - c.y < 0.6 * c.size]
            before = [c for c in beside if -1 < r.x0 - c.x1 < 3.2 * c.size] or [c for c in on if over < 0.55]
            after = [c for c in beside if -1 < c.x0 - r.x1 < 3.2 * c.size]
            below = [c for c in chars if r.x0 - 6 < c.mid < r.x1 + 6 and 0.35 * c.size < c.y - r.y0 < 1.9 * c.size]
            first = min((c for c in chars if r.x0 - 6 < c.mid < r.x0 + 30 and 0 < c.y - r.y0 < 2.4 * c.size), key=lambda c: c.x0, default=None)
            note = first is not None and first.size < 0.8 * self.size and first.c in "0123456789*†‡∗"  # footnotes follow
            note = note or bool(below) and r.w < 0.55 * body and all(c.size < 0.95 * self.size for c in chars if c.y > r.y0 and abs(c.mid - r.x0) < body) and len(below) > 0.6 * r.w / (0.5 * self.size)
            row = [c for c in chars if below and abs(c.y - _mode((round(c.y, 1), 1) for c in below)) < 0.5] if below else []
            short = bool(row) and max(c.x1 for c in below) - min(c.x0 for c in below) < r.w + 12 and len(below) < 60
            alone = not [c for c in row if c not in below and (-14 < r.x0 - c.x1 < 0 or -14 < c.x0 - r.x1 < 0)]
            heading = bool(on) and r.w > 0.8 * body and not any(c.c in ":_" for c in on[-1:]) and max(c.size for c in on) > 1.15 * self.size
            if (before or after and not below) and not heading:
                y = (before or after)[0].y
                room = Box(max([r.x0, *(c.x1 for c in on)]), r.y0, r.x1, r.y1)
                if on:
                    self.under |= {id(c) for c in on}
                if room.w > 12:
                    out.append(self._mark(page, "blank", room, y))
            elif short and alone and not note and r.w < 0.75 * body and not any(pdfmath.is_math(c) for c in below):
                one = [c for c in below if abs(c.y - _mode((round(c.y, 1), 1) for c in below)) < 0.5]
                said = self._said(one).strip()
                taken |= {id(c) for c in one}
                out.append(self._mark(page, "sign", r, r.y0 + 0.2 * self.size, label=_tex(said)))
            elif r.w > 0.5 * body and not note and any(10 < abs(o.y0 - r.y0) < 42 for o in twins):  # lines to write on, one below the other
                out.append(self._mark(page, "blank", r, r.y0 - 1))
            else:
                kept.append(r)
        return out, [r for r in rules if r.w <= r.h] + kept, taken

    def _underscores(self, page: Page, chars: list[Char]) -> list[Char]:
        """Name: ________"""
        out: list[Char] = []
        run: list[Char] = []

        def end() -> None:
            if len(run) > 3:
                out.append(self._mark(page, "blank", Box(run[0].x0, run[0].y, run[-1].x1, run[0].y), run[0].y))
            else:
                out.extend(run)
            run.clear()

        for c in chars:
            if run and not (c.c == "_" and abs(c.y - run[-1].y) < 1 and c.x0 - run[-1].x1 < 3):
                end()
            (run if c.c == "_" else out).append(c)
        end()
        return out

    def _figures(self, page: Page, chars: list[Char], rules: list[Box], no: set[int]) -> list[Box]:
        paper = page.w * page.h
        pieces = [b for b in [*page.pictures, *page.drawings] if b.w * b.h < 0.9 * paper and id(b) not in no]
        if not pieces:
            return []
        groups: list[Box] = []
        for b in sorted([*pieces, *(r for r in rules if any(r.near(p, 3) for p in pieces))], key=lambda b: (b.y0, b.x0)):
            joined = b
            while near := [g for g in groups if g.near(joined, 9)]:
                for g in near:
                    joined = joined.joined(g)
                groups = [g for g in groups if not any(g is n for n in near)]
            groups.append(joined)
        out = []
        for g in groups:
            if g.w < 24 or g.h < 18:
                continue
            inside = [c for c in chars if g.holds(c.mid, c.y - 0.25 * c.size)]
            long = [r for r in self._rows(inside) if len(r) > 28]
            if long and sum(map(len, long)) > 0.5 * len(inside) and (len(long) > 2 or g.w > 0.6 * (page.w - 144)):  # a frame around text, or colour behind it
                continue
            # What is written beside the axes, and next to the nodes
            grown = g
            for _ in range(3):
                for r in self._rows([c for c in chars if grown.holds(c.mid, c.y - 0.25 * c.size, 13)]):
                    parts = [[]]
                    row = sorted((c for c in chars if abs(c.y - r[0].y) < 0.12 * c.size), key=lambda c: c.x0)
                    for c in row:
                        if parts[-1] and c.x0 - parts[-1][-1].x1 > 0.8 * c.size:
                            parts.append([])
                        parts[-1].append(c)
                    for part in parts:
                        box = Box(part[0].x0, min(c.top for c in part), part[-1].x1, max(c.bottom for c in part))
                        said = self._said(part)
                        if box.near(grown, 11) and len(part) < 34 and part[0].size < 1.05 * self.size and not CAPTION.match(said + " ") and box.w < 0.75 * max(g.w, 60) and (box.x0 > g.x0 - 45 and box.x1 < g.x1 + 45):
                            grown = grown.joined(box)
            out.append(Box(max(0, grown.x0 - 2), max(0, grown.y0 - 2), min(page.w, grown.x1 + 2), min(page.h, grown.y1 + 2)))
        merged: list[Box] = []
        for b in out:
            for i, m in enumerate(merged):
                if m.near(b):
                    merged[i] = m.joined(b)
                    break
            else:
                merged.append(b)
        return merged

    def _tables(self, page: Page, chars: list[Char], rules: list[Box]) -> list[tuple[Box, list[Box]]]:
        flat = sorted((r for r in rules if r.w > r.h and r.w > 6), key=lambda r: r.y0)
        lines: list[Box] = []
        for r in flat:  # the pieces of one line
            for i, k in enumerate(lines):
                if abs(k.y0 - r.y0) < 1 and r.x0 - k.x1 < 14 and k.x0 - r.x1 < 14:
                    lines[i] = k.joined(r)
                    break
            else:
                lines.append(r)
        lines = [r for r in lines if r.w > 45]
        out = []
        used: set[int] = set()
        upright = [r for r in rules if r.h > r.w]
        for i, a in enumerate(lines):
            if i in used:
                continue
            net = self._net(a, lines[i + 1 :], upright)
            if net is not None:  # lines all around each cell: a table, whatever is in it
                used |= {j for j, k in enumerate(lines) if k.y0 < net.y1 + 2 and k.y0 > a.y0 - 2 and k.x0 > net.x0 - 4 and k.x1 < net.x1 + 4}
                if any(net.holds(c.mid, c.y - 0.2 * c.size) for c in chars):
                    out.append((net, [r for r in rules if net.near(r)]))
                continue
            group = [a]
            for j in range(i + 1, len(lines)):
                b = lines[j]
                last = group[-1]
                if abs(b.x0 - a.x0) < 4 and abs(b.x1 - a.x1) < 4 and b.y0 - last.y0 < 0.6 * page.h:
                    between = [c for c in chars if a.x0 - 3 < c.mid < a.x1 + 3 and last.y1 < c.y - 0.2 * c.size < b.y0]
                    if between and self._grid_like(between, 1 if len(group) > 1 else 2) or not between and b.y0 - last.y0 < 5:
                        group.append(b)
                        used.add(j)
                        continue
                    break
            box = Box(a.x0 - 2, a.y0 - 1, a.x1 + 2, group[-1].y1 + 1)
            inside = [c for c in chars if box.holds(c.mid, c.y - 0.2 * c.size)]
            if len(group) > 1 and len(self._rows(inside)) > 1 and self._grid_like(inside, 2):
                out.append((box, [r for r in rules if box.near(r)]))
        return out

    def _in_rows(self, chars: list[Char]) -> list[Box]:
        """Tables of a scan, whose lines nobody knows: at least three rows with wide gaps, one below the other"""
        out: list[Box] = []
        group: list[list[Char]] = []

        def end() -> None:
            its = [c for r in group for c in r]
            if sum(len(self._chunks(r, 1.6)) > 1 for r in group) >= 3:
                out.append(Box(min(c.x0 for c in its) - 2, min(c.top for c in its) - 1, max(c.x1 for c in its) + 2, max(c.bottom for c in its) + 1))
            group.clear()

        for r in self._rows(chars):
            parts = self._chunks(r, 1.6)
            listed = len(parts) == 2 and len(parts[0]) < 4  # the sign of a list
            if group and (r[0].y - group[-1][0].y > 2.6 * r[0].size or len(parts) < 2 and not (len(group) > 2 and r[0].y - group[-1][0].y < 1.6 * r[0].size and len(r) < 30 and not CAPTION.match(self._said(r) + " "))) or listed:
                end()
            if len(parts) > 1 and not listed or group:
                group.append(r)
        if group:
            end()
        return out

    @staticmethod
    def _net(a: Box, below: list[Box], upright: list[Box]) -> Box | None:
        """The table that has `a` for its upper edge, if lines are drawn around its cells: at least two rows of two"""
        ends = [a.y0]
        for b in below:
            if b.x0 < a.x0 - 4 or b.x1 > a.x1 + 4 or b.y0 - ends[-1] < 4:
                continue
            bars = {round(r.x0 / 3) for r in upright if a.x0 - 4 < r.x0 < a.x1 + 4 and r.y0 < ends[-1] + 3 and r.y1 > b.y0 - 3}
            if len(bars) < 2:
                break
            ends.append(b.y0)
        inner = {round(r.x0 / 3) for r in upright if a.x0 + 8 < r.x0 < a.x1 - 8 and a.y0 - 3 < r.y0 and r.y1 < ends[-1] + 3}
        return Box(a.x0 - 2, a.y0 - 1, a.x1 + 2, ends[-1] + 2) if len(ends) > 2 and inner else None

    def _grid_like(self, chars: list[Char], columns: int) -> bool:
        rows = self._rows(chars)
        return max(len(self._chunks(r)) for r in rows) >= columns and sum(len(self._chunks(r)) >= columns for r in rows) >= 0.4 * len(rows)

    @staticmethod
    def _chunks(row: list[Char], gap: float = 0.75) -> list[list[Char]]:
        out: list[list[Char]] = []
        for c in sorted(row, key=lambda c: c.x0):
            if out and c.x0 - max(k.x1 for k in out[-1][-3:]) <= gap * max(c.size, out[-1][-1].size):
                out[-1].append(c)
            else:
                out.append([c])
        return out

    # ── lines ──

    def _lines(self, page: Page, chars: list[Char], rules: list[Box]) -> list[Line]:
        if not chars:
            return []
        runs: list[list[Char]] = []
        for r in self._rows(chars):
            for part in self._chunks(r, 1.6):
                sizes = [part[0]]
                piece = [part[0]]
                for c in part[1:]:  # a change of size, too
                    if abs(c.size - sizes[-1].size) > 0.12 * c.size or c.hangs != piece[-1].hangs:
                        runs.append(piece)
                        piece = []
                    piece.append(c)
                    sizes.append(c)
                runs.append(piece)
        parent = list(range(len(runs)))

        def root(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def join(i: int, j: int) -> None:
            parent[root(i)] = root(j)

        info = [(min(c.x0 for c in r), max(c.x1 for c in r), r[0].y, r[0].size, min(c.top for c in r), max(c.bottom for c in r), r[0].hangs) for r in runs]
        order = sorted(range(len(runs)), key=lambda i: info[i][4])
        tallest = max(b - t for _, _, _, _, t, b, _ in info)
        for a, i in enumerate(order):
            x0, x1, y, s, top, bottom, ex = info[i]
            for j in order[a + 1 :]:
                X0, X1, Y, S, T, B, EX = info[j]
                if T > bottom + 0.8 * max(s, S) or T - top > tallest + 12:
                    break
                if not ex and not EX and abs(y - Y) < 0.14 * max(s, S):
                    join(i, j)
                    continue
                gap = max(X0 - x1, x0 - X1)
                if ex or EX:
                    big, other = (info[i], info[j]) if ex else (info[j], info[i])
                    if ex and EX:
                        if gap < 40 and min(bottom, B) - max(top, T) > 0.5 * min(bottom - top, B - T) or abs(x0 - X0) < 2 and T - bottom < 4:
                            join(i, j)
                    elif big[4] + 0.1 * other[3] < other[2] - 0.25 * other[3] < big[5] - 0.1 * other[3] and gap < 60:
                        join(i, j)
                    elif other[3] < 0.85 * big[3] and gap < 0.1 * big[3] and max(other[4] - big[5], big[4] - other[5]) < 0.6 * big[3]:
                        join(i, j)  # the limits of a sum
                    continue
                small, large = (info[i], info[j]) if s < S else (info[j], info[i])
                if small[3] < 0.87 * large[3] and gap < 0.45 * large[3] and small[4] < large[2] + 0.3 * large[3] and small[5] > large[2] - 0.9 * large[3] and small[1] - small[0] < 14 * large[3]:
                    join(i, j)
        inside: dict[int, list[Box]] = {}
        for r in (r for r in rules if r.w > r.h):
            over = [i for i in range(len(runs)) if info[i][0] < r.x1 and info[i][1] > r.x0 and -0.2 < r.y0 - info[i][2] < 1.25 * info[i][3] and self._math_near(runs[i])]
            under = [i for i in range(len(runs)) if info[i][0] < r.x1 + 1 and info[i][1] > r.x0 - 1 and 0.3 * info[i][3] < info[i][2] - r.y0 < 1.35 * info[i][3]]
            beside = [i for i in range(len(runs)) if abs(info[i][2] - 0.25 * info[i][3] - r.y0) < 0.12 * info[i][3] and max(info[i][0] - r.x1, r.x0 - info[i][1]) < 0.6 * info[i][3]]
            tight = lambda ids: [i for i in ids if info[i][0] > r.x0 - 3 and info[i][1] < r.x1 + 3]  # noqa: B023, E731
            if tight(over) and tight(under):
                ids = tight(over) + tight(under) + beside
            elif under and any(info[i][6] or "√" in [c.c for c in runs[i]] for i in range(len(runs)) if abs(info[i][1] - r.x0) < 3 and info[i][4] - 6 < r.y0 < info[i][5]):
                ids = under[:1]  # the line of a root
            elif under and r.w < 60 and self._math_near(runs[under[0]]):
                ids = under[:1]
            else:
                continue
            for i in ids[1:]:
                join(ids[0], i)
            inside.setdefault(ids[0], []).append(r)
        groups: dict[int, list[int]] = {}
        for i in range(len(runs)):
            groups.setdefault(root(i), []).append(i)
        bars: dict[int, list[Box]] = {}
        for i, rs in inside.items():
            bars.setdefault(root(i), []).extend(rs)
        out = []
        where = {id(c): n for n, c in enumerate(chars)}
        for key, ids in groups.items():
            its = sorted((c for i in ids for c in runs[i]), key=lambda c: where[id(c)])
            size = _mode((round(c.size, 1), c.x1 - c.x0) for c in its if not c.font.extension) or its[0].size
            y = _mode((round(c.y, 1), c.x1 - c.x0) for c in its if c.size > 0.85 * size and not c.font.extension) or its[0].y
            line = Line(page.n, 0, its, bars.get(key, []), y, size)
            line.x0, line.x1 = min(c.x0 for c in its), max(c.x1 for c in its)
            line.top, line.bottom = min(c.top for c in its), max(c.bottom for c in its)
            line.text = self._said([c for c in its if abs(c.y - y) < 0.2 * size])
            for w in re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", line.text):
                self.words[w.lower()] += 1
            out.append(line)
        return sorted(out, key=lambda i: i.y)

    @staticmethod
    def _math_near(run: list[Char]) -> bool:
        return any(pdfmath.is_math(c) or c.font.extension for c in run) or len(run) < 14

    # ───────────────────────────── from a line to its words ─────────────────────────────

    def tokens(self, line: Line, chars: list[Char] | None = None, plain: bool = False) -> list[Token]:
        """`plain`: without styles, as in a heading"""
        given = line.chars if chars is None else chars
        order = {id(c): n for n, c in enumerate(given)}
        its = sorted(given, key=lambda c: (c.x0, order[id(c)]))
        size = line.size
        base = [c for c in its if abs(c.y - line.y) < 0.14 * size and c.size > 0.8 * size and not c.font.extension]
        on = {id(c) for c in base}
        kind = self._kinds(its, on, size)
        links = self.pdf.pages[line.page].links
        out: list[Token] = []
        n = 0
        last: Char | None = None
        while n < len(its):
            c = its[n]
            if last and (c.x0 - last.x1 > 0.17 * size or c.space and c.x0 - last.x1 > 0.04 * size) and out and out[-1].what != "space":
                out.append(Token("space"))
            if kind[n] == "math":
                m = n
                while m < len(its) and kind[m] == "math":
                    m += 1
                part = its[n:m]
                out.append(self._math(line, sorted(part, key=lambda c: order[id(c)]), False))
                last = max(part, key=lambda c: c.x1)
                n = m
                continue
            if kind[n] in ("up", "down"):
                m = n
                while m < len(its) and kind[m] == kind[n]:
                    m += 1
                said = self._said(its[n:m]).strip().replace("∗", "*")
                link = self._link(links, c)
                if kind[n] == "up" and all(self._is_mark(s) for s in re.split(r"[,\s]+", said) if s) and (link and link.name.startswith("Hfootnote") or any((line.page, s) in self.notes for s in re.split(r"[,\s]+", said))):
                    if out and out[-1].what == "space":
                        out.pop()
                    out += [Token("note", s) for s in re.split(r"[,\s]+", said) if s]
                else:
                    out.append(Token("text", said, (kind[n],)))
                last = its[m - 1]
                n = m
                continue
            if 0 <= ord(c.c) - FIELD < len(self.fields):
                out.append(Token("field", "", (), ord(c.c) - FIELD))
                last = c
                n += 1
                continue
            link = self._link(links, c)
            style = [] if plain else self._style(c)
            if id(c) in self.under and not plain:
                style.append("under")
            if link and link.uri:
                style.append("url:" + link.uri)
            elif link and link.name:
                style.append("to:" + link.name)
            key = tuple(style)
            if out and out[-1].what == "text" and out[-1].style == key:
                out[-1].text += c.c
            else:
                out.append(Token("text", c.c, key))
            if c.c == "\ufffd":
                self.strange.add(c.font.name)
            last = c
            n += 1
        while out and out[-1].what == "space":
            out.pop()
        return out

    @staticmethod
    def _is_mark(s: str) -> bool:
        return bool(re.fullmatch(r"\d{1,3}|[a-z]|[*∗†‡§¶]{1,3}", s))

    @staticmethod
    def _link(links: list[Link], c: Char) -> Link | None:
        return next((k for k in links if k.box.holds(c.mid, c.y - 0.2 * c.size, 0.5)), None)

    @staticmethod
    def _style(c: Char) -> list[str]:
        f = c.font
        return [name for name, on in (("bold", f.bold), ("italic", f.italic), ("mono", f.mono), ("caps", f.caps)) if on]

    def _kinds(self, its: list[Char], on: set[int], size: float) -> list[str]:
        """What each sign is: text, math, or a text's up or down"""
        kind = []
        for c in its:
            if c.c in "∗†‡" and id(c) not in on and c.y < its[0].y + size and c.size < 0.87 * size:
                kind.append("small")  # a mark that leads to a note
            elif c.font.extension or pdfmath.is_math(c):
                kind.append("math")
            elif id(c) in on:
                kind.append("")
            else:
                kind.append("small")
        for n, c in enumerate(its):  # letters that stand alone in italics are names of quantities, where a document has no fonts for formulas
            if kind[n] == "" and c.font.italic and c.c.isalpha() and c.c not in "aAIyoeàéEOY":
                a, b = its[n - 1] if n else None, its[n + 1] if n + 1 < len(its) else None
                apart = lambda o, gap: o is None or gap > 0.17 * size or not o.c.isalpha()  # noqa: B023, E731
                if apart(a, c.x0 - a.x1 if a else 9) and apart(b, b.x0 - c.x1 if b else 9) and not (a and a.font.italic and a.c.isalpha()) and not (b and b.font.italic and b.c.isalpha()):
                    kind[n] = "math"
        for n, c in enumerate(its):  # what is raised or lowered goes with what it stands at
            if kind[n] == "small":
                k = n - 1
                while k >= 0 and kind[k] == "small":
                    k -= 1
                before = kind[k] if k >= 0 else ""
                line = its[k].y if k >= 0 else 0
                if before == "math" and k >= 0:
                    kind[n] = "math"
                elif k >= 0 and its[k].c.isdigit() and c.c in "0123456789−-–" and before == "" and self._power(its, n):
                    kind[k] = kind[n] = "math"
                else:
                    kind[n] = "up" if c.y < (line or c.y + 1) else "down"
        n = 0
        while n < len(its):
            if kind[n] != "math":
                n += 1
                continue
            a = b = n
            while b + 1 < len(its) and kind[b + 1] == "math":
                b += 1
            grown = True
            while grown:
                grown = False
                b2 = self._go_on(its, kind, b, size, 1)
                if b2 != b:
                    b, grown = b2, True
                a2 = self._go_on(its, kind, a, size, -1)
                if a2 != a:
                    a, grown = a2, True
            said = [its[i].c for i in range(a, b + 1)]
            while b > a and kind[b] != "math" and (its[b].c in ",.;:!?" or its[b].c in ")]" and said.count(")") + said.count("]") > said.count("(") + said.count("[")):
                said.pop()
                b -= 1
            while a < b and kind[a] != "math" and (its[a].c in ",.;:" or its[a].c in "([" and said.count("(") + said.count("[") > said.count(")") + said.count("]")):
                said.pop(0)
                a += 1
            for i in range(a, b + 1):
                kind[i] = "math"
            n = b + 1
        return kind

    @staticmethod
    def _power(its: list[Char], n: int) -> bool:
        k = n
        while k < len(its) and its[k].size < 0.87 * its[n - 1].size:
            k += 1
        return k - n > 1 or n > 1 and its[n - 1].c == "0" and its[n - 2].c == "1"

    @staticmethod
    def _go_on(its: list[Char], kind: list[str], at: int, size: float, way: int) -> int:
        """Whether a formula goes on with signs that text has as well: digits, =, brackets, sin"""
        i = at + way
        if not 0 <= i < len(its):
            return at
        c, o = its[i], its[at]
        if kind[i] == "math":
            gap = (c.x0 - o.x1) * way if way > 0 else o.x0 - c.x1
            return i if gap < 0.55 * size and o.c not in ".;" and (o.c not in ",:" or gap < 0.25 * size) else at
        gap = c.x0 - o.x1 if way > 0 else o.x0 - c.x1
        sign = "=+<>/|"
        near = gap < 0.12 * size
        if c.c in sign and gap < 0.6 * size and kind[i] == "":
            return i
        if kind[i] in ("up", "down", "small") and near and way > 0 and (o.c in ")]" or kind[at] == "math" or o.c.isdigit()):
            return i
        if kind[i] != "":
            return at
        if c.c in "()[]!" and near or c.c in "," and near and way > 0 and i + 1 < len(its) and (its[i + 1].x0 - c.x1 < 0.24 * size):
            return i
        if c.c.isdigit() and (near or gap < 0.45 * size and o.c in "=+<>/|−≤≥≈×·±∼≠→∈([,-"):
            return i
        if c.c == "." and near and o.c.isdigit() and 0 <= i + way < len(its) and its[i + way].c.isdigit():
            return i
        if c.c.isalpha() and not c.font.italic and gap < 0.42 * size:  # a function's name
            k = i
            while 0 <= k + way < len(its) and its[k + way].c.isalpha() and kind[k + way] == "" and abs(its[k + way].x0 - its[k].x1 if way > 0 else its[k].x0 - its[k + way].x1) < 0.1 * size:
                k += way
            word = "".join(x.c for x in its[min(i, k) : max(i, k) + 1])
            if word in pdfmath.WORDS and (way > 0 or word not in ("arg", "max", "min") or gap < 0.25 * size):
                return k
        return at

    def _math(self, line: Line, chars: list[Char], display: bool, rules: list[Box] | None = None) -> Token:
        box = Box(min(c.x0 for c in chars), min(c.top for c in chars), max(c.x1 for c in chars), max(c.bottom for c in chars))
        rules = [r for r in line.rules if r.x0 > box.x0 - 3 and r.x1 < box.x1 + 3] if rules is None else rules
        for r in rules:
            box = box.joined(r)
        made = pdfmath.formula(chars, rules, display)
        self.formulas.append(Taken(made.tex, line.page, box, chars, display, made.doubts))
        return Token("math", made.tex, (), len(self.formulas) - 1)

    # ───────────────────────────── from lines to blocks ─────────────────────────────

    def read(self) -> Found:
        flow = self.flow()
        flow = self._without_contents(flow)
        flow = self._take_notes(flow)
        self._headings(flow)
        self._places(flow)
        meta, flow = self._front(flow)
        blocks = self._blocks(flow)
        blocks = self._abstract(meta, blocks)
        language = self._language()
        if language != "en":
            meta["lang"] = el("MetaString", language)
        lefts = [i.left for i in flow if isinstance(i, Line)]
        rights = [i.right for i in flow if isinstance(i, Line)]
        page = self.pdf.pages[len(self.pdf.pages) // 2]
        left, right = (min(lefts), max(rights)) if lefts else (72, page.w - 72)
        tops = [i.top for i in flow] or [72]
        ends = [i.bottom for i in flow] or [page.h - 72]
        heads = [b for b in blocks if b["t"] == "Header"]
        numbered = sum("unnumbered" not in b["c"][1][1] for b in heads) * 2 > len(heads)
        return Found(
            {"pandoc-api-version": [1, 23, 1], "meta": meta, "blocks": blocks}, self.formulas, self.pictures, self.size, self.two, self.chapters,
            self.contents, (page.w, page.h), (left, page.w - right, min(min(tops), 100), min(page.h - max(ends), 100)), language, self.strange, numbered, bool(self.keys),
        )  # fmt: skip

    def _language(self) -> str:
        score = {k: sum(self.words[w] for w in v.split()) for k, v in STOP.items()}
        best = max(score, key=lambda k: score[k])
        return best if score[best] > max(3, 1.25 * score["en"]) else "en"

    def _without_contents(self, flow: list) -> list:
        """A list of contents is made again, and not copied. So are those of figures and tables."""
        out = []
        lists = []
        n = 0
        while n < len(flow):
            i = flow[n]
            if isinstance(i, Line) and i.text.strip().lower() in CONTENTS:
                m = n + 1
                while m < len(flow) and isinstance(flow[m], Line) and re.search(r"(?:\.\s*){3,}\s*\w+\s*$|\S\s+(?:\d{1,3}|[ivxl]+)\s*$|^\s*(?:\d[\d.]*|[A-Z])\s+\S.{0,90}$", flow[m].text):
                    m += 1
                if m - n > 2:
                    self.contents = True
                    n = m
                    continue
            if isinstance(i, Line) and (made := LISTS.get(i.text.strip().lower())):
                m = n + 1
                while m < len(flow) and isinstance(flow[m], Line) and re.search(r"(?:\.\s*){3,}\s*\w+\s*$|^\s*\d[\d.]*\s+\S.*\s\d{1,3}\s*$", flow[m].text):
                    m += 1
                if m - n > 1:
                    lists.append(made)
                    n = m
                    continue
            out.append(i)
            n += 1
        if lists:
            self.lists = lists
        return [i for i in out if not (isinstance(i, Line) and re.search(r"(?:\.\s*){6,}\s*(?:\d{1,3}|[ivxl]+)\s*$", i.text))]

    def _take_notes(self, flow: list) -> list:
        """Footnotes: smaller, at the end of a column, and each with its mark"""
        out = []
        for page in self.pdf.pages:
            its = [i for i in flow if i.page == page.n]
            for column in sorted({i.column for i in its}):
                part = [i for i in its if i.column == column]
                k = len(part)
                while k and isinstance(part[k - 1], Line) and part[k - 1].size < 0.94 * self.size and part[k - 1].size > 0.6 * self.size:
                    k -= 1
                small = part[k:]
                starts = [n for n, i in enumerate(small) if self._mark_of(i)]
                if starts and part[:k]:
                    small = small[starts[0] :]
                    mark = ""
                    for i in small:
                        found = self._mark_of(i)
                        if found:
                            mark = found[0]
                            self.notes[page.n, mark] = []
                            marks = {id(c) for c in found[1]}
                            i.chars = [c for c in i.chars if id(c) not in marks]
                        if i.chars:
                            self._add(self.notes[page.n, mark], self.tokens(i))
                    gone = set(map(id, small))
                    its = [i for i in its if id(i) not in gone]
            out += its
        return out

    def _mark_of(self, i: Line) -> tuple[str, list[Char]] | None:
        its = sorted(i.chars, key=lambda c: c.x0)
        first = [c for c in its[:3] if c.size < 0.87 * i.size and c.y < i.y - 0.1 * i.size]
        if first and first[0] is its[0]:
            said = "".join(c.c for c in first).strip().replace("∗", "*")
            return (said, first) if self._is_mark(said) else None
        return ("*" if its[0].c == "∗" else its[0].c, its[:1]) if its[0].c in "*∗†‡" else None

    # ── headings ──

    def _headings(self, flow: list) -> None:
        self.level: dict[int, int] = {}
        self.chapters = False
        toc = [(level, _norm(re.sub(NUMBER, "", title)), _norm(title)) for level, title in self.pdf.toc]
        lines = [i for i in flow if isinstance(i, Line)]
        if toc:
            least = min(level for level, *_ in toc)
            at = 0
            for level, bare, whole in toc:
                for n in range(at, len(lines)):
                    said = _norm(lines[n].text)
                    short = _norm(re.sub(NUMBER, "", lines[n].text))
                    if not said or not self._stands_out(lines[n]):
                        continue
                    k = 1
                    while len(short) < len(bare) and n + k < len(lines) and k < 4 and abs(lines[n + k].size - lines[n].size) < 0.5 and bare.startswith(short):
                        short += _norm(lines[n + k].text)
                        said += _norm(lines[n + k].text)
                        k += 1
                    if bare and (short == bare or said == whole or said == bare):
                        for j in range(k):
                            self.level[id(lines[n + j])] = level - least + 1
                        at = n + k
                        break
        # Below the title stand those who wrote it: larger than the text, in the middle, and no headings.
        front: set[int] = set()
        first = [i for i in lines if i.page == 0][:20]
        if first and not toc:
            largest = max(first, key=lambda i: i.size)
            for i in first[first.index(largest) + 1 :]:
                if abs((i.x0 - i.left) - (i.right - i.x1)) > 0.08 * (i.right - i.left) + 8 or NUMBER.match(i.text) or i.chars[0].font.bold and not largest.chars[0].font.bold:
                    break
                front.add(id(i))
        styles: dict[tuple, list[Line]] = {}
        for n, i in enumerate(lines):
            if id(i) in self.level or id(i) in front or not self._stands_out(i) or len(i.text) > 140 or not re.search(r"[^\W\d_]{2}|\d", i.text):
                continue
            if CAPTION.match(i.text) or i.text.rstrip().endswith((",", ";")) or len(i.text.strip()) < 3:
                continue
            before, after = lines[n - 1] if n else None, lines[n + 1] if n + 1 < len(lines) else None
            gap = i.top - before.bottom if before and before.page == i.page and before.column == i.column else 99
            body = after and abs(after.size - self.size) < 0.6
            if gap < 0.45 * i.size and not (before and id(before) in self.level) and not NUMBER.match(i.text) or not after or not body and not self._stands_out(after):
                continue
            styles.setdefault((round(i.size), i.chars[0].font.bold, NUMBER.match(i.text) is not None and NUMBER.match(i.text)[2].count(".")), []).append(i)
        known = {round(i.size * 2) / 2: self.level[id(i)] for i in lines if id(i) in self.level}
        if not toc:
            ranks = sorted(styles, key=lambda k: (-k[0], k[2] if k[2] is not False else -1, not k[1]))
            sizes: list = []
            for key in ranks:
                level = key[2] + 1 if key[2] is not False else None
                if level is None:
                    near = [lv for (s, _b, _n), lv in sizes if s == key[0]]
                    level = near[0] if near else min(5, max([lv for _, lv in sizes], default=0) + 1)
                sizes.append((key, level))
                for i in styles[key]:
                    self.level[id(i)] = level
        else:  # those that have no bookmark, such as a list of references
            for key, some in styles.items():
                for i in some:
                    level = known.get(round(i.size * 2) / 2)
                    if level and (key[0] > 1.05 * self.size or key[1]):
                        self.level[id(i)] = level
        for a, b in zip(lines, lines[1:]):  # noqa: B905 - Python 3.8
            if id(a) not in self.level and self.level.get(id(b)) == 1 and a.page == b.page and re.fullmatch(r"\s*(chapter|kapitel|chapitre|capítulo|capitolo|appendix|anhang)\s+\w{1,4}\s*", a.text, re.I):
                self.level[id(a)] = 1  # the number above the name: bookmarks only have the name
        top = [i for i in lines if self.level.get(id(i)) == 1]
        self.chapters = sum(bool(re.match(r"\s*(chapter|kapitel|chapitre|capítulo|capitolo)\b", i.text, re.I)) for i in lines if i.size > 1.3 * self.size) > 0 and len(top) > 1

    def _stands_out(self, i: Line) -> bool:
        letters = [c for c in i.chars if c.c.isalpha()]
        if sum(not pdfmath.is_math(c) for c in letters) < 3 or self._is_display(i):
            return False
        loud = sum(c.font.bold or c.font.caps for c in letters) > 0.8 * len(letters)
        slanted = sum(c.font.italic for c in letters) > 0.95 * len(letters) and bool(NUMBER.match(i.text))
        return i.size > 1.07 * self.size or (loud or slanted) and i.size > 0.9 * self.size

    def _places(self, flow: list) -> None:
        """What the names of places in the PDF are the names of"""
        for name, (page, _x, y) in self.pdf.names.items():
            m = re.match(r"(equation|figure|table|section|subsection|subsubsection|chapter|appendix|cite|theorem|lemma)\.(.+)$", name)
            if not m:
                continue
            kind, rest = m.groups()
            if kind == "cite":
                self.labels[name] = rest
            elif kind in ("section", "subsection", "subsubsection", "chapter", "appendix"):
                heads = [i for i in flow if isinstance(i, Line) and i.page == page and id(i) in self.level]
                near = min(heads, key=lambda i: abs(i.top - y), default=None)
                if near and abs(near.y - y) < 40:
                    self.labels[name] = f"sec:{rest}"
                    self.level_name = {**getattr(self, "level_name", {}), id(near): f"sec:{rest}"}
            elif kind == "equation":
                self.labels[name] = "eq:" + rest

    # ── the title and who wrote it ──

    def _front(self, flow: list) -> tuple[dict, list]:
        meta: dict = {}
        first = [i for i in flow[:40] if isinstance(i, Line) and i.page == 0]
        about = _norm(self.pdf.about.get("title", ""))
        if not first:
            return meta, flow
        largest = max(i.size for i in first)
        title = [i for i in first if i.size > 0.97 * largest]
        if about and len(about) > 5:
            for n in range(len(first)):
                said, k = "", n
                while k < len(first) and about.startswith(said + _norm(first[k].text)) and said != about:
                    said += _norm(first[k].text)
                    k += 1
                if said == about and first[n].size >= self.size:
                    title = first[n:k]
                    break
        start = flow.index(title[0])
        if title[0].size < 1.15 * self.size and _norm("".join(i.text for i in title)) != about or start > 6 or any(self.level.get(id(i)) and not self._is_title(i, about) and largest < 1.35 * self.size for i in title) or len(title) > 6:
            return meta, flow
        if NUMBER.match(title[0].text) and _norm(title[0].text) != about:
            return meta, flow
        run = [i for i in flow[start : start + 6] if any(i is t for t in title)]
        meta["title"] = el("MetaInlines", self._inlines(self._joined(run, plain=True)))
        end = start + len(run)
        people: list[Line] = []
        date: Line | None = None
        while end < len(flow) and isinstance(flow[end], Line) and flow[end].page == 0 and len(people) < 14:
            i = flow[end]
            said = i.text.strip()
            centred = abs((i.x0 - i.left) - (i.right - i.x1)) < 0.08 * (i.right - i.left) + 8 and i.w < 0.93 * (i.right - i.left)
            if said.lower().strip(".: ") in ABSTRACT or id(i) in self.level or not centred or re.match(r"(abstract|zusammenfassung)\b", said, re.I):
                break
            if re.fullmatch(r"(?:\w+,? )?(?:\d{1,2}\.? )?[^\W\d_]{3,}\.?,? (?:\d{1,2}, ?)?\d{4}|\d{1,4}[./-]\d{1,2}[./-]\d{1,4}", said):
                date = i
            else:
                people.append(i)
            end += 1
        if people:
            rows = [self._chunks(i.chars, 1.9) for i in people]
            several = max(map(len, rows))
            if several > 1 and sum(len(r) == several for r in rows) >= 0.6 * len(rows):
                authors = []
                for k in range(several):
                    cell: list = []
                    for i, r in zip(people, rows):  # noqa: B905 - Python 3.8
                        if k < len(r) and len(r) == several:
                            cell += ([el("LineBreak")] if cell else []) + self._inlines(self.tokens(i, r[k], plain=True))
                    authors.append(el("MetaInlines", cell))
                meta["author"] = el("MetaList", authors)
            else:
                cell = []
                for i in people:
                    cell += ([el("LineBreak")] if cell else []) + self._inlines(self.tokens(i, plain=True))
                meta["author"] = el("MetaList", [el("MetaInlines", cell)])
        meta["date"] = el("MetaInlines", self._inlines(self.tokens(date, plain=True)) if date else [])
        return meta, flow[:start] + flow[end:]

    @staticmethod
    def _is_title(i: Line, about: str) -> bool:
        return bool(about) and _norm(i.text) in about

    def _abstract(self, meta: dict, blocks: list[dict]) -> list[dict]:
        for n, b in enumerate(blocks[:8]):
            if b["t"] in ("Header", "Para", "Div"):
                said = plain_text(b).strip().lower()
                if said.strip(".:— ") in ABSTRACT:
                    m = n + 1
                    while m < len(blocks) and blocks[m]["t"] in ("Para", "BlockQuote") and (m == n + 1 or blocks[m]["t"] == "BlockQuote"):
                        m += 1
                    if m > n + 1 and m < len(blocks):
                        inside = [x for k in blocks[n + 1 : m] for x in (k["c"] if k["t"] == "BlockQuote" else [k])]
                        meta["abstract"] = el("MetaBlocks", inside)
                        return blocks[:n] + blocks[m:]
        return blocks

    # ── paragraphs and the rest ──

    def _blocks(self, flow: list) -> list[dict]:
        out: list[dict] = []
        n = 0
        while n < len(flow):
            i = flow[n]
            if isinstance(i, Block):
                n = self._float(flow, n, out)
                continue
            if id(i) in self.level:
                n = self._heading(flow, n, out)
                continue
            if m := CAPTION.match(i.text):
                near = next((flow[k] for k in range(n + 1, min(n + 6, len(flow))) if isinstance(flow[k], Block)), None)
                if near and near.page == i.page and near.column == i.column and 0 <= near.top - i.bottom < 60 and m[1]:
                    k = flow.index(near)
                    if all(isinstance(x, Line) and x.size < 1.03 * self.size for x in flow[n:k]):
                        self._make_float(near, flow[n:k], out)
                        n = k + 1
                        continue
            if self._is_display(i):
                n = self._display(flow, n, out)
                continue
            if self._is_code(i):
                n = self._code(flow, n, out)
                continue
            if self._marker(i):
                n = self._list(flow, n, out)
                continue
            n = self._paragraph(flow, n, out)
        return out

    def _heading(self, flow: list, n: int, out: list[dict]) -> int:
        level = self.level[id(flow[n])]
        run = [flow[n]]
        m = n + 1
        while m < len(flow) and isinstance(flow[m], Line) and self.level.get(id(flow[m])) == level and flow[m].page == run[-1].page and abs(flow[m].size - run[-1].size) < 0.5:
            i = flow[m]
            if i.top - run[-1].bottom > 0.9 * i.size or NUMBER.match(i.text):
                break
            run.append(i)
            m += 1
        text = " ".join(i.text for i in run)
        word = re.fullmatch(r"\s*(chapter|kapitel|chapitre|capítulo|appendix|anhang)\s+(\w{1,4})\s*", run[0].text, re.I)
        tokens = self._joined(run[1:] if word and len(run) > 1 else run, plain=True)
        if word and len(run) == 1 and m < len(flow) and isinstance(flow[m], Line) and flow[m].size > 1.2 * self.size:
            tokens, m = self._joined([flow[m]], plain=True), m + 1
        number = NUMBER.match(text)
        name = getattr(self, "level_name", {}).get(id(run[0]), "")
        if number and not word:
            self._drop(tokens, len(re.sub(r"\s", "", number[0])))
        if plain_text(self._inlines(tokens)).strip().lower() in REFERENCES:
            return self._bibliography(flow, m, out, tokens, level)
        out.append(el("Header", [level, [name, [] if number or word else ["unnumbered"], []], self._inlines(tokens)]))
        return m

    @staticmethod
    def _drop(tokens: list[Token], many: int) -> None:
        """The first so many signs"""
        while tokens and (many > 0 or tokens[0].what == "space"):
            t = tokens[0]
            if t.what == "text" and len(t.text) > many:
                t.text = t.text[many:]
                many = 0
                break
            many -= len(t.text) if t.what != "space" else 0
            tokens.pop(0)
        while tokens and tokens[0].what == "space":
            tokens.pop(0)

    def _joined(self, lines: list[Line], plain: bool = False) -> list[Token]:
        out: list[Token] = []
        for i in lines:
            self._add(out, self.tokens(i, plain=plain))
        return out

    def _add(self, out: list[Token], more: list[Token]) -> None:
        """One line after another: a word that was divided becomes whole again."""
        if not out or not more:
            out += more
            return
        a, b = out[-1], more[0]
        if a.what == b.what == "text":
            if a.text.endswith("\u00ad"):
                a.text = a.text[:-1]
            elif re.search(r"[^\W\d_]-$", a.text) and b.text[:1].isalpha():
                head, tail = re.search(r"(?<![^\W\d_])[^\W\d_]+(?=-$)", a.text)[0], re.match(r"[^\W\d_]+", b.text)[0]
                whole, dashed = (head + tail).lower(), f"{head}-{tail}".lower()
                if b.text[0].islower() and (self.words[whole] or not self.words[dashed]) and not (len(tail) < 3 and len(b.text) == len(tail) and len(more) == 1):
                    a.text = a.text[:-1]
            elif a.text.endswith(("—", "/")) or _wide(a.text[-1]) and _wide(b.text[0]):
                pass
            else:
                out.append(Token("space"))
            if a.style == b.style and out[-1] is a:
                a.text += b.text
                more = more[1:]
        elif a.what == "math" and b.what == "math" and re.search(r"(?:[-+=<>,]|\\(?:le|ge|in|to|cdot|times|approx|sim|pm|subset|cup|cap|neq|equiv))\s*$", a.text):
            fa, fb = self.formulas[a.n], self.formulas[b.n]
            a.text = f"{a.text.rstrip()} {b.text}"  # broken at a sign, and one formula
            fa.tex, fb.tex = a.text, ""
            fa.doubts += fb.doubts
            fa.chars = [*fa.chars, *fb.chars]
            more = more[1:]
        else:
            out.append(Token("space"))
        out += more

    # ── formulas on lines of their own ──

    def _is_display(self, i: Line) -> bool:
        if len(i.chars) < 2:
            return False
        its = sorted((c for c in i.chars if abs(c.y - i.y) < 0.2 * i.size), key=lambda c: c.x0)
        body, _ = self._numbered(i)
        maths = sum(pdfmath.is_math(c) or c.font.extension for c in body)
        if not maths:
            return False
        text = " ".join("".join(c.c for c in w if not pdfmath.is_math(c)) for w in self._chunks([c for c in its if c in body and not c.font.math], 0.17))
        words = [w for w in re.findall(r"[^\W\d_]{2,}", text) if w not in pdfmath.WORDS]
        middle = i.x0 > i.left + 1.2 * i.size
        return middle and len("".join(words)) < 0.35 * len(body) and (len(words) < 5 or len("".join(words)) < 0.2 * len(body)) and (maths > 0.18 * len(body) or bool(i.rules))

    def _numbered(self, i: Line) -> tuple[list[Char], str]:
        """The formula, and the number at its side"""
        row = sorted((c for c in i.chars if not c.font.extension), key=lambda c: c.x0)
        chunks = self._chunks(row, 1.4)
        if len(chunks) > 1:
            said = "".join(c.c for c in chunks[-1])
            if re.fullmatch(r"\((?:[A-Z]|\d+)?[.\d]*[a-z]?[′'*]?\)", said) and len(said) > 2 and not any(c.font.math for c in chunks[-1]):
                gone = set(map(id, chunks[-1]))
                return [c for c in i.chars if id(c) not in gone], said[1:-1]
        return i.chars, ""

    def _display(self, flow: list, n: int, out: list[dict]) -> int:
        rows = [flow[n]]
        m = n + 1
        while m < len(flow) and isinstance(flow[m], Line) and flow[m].page == rows[-1].page and flow[m].column == rows[-1].column and self._is_display(flow[m]) and flow[m].top - rows[-1].bottom < 1.3 * self.size:
            rows.append(flow[m])
            m += 1
        made = [(i, *self._numbered(i)) for i in rows]
        numbers = [k for _, _, k in made if k]
        if len(rows) == 1 or len(numbers) > 1 or not self._aligned(made):
            for i, chars, number in made:
                self._equation(i, self._math(i, chars, True, i.rules), number, out)
            return m
        parts, taken = [], []
        for i, chars, _ in made:
            t = self._math(i, chars, True, i.rules)
            taken.append(self.formulas.pop())
            parts.append(_with_mark(t.text))
        tex = "\\begin{aligned} " + " \\\\ ".join(parts) + " \\end{aligned}"
        box = taken[0].box
        for t in taken[1:]:
            box = box.joined(t.box)
        self.formulas.append(Taken(tex, rows[0].page, box, [c for t in taken for c in t.chars], True, [d for t in taken for d in t.doubts]))
        self._equation(rows[0], Token("math", tex, (), len(self.formulas) - 1), numbers[0] if numbers else "", out)
        return m

    @staticmethod
    def _aligned(made: list) -> bool:
        """Whether the rows are one formula: the first relations stand below each other, or a row begins with one"""
        firsts = []
        for i, chars, _ in made:
            row = sorted((c for c in chars if abs(c.y - i.y) < 0.2 * i.size), key=lambda c: c.x0)
            at = next((c for c in row if c.c in pdfmath.RELATIONS), None)
            if at is None:
                return row and row[0].c in "+-−×·" and bool(firsts)
            firsts.append(at.x0)
        return max(firsts) - min(firsts) < 3

    def _equation(self, line: Line, t: Token, number: str, out: list[dict]) -> None:
        name = f"eq:{number}" if number else ""
        x = el("Math", [el("DisplayMath"), t.text])
        x["n"] = t.n
        if name:
            x = el("Span", [[name, ["formula"], []], [x]])
        last = out[-1] if out else None
        if last and last["t"] == "Para" and not last.get("closed"):
            last["c"] += [el("Space"), x]
        else:
            out.append(el("Para", [x]))
        out[-1]["formula"] = True

    # ── code ──

    def _is_code(self, i: Line) -> bool:
        return len(i.chars) > 1 and sum(c.font.mono for c in i.chars) > 0.93 * len(i.chars) and (i.x0 - i.left > 0.8 * i.size or i.w < 0.85 * (i.right - i.left) or True)

    def _code(self, flow: list, n: int, out: list[dict]) -> int:
        rows = [flow[n]]
        m = n + 1
        while m < len(flow) and isinstance(flow[m], Line) and self._is_code(flow[m]) and flow[m].page - rows[-1].page < 2:
            rows.append(flow[m])
            m += 1
        if len(rows) == 1 and rows[0].w < 0.4 * (rows[0].right - rows[0].left) and not rows[0].text.strip().endswith((";", "{", "}", ")")):
            return self._paragraph(flow, n, out)
        wide = sorted(c.x1 - c.x0 for i in rows for c in i.chars)[sum(len(i.chars) for i in rows) // 2] or 5
        left = min(i.x0 for i in rows)
        text = []
        for a, i in enumerate(rows):
            if a and i.page == rows[a - 1].page and i.y - rows[a - 1].y > 1.9 * i.size:
                text.append("")
            s = ""
            for c in sorted(i.chars, key=lambda c: c.x0):
                sign = "_" * max(3, round((c.x1 - c.x0) / wide)) if ord(c.c) >= FIELD else {"’": "'", "‘": "`", "−": "-"}.get(c.c, c.c)
                s += " " * max(0, round((c.x0 - left) / wide) - len(s)) + sign
            text.append(s)
        out.append(el("CodeBlock", [["", [], []], "\n".join(text)]))
        return m

    # ── lists ──

    def _marker(self, i: Line) -> tuple[str, float, int] | None:
        """The sign or number that an item begins with, where its text begins, and how many signs that is"""
        its = sorted((c for c in i.chars if abs(c.y - i.y) < 0.3 * i.size), key=lambda c: c.x0)
        if len(its) < 3:
            return None
        first = self._chunks(its, 0.22)[0]
        said = "".join(c.c for c in first)
        after = its[len(first)] if len(first) < len(its) else None
        if after is None:
            return None
        gap = after.x0 - first[-1].x1
        if len(said) == 1 and said in BULLETS and gap > 0.2 * i.size:
            return "•", after.x0, 1
        if (m := ENUM.fullmatch(said)) and gap > 0.25 * i.size and (i.x0 - i.left > 0.4 * i.size or said[0] == "(" or m[1].isdigit()):
            return said, after.x0, len(said)
        return None

    def _list(self, flow: list, n: int, out: list[dict]) -> int:
        first = flow[n]
        mark, at, many = self._marker(first)
        enum = mark != "•"
        if enum and not (n + 1 < len(flow) and self._hangs(flow, n, at)):
            return self._paragraph(flow, n, out)
        items: list[list[dict]] = []
        m = n
        while m < len(flow):
            i = flow[m]
            if not isinstance(i, Line) or id(i) in self.level:
                break
            its = self._marker(i)
            shift = i.left - first.left
            same = its and (its[0] == "•") != enum and abs(i.x0 - shift - first.x0) < (0.9 if enum else 0.5) * i.size
            if same:
                blocks: list[dict] = []
                text_at = its[1] - shift
                body = [i]
                m += 1
                skip = its[2]
                while m < len(flow):
                    j = flow[m]
                    if not isinstance(j, Line) or id(j) in self.level or CAPTION.match(j.text):
                        break
                    inner = self._marker(j)
                    x = j.x0 - (j.left - first.left)
                    if x < text_at - 0.6 * j.size or inner and abs(x - first.x0) < 0.5 * j.size:
                        break
                    if inner and x > first.x0 + 0.7 * j.size and (inner[0] == "•" or self._hangs(flow, m, inner[1])):
                        self._item(body, skip, blocks)
                        body, skip = [], 0
                        m = self._list(flow, m, blocks)
                        continue
                    if self._is_display(j):
                        self._item(body, skip, blocks)
                        body, skip = [], 0
                        m = self._display(flow, m, blocks)
                        continue
                    if body and (j.top - body[-1].bottom > 0.75 * j.size and j.page == body[-1].page) and x > text_at + 0.8 * j.size:
                        self._item(body, skip, blocks)
                        body, skip = [], 0
                    body.append(j)
                    m += 1
                self._item(body, skip, blocks)
                items.append(blocks)
                continue
            break
        if not items:
            return self._paragraph(flow, n, out)
        for item in items:
            if item and item[0]["t"] == "Para" and len(item) == 1 and not item[0].get("formula"):
                item[0]["t"] = "Plain"
        if enum:
            v = ENUM.fullmatch(mark)[1]
            style = "Decimal" if v.isdigit() else "LowerRoman" if v in ("i", "ii", "iv") else "UpperRoman" if v in ("I", "II") else "LowerAlpha" if v.islower() else "UpperAlpha"
            begin = int(v) if v.isdigit() else 1
            sign = "TwoParens" if mark[0] == "(" else "OneParen" if mark.endswith(")") else "Period"
            out.append(el("OrderedList", [[begin, el(style), el(sign)], items]))
        else:
            out.append(el("BulletList", items))
        return m

    def _hangs(self, flow: list, n: int, at: float) -> bool:
        """The next line begins below the text of this one, or with the next number."""
        i = flow[n]
        j = flow[n + 1] if n + 1 < len(flow) else None
        if not isinstance(j, Line):
            return False
        inner = self._marker(j)
        shift = j.left - i.left
        if inner and inner[0] != "•" and abs(j.x0 - shift - i.x0) < 0.9 * i.size:
            return True
        if abs(j.x0 - shift - at) < 0.35 * i.size:
            return True
        return i.x0 > i.left + 0.4 * i.size and any(isinstance(k, Line) and (o := self._marker(k)) and o[0] != "•" and abs(k.x0 - i.x0) < 0.9 * i.size for k in flow[max(0, n - 4) : n + 5] if k is not i)

    def _item(self, body: list[Line], skip: int, blocks: list[dict]) -> None:
        if not body:
            return
        tokens = self._joined(body)
        self._drop(tokens, skip)
        if tokens:
            blocks.append(el("Para", self._inlines(tokens)))

    # ── paragraphs ──

    def _paragraph(self, flow: list, n: int, out: list[dict]) -> int:
        first = flow[n]
        run = [first]
        m = n + 1
        wide = first.right - first.left
        quoted = first.x0 > first.left + 1.1 * first.size and first.x1 < first.right - 0.8 * first.size
        while m < len(flow):
            i, last = flow[m], run[-1]
            if isinstance(i, Block):  # a figure between two halves of a sentence
                k = m
                while k < len(flow) and (isinstance(flow[k], Block) or CAPTION.match(flow[k].text) or flow[k].size < 0.95 * last.size and k > m):
                    k += 1
                if k < len(flow) and isinstance(flow[k], Line) and id(flow[k]) not in self.level and self._open(last) and not (last.text.rstrip().endswith((".", "!", "?", ":")) and not flow[k].text.lstrip()[:1].islower()) and abs(flow[k].size - last.size) < 0.6 and flow[k].x0 < flow[k].left + 0.5 * last.size and k - m < 8:
                    flow[m : k + 1] = [flow[k], *flow[m:k]]  # behind the paragraph
                    continue
                break
            if id(i) in self.level or abs(i.size - last.size) > 0.6 or self._is_display(i) or self._is_code(i) and not self._is_code(last) or CAPTION.match(i.text) and i.top - last.bottom > 0.3 * i.size:
                break
            indent = i.x0 - i.left
            if i.page == last.page and i.column == last.column:
                gap = i.y - last.y
                usual = self._leading(flow, n)
                if gap > 1.32 * usual or gap < 0:
                    break
                if len(run) > 1 and indent > 0.8 * i.size and run[-1].x0 - run[-1].left < 0.5 * i.size or len(run) == 1 and indent > 0.8 * i.size and first.x0 - first.left < 0.5 * i.size:
                    break
                if quoted and abs(i.x0 - first.x0) > 1.6 * i.size and i.x0 < first.x0 and i.x0 - i.left < 0.5 * i.size and len(run) > 1:
                    break
                if last.x1 < last.right - 0.12 * wide and last.text.rstrip().endswith((".", ":", "?", "!")) and not quoted:
                    break
                if last.x1 < last.right - 0.45 * wide and not quoted:
                    break
            elif not self._open(last) or indent > 0.5 * i.size and not quoted:
                break
            if (self._has_field(last) or self._has_field(i)) and not (last.x1 > last.right - 0.1 * wide and i.text.strip()[:1].islower()):
                break  # each line of a form for itself
            if (its := self._marker(i)) and (its[0] == "•" or indent > 0.4 * i.size and self._hangs(flow, m, its[1])):
                break
            run.append(i)
            m += 1
        tokens = self._joined(run)
        inlines = self._inlines(tokens)
        if not inlines:
            return m
        last = out[-1] if out else None
        centred = all(abs((i.x0 - i.left) - (i.right - i.x1)) < 6 and i.w < 0.8 * wide and i.x0 - i.left > 1.5 * i.size for i in run)
        if last and last["t"] == "Para" and last.get("formula") and not last.get("closed") and first.x0 < first.left + 0.6 * first.size and (plain_text(inlines)[:1].islower() or plain_text(inlines)[:1] in ",.;"):
            last["c"] += [el("Space"), *inlines]  # the sentence around a formula goes on
        elif centred and len(run) < 5:
            out.append(el("Div", [["", ["center"], []], [el("Para", inlines)]]))
        elif quoted and len(run) > 1 and all(i.x0 > i.left + 1.1 * i.size for i in run):
            out.append(el("BlockQuote", [el("Para", inlines)]))
        else:
            out.append(el("Para", inlines))
        # A paragraph that ends where a formula begins is open for it.
        nxt = flow[m] if m < len(flow) else None
        if not (isinstance(nxt, Line) and self._is_display(nxt)):
            out[-1]["closed"] = True
        return m

    @staticmethod
    def _has_field(i: Line) -> bool:
        return any(ord(c.c) >= FIELD for c in i.chars)

    def _leading(self, flow: list, n: int) -> float:
        i = flow[n]
        if not hasattr(self, "_gaps"):
            self._gaps: dict[float, float] = {}
        key = round(i.size)
        if key not in self._gaps:
            lines = [k for k in flow if isinstance(k, Line) and round(k.size) == key]
            gaps = [round(b.y - a.y, 1) for a, b in zip(lines, lines[1:]) if a.page == b.page and a.column == b.column and 0.9 * i.size < b.y - a.y < 2.6 * i.size]  # noqa: B905 - Python 3.8
            self._gaps[key] = _mode((g, 1) for g in gaps) if gaps else 1.2 * i.size
        return self._gaps[key]

    def _open(self, line: Line) -> bool:
        """Whether its sentence goes on in the next column or on the next page"""
        return line.x1 > line.right - 0.08 * (line.right - line.left) or not line.text.rstrip().endswith((".", "!", "?", ":", "”", "\"", ")"))

    # ── figures and tables ──

    def _float(self, flow: list, n: int, out: list[dict]) -> int:
        b = flow[n]
        m = n + 1
        caption: list[Line] = []
        if m < len(flow) and isinstance(flow[m], Line) and CAPTION.match(flow[m].text) and flow[m].page == b.page and flow[m].top - b.bottom < 60:
            caption = [flow[m]]
            m += 1
            while m < len(flow) and isinstance(flow[m], Line) and flow[m].page == b.page and flow[m].column == caption[0].column and abs(flow[m].size - caption[0].size) < 0.3 and id(flow[m]) not in self.level:
                i, last = flow[m], caption[-1]
                if i.y - last.y > 1.35 * i.size * 1.2 or last.x1 < last.right - 0.15 * (last.right - last.left) and last.text.rstrip().endswith(".") or i.x0 - i.left > 3 * i.size and len(caption) == 1 and i.x0 > caption[0].x0 + 30:
                    break
                caption.append(i)
                m += 1
        self._make_float(b, caption, out)
        return m

    def _make_float(self, b: Block, caption: list[Line], out: list[dict]) -> None:
        tokens = self._joined(caption)
        name = ""
        if caption:
            m = CAPTION.match(caption[0].text)
            self._drop(tokens, len(re.sub(r"\s", "", m[0])))
            kind = "tab" if b.what == "table" or m[1].lower().startswith("tab") else "fig"
            name = f"{kind}:{m[2]}" if m[2] else ""
            for place, (page, _x, y) in self.pdf.names.items():
                if page == b.page and re.match(r"(figure|table)\.", place) and min(b.top, caption[0].top) - 25 < y < max(b.bottom, caption[-1].bottom) + 5 and place.startswith("table" if kind == "tab" else "figure"):
                    self.labels[place] = name
        said = [el("Plain", self._inlines(tokens))] if tokens else []
        if b.what == "table" and (table := self._table(b, name, said)):
            out.append(table)
            return
        file = f"{self.folder}/{'table' if b.what == 'table' else 'figure'}-{len(self.pictures) + 1}.pdf"
        self.pictures.append((b.page, b.box, file))
        share = min(100, round(100 * b.box.w / max(1, b.right - b.left)))
        image = el("Image", [["", [], [["width", f"{share}%"]]], [], [file, ""]])
        out.append(el("Figure", [[name, [], []], [None, said], [el("Plain", [image])]]) if said else el("Div", [["", ["center"], []], [el("Para", [image])]]))

    def _netted(self, b: Block, name: str, caption: list[dict]) -> dict | None:
        """A table with lines around its cells: these say what belongs together, also where cells were merged"""
        def places(values) -> list[float]:
            out: list[float] = []
            for v in sorted(values):
                if not out or v - out[-1] > 4:
                    out.append(v)
            return out

        flat = [r for r in b.rules if r.w > r.h and r.w > 6]
        bars = [r for r in b.rules if r.h > r.w and r.h > 3]
        ys, xs = places(r.y0 for r in flat), places(r.x0 for r in bars)
        if len(ys) < 3 or len(xs) < 3 or len(xs) * len(ys) > 4000:
            return None
        rows, cols = len(ys) - 1, len(xs) - 1
        right = [[any(abs(r.x0 - xs[x + 1]) < 4 and r.y0 < (ys[y] + ys[y + 1]) / 2 < r.y1 for r in bars) for x in range(cols)] for y in range(rows)]
        under = [[any(abs(r.y0 - ys[y + 1]) < 4 and r.x0 < (xs[x] + xs[x + 1]) / 2 < r.x1 for r in flat) for x in range(cols)] for y in range(rows)]
        if sum(map(sum, right)) < 0.6 * rows * cols or sum(map(sum, under)) < 0.6 * rows * cols:
            return None
        none = ["", [], []]
        gone: set[tuple[int, int]] = set()
        made, bold, sides = [], [], [[] for _ in range(cols)]
        for y in range(rows):
            row = []
            strong = []
            for x in range(cols):
                if (y, x) in gone:
                    continue
                wide = high = 1
                while x + wide < cols and not right[y][x + wide - 1] and (y, x + wide) not in gone:
                    wide += 1
                while y + high < rows and not any(under[y + high - 1][x : x + wide]):
                    high += 1
                gone |= {(y + i, x + k) for i in range(high) for k in range(wide)}
                box = Box(xs[x], ys[y], xs[x + wide], ys[y + high])
                its = [c for c in b.chars if box.holds(c.mid, c.y - 0.2 * c.size)]
                lines = self._lines(self.pdf.pages[b.page], its, []) if its else []
                for i in lines:
                    i.left, i.right = box.x0, box.x1
                tokens = self._joined(sorted(lines, key=lambda i: i.y))
                if its:
                    strong.append(all(c.font.bold for c in its))
                    if wide == 1:
                        sides[x].append((min(c.x0 for c in its) - box.x0, box.x1 - max(c.x1 for c in its)))
                row.append([none, el("AlignDefault"), high, wide, [el("Plain", self._inlines(tokens))] if tokens else []])
            made.append([none, row])
            bold.append(bool(strong) and all(strong))
        heads = 1 if bold[0] and not all(bold) and all(c[2] == 1 for c in made[0][1]) else 0

        def side(its: list[tuple[float, float]]) -> str:
            left, right_ = max((a for a, _ in its), default=0), max((z for _, z in its), default=99)
            return "AlignLeft" if left < 12 or not its else "AlignRight" if right_ < 12 else "AlignCenter" if all(abs(a - z) < 6 for a, z in its) else "AlignLeft"

        whole = xs[-1] - xs[0]
        full = any(len(c[4]) and len(plain_text(c[4][0])) > 40 for _, r in made for c in r)  # text that has to be broken into lines
        widths = [el("ColWidth", round(0.97 * (xs[x + 1] - xs[x]) / max(whole, b.right - b.left), 3)) if full else el("ColWidthDefault") for x in range(cols)]
        return el("Table", [[name, [], []], [None, caption], [[el(side(sides[x])), widths[x]] for x in range(cols)], [none, made[:heads]], [[none, 0, [], made[heads:]]], [none, []]])

    def _table(self, b: Block, name: str, caption: list[dict]) -> dict | None:
        if made := self._netted(b, name, caption):
            return made
        rows = []
        page = self.pdf.pages[b.page]
        lines = self._lines(page, b.chars, [])
        flat = sorted({round(r.y0, 1) for r in b.rules if r.w > r.h})
        for i in lines:
            i.left, i.right = b.box.x0, b.box.x1
            rows.append((i, self._chunks(i.chars, 0.62)))
        if not rows:
            return None
        many = max(len(c) for _, c in rows)
        spans = sorted((min(c.x0 for c in k), max(c.x1 for c in k)) for _, cells in rows if len(cells) > max(1, 0.5 * many) for k in cells)
        upright = sorted({round(r.x0, 1) for r in b.rules if r.h > r.w and r.h > 5})
        cuts: list[float] = []
        end = spans[0][1]
        for a, z in spans[1:]:
            if a > end + 0.35 * self.size:
                cuts.append((a + end) / 2)
            end = max(end, z)
        if len(upright) > 2:
            cuts = [x for x in upright if b.box.x0 + 5 < x < b.box.x1 - 5]
        if not cuts:
            return None
        table: list[list[list[Token]]] = []
        heads = 0
        last: Line | None = None
        for i, _ in rows:
            cells: list[list[Char]] = [[] for _ in range(len(cuts) + 1)]
            for c in i.chars:
                cells[sum(c.mid > x for x in cuts)].append(c)
            tokens = [self.tokens(i, c) if c else [] for c in cells]
            ruled = last is not None and any(last.y < y < i.y for y in flat)
            grid = len(flat) > 0.8 * len(rows) + 1
            if last is not None and not ruled and (grid or not tokens[0] and i.y - last.y < 1.35 * i.size and sum(map(bool, tokens)) < len(tokens)):
                for a, t in zip(table[-1], tokens):  # noqa: B905 - a cell with several lines
                    self._add(a, t)
            else:
                if ruled and not heads and len(table) <= 3:
                    heads = len(table)
                table.append(tokens)
            last = i
        if grid := len(flat) > 0.8 * len(rows) + 1:
            heads = 1 if grid and all(any("bold" in t.style for t in c) for c in table[0] if c) else heads and 1
        sides = []
        for k in range(len(cuts) + 1):
            lo, hi = b.box.x0 if not k else cuts[k - 1], cuts[k] if k < len(cuts) else b.box.x1
            ends = [(min(c.x0 for c in s), max(c.x1 for c in s)) for i, _ in rows if (s := [c for c in i.chars if lo < c.mid < hi])]
            spread = lambda v: max(v) - min(v) if v else 0  # noqa: E731
            a, m, z = spread([x for x, _ in ends]), spread([(x + y) / 2 for x, y in ends]), spread([y for _, y in ends])
            sides.append("AlignLeft" if a <= min(m, z) + 0.5 else "AlignCenter" if m <= z + 0.5 else "AlignRight")
        none = ["", [], []]
        cell = lambda t: [none, el("AlignDefault"), 1, 1, [el("Plain", self._inlines(t))] if t else []]  # noqa: E731
        made = [[none, [cell(t) for t in r]] for r in table]
        return el("Table", [[name, [], []], [None, caption], [[el(s), el("ColWidthDefault")] for s in sides], [none, made[:heads]], [[none, 0, [], made[heads:]]], [none, []]])

    # ── the bibliography ──

    def _bibliography(self, flow: list, n: int, out: list[dict], title: list[Token], level: int) -> int:
        entries: list[list[Line]] = []
        marks: list[str] = []
        m = n
        while m < len(flow) and isinstance(flow[m], Line) and id(flow[m]) not in self.level:
            i = flow[m]
            mark = re.match(r"\[([^\]\s]{1,12})\]|(\d{1,3})\.\s", i.text)
            last = entries[-1][-1] if entries else None
            if mark and i.x0 - i.left < 2.2 * i.size:
                marks.append(mark[1] or mark[2])
                entries.append([i])
            elif not entries or not marks and (i.x0 - i.left < 0.5 * i.size and any(k.x0 - k.left > 0.8 * k.size for k in flow[m + 1 : m + 4] if isinstance(k, Line)) or last.page == i.page and last.column == i.column and i.y - last.y > 1.3 * self._leading(flow, m)):
                entries.append([i])
            else:
                entries[-1].append(i)
            m += 1
        numbered = len(marks) == len(entries) > 0
        if not entries:
            out.append(el("Header", [level, ["", ["unnumbered"], []], self._inlines(title)]))
            return m
        places = {k: v for k, v in self.pdf.names.items() if k.startswith("cite.")}
        items = []
        for k, lines in enumerate(entries):
            tokens = self._joined(lines)
            key = ""
            if numbered:
                self._drop(tokens, len(marks[k]) + (2 if lines[0].text.lstrip().startswith("[") else 1))
                close = [(abs(y - lines[0].top), name) for name, (page, x, y) in places.items() if page == lines[0].page and abs(x - lines[0].left) < 60]
                near = min(close, default=None)
                key = near[1][5:] if near and near[0] < 14 else f"ref{marks[k]}"
                key = re.sub(r"[^\w:.+-]", "", key) or f"ref{marks[k]}"
                self.keys[marks[k]] = key
            items.append((key, tokens))
        out.append({"t": "Bibliography", "title": title, "level": level, "items": items, "numbered": numbered, "marks": marks})
        return m

    # ───────────────────────────── from words to the tree ─────────────────────────────

    def _inlines(self, tokens: list[Token], in_note: bool = False) -> list[dict]:
        out: list[dict] = []
        n = 0
        while n < len(tokens):
            t = tokens[n]
            if t.what == "space":
                if out and out[-1]["t"] != "Space":
                    out.append(el("Space"))
            elif t.what == "math":
                x = el("Math", [el("InlineMath"), t.text])
                x["n"] = t.n
                out.append(x)
            elif t.what == "field":
                out.append(raw("latex", self._field(t.n, out)))
            elif t.what == "note":
                out.append({"t": "NoteAt", "mark": t.text})
            else:
                key = t.style
                part = [t]
                while n + 1 < len(tokens) and (tokens[n + 1].what == "text" and tokens[n + 1].style == key or tokens[n + 1].what == "space" and n + 2 < len(tokens) and tokens[n + 2].what == "text" and tokens[n + 2].style == key):
                    n += 1
                    part.append(tokens[n])
                out += self._styled(part, key)
            n += 1
        return out

    def _field(self, n: int, before: list[dict]) -> str:
        """Its source. What stands before it stays there: it says what is to be filled in."""
        env, v = self.fields[n]
        v = dict(v)
        if env in fields.FILLED:
            said = plain_text(before).strip()[-40:]
            v["name"] = v.get("name") or fields.name_of(said)
            v["name"] = re.sub(r"[^\w.-]+", "-", v["name"])
            for key in ("about", "preset"):
                v[key] = _tex(v.get(key) or "")
            v["choices"] = ",".join(map(_tex, fields.split(v.get("choices") or "")))
        return fields.make(env, v)

    @staticmethod
    def _styled(part: list[Token], style: tuple) -> list[dict]:
        said = "".join(" " if t.what == "space" else t.text for t in part)
        row: list[dict] = []
        for k, w in enumerate(said.split(" ")):
            row += ([el("Space")] if k else []) + ([el("Str", w)] if w else [])
        for s in style:
            if s == "mono":
                row = [el("Code", [["", [], []], said])]
        for s in style:
            name = {"bold": "Strong", "italic": "Emph", "caps": "SmallCaps", "up": "Superscript", "down": "Subscript", "under": "Underline"}.get(s)
            if name:
                row = [el(name, row)]
            elif s.startswith("url:"):
                row = [el("Link", [["", [], []], row, [s[4:], ""]])]
            elif s.startswith("to:"):
                row = [{"t": "To", "name": s[3:], "c": row}]
        return row


def _wide(c: str) -> bool:
    return unicodedata.east_asian_width(c) in "WF"


def _with_mark(tex: str) -> str:
    """The & before the first relation of a line, outside of all braces"""
    depth = 0
    for m in re.finditer(r"\\begin\{\w+\}|\\end\{\w+\}|\\left(?![a-z])|\\right(?![a-z])|\\[A-Za-z]+|\\.|[{}=<>+-]", tex):
        s = m[0]
        if s == "{" or s.startswith("\\begin") or s == "\\left":
            depth += 1
        elif s == "}" or s.startswith("\\end") or s == "\\right":
            depth -= 1
        elif depth == 0 and (s in "=<>" or s[1:] in ("le", "ge", "equiv", "approx", "sim", "to", "leqslant", "geqslant", "neq", "in", "subset", "Rightarrow", "Leftrightarrow", "propto", "simeq")):
            return tex[: m.start()] + "&" + tex[m.start() :]
    return "&" + tex if tex[:1] in "+-" else tex


def finish(reader: Reader, found: Found, language: str, picture=None) -> dict:
    """Notes, references, and the bibliography take their place. `language`: tex, or another that has no such thing.
    `picture(n)`: what stands for formula n if it was not understood, or None."""
    pages = {}

    def note(mark: str) -> dict:
        its = next((v for (page, k), v in reader.notes.items() if k == mark and (page, k) not in pages), None)
        if its is None:
            return el("Superscript", [el("Str", mark)])
        key = next(k for k, v in reader.notes.items() if v is its)
        pages[key] = True
        return el("Note", [el("Para", walk(reader._inlines(its)))])

    known: set[str] = set()

    def look(x) -> None:
        if isinstance(x, list):
            for i in x:
                look(i)
        elif isinstance(x, dict):
            c = x.get("c")
            if x.get("t") == "Header" and c[1][0]:
                known.add(c[1][0])
            elif x.get("t") in ("Table", "Figure", "Span") and c[0][0]:
                known.add(c[0][0])
            look(c)

    look(found.doc["blocks"])

    def to(x: dict) -> list[dict]:
        name, text = x["name"], plain_text(x["c"]).strip()
        label = reader.labels.get(name, "")
        if name.startswith("cite."):
            key = re.sub(r"[^\w:.+-]", "", name[5:])
            if text in reader.keys:
                key = reader.keys[text]
            if key in reader.keys.values() and re.fullmatch(r"\[?[\w+]{1,6}\]?", text):
                return [raw("latex", f"\\cite{{{key}}}")] if language == "tex" else [el("Str", text)]
            return walk(x["c"])
        if label not in known and (m := re.fullmatch(r"\(?([A-Z\d][\d.]*[a-z]?)\)?", text)) and name.startswith("equation"):
            label = f"eq:{m[1]}"  # some classes count the names of places in their own way
        if label in known:
            return [reference("eqref" if label.startswith("eq:") else "ref", label)]
        return walk(x["c"])

    def walk(row: list) -> list:
        out: list = []
        for x in row:
            if isinstance(x, list):
                out.append(walk(x))
                continue
            if not isinstance(x, dict):
                out.append(x)
                continue
            kind = x.get("t")
            if kind == "NoteAt":
                out.append(note(x["mark"]))
            elif kind == "To":
                out += to(x)
            elif kind == "Math":
                made = picture(x["n"]) if picture and "n" in x else None
                out += made if made is not None else [el("Math", x["c"])]
            elif kind == "Bibliography":
                out += bibliography(x)
            elif "c" in x and isinstance(x["c"], list):
                out.append(el(kind, walk(x["c"])))
            else:
                out.append(el(kind, x["c"]) if "c" in x else el(kind))
        return out

    def bibliography(x: dict) -> list[dict]:
        title = walk(reader._inlines(x["title"]))
        if language == "tex" and x["numbered"]:
            widest = max(x["marks"], key=len)
            out = [raw("latex", f"\\renewcommand{{\\{'bibname' if found.chapters else 'refname'}}}{{{plain_text(title)}}}\n\\begin{{thebibliography}}{{{widest}}}", True)]
            for (key, tokens), mark in zip(x["items"], x["marks"]):  # noqa: B905 - Python 3.8
                own = "" if mark.isdigit() else f"[{mark}]"
                out.append(el("Para", [raw("latex", f"\\bibitem{own}{{{key}}} "), *walk(reader._inlines(tokens))]))
            return [*out, raw("latex", "\\end{thebibliography}", True)]
        out = [el("Header", [x["level"], ["", ["unnumbered"], []], title])]
        for k, (_, tokens) in enumerate(x["items"]):
            mark = [el("Str", f"[{x['marks'][k]}]"), el("Space")] if x["numbered"] else []
            out.append(el("Para", [*mark, *walk(reader._inlines(tokens))]))
        return out

    def cites(row: list) -> list:
        """[\\cite{a}, \\cite{b}] is \\cite{a,b}, and ([3]) with \\eqref needs no brackets of its own."""
        out: list = []
        for x in row:
            if isinstance(x, list):
                out.append(cites(x))
                continue
            if isinstance(x, dict) and isinstance(x.get("c"), list) and x["t"] not in ("Math", "RawInline", "RawBlock", "Str"):
                x = {**x, "c": cites(x["c"])}
            out.append(x)
        text = lambda i: out[i]["c"] if 0 <= i < len(out) and isinstance(out[i], dict) and out[i].get("t") == "Str" else ""  # noqa: E731
        is_cite = lambda x: isinstance(x, dict) and x.get("t") == "RawInline" and x["c"][1].startswith("\\cite{")  # noqa: E731
        n = 0
        while n < len(out):
            eq = isinstance(out[n], dict) and out[n].get("t") == "Link" and ["reference-type", "eqref"] in out[n]["c"][0][2]
            if is_cite(out[n]) or eq:
                opening, closing = "([", ")]"
                m, keys = n, [out[n]["c"][1][6:-1]] if not eq else []
                while not eq:
                    k = m + 1
                    if text(k) in (",", ";") or text(k) == "" and k < len(out) and isinstance(out[k], dict) and out[k].get("t") == "Space":
                        while k < len(out) and (text(k) in (",", ";") or isinstance(out[k], dict) and out[k].get("t") == "Space"):
                            k += 1
                        if k < len(out) and is_cite(out[k]):
                            keys.append(out[k]["c"][1][6:-1])
                            m = k
                            continue
                    break
                if text(n - 1)[-1:] in (("(",) if eq else ("[",)) and text(n - 1) and text(m + 1)[:1] in ((")",) if eq else ("]",)) and text(m + 1):
                    out[n - 1] = el("Str", out[n - 1]["c"][:-1])
                    out[m + 1] = el("Str", out[m + 1]["c"][1:])
                if not eq:
                    out[n : m + 1] = [raw("latex", f"\\cite{{{','.join(keys)}}}")]
                del opening, closing
            n += 1
        return [x for x in out if not (isinstance(x, dict) and x.get("t") == "Str" and x["c"] == "")]

    doc = found.doc
    meta = {k: walk([v])[0] if isinstance(v, dict) and isinstance(v.get("c"), list) else v for k, v in doc["meta"].items()}
    blocks = cites(walk(doc["blocks"]))
    left = [v for k, v in reader.notes.items() if k not in pages and v]
    for tokens in left:  # a note whose mark was not found
        blocks.append(el("Para", walk(reader._inlines(tokens))))
    return {**doc, "meta": meta, "blocks": blocks}


def cut_places(found: Found, folder: Path) -> list[tuple[int, Box, Path]]:
    return [(n, box, folder / name) for n, box, name in found.pictures]
