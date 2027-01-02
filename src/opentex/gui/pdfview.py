"""PDF viewer: continuous pages, zoom, SyncTeX highlights, and double-click inverse search.

Pages are rendered lazily by PyMuPDF (preferred) or Qt's QtPdf (fallback when
PyMuPDF is missing). The document is loaded from memory, so the compiler can
overwrite the file on Windows, and reloading keeps the scroll position.
"""

from __future__ import annotations

import difflib
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from opentex.core.i18n import tr

from .bounce import bounce
from .cogs import Cogs
from .pdftext import PageText, wanted
from .pinch import Pinch
from .shade import Shades
from .theme import STRIP
from .widgets import Menu, ShortLabel, icon


class _Renderer:
    """Minimal interface over PyMuPDF / QtPdf.

    PyMuPDF is preferred; QtPdf is used where PyMuPDF is missing (Nix on Linux
    ships PySide6 with QtPdf instead). OPENTEX_PDF_BACKEND=qtpdf|pymupdf forces one.
    """

    def __init__(self, data: bytes, prefer: str | None = None):
        self._texts: dict[int, PageText] = {}
        self._signs: dict[int, tuple[str, str]] = {}
        self.kind = ""
        self._doc = None
        order = [prefer or os.environ.get("OPENTEX_PDF_BACKEND") or "pymupdf", "pymupdf", "qtpdf"]
        errors = []
        for kind in dict.fromkeys(order):
            try:
                getattr(self, "_open_" + kind)(data)
                self.kind = kind
                return
            except ImportError as e:
                errors.append(f"{kind}: {e}")
        raise ImportError(tr("No PDF renderer available (install PyMuPDF): ") + "; ".join(errors))

    def _open_pymupdf(self, data: bytes) -> None:
        import pymupdf  # type: ignore

        self._doc = pymupdf.open(stream=data, filetype="pdf")
        self._sizes = [(p.rect.width, p.rect.height) for p in self._doc]

    def _open_qtpdf(self, data: bytes) -> None:
        from PySide6.QtCore import QBuffer, QByteArray, QEventLoop, QTimer
        from PySide6.QtPdf import QPdfDocument

        self._bytes = QByteArray(data)
        self._buf = QBuffer(self._bytes)
        self._buf.open(QBuffer.ReadOnly)
        doc = QPdfDocument()
        doc.load(self._buf)
        if doc.status() == QPdfDocument.Status.Loading:
            loop = QEventLoop()
            doc.statusChanged.connect(lambda st: loop.quit() if st != QPdfDocument.Status.Loading else None)
            QTimer.singleShot(10000, loop.quit)
            loop.exec()
        if doc.status() != QPdfDocument.Status.Ready:
            raise RuntimeError(tr("QtPdf could not open the PDF ({error})", error=doc.error()))
        self._doc = doc
        self._sizes = [(doc.pagePointSize(i).width(), doc.pagePointSize(i).height()) for i in range(doc.pageCount())]

    @property
    def page_count(self) -> int:
        return len(self._sizes)

    def page_size(self, i: int) -> tuple[float, float]:
        return self._sizes[i]

    def render(self, i: int, scale: float) -> QImage:
        if self.kind == "pymupdf":
            import pymupdf  # type: ignore

            pix = self._doc[i].get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            pixels = pix.samples  # QImage only borrows them: they have to outlive the copy
            img = QImage(pixels, pix.width, pix.height, pix.stride, QImage.Format_RGB888)
            return img.copy()
        w, h = self._sizes[i]
        page = self._doc.render(i, QSize(int(w * scale), int(h * scale)))
        # QtPdf leaves the page transparent; PDF viewers show paper as white.
        img = QImage(page.size(), QImage.Format_RGB32)
        img.fill(QColor("white"))
        p = QPainter(img)
        p.drawImage(0, 0, page)
        p.end()
        return img

    def lines(self, i: int) -> list[tuple[float, float, float, float]]:
        """Where the lines of text are: left, top, right, bottom, from the top of the page."""
        if self.kind == "pymupdf":
            found = [ln["bbox"] for b in self._doc[i].get_text("dict")["blocks"] for ln in b.get("lines", ())]
        else:
            rects = [poly.boundingRect() for poly in self._doc.getAllText(i).bounds()]
            found = [(r.left(), r.top(), r.right(), r.bottom()) for r in rects]
        rows: list[list[tuple]] = []  # what is at the same height
        for piece in sorted(found, key=lambda r: r[1] + r[3]):
            middle = (piece[1] + piece[3]) / 2
            if rows and any(p[1] < middle < p[3] for p in rows[-1]):
                rows[-1].append(piece)
            else:
                rows.append([piece])
        lines: list[list[float]] = []
        for row in rows:  # pieces of one line, such as those of a formula, belong together; two columns do not
            start = len(lines)
            for x0, y0, x1, y1 in sorted(row):
                if len(lines) > start and x0 - lines[-1][2] < 40:
                    last = lines[-1]
                    lines[-1] = [last[0], min(last[1], y0), max(last[2], x1), max(last[3], y1)]
                else:
                    lines.append([x0, y0, x1, y1])
        return [tuple(r) for r in lines]

    def words(self, i: int) -> list[tuple[float, float, float, float, str]]:
        """The words of a page and where they are, in reading order."""
        if self.kind == "pymupdf":
            return [tuple(w[:5]) for w in self._doc[i].get_text("words")]
        out = []
        text = self._doc.getAllText(i).text()
        for m in re.finditer(r"\S+", text):
            r = self._doc.getSelectionAtIndex(i, m.start(), len(m[0])).boundingRectangle()
            out.append((r.left(), r.top(), r.right(), r.bottom(), m[0]))
        return out

    def chars(self, i: int) -> list[tuple[float, float, float, float, str, int]]:
        """Each sign of a page with its place and the number of its line"""
        out = []
        if self.kind == "pymupdf":
            line = 0
            for block in self._doc[i].get_text("rawdict")["blocks"]:
                for row in block.get("lines", ()):
                    line += 1
                    high = row["bbox"]
                    for span in row["spans"]:
                        for c in span["chars"]:
                            x0, y0, x1, y1 = c["bbox"]
                            out.append((x0, max(y0, high[1]), x1, min(y1, high[3]), c["c"], line))
            return out
        text = self._doc.getAllText(i).text()
        line, last = 0, None
        for n, c in enumerate(text):
            if c in "\r\n":
                last = None
                continue
            r = self._doc.getSelectionAtIndex(i, n, 1).boundingRectangle()
            if last is None or abs(r.center().y() - last) > r.height() > 0:
                line += 1
            if r.height() > 0:
                last = r.center().y()
            out.append((r.left(), r.top(), r.right(), r.bottom(), c, line))
        return out

    def page_text(self, i: int) -> PageText:
        found = self._texts.pop(i, None) or PageText(self.chars(i))
        self._texts[i] = found  # the latest at the end
        self._signs[i] = found.signs
        if len(self._texts) > TEXTS:
            del self._texts[next(iter(self._texts))]
        return found

    def has(self, i: int, what: list[str], case: bool) -> bool:
        """Whether one of these passages is on a page. Of pages seen before, only the signs are still known, which is enough for this."""
        if i not in self._signs:
            self.page_text(i)
        said = self._signs[i][0 if case else 1]
        return any(want in said for w in what if (want := wanted(w, case)))

    def plain(self, i: int) -> str:
        return self._doc[i].get_text().rstrip()

    def text(self) -> str:
        if self.kind == "pymupdf":
            return "\n".join(p.get_text() for p in self._doc)
        return ""


FOUND = "#ffcf33"  # as with a marker pen


@dataclass
class Mark:
    """A coloured place on a page, in PDF points."""

    page: int  # 1-based
    rect: QRectF
    colour: str
    name: str = ""  # shown when the mouse is over it
    strong: bool = True


def differences(old: _Renderer, new: _Renderer) -> tuple[list[tuple[int, QRectF]], list[tuple[int, QRectF]]]:
    """The words that are only in the old and only in the new PDF, as (page, place), joined line by line."""
    a, b = ([(i + 1, w) for i in range(d.page_count) for w in d.words(i)] for d in (old, new))
    x, y = [w[4] for _p, w in a], [w[4] for _p, w in b]
    start = 0
    while start < min(len(x), len(y)) and x[start] == y[start]:
        start += 1
    end = 0
    while end < min(len(x), len(y)) - start and x[-1 - end] == y[-1 - end]:
        end += 1
    x, y = x[start : len(x) - end], y[start : len(y) - end]
    match = difflib.SequenceMatcher(None, x, y, autojunk=len(x) * len(y) > 4_000_000)
    out: tuple[list, list] = ([], [])
    for kind, i1, i2, j1, j2 in match.get_opcodes():
        if kind == "equal":
            continue
        for words, first, last, into in ((a, i1, i2, out[0]), (b, j1, j2, out[1])):
            for page, (x0, y0, x1, y1, _word) in words[start + first : start + last]:
                rect = QRectF(x0, y0, x1 - x0, y1 - y0)
                before = into[-1] if into else None
                if before and before[0] == page and abs(before[1].top() - y0) < 2 and 0 <= x0 - before[1].right() < 12:
                    into[-1] = (page, before[1].united(rect))
                else:
                    into.append((page, rect))
    return out


def pdf_backend_available() -> str | None:
    try:
        import pymupdf  # noqa: F401  # type: ignore

        return "pymupdf"
    except ImportError:
        pass
    try:
        from PySide6 import QtPdf  # noqa: F401

        return "qtpdf"
    except ImportError:
        return None


TEXTS = 200  # pages whose text stays known, with the place of each sign
PICTURES = 12  # pages that stay rendered
HIGHEST = 16_000_000  # pixels: a widget can have 16,777,215


class _Page(QWidget):
    double_clicked = Signal(int, float, float)  # page (1-based), x, y in PDF points

    def __init__(self, view: "PdfView", index: int):
        super().__init__()
        self.view = view
        self.index = index
        self._empty()
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def _empty(self) -> None:
        self._img: QImage | None = None
        self._img_scale = 0.0
        self.highlights: list[QRectF] = []
        self.marks: list[Mark] = []
        self.hits: list[tuple[QRectF, bool]] = []  # what was searched for, and whether it is the current one
        self.notes: list[tuple[QRectF, str]] = []  # passages that have a comment or are highlighted, and by whom

    def renew(self) -> None:
        """The same page of another PDF"""
        self._empty()
        self.setFixedSize(self.sizeHint())
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        w, h = self.view.renderer.page_size(self.index)
        s = self.view.zoom * self.view.base_scale
        return QSize(int(w * s), int(h * s))

    def invalidate(self) -> None:
        if not self.view.pinch.active:
            self._img = None
        self.setFixedSize(self.sizeHint())
        self.update()

    def prepare(self) -> bool:
        """Render the page if that is still to be done."""
        scale = self.view.zoom * self.view.base_scale * self.devicePixelRatioF()
        if self._img is not None and abs(self._img_scale - scale) <= 1e-6:
            return False
        if self._img is not None and self.view.pinch.active:
            return False  # it is stretched until the fingers rest: rendering would not keep up with them
        self._img = self.view.renderer.render(self.index, scale)
        self._img.setDevicePixelRatio(self.devicePixelRatioF())
        self._img_scale = scale
        self.view.drawn(self)
        return True

    def paintEvent(self, ev):  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("white"))
        scale = self.view.zoom * self.view.base_scale
        self.prepare()
        if self.view.pinch.active:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(QRectF(self.rect()), self._img, QRectF(self._img.rect()))
        else:
            p.drawImage(0, 0, self._img)
        if self.highlights:
            col = QColor(self.view.accent)
            col.setAlpha(70)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            for r in self.highlights:
                p.drawRoundedRect(QRectF(r.x() * scale - 2, r.y() * scale - 2, r.width() * scale + 4, r.height() * scale + 4), 3, 3)

        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        chosen = self.view.chosen_on(self.index)
        for rects, colour, strength in (
            ([r for r, _ in self.notes], self.view.accent, 60), (chosen, self.view.accent, 80),
            ([r for r, now in self.hits if not now], FOUND, 90), ([r for r, now in self.hits if now], FOUND, 190),
        ):  # fmt: skip
            col = QColor(colour)
            col.setAlpha(strength)
            p.setBrush(col)
            p.setCompositionMode(QPainter.CompositionMode_Multiply)
            for r in rects:
                p.drawRoundedRect(self.on_screen(r), 2, 2)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        for m in self.marks:
            col = QColor(m.colour)
            place = self._place(m)
            col.setAlpha(105 if m.strong else 38)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(place, 3, 3)
            if m.strong:  # pale colours on white paper need an edge
                p.fillRect(QRectF(place.left() + 1, place.bottom() - 1.5, place.width() - 2, 1.5), QColor(m.colour))

    def on_screen(self, r: QRectF) -> QRectF:
        scale = self.view.zoom * self.view.base_scale
        return QRectF(r.x() * scale - 1, r.y() * scale, r.width() * scale + 2, r.height() * scale)

    def _place(self, m: Mark) -> QRectF:
        scale = self.view.zoom * self.view.base_scale
        r = m.rect
        return QRectF(r.x() * scale - 2, r.y() * scale - 1, r.width() * scale + 4, r.height() * scale + 2)

    def tip_at(self, at: QPoint) -> tuple[str, QRect]:
        for m in sorted(self.marks, key=lambda m: not m.strong):
            place = self._place(m).adjusted(-3, -3, 3, 3)
            if m.name and place.contains(QPointF(at)):
                return m.name, place.toAlignedRect()
        for r, name in self.notes:
            if name and self.on_screen(r).contains(QPointF(at)):
                return name, self.on_screen(r).toAlignedRect()
        return "", QRect()

    # ── the mouse ──

    def _point(self, ev) -> tuple[float, float]:
        scale = self.view.zoom * self.view.base_scale
        pos = ev.position() if hasattr(ev, "position") else QPointF(ev.pos())
        return pos.x() / scale, pos.y() / scale

    def mousePressEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton:
            self.view.begin_choice(self.index, *self._point(ev), bool(ev.modifiers() & Qt.ShiftModifier))
            return
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):  # noqa: N802
        if ev.buttons() & Qt.LeftButton:
            self.view.stretch_choice(ev.globalPosition().toPoint() if hasattr(ev, "globalPosition") else ev.globalPos())
        else:
            self.setCursor(Qt.IBeamCursor if self.view.renderer.page_text(self.index).over(*self._point(ev)) else Qt.ArrowCursor)

    def contextMenuEvent(self, ev):  # noqa: N802
        self.view.show_menu(ev.globalPos())

    def copy(self) -> None:
        self.view.copy()

    def selectAll(self) -> None:  # noqa: N802
        self.view.choose_all()

    def mouseDoubleClickEvent(self, ev):  # noqa: N802
        scale = self.view.zoom * self.view.base_scale
        pos = ev.position() if hasattr(ev, "position") else QPointF(ev.pos())
        self.double_clicked.emit(self.index + 1, pos.x() / scale, pos.y() / scale)


class PdfView(QWidget):
    inverse_search = Signal(int, float, float)
    scrolled = Signal()  # the vertical scroll position changed
    chosen = Signal(str, str)  # what is to happen with the selected text ("comment", "highlight"), and the text
    resettled = Signal()  # the pages have another size, or there are new ones

    def __init__(self, parent=None, colors=None, accent: str = "#7c3aed"):
        super().__init__(parent)
        self.setObjectName("pdfPane")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.colors = colors
        self.accent = colors.accent if colors else accent
        self.renderer: _Renderer | None = None
        self.choice: tuple[tuple[int, int], tuple[int, int]] | None = None  # from where to where: page (from 0), sign
        self.zoom = 1.0
        self.base_scale = 1.0  # points → logical pixels (screen dpi / 72)
        self.fit_width = True
        self.pages: list[_Page] = []
        self._search: tuple = ([], False, None, False, [], [])  # what is searched for, where that is still to be done, and what was found
        self._searching = QTimer(self, singleShot=True, interval=1, timeout=self._search_on)
        self._pictures: list[_Page] = []  # those that are rendered, the latest at the end
        self.path: Path | None = None
        self.settling = False
        self._settled = QTimer(self, singleShot=True, interval=60, timeout=self._resettle)
        # The next pages are rendered while nothing moves, so that scrolling to them does not stall.
        self._ahead = QTimer(self, singleShot=True, interval=90, timeout=self._render_ahead)

        barw = QWidget()
        barw.setObjectName("pdfBar")
        barw.setAttribute(Qt.WA_StyledBackground, True)
        bar = QHBoxLayout(barw)
        barw.setFixedHeight(STRIP + 1)
        bar.setContentsMargins(0, 4, 8, 4)
        bar.setSpacing(2)
        self.buttons: dict[str, QToolButton] = {}

        def button(name: str, tip: str, fn) -> QToolButton:
            b = QToolButton()
            b.setToolTip(tip)
            b.setIconSize(QSize(17, 17))
            b.clicked.connect(fn)
            self.buttons[name] = b
            return b

        # The layout switch sits over the divider, so the bar keeps its left end free.
        self._left_gap = QWidget()
        bar.addWidget(self._left_gap)
        bar.addStretch(1)
        bar.addWidget(button("chevron-left", tr("Previous page"), lambda: self.go_to_page(self.current_page() - 1)))
        self.info = ShortLabel(tr("No PDF yet · compile with Ctrl+Enter"))
        self.info.setAlignment(Qt.AlignCenter)
        bar.addWidget(self.info)
        bar.addWidget(button("chevron-right", tr("Next page"), lambda: self.go_to_page(self.current_page() + 1)))
        bar.addStretch(1)
        bar.addWidget(button("zoom-out", tr("Zoom out"), lambda: self.set_zoom(self.zoom / 1.15)))
        bar.addWidget(button("zoom-in", tr("Zoom in"), lambda: self.set_zoom(self.zoom * 1.15)))
        bar.addWidget(button("fit-width", tr("Fit width"), self.fit_to_width))
        self._bar = barw

        self.container = QWidget()
        self.vbox = QVBoxLayout(self.container)
        self.vbox.setSpacing(12)
        self.vbox.setContentsMargins(12, 12, 12, 12)
        self.vbox.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.container)
        self.scroll.setWidgetResizable(True)
        self.scroll.setAlignment(Qt.AlignHCenter)
        self.shades = Shades(self.scroll)
        self.pinch = Pinch(self.scroll)
        self.pinch.zoomed.connect(lambda by, at: self.zoom_at(self.zoom * by, at))
        self.pinch.ended.connect(self._sharpen)
        self.pinch.tapped.connect(self.unzoom_at)
        self.scroll.verticalScrollBar().valueChanged.connect(self._update_info)
        self.scroll.verticalScrollBar().valueChanged.connect(lambda _v: (self._ahead.start(), self.scrolled.emit()))

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._bar)
        lay.addWidget(self.scroll, 1)
        self.busy = False  # something is being compiled
        self.cogs: Cogs | None = Cogs(colors, self) if colors else None
        if self.cogs:
            self.cogs.hide()
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.viewport().setAutoFillBackground(False)
        self.container.setAutoFillBackground(False)
        if colors:
            self.apply_colors(colors)
        self._clear_timer = QTimer(self, singleShot=True, interval=2500, timeout=self._clear_highlights)

    def reserve_left(self, width: int) -> None:
        """Keep the first `width` pixels of the bar free for the layout switch."""
        self._left_gap.setFixedWidth(max(0, width))

    # ── while there is no PDF yet ──

    def set_busy(self, on: bool, progress=None) -> None:
        """`progress()` tells how much is done, from 0 to 1."""
        self.busy = on
        if self.cogs and progress:
            self.cogs.value = progress
        self._show_cogs()

    def _show_cogs(self) -> None:
        if self.cogs:
            self.cogs.setGeometry(0, STRIP + 1, self.width(), max(0, self.height() - STRIP - 1))
            self.cogs.setVisible(self.busy and not self.pages)

    # ── loading ──

    def load(self, path: Path) -> bool:
        try:
            data = Path(path).read_bytes()
        except OSError as e:
            self.info.setText(tr("Could not open PDF: {error}", error=e))
            return False
        self.path = Path(path)
        return self.show_data(data)

    def show_data(self, data: bytes) -> bool:
        try:
            renderer = _Renderer(data)
        except Exception as e:  # noqa: BLE001 - any broken/partial PDF
            self.info.setText(tr("Could not open PDF: {error}", error=e))
            return False
        if renderer.page_count == 0:
            return False
        vbar = self.scroll.verticalScrollBar()
        frac = vbar.value() / max(1, vbar.maximum()) if self.renderer else 0.0
        self.renderer = renderer
        self.choice = None
        self.base_scale = self.logicalDpiX() / 72.0
        self._pictures = []
        self._searching.stop()
        self._unsettle()
        self.container.hide()  # thousands of pages come quicker to what is hidden
        self._drop_pages(renderer.page_count)
        for p in self.pages:  # most often, there are as many as before, and to exchange thousands takes seconds
            p.renew()
        for i in range(len(self.pages), renderer.page_count):
            pg = _Page(self, i)
            pg.double_clicked.connect(self._double_clicked)
            pg.setFixedSize(pg.sizeHint())
            self.vbox.addWidget(pg, 0, Qt.AlignHCenter)
            self.pages.append(pg)
        self.container.show()
        self._put()  # before they are painted: where all are in the same place, each would be rendered
        if self.fit_width:
            QTimer.singleShot(0, self, self.fit_to_width)
        self._show_cogs()
        QTimer.singleShot(30, self, lambda: vbar.setValue(int(frac * vbar.maximum())))
        self._update_info()
        return True

    def _drop_pages(self, keep: int = 0) -> None:
        """All but the first ones"""
        for p in self.pages[keep:]:
            p.setParent(None)
            p.deleteLater()
        del self.pages[keep:]

    def _unsettle(self) -> None:
        """Until the pages have their new places, a change of the scroll position is not the user's."""
        self.settling = True
        self._settled.start()

    def _resettle(self) -> None:
        self.settling = False
        self._ahead.start()
        self.resettled.emit()

    def _render_ahead(self) -> None:
        if not self.pages or not self.isVisible() or self.pinch.active:
            return
        now = self.current_page() - 1
        for i in (now, now + 1, now - 1, now + 2):
            if 0 <= i < len(self.pages) and self.pages[i].prepare():
                self._ahead.start(15)  # one at a time, or the window would not answer
                return

    def clear(self) -> None:
        self._drop_pages()
        self._pictures = []
        self._searching.stop()
        self.renderer = None
        self.info.setText(tr("No PDF yet · compile with Ctrl+Enter"))
        self._show_cogs()

    # ── zoom ──

    def set_zoom(self, z: float, keep_fit: bool = False) -> None:
        if not self.renderer:
            return
        self.fit_width = keep_fit
        self._unsettle()
        vbar = self.scroll.verticalScrollBar()
        frac = vbar.value() / max(1, vbar.maximum())
        self.zoom = self._most(z)
        for p in self.pages:
            p.invalidate()
        self._put()  # otherwise, all pages from the old place to the new one are rendered, and none of them is looked at
        vbar.setValue(int(frac * vbar.maximum()))
        self._update_info()

    def zoom_at(self, z: float, at: QPointF) -> None:
        """Zoom around a place in the viewport: what is there stays there."""
        if not self.pages:
            return
        self.fit_width = False
        self._unsettle()
        bars = self.scroll.horizontalScrollBar(), self.scroll.verticalScrollBar()
        x, y = at.x() + bars[0].value(), at.y() + bars[1].value()
        page = min(self.pages, key=lambda p: max(p.y() - y, y - p.y() - p.height(), 0))
        before = self.zoom
        self.zoom = self._most(z)
        by = self.zoom / before
        dx, dy = (x - page.x()) * by, (y - page.y()) * by
        for p in self.pages:
            p.invalidate()
        self._put()
        bars[0].setValue(round(page.x() + dx - at.x()))
        bars[1].setValue(round(page.y() + dy - at.y()))
        self._update_info()

    def _put(self) -> None:
        """The pages take their new places now, and not in a moment."""
        self.vbox.activate()
        for w in (self.container, self.scroll):
            QApplication.sendEvent(w, QEvent(QEvent.LayoutRequest))

    def _most(self, z: float) -> float:
        """As much of a zoom as there is room for: with thousands of pages, they would be higher than anything can be for Qt"""
        high = sum(self.renderer.page_size(i)[1] for i in range(self.renderer.page_count)) * self.base_scale if self.renderer else 0
        room = HIGHEST - 24 - 12 * len(self.pages)
        return max(0.02, min(max(0.2, min(6.0, z)), room / high if high else 6.0))

    def drawn(self, page: _Page) -> None:
        """This page has its picture. Of those out of sight, only the last few keep theirs: each takes megabytes."""
        self._pictures = [p for p in self._pictures if p is not page and p._img is not None] + [page]
        for p in self._pictures[:-PICTURES]:
            if p.visibleRegion().isEmpty():
                p._img = None

    def _sharpen(self) -> None:
        for p in self.pages:
            p.invalidate()
        self._ahead.start()

    def fit_to_width(self) -> None:
        if not self.renderer:
            return
        self.set_zoom(self._fit(), keep_fit=True)

    def _fit(self) -> float:
        w = max(self.renderer.page_size(i)[0] for i in range(self.renderer.page_count))
        avail = self.scroll.width() - 24 - self.scroll.verticalScrollBar().sizeHint().width()
        return self._most(avail / (w * self.base_scale))

    def unzoom_at(self, at: QPointF) -> None:
        """As wide as the window again, with what is at this place still in sight."""
        if self.pages:
            self.zoom_at(self._fit(), at)
            self.fit_width = True

    def _double_clicked(self, page: int, x: float, y: float) -> None:
        """Back to the width of the window if it was zoomed, else to the source of what was clicked."""
        if self.fit_width or abs(self.zoom / self._fit() - 1) < 0.01:
            self.inverse_search.emit(page, x, y)
            return
        pg, scale = self.pages[page - 1], self.zoom * self.base_scale
        self.unzoom_at(QPointF(pg.mapTo(self.scroll.viewport(), QPoint(round(x * scale), round(y * scale)))))

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._show_cogs()
        if self.fit_width and self.renderer:
            QTimer.singleShot(0, self, self.fit_to_width)

    # ── selecting text ──

    def _span(self) -> tuple[tuple[int, int], tuple[int, int]] | None:
        return (min(self.choice), max(self.choice)) if self.choice and self.choice[0] != self.choice[1] else None

    def chosen_on(self, page: int) -> list[QRectF]:
        span = self._span()
        if not span or not span[0][0] <= page <= span[1][0]:
            return []
        text = self.renderer.page_text(page)
        return text.rects(span[0][1] if page == span[0][0] else 0, span[1][1] if page == span[1][0] else len(text.chars))

    def begin_choice(self, page: int, x: float, y: float, further: bool) -> None:
        at = self.renderer.page_text(page).at(x, y)
        had = self.choice
        if at is None:
            self.choice = None
        else:
            self.choice = (had[0], (page, at)) if further and had else ((page, at), (page, at))
        self._repaint(had)

    def stretch_choice(self, where: QPoint) -> None:
        """To the sign under the mouse, which may have got to another page"""
        if not self.choice:
            return
        y = self.scroll.viewport().mapFromGlobal(where).y()
        if y < 0 or y > self.scroll.viewport().height():  # go on beyond the edge
            bar = self.scroll.verticalScrollBar()
            bar.setValue(bar.value() + (y if y < 0 else y - self.scroll.viewport().height()) // 2)
        scale = self.zoom * self.base_scale
        best = min(self.pages, key=lambda p: max(0, p.mapToGlobal(QPoint()).y() - where.y(), where.y() - p.mapToGlobal(QPoint(0, p.height())).y()))
        at = best.mapFromGlobal(where)
        n = self.renderer.page_text(best.index).at(at.x() / scale, at.y() / scale)
        if n is not None and self.choice[1] != (best.index, n):
            had = self.choice
            self.choice = (self.choice[0], (best.index, n))
            self._repaint(had)

    def _repaint(self, had) -> None:
        pages = {p for c in (had, self.choice) if c for p in range(min(c)[0], max(c)[0] + 1)}
        for p in pages:
            self.pages[p].update()

    def choose_all(self) -> None:
        if self.renderer and self.pages:
            last = len(self.pages) - 1
            had, self.choice = self.choice, ((0, 0), (last, len(self.renderer.page_text(last).chars)))
            self._repaint(had)

    def chosen_text(self) -> str:
        span = self._span()
        if not span:
            return ""
        (p0, a), (p1, b) = span
        if p1 - p0 > TEXTS and self.renderer.kind == "pymupdf":  # quicker, for so many
            first, last = self.renderer.page_text(p0), self.renderer.page_text(p1)
            return "\n".join([first.text(a, len(first.chars)), *(self.renderer.plain(p) for p in range(p0 + 1, p1)), last.text(0, b)])
        texts = [self.renderer.page_text(p) for p in range(p0, p1 + 1)]
        return "\n".join(t.text(a if n == 0 else 0, b if n == len(texts) - 1 else len(t.chars)) for n, t in enumerate(texts)).strip()

    def chosen_place(self) -> list[tuple[int, float, float]]:
        """Where the selection begins and ends: page (from 1), x, y"""
        span = self._span()
        if not span:
            return []
        (p0, a), (p1, b) = span
        first, last = self.renderer.page_text(p0).chars[a : a + 1], self.renderer.page_text(p1).chars[max(0, b - 1) : b]
        return [(p + 1, (c[0] + c[2]) / 2, (c[1] + c[3]) / 2) for p, its in ((p0, first), (p1, last)) for c in its]

    def copy(self) -> None:
        if text := self.chosen_text():
            QGuiApplication.clipboard().setText(text)

    def show_menu(self, at: QPoint) -> None:
        menu = Menu(self)
        some = bool(self._span())
        entries = [
            (tr("Copy"), self.copy, some), (tr("Select All"), self.choose_all, True), None,
            (tr("Highlight"), lambda: self.chosen.emit("highlight", self.chosen_text()), some),
            (tr("Comment…"), lambda: self.chosen.emit("comment", self.chosen_text()), some),
        ]  # fmt: skip
        for e in entries:
            if e is None:
                menu.addSeparator()
            else:
                menu.addAction(e[0], e[1]).setEnabled(e[2])
        menu.exec(at)
        menu.deleteLater()

    # ── what is searched for, and what has comments ──

    def find(self, what: list[str], case: bool = False, near: tuple[int, float] | None = None, show: bool = True) -> int:
        """Mark all places where one of these passages is printed. `near`: page (from 1) and height of the current one."""
        self._searching.stop()
        if not self.renderer:
            return 0
        pages = list(range(len(self.pages))) if what else []
        at = near[0] - 1 if near else 0
        self._search = (what, case, near, show, pages[at:] + pages[:at], [])
        return self._search_on(0.25)

    def _search_on(self, most: float = 0.02) -> int:
        """Page after page, and not all of a long document at once"""
        what, case, near, show, pages, found = self._search
        until = time.perf_counter() + most
        while pages and len(found) <= 2000:
            if time.perf_counter() > until:
                self._searching.start()
                return len(found)
            i = pages.pop(0)
            if self.renderer.has(i, what, case):
                text = self.renderer.page_text(i)
                found += [(i, text.rects(a, b)) for a, b in sorted({span for w in what for span in text.find(w, case)})]
        found.sort(key=lambda f: f[0])
        now = min(range(len(found)), key=lambda n: abs((found[n][0] + 1 - near[0]) * 2000 + found[n][1][0].center().y() - near[1]), default=None) if near else None
        on: dict[int, list] = {}
        for n, (i, rects) in enumerate(found):
            on.setdefault(i, []).extend((r, n == now) for r in rects)
        for p in self.pages:
            hits = on.get(p.index, [])
            if hits != p.hits:
                p.hits = hits
                p.update()
        if now is not None and show:
            page, rects = found[now]
            to = self.scroll_to_show(Mark(page + 1, rects[0], ""))
            if to is not None:
                self.scroll.verticalScrollBar().setValue(to)
            pg = self.pages[page]
            bounce(pg, pg.on_screen(rects[0]).toAlignedRect(), FOUND)
        return len(found)

    def set_notes(self, notes: list[tuple[int, str, str]]) -> None:
        """Passages to highlight: near which page (from 1), what is printed there, and who did it"""
        places: dict[int, list[tuple[QRectF, str]]] = {}
        for page, what, who in notes if self.renderer else ():
            for i in sorted(range(max(0, page - 2), min(len(self.pages), page + 1)), key=lambda i: abs(i + 1 - page)):
                text = self.renderer.page_text(i)
                if spans := text.find(what, True):
                    places.setdefault(i, []).extend((r, who) for r in text.rects(*spans[0]))
                    break
        for p in self.pages:
            if p.notes != places.get(p.index, []):
                p.notes = places.get(p.index, [])
                p.update()

    # ── SyncTeX ──

    def show_boxes(self, boxes) -> None:
        """Scroll to and flash SyncTeX boxes (objects with page, x, y, width, height)."""
        if not boxes or not self.pages:
            return
        self._clear_highlights()
        for b in boxes:
            if 1 <= b.page <= len(self.pages):
                self.pages[b.page - 1].highlights.append(QRectF(b.x, b.y, max(b.width, 4), max(b.height, 6)))
        first = boxes[0]
        if 1 <= first.page <= len(self.pages):
            pg = self.pages[first.page - 1]
            scale = self.zoom * self.base_scale
            y = pg.y() + int(first.y * scale) - self.scroll.viewport().height() // 3
            self.scroll.verticalScrollBar().setValue(max(0, y))
        for p in self.pages:
            p.update()
        self._clear_timer.start()

    def set_marks(self, marks: list[Mark]) -> None:
        """Places that stay marked until the next call."""
        for i, p in enumerate(self.pages):
            mine = [m for m in marks if m.page == i + 1]
            if mine != p.marks:
                p.marks = mine
                p.update()

    def scroll_to_show(self, mark: Mark) -> int | None:
        """Where the scroll bar has to be to have a mark in view; None if it is."""
        if not 1 <= mark.page <= len(self.pages):
            return None
        top = self.pixel(mark.page, mark.rect.top())
        bar, high = self.scroll.verticalScrollBar(), self.scroll.viewport().height()
        margin = min(48, high // 6)
        if bar.value() + margin <= top <= bar.value() + high - margin - mark.rect.height() * self.zoom * self.base_scale:
            return None
        return int(max(bar.minimum(), min(bar.maximum(), top - high * 0.4)))

    def _clear_highlights(self) -> None:
        for p in self.pages:
            if p.highlights:
                p.highlights = []
                p.update()

    def apply_colors(self, colors) -> None:
        self.colors = colors
        self.accent = colors.accent
        if self.cogs:
            self.cogs.c = colors
            self.cogs.update()
        for name, b in self.buttons.items():
            b.setIcon(icon(name, colors.muted))
        self.scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")

    # ── positions in PDF points, for linked scrolling ──

    def point_at(self, fraction: float) -> tuple[int, float, float] | None:
        """(page, x, y) in PDF points at `fraction` of the viewport's height, mid-page."""
        if not self.pages:
            return None
        y = self.scroll.verticalScrollBar().value() + self.scroll.viewport().height() * fraction
        scale = self.zoom * self.base_scale
        best = min(range(len(self.pages)), key=lambda i: 0 if self.pages[i].y() <= y < self.pages[i].y() + self.pages[i].height()
                   else min(abs(y - self.pages[i].y()), abs(y - self.pages[i].y() - self.pages[i].height())))  # fmt: skip
        pg = self.pages[best]
        py = max(0.0, min(pg.height(), y - pg.y())) / scale
        return best + 1, pg.width() / 2 / scale, py

    def pixel(self, page: int, y: float) -> float:
        """Where `y` (PDF points) on `page` is from the top of all pages, in pixels."""
        pg = self.pages[max(1, min(len(self.pages), page)) - 1]
        return pg.y() + y * self.zoom * self.base_scale

    def scroll_to_point(self, page: int, y: float, fraction: float) -> None:
        """Scroll so that `y` (PDF points) on `page` sits at `fraction` of the viewport's height."""
        if not (1 <= page <= len(self.pages)):
            return
        pg = self.pages[page - 1]
        scale = self.zoom * self.base_scale
        value = pg.y() + y * scale - self.scroll.viewport().height() * fraction
        bar = self.scroll.verticalScrollBar()
        bar.setValue(int(max(bar.minimum(), min(bar.maximum(), value))))

    def go_to_page(self, n: int) -> None:
        if not self.pages:
            return
        n = max(1, min(len(self.pages), n))
        self.scroll.verticalScrollBar().setValue(self.pages[n - 1].y() - 12)

    def current_page(self) -> int:
        y = self.scroll.verticalScrollBar().value() + self.scroll.viewport().height() // 3
        for i, p in enumerate(self.pages):
            if p.y() + p.height() >= y:
                return i + 1
        return len(self.pages)

    def _update_info(self) -> None:
        if not self.renderer:
            return
        self.info.setText(
            tr(
                "{current_page} of {page_count}  ·  {zoom}%",
                current_page=self.current_page(),
                page_count=self.renderer.page_count,
                zoom=round(self.zoom * 100),
            )
        )
