"""The guided walkthrough: everything is dark but what a step is about, and a popover with a long point says what that is.

It runs in a small practice project, so that nobody's own document is touched."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPainterPath, QPen, QRegion, QTextCursor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from opentex.core.i18n import language, tr
from opentex.core.project import Project, create_project

from . import motion, sheet
from .bubble import ABOVE, BELOW, LEFT, RIGHT, draw
from .dashboard import FAMILIAR, NEW
from .texsetup import has_tex

POINT, SHORT, WIDE = 64, 26, 340  # how long the popover's point is, or where there is less room; how wide its text is
MARGIN, RADIUS = 16, 12
BABEL = {"de": "ngerman"}  # of the practice documents


@dataclass
class Step:
    title: str
    text: str
    target: Callable[[], QRect | None] | None = None  # in the window; None: the popover is in the middle
    side: str = BELOW  # of the target, where the popover goes if there is room
    before: Callable[[], None] | None = None
    use: bool = False  # the target can be used meanwhile
    inside: bool = True  # needs the practice project
    action: str = ""  # instead of “Next”
    then: Callable[[], None] | None = None  # when one goes on


def practice(projects_dir: str | Path) -> Project:
    """The project for it: the one from the last time, or a new one"""
    name = tr("First steps")
    there = Path(projects_dir) / name
    if (there / "main.tex").is_file():
        return Project(there)
    p = create_project(projects_dir, name, "blank")
    folder = resources.files("opentex") / "data" / "tour"
    text = folder / f"practice.{language()}.tex"
    (p.root / "main.tex").write_text((text if text.is_file() else folder / "practice.tex").read_text(encoding="utf-8"), encoding="utf-8")
    if text.is_file() and (babel := BABEL.get(language())):
        layout = p.root / "formatting.tex"
        more = f"\\IfFileExists{{{babel}.ldf}}{{\\usepackage[{babel}]{{babel}}}}{{}}\n"  # a small TeX may lack it, and this must not fail
        layout.write_text(layout.read_text(encoding="utf-8").rstrip("\n") + "\n" + more, encoding="utf-8")
    return p


def keys(action) -> str:
    return action.shortcut().toString(QKeySequence.NativeText)


class Tour(QWidget):
    ended = Signal()

    def __init__(self, window, level: str = ""):
        """`level`: NEW or FAMILIAR; without one, it asks first."""
        super().__init__(window)
        self.w = window
        self.ws = None  # the practice project's
        self.was = str(window.workspace.project.root) if window.workspace else ""  # opened again at the end
        self.level = level
        self.at = -1
        self.steps: list[Step] = []
        self.hole, self.goal = QRectF(), QRectF()
        self.side, self.tip = "", QPointF()
        self.over = False
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)

        self.card = QWidget(self)
        self.title = QLabel()
        self.title.setObjectName("h2")
        self.title.setWordWrap(True)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.count = QLabel()
        self.count.setObjectName("muted")
        self.b_end = QPushButton(tr("End"))
        self.b_end.setToolTip(tr("End the walkthrough (Esc)"))
        self.b_end.setObjectName("plain")
        self.b_end.clicked.connect(lambda: self.end())
        self.b_back = QPushButton(tr("Back"))
        self.b_back.clicked.connect(lambda: self.go(-1))
        self.b_next = QPushButton(tr("Next"))
        self.b_next.setObjectName("primary")
        self.b_next.clicked.connect(lambda: self.go(1))
        self.choices = QWidget()
        col = QVBoxLayout(self.choices)
        col.setContentsMargins(0, 4, 0, 0)
        col.setSpacing(8)
        for text, kind in ((tr("I'm new to TeX altogether!"), NEW), (tr("I'm familiar with TeX, but not with OpenTeX."), FAMILIAR)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, kind=kind: self.start(kind))
            col.addWidget(b)
        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(8)
        lay.addWidget(self.title)
        lay.addWidget(self.text)
        lay.addWidget(self.choices)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.count)
        row.addStretch(1)
        for b in (self.b_end, self.b_back, self.b_next):
            row.addWidget(b)
        lay.addSpacing(4)
        lay.addLayout(row)

        self.glide = QVariantAnimation(self, duration=motion.GLIDE, startValue=0.0, endValue=1.0)
        self.glide.valueChanged.connect(self._step)
        self.glide.finished.connect(self._arrived)
        self._from = QRectF()
        self._watch = QTimer(self, interval=150, timeout=self._follow)  # a bar can appear, a window can change
        window.installEventFilter(self)
        self.setGeometry(window.rect())
        self.show()
        self.raise_()
        self.start(level) if level else self._ask()

    # ── what is said ──

    def _ask(self) -> None:
        text = tr("How much would you like to be filled in?")
        if self.was:
            text += " " + tr("Your project is saved and closed for the walkthrough, and opened again afterwards.")
        self._say(tr("Guided walkthrough"), text)
        self.count.hide()
        self.b_back.hide()
        self.b_next.hide()
        self._go_to(QRectF())
        self.choices.findChild(QPushButton).setFocus()

    def start(self, level: str) -> None:
        self.level = level
        self.steps = self._steps(level == NEW)
        self.at = -1
        if self.w.workspace:
            self._quietly(self.w.close_project)
            if self.w.workspace:  # somebody thought better of it
                self.was = ""
                self.end()
                return
        self._watch.start()
        self.go(1)

    def _steps(self, new: bool) -> list[Step]:
        w = self.w
        home = w.dashboard
        compile_, sync, palette = keys(w.a_compile), keys(w.a_sync), keys(w.a_palette)
        steps = [
            Step(tr("Every document starts here"),
                 tr("“New Project” shows the templates: letters, articles, theses, slides, and more. Choose one, and put your own words in place of its text.") if new
                 else tr("“New Project” shows the templates, for LaTeX, ConTeXt, Typst, and GNU TeXmacs. Your own can be among them."),
                 lambda: self._of(home.b_new), inside=False),
            Step(tr("Or bring something along"),
                 tr("“Parse a file” makes a project of a PDF or a Word file, even of a scan. “Import .zip” takes what you have on Overleaf, and “Open Folder” any folder with .tex files."),
                 lambda: self._of(home.b_zip, home.b_parse, home.b_open), inside=False),
            Step(tr("Now a look inside"),
                 tr("For this, OpenTeX makes a small practice project, “{name}”, among your projects. Try what you like in it, and throw it away whenever you want.", name=tr("First steps")),
                 inside=False, action=tr("Open it"), then=self._open),
        ]
        if new:
            steps += [
                Step(tr("You write on this side…"),
                     tr("This is the source: your text, with commands that say what something is. TeX makes the pages on the other side of it. So you think about the content, and the layout comes out right by itself."),
                     lambda: self._of(w.ed), RIGHT),
                Step(tr("Commands begin with a backslash"),
                     tr("This one begins a section, and its title stands in the braces. TeX gives it its number, its size, and its place in the table of contents. Type a backslash, and OpenTeX suggests what could follow."),
                     lambda: self._words("\\section{", "}"), before=lambda: self._reach("\\section{")),
                Step(tr("Formulas are what TeX is famous for"),
                     tr("Between these signs, TeX sets mathematics. You need not know the commands by heart: the formula editor writes them for you. We come to it in a moment."),
                     lambda: self._words("\\[", "\\]"), before=lambda: self._reach("\\[")),
                Step(tr("Try it: your name"),
                     tr("Put your own name between these braces. OpenTeX saves by itself."),
                     lambda: self._words("\\author{", "}"), before=lambda: self._reach("\\author{"), use=True),
            ]
        if has_tex():
            steps.append(
                Step(tr("Make pages of it"),
                     tr("OpenTeX compiles by itself, shortly after you have stopped typing. A click here, or {shortcut}, does it at once. Try it!", shortcut=compile_),
                     lambda: self._of(w.typeset_btn, w.auto_status), use=True))
        else:
            steps.append(
                Step(tr("TeX itself is still missing"),
                     tr("It makes the pages, and it is free. Press “Set Up TeX”, and OpenTeX takes care of it. That takes a while, and we can go on in the meantime."),
                     lambda: self._of(w.tex), ABOVE, before=lambda: w.offer_tex(True), use=True))
        steps += [
            Step(tr("…and the pages are here") if new else tr("The PDF"),
                 tr("Double-click a word, and the source goes to the same place. The other way, it is {shortcut}.", shortcut=sync),
                 lambda: self._of(self.ws.pdf), LEFT, before=self._both),
            Step(tr("As much of each as you like"),
                 tr("Only the source, both, both scrolling together, or only the pages."),
                 lambda: self._of(self.ws.layout_ctl)),
            Step(tr("Files and outline"),
                 tr("The files of your project are here, and beside them, the outline of your document. Click on a heading to go there.")
                 if new else tr("The files are here, with the main file marked, and beside them, the outline. If you rename a file, the source follows."),
                 lambda: self._of(self.ws.left), RIGHT, before=lambda: self._column(0)),
            Step(tr("If something goes wrong"),
                 tr("It does for everybody. Here, OpenTeX says what the matter is, in plain words, and leads you to the line.")
                 if new else tr("Errors and warnings in plain words, with the line they are about. TeX's own output is behind the button at the bottom."),
                 lambda: self._of(self.ws.left), RIGHT, before=lambda: self._column(2)),
            Step(tr("Write together"),
                 tr("Press “Start co-working” here, and send the invitation to somebody. You then write in the same document at the same time, without an account."),
                 lambda: self._of(self.ws.left), RIGHT, before=lambda: self._column(3)),
            Step(tr("Formulas, tables, pictures, and more"),
                 tr("The formula editor and the Asset wizard let you put these together with the mouse, and write the code for you.")
                 if new else tr("The formula editor and the Asset wizard (figures, tables, TikZ, form fields) write plain LaTeX into your source, without a package of their own."),
                 lambda: self._of(w.b_formula, w.b_assets), before=lambda: self._column(0)),
            Step(tr("Nothing gets lost"),
                 tr("Earlier versions of your document are behind the clock. You can compare them, and go back to one."),
                 lambda: self._button(w.a_history)),
        ]
        if not new:
            steps.append(
                Step(tr("Engine, citations, and permissions"),
                     tr("pdfTeX, XeTeX, LuaTeX, and others, BibTeX or Biber, and whether this project may run other programs."),
                     lambda: self._button(w.a_options)))
        steps += [
            Step(tr("Hand it out"),
                 tr("As a PDF, a Word file, a web page, and more, or with all its files as an archive."),
                 lambda: self._button(w.a_share)),
            Step(tr("When you look for something"),
                 tr("The command palette finds everything that OpenTeX can do by its name. {shortcut} opens it.", shortcut=palette),
                 lambda: self._button(w.a_palette)),
            Step(tr("That is all you need!"),
                 tr("“What is TeX and LaTeX?” in the Help menu tells you more, and this walkthrough is there, too.")
                 if new else tr("This walkthrough is in the Help menu if you want to see it again."),
                 action=tr("Done")),
        ]  # fmt: skip
        return steps

    # ── where things are ──

    def _of(self, *parts: QWidget | None) -> QRect | None:
        place = QRect()
        for p in parts:
            if p is not None and p.isVisible():
                place |= QRect(p.mapTo(self.w, p.rect().topLeft()), p.size())
        return place if place.isValid() else None

    def _button(self, action) -> QRect | None:
        return self._of(self.w.toolbar.widgetForAction(action))

    def _words(self, start: str, end: str) -> QRect | None:
        """A passage in the source, or the whole of it if somebody has taken that out"""
        ed = self.w.ed
        if ed is None:
            return None
        text = ed.toPlainText()
        i = text.find(start)
        j = text.find(end, i + len(start)) if i >= 0 else -1
        if j < 0:
            return self._of(ed)
        place, cursor = QRect(), QTextCursor(ed.document())
        for at in range(i, j + len(end) + 1):
            cursor.setPosition(len(text[:at].encode("utf-16-le")) // 2)
            place |= ed.cursorRect(cursor)
        place = place.adjusted(-3, 0, 3, 0) & ed.viewport().rect()
        return QRect(ed.viewport().mapTo(self.w, place.topLeft()), place.size()) if place.isValid() else self._of(ed)

    def _reach(self, start: str) -> None:
        """Scrolls there, if it is not in view."""
        ed = self.w.ed
        if ed is None:
            return
        text = ed.toPlainText()
        i = text.find(start)
        cursor = QTextCursor(ed.document())
        cursor.setPosition(len(text[: max(i, 0)].encode("utf-16-le")) // 2)
        place = ed.cursorRect(cursor)
        if not ed.viewport().rect().contains(place.adjusted(0, -20, 0, 100)):
            ed.setTextCursor(cursor)
            ed.centerCursor()

    # ── what it does in the window ──

    def _quietly(self, do: Callable[[], None]) -> None:
        """Without the window's own movements, which would lie above this one."""
        before, motion.enabled = motion.enabled, False
        try:
            do()
        finally:
            motion.enabled = before

    def _open(self) -> None:
        try:
            p = practice(self.w.settings.projects_dir)
        except OSError as e:
            self.end()
            self.w._cannot_open(self.w.settings.projects_dir, e)
            return
        self._quietly(lambda: self.w.open_project(str(p.root)))
        self.ws = self.w.workspace
        if self.ws is None:
            self.end()
            return
        self._both()
        self._column(0)
        QTimer.singleShot(300, self, lambda: self.ws and self.ws is self.w.workspace and not self.ws.compiling and self.ws.compile())
        self.raise_()

    def _both(self) -> None:
        if self.ws.pdf.isHidden() or self.ws.center.isHidden():
            self._quietly(lambda: self.ws.set_layout(1))

    def _column(self, i: int) -> None:
        def do():
            self.ws.left.show()
            self.ws.side_tabs.set_index(i)
            self.ws.side_stack.setCurrentIndex(i)

        self._quietly(do)

    # ── from step to step ──

    @property
    def step(self) -> Step | None:
        return self.steps[self.at] if 0 <= self.at < len(self.steps) else None

    def go(self, by: int) -> None:
        if self.over or not self.steps:
            return
        if by > 0 and self.step and self.step.then:
            self.step.then()
            if self.over:
                return
        at = self.at + by
        while 0 <= at < len(self.steps):
            s = self.steps[at]
            if s.inside and (self.ws is None or self.ws is not self.w.workspace):
                self.end()
                return
            if s.before:
                s.before()
            self.w.centralWidget().layout().activate()
            if s.target is None or s.target() is not None:
                break
            at += by  # not here: a part that is hidden
        if at >= len(self.steps):
            self.end()
            return
        if at < 0:
            return
        self.at = at
        self._show()

    def _first(self) -> int:
        """One does not go back out of the practice project."""
        return next((i for i, s in enumerate(self.steps) if s.inside), 0) if self.ws else 0

    def _say(self, title: str, text: str) -> None:
        self.title.setText(title)
        self.text.setText(text)
        self.card.setAccessibleName(title)
        self.b_next.setAccessibleDescription(f"{title}. {text}")

    def _show(self) -> None:
        s = self.step
        self._say(s.title, s.text)
        self.choices.hide()
        self.count.setText(tr("{n} of {total}", n=self.at + 1, total=len(self.steps)))
        self.count.show()
        last = self.at == len(self.steps) - 1
        self.b_next.setText(s.action or tr("Next"))
        self.b_next.show()
        self.b_back.setVisible(self.at > self._first())
        self.b_end.setVisible(not last)
        where = s.target() if s.target else None
        self._go_to(self._around(where) if where else QRectF())
        if s.use and self.w.ed and self._in_source(where):
            self.w.ed.setFocus()
        else:
            self.b_next.setFocus()

    def _in_source(self, where: QRect | None) -> bool:
        place = self._of(self.w.ed)
        return bool(where and place and place.contains(where.center()))

    def _around(self, where: QRect) -> QRectF:
        return QRectF(where.adjusted(-4, -4, 4, 4) & self.rect().adjusted(2, 2, -2, -2))

    def _go_to(self, goal: QRectF) -> None:
        self.glide.stop()
        self.goal = goal
        self._from = QRectF(self.hole) if not self.hole.isEmpty() else QRectF(goal.center(), goal.center()) if not goal.isEmpty() else QRectF()
        self.clearMask()
        if motion.on() and self.isVisible() and not goal.isEmpty() and self._from != goal:
            self.card.hide()
            self.glide.start()
        else:
            self._arrived()

    def _step(self, t: float) -> None:
        t = 1 - (1 - float(t)) ** 3
        a, b = self._from, self.goal
        self.hole = QRectF(*(x + (y - x) * t for x, y in ((a.x(), b.x()), (a.y(), b.y()), (a.width(), b.width()), (a.height(), b.height()))))
        self.update()

    def _arrived(self) -> None:
        self.hole = QRectF(self.goal)
        focus = self.focusWidget()
        self._place()
        self.card.show()
        if focus and not (self.step and self.step.use):
            focus.setFocus()
        self._open_hole()
        self.update()

    def _open_hole(self) -> None:
        """Where something is to be tried, the window below can be used. The edge stays ours, and smooth."""
        if self.step and self.step.use and not self.hole.isEmpty():
            path = QPainterPath()
            path.addRoundedRect(self.hole.adjusted(2, 2, -2, -2), 6, 6)
            self.setMask(QRegion(self.rect()) - QRegion(path.toFillPolygon().toPolygon()))
        else:
            self.clearMask()

    def _place(self) -> None:
        """The popover beside the opening, with its point at it"""
        area = self.rect().adjusted(MARGIN, MARGIN, -MARGIN, -MARGIN)
        wide = min(WIDE, area.width())
        self.card.setFixedWidth(wide)
        self.card.layout().activate()
        size = QSize(wide, max(self.card.heightForWidth(wide), self.card.sizeHint().height() if not self.card.hasHeightForWidth() else 0))
        self.card.setFixedHeight(size.height())
        hole = self.goal.toAlignedRect()
        self.side = ""
        box = QRect(0, 0, size.width(), size.height())
        box.moveCenter(self.rect().center())
        if not hole.isEmpty():
            c = hole.center()
            wanted = self.step.side if self.step else BELOW
            for far, side in ((f, s) for f in (POINT, SHORT) for s in sorted((BELOW, ABOVE, RIGHT, LEFT), key=lambda s: s != wanted)):
                spot = QRect(box)
                spot.moveCenter(c)
                if side == BELOW:
                    spot.moveTop(hole.bottom() + 1 + far)
                elif side == ABOVE:
                    spot.moveBottom(hole.top() - 1 - far)
                elif side == LEFT:
                    spot.moveRight(hole.left() - 1 - far)
                else:
                    spot.moveLeft(hole.right() + 1 + far)
                if side in (BELOW, ABOVE):
                    spot.moveLeft(max(area.left(), min(spot.left(), area.right() - spot.width() + 1)))
                else:
                    spot.moveTop(max(area.top(), min(spot.top(), area.bottom() - spot.height() + 1)))
                if area.contains(spot):
                    box, self.side = spot, side
                    break
            else:  # it fills the window: inside of it, at its end
                box.moveCenter(c)
                box.moveBottom(min(area.bottom(), hole.bottom() - MARGIN))
            h = QRectF(hole)
            b = QRectF(box)
            x = max(h.left() + 6, min(b.center().x(), h.right() - 6)) if h.width() > 12 else h.center().x()
            y = max(h.top() + 6, min(b.center().y(), h.bottom() - 6)) if h.height() > 12 else h.center().y()
            self.tip = {BELOW: QPointF(x, h.bottom() + 4), ABOVE: QPointF(x, h.top() - 4), LEFT: QPointF(h.left() - 4, y), RIGHT: QPointF(h.right() + 4, y)}.get(self.side, QPointF())
        self.card.move(box.topLeft())

    def outline(self) -> QPainterPath:
        """The popover: a rounded box, and a long point that gets slender towards what it is about"""
        box = QRectF(self.card.geometry())
        path = QPainterPath()
        path.addRoundedRect(box, RADIUS, RADIUS)
        if not self.side:
            return path
        half, t = 15.0, self.tip
        point = QPainterPath()
        if self.side in (BELOW, ABOVE):
            x = max(box.left() + RADIUS + half, min(t.x(), box.right() - RADIUS - half))
            y, inner = (box.top(), 2) if self.side == BELOW else (box.bottom(), -2)
            mid = y + (t.y() - y) * 0.3
            point.moveTo(x - half, y + inner)
            point.lineTo(x - half, y)
            point.quadTo(QPointF(x - 4, mid), t)
            point.quadTo(QPointF(x + 4, mid), QPointF(x + half, y))
            point.lineTo(x + half, y + inner)
        else:
            y = max(box.top() + RADIUS + half, min(t.y(), box.bottom() - RADIUS - half))
            x, inner = (box.left(), 2) if self.side == RIGHT else (box.right(), -2)
            mid = x + (t.x() - x) * 0.3
            point.moveTo(x + inner, y - half)
            point.lineTo(x, y - half)
            point.quadTo(QPointF(mid, y - 4), t)
            point.quadTo(QPointF(mid, y + 4), QPointF(x, y + half))
            point.lineTo(x + inner, y + half)
        point.closeSubpath()
        return path.united(point)

    def paintEvent(self, _ev):  # noqa: N802
        c = self.w.colors
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        dark = QPainterPath()
        dark.addRect(QRectF(self.rect()))
        if not self.hole.isEmpty():
            hole = QPainterPath()
            hole.addRoundedRect(self.hole, 8, 8)
            dark = dark.subtracted(hole)
        p.fillPath(dark, QColor(0, 0, 0, 165 if c.dark else 135))
        if not self.hole.isEmpty():
            p.setPen(QPen(QColor(c.accent), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(self.hole, 8, 8)
        if self.card.isVisible():
            draw(p, self.outline(), c.surface2, c.faint, 1.0, c.dark)

    def _follow(self) -> None:
        """What a step is about can move, and the project can be closed."""
        s = self.step
        if self.over or s is None or self.glide.state() == QVariantAnimation.Running:
            return
        if s.inside and self.ws is not self.w.workspace:
            self.end()
            return
        where = s.target() if s.target else None
        now = self._around(where) if where else QRectF()
        if now != self.goal:
            self.goal = now
            self._arrived()

    # ── the end ──

    def end(self) -> None:
        if self.over:
            return
        self.over = True
        self._watch.stop()
        self.glide.stop()
        self.w.removeEventFilter(self)
        mine = self.ws is not None and self.ws is self.w.workspace
        self.ws = None
        self.hide()
        self.ended.emit()
        self.deleteLater()
        if self.was and (mine or not self.w.workspace) and Path(self.was).is_dir():
            self.w.open_project(self.was)
        elif self.w.ed:
            self.w.ed.setFocus()

    # ── the window below rests ──

    def event(self, ev) -> bool:
        return sheet.keeps_keys(self, ev) or super().event(ev)

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if obj is self.w and ev.type() == QEvent.Resize:
            self.setGeometry(self.w.rect())
            QTimer.singleShot(0, self, self._follow)
            if not self.goal.isEmpty() or self.card.isVisible():
                self._arrived()
        return False

    def focusNextPrevChild(self, forward: bool) -> bool:  # noqa: N802
        its = [b for b in (*self.choices.findChildren(QPushButton), self.b_end, self.b_back, self.b_next) if b.isVisible()]
        if its:
            at = next((i for i, b in enumerate(its) if b.hasFocus()), -1 if forward else 0)
            its[(at + (1 if forward else -1)) % len(its)].setFocus(Qt.TabFocusReason if forward else Qt.BacktabFocusReason)
        return True

    def keyPressEvent(self, ev):  # noqa: N802
        if ev.key() == Qt.Key_Escape:
            self.end()
        elif ev.key() in (Qt.Key_Right, Qt.Key_PageDown) and self.step:
            self.go(1)
        elif ev.key() in (Qt.Key_Left, Qt.Key_PageUp) and self.step and self.at > self._first():
            self.go(-1)
        elif ev.key() in (Qt.Key_Return, Qt.Key_Enter) and isinstance(self.focusWidget(), QPushButton):
            self.focusWidget().click()
        ev.accept()

    def mousePressEvent(self, ev):  # noqa: N802
        ev.accept()

    def wheelEvent(self, ev):  # noqa: N802
        ev.accept()
