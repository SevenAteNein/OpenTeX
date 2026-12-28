"""About, the settings, and the project settings."""

from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import QDateTime, QEvent, QLocale, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics, QIcon, QPalette, QRawFont
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionComboBox,
    QStylePainter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from opentex import APP_NAME, VERSION
from opentex.ai import client as ai
from opentex.core import autosave, dialogue, i18n, tinytex
from opentex.core import palettes as P
from opentex.core.compiler import BACKENDS, find_tools
from opentex.core.i18n import ntr, tr
from opentex.core.project import BIB_TOOLS, Project
from opentex.core.settings import LIVE, Settings
from opentex.core.templates import ENGINES

from . import motion, updates
from .about_tools import Explain
from .accent import AccentButton
from .help import FEEDBACK, REPOSITORY, WEBLATE
from .motion import SmoothTabs
from .net import relay_host
from .texsetup import has_tex
from .theme import colors_for, colors_from_roles, default_font, families, mono_family, resolve, title_family
from .updates import Updater
from .widgets import Dropdown, FadeLine, FlowLayout, LogoLabel, Stepper, soft


def _swatch(pal, dark: bool) -> QIcon:
    """Four dots: surface, text, primary, secondary."""
    from PySide6.QtGui import QColor, QPainter, QPixmap

    pm = QPixmap(128, 32)
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(2.0)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    if pal is None:
        cols = ["#888888", "#cccccc", "#555555", "#aaaaaa"]
    else:
        v = pal.variant(dark)
        cols = [v["surface"], v["on_surface"], v["primary"], v["secondary"]]
    for i, col in enumerate(cols):
        p.setBrush(QColor(col))
        p.setPen(QColor(0, 0, 0, 60))
        p.drawEllipse(2 + i * 15, 2, 12, 12)
    p.end()
    return QIcon(pm)


def _combo(values, current) -> QComboBox:
    c = Dropdown()
    for v in values:
        c.addItem(v, v)
    i = c.findData(current)
    c.setCurrentIndex(max(0, i))
    return c


class AboutDialog(QDialog):
    WIDE = 480

    def __init__(self, colours, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("About {app_name}", app_name=APP_NAME))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(36, 28, 36, 22)
        lay.setSpacing(12)
        lay.addWidget(LogoLabel(colours.logo, 52), 0, Qt.AlignHCenter)
        texts = (
            (tr("Version {version}", version=VERSION), "muted"),
            (
                tr(
                    "OpenTeX is a local-first, free and open-source, co-working-capable LaTeX, Typst, and TeXmacs studio for Linux, BSD, "
                    "macOS, Windows, iPadOS, and Android, with support available for select legacy systems and multiple typesetting "
                    "paradigms, distributions, and languages."
                ),
                "",
            ),
            (tr("Licensed under the GNU Affero General Public License v3.0<br>by Anton-August Macklin"), ""),
            (
                tr(
                    "Thank you for making use of our app! We want to make powerful typesetting as accessible and easy to approach as "
                    "possible. If you don’t have experience contributing to open-source projects, feel free to send recommendations "
                    "<a href='{feedback}'>here</a>!",
                    feedback=FEEDBACK,
                ),
                "thanks",
            ),
            (
                tr(
                    "Visit and/or contribute to source at <a href='{repository}'>{repository}</a>, or help us achieve more natural and "
                    "diverse translations on <a href='{weblate}'>Weblate</a>!",
                    repository=REPOSITORY,
                    weblate=WEBLATE,
                ),
                "repository",
            ),
        )
        for text, name in texts:
            lab = QLabel(text)
            lab.setObjectName(name)
            lab.setOpenExternalLinks(True)
            lab.setWordWrap(True)
            lab.setAlignment(Qt.AlignCenter)
            if name == "thanks":
                lay.addSpacing(2)
                lay.addWidget(FadeLine(colours.muted))
                lay.addSpacing(2)
            lay.addWidget(lab)
            lab.setMinimumHeight(lab.heightForWidth(self.WIDE - 72))
        box = QDialogButtonBox(QDialogButtonBox.Ok)
        box.accepted.connect(self.accept)
        lay.addSpacing(4)
        lay.addWidget(box)
        self.setFixedWidth(self.WIDE)


class PageTabs(SmoothTabs):
    """Tabs with a line below them that fades out towards its ends."""

    BELOW = 8  # the line is halfway between the tabs and the first words of a page

    def __init__(self, colours=None):
        super().__init__()
        self.setObjectName("prefs")
        self.setDocumentMode(True)
        self.tabBar().setDrawBase(False)  # the style's own line, above
        self.line = FadeLine(colours.muted if colours else "#808080", self)
        self.tabBar().installEventFilter(self)

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if obj is self.tabBar() and ev.type() in (QEvent.Resize, QEvent.Move):
            self.line.setGeometry(0, obj.geometry().bottom() + 1 + self.BELOW, self.width(), 1)
            self.line.raise_()
        return super().eventFilter(obj, ev)

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self.line.setFixedWidth(self.width())


class TextCheck(QWidget):
    """A checkbox whose text may take several lines."""

    def __init__(self, text: str, checked: bool):
        super().__init__()
        self.box = QCheckBox(checked=checked)
        self.box.setAccessibleName(text)
        self.label = QLabel(text)
        self.label.setWordWrap(True)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(self.box, 0, Qt.AlignTop)
        row.addWidget(self.label, 1)

    def isChecked(self) -> bool:  # noqa: N802
        return self.box.isChecked()

    def mouseReleaseEvent(self, ev):  # noqa: N802
        if self.isEnabled() and self.rect().contains(ev.position().toPoint()):
            self.box.toggle()


def _in_itself(family: str) -> QFont:
    """The usual font, or `family` in the same size if a name can be read in it: not one of symbols."""
    font = QFont(QApplication.font())
    if family:
        own = QFont(family)
        own.setPointSizeF(font.pointSizeF())
        if QRawFont.fromFont(own).supportsCharacter("a"):
            return own
    return font


class _FontNames(QStyledItemDelegate):
    def initStyleOption(self, option, index):  # noqa: N802
        super().initStyleOption(option, index)
        option.font = _in_itself(self.parent().family(index.row()))

    def sizeHint(self, option, index):  # noqa: N802 - the same for all, or every font would have to be loaded for it
        return QSize(super().sizeHint(option, self.parent().model().index(0, 0)).width(), QFontMetrics(QApplication.font()).height() + 8)


class FontChoice(QComboBox):
    """OpenTeX's own choice first, then every font there is, each name in its font. `kind` "any" and "fixed" have only the
    fonts, and `chosen` is one of them."""

    def __init__(self, kind: str, chosen: str):
        super().__init__()
        self.setMaxVisibleItems(16)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(28)
        soft(self.view().window())
        self.setItemDelegate(_FontNames(self))
        self._usual = ""
        if kind not in ("any", "fixed"):
            name = self._usual = default_font(kind)
            self.addItem(tr("{font} (default)", font=name) if name else tr("The system's (default)"), "")
            self.insertSeparator(1)
        for family in families():
            if not family.startswith((".", "@")) and (kind not in ("mono", "fixed") or QFontDatabase.isFixedPitch(family)):
                self.addItem(family, family)
        if chosen and self.findData(chosen) < 0:
            self.addItem(chosen, chosen)  # not installed at the moment
        self.setCurrentIndex(max(0, self.findData(chosen)))

    def family(self, row: int) -> str:
        return self.itemData(row) or (self._usual if row == 0 else "")

    def paintEvent(self, _ev):  # noqa: N802
        p, option = QStylePainter(self), QStyleOptionComboBox()
        self.initStyleOption(option)
        p.drawComplexControl(QStyle.CC_ComboBox, option)
        field = self.style().subControlRect(QStyle.CC_ComboBox, option, QStyle.SC_ComboBoxEditField, self)
        p.setFont(_in_itself(self.family(self.currentIndex())))
        p.setOpacity(1 if self.isEnabled() else 0.5)
        p.setPen(self.palette().color(QPalette.Active, QPalette.Text))
        p.drawText(field, Qt.AlignVCenter | Qt.AlignLeft, p.fontMetrics().elidedText(self.currentText(), Qt.ElideRight, field.width()))

    def wheelEvent(self, ev):  # noqa: N802 — scrolling the page must not change a font
        ev.ignore()


class _Minutes(Stepper):
    """“every 15 minutes”"""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.setSpecialValueText(tr("never"))
        self.valueChanged.connect(self._name)
        self._name(self.value())

    def _name(self, n: int) -> None:
        before, _, after = ntr("every {n} minute", "every {n} minutes", n).partition(str(n))
        self.setPrefix(before)
        self.setSuffix(after)


class _Page(QScrollArea):
    """A page of the settings: it scrolls where the window is too low for it."""

    def __init__(self, inside: QWidget):
        super().__init__()
        self.setObjectName("plain")
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWidgetResizable(True)
        self.setWidget(inside)
        self.viewport().setAutoFillBackground(False)
        inside.setAutoFillBackground(False)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.widget().minimumSizeHint().width() + self.verticalScrollBar().sizeHint().width(), 120)


def _section(form: QFormLayout, title: str, first: bool = False) -> None:
    head = QLabel(title)
    head.setObjectName("sectionTitle")
    head.setContentsMargins(0, 0 if first else 14, 0, 2)
    form.addRow(head)


class SettingsForm(QWidget):
    """All settings, for the window as well as for the column at the window's edge. Moving it from one to the
    other keeps what has been entered."""

    accepted = Signal()
    rejected = Signal()

    def __init__(self, settings: Settings, plugins: list, window=None):
        super().__init__()
        parent = self.main = window
        self.s = settings
        colours = getattr(parent, "colors", None)
        tabs = self.tabs = PageTabs(colours)

        # General
        g = QWidget()
        f = QFormLayout(g)
        _section(f, tr("FUNCTIONALITY"), first=True)
        self.language = Dropdown()
        self.language.addItem(tr("The system's"), "")
        for code, name in i18n.languages().items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(max(0, self.language.findData(settings.language)))
        f.addRow(tr("Language"), self.language)
        if parent is not None and not getattr(parent, "can_reopen", lambda: True)():
            hint = QLabel(tr("Another language applies from the next start: something is still at work here."))
            hint.setObjectName("muted")
            hint.setWordWrap(True)
            f.addRow("", hint)
        _section(f, tr("FILE STORAGE"))
        self.projects_dir = QLineEdit(settings.projects_dir)
        browse = QPushButton(tr("Browse"))
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.projects_dir, 1)
        row.addWidget(browse)
        f.addRow(tr("Projects folder"), row)
        self._add_autosaves(f)
        self._add_updates(f, getattr(parent, "updates", None))
        tabs.addTab(_Page(g), tr("General"))

        # Appearance: light/dark and where the colours come from
        ap = QWidget()
        al = QVBoxLayout(ap)
        f2 = QFormLayout()
        self.appearance = _combo(["dark", "light", "system"], settings.appearance)
        for i, label in enumerate((tr("Dark"), tr("Light"), tr("Follow the system"))):
            self.appearance.setItemText(i, label)
        self.appearance.currentIndexChanged.connect(lambda _i: self._fill_palettes())
        f2.addRow(tr("Appearance"), self.appearance)
        self.accent = AccentButton(settings.accent, self._own_accent, colours or colors_for(True))
        row = QHBoxLayout()
        row.addWidget(self.accent)
        row.addStretch(1)
        f2.addRow(tr("Accent colour"), row)
        self.still = TextCheck(tr("Minimize animations"), checked=not settings.animations)
        f2.addRow(tr("Motion"), self.still)
        self.shadows = TextCheck(tr("Show where the source and the PDF go on above and below"), checked=settings.scroll_shadows)
        f2.addRow(tr("Shadows"), self.shadows)
        _section(f2, tr("FONTS"))
        self.auto_display = TextCheck(tr("ABC Arizona Flare if it is installed, else Alegreya Sans"), checked=not settings.display_font)
        self.display = FontChoice("any", title_family())
        self.display.setEnabled(bool(settings.display_font))
        self.auto_display.box.toggled.connect(self.display.setDisabled)
        f2.addRow(tr("Title font"), self.auto_display)
        f2.addRow("", self.display)
        self.ui_font = FontChoice("ui", settings.ui_font)
        self.second_font = FontChoice("second", settings.second_font)
        self.mono_font = FontChoice("mono", settings.mono_font)
        f2.addRow(tr("Primary interface font"), self.ui_font)
        f2.addRow(tr("Secondary interface font"), self.second_font)
        f2.addRow(tr("Monospace font"), self.mono_font)
        self._add_editor(f2)
        al.addLayout(f2)
        head = QHBoxLayout()
        head.setContentsMargins(0, 14, 0, 2)
        lab = QLabel(tr("COLOURS"))
        lab.setObjectName("sectionTitle")
        head.addWidget(lab)
        head.addStretch(1)
        self.palette_search = QLineEdit(placeholderText=tr("Filter palettes"))
        self.palette_search.setFixedWidth(200)
        self.palette_search.textChanged.connect(self._filter_palettes)
        head.addWidget(self.palette_search)
        al.addLayout(head)
        self.palettes = QListWidget()
        self.palettes.setIconSize(QSize(64, 16))
        self.palettes.setMinimumHeight(170)
        al.addWidget(self.palettes, 1)
        row2 = self.palette_row = QHBoxLayout()
        self.community_note = QLabel()
        self.community_note.setObjectName("muted")
        self.community_note.setWordWrap(True)
        row2.addWidget(self.community_note, 1)
        self.b_download = QPushButton(tr("Download community palettes"))
        self.b_download.clicked.connect(self._download_palettes)
        row2.addWidget(self.b_download)
        al.addLayout(row2)
        self._fill_palettes()
        self.palettes.currentItemChanged.connect(lambda *_: self.accent.show_accent())
        self.accent.show_accent()
        tabs.addTab(_Page(ap), tr("Appearance"))

        # Compiler
        c = QWidget()
        f = QFormLayout(c)
        self.autocompile = TextCheck(tr("Automatically compile following edits"), checked=settings.auto_compile)
        f.addRow(self.autocompile)
        self.live = TextCheck(tr("Use live compilation when available"), checked=settings.live_compile)
        self.live.label.setWordWrap(False)
        about_live = tr(
            "<b>Automatic</b> compilation waits until you pause: then the document is saved and compiled as a whole, with its "
            "references, contents, and bibliography, in as many runs as that takes.<br><br><b>Live</b> compilation happens while you type, "
            "about every second, with a single quick run. What that leaves open, such as a new reference, follows as soon as you pause."
            "<br><br>Live compilation is possible once the document has been compiled as a whole, and if a run takes less than {seconds} "
            "seconds. Where it takes longer, OpenTeX goes back to automatic compilation by itself. That is also so for TeXmacs documents, "
            "e‑TeX, Omega, and projects that may run code of their own.",
            seconds=QLocale().toString(LIVE, "g", 3),
        )
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.live)
        if colours is not None:
            row.addWidget(Explain(tr("Live compilation"), colours, about_live), 0, Qt.AlignVCenter)
        row.addStretch(1)
        f.addRow(row)
        self.backend = _combo(BACKENDS, settings.backend)
        f.addRow(tr("Default backend"), self.backend)
        self.fetch = TextCheck(tr("With TinyTeX, fetch missing LaTeX packages from CTAN"), checked=settings.fetch_packages)
        f.addRow(self.fetch)
        if parent and hasattr(parent, "offer_tex") and not has_tex() and tinytex.available():
            setup = QPushButton(tr("Set Up TeX"))
            setup.setToolTip(tr("TinyTeX: a small TeX Live, only for your user account"))
            setup.clicked.connect(lambda: (self.accepted.emit(), parent.tex.start()))
            f.addRow(tr("No TeX was found"), setup)
        tools = find_tools()
        lines = "\n".join(f"{'✓' if p else '✗'}  {t:<10} {p or tr('not found')}" for t, p in tools.items())
        info = QPlainTextEdit(lines, readOnly=True)
        info.setObjectName("plain")
        info.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        f.addRow(QLabel(tr("Detected TeX tools")))
        f.addRow(info)
        tabs.addTab(_Page(c), tr("Compiler"))

        # AI
        a = QWidget()
        f = QFormLayout(a)
        self.ai_active = TextCheck(tr("Activate the AI assistant"), checked=settings.ai_active)
        f.addRow(self.ai_active)
        self.ai_dialogue = TextCheck(tr("Save conversations in the project, in {file}", file=dialogue.FILE), checked=settings.ai_dialogue)
        f.addRow(self.ai_dialogue)
        self.provider = _combo(["openai-compatible", "anthropic"], settings.ai_provider)
        f.addRow(tr("Provider"), self.provider)
        self.base_url = QLineEdit(settings.ai_base_url)
        f.addRow(tr("Base URL"), self.base_url)
        self.model = QLineEdit(settings.ai_model)
        f.addRow(tr("Model"), self.model)
        self.key = QLineEdit(ai.get_key(settings.ai_provider))
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText(tr("Not needed for local models"))
        f.addRow(tr("API key"), self.key)
        hint = QLabel(
            tr(
                "Once it is active, its symbol beside each of the issues asks it for an explanation. Nothing is sent until you ask. For a local model run Ollama and keep the default URL "
                "(http://localhost:11434/v1). Conversations are not shared in co-working sessions. Keys go to the OS keychain when the 'keyring' package is installed, "
                "otherwise they last for this session only."
            )
        )
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        f.addRow(hint)
        self._add_mcp(f, getattr(parent, "mcp", None), colours)
        tabs.addTab(_Page(a), tr("AI"))

        # Co-working
        w = QWidget()
        f = QFormLayout(w)
        self.collab_name = QLineEdit(settings.collab_name, placeholderText=tr("Shown to the others, and on your comments"))
        self.collab_name.setMaxLength(40)
        f.addRow(tr("Your name"), self.collab_name)
        self.relay = QLineEdit(settings.collab_relay, placeholderText="https://relay.example.org")
        f.addRow(tr("Relay"), self.relay)
        hint = QLabel(
            tr(
                "Sharing with anyone, anywhere uses iroh. A relay helps the two computers find each other and passes the "
                "traffic on where they cannot connect directly. It sees IP addresses and amounts of data, never your text. "
                "Leave the field empty to use the public relays of iroh's makers. If you run a relay of your own, enter its https address."
            )
        )
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        f.addRow(hint)
        tabs.addTab(_Page(w), tr("Co-working"))

        # Plugins
        p = QWidget()
        pl = QVBoxLayout(p)
        self.plugins = QListWidget()
        for info in plugins:
            it = QListWidgetItem(
                f"{tr(info.name)}  ({tr(info.source)})"
                + (tr("\n  error: {error}", error=info.error) if info.error else f"\n  {tr(info.description)}")
            )
            it.setData(Qt.UserRole, info.id)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if info.id not in settings.disabled_plugins and not info.error else Qt.Unchecked)
            self.plugins.addItem(it)
        pl.addWidget(self.plugins)
        note = QLabel(tr("Changes to plugins apply after a restart. User plugins live in the 'plugins' folder of the config directory."))
        note.setWordWrap(True)
        note.setObjectName("muted")
        pl.addWidget(note)
        tabs.addTab(_Page(p), tr("Plugins"))

        # In the narrow column, the tabs take several rows.
        self.rows = QWidget()
        policy = self.rows.sizePolicy()
        policy.setHeightForWidth(True)
        self.rows.setSizePolicy(policy)
        flow = FlowLayout(self.rows, spacing=4)
        group = QButtonGroup(self)
        for i in range(tabs.count()):
            b = QToolButton(text=tabs.tabText(i), checkable=True, checked=i == 0)
            b.setObjectName("pageButton")
            group.addButton(b, i)
            flow.addWidget(b)
        group.idClicked.connect(lambda i: motion.change(tabs.findChild(QStackedWidget), lambda: tabs.setCurrentIndex(i)))
        tabs.currentChanged.connect(lambda i: group.button(i).setChecked(True))
        self.rows_line = FadeLine(colours.muted if colours else "#808080")

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accepted)
        bb.rejected.connect(self.rejected)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)  # Return means OK, and not the first button of the page
        self.b_ok = bb.button(QDialogButtonBox.Ok)
        self.lay = QVBoxLayout(self)
        self.lay.addWidget(self.rows)
        self.lay.addWidget(self.rows_line)
        self.lay.addWidget(tabs, 1)
        self.lay.addWidget(bb)
        self.set_narrow(False)

    def set_narrow(self, narrow: bool) -> None:
        self.rows.setVisible(narrow)
        self.rows_line.setVisible(narrow)
        self.tabs.tabBar().setVisible(not narrow)
        self.tabs.line.setVisible(not narrow)
        self.palette_row.setDirection(QBoxLayout.TopToBottom if narrow else QBoxLayout.LeftToRight)
        self.lay.setContentsMargins(*((14, 12, 14, 14) if narrow else (12, 12, 12, 12)))
        for form in self.findChildren(QFormLayout):
            form.setRowWrapPolicy(QFormLayout.WrapAllRows if narrow else QFormLayout.DontWrapRows)
            form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)

    def _own_accent(self) -> str:
        """The accent of the palette that is chosen here."""
        it = self.palettes.currentItem() if hasattr(self, "palettes") else None
        roles, dark, name = resolve(it.data(Qt.UserRole) if it else self.s.theme_source, self.appearance.currentData())
        return colors_from_roles(roles, dark, name).accent

    def _fill_palettes(self) -> None:
        self.palettes.clear()
        current = self.s.theme_source
        desk = P.load_desktop_palette()
        entries = [("desktop", tr("Desktop"), tr("Noctalia's current palette, live") if desk else tr("The system's light/dark mode and accent colour"),
                    desk[0] if desk else None)]  # fmt: skip
        entries += [(p.key, p.name, tr("Built in"), p) for p in P.BUILTIN]
        community = P.community_palettes()
        entries += [(p.key, p.name, tr("Community"), p) for p in community]
        for key, name, note, pal in entries:
            it = QListWidgetItem(f"{name}\n{note}")
            it.setData(Qt.UserRole, key)
            it.setIcon(_swatch(pal, self.appearance.currentData() != "light"))
            self.palettes.addItem(it)
            if key == current:
                self.palettes.setCurrentItem(it)
        if self.palettes.currentItem() is None:
            self.palettes.setCurrentRow(1)
        age = P.community_cache_age()
        if community and age is not None:
            days = int(age // 86400)
            when = tr("today") if days == 0 else ntr("{n} day ago", "{n} days ago", days)
            self.community_note.setText(
                tr(
                    "{community} community palettes, downloaded {when} from {source_url}.",
                    community=len(community),
                    when=when,
                    source_url=P.SOURCE_URL,
                )
            )
            self.b_download.setText(tr("Update"))
        else:
            self.community_note.setText(
                tr(
                    "Community palettes come from {source_url}. OpenTeX downloads them once when you ask, and keeps a copy.",
                    source_url=P.SOURCE_URL,
                )
            )
        self._filter_palettes(self.palette_search.text())

    def _filter_palettes(self, text: str) -> None:
        t = text.lower().strip()
        for i in range(self.palettes.count()):
            it = self.palettes.item(i)
            it.setHidden(bool(t) and t not in it.text().lower())

    def _download_palettes(self) -> None:
        from PySide6.QtWidgets import QApplication

        self.b_download.setEnabled(False)
        self.community_note.setText(tr("Downloading…"))
        QApplication.processEvents()
        try:
            P.download_community_palettes()
        except Exception as e:  # noqa: BLE001 - network, JSON
            QMessageBox.warning(self, tr("Community palettes"), tr("The download failed:\n{error}", error=e))
        self.b_download.setEnabled(True)
        self._fill_palettes()

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, tr("Projects folder"), self.projects_dir.text())
        if d:
            self.projects_dir.setText(d)

    def _add_editor(self, form: QFormLayout) -> None:
        """How the source looks and how it is typed."""
        s = self.s
        _section(form, tr("EDITOR"))
        self.auto_font = TextCheck(tr("The monospace font of the interface"), checked=not s.editor_font)
        self.font = FontChoice("fixed", s.editor_font or mono_family())
        self.font.setEnabled(bool(s.editor_font))
        self.auto_font.box.toggled.connect(self.font.setDisabled)
        form.addRow(tr("Font"), self.auto_font)
        form.addRow("", self.font)
        self.size = Stepper(minimum=8, maximum=32, value=s.editor_font_size)
        form.addRow(tr("Font size"), self.size)
        self.tabw = Stepper(minimum=1, maximum=8, value=s.tab_width)
        form.addRow(tr("Indent width"), self.tabw)
        self.wrap = TextCheck(tr("Wrap long lines"), checked=s.word_wrap)
        self.autoclose = TextCheck(tr("Auto-close brackets and $"), checked=s.auto_close_brackets)
        form.addRow(self.wrap)
        form.addRow(self.autoclose)

    def _add_autosaves(self, form: QFormLayout) -> None:
        self.autosave = Stepper(minimum=0, maximum=60000, singleStep=250, value=self.s.auto_save_ms, suffix=" ms")
        self.autosave.setSpecialValueText(tr("off"))
        form.addRow(tr("Auto-save after typing"), self.autosave)
        self.autosaves_dir = QLineEdit(str(autosave.folder(self.s)))
        self._usual = not self.s.autosaves_dir  # it is within the projects folder, and moves along with that
        self.projects_dir.textChanged.connect(self._projects_moved)
        self.autosaves_dir.textEdited.connect(lambda _t: setattr(self, "_usual", False))
        browse = QPushButton(tr("Browse"))
        browse.clicked.connect(self._browse_autosaves)
        row = QHBoxLayout()
        row.addWidget(self.autosaves_dir, 1)
        row.addWidget(browse)
        form.addRow(tr("Autosaves folder"), row)
        self.minutes = _Minutes(minimum=0, maximum=240, value=self.s.autosave_minutes)
        form.addRow(tr("Autosave interval"), self.minutes)
        note = QLabel(tr("Projects are always saved upon compilation, including when compilation is set to occur live or automatically."))
        note.setObjectName("smallNote")
        note.setWordWrap(True)
        form.addRow(note)
        self.kept = Stepper(minimum=1, maximum=99, value=self.s.autosaves_kept)
        self.kept.setToolTip(tr("Of each project. The oldest makes room for a new one."))
        form.addRow(tr("Amount of autosaves retained"), self.kept)

    def _projects_moved(self, folder: str) -> None:
        if self._usual:
            self.autosaves_dir.setText(str(Path(folder.strip() or self.s.projects_dir) / "autosaves"))

    def _browse_autosaves(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("Autosaves folder"), self.autosaves_dir.text())
        if d:
            self._usual = False
            self.autosaves_dir.setText(d)

    def _add_mcp(self, form: QFormLayout, host, colours) -> None:
        """Unlike the rest, this applies at once: the address is only there when the server is."""
        self.mcp, self._c = host, colours
        _section(form, tr("MCP SERVER"))
        self.mcp_on = TextCheck(tr("Open an MCP server"), checked=self.s.mcp_server)
        form.addRow(self.mcp_on)
        self.mcp_state = QLabel()
        self.mcp_state.setWordWrap(True)
        self.mcp_state.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse | Qt.LinksAccessibleByKeyboard)
        self.mcp_state.linkActivated.connect(self._copy_address)
        form.addRow(self.mcp_state)
        self.mcp_writes = TextCheck(tr("Let connected programs change the project's files"), checked=self.s.mcp_writes)
        form.addRow(self.mcp_writes)
        note = QLabel(
            tr(
                "MCP, the Model Context Protocol, is a common language in which AI programs ask other programs for help. While this "
                "server is open, a program such as Claude Code or Cursor that you give the address to can read the project that is open here, "
                "search it, compile it, and see what is wrong with it. Only programs on this computer can reach it. The address works "
                "like a password: give it only to programs that you trust. What they read, they may send to the makers of their AI."
            )
        )
        note.setWordWrap(True)
        note.setObjectName("muted")
        form.addRow(note)
        if host is None:
            self.mcp_on.setEnabled(False)
            self.mcp_writes.setEnabled(False)
            return
        self.mcp_on.box.toggled.connect(self._mcp_switched)
        self.mcp_writes.box.toggled.connect(self._mcp_switched)
        host.changed.connect(self._show_mcp)
        self._mcp_timer = QTimer(self, interval=15000, timeout=self._show_mcp)  # "connected" ends by itself
        self._mcp_timer.start()
        self._show_mcp()

    def _mcp_switched(self) -> None:
        self.s.mcp_server, self.s.mcp_writes = self.mcp_on.isChecked(), self.mcp_writes.isChecked()
        self.s.save()
        self.mcp.follow()

    def _show_mcp(self) -> None:
        server = self.mcp.server
        self.mcp_writes.setVisible(self.mcp_on.isChecked())
        self.mcp_state.setVisible(self.mcp_on.isChecked())
        if server is None:
            self.mcp_state.setText(html.escape(tr("The server could not be opened: {error}", error=self.mcp.trouble)))
            return
        colour = self._c.accent if self._c else "#8b7cf6"
        address = (
            f"<a href='copy' style='color:{colour}; text-decoration:none; font-family:\"{mono_family()}\"'>{html.escape(server.address)}</a>"
        )
        lines = [address, tr("Click the address to copy it.")]
        clients = server.clients()
        for c in clients:
            when = QLocale().toString(QDateTime.fromSecsSinceEpoch(int(c.seen)).time(), QLocale.ShortFormat)
            name = f"{c.name or tr('A program without a name')} {c.version}".strip()
            lines.append(html.escape(tr("Connected: {name}, last heard from at {time}", name=name, time=when)))
        if not clients:
            lines.append(tr("No program is connected."))
        text = "<br>".join(lines)
        if text != self.mcp_state.text():
            self.mcp_state.setText(text)

    def _copy_address(self, _link: str) -> None:
        if self.mcp.server:
            QApplication.clipboard().setText(self.mcp.server.address)
            self.mcp_state.setText(self.mcp_state.text().replace(tr("Click the address to copy it."), tr("Copied.")))
            QTimer.singleShot(2500, self, self._show_mcp)

    def _add_updates(self, form: QFormLayout, updater: Updater | None) -> None:
        self.updater = updater
        self.check_updates = TextCheck(tr("Automatically check for updates when the app launches?"), self.s.check_updates)
        self.update_on_close = TextCheck(
            tr("Keep the app open for a short period of time after “closing” it to automatically install new updates?"),
            self.s.update_on_close,
        )
        _section(form, tr("UPDATES"))
        form.addRow(self.check_updates)
        form.addRow(self.update_on_close)
        self.b_check = QPushButton(tr("Manually check for new updates"))
        self.b_check.setAutoDefault(False)
        self.update_state = QLabel()
        self.update_state.setObjectName("muted")
        self.update_state.setWordWrap(True)
        self.update_state.linkActivated.connect(self._update_link)
        self.update_state.setAlignment(Qt.AlignCenter)
        row = QVBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.b_check, 0, Qt.AlignHCenter)
        row.addWidget(self.update_state)
        form.addRow(row)
        if updater is None:
            self.b_check.setEnabled(False)
            return
        if not updater.way.alone:
            self.update_on_close.setEnabled(False)
            self.update_on_close.setToolTip(tr("This OpenTeX is updated with what installed it."))
        self.b_check.clicked.connect(updater.check)
        updater.changed.connect(self._show_update)
        self._show_update()

    def _show_update(self) -> None:
        up = self.updater
        self.b_check.setEnabled(not up.busy and up.state != updates.READY)
        text = html.escape(up.said).replace("\n", "<br>")
        if up.state == updates.AVAILABLE:
            text += " " + tr('<a href="now">Update now</a>')
        elif up.state == updates.READY:
            text = tr('ver.{version} is ready. <a href="restart">Restart now</a>', version=up.version)
        self.update_state.setText(text)

    def _update_link(self, link: str) -> None:
        if link == "now":
            self.updater.wanted_now(self)
        else:
            window = self.main
            ws = getattr(window, "workspace", None)
            self.rejected.emit()
            QTimer.singleShot(0, lambda: self.updater.restart(window, str(ws.project.root) if ws else ""))

    def apply(self) -> None:
        s = self.s
        s.check_updates = self.check_updates.isChecked()
        s.update_on_close = self.update_on_close.isChecked()
        s.projects_dir = self.projects_dir.text().strip() or s.projects_dir
        folder = self.autosaves_dir.text().strip()
        s.autosaves_dir = "" if not folder or Path(folder) == Path(s.projects_dir) / "autosaves" else folder
        s.autosave_minutes = self.minutes.value()
        s.autosaves_kept = self.kept.value()
        s.language = self.language.currentData()
        s.appearance = self.appearance.currentData()
        s.accent = self.accent.accent
        s.animations = not self.still.isChecked()
        s.scroll_shadows = self.shadows.isChecked()
        it = self.palettes.currentItem()
        if it is not None:
            s.theme_source = it.data(Qt.UserRole)
        s.editor_font = "" if self.auto_font.isChecked() else self.font.currentData()
        s.display_font = "" if self.auto_display.isChecked() else self.display.currentData()
        s.ui_font, s.second_font, s.mono_font = (b.currentData() for b in (self.ui_font, self.second_font, self.mono_font))
        s.editor_font_size = self.size.value()
        s.tab_width = self.tabw.value()
        s.word_wrap = self.wrap.isChecked()
        s.auto_close_brackets = self.autoclose.isChecked()
        s.auto_save_ms = self.autosave.value()
        s.auto_compile = self.autocompile.isChecked()
        s.live_compile = self.live.isChecked()
        s.fetch_packages = self.fetch.isChecked()
        s.backend = self.backend.currentData()
        s.collab_name = self.collab_name.text().strip()
        relay = self.relay.text().strip()
        if not relay or relay_host(relay):
            s.collab_relay = relay_host(relay) or ""
        s.ai_active = self.ai_active.isChecked()
        s.ai_dialogue = self.ai_dialogue.isChecked()
        s.ai_provider = self.provider.currentData()
        s.ai_base_url = self.base_url.text().strip()
        s.ai_model = self.model.text().strip()
        ai.set_key(s.ai_provider, self.key.text().strip())
        s.disabled_plugins = [
            self.plugins.item(i).data(Qt.UserRole) for i in range(self.plugins.count()) if self.plugins.item(i).checkState() != Qt.Checked
        ]
        s.save()


class SettingsDialog(QDialog):
    """The settings in a window of their own."""

    def __init__(self, form: SettingsForm, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Settings"))
        self.form = form
        form.set_narrow(False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(form)
        form.show()
        for b in form.findChildren(QPushButton):
            b.setAutoDefault(False)
        form.b_ok.setDefault(True)
        self.resize(max(560, form.tabs.tabBar().sizeHint().width() + 32), 480)  # all tabs, in any language


class ProjectSettingsDialog(QDialog):
    def __init__(self, project: Project, parent=None):
        super().__init__(parent)
        self.p = project
        self.setWindowTitle(tr("Project settings — {name}", name=project.name))
        f = QFormLayout()
        self.name = QLineEdit(project.meta.name)
        f.addRow(tr("Name"), self.name)
        self.main = _combo(project.tex_files() or [project.meta.main], project.meta.main)
        f.addRow(tr("Main document"), self.main)
        self.engine = _combo(ENGINES, project.meta.engine)
        f.addRow(tr("Engine"), self.engine)
        eff = project.effective_engine()
        if eff != project.meta.engine:
            n = QLabel(tr("The main file asks for {eff} with a % !TEX program comment; that wins.", eff=eff))
            n.setObjectName("muted")
            n.setWordWrap(True)
            f.addRow(n)
        self.bib = _combo(BIB_TOOLS, project.meta.bib_tool)
        f.addRow(tr("Bibliography"), self.bib)
        self.backend = _combo(BACKENDS, project.meta.backend)
        f.addRow(tr("Backend"), self.backend)
        n = QLabel(tr("Shell escape, embedded code, and scripts are permitted in the popover under the sliders button."))
        n.setObjectName("muted")
        n.setWordWrap(True)
        f.addRow(n)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(f)
        lay.addWidget(bb)

    def apply(self):
        m = self.p.meta
        m.name = self.name.text().strip() or m.name
        m.main = self.main.currentData()
        m.engine = self.engine.currentData()
        m.bib_tool = self.bib.currentData()
        m.backend = self.backend.currentData()
        self.p.save_meta()
