"""TeXmacs' buttons, fonts, and menus, in the toolbar of OpenTeX's window."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QFontDatabase, QIntValidator
from PySide6.QtWidgets import (
    QComboBox,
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

from .popover import Popover
from .texmacs_page import TexmacsPage
from .theme import Colors, display_family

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
        self.size_box = QComboBox()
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
    """For the page that is in front. It takes the free space of the toolbar and sits in its middle;
    where that is narrow, the menus become one, and then the buttons go."""

    shown = Signal(bool)

    def __init__(self, colours: Colors, parent=None):
        super().__init__(parent)
        self.colours = colours
        self.page: TexmacsPage | None = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addStretch(1)
        self.quick, self.fonts, self.menus, self.one = (self._group(lay) for _ in range(4))
        lay.addStretch(1)
        for text, tip, command, style in (
            ("B", tr("Bold"), ("with", "bold"), "font-weight: bold;"),
            ("I", tr("Italic"), ("with", "italic"), "font-style: italic;"),
            ("§", tr("Section"), ("section", "section"), ""),
            ("•", tr("List"), ("list", "itemize"), ""),
            ("1.", tr("Numbered list"), ("list", "enumerate"), ""),
            ("∑", tr("Formula within the text ($)"), ("key", "$"), ""),
            ("↻", tr("Update references, contents, and bibliography"), ("update",), ""),
        ):
            b = self._button(self.quick, text, tip)
            b.setStyleSheet(style)
            b.clicked.connect(lambda _=False, command=command: self.page and self.page.act(*command))
        self.font_button = self._button(self.fonts, tr("Font"), tr("Font"))
        self.font_button.setFixedWidth(180)
        self.font_button.clicked.connect(lambda: self.choose_font())
        for name in TexmacsPage.MENUS:
            b = self._button(self.menus, name, name)
            self._drop(b, self._menu(b, name))
        b = self._button(self.one, "TeXmacs", tr("TeXmacs’ menus"))
        together = QMenu(b)
        for name in TexmacsPage.MENUS:
            sub = self._menu(together, name)
            sub.setTitle(name)
            together.addMenu(sub)
        self._drop(b, together)
        self._fold()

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

    @staticmethod
    def _drop(b: QToolButton, menu: QMenu) -> None:
        b.setPopupMode(QToolButton.InstantPopup)
        b.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        b.setMenu(menu)

    def _menu(self, parent: QWidget, name: str) -> QMenu:
        m = QMenu(parent)
        m.aboutToShow.connect(lambda: self.page and self.page.fill_top(m, name))
        return m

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
            tail = f"  {size}"
            space = b.width() - 18 - b.fontMetrics().horizontalAdvance(tail)
            b.setText(b.fontMetrics().elidedText(family, Qt.ElideRight, space) + tail if family else tr("Font"))
        self.shown.emit(bool(self.page and self.page.live))

    def choose_font(self, whole: bool = False) -> None:
        fonts = self.page.ask_fonts() if self.page and self.page.live else None
        if fonts:
            FontPopover(self.page, fonts, self.colours, whole, self.window()).show_below(self.font_button)

    # ── as much as fits ──

    def _needed(self, *groups: QWidget) -> int:
        return sum(g.sizeHint().width() for g in groups) + self.layout().spacing() * (len(groups) + 1)

    def _fold(self) -> None:
        wide = self.width()
        full = wide >= self._needed(self.quick, self.fonts, self.menus)
        self.menus.setVisible(full)
        self.one.setVisible(not full)
        self.quick.setVisible(full or wide >= self._needed(self.quick, self.fonts, self.one))

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._fold()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._needed(self.fonts, self.one), self.font_button.sizeHint().height())

    sizeHint = minimumSizeHint  # noqa: N815 — it must never push Compile out of the window
