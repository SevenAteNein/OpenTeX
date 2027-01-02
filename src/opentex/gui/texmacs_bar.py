"""TeXmacs' buttons, fonts, and menus, in the toolbar of OpenTeX's window."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QFontDatabase, QIntValidator
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from opentex.core.i18n import tr

from .popover import PopMenu, Popover, pass_on
from .texmacs_page import TexmacsPage
from .theme import Colors, display_family
from .widgets import Dropdown, Menu, icon

SIZES = "5 6 7 8 9 10 11 12 14 17 20 24 28 34 40 48".split()


class FontPopover(Popover):
    """TeXmacs' own fonts, for the selection or for the whole document. Nothing changes before "Use"."""

    def __init__(self, page: TexmacsPage, fonts: list, colours: Colors, whole: bool = False, parent=None):
        super().__init__(colours, parent)
        c = colours
        self.page = page
        _, self.here, self.everywhere, families = fonts
        self.styles = {f[0]: f[1:] for f in families}
        self.setStyleSheet(
            f"QLabel, QRadioButton {{ color: {c.text}; font-family: '{display_family()}'; font-size: 13px; }} QLabel#note {{ font-size: 11px; color: {c.muted}; }}"
            f"QListWidget {{ background: {c.hover}; border-radius: 8px; padding: 4px; font-size: 13px; }}"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, self.ARROW + 16, 20, 18)
        lay.setSpacing(10)
        self.setFixedWidth(430)

        row = QHBoxLayout()
        self.part, self.all = (
            QRadioButton(tr("Selection") if page.canvas.selected else tr("From here on")),
            QRadioButton(tr("Whole document")),
        )
        for b in (self.part, self.all):
            b.setFocusPolicy(Qt.TabFocus)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self.search = QLineEdit()
        self.search.setObjectName("search")
        self.search.setPlaceholderText(tr("Search fonts"))
        self.search.setAccessibleName(tr("Search fonts"))
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self.use)
        self.search.installEventFilter(self)
        lay.addWidget(self.search)
        lists = QHBoxLayout()
        lists.setSpacing(10)
        self.families, self.style_list = QListWidget(), QListWidget()
        self.families.setAccessibleName(tr("Font"))
        self.style_list.setAccessibleName(tr("Style"))
        self.families.addItems(list(self.styles))
        self.families.currentTextChanged.connect(self._family_chosen)
        self.style_list.currentTextChanged.connect(self._show_sample)
        for w, part in ((self.families, 3), (self.style_list, 2)):
            w.setFixedHeight(210)
            w.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            w.itemActivated.connect(self.use)
            lists.addWidget(w, part)
        lay.addLayout(lists)
        self.sample = QLabel()
        self.sample.setFixedHeight(40)
        self.sample.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.sample)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Size:")))
        self.size_box = Dropdown()
        self.size_box.setEditable(True)
        self.size_box.setInsertPolicy(QComboBox.NoInsert)
        self.size_box.setValidator(QIntValidator(1, 200, self))
        self.size_box.setAccessibleName(tr("Size in points"))
        self.size_box.addItems(SIZES)
        self.size_box.setFixedWidth(76)
        row.addWidget(self.size_box)
        row.addStretch(1)
        self.button = QPushButton(tr("Use this font"))
        self.button.setObjectName("primary")
        self.button.clicked.connect(self.use)
        row.addWidget(self.button)
        lay.addLayout(row)

        (self.all if whole else self.part).setChecked(True)
        self.all.toggled.connect(self._show_current)
        self._show_current()
        self.search.setFocus()

    def _show_current(self) -> None:
        family, style, size = self.everywhere if self.all.isChecked() else self.here
        self.search.clear()
        found = self.families.findItems(family, Qt.MatchExactly)
        self.families.setCurrentItem(found[0] if found else None)
        if found:
            self.families.scrollToItem(found[0], QListWidget.PositionAtCenter)
        self._pick_style(style)
        self.size_box.setCurrentText(size)

    def _filter(self, text: str) -> None:
        words = text.lower().split()
        first = None
        for i in range(self.families.count()):
            item = self.families.item(i)
            item.setHidden(not all(w in item.text().lower() for w in words))
            first = first or (None if item.isHidden() else item)
        now = self.families.currentItem()
        if words and first and (now is None or now.isHidden()):
            self.families.setCurrentItem(first)
        self.button.setEnabled(first is not None)

    def _family_chosen(self, family: str) -> None:
        now = self.style_list.currentItem()
        before = now.text() if now else "Regular"
        self.style_list.clear()
        self.style_list.addItems(self.styles.get(family, []))
        self._pick_style(before)
        self._show_sample()

    def _pick_style(self, style: str) -> None:
        for name in (style, "Regular", "Roman", "Medium", tr("Book")):
            if found := self.style_list.findItems(name, Qt.MatchExactly):
                self.style_list.setCurrentItem(found[0])
                return
        self.style_list.setCurrentRow(0)

    def chosen(self) -> tuple[str, str, str]:
        family, style = self.families.currentItem(), self.style_list.currentItem()
        return family.text() if family else "", style.text() if style else "", self.size_box.currentText()

    def _show_sample(self, *_) -> None:
        family, style, _size = self.chosen()
        known = family in QFontDatabase.families()
        self.sample.setObjectName("" if known else "note")
        self.sample.setStyleSheet("")
        if known:
            f = QFontDatabase.font(family, style, 17)
            # The style sheet of the popover names a font; only another one can name this one.
            self.sample.setStyleSheet(
                f"font-family: '{family}'; font-size: 20px; font-weight: {int(f.weight())}; font-style: {'italic' if f.italic() else 'normal'};"
            )
            self.sample.setText("Hamburgefonts äöß 123")
        else:
            self.sample.setText(tr("No sample: only TeXmacs can show this font."))

    def show_below(self, button: QWidget) -> None:
        self._button = button
        super().show_below(button)

    def mousePressEvent(self, ev):  # noqa: N802
        if self.rect().contains(ev.position().toPoint()):
            super().mousePressEvent(ev)
        else:
            pass_on(self, ev.globalPosition().toPoint(), self._button)

    def eventFilter(self, w, ev):  # noqa: N802
        if w is self.search and ev.type() == QEvent.KeyPress and ev.key() in (Qt.Key_Up, Qt.Key_Down):
            self.families.keyPressEvent(ev)
            return True
        return super().eventFilter(w, ev)

    def use(self, *_) -> None:
        family, style, size = self.chosen()
        if not (family and style and size and self.button.isEnabled()):
            return
        whole = self.all.isChecked()
        self.close()
        self.page.act("font", "all" if whole else "here", family, style, size)


class TexmacsBar(QWidget):
    """For the page that is in front. It takes the free space of the toolbar, and lines divide that in two: the font
    and the buttons are in the middle of one part, the menus in the middle of the other. In a very wide window, the
    buttons are in one row; in a narrow one, the menus become one, and then the buttons go."""

    shown = Signal(bool)

    def __init__(self, colours: Colors, parent=None):
        super().__init__(parent)
        self.colours = colours
        self.page: TexmacsPage | None = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addStretch(1)
        self.fonts = self._group(lay)
        self.quick = QWidget()  # two rows are as high as the toolbar has room for
        grid = QGridLayout(self.quick)
        grid.setContentsMargins(self.BESIDE, 0, 0, 0)
        grid.setHorizontalSpacing(self.APART)
        grid.setVerticalSpacing(1)
        lay.addWidget(self.quick)
        lay.addStretch(1)
        self.line = self._line(lay, self.GAP)
        lay.addStretch(1)
        self.menus, self.one = self._group(lay), self._group(lay)
        lay.addStretch(1)
        self.end = self._line(lay, self.GAP)
        self.sources = lambda: ([], [])  # the project's sources as (key, title), and its .bib files
        self.icons: list[tuple[QToolButton, str]] = []
        for i, (name, tip, command) in enumerate((
            ("bold", tr("Bold"), ("with", "bold")),
            ("italic", tr("Italic"), ("with", "italic")),
            ("underline", tr("Underline"), ("with", "underline")),
            ("strike", tr("Strikethrough"), ("with", "strike")),
            ("section", tr("Section"), ("section", "section")),
            ("sigma", tr("Formula within the text ($)"), ("key", "$")),
            ("list", tr("List"), ("list", "itemize")),
            ("list-numbered", tr("Numbered list"), ("list", "enumerate")),
        )):  # fmt: skip
            b = QToolButton()
            b.setObjectName("quick")
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.setFocusPolicy(Qt.NoFocus)
            b.setFixedSize(self.WIDE, 20)
            b.setIconSize(QSize(18, 18))
            grid.addWidget(b, i // 4, i % 4)
            self.icons.append((b, name))
            b.clicked.connect(lambda _=False, command=command: self.page and self.page.act(*command))
        self.font_button = self._button(self.fonts, tr("Font"), tr("Font"))
        self.font_button.clicked.connect(lambda: self.choose_font())
        for name in TexmacsPage.MENUS:
            b = self._button(self.menus, name, name)
            b.clicked.connect(lambda _=False, b=b, name=name: self._open(b, lambda m: self.page.fill_top(m, name)))
        b = self._button(self.menus, tr("Citations"), tr("Citations"))
        b.clicked.connect(lambda _=False, b=b: self._open(b, self._fill_citations))
        b = self._button(self.one, "TeXmacs", tr("TeXmacs’ menus"))
        b.clicked.connect(lambda _=False, b=b: self._open(b, self._fill_all))
        self.set_colors(colours)
        self._fold()

    def _open(self, b: QToolButton, fill) -> None:
        if self.page:
            m = PopMenu(b, self.colours)
            fill(m)
            m.show_below()

    def _fill_all(self, together: QMenu) -> None:
        for name in TexmacsPage.MENUS:
            sub = self._menu(together, name)
            sub.setTitle(name)
            together.addMenu(sub)
        sub = self._citations(together)
        sub.setTitle(tr("Citations"))
        together.addMenu(sub)

    def set_colors(self, colours: Colors) -> None:
        self.colours = colours
        for b, name in self.icons:
            b.setIcon(icon(name, colours.text, 18))

    @staticmethod
    def _line(lay: QHBoxLayout, after: int) -> QWidget:
        w, line = QWidget(), QFrame()
        line.setObjectName("quickLine")
        line.setFixedSize(1, 28)
        row = QHBoxLayout(w)
        row.setContentsMargins(TexmacsBar.GAP, 0, after, 0)
        row.addWidget(line)
        lay.addWidget(w)
        return w

    @staticmethod
    def _group(lay: QHBoxLayout) -> QWidget:
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(1)
        lay.addWidget(w)
        return w

    @staticmethod
    def _button(group: QWidget, text: str, tip: str) -> QToolButton:
        b = QToolButton()
        b.setText(text)
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        b.setFocusPolicy(Qt.NoFocus)
        group.layout().addWidget(b)
        return b

    def _menu(self, parent: QWidget, name: str) -> QMenu:
        m = Menu(parent)
        m.aboutToShow.connect(lambda: self.page and self.page.fill_top(m, name))
        return m

    def _citations(self, parent: QWidget) -> QMenu:
        m = Menu(parent)
        m.aboutToShow.connect(lambda: self._fill_citations(m))
        return m

    def _fill_citations(self, m: QMenu) -> None:
        """The project's own sources first; what else TeXmacs can cite with; and the bibliography."""
        m.clear()
        page = self.page
        if not page:
            return
        sources, files = self.sources()
        for key, title in sources:
            text = f"{key} — {title}" if title else key
            text = text if len(text) < 72 else text[:70].rstrip() + "…"
            m.addAction(text.replace("&", "&&"), lambda key=key: page.act("cite", key))
        if not sources:
            m.addAction(tr("No sources in this project’s .bib files yet")).setEnabled(False)
        m.addSeparator()
        m.addAction(tr("Cite another key"), lambda: page.act("cite"))
        m.addAction(tr("Cite with a note, such as a page"), lambda: page.act("cite-more", "cite-detail"))
        m.addAction(tr("List a source without citing it"), lambda: page.act("cite-more", "nocite"))
        m.addSeparator()
        for f in files:
            text = tr("Insert the bibliography") if len(files) == 1 else tr("Insert the bibliography from {name}", name=f.name)
            m.addAction(text.replace("&", "&&"), lambda f=f: page.act("bibliography", f.as_posix()))
        if not files:
            m.addAction(tr("Insert the bibliography")).setEnabled(False)

    # ── the page in front ──

    def set_page(self, page: TexmacsPage | None) -> None:
        if page is not self.page:
            if self.page:
                self.page.bar_changed.disconnect(self._follow)
                self.page.font_wanted.disconnect(self.choose_font)
            self.page = page
            if page:
                page.bar_changed.connect(self._follow)
                page.font_wanted.connect(self.choose_font)
        self._follow()

    def _follow(self) -> None:
        if self.page:
            family, style, size = self.page.font
            b = self.font_button
            style = "" if style in ("Regular", "Roman", "Unknown") else f" {style}"
            b.setToolTip(tr("Font: {family}{style}, {size} pt", family=family, style=style, size=size) if family else tr("Font"))
            self._fold()
        self.shown.emit(bool(self.page and self.page.live))

    def choose_font(self, whole: bool = False) -> None:
        fonts = self.page.ask_fonts() if self.page and self.page.live else None
        if fonts:
            FontPopover(self.page, fonts, self.colours, whole, self.window()).show_below(self.font_button)

    # ── as much as fits ──

    NARROW, SIZE = 150, 70  # the least for the font's name, and for its size alone
    ROOMY = 330  # for a long name and some air: not the name itself, or the rows would change with the font at the cursor
    GAP = 13  # on both sides of a line, as the toolbar has it
    BESIDE, WIDE, APART = 10, 30, 4  # the buttons
    _columns = 0  # of them, as they are now

    def _needed(self, menus: QWidget, columns: int) -> int:
        """Beside the font."""
        quick = self.BESIDE + columns * (self.WIDE + self.APART) - self.APART + self.line.sizeHint().width() if columns else self.BESIDE
        return quick + menus.sizeHint().width() + (self.end.sizeHint().width() if columns else 0)

    def _fold(self) -> None:
        wide = self.width()
        full = wide >= self._needed(self.menus, 4) + self.NARROW
        menus = self.menus if full else self.one
        columns = 8 if wide >= self._needed(self.menus, 8) + self.ROOMY else 4 if wide >= self._needed(menus, 4) + self.NARROW else 0
        self.menus.setVisible(full)
        self.one.setVisible(not full)
        self.quick.setVisible(columns > 0)
        self.line.setVisible(columns > 0)
        self.end.setVisible(columns > 0)
        if columns:
            self._arrange(columns)
        self._name_font(wide - self._needed(menus, columns))

    def _arrange(self, columns: int) -> None:
        grid = self.quick.layout()
        if columns == self._columns:
            return
        self._columns = columns
        for b, _ in self.icons:
            grid.removeWidget(b)
        for i, (b, _) in enumerate(self.icons):
            b.setFixedHeight(20 if columns < 8 else 28)
            grid.addWidget(b, i // columns, i % columns)

    def _name_font(self, room: int) -> None:
        family, _, size = self.page.font if self.page else ("", "", "")
        b, m = self.font_button, self.font_button.fontMetrics()
        points = tr("{size} pt.", size=size)
        tail = "  |  " + points
        space = room - 18 - m.horizontalAdvance(tail)
        text = tr("Font") if not family else points if room < self.NARROW else m.elidedText(family, Qt.ElideRight, space) + tail
        b.setText(text)
        b.setFixedWidth(max(self.SIZE if room < self.NARROW else self.NARROW, m.horizontalAdvance(text) + 18))

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._fold()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._needed(self.one, 0) + self.SIZE, self.font_button.sizeHint().height())

    sizeHint = minimumSizeHint  # noqa: N815 — it must never push Compile out of the window
