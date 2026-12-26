"""The formula editor: build a formula from pieces, and see its TeX, or its Typst, at the same time; or write that, and see the formula."""

from __future__ import annotations

import copy
import re
import time

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QGuiApplication,
    QIcon,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTabBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from opentex.core import formula as F
from opentex.core.i18n import N, tr
from opentex.core.latex_data import symbol_groups
from opentex.core.settings import Settings
from opentex.core.typst_math import to_symbol as typst_symbol

from . import motion
from .bubble import BELOW, outline
from .motion import fade_in
from .popover import Popover
from .theme import Colors, mono_family
from .widgets import Dropdown, FadeLine, icon

FONTS = ("STIX Two Text", "STIXGeneral", "Latin Modern Roman", "Cambria", "Times New Roman", "Liberation Serif", "DejaVu Serif")
SMALLER, LEAST = 0.72, 0.5


def _family() -> str:
    try:
        there = set(QFontDatabase.families())
    except TypeError:  # Qt 5: not without an object
        there = set(QFontDatabase().families())
    return next((f for f in FONTS if f in there), "serif")


# ── drawing ──


class Box:
    """What takes up room: its width, how far it reaches above and below the line, and what is drawn at which place in it."""

    __slots__ = ("w", "up", "down", "parts", "row", "stops")

    def __init__(self, w: float = 0.0, up: float = 0.0, down: float = 0.0):
        self.w, self.up, self.down = w, up, down
        self.parts: list = []  # (x, y, Box or a function that draws)
        self.row: F.Row | None = None
        self.stops: list[float] = []  # where the cursor can be, for a row

    def add(self, x: float, y: float, part) -> None:
        self.parts.append((x, y, part))

    def walk(self, x: float, y: float, draw: list, rows: list) -> None:
        if self.row is not None:
            rows.append((self.row, QRectF(x, y - self.up, self.w, self.up + self.down), y, [x + s for s in self.stops]))
        for px, py, part in self.parts:
            if isinstance(part, Box):
                part.walk(x + px, y + py, draw, rows)
            else:
                draw.append((x + px, y + py, part))


class Setter:
    """Lays formulas out, roughly as TeX does."""

    def __init__(self, size: float, colours: Colors):
        self.size, self.c, self.family = size, colours, _family()
        self.mono = mono_family()
        self._fonts: dict = {}

    def font(self, scale: float, italic=False, bold=False, mono=False) -> tuple[QFont, QFontMetricsF]:
        key = (round(scale, 3), italic, bold, mono)
        if key not in self._fonts:
            f = QFont(self.mono if mono else self.family)
            f.setPixelSize(max(6, round(self.size * scale)))
            f.setItalic(italic)
            f.setBold(bold)
            self._fonts[key] = (f, QFontMetricsF(f))
        return self._fonts[key]

    def letters(self, text: str, scale: float, italic=False, bold=False, mono=False, colour: str | None = None) -> Box:
        font, m = self.font(scale, italic, bold, mono)
        r = m.tightBoundingRect(text)
        em = self.size * scale
        w, shift = m.horizontalAdvance(text), 0.0
        if len(text) == 1 and not text.isalnum() and not text.isspace():  # some fonts leave much room around their symbols
            w, shift = r.width() + em * 0.12, em * 0.06 - r.left()
        box = Box(w, max(-r.top(), em * 0.45), max(r.bottom(), em * 0.05))
        colour = colour or self.c.text

        def draw(p: QPainter, x: float, y: float) -> None:
            p.setFont(font)
            p.setPen(QColor(colour))
            p.drawText(QPointF(x + shift, y), text)

        box.add(0, 0, draw)
        return box

    def stretched(self, char: str, up: float, down: float, scale: float) -> Box:
        """A bracket as tall as what it holds."""
        em = self.size * scale
        axis = em * 0.25
        half = max(up - axis, down + axis, em * 0.42)
        w = em * {"{": 0.42, "}": 0.42, "‖": 0.36, "|": 0.22}.get(char, 0.34)
        box = Box(w, half + axis, half - axis)

        def draw(p: QPainter, x: float, y: float) -> None:
            top, bottom, mid = y - axis - half, y - axis + half, y - axis
            left, right = x + w * 0.25, x + w * 0.8
            path = QPainterPath()
            if char in "({[⟨⌊⌈":
                near, far = left, right
            else:
                near, far = right, left
            if char in "()":
                path.moveTo(far, top)
                path.cubicTo(near, top + half * 0.5, near, bottom - half * 0.5, far, bottom)
            elif char in "[]⌊⌋⌈⌉":
                path.moveTo(far if char not in "⌊⌋" else near, top)
                path.lineTo(near, top)
                path.lineTo(near, bottom)
                if char not in "⌈⌉":
                    path.lineTo(far, bottom)
            elif char in "⟨⟩":
                path.moveTo(far, top)
                path.lineTo(near, mid)
                path.lineTo(far, bottom)
            elif char in "{}":
                centre, bend = (near + far) / 2, min(half * 0.45, em * 0.3)
                path.moveTo(far, top)
                path.quadTo(centre, top, centre, top + bend)
                path.lineTo(centre, mid - bend)
                path.quadTo(centre, mid, near, mid)
                path.quadTo(centre, mid, centre, mid + bend)
                path.lineTo(centre, bottom - bend)
                path.quadTo(centre, bottom, far, bottom)
            elif char == "/" or char == "\\":
                a, b = (right, left) if char == "/" else (left, right)
                path.moveTo(a, top)
                path.lineTo(b, bottom)
            else:
                for at in (x + w * 0.3, x + w * 0.7) if char == "‖" else (x + w / 2,):
                    path.moveTo(at, top)
                    path.lineTo(at, bottom)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(self.c.text), max(1.0, em * 0.055), Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin))
            p.drawPath(path)

        if char == "." or not char.strip():
            return Box()
        if char not in "()[]{}⟨⟩⌊⌋⌈⌉|‖/\\":
            return self.letters(char, scale)
        box.add(0, 0, draw)
        return box

    def row(self, row: F.Row, scale: float, big: bool, style: dict | None = None) -> Box:
        """`big`: as in a displayed formula, with the limits of sums above and below them."""
        style = style or {}
        em = self.size * scale
        out = Box(0, em * 0.55, em * 0.12)
        out.row = row
        out.stops = [0.0]
        x, i = 0.0, 0
        if not row:
            out.w = em * 0.6
            out.up, out.down = em * 0.62, em * 0.1

            def empty(p: QPainter, x: float, y: float) -> None:
                p.setPen(QPen(QColor(self.c.muted), 1, Qt.DotLine))
                p.setBrush(QColor(self.c.hover))
                p.drawRect(QRectF(x + em * 0.06, y - em * 0.56, em * 0.48, em * 0.6))

            out.add(0, 0, empty)
            return out
        while i < len(row):
            node = row[i]
            box = self.node(node, scale, big, style, row, i)
            after = row[i + 1] if i + 1 < len(row) else None
            limits = after is not None and after.kind == "script" and big and (node.tex in F.SUMS or node.tex in F.LIMITS or node.tex in ("\\operatorname*", "\\underbrace", "\\overbrace"))
            if limits:
                box, middle = self.limits(box, after, scale)
                self._put(out, x, box)
                out.stops += [x + middle, x + box.w]
                i += 2
            else:
                if node.kind == "script":  # hangs on what is before it
                    box = self.scripts(node, scale, out.parts[-1][2] if out.parts else None)
                self._put(out, x, box)
                out.stops.append(x + box.w)
                i += 1
            x += box.w
        out.w = x
        return out

    @staticmethod
    def _put(out: Box, x: float, box: Box) -> None:
        out.add(x, 0, box)
        out.up, out.down = max(out.up, box.up), max(out.down, box.down)

    def limits(self, op: Box, script: F.Node, scale: float) -> tuple[Box, float]:
        small = max(LEAST, scale * SMALLER)
        gap = self.size * scale * 0.12
        slots = {script.tex[k]: self.row(script.slots[k], small, False) for k in range(len(script.slots))}
        w = max(op.w, *(b.w for b in slots.values())) + gap
        out = Box(w, op.up, op.down)
        out.add((w - op.w) / 2, 0, op)
        if "^" in slots:
            b = slots["^"]
            out.add((w - b.w) / 2, -(op.up + gap + b.down), b)
            out.up += gap + b.down + b.up
        if "_" in slots:
            b = slots["_"]
            out.add((w - b.w) / 2, op.down + gap + b.up, b)
            out.down += gap + b.up + b.down
        return out, (w + op.w) / 2

    def scripts(self, script: F.Node, scale: float, base: Box | None) -> Box:
        small = max(LEAST, scale * SMALLER)
        em = self.size * scale
        up, down = (base.up, base.down) if base else (em * 0.6, 0)
        out = Box()
        for k in range(len(script.slots)):
            b = self.row(script.slots[k], small, False)
            y = -max(em * 0.36, up - em * 0.28) - b.down * 0.3 if script.tex[k] == "^" else max(em * 0.2, down + em * 0.08, b.up - em * 0.38)
            if script.tex == "_^" and script.tex[k] == "_":
                y = max(y, em * 0.24)
            out.add(em * 0.04, y, b)
            out.w = max(out.w, b.w + em * 0.08)
            out.up, out.down = max(out.up, b.up - y), max(out.down, b.down + y)
        return out

    def rule(self, w: float, thick: float, colour: str | None = None):
        def draw(p: QPainter, x: float, y: float) -> None:
            p.fillRect(QRectF(x, y - thick / 2, w, thick), QColor(colour or self.c.text))

        return draw

    def symbol(self, tex: str, scale: float, big: bool, style: dict, binary: bool) -> Box:
        em = self.size * scale
        if tex in F.SPACES:
            return Box(max(em * 0.05, em * F.SPACES[tex]), em * 0.3, 0)
        char = F.look(tex)
        if tex in F.SUMS or tex in F.INTEGRALS:
            factor = (1.5 if tex in F.SUMS else 1.9) if big else 1.15
            glyph = self.letters(char, scale * factor)
            shift = (glyph.down - glyph.up) / 2 + em * 0.25  # its middle is at the height of a minus
            out = Box(glyph.w + em * 0.12, glyph.up + shift, glyph.down - shift)
            out.add(em * 0.04, -shift, glyph)
            return out
        named = tex[0] == "\\" and tex[1:] in F.FUNCTIONS
        italic = style.get("italic", len(char) == 1 and char.isalpha() and not named and not ("Α" <= char <= "Ω"))
        glyph = self.letters(char, scale, italic=italic, bold=style.get("bold", False), mono=style.get("mono", False))
        around = em * (0.26 if binary else 0.1 if named or char == "," else 0.02)
        out = Box(glyph.w + (around if char == "," else 2 * around), glyph.up, glyph.down)
        out.add(0 if char == "," else around, 0, glyph)
        return out

    def node(self, n: F.Node, scale: float, big: bool, style: dict, row: F.Row, at: int) -> Box:
        em = self.size * scale
        line = max(1.0, em * 0.05)
        if n.kind == "sym":
            wide = n.tex in _WIDE or n.tex in F._relations() or n.tex in _binaries()
            wide = wide and scale > 0.8 and not style and at > 0 and row[at - 1].tex not in _WIDE | {"(", "[", ","}
            return self.symbol(n.tex, scale, big, style, wide)
        if n.kind == "raw" and n.tex in ("dif", "Dif"):  # Typst's differential
            glyph = self.letters(n.tex[0], scale)
            out = Box(glyph.w + em * 0.17, glyph.up, glyph.down)
            out.add(em * 0.17, 0, glyph)
            return out
        if n.kind == "raw":
            words = " ".join(n.tex.split())
            glyph = self.letters(words if len(words) < 42 else words[:40] + "…", scale * 0.62, mono=True, colour=self.c.muted)
            out = Box(glyph.w + em * 0.3, em * 0.62, em * 0.2)

            def chip(p: QPainter, x: float, y: float) -> None:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(self.c.hover))
                p.drawRoundedRect(QRectF(x + em * 0.04, y - em * 0.56, glyph.w + em * 0.22, em * 0.74), 4, 4)

            out.add(0, 0, chip)
            out.add(em * 0.15, 0, glyph)
            return out
        if n.kind == "script":
            return Box()
        if n.kind == "group":
            return self._around(self.row(n.slots[0], scale, big, style))
        if n.kind in ("text", "style"):
            how = {"italic": False}
            if n.kind == "style":
                how = {"\\mathbf": {"italic": False, "bold": True}, "\\boldsymbol": {"bold": True}, "\\bm": {"bold": True}, "\\mathit": {"italic": True},
                       "\\mathtt": {"italic": False, "mono": True}, "\\mathcal": {"italic": True, "bold": True},
                       "\\mathscr": {"italic": True, "bold": True}}.get(n.tex, how)  # fmt: skip
                if n.tex in ("\\mathbb", "\\mathcal", "\\mathfrak") and len(n.slots[0]) == 1:
                    char = _letter(n.tex, n.slots[0][0].tex)
                    if char:
                        box = Box()
                        box.row, glyph = n.slots[0], self.letters(char, scale)
                        box.w, box.up, box.down, box.stops = glyph.w, glyph.up, glyph.down, [0.0, glyph.w]
                        box.add(0, 0, glyph)
                        return self._around(box)
            elif n.tex in ("\\textbf", "\\textit"):
                how = {"italic": n.tex == "\\textit", "bold": n.tex == "\\textbf"}
            return self._around(self.row(n.slots[0], scale, big, how), em * 0.08)
        if n.kind == "frac":
            inner = scale if big and n.tex != "\\tfrac" else max(LEAST, scale * SMALLER)
            a, b = (self.row(s, inner, False) for s in n.slots)
            w, axis, gap = max(a.w, b.w) + em * 0.24, em * 0.25, em * 0.14
            binom = "binom" in n.tex
            out = Box(w, axis + gap + a.down + a.up, gap + b.up + b.down - axis)
            out.add((w - a.w) / 2, -(axis + gap + a.down), a)
            out.add((w - b.w) / 2, gap + b.up - axis, b)
            if not binom:
                out.add(em * 0.04, -axis, self.rule(w - em * 0.08, line))
                return out
            return self.fenced(out, "(", ")", scale)
        if n.kind == "stack":
            small = max(LEAST, scale * SMALLER)
            a, b = self.row(n.slots[0], small, False), self.row(n.slots[1], scale, big)
            w = max(a.w, b.w) + em * 0.08
            out = Box(w, b.up, b.down)
            out.add((w - b.w) / 2, 0, b)
            if n.tex == "\\underset":
                out.add((w - a.w) / 2, b.down + a.up + em * 0.1, a)
                out.down += em * 0.1 + a.up + a.down
            else:
                out.add((w - a.w) / 2, -(b.up + a.down + em * 0.1), a)
                out.up += em * 0.1 + a.up + a.down
            return out
        if n.kind in ("sqrt", "root"):
            body = self.row(n.slots[-1], scale, big, style)
            index = self.row(n.slots[0], max(LEAST, scale * 0.55), False) if n.kind == "root" else None
            before = max(0.0, index.w - em * 0.22) if index else 0.0
            hook, over = em * 0.62, em * 0.14
            up, down = max(body.up, em * 0.6) + over, max(body.down, em * 0.1)
            out = Box(before + hook + body.w + em * 0.1, up + line, down)
            out.add(before + hook, 0, body)

            def sign(p: QPainter, x: float, y: float) -> None:
                path = QPainterPath(QPointF(x + em * 0.06, y - (up - down) * 0.42))
                path.lineTo(x + em * 0.18, y - (up - down) * 0.48)
                path.lineTo(x + em * 0.36, y + down)
                path.lineTo(x + hook - em * 0.05, y - up)
                path.lineTo(x + hook + body.w + em * 0.05, y - up)
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(self.c.text), line, Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin))
                p.drawPath(path)

            out.add(before, 0, sign)
            if index:
                y = -(up - down) * 0.5 - index.down - em * 0.08
                out.add(0, y, index)
                out.up = max(out.up, index.up - y)
            return out
        if n.kind == "accent":
            return self.accent(n, scale, big, style)
        if n.kind == "fence":
            left, right = n.tex.split(" ")
            return self.fenced(self.row(n.slots[0], scale, big, style), F.look(left), F.look(right), scale)
        return self.matrix(n, scale, big)

    def _around(self, box: Box, room: float = 0.0) -> Box:
        out = Box(box.w + 2 * room, box.up, box.down)
        out.add(room, 0, box)
        return out

    def fenced(self, body: Box, left: str, right: str, scale: float) -> Box:
        a, b = self.stretched(left, body.up, body.down, scale), self.stretched(right, body.up, body.down, scale)
        out = Box(a.w + body.w + b.w, max(a.up, b.up, body.up), max(a.down, b.down, body.down))
        out.add(0, 0, a)
        out.add(a.w, 0, body)
        out.add(a.w + body.w, 0, b)
        return out

    def accent(self, n: F.Node, scale: float, big: bool, style: dict) -> Box:
        em = self.size * scale
        body = self.row(n.slots[0], scale, big, style)
        what, line = F.ACCENTS[n.tex], max(1.0, em * 0.05)
        out = Box(body.w, body.up, body.down)
        out.add(0, 0, body)
        inside = [part.up for _, _, part in body.parts if isinstance(part, Box)]
        top = max(inside) if inside else body.up  # a line of text is taken to be higher than an x is
        if what in ("line", "¯"):
            out.add(em * 0.05, -(top + em * 0.12), self.rule(max(em * 0.2, body.w - em * 0.1), line))
        elif what == "under":
            out.add(em * 0.05, body.down + em * 0.1, self.rule(max(em * 0.2, body.w - em * 0.1), line))
            out.down += em * 0.2
            return out
        elif what in ("brace", "underbrace"):
            down = what == "underbrace"
            y = body.down + em * 0.08 if down else -(top + em * 0.08)
            way = 1 if down else -1

            def brace(p: QPainter, x: float, y: float) -> None:
                h, w, mid = em * 0.13 * way, body.w, x + body.w / 2
                path = QPainterPath(QPointF(x, y))
                path.quadTo(x, y + h, x + abs(h), y + h)
                path.lineTo(mid - abs(h), y + h)
                path.quadTo(mid, y + h, mid, y + 2 * h)
                path.quadTo(mid, y + h, mid + abs(h), y + h)
                path.lineTo(x + w - abs(h), y + h)
                path.quadTo(x + w, y + h, x + w, y)
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(self.c.text), line))
                p.drawPath(path)

            out.add(0, y, brace)
            if down:
                out.down += em * 0.4
            else:
                out.up += em * 0.4
            return out
        elif what in "→←":
            w, way = max(em * 0.4, body.w - em * 0.04), 1 if what == "→" else -1

            def arrow(p: QPainter, x: float, y: float) -> None:
                a, b = (x, x + w) if way > 0 else (x + w, x)
                p.setPen(QPen(QColor(self.c.text), line))
                p.drawLine(QPointF(a, y), QPointF(b, y))
                for d in (-1, 1):
                    p.drawLine(QPointF(b, y), QPointF(b - way * em * 0.12, y + d * em * 0.09))

            out.add((body.w - w) / 2 + em * 0.04, -(top + em * 0.16), arrow)
        else:
            mark = self.letters(what if what != "…" else "⋯", scale * 0.9)
            _, m = self.font(scale * 0.9)
            r = m.tightBoundingRect(what if what != "…" else "⋯")
            # The marks differ in height from font to font: put the lowest point just above the letter.
            out.add((body.w - mark.w) / 2 + em * 0.05, -(top + em * 0.09) - r.bottom(), mark)
        out.up += em * 0.28
        return out

    def matrix(self, n: F.Node, scale: float, big: bool) -> Box:
        em = self.size * scale
        lines = [n.slots[i : i + n.cols] for i in range(0, len(n.slots), n.cols)]
        inner = scale * (SMALLER if n.tex == "smallmatrix" else 1)
        cells = [[self.row(c, inner, big and n.tex in ("", "aligned", "gathered", "split")) for c in r] for r in lines]
        widths = [max(r[k].w for r in cells) for k in range(n.cols)]
        gap, lead = em * (0.8 if n.tex not in ("", "aligned", "split") else 0.25), em * 0.24
        heights = [(max(b.up for b in r), max(b.down for b in r)) for r in cells]
        total = sum(u + d for u, d in heights) + lead * (len(cells) - 1)
        out = Box(sum(widths) + gap * (n.cols - 1), total / 2 + em * 0.25, total / 2 - em * 0.25)
        y = -out.up
        for r, (up, down) in zip_same(cells, heights):
            y += up
            x = 0.0
            for k, b in enumerate(r):
                free = widths[k] - b.w
                if n.tex in ("", "aligned", "split"):
                    free *= 1 - k % 2 if n.cols > 1 else 0.5
                elif n.tex == "cases":
                    free = 0
                else:
                    free /= 2
                out.add(x + free, y, b)
                x += widths[k] + gap
            y += down + lead
        left, right = F.MATRICES.get(n.tex, ("", ""))
        return self.fenced(out, F.look(left) if left else ".", F.look(right) if right else ".", scale) if left or right else out


def zip_same(a: list, b: list):
    return ((a[i], b[i]) for i in range(len(a)))


_WIDE = {"=", "+", "-", "<", ">"}


def _binaries() -> frozenset:
    global _BINARY
    if _BINARY is None:
        _BINARY = frozenset(s["cmd"] for g in symbol_groups() if g["group"] == "Binary operators" for s in g["symbols"])
    return _BINARY


_BINARY: frozenset | None = None


def _letter(style: str, letter: str) -> str | None:
    """The character that the symbol table has for \\mathbb{R} and the like."""
    wanted = f"{style}{{{letter}}}"
    return next((s.get("char") for g in symbol_groups() for s in g["symbols"] if s["cmd"] == wanted), None)


# ── the canvas ──


class Canvas(QWidget):
    """The formula. Typing goes where the cursor is."""

    changed = Signal()
    left = Signal()  # Escape
    accepted = Signal()

    PAD = 26

    def __init__(self, colours: Colors, parent=None):
        super().__init__(parent)
        self.c = colours
        self.dialect = "latex"  # or typst: what names mean, and what is copied
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.IBeamCursor)
        self.setAttribute(Qt.WA_InputMethodEnabled)
        self.setAccessibleName(tr("Formula"))
        self.big = True
        self.root = F.Row()
        self.at: tuple[F.Row, int] = (self.root, 0)
        self.anchor: int | None = None  # the other end of a selection, in the same row
        self.pending = ""  # a command that is being typed, with its backslash
        self.prefix = ""  # Ctrl+G or Ctrl+T, which wait for a letter
        self.past: list = []
        self.future: list = []
        self._shown = True
        self._blink = QTimer(self, interval=530, timeout=self._wink)
        self._rows: list = []
        self._draw: list = []
        self.lay()

    # state

    def set_formula(self, root: F.Row, keep: bool = False) -> None:
        if keep:
            self._remember()
        self.root, self.at, self.anchor, self.pending = root, (root, len(root)), None, ""
        self.lay()

    def _remember(self) -> None:
        self.past.append(self._snapshot())
        del self.past[:-200]
        self.future.clear()

    def _snapshot(self):
        return copy.deepcopy((self.root, self.at))

    def undo(self) -> None:
        self._swap(self.past, self.future)

    def redo(self) -> None:
        self._swap(self.future, self.past)

    def _swap(self, a: list, b: list) -> None:
        if a:
            b.append(self._snapshot())
            self.root, self.at = a.pop()
            self.anchor, self.pending = None, ""
            self._edited()

    def _edited(self) -> None:
        self.lay()
        self.changed.emit()

    def lay(self) -> None:
        setter = Setter(30, self.c)
        box = setter.row(self.root, 1.0, self.big)
        self._draw, self._rows = [], []
        wide, high = box.w + 2 * self.PAD, box.up + box.down + 2 * self.PAD
        self.setMinimumSize(round(wide), round(max(high, 120)))
        self._box = box
        self._place()
        self._shown = True
        self.update()

    def _place(self) -> None:
        self._draw, self._rows = [], []
        b = self._box
        x = max(self.PAD, (self.width() - b.w) / 2)
        y = max(self.PAD + b.up, (self.height() + b.up - b.down) / 2)
        b.walk(x, y, self._draw, self._rows)

    def resizeEvent(self, ev):  # noqa: N802
        self._place()
        super().resizeEvent(ev)

    def cursor_rect(self) -> QRectF:
        row, i = self.at
        for r, rect, _, stops in self._rows:
            if r is row:
                return QRectF(stops[min(i, len(stops) - 1)], rect.top(), 1.6, rect.height())
        return QRectF()

    def _wink(self) -> None:
        self._shown = not self._shown or not self.hasFocus()
        self.update()

    def focusInEvent(self, ev):  # noqa: N802
        self._shown = True
        self._blink.start()
        super().focusInEvent(ev)

    def focusOutEvent(self, ev):  # noqa: N802
        self._blink.stop()
        self.commit()
        self.update()
        super().focusOutEvent(ev)

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(self.c.bg))
        row, i = self.at
        for r, rect, _, stops in self._rows:
            if r is row and self.hasFocus() and r is not self.root:
                p.fillRect(QRectF(rect.left(), rect.bottom() + 1, rect.width(), 1), QColor(self.c.accent))
            if r is row and self.anchor is not None and self.anchor != i:
                a, b = sorted((stops[self.anchor], stops[i]))
                colour = QColor(self.c.accent)
                colour.setAlpha(70)
                p.fillRect(QRectF(a, rect.top(), b - a, rect.height()), colour)
        for x, y, draw in self._draw:
            draw(p, x, y)
        at = self.cursor_rect()
        if self.pending:
            f = QFont(mono_family())
            f.setPixelSize(15)
            p.setFont(f)
            m = QFontMetricsF(f)
            box = QRectF(at.left(), at.center().y() - 12, m.horizontalAdvance(self.pending) + 10, 24)
            box.moveLeft(max(0.0, min(box.left(), self.width() - box.width())))
            p.setPen(QColor(self.c.accent))
            p.setBrush(QColor(self.c.bg))
            p.drawRoundedRect(box, 5, 5)
            p.drawText(box, Qt.AlignCenter, self.pending)
        elif self._shown and self.hasFocus():
            p.fillRect(at, QColor(self.c.accent))

    # moving

    def _nearest(self, pos: QPointF) -> tuple[F.Row, int]:
        """The innermost row under the mouse, else the closest one."""
        best, far = (self.root, len(self.root)), None
        for r, rect, _, stops in self._rows:
            dx = max(rect.left() - pos.x(), 0, pos.x() - rect.right())
            dy = max(rect.top() - pos.y(), 0, pos.y() - rect.bottom())
            d = (dx + dy, rect.width() * rect.height())
            if far is None or d < far:
                far = d
                best = (r, min(range(len(r) + 1), key=lambda k, stops=stops: abs(stops[min(k, len(stops) - 1)] - pos.x())))
        return best

    def mousePressEvent(self, ev):  # noqa: N802
        self.commit()
        self.setFocus()
        here = self._nearest(_where(ev))
        keep = ev.modifiers() & Qt.ShiftModifier and here[0] is self.at[0]
        self.anchor = (self.anchor if self.anchor is not None else self.at[1]) if keep else None
        self.at = here
        self._moved()

    def mouseMoveEvent(self, ev):  # noqa: N802
        row, i = self.at
        for r, _, _, stops in self._rows:
            if r is row and r:
                if self.anchor is None:
                    self.anchor = i
                x = _where(ev).x()
                self.at = (r, min(range(len(r) + 1), key=lambda k: abs(stops[k] - x)))
        self._moved()

    def mouseDoubleClickEvent(self, _ev):  # noqa: N802
        self.anchor, self.at = 0, (self.at[0], len(self.at[0]))
        self._moved()

    def _moved(self) -> None:
        self._shown = True
        self.update()
        area = self.parent().parent() if self.parent() else None
        if isinstance(area, QScrollArea):
            r = self.cursor_rect().toRect()
            area.ensureVisible(r.center().x(), r.center().y(), 40, 40)

    def step(self, way: int) -> None:
        row, i = self.at
        if self.anchor is not None and self.anchor != i:
            self.at = (row, max(i, self.anchor) if way > 0 else min(i, self.anchor))
        elif way > 0 and i < len(row):
            node = row[i]
            self.at = (node.slots[0], 0) if node.slots else (row, i + 1)
        elif way < 0 and i > 0:
            node = row[i - 1]
            self.at = (node.slots[-1], len(node.slots[-1])) if node.slots else (row, i - 1)
        elif row.owner:
            node = row.owner
            k = next(k for k, s in enumerate(node.slots) if s is row) + way
            if 0 <= k < len(node.slots):
                self.at = (node.slots[k], 0 if way > 0 else len(node.slots[k]))
            else:
                self.at = (node.row, node.row.place(node) + (way > 0))
        self.anchor = None
        self._moved()

    def select_step(self, way: int) -> None:
        row, i = self.at
        if self.anchor is None:
            self.anchor = i
        self.at = (row, max(0, min(len(row), i + way)))
        self._moved()

    def rise(self, way: int) -> None:
        """Up or down: to the row there whose place is the nearest."""
        here = self.cursor_rect()
        rows = [(r, rect, stops) for r, rect, _, stops in self._rows if r is not self.at[0]]
        beyond = [x for x in rows if (x[1].center().y() - here.center().y()) * way > 2 and not _within(self.at[0], x[0])]
        if beyond:
            r, _, stops = min(beyond, key=lambda x: (abs(x[1].center().y() - here.center().y()) + _apart(x[1], here.left()) * 2))
            self.at, self.anchor = (r, min(range(len(r) + 1), key=lambda k: abs(stops[min(k, len(stops) - 1)] - here.left()))), None
            self._moved()

    def next_empty(self, way: int) -> None:
        """Tab: to the next place that is still empty, else out of this one."""
        order = [r for r, *_ in self._rows]
        i = next((k for k, r in enumerate(order) if r is self.at[0]), 0)
        for r in (order[i + 1 :] + order[:i]) if way > 0 else (order[:i][::-1] + order[i + 1 :][::-1]):
            if not r and r is not self.root:
                self.at, self.anchor = (r, 0), None
                self._moved()
                return
        self.leave()

    def leave(self) -> None:
        row = self.at[0]
        if row.owner:
            self.at, self.anchor = (row.owner.row, row.owner.row.place(row.owner) + 1), None
            self._moved()

    # editing

    def selection(self) -> tuple[int, int]:
        i = self.at[1]
        return (i, i) if self.anchor is None else (min(i, self.anchor), max(i, self.anchor))

    def _cut_out(self) -> list[F.Node]:
        row = self.at[0]
        a, b = self.selection()
        taken = row[a:b]
        del row[a:b]
        self.at, self.anchor = (row, a), None
        return taken

    def in_text(self) -> bool:
        return bool(self.at[0].owner and self.at[0].owner.kind == "text")

    def insert(self, nodes: list[F.Node], into: bool = True) -> None:
        """Put pieces at the cursor. What is selected goes into the first empty slot of a structure."""
        self._remember()
        taken = self._cut_out()
        row, i = self.at
        hollow = _hollow(nodes) if into else None
        if taken and hollow is not None:
            hollow.put(0, taken)
            hollow = _hollow(nodes)
        end = row.put(i, nodes)
        self.at = (hollow, 0) if hollow is not None else (row, end)
        self._edited()

    def insert_tex(self, tex: str, dialect: str = "latex") -> bool:
        try:
            self.insert(list(F.parse(tex, dialect=dialect)))
        except (F.FormulaError, RecursionError):
            return False
        return True

    def script(self, which: str) -> None:
        """A subscript or superscript, of what is before the cursor. An existing one is opened."""
        row, i = self.at
        a, b = self.selection()
        if a != b:  # of all that is selected
            self._remember()
            taken = self._cut_out()
            row, i = self.at
            i = row.put(i, taken if len(taken) == 1 else [F.Node("group", "", [taken])])
            self.at = (row, i)
        last = row[i] if i < len(row) and row[i].kind == "script" else row[i - 1] if i and row[i - 1].kind == "script" else None
        if last:
            if which not in last.tex:
                self._remember()
                last = self.at[0][i if i < len(row) and row[i] is last else i - 1]
                F.add_script(last, which, F.Row())
            slot = last.slots[last.tex.index(which)]
            self.at = (slot, len(slot))
            self._edited()
            return
        self.insert([F.Node("script", which, [[]])])

    def backspace(self) -> None:
        row, i = self.at
        a, b = self.selection()
        if a != b:
            self._remember()
            self._cut_out()
            self._edited()
        elif i > 0:
            if row[i - 1].slots and any(row[i - 1].slots):  # first show what would go
                self.anchor = i - 1
                self._moved()
                return
            self._remember()
            del row[i - 1]
            self.at = (row, i - 1)
            self._edited()
        elif row.owner:
            node = row.owner
            if any(node.slots):
                if node.kind in ("group", "accent", "style", "sqrt", "fence", "script") and len(node.slots) == 1:  # only the outside goes
                    self._remember()
                    node = self.at[0].owner
                    outer, k = node.row, node.row.place(node)
                    inside = list(self.at[0])
                    del outer[k]
                    outer.put(k, inside)
                    self.at = (outer, k)
                    self._edited()
                else:
                    self.step(-1)
                return
            self._remember()
            node = self.at[0].owner
            outer, k = node.row, node.row.place(node)
            del outer[k]
            self.at = (outer, k)
            self._edited()

    def delete(self) -> None:
        a, b = self.selection()
        if a == b:
            row, i = self.at
            if i >= len(row):
                return
            self.anchor, self.at = i, (row, i + 1)
            if any(row[i].slots):
                self._moved()
                return
        self.backspace()

    def grid(self, what: str) -> None:
        """Add or remove a line or a column of the matrix that the cursor is in."""
        row = self.at[0]
        while row.owner and row.owner.kind != "matrix":
            row = row.owner.row
        if not row.owner:
            return
        k = next(k for k, s in enumerate(row.owner.slots) if s is row)
        self._remember()
        node = row.owner
        cols, lines = node.cols, len(node.slots) // node.cols
        line, col = divmod(k, cols)
        cells = [node.slots[i : i + cols] for i in range(0, len(node.slots), cols)]
        if what == "+row":
            cells.insert(line + 1, [F.Row() for _ in range(cols)])
            line += 1
        elif what == "+col":
            for r in cells:
                r.insert(col + 1, F.Row())
            cols, col = cols + 1, col + 1
        elif what == "-row" and lines > 1:
            del cells[line]
            line = min(line, lines - 2)
        elif what == "-col" and cols > 1:
            for r in cells:
                del r[col]
            cols, col = cols - 1, min(col, cols - 2)
        else:
            self.past.pop()
            return
        node.cols, node.slots = cols, [c for r in cells for c in r]
        for s in node.slots:
            s.owner = node
        self.at, self.anchor = (cells[line][col], 0), None
        self._edited()

    # keys

    def commit(self) -> None:
        """End the command that is being typed."""
        word, self.pending = self.pending, ""
        if len(word) > 1:
            known = word in F.FRACTIONS or word in F.STACKS or word == "\\sqrt" or word in F.ACCENTS or word in F.STYLES or word in F.TEXTS
            holes = 2 if word in F.FRACTIONS or word in F.STACKS else 1 if known else 0
            if word in ("\\text", "\\textrm", "\\mbox", "\\hbox"):
                self.insert([F.Node("text", word, [[]])])
            elif word[1:] in F.MATRICES:
                self.insert([F.Node("matrix", word[1:], [[], [], [], []], 2)])
            else:
                self.insert_tex(word + "{}" * holes)
        elif word:
            self.insert([F.Node("sym", "\\backslash")])
        self.update()

    SHORT = {
        "F": "\\frac{}{}", "R": "\\sqrt{}", "9": "\\left(\\right)", "(": "\\left(\\right)", "[": "\\left[\\right]", "{": "\\left\\{\\right\\}",
        "I": "\\int", "/": "\\tfrac{}{}",
    }  # fmt: skip
    TEMPLATES = {"N": "\\sqrt[]{}", "S": "\\sum_{}^{}", "P": "\\prod_{}^{}", "M": "\\begin{pmatrix}&\\\\&\\end{pmatrix}", "I": "\\int_{}^{}"}
    GREEK = dict(zip("abgdezhqiklmnxprstufcyw", "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau upsilon phi chi psi omega".split()))  # fmt: skip  # noqa: B905

    def event(self, ev) -> bool:
        if ev.type() == ev.Type.ShortcutOverride:  # the main window has some of the same shortcuts
            ev.accept()
            return True
        if ev.type() == ev.Type.KeyPress and ev.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            self.keyPressEvent(ev)
            return True
        return super().event(ev)

    def keyPressEvent(self, ev):  # noqa: N802
        key, text, mods = ev.key(), ev.text(), ev.modifiers()
        ctrl = bool(mods & Qt.ControlModifier) and not mods & Qt.AltModifier
        if key in (Qt.Key_Shift, Qt.Key_Control, Qt.Key_Meta, Qt.Key_Alt, Qt.Key_AltGr):
            return
        prefix, self.prefix = self.prefix, ""
        if prefix == "G" and text.isalpha() or (prefix == "G" and Qt.Key_A <= key <= Qt.Key_Z):
            letter = chr(key).lower()
            name = self.GREEK.get(letter)
            if name:
                capital = "\\" + name.capitalize()
                self.insert_tex(capital if mods & Qt.ShiftModifier and capital in F.characters() else "\\" + name)
            return
        if prefix == "T" and Qt.Key_A <= key <= Qt.Key_Z:
            if chr(key) in self.TEMPLATES:
                self.insert_tex(self.TEMPLATES[chr(key)])
            return
        for std, do in (
            (QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo), (QKeySequence.Copy, self.copy), (QKeySequence.Cut, self.cut),
            (QKeySequence.Paste, self.paste), (QKeySequence.SelectAll, self.select_all),
        ):  # fmt: skip
            if ev.matches(std):
                self.commit()
                do()
                return
        if key in (Qt.Key_Return, Qt.Key_Enter):
            if ctrl:
                self.commit()
                self.accepted.emit()
            elif self.pending:
                self.commit()
            else:
                self.grid("+row")
            return
        if key == Qt.Key_Escape:
            if self.pending:
                self.pending = ""
                self.update()
            else:
                self.left.emit()
            return
        if ctrl:
            name = chr(key) if 32 < key < 127 else ""
            self.commit()
            if name in ("G", "T"):
                self.prefix = name
            elif name == "H":
                self.script("^")
            elif name == "L":
                self.script("_")
            elif name == "J":
                self.insert([F.Node("script", "_^", [[], []])])
            elif name in self.SHORT:
                self.insert_tex(self.SHORT[name])
            else:
                ev.ignore()
            return
        if self.pending:
            if text.isalpha() and text.isascii():
                self.pending += text
                self.update()
                return
            if key == Qt.Key_Backspace:
                self.pending = self.pending[:-1]
                self.update()
                return
            if self.pending == "\\" and text and text in ",:;!{}|%&#_$ ":
                self.pending = ""
                self.insert_tex("\\" + text)
                return
            self.commit()
            if key == Qt.Key_Space:
                return
        moves = {
            Qt.Key_Left: lambda: self.select_step(-1) if mods & Qt.ShiftModifier else self.step(-1),
            Qt.Key_Right: lambda: self.select_step(1) if mods & Qt.ShiftModifier else self.step(1),
            Qt.Key_Up: lambda: self.rise(-1),
            Qt.Key_Down: lambda: self.rise(1),
            Qt.Key_Home: lambda: self._go((self.at[0], 0)),
            Qt.Key_End: lambda: self._go((self.at[0], len(self.at[0]))),
            Qt.Key_Tab: lambda: self.next_empty(1),
            Qt.Key_Backtab: lambda: self.next_empty(-1),
            Qt.Key_Backspace: self.backspace,
            Qt.Key_Delete: self.delete,
        }
        if key in moves:
            moves[key]()
        elif text and text.isprintable():
            self.type_text(text)
        else:
            ev.ignore()

    def _go(self, at: tuple[F.Row, int]) -> None:
        self.at, self.anchor = at, None
        self._moved()

    def inputMethodEvent(self, ev):  # noqa: N802
        if ev.commitString():
            self.type_text(ev.commitString())
        ev.accept()

    def type_text(self, text: str) -> None:
        for c in text:
            if self.in_text():
                if c not in "\\{}$%&#_^~":
                    self.insert([F.Node("sym", c)])
            elif c == "\\":
                self.pending = "\\"
                self.update()
            elif c in "^_":
                self.script(c)
            elif c == " ":
                if not self._named():
                    self.leave()
            elif c in "{}":
                self.insert([F.Node("sym", "\\" + c)])
            elif c in "%#&$":
                self.insert([F.Node("sym", "\\" + c)])
            elif c == "~":
                self.insert([F.Node("sym", "\\sim")])
            else:
                self.insert([F.Node("sym", c)])
                if c.isalpha():
                    self._functions()

    def _functions(self) -> None:
        """“sin” is typed as three letters and meant as one word."""
        row, i = self.at
        if row.owner and row.owner.kind == "style":
            return
        tail, start = "", i
        while start > 0 and row[start - 1].kind == "sym" and (row[start - 1].tex.isalpha() or row[start - 1].tex[1:] in F.FUNCTIONS) and i - start < 7:
            start -= 1
        for a in range(start, i - 1):
            tail = "".join(n.tex.lstrip("\\") for n in row[a:i])
            if tail in F.FUNCTIONS:
                del row[a:i]
                self.at = (row, row.put(a, [F.Node("sym", "\\" + tail)]))
                self._edited()
                return

    def _named(self) -> bool:
        """In Typst, “alpha” and a space are the letter."""
        row, i = self.at
        if self.dialect != "typst" or row.owner and row.owner.kind == "style":
            return False
        start = i
        while start > 0 and row[start - 1].kind == "sym" and re.fullmatch(r"[A-Za-z.]", row[start - 1].tex):
            start -= 1
        for a in range(start, i - 1):
            tex = typst_symbol("".join(n.tex for n in row[a:i]))
            if tex:
                del row[a:i]
                self.at = (row, row.put(a, [F.Node("sym", tex)]))
                self._edited()
                return True
        return False

    # clipboard

    def copy(self) -> None:
        a, b = self.selection()
        if a != b:
            QGuiApplication.clipboard().setText(F.to_tex(F.Row(copy.deepcopy(list(self.at[0][a:b]))), self.dialect))

    def cut(self) -> None:
        a, b = self.selection()
        if a != b:
            self.copy()
            self.backspace()

    def paste(self) -> None:
        text = QGuiApplication.clipboard().text().strip()
        tex = self.dialect == "latex" or re.search(r"\\[A-Za-z]{2}|\\[(\[]", text)  # TeX is understood in a Typst file too
        found = F.formula_at(text, 0, "latex" if tex else self.dialect)
        text = found.body.strip() if found and found.start == 0 and found.end == len(text) else text
        if text and not tex:
            try:
                return self.insert(list(F.parse(text, dialect=self.dialect)))
            except (F.FormulaError, RecursionError):
                pass
        if text and not self.insert_tex(text):
            self.type_text(text)

    def select_all(self) -> None:
        self.anchor, self.at = 0, (self.at[0], len(self.at[0]))
        self._moved()


def _where(ev) -> QPointF:
    return ev.position() if hasattr(ev, "position") else QPointF(ev.pos())


def _within(row: F.Row, other: F.Row) -> bool:
    """Whether `other` is around `row`."""
    while row.owner:
        row = row.owner.row
        if row is other:
            return True
    return False


def _apart(rect: QRectF, x: float) -> float:
    return max(rect.left() - x, 0.0, x - rect.right())


def _hollow(nodes) -> F.Row | None:
    """The first empty slot, also of what is within a piece."""
    for n in nodes:
        for s in n.slots:
            if not s:
                return s
            if (inner := _hollow(s)) is not None:
                return inner
    return None


# ── the palettes ──

LOGIC = (  # one tab, with a heading for each kind of logic
    (N("Classical logic"), (
        ("\\neg", N("not, negation")), ("\\land", N("and, conjunction")), ("\\lor", N("or, disjunction")), ("\\to", N("implies: if … then")),
        ("\\leftrightarrow", N("if and only if, biconditional")), ("\\veebar", N("exclusive or")), ("\\uparrow", N("nand, Sheffer stroke")),
        ("\\downarrow", N("nor, Peirce arrow")), ("\\top", N("true, tautology")), ("\\bot", N("false, contradiction")),
        ("\\equiv", N("logically equivalent")), ("\\Rightarrow", N("follows, implication between statements")),
        ("\\Leftrightarrow", N("equivalence between statements")), ("\\bigwedge_{}^{}", N("conjunction of many")),
        ("\\bigvee_{}^{}", N("disjunction of many")),
    )),
    (N("Quantifiers and definitions"), (
        ("\\forall", N("for all, universal quantifier")), ("\\exists", N("there is, existential quantifier")), ("\\nexists", N("there is no")),
        ("\\exists!", N("there is exactly one")), ("=", N("equal, identity")), ("\\neq", N("not equal")), ("\\in", N("element of")),
        ("\\iota", N("the one that, definite description")), ("\\lambda", N("lambda, abstraction")), ("\\mapsto", N("is mapped to")),
        ("\\left[\\frac{}{}\\right]", N("substitution: this in place of that")), ("\\coloneqq", N("is defined as")),
    )),
    (N("Proofs and models"), (
        ("\\vdash", N("provable, derivable")), ("\\nvdash", N("not provable")), ("\\dashv\\vdash", N("derivable from each other")),
        ("\\vDash", N("entails, true in a model")), ("\\nvDash", N("does not entail")),
        ("\\dfrac{}{}", N("inference rule, premises above the conclusion")), ("\\therefore", N("therefore")), ("\\because", N("because")),
        ("\\left[\\!\\left[\\right]\\!\\right]", N("meaning, interpretation, truth value")),
        ("\\ulcorner{}\\urcorner", N("quotation corners, Gödel number")), ("\\blacksquare", N("end of a proof, QED")),
    )),
    (N("Forms of argument"), (
        ("\\dfrac{\\varphi\\to\\psi\\quad\\varphi}{\\psi}", N("modus ponens, affirming the antecedent")),
        ("\\dfrac{\\varphi\\to\\psi\\quad\\neg\\psi}{\\neg\\varphi}", N("modus tollens, denying the consequent")),
        ("\\dfrac{\\varphi\\to\\psi\\quad\\psi\\to\\chi}{\\varphi\\to\\chi}", N("hypothetical syllogism, chain")),
        ("\\dfrac{\\varphi\\lor\\psi\\quad\\neg\\varphi}{\\psi}", N("disjunctive syllogism")),
        ("\\dfrac{\\varphi\\quad\\psi}{\\varphi\\land\\psi}", N("introducing a conjunction")),
        ("\\dfrac{\\bot}{\\varphi}", N("ex falso: anything follows from a contradiction")),
        ("\\dfrac{\\neg\\neg\\varphi}{\\varphi}", N("double negation")), ("\\dfrac{\\varphi}{\\forall x\\,\\varphi}", N("generalization")),
        ("\\dfrac{\\varphi}{\\square\\varphi}", N("necessitation")),
        ("\\dfrac{\\Gamma\\vdash\\varphi\\quad\\Gamma,\\varphi\\vdash\\psi}{\\Gamma\\vdash\\psi}", N("cut, in a context")),
        ("\\dfrac{\\left(\\varphi,a\\right)\\quad\\left(\\varphi\\to\\psi,b\\right)}{\\left(\\psi,a\\otimes b\\right)}", N("fuzzy modus ponens, with degrees of truth")),
    )),
    (N("Modal, temporal, and epistemic logic"), (
        ("\\square", N("necessarily, always")), ("\\lozenge", N("possibly, eventually")), ("\\square_{}", N("necessarily, for an index or agent")),
        ("\\lozenge_{}", N("possibly, for an index or agent")), ("\\bigcirc", N("at the next moment")), ("\\;\\mathsf{U}\\;", N("until")),
        ("\\blacksquare", N("always in the past")), ("\\blacklozenge", N("once in the past")), ("\\left[\\right]", N("after every run of a program")),
        ("\\left\\langle\\right\\rangle", N("after some run of a program")), ("\\mathsf{K}_{}", N("somebody knows")),
        ("\\mathsf{B}_{}", N("somebody believes")), ("\\mathsf{C}_{}", N("common knowledge of a group")), ("\\mathsf{O}", N("obligatory")),
        ("\\mathsf{P}", N("permitted")), ("\\mathsf{F}", N("forbidden")), ("\\square\\!\\!\\to", N("counterfactual: if it were … it would")),
    )),
    (N("Intuitionistic, linear, and relevance logic"), (
        ("\\Vdash", N("forces")), ("\\nVdash", N("does not force")), ("\\multimap", N("linear implication")),
        ("\\otimes", N("multiplicative conjunction, tensor")), ("\\&", N("additive conjunction, with")), ("\\oplus", N("additive disjunction")),
        ("!", N("of course, as often as needed")), ("?", N("why not")), ("^{\\bot}", N("linear negation")),
        ("\\circ", N("fusion, or consistency operator")),
    )),
    (N("Many-valued and fuzzy logic"), (
        ("\\otimes", N("strong conjunction, t-norm")), ("\\oplus", N("strong disjunction, t-conorm")), ("\\odot", N("product of truth values")),
        ("\\ast", N("any t-norm")), ("\\wedge", N("weak conjunction, minimum")), ("\\vee", N("weak disjunction, maximum")),
        ("\\Rightarrow", N("residuum, fuzzy implication")), ("\\to_{}", N("implication of a certain logic")), ("\\sim", N("involutive negation")),
        ("\\triangle", N("Baaz delta, fully true")), ("\\left[0,1\\right]", N("truth values from 0 to 1")), ("\\frac{1}{2}", N("half true")),
        ("\\mu_{}\\left(\\right)", N("degree of membership")), ("\\tilde{}", N("fuzzy set")), ("\\min\\left(\\right)", N("minimum of truth values")),
        ("\\max\\left(\\right)", N("maximum of truth values")), ("\\inf_{}", N("value of “for all”, infimum")),
        ("\\sup_{}", N("value of “there is”, supremum")),
    )),
    (N("Truth functions of fuzzy logic"), (
        ("x\\otimes y=\\max\\left(0,x+y-1\\right)", N("Łukasiewicz conjunction")),
        ("x\\Rightarrow y=\\min\\left(1,1-x+y\\right)", N("Łukasiewicz implication")),
        ("x\\otimes y=\\min\\left(x,y\\right)", N("Gödel conjunction")),
        ("x\\Rightarrow y=\\begin{cases}1&x\\leq y\\\\y&x>y\\end{cases}", N("Gödel implication")),
        ("x\\otimes y=x\\cdot y", N("product conjunction")),
        ("x\\Rightarrow y=\\begin{cases}1&x\\leq y\\\\y/x&x>y\\end{cases}", N("product implication, Goguen")),
        ("\\neg x=1-x", N("standard negation")), ("x\\oplus y=\\min\\left(1,x+y\\right)", N("Łukasiewicz disjunction")),
    )),
)  # fmt: skip
PALETTES = (
    (N("Fractions"), ("\\frac{}{}", "\\tfrac{}{}", "\\sqrt{}", "\\sqrt[]{}", "\\binom{}{}", "^{}", "_{}", "_{}^{}", "\\overset{}{}", "\\underset{}{}")),
    (N("Sums"), ("\\sum_{}^{}", "\\sum_{}^{\\infty}", "\\sum_{}", "\\infty", "\\prod_{}^{}", "\\bigcup_{}^{}", "\\bigcap_{}^{}", "\\int", "\\int_{}^{}", "\\iint_{}", "\\iiint_{}", "\\oint_{}", "\\lim_{}", "\\max_{}")),
    (N("Brackets"), ("\\left(\\right)", "\\left[\\right]", "\\left\\{\\right\\}", "\\left|\\right|", "\\left\\|\\right\\|", "\\left\\langle\\right\\rangle",
                     "\\left\\lfloor\\right\\rfloor", "\\left\\lceil\\right\\rceil", "\\left\\{\\right.", "\\left.\\right|", "\\overbrace{}^{}", "\\underbrace{}_{}")),
    (N("Matrices"), ("\\begin{matrix}&\\\\&\\end{matrix}", "\\begin{pmatrix}&\\\\&\\end{pmatrix}", "\\begin{bmatrix}&\\\\&\\end{bmatrix}", "\\begin{vmatrix}&\\\\&\\end{vmatrix}",
                     "\\begin{pmatrix}&&\\\\&&\\\\&&\\end{pmatrix}", "\\begin{pmatrix}\\\\{}\\end{pmatrix}", "\\begin{cases}&\\\\&\\end{cases}", "\\begin{aligned}&\\\\&\\end{aligned}")),
    (N("Accents"), ("\\hat{}", "\\bar{}", "\\vec{}", "\\dot{}", "\\ddot{}", "\\tilde{}", "\\overline{}", "\\underline{}", "\\overrightarrow{}", "\\mathbf{A}", "\\mathrm{A}",
                               "\\mathbb{R}", "\\mathcal{A}", "\\mathfrak{A}", "\\text{Aa}", "\\,", "\\quad")),
    (N("Functions"), tuple("\\" + f for f in F.FUNCTIONS)),
    (N("Logic"), tuple(dict.fromkeys(t for _, some in LOGIC for t, _ in some))),
    (N("Greek"), ("Greek (lowercase)", "Greek (variants)", "Greek (uppercase)")),
    (N("Relations"), ("Relations", "Negated relations")),
    (N("Operators"), ("Binary operators", "Sets & logic", "Dots")),
    (N("Arrows"), ("Arrows",)),
    (N("Other"), ("Misc symbols", "Blackboard bold", "Calligraphic", "Fraktur")),
)  # fmt: skip
WIDER = {"Forms of argument": 126, "Truth functions of fuzzy logic": 156}  # these pieces are whole formulas
KINDS_OF_LOGIC = {title for title, _ in LOGIC}
SYMBOL = re.compile(r"\\[A-Za-z]+(\{\w\})?|\\.|.")
HOLLOW = {"\\mathbf{A}", "\\mathrm{A}", "\\text{Aa}"}  # shown with a letter, inserted without
NAMES = {  # of the pieces, for the search and for screen readers
    "\\frac{}{}": N("fraction"), "\\tfrac{}{}": N("small fraction"), "\\sqrt{}": N("square root"), "\\sqrt[]{}": N("nth root"), "\\binom{}{}": N("binomial coefficient"),
    "^{}": N("superscript, power, or exponent"), "_{}": N("subscript or index"), "_{}^{}": N("subscript and superscript"), "\\overset{}{}": N("something above"), "\\underset{}{}": N("something below"),
    "\\sum_{}^{}": N("sum with limits"), "\\sum_{}^{\\infty}": N("sum to infinity, infinite series"), "\\sum_{}": N("sum over"), "\\infty": N("infinity"), "\\prod_{}^{}": N("product with limits"),
    "\\bigcup_{}^{}": N("union of many"), "\\bigcap_{}^{}": N("intersection of many"), "\\int": N("integral"), "\\int_{}^{}": N("integral with limits"), "\\iint_{}": N("double integral"),
    "\\iiint_{}": N("triple integral"), "\\oint_{}": N("contour integral"), "\\lim_{}": N("limit"), "\\max_{}": N("maximum"),
    "\\left(\\right)": N("parentheses"), "\\left[\\right]": N("square brackets"), "\\left\\{\\right\\}": N("braces"), "\\left|\\right|": N("absolute value or determinant"), "\\left\\|\\right\\|": N("norm"),
    "\\left\\langle\\right\\rangle": N("angle brackets"), "\\left\\lfloor\\right\\rfloor": N("floor, rounding down"), "\\left\\lceil\\right\\rceil": N("ceiling, rounding up"),
    "\\left\\{\\right.": N("brace on the left only"), "\\left.\\right|": N("bar on the right, evaluated at"), "\\overbrace{}^{}": N("brace above"), "\\underbrace{}_{}": N("brace below"),
    "\\begin{matrix}&\\\\&\\end{matrix}": N("matrix without brackets"), "\\begin{pmatrix}&\\\\&\\end{pmatrix}": N("matrix in parentheses"), "\\begin{bmatrix}&\\\\&\\end{bmatrix}": N("matrix in square brackets"),
    "\\begin{vmatrix}&\\\\&\\end{vmatrix}": N("determinant"), "\\begin{pmatrix}&&\\\\&&\\\\&&\\end{pmatrix}": N("matrix with three rows and columns"), "\\begin{pmatrix}\\\\{}\\end{pmatrix}": N("column vector"),
    "\\begin{cases}&\\\\&\\end{cases}": N("cases"), "\\begin{aligned}&\\\\&\\end{aligned}": N("aligned lines"),
    "\\hat{}": N("hat"), "\\bar{}": N("bar"), "\\vec{}": N("vector arrow"), "\\dot{}": N("dot above, derivative"), "\\ddot{}": N("two dots above, second derivative"), "\\tilde{}": N("tilde"),
    "\\overline{}": N("line above"), "\\underline{}": N("line below"), "\\overrightarrow{}": N("long arrow above"), "\\mathbf{A}": N("bold letters"), "\\mathrm{A}": N("upright letters"),
    "\\mathbb{R}": N("blackboard letters"), "\\mathcal{A}": N("calligraphic letters"), "\\mathfrak{A}": N("Fraktur letters"), "\\text{Aa}": N("text within a formula"), "\\,": N("thin space"), "\\quad": N("wide space"),
}  # fmt: skip
TIPS = {
    "\\frac{}{}": "Ctrl+F", "\\sqrt{}": "Ctrl+R", "\\sqrt[]{}": "Ctrl+T, N", "^{}": "Ctrl+H, ^", "_{}": "Ctrl+L, _", "_{}^{}": "Ctrl+J",
    "\\sum_{}^{}": "Ctrl+T, S", "\\prod_{}^{}": "Ctrl+T, P", "\\int": "Ctrl+I", "\\int_{}^{}": "Ctrl+T, I", "\\left(\\right)": "Ctrl+9",
    "\\left[\\right]": "Ctrl+[", "\\left\\{\\right\\}": "Ctrl+{", "\\begin{pmatrix}&\\\\&\\end{pmatrix}": "Ctrl+T, M", "\\tfrac{}{}": "Ctrl+/",
}  # fmt: skip


def _inserted(tex: str) -> str:
    return re.sub(r"\{\w+\}$", "{}", tex) if tex in HOLLOW else tex


def _shown(tex: str, dialect: str) -> str:
    """What a piece is called in the source, with … for what goes into it."""
    if dialect != "typst":
        return tex.replace("{}", "{…}")
    row = F.parse(tex)
    _fill(row)
    return F.to_tex(row, dialect).replace('""', "")


def _fill(row: F.Row) -> None:
    for n in row:
        for s in n.slots:
            _fill(s) if s else s.put(0, [F.Node("sym", "…")])


class _End(QAbstractButton):
    """A gray chevron over the end of a row that goes on there."""

    WIDE = 40

    def __init__(self, way: int, colours: Colors, parent: QWidget):
        super().__init__(parent)
        self.way, self.c = way, colours
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(tr("More to the right") if way > 0 else tr("More to the left"))
        self.setToolTip(self.accessibleName())
        self._sign = icon("chevron-right" if way > 0 else "chevron-left", colours.muted, 14)

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        # The formula editor is painted like this as a popover; as a window of its own, it is as any other.
        ground = QColor(self.c.toolbar) if getattr(self.window(), "button", None) else self.window().palette().window().color()
        clear = QColor(ground)
        clear.setAlpha(0)
        fade = QLinearGradient(0, 0, self.width(), 0)
        fade.setColorAt(0 if self.way > 0 else 1, clear)
        fade.setColorAt(0.5, ground)
        fade.setColorAt(1 if self.way > 0 else 0, ground)
        p.fillRect(self.rect(), fade)
        x = self.width() - 16 if self.way > 0 else 2
        self._sign.paint(p, x, (self.height() - 14) // 2, 14, 14)
        p.end()


class TabStrip(QScrollArea):
    """Tabs in a row that scrolls, with a chevron at each end where there are more."""

    def __init__(self, tabs: QTabBar, colours: Colors, parent=None):
        super().__init__(parent)
        self.tabs = tabs
        self.setFrameShape(QScrollArea.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.NoFocus)
        self.setObjectName("tabStrip")
        self.setStyleSheet("QScrollArea#tabStrip, QScrollArea#tabStrip > QWidget { background: transparent; }")
        self.setWidget(tabs)
        self.back, self.on = _End(-1, colours, self), _End(1, colours, self)
        self._glide = QPropertyAnimation(self.horizontalScrollBar(), b"value", self)
        self._glide.setDuration(220)
        self._glide.setEasingCurve(QEasingCurve.OutCubic)
        for b in (self.back, self.on):
            b.clicked.connect(lambda _=False, b=b: self.go(self.horizontalScrollBar().value() + round(b.way * self.width() * 0.7)))
        self.horizontalScrollBar().valueChanged.connect(self._look)
        self.horizontalScrollBar().rangeChanged.connect(self._look)
        tabs.currentChanged.connect(self.show_tab)
        self.setFixedHeight(tabs.sizeHint().height())

    def go(self, to: int) -> None:
        bar = self.horizontalScrollBar()
        to = max(bar.minimum(), min(bar.maximum(), to))
        self._glide.stop()
        if motion.on():
            self._glide.setStartValue(bar.value())
            self._glide.setEndValue(to)
            self._glide.start()
        else:
            bar.setValue(to)

    def show_tab(self, index: int) -> None:
        r, at = self.tabs.tabRect(index), self.horizontalScrollBar().value()
        if r.left() - _End.WIDE < at:
            self.go(r.left() - _End.WIDE)
        elif r.right() + _End.WIDE > at + self.viewport().width():
            self.go(r.right() + _End.WIDE - self.viewport().width())

    def _look(self, *_) -> None:
        bar = self.horizontalScrollBar()
        self.back.setVisible(bar.value() > bar.minimum())
        self.on.setVisible(bar.value() < bar.maximum())

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self.tabs.resize(self.tabs.sizeHint())
        self.back.setGeometry(0, 0, _End.WIDE, self.height())
        self.on.setGeometry(self.width() - _End.WIDE, 0, _End.WIDE, self.height())
        self._look()

    def wheelEvent(self, ev):  # noqa: N802
        d = ev.pixelDelta() if not ev.pixelDelta().isNull() else ev.angleDelta() / 2
        self._glide.stop()
        bar = self.horizontalScrollBar()
        bar.setValue(bar.value() - (d.x() or d.y()))
        ev.accept()


class Palette(QWidget):
    chosen = Signal(str)

    MOST = 120  # that a search shows

    def __init__(self, colours: Colors, parent=None, dialect: str = "latex"):
        super().__init__(parent)
        self.c, self.dialect = colours, dialect
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search pieces and symbols, such as “infinity”"))
        self.search.setAccessibleName(tr("Search pieces and symbols"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._find)
        self.search.returnPressed.connect(self._first)
        self.tabs = QTabBar()
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setUsesScrollButtons(False)
        self.tabs.setElideMode(Qt.ElideNone)
        for name, _ in PALETTES:
            self.tabs.addTab(tr(name))
        self.strip = TabStrip(self.tabs, colours)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QScrollArea.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setObjectName("choices")  # its scroll bar stands out
        self.area.setFixedHeight(122)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(self.search)
        lay.addWidget(self.strip)
        lay.addWidget(self.area)
        self.tabs.currentChanged.connect(self._to_tab)
        self.tabs.tabBarClicked.connect(self._to_tab)  # also the one that is open already
        self.show_tab(0)

    def entries(self, index: int) -> list[tuple[str, str, str]]:
        """(TeX, name, package) of what a tab offers."""
        name, items = PALETTES[index]
        if name == "Logic":
            return [e for _, some in self.logic() for e in some]
        if items[0][0] in "\\^_":
            return [(t, NAMES.get(t, ""), "") for t in items]
        groups = {g["group"]: g["symbols"] for g in symbol_groups()}
        return [(s["cmd"], s.get("name") or "", s.get("package") or "") for g in items for s in groups[g] if re.fullmatch(r"\\[A-Za-z]+(\{\w\})?|\\.", s["cmd"])]

    @staticmethod
    def logic() -> list[tuple[str, list[tuple[str, str, str]]]]:
        """The same for each kind of logic. Some signs mean different things in several of them."""
        return [(title, [(t, name, ", ".join(F.packages(F.parse(t)))) for t, name in some]) for title, some in LOGIC]

    def _to_tab(self, index: int) -> None:
        if index < 0:
            return
        if self.search.text():
            self.search.blockSignals(True)
            self.search.clear()
            self.search.blockSignals(False)
        self.show_tab(index)

    def found(self, words: str) -> list[tuple[str, str, str]]:
        """What the words are about, from all tabs: by name in English or the app's language, or by TeX, or Typst. The best first."""
        wanted = words.lower().split()
        ranked: dict[str, tuple[int, tuple[str, str, str]]] = {}
        tabs = [(title, self.entries(i)) for i, (title, _) in enumerate(PALETTES) if title != "Logic"]
        for title, entries in (*tabs, *self.logic()):
            for entry in entries:
                tex, name, _ = entry
                typst = _shown(tex, "typst") if self.dialect == "typst" else ""
                said = f"{name} {tr(name) if name else ''} {tex} {typst} {f'{title} {tr(title)}' if not name or title in KINDS_OF_LOGIC else ''}".lower()
                if tex in ranked or not all(w in said for w in wanted):
                    continue
                parts = re.findall(r"\w+", said)
                exactly = words.strip().lower().lstrip("\\") in (tex.lstrip("\\").lower(), name.lower(), tr(name).lower() if name else "", typst.lower())
                ranked[tex] = (0 if exactly else 1 + sum(0 if w.lstrip("\\") in parts else 1 if any(p.startswith(w.lstrip("\\")) for p in parts) else 2 for w in wanted), entry)
        return [e for _, e in sorted(ranked.values(), key=lambda x: x[0])][: self.MOST]

    def _find(self, words: str) -> None:
        if words.strip():
            self.show_entries(self.found(words))
        else:
            self.show_tab(self.tabs.currentIndex())

    def _first(self) -> None:
        """Return takes the first of what was found."""
        found = self.found(self.search.text()) if self.search.text().strip() else []
        if found:
            self.search.clear()
            self.chosen.emit(_inserted(found[0][0]))

    def show_tab(self, index: int) -> None:
        if PALETTES[index][0] != "Logic":
            return self.show_entries(self.entries(index))
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        for title, entries in self.logic():
            head = QLabel(tr(title))
            head.setObjectName("smallNote")
            lay.addWidget(head)
            part = QWidget()
            self._lay_out(part, entries, (WIDER.get(title, 44), 46 if title in WIDER else 38))
            lay.addWidget(part)
        self.area.setWidget(page)

    def show_entries(self, entries: list[tuple[str, str, str]]) -> None:
        page = QWidget()
        self._lay_out(page, entries)
        self.area.setWidget(page)

    def _lay_out(self, page: QWidget, entries: list[tuple[str, str, str]], cell: tuple[int, int] | None = None) -> None:
        grid = QGridLayout(page)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(2)
        words = any(e[0][1:] in F.FUNCTIONS for e in entries)
        symbols = not words and all((e[0] not in NAMES or e[0] == "\\infty") and SYMBOL.fullmatch(e[0]) for e in entries)
        low = symbols or all(e[0][1:] in F.FUNCTIONS for e in entries)
        wide = 36 if symbols else 62 if words else 50
        wide, tall = cell or (wide, 34 if low else 46)
        columns = max(1, 646 // (wide + 2))
        for i, (tex, name, package) in enumerate(entries):
            b = QToolButton()
            b.setFocusPolicy(Qt.NoFocus)
            b.setAutoRaise(True)
            b.setFixedSize(wide, tall)
            b.setIconSize(QSize(wide - 4, tall - 4))
            b.setIcon(self.picture(tex, b.iconSize()))
            tip = [x for x in (tr(name) if name else "", _shown(tex, self.dialect), TIPS.get(tex, ""), tr("needs {package}", package=package) if package and self.dialect != "typst" else "") if x]
            b.setToolTip(" · ".join(tip))
            b.setAccessibleName(name or tex)
            b.clicked.connect(lambda _=False, tex=_inserted(tex): self.chosen.emit(tex))
            grid.addWidget(b, i // columns, i % columns)
        if not entries:
            nothing = QLabel(
                tr("Nothing here has that name. Typst’s names can be typed into the formula itself, with a space after them.")
                if self.dialect == "typst"
                else tr("Nothing here has that name. TeX commands can be typed into the formula itself.")
            )
            nothing.setObjectName("smallNote")
            grid.addWidget(nothing, 0, 0)
        grid.setColumnStretch(columns, 1)
        grid.setRowStretch(len(entries) // columns + 1, 1)

    def picture(self, tex: str, room: QSize) -> QIcon:
        """The piece itself, with dotted boxes for what goes into it."""
        row = F.parse("\\text{␣}" if tex in ("\\,", "\\quad") else "x" + tex if tex[0] in "^_" else tex)
        return QIcon(drawn(row, room, self.c))


def drawn(row: F.Row, room: QSize, colours: Colors, middle: bool = True) -> QPixmap:
    """A formula in the middle of a picture, or at its left edge, and smaller if there is no room for it."""
    size = 18.0
    for _ in range(6 if middle else 12):
        box = Setter(size, colours).row(row, 1.0, True)
        if box.w <= room.width() - 4 and box.up + box.down <= room.height() - 2:
            break
        size *= 0.85
    pm = QPixmap(room * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    draw: list = []
    box.walk((room.width() - box.w) / 2 if middle else 2, (room.height() + box.up - box.down) / 2, draw, [])
    for x, y, d in draw:
        d(p, x, y)
    p.end()
    return pm


# ── the archive ──


def archived(entry: dict, dialect: str) -> str:
    """The code of a saved formula, for a document in this dialect."""
    code, saved = str(entry.get("code", "")), entry.get("dialect", "latex")
    if saved == dialect:
        return code
    try:
        return F.to_tex(F.parse(code, dialect=saved), dialect)
    except (F.FormulaError, RecursionError):
        return code


class Saved(QAbstractButton):
    """A saved formula: how it looks, its code, and when it was saved."""

    WIDE, TALL = 300, 46

    def __init__(self, code: str, dialect: str, when: str, colours: Colors):
        super().__init__()
        self.c, self.code, self.when = colours, " ".join(code.split()), when
        try:
            row = F.parse(code, dialect=dialect)
        except (F.FormulaError, RecursionError):
            row = F.Row([F.Node("raw", code)])
        self.look = drawn(row, QSize(self.WIDE - 16, self.TALL), colours, False)
        self.setFixedSize(self.WIDE, self.TALL + 46)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(f"{self.code}, {when}")
        self.setToolTip(tr("Insert {formula}", formula=self.code if len(self.code) < 200 else self.code[:200] + "…"))

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.underMouse() or self.hasFocus():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(self.c.pressed if self.isDown() else self.c.hover))
            p.drawRoundedRect(QRectF(self.rect()), 8, 8)
        p.drawPixmap(6, 3, self.look)
        for family, size, colour, y, text in (
            (mono_family(), 11, self.c.text, self.TALL + 5, self.code),
            (self.font().family(), 10, self.c.muted, self.TALL + 23, self.when),
        ):
            f = QFont(family)
            f.setPixelSize(size)
            p.setFont(f)
            p.setPen(QColor(colour))
            p.drawText(QRectF(8, y, self.WIDE - 16, 17), Qt.AlignLeft | Qt.AlignVCenter, QFontMetricsF(f).elidedText(text, Qt.ElideRight, self.WIDE - 16))

    def enterEvent(self, ev):  # noqa: N802
        self.update()
        super().enterEvent(ev)

    def leaveEvent(self, ev):  # noqa: N802
        self.update()
        super().leaveEvent(ev)


class Archive(Popover):
    """Formulas that were saved for later, the last one first. They are kept in the settings, for all projects."""

    chosen = Signal(str)  # TeX or Typst, as the document has it
    MOST = 300  # pixels that the list takes

    def __init__(self, settings: Settings, dialect: str, now, colours: Colors, parent=None):
        """`now` gives the code of the formula in the editor and its dialect, or nothing if it cannot be saved."""
        super().__init__(colours, parent)
        self.s, self.dialect, self.now = settings, dialect, now
        self.b_save = QPushButton(tr("Save formula for later"))
        self.b_save.setObjectName("save")
        self.b_save.setCursor(Qt.PointingHandCursor)
        self.b_save.setStyleSheet(
            f"QPushButton#save {{ border: none; background: transparent; padding: 4px 8px; color: {colours.accent}; font-size: 13px; font-weight: 600; }}"
            f"QPushButton#save:hover, QPushButton#save:focus {{ text-decoration: underline; }} QPushButton#save:disabled {{ color: {colours.muted}; }}"
        )
        self.b_save.setEnabled(now() is not None)
        self.b_save.clicked.connect(self.save)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QScrollArea.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setObjectName("choices")  # its scroll bar stands out
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(8)
        lay.addWidget(self.b_save, 0, Qt.AlignHCenter)
        lay.addWidget(FadeLine(colours.muted))
        lay.addWidget(self.area)
        self.fill()

    def fill(self) -> None:
        page = QWidget()
        page.setObjectName("saved")
        page.setStyleSheet("QWidget#saved { background: transparent; }")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.entries: list[tuple[Saved, QToolButton]] = []
        for entry in self.s.formulas:
            code = archived(entry, self.dialect)
            b = Saved(code, self.dialect, time.strftime("%Y-%m-%d %H:%M", time.localtime(entry.get("time", 0))), self.c)
            b.clicked.connect(lambda _=False, code=code: (self.close(), self.chosen.emit(code)))
            bin_ = QToolButton()
            bin_.setAutoRaise(True)
            bin_.setIcon(icon("trash", self.c.error, 20))
            bin_.setIconSize(QSize(20, 20))
            bin_.setFixedSize(34, 34)
            bin_.setCursor(Qt.PointingHandCursor)
            bin_.setToolTip(tr("Delete this formula from the archive"))
            bin_.setAccessibleName(bin_.toolTip())
            bin_.clicked.connect(lambda _=False, entry=entry: self.remove(entry))
            line = QHBoxLayout()
            line.setSpacing(4)
            line.addWidget(b)
            line.addWidget(bin_, 0, Qt.AlignVCenter)
            lay.addLayout(line)
            self.entries.append((b, bin_))
        if not self.entries:
            none = QLabel(tr("No formulas saved yet."))
            none.setObjectName("smallNote")
            none.setAlignment(Qt.AlignCenter)
            lay.addWidget(none)
        lay.addStretch(1)
        old = self.area.takeWidget()
        if old:
            old.deleteLater()  # later: the trash can that was clicked is within
        self.area.setWidget(page)
        self.area.viewport().setAutoFillBackground(False)
        page.setAutoFillBackground(False)
        tall = min(self.MOST, len(self.entries) * (Saved.TALL + 50) - 4) if self.entries else 34
        self.area.setFixedSize(Saved.WIDE + 4 + 34 + 14, tall)

    def _again(self) -> None:
        self.s.save()
        self.fill()
        if self.isVisible():
            self.settle()

    def save(self) -> None:
        now = self.now()
        if now:
            same = {"code": now[0], "dialect": now[1]}
            self.s.formulas = [{**same, "time": int(time.time())}, *(f for f in self.s.formulas if {k: f.get(k) for k in same} != same)]
            self._again()

    def remove(self, entry: dict) -> None:
        self.s.formulas = [f for f in self.s.formulas if f is not entry]
        self._again()


# ── the window ──

KIND_NAMES = {"inline": N("At the cursor's position in-text"), "display": N("On a line of its own"), "equation": N("Numbered")}


class FormulaEditor(QDialog):
    """`target` is the editor of a TeX or Typst document: a formula at its cursor is taken up, and else a new one begins.
    A window of its own, or, after `attach`, a popover at a button until somebody detaches it."""

    ARROW = 13
    EDGE = 2.5

    def __init__(self, target, dialect: str, colours: Colors, parent=None, settings: Settings | None = None):
        super().__init__(parent)
        self.settings = settings or Settings.load()
        self.setWindowTitle(tr("Formula editor"))
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.target, self.dialect, self.c = target, dialect, colours
        self.button: QWidget | None = None  # the one it is attached to
        self._tip = 0.0
        self.detach_link = QPushButton(tr("Click here to detach as a floating window"))
        self.detach_link.setObjectName("detach")
        self.detach_link.setFlat(True)
        self.detach_link.setAutoDefault(False)
        self.detach_link.setCursor(Qt.PointingHandCursor)
        self.detach_link.setStyleSheet(
            f"QPushButton#detach {{ border: none; background: transparent; padding: 0; min-height: 0; font-size: 11px; color: {colours.muted}; text-decoration: underline; }}"
            f"QPushButton#detach:hover, QPushButton#detach:focus {{ color: {colours.text}; }}"
        )
        self.detach_link.clicked.connect(self.detach)
        self.detach_link.hide()
        cur = target.textCursor()
        self.found = F.formula_at(target.text(), target.caret(), dialect)
        typst = dialect == "typst"
        self.canvas = Canvas(colours)
        self.canvas.dialect = "typst" if typst else "latex"
        self.palette_ = Palette(colours, dialect=dialect)
        self.palette_.chosen.connect(self._insert)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setWidget(self.canvas)
        self.area.setMinimumHeight(170)
        self.tex = QPlainTextEdit()
        self.tex.setObjectName("plain")
        self.tex.setAccessibleName(tr("The formula in Typst") if typst else tr("The formula’s TeX"))
        self.tex.setPlaceholderText(tr("The formula in Typst. You can write here too.") if typst else tr("The formula’s TeX. You can write here too."))
        f = QFont(mono_family())
        f.setPixelSize(13)
        self.tex.setFont(f)
        self.tex.setFixedHeight(74)
        self.tex.setTabChangesFocus(True)
        self.note = QLabel()
        self.note.setObjectName("smallNote")
        self.note.setWordWrap(True)
        self.kind = Dropdown()
        for kind in F.KINDS.get(dialect, F.KINDS["latex"]):
            self.kind.addItem(tr(KIND_NAMES[kind]), kind)
        self.b_copy = QPushButton(tr("Copy Typst") if typst else tr("Copy TeX"))
        self.b_ok = QPushButton(tr("Update") if self.found else tr("Insert"))
        self.b_ok.setDefault(True)
        self.b_close = QPushButton(tr("Close"))
        self.b_archive = QPushButton(tr("Archive"))
        self.b_archive.setToolTip(tr("Save this formula for later, or take one that was saved"))
        self.grid_bar = QHBoxLayout()
        self.grid_bar.setSpacing(6)
        for text, what in ((N("Add row"), "+row"), (N("Add column"), "+col"), (N("Remove row"), "-row"), (N("Remove column"), "-col")):
            b = QPushButton(tr(text))
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, what=what: (self.canvas.grid(what), self.canvas.setFocus()))
            self.grid_bar.addWidget(b)
        self.grid_bar.addStretch(1)
        self.grid_box = QWidget()
        self.grid_bar.setContentsMargins(0, 0, 0, 0)
        self.grid_box.setLayout(self.grid_bar)
        self.palette_.tabs.currentChanged.connect(self._tab)
        self._tab(0)
        where = QLabel(tr("Where is this formula going to go?"))
        where.setObjectName("smallNote")
        where.setBuddy(self.kind)
        self.kind.setAccessibleName(where.text())
        going = QVBoxLayout()
        going.setSpacing(4)
        going.addWidget(where)
        going.addWidget(self.kind)
        below = QHBoxLayout()
        below.addLayout(going)
        below.addStretch(1)
        for b in (self.b_copy, self.b_close, self.b_archive, self.b_ok):
            b.setAutoDefault(False)
            below.addWidget(b, 0, Qt.AlignBottom)
        alike = (self.b_close, self.b_archive, self.b_ok)
        for b in alike:
            b.ensurePolished()
        wide = max(b.sizeHint().width() for b in alike) + 8  # one of them is bold
        for b in alike:
            b.setFixedWidth(wide)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        lay.addWidget(self.detach_link, 0, Qt.AlignHCenter)
        lay.addWidget(self.palette_)
        lay.addWidget(self.grid_box)
        lay.addWidget(self.area, 1)
        lay.addWidget(self.tex)
        lay.addWidget(self.note)
        lay.addLayout(below)
        self.resize(700, 620)

        self.lines = bool(self.found and self.found.lines)
        body = self.found.body.strip() if self.found else _selected(cur, dialect)
        kind = self.found.kind if self.found else "display" if not cur.block().text().strip() else "inline"
        if self.kind.findData(kind) < 0:  # align and the like stay what they are
            self.kind.addItem(kind, kind)
        self.kind.setCurrentIndex(self.kind.findData(kind))
        self.kind.setEnabled(not self.lines)
        self._busy = False
        self._body = body
        self.tex.setPlainText(body)
        self._from_tex(first=True)
        self._size_up()
        self.canvas.changed.connect(self._from_canvas)
        self.canvas.left.connect(self.close)
        self.canvas.accepted.connect(self.accept)
        self.tex.textChanged.connect(self._from_tex)
        self.kind.currentIndexChanged.connect(self._size_up)
        self.b_copy.clicked.connect(self._copy)
        self.b_close.clicked.connect(self.close)
        self.b_ok.clicked.connect(self.accept)
        self.b_archive.clicked.connect(self._archive)
        target.destroyed.connect(self.close)
        self.canvas.setFocus()

    # ── the popover ──

    def attach(self, button: QWidget) -> None:
        """Show it below `button`. A click elsewhere does not close it: a formula would be lost too easily."""
        self.button = button
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet("FormulaEditor { background: transparent; }")
        self.layout().setContentsMargins(18, self.ARROW + 10, 18, 16)
        self.detach_link.show()
        button.window().installEventFilter(self)
        self._place()
        fade_in(self)
        self.show()
        self.activateWindow()
        self.canvas.setFocus()

    def _place(self) -> None:
        button = self.button
        area = button.screen().availableGeometry()
        tip = button.mapToGlobal(QPoint(button.width() // 2, button.height() - 2))
        self.resize(min(700, area.width() - 16), max(self.minimumSizeHint().height(), min(640, area.bottom() - tip.y() - 8)))
        x = max(area.left() + 8, min(tip.x() - self.width() // 2, area.right() - 8 - self.width()))
        self._tip = min(max(tip.x() - x, 30), self.width() - 30)
        self.move(x, min(tip.y(), max(area.top(), area.bottom() - self.height())))
        self.update()

    def detach(self) -> None:
        """Into a window that can be moved away from what it covers."""
        if not self.button:
            return
        self.button.window().removeEventFilter(self)
        self.button = None
        at = self.pos()
        self.hide()
        self.setWindowFlags(Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, False)
        self.setAttribute(Qt.WA_NoSystemBackground, False)
        self.setStyleSheet("")
        self.layout().setContentsMargins(16, 14, 16, 14)
        self.detach_link.hide()
        self.move(at + QPoint(24, 48))
        self.show()
        self.activateWindow()
        self.canvas.setFocus()

    def eventFilter(self, obj, ev):  # noqa: N802
        if self.button and self.isVisible() and ev.type() in (QEvent.Move, QEvent.Resize) and obj is self.button.window():
            self._place()
        return super().eventFilter(obj, ev)

    def done(self, result: int) -> None:
        if self.button:
            self.button.window().removeEventFilter(self)
            self.button = None
        super().done(result)

    def paintEvent(self, ev):  # noqa: N802
        if not self.button:
            return super().paintEvent(ev)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(self.c.toolbar))
        p.setPen(QPen(QColor(self.c.faint), self.EDGE, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(outline(self.size(), BELOW, self._tip, self.ARROW, 10, self.EDGE))

    def _tab(self, index: int) -> None:
        self.grid_box.setVisible(PALETTES[index][0] == "Matrices")

    def _size_up(self, *_) -> None:
        self.canvas.big = self.kind.currentData() != "inline"
        self.canvas.lay()

    def _insert(self, tex: str) -> None:
        self.canvas.commit()
        if tex in ("^{}", "_{}"):
            self.canvas.script(tex[0])
        else:
            self.canvas.insert_tex(tex)
        self.canvas.setFocus()

    def _from_canvas(self) -> None:
        self._busy = True
        self.tex.setPlainText(F.to_tex(self.canvas.root, self.dialect))
        self._busy = False
        self._judge(True)

    def _from_tex(self, first: bool = False) -> None:
        if self._busy:
            return
        try:
            root = F.parse(self.tex.toPlainText(), self.lines, self.dialect)
        except (F.FormulaError, RecursionError):
            self._judge(False)
            return
        self.canvas.set_formula(root, keep=not first)
        self._judge(True)

    def _judge(self, whole: bool) -> None:
        """What is to be said about the TeX."""
        self.b_ok.setEnabled(whole and bool(self.tex.toPlainText().strip()))
        if not whole:
            self.note.setText(tr("This is not complete yet: a brace, a bracket, or an argument is missing."))
            return
        need = F.packages(self.canvas.root) if self.dialect == "latex" else []
        self.note.setText(tr("Needs in the preamble: {packages}", packages=", ".join(need)) if need else "")

    def _to_keep(self) -> tuple[str, str] | None:
        """The formula for the archive: complete by itself, also if it is the inside of an align."""
        self.canvas.commit()
        code = self.tex.toPlainText().strip()
        if not code or not self.b_ok.isEnabled():
            return None
        if self.dialect == "typst":
            return code, "typst"
        root = copy.deepcopy(self.canvas.root)
        if len(root) == 1 and root[0].kind == "matrix" and not root[0].tex:
            root[0].tex = "aligned"
        elif self.dialect == "latex":
            return code, "latex"
        return F.to_tex(root), "latex"

    def _archive(self) -> None:
        archive = Archive(self.settings, self.dialect, self._to_keep, self.c, self)
        archive.chosen.connect(self._take)
        archive.show_at(self.b_archive)

    def _take(self, code: str) -> None:
        self.canvas.commit()
        self.canvas.insert_tex(code, self.dialect)
        self.activateWindow()
        self.canvas.setFocus()

    def _copy(self) -> None:
        self.canvas.commit()
        QGuiApplication.clipboard().setText(self.tex.toPlainText())

    def accept(self) -> None:
        """Into the document. A formula that was there is replaced, if it is still the same."""
        self.canvas.commit()
        tex, kind = self.tex.toPlainText().strip(), self.kind.currentData()
        if not self.b_ok.isEnabled():
            return
        ed = self.target
        text = ed.text()
        old = self.found
        if old and F.formula_at(text, old.inner[0], self.dialect) is not None and text[old.inner[0] : old.inner[1]] == old.body:
            if kind != old.kind:
                ed.replace_range(old.start, old.end, F.wrap(tex, kind, self.dialect))
            elif tex != old.body.strip():
                a = old.inner[0] + len(old.body) - len(old.body.lstrip())
                ed.replace_range(a, old.inner[1] - (len(old.body) - len(old.body.rstrip())), tex)
        else:
            new = F.wrap(tex, kind, self.dialect)
            line = ed.textCursor().block().text()
            if kind != "inline" and line.strip():
                new = "\n" + new + "\n"
            ed.textCursor().insertText(new)
        window = self.parent()
        if self.dialect == "latex" and window is not None:
            window.need_packages(ed, F.packages(self.canvas.root))
        super().accept()
        ed.setFocus()


def _selected(cur, dialect: str) -> str:
    """The selection, if it could be a formula: it is replaced then."""
    text = cur.selectedText().replace("\u2029", "\n").strip()
    if not text or len(text) > 2000:
        return ""
    try:
        F.parse(text, dialect=dialect)
    except (F.FormulaError, RecursionError):
        return ""
    return text
