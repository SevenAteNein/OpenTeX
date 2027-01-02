"""The project popover under the sliders button: engine, format, citations, and permissions."""

from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSequentialAnimationGroup,
    QSize,
    Qt,
    QTimer,
    QUrl,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from opentex.core.compiler import CODE, which
from opentex.core.i18n import N, tr
from opentex.core.project import LATEX, Project
from opentex.core.scripts import scripts_dir, scripts_supported
from opentex.core.settings import LIVE, Settings
from opentex.core.translate import FAMILY, needs_translation

from .about_tools import InfoDot
from .bubble import ABOVE, BELOW, RIGHT, SHADE, draw, room, shape, trim
from .motion import fade_in
from .theme import Colors, display_family, mono_family
from .widgets import Dropdown, FadeLine, Menu

ENGINE_NAMES = {"pdflatex": "pdfTeX", "xelatex": "XeTeX", "lualatex": "LuaTeX", "etex": "e-TeX", "omega": "Omega", "tectonic": "Tectonic"}
FORMAT_NAMES = {
    "latex": "LaTeX",
    "amslatex": "AMS-LaTeX",
    "revtex": "REVTeX",
    "plain": "Plain TeX",
    "context": "ConTeXt",
    "typst": "Typst",
    "texmacs": "GNU TeXmacs",
}
DOT = 22  # an "i" and the space before it
BIB_NAMES = {"auto": N("automatic"), "biber": "biber", "bibtex": "BibTeX", "none": N("none")}


class CrossBox(QAbstractButton):
    """A check box that is ticked with a cross."""

    def __init__(self, on: bool, colours: Colors, name: str):
        super().__init__()
        self.c = colours
        self.setCheckable(True)
        self.setChecked(on)
        self.setFixedSize(26, 26)
        self.setAccessibleName(name)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(1.0 if self.isEnabled() else 0.4)
        p.setPen(QPen(QColor(self.c.accent), 1.5) if self.hasFocus() else Qt.NoPen)
        p.setBrush(QColor(self.c.pressed if self.underMouse() else self.c.hover))
        p.drawRoundedRect(QRectF(1, 1, 24, 24), 6, 6)
        if self.isChecked():
            p.setPen(QPen(QColor(self.c.text), 2, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(8, 8), QPointF(18, 18))
            p.drawLine(QPointF(18, 8), QPointF(8, 18))


def pass_on(popup: QWidget, at: QPoint, own: QWidget | None) -> None:
    """A click beside an open popover closes it, and is also one on the button of the toolbar that it met."""
    popup.setAttribute(Qt.WA_NoMouseReplay)  # some systems would repeat the click by themselves
    win = own.window() if own else None
    w = win.childAt(win.mapFromGlobal(at)) if win else None
    while w and not isinstance(w, QToolButton):
        w = w.parentWidget()
    popup.close()
    if w and w is not own and w.isEnabled():
        # While its window goes, the app counts as inactive for a moment, and Qt closes what opens then.
        QTimer.singleShot(40, w.click)


class Popover(QWidget):
    """A small window that points at the button it belongs to."""

    ARROW = 13
    EDGE = 2.5

    def __init__(self, colours: Colors, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setObjectName("popover")
        self.c = colours
        self._tip = 0.0
        self._side = BELOW
        self._button: QWidget | None = None
        self._shaded = False  # there is room for the shadow

    def show_below(self, button: QWidget) -> None:
        if self.layout() and not self._shaded:
            self._shaded = True
            m, r = self.layout().contentsMargins(), room(BELOW)
            self.layout().setContentsMargins(m.left() + r[0], m.top() + r[1], m.right() + r[2], m.bottom() + r[3])
            if 0 < self.minimumWidth() == self.maximumWidth():
                self.setFixedWidth(self.minimumWidth() + 2 * SHADE)
        self.adjustSize()
        tip = button.mapToGlobal(QPoint(button.width() // 2, button.height() - 2))
        area = button.screen().availableGeometry()
        win = button.window().frameGeometry()
        right = min(area.right(), win.right()) - 8 + SHADE
        x = max(area.left() + 8 - SHADE, min(tip.x() - self.width() // 2, right - self.width()))
        self._tip = min(max(tip.x() - x, 30 + SHADE), self.width() - 30 - SHADE)
        self.move(x, tip.y())
        fade_in(self)
        self.show()

    def show_at(self, button: QWidget) -> None:
        """Below the button or above it, wherever there is room."""
        self._button, self._inner = button, self.layout().contentsMargins()
        self.settle()
        fade_in(self)
        self.show()

    def settle(self) -> None:
        """Again at its button, after it has grown or shrunk."""
        a, m = self.ARROW, self._inner
        button = QRect(self._button.mapToGlobal(QPoint(0, 0)), self._button.size())
        self.layout().activate()
        bare = QSize(0, 0) if self.layout().contentsMargins() == m else QSize(2 * SHADE, a + SHADE)
        inner = self.layout().totalSizeHint() - bare
        area = self._button.screen().availableGeometry().adjusted(8, 8, -8, -8)
        below = button.bottom() + inner.height() + a <= area.bottom() or button.top() - area.top() < area.bottom() - button.bottom()
        self._side = BELOW if below else ABOVE
        r = room(self._side)
        self.layout().setContentsMargins(m.left() + r[0], m.top() + r[1] + a * below, m.right() + r[2], m.bottom() + r[3] + a * (not below))
        self.layout().activate()
        self.setFixedSize(inner + QSize(2 * SHADE, a + SHADE))
        tip = button.center().x()
        x = max(area.left() - SHADE, min(tip - self.width() // 2, area.right() + SHADE - self.width()))
        self._tip = min(max(tip - x, 30 + SHADE), self.width() - 30 - SHADE)
        self.move(x, button.bottom() - 1 if below else button.top() + 1 - self.height())
        self.update()

    def paintEvent(self, _ev):  # noqa: N802
        path = shape(self.size(), self._side, self._tip, self.ARROW, 10, self.EDGE)
        trim(self, path)
        draw(QPainter(self), path, self.c.toolbar, self.c.faint, self.EDGE, self.c.dark)


class PopMenu(Menu):
    """A menu in the shape of the popovers: under the middle of its button, and pointing at it."""

    side = BELOW

    def __init__(self, button: QWidget, colours: Colors):
        super().__init__(button)
        self.c, self.button, self._tip = colours, button, 0.0
        self.setAttribute(Qt.WA_DeleteOnClose)
        left, top, right, end = room(self.side)
        self.setContentsMargins(left + Popover.ARROW * (self.side != BELOW), top + Popover.ARROW * (self.side == BELOW), right, end)
        self.setStyleSheet(
            f"Menu {{ background: {colours.toolbar}; border: 2px solid {colours.faint}; border-radius: 10px; padding: 6px; }}"
            "PopMenu { background: transparent; border: none; padding: 8px; }"
        )

    def show_below(self) -> None:
        b = self.button
        tip = b.mapToGlobal(QPoint(b.width() // 2, b.height() - 2))
        area = b.screen().availableGeometry()
        size = self.sizeHint()
        fade_in(self)
        self.popup(QPoint(max(area.left() + 8, min(tip.x() - size.width() // 2, area.right() - 8 - size.width())), tip.y()))
        self._tip = min(max(tip.x() - self.x(), 24 + SHADE), self.width() - 24 - SHADE)
        if isinstance(b, QToolButton):
            b.setDown(True)
            self.aboutToHide.connect(lambda: b.setDown(False))

    def paintEvent(self, ev):  # noqa: N802
        path = shape(self.size(), self.side, self._tip, Popover.ARROW, 10, Popover.EDGE)
        trim(self, path)
        p = QPainter(self)
        draw(p, path, self.c.toolbar, self.c.faint, Popover.EDGE, self.c.dark)
        p.end()
        super().paintEvent(ev)

    def outside(self, at: QPoint) -> None:
        pass_on(self, at, self.button)


class SideMenu(PopMenu):
    """The same on the right of what it is for."""

    side = RIGHT

    def show_beside(self, at: QPoint) -> None:
        """It points at this place on the screen, from the right."""
        area = self.button.screen().availableGeometry()
        size = self.sizeHint()
        fade_in(self)
        self.popup(QPoint(min(at.x(), area.right() - 8 - size.width()), max(area.top() + 8, min(at.y() - size.height() // 2, area.bottom() - 8 - size.height()))))
        self._tip = min(max(at.y() - self.y(), 24 + SHADE), self.height() - 24 - SHADE)


class ProjectPopover(Popover):
    """Changes apply at once; `changed` follows each. Another kind of document needs a translation, which
    `format_wanted` asks for."""

    WIDE = 356
    changed = Signal()
    format_wanted = Signal(str)
    class_wanted = Signal(str)  # another kind of LaTeX: the document class may not fit

    def __init__(self, project: Project, settings: Settings, colours: Colors, sharing: bool = False, parent=None):
        super().__init__(colours, parent)
        self.p, self.s = project, settings
        m = project.meta
        c = colours
        self.setStyleSheet(
            f"QLabel {{ color: {c.text}; font-family: '{display_family()}'; }}"
            f"QLabel#title {{ font-size: 14px; }} QLabel#option {{ font-size: 12px; }} QLabel#note {{ font-size: 10px; color: {c.muted}; }}"
            f"QComboBox {{ background: {c.hover}; border: 1px solid transparent; border-radius: 6px; padding: 2px 9px; min-width: 80px;"
            f" font-family: '{mono_family()}'; font-size: 12px; }} QComboBox:focus {{ border-color: {c.accent}; }}"
            f"QComboBox:disabled {{ color: {c.faint}; }}"
            "QComboBox::drop-down { width: 0; border: none; }"
            f"QPushButton {{ background: {c.accent}; color: {c.on_accent}; border: none; border-radius: 8px; padding: 2px 12px;"
            f" font-family: '{display_family()}'; font-size: 11px; }} QPushButton:disabled {{ background: {c.hover}; color: {c.muted}; }}"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, self.ARROW + 18, 20, 20)
        lay.setSpacing(12)

        self.engine = self._combo(ENGINE_NAMES, "tectonic" if m.backend == "tectonic" else m.engine)
        self.format = self._combo(FORMAT_NAMES, m.format)
        self.bib = self._combo(BIB_NAMES, m.bib_tool)
        heads = QVBoxLayout()
        heads.setSpacing(0)
        lay.addLayout(heads)
        # The TeX distribution folds away for documents that are not TeX.
        self.fold = QWidget()
        self._titles: list[tuple[QWidget, QComboBox]] = []
        for text, box in (
            (tr("Document format:"), self.format),
            (tr("TeX distribution:"), self.engine),
            (tr("Citation engine:"), self.bib),
        ):
            holder = self.fold if box is self.engine else QWidget()
            column = QVBoxLayout(holder)
            column.setContentsMargins(0, 0 if box is self.format else 9, 0, 0)
            column.setSpacing(9)
            heads.addWidget(holder)
            row = QHBoxLayout()
            lab = QLabel(text)
            lab.setObjectName("title")
            box.setAccessibleName(text.rstrip(":"))
            row.setSpacing(0)
            title = QWidget()
            beside = QHBoxLayout(title)
            beside.setContentsMargins(0, 0, 0, 0)
            beside.addWidget(lab)
            row.addWidget(title, 1)
            row.addWidget(box, 1)  # with the dot, as wide as the title: the boxes begin in the middle
            row.addSpacing(DOT - 16)
            row.addWidget(InfoDot(text.rstrip(":"), c, box.currentData), 0, Qt.AlignVCenter)
            self._titles.append((title, box))
            column.addLayout(row)
            box.currentIndexChanged.connect(self._choose_format if box is self.format else self._apply)
        magic = project.effective_engine()
        if magic != m.engine:
            self.fold.layout().addWidget(
                self._label(
                    tr(
                        "The main file’s <tt>% !TEX program</tt> comment asks for {magic}; that wins.", magic=ENGINE_NAMES.get(magic, magic)
                    ),
                    "note",
                )
            )
        lay.addWidget(FadeLine(c.muted))

        mono = f"<nobr><span style=\"font-family:'{mono_family()}'\">%s</span></nobr>"
        granted = settings.permitted(project.root)
        self.auto = CrossBox(settings.auto_compile, c, tr("Automatically compile following edits"))
        self.live = CrossBox(settings.live_compile, c, tr("Use live compilation when available"))
        self.hide_temp = CrossBox(m.hide_temp, c, tr("Hide temporary files inside a .tmp folder"))
        self.shell = CrossBox("shell" in granted, c, tr("Permit the use of --shell-escape and \\write18"))
        self.r = CrossBox("r" in granted, c, tr("Compile embedded R code"))
        self.sympy = CrossBox("sympy" in granted, c, tr("Compile embedded SageMath and SymPy-compliant Python code"))
        self.scribble = CrossBox("scribble" in granted, c, tr("Compile embedded Scribble(/Racket) code"))
        self.maple = CrossBox("maple" in granted, c, tr("Compile embedded Maple code"))
        self.wolfram = CrossBox("wolfram" in granted, c, tr("Compile embedded Wolfram Mathematica code"))
        self.scripts = CrossBox("scripts" in granted, c, tr("Permit custom *nix bash scripts"))
        warn = tr("This can potentially leave your system’s shell open to compromise!")
        if sharing:
            warn = tr("Off while co-working: the others can edit this document.")
        choices = (
            (self.auto, tr("Automatically compile following edits?"), None),
            (self.live, tr("Use live compilation when available?"), None),
            (self.hide_temp, tr("Hide temporary files inside a {mono} folder?", mono=mono % ".tmp"), None),
            (self.r, tr("Compile embedded R&nbsp;code?"), tr("Off while co-working.") if sharing else None),
            (self.sympy, tr("Compile embedded SageMath and SymPy-compliant Python&nbsp;code?"), tr("Off while co-working.") if sharing else None),
            (self.scribble, tr("Compile embedded Scribble(/Racket) code?"), tr("Off while co-working.") if sharing else None),
            (self.maple, tr("Compile embedded Maple&nbsp;code?"), tr("Off while co-working.") if sharing else None),
            (self.wolfram, tr("Compile embedded Wolfram Mathematica&nbsp;code?"), tr("Off while co-working.") if sharing else None),
            (
                self.shell,
                tr("Permit the use of {mono} and {mono2}?", mono=mono % "--shell-escape", mono2=mono % (chr(92) + "write18")),
                warn,
            ),
            (self.scripts, tr("Permit custom *nix bash&nbsp;scripts?"), None),
        )
        self._options: list[QLabel] = []
        self._entries: list[QWidget] = []
        column = QVBoxLayout()
        column.setSpacing(12)
        for box, text, note in choices:
            cell = QVBoxLayout()
            cell.setSpacing(3)
            for words, kind in ((text, "option"), (note, "note")):
                if words:
                    self._options.append(lab := self._label(words, kind))
                    cell.addWidget(lab)
            if box is self.scripts:
                self.b_scripts = QPushButton(tr("Open scripts folder"))
                self.b_scripts.setCursor(Qt.PointingHandCursor)
                self.b_scripts.clicked.connect(self._open_scripts)
                cell.addSpacing(3)
                cell.addWidget(self.b_scripts, 0, Qt.AlignLeft)
            cell.insertStretch(0, 1)  # one line of text is beside the middle of its box
            cell.addStretch(1)
            self._entries.append(entry := QWidget())
            row = QHBoxLayout(entry)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(10)
            row.addWidget(box, 0, Qt.AlignTop)
            row.addLayout(cell, 1)
            column.addWidget(entry)
            box.toggled.connect(self._apply)
        self.live.setToolTip(
            tr("Compiles while you type, if a run takes no more than {seconds} seconds. Otherwise it waits for a pause.", seconds=LIVE)
        )
        lay.addLayout(column)
        for w in (self.scripts, self.b_scripts):
            w.setEnabled(scripts_supported())
        self._halve()
        self._sharing = sharing
        self._veil = QGraphicsOpacityEffect(self.fold)
        self._veil.setEnabled(False)
        self.fold.setGraphicsEffect(self._veil)
        self._folding = None
        self._only_for_tex(m.format)
        self.fold.setVisible(FAMILY[m.format] == "tex")

    def _only_for_tex(self, fmt: str) -> None:
        tex = FAMILY[fmt] == "tex"
        for box, fits, on in (
            (self.bib, tex, True),
            (self.shell, tex or fmt == "context", not self._sharing),
            (self.r, tex, not self._sharing),
            *((box, fmt in LATEX, not self._sharing) for box in (self.sympy, self.scribble, self.maple, self.wolfram)),
        ):
            box.setEnabled(fits and on)
            box.setToolTip("" if fits else tr("Only for LaTeX documents") if tex else tr("Only for TeX documents"))
        # Omega cannot read today's LaTeX, unless some distribution still has a format for it.
        omega = self.engine.findData("omega")
        fits = fmt == "plain" or bool(which("lamed"))
        self.engine.model().item(omega).setEnabled(fits)
        self.engine.setItemData(omega, "" if fits else tr("Only for Plain TeX documents"), Qt.ToolTipRole)
        if not fits and tex and self.engine.currentIndex() == omega:
            self.engine.setCurrentIndex(0)

    def _choose_format(self, *_):
        fmt = self.format.currentData()
        if not needs_translation(self.p, fmt):
            self.p.meta.format = fmt
            self.show_format(fmt)
            self._apply()
            if fmt in LATEX:
                self.class_wanted.emit(fmt)
            return
        if "texmacs" in (fmt, self.p.meta.format):
            self.close()  # a question follows
        else:
            self.show_format(fmt)
        self.format_wanted.emit(fmt)

    def show_format(self, fmt: str) -> None:
        """Fade the TeX distribution out and move up what is below it, or the reverse."""
        self._only_for_tex(fmt)
        show = FAMILY[fmt] == "tex"
        if show != self.fold.isHidden():
            return
        if self._folding:
            self._folding.stop()
        self.fold.setMinimumHeight(0)
        self.fold.setMaximumHeight(16777215)
        self.fold.show()
        full = self.fold.sizeHint().height()
        self._veil.setEnabled(True)
        self._veil.setOpacity(0.0 if show else 1.0)
        fade = QVariantAnimation(self, duration=110, startValue=0.0 if show else 1.0, endValue=1.0 if show else 0.0)
        fade.valueChanged.connect(self._veil.setOpacity)
        move = QVariantAnimation(self, duration=150, startValue=0 if show else full, endValue=full if show else 0)
        move.setEasingCurve(QEasingCurve.InOutCubic)
        move.valueChanged.connect(self._fold_to)
        self._folding = QSequentialAnimationGroup(self)
        for step in (move, fade) if show else (fade, move):
            self._folding.addAnimation(step)
        if show:
            self._fold_to(0)
        self._folding.finished.connect(lambda: self._folded(show))
        self._folding.start()

    def _fold_to(self, height: int) -> None:
        self.fold.setFixedHeight(height)
        self.layout().activate()
        self.adjustSize()

    def _folded(self, shown: bool) -> None:
        self._veil.setEnabled(False)
        self.fold.setMinimumHeight(0)
        self.fold.setMaximumHeight(16777215)
        self.fold.setVisible(shown)
        self.layout().activate()
        self.adjustSize()

    def _halve(self) -> None:
        """The boxes begin in the middle. The window is wider where the words are longer: another language, or a wide font."""
        half = (self.WIDE - 40) // 2
        for title, _ in self._titles:
            for part in title.children():
                if isinstance(part, QWidget):
                    part.ensurePolished()
            title.layout().invalidate()
            half = max(half, title.layout().sizeHint().width() + 8)
        for title, box in self._titles:
            title.setFixedWidth(half)
            box.setFixedWidth(half - DOT)
        self.setFixedWidth(2 * half + 40 + 2 * SHADE * self._shaded)
        for lab in self._options:  # a wrapped text has its height from its width
            lab.setFixedWidth(2 * half - 26 - 10)
            lab.setMinimumHeight(0)  # else the answer would not be less than last time
            lab.setFixedHeight(lab.heightForWidth(lab.width()))
        for entry in self._entries:
            entry.layout().invalidate()
            entry.setFixedHeight(entry.layout().totalSizeHint().height())

    def showEvent(self, ev):  # noqa: N802
        self._halve()  # again: some systems only know the font's real width now
        self.layout().activate()
        self.adjustSize()
        super().showEvent(ev)

    @staticmethod
    def _label(text: str, kind: str) -> QLabel:
        lab = QLabel(text)
        lab.setObjectName(kind)
        lab.setWordWrap(True)
        lab.setTextFormat(Qt.RichText)
        return lab

    @staticmethod
    def _combo(names: dict[str, str], current: str) -> QComboBox:
        box = Dropdown()
        for key, name in names.items():
            box.addItem(tr(name), key)
        box.setCurrentIndex(max(0, box.findData(current)))
        return box

    def _apply(self, *_):
        m = self.p.meta
        engine = self.engine.currentData()
        if engine == "tectonic":
            m.backend = "tectonic"
        else:
            m.engine = engine
            if m.backend == "tectonic":
                m.backend = "auto"
        m.bib_tool = self.bib.currentData()
        m.hide_temp = self.hide_temp.isChecked()
        self.p.save_meta()
        for what in ("shell", "scripts", *CODE):
            self.s.permit(self.p.root, what, getattr(self, what).isChecked())
        self.s.auto_compile, self.s.live_compile = self.auto.isChecked(), self.live.isChecked()
        self.s.save()
        self.changed.emit()

    def _open_scripts(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(scripts_dir(create=True))))
        self.close()
