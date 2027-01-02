"""Theme: a palette turned into interface colours, a Qt palette, and a stylesheet.

The look follows macOS / SwiftUI conventions: a tinted sidebar, a flat
unified toolbar, hairline separators, generous rounding, and one accent
colour. Every colour comes from the active palette (see core/palettes.py),
so community palettes and the desktop's own colours restyle everything.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from importlib import resources

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

from opentex.core import palettes as P
from opentex.core.i18n import tr


@dataclass(frozen=True)
class Colors:
    dark: bool
    name: str
    # surfaces
    bg: str  # window / content
    sidebar: str
    toolbar: str
    surface: str  # editor, inputs
    surface2: str  # raised: cards, popovers, tab strip
    card: str
    border: str  # hairline separators
    hover: str
    pressed: str
    # text
    text: str
    muted: str
    faint: str
    # accent
    accent: str
    on_accent: str
    accent_soft: str
    # states
    error: str
    warning: str
    success: str
    # editor
    command: str
    environment: str
    math: str
    comment: str
    brace: str
    argument: str
    number: str
    current_line: str
    selection: str
    logo: str  # the text logo's colour


def _system_variant() -> tuple[dict[str, str], bool]:
    """Roles from the platform palette (macOS, Windows, KDE, GNOME…)."""
    pal = QGuiApplication.palette()
    dark = system_is_dark()

    def c(role) -> str:
        return pal.color(role).name()

    accent = c(QPalette.Accent) if hasattr(QPalette, "Accent") else c(QPalette.Highlight)
    window = c(QPalette.Window)
    text = c(QPalette.WindowText)
    if dark != P.is_dark(window):  # platform palette not following the scheme (e.g. Fusion)
        base = P.builtin("OpenTeX").variant(dark)
        return {**base, "primary": accent, "hover": accent}, dark
    return (
        P._normalise({
            "primary": accent, "on_primary": "#ffffff", "surface": window, "on_surface": text,
            "surface_container": P.mix(window, text, 0.05), "on_surface_variant": P.mix(text, window, 0.4),
            "outline_variant": P.mix(window, text, 0.14), "error": "#e5484d",
        }),
        dark,
    )  # fmt: skip


def system_is_dark() -> bool:
    hints = QGuiApplication.styleHints()
    try:
        scheme = hints.colorScheme()
        if scheme != Qt.ColorScheme.Unknown:
            return scheme == Qt.ColorScheme.Dark
    except AttributeError:  # Qt < 6.5
        pass
    return QGuiApplication.palette().color(QPalette.Window).lightness() < 128


def resolve(source: str, appearance: str) -> tuple[dict[str, str], bool, str]:
    """(roles, dark, name) for a theme source and an appearance (dark | light | system)."""
    want_dark = system_is_dark() if appearance == "system" else appearance != "light"
    if source == "desktop":
        got = P.load_desktop_palette()
        if got:
            pal, mode = got
            return pal.variant(mode == "dark"), mode == "dark", "Desktop (Noctalia)"
        roles, dark = _system_variant()
        return roles, dark, tr("Desktop")
    pal = P.find(source) or P.builtin()
    return pal.variant(want_dark), want_dark, pal.name


def with_accent(roles: dict[str, str], accent: str) -> dict[str, str]:
    """The palette with another accent, a little lighter or darker where it could hardly be seen."""
    if not re.fullmatch("#[0-9a-fA-F]{6}", accent):
        return roles
    accent = P.readable(accent, roles["surface"], 2.6)
    return {**roles, "primary": accent, "hover": accent, "on_primary": "#ffffff" if P.contrast("#ffffff", accent) >= 3 else "#000000"}


def colors_from_roles(r: dict[str, str], dark: bool, name: str = "") -> Colors:
    mix, readable = P.mix, P.readable
    surface, text = r["surface"], r["on_surface"]
    # Some palettes use on_surface for muted text and on_surface_variant for the
    # bright one: take whichever contrasts more as the main text colour.
    if P.contrast(r["on_surface_variant"], surface) > P.contrast(text, surface) + 1.5:
        text, muted = r["on_surface_variant"], r["on_surface"]
    else:
        muted = r["on_surface_variant"]
    text = readable(text, surface, 7.0)
    muted = readable(mix(muted, surface, 0.1), surface, 3.2)
    accent = readable(r["primary"], surface, 2.6)
    container = r["surface_container"]
    if P.contrast(container, surface) < 1.04:  # flat palettes: derive a tint
        container = mix(surface, text, 0.045 if dark else 0.035)
    sidebar = mix(container, surface, 0.25)
    return Colors(
        dark=dark,
        name=name,
        bg=surface,
        sidebar=sidebar,
        toolbar=mix(surface, container, 0.5),
        surface=surface,
        surface2=container,
        card=mix(surface, text, 0.07 if dark else 0.0) if dark else "#ffffff",
        border=mix(surface, text, 0.13 if dark else 0.11),
        hover=mix(surface, text, 0.08 if dark else 0.06),
        pressed=mix(surface, text, 0.14 if dark else 0.11),
        text=text,
        muted=muted,
        faint=mix(muted, surface, 0.35),
        accent=accent,
        on_accent=r["on_primary"]
        if P.contrast(r["on_primary"], r["primary"]) >= 3
        else ("#ffffff" if P.is_dark(r["primary"]) else "#000000"),
        accent_soft=mix(surface, accent, 0.22 if dark else 0.14),
        error=readable(r["error"], surface, 3.0),
        warning=readable(mix(r["tertiary"], "#f5a524", 0.5), surface, 2.6),
        success=readable(mix(r["secondary"], "#30d158", 0.6), surface, 2.6),
        command=readable(accent, surface, 3.5),
        environment=readable(r["secondary"], surface, 3.5),
        math=readable(r["tertiary"], surface, 3.5),
        comment=readable(mix(muted, surface, 0.15), surface, 2.4),
        brace=readable(mix(text, accent, 0.35), surface, 3.0),
        argument=readable(mix(r["secondary"], text, 0.4), surface, 3.5),
        number=readable(mix(r["tertiary"], r["error"], 0.4), surface, 3.5),
        current_line=mix(surface, text, 0.045 if dark else 0.035),
        selection=mix(surface, accent, 0.35 if dark else 0.25),
        logo="#ffffff" if dark else text,
    )


def colors_for(dark: bool, accent: str | None = None) -> Colors:
    """OpenTeX's own palette (used by tests and as a fallback)."""
    roles = dict(P.builtin().variant(dark))
    if accent:
        roles["primary"] = accent
    return colors_from_roles(roles, dark, "OpenTeX")


# The interface has three voices: the system's own font, a display face for titles, menus, and the status totals, and
# a monospaced one for code. Of the display faces, OpenTeX brings the last one along; the monospaced ones are used if
# installed, else the system's. The settings name four, as the titles can have another face than the menus.
DISPLAY_FONTS = ("ABC Arizona Flare", "Alegreya Sans")
EMBEDDED = ("AlegreyaSans-Regular.ttf", "AlegreyaSans-Bold.ttf")
MONO_FONTS = ("Monocraft Nerd Font", "Monocraft")
STRIP = 47  # height of the strips above the sidebar, the editor, and the PDF
_chosen = {"title": "", "ui": "", "second": "", "mono": ""}
_system: list[str] = []  # the family the application began with
_embedded: list[int] = []  # what Qt calls the fonts that OpenTeX brings along


def set_fonts(title: str = "", ui: str = "", second: str = "", mono: str = "") -> None:
    """The user's choices; an empty name means automatic."""
    _chosen.update(title=title, ui=ui, second=second, mono=mono)


def families() -> list[str]:
    """Every font there is: the system's, and OpenTeX's own."""
    if not _embedded:
        there = DISPLAY_FONTS[-1] in QFontDatabase.families()  # installed: with all its weights
        for name in () if there else EMBEDDED:
            data = (resources.files("opentex") / "data" / "fonts" / name).read_bytes()
            _embedded.append(QFontDatabase.addApplicationFontFromData(QByteArray(data)))
        _embedded.append(-1)
    return QFontDatabase.families()


def _family(chosen: str, wanted: tuple[str, ...], fallback: str) -> str:
    have = set(families())
    return next((f for f in (chosen, *wanted) if f and f in have), fallback)


def title_family() -> str:
    return _family(_chosen["title"], DISPLAY_FONTS, ui_font().family())


def display_family() -> str:
    return _family(_chosen["second"], DISPLAY_FONTS, ui_font().family())


def default_font(kind: str) -> str:
    """The name of the preferred font, or nothing if that is the system's."""
    return _family("", {"ui": (), "mono": MONO_FONTS}.get(kind, DISPLAY_FONTS), "")


def mono_family() -> str:
    return _family(_chosen["mono"], MONO_FONTS, QFontDatabase.systemFont(QFontDatabase.FixedFont).family())


def ui_font() -> QFont:
    f = QGuiApplication.font()
    if not _system:
        _system.append(".AppleSystemUIFont" if sys.platform == "darwin" else f.family())
    f.setFamily(_family(_chosen["ui"], (), _system[0]))
    if f.pointSizeF() < 12.5 and sys.platform == "darwin":
        f.setPointSizeF(13)
    if hasattr(QFont, "Tag"):  # not in Qt 5
        f.setFeature(QFont.Tag("lnum"), 1)  # figures as high as capitals: Alegreya Sans has others by default
    return f


def apply_theme(app: QApplication, source: str = "opentex:OpenTeX", appearance: str = "dark", accent: str = "") -> Colors:
    roles, dark, name = resolve(source, appearance)
    c = colors_from_roles(with_accent(roles, accent), dark, name)
    app.setStyle("Fusion")
    app.setFont(ui_font())
    pal = QPalette()
    for role, col in (
        (QPalette.Window, c.bg), (QPalette.WindowText, c.text), (QPalette.Base, c.surface),
        (QPalette.AlternateBase, c.surface2), (QPalette.Text, c.text), (QPalette.Button, c.surface2),
        (QPalette.ButtonText, c.text), (QPalette.ToolTipBase, c.surface2), (QPalette.ToolTipText, c.text),
        (QPalette.PlaceholderText, c.faint), (QPalette.Highlight, c.selection), (QPalette.HighlightedText, c.text),
        (QPalette.Link, c.accent), (QPalette.Light, c.hover), (QPalette.Midlight, c.border), (QPalette.Mid, c.border),
        (QPalette.Dark, c.border), (QPalette.Shadow, "#000000"), (QPalette.BrightText, c.on_accent),
    ):  # fmt: skip
        pal.setColor(role, QColor(col))
    if hasattr(QPalette, "Accent"):
        pal.setColor(QPalette.Accent, QColor(c.accent))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(c.faint))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet(c))
    return c


def stylesheet(c: Colors) -> str:
    title, display, mono = title_family(), display_family(), mono_family()
    return f"""
    * {{ outline: none; }}
    QMainWindow, QDialog, QWidget#page {{ background: {c.bg}; }}
    QToolTip {{ background: {c.surface2}; color: {c.text}; border: 1px solid {c.border}; border-radius: 6px; padding: 4px 8px; }}

    QLabel#tipText {{ background: transparent; color: {c.text}; }}

    /* unified toolbar */
    QToolBar#titlebar {{ background: {c.toolbar}; border: none; border-top: 1px solid {c.border}; padding: 0; spacing: 0; }}
    QToolBar#titlebar[joined="true"] {{ border-top: none; }}
    QToolBar#unified {{ background: {c.toolbar}; border: none; border-bottom: 1px solid {c.border}; padding: 7px 14px; spacing: 7px; }}
    QToolBar#unified::separator {{ background: {c.faint}; width: 1px; margin: 5px 6px; }}
    QToolBar#unified QToolButton {{ border: none; border-radius: 7px; padding: 5px 7px; color: {c.text}; }}
    QToolBar#unified QToolButton#quick {{ padding: 0; border-radius: 5px; }}
    QToolBar#unified QToolButton:hover {{ background: {c.hover}; }}
    QToolBar#unified QToolButton:pressed, QToolBar#unified QToolButton:checked {{ background: {c.pressed}; }}
    QToolBar#unified QToolButton#typeset {{ background: {c.accent}; color: {c.on_accent}; font-family: '{display}'; font-weight: bold; font-size: 15px; padding: 4px 11px; border-radius: 7px; margin-right: 8px; }}
    QToolBar#unified QToolButton#typeset:hover {{ background: {P.mix(c.accent, c.text, 0.12)}; }}
    QLabel#windowTitle {{ font-family: '{title}'; font-weight: bold; font-size: 15px; color: {c.text}; }}
    QWidget#assetForm {{ background: transparent; }}
    QScrollArea#assetPage, QScrollArea#assetPage > QWidget {{ background: transparent; }}
    QListWidget#assetList {{ background: {c.hover}; border: none; border-radius: 8px; padding: 4px; }}
    QListWidget#assetList::item {{ padding: 6px 8px; border-radius: 6px; }}
    QSlider {{ background: transparent; }}
    QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {c.hover}; }}
    QSlider::sub-page:horizontal {{ height: 4px; border-radius: 2px; background: {c.accent}; }}
    QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background: {c.text}; }}
    QSlider::handle:horizontal:focus {{ background: {c.accent}; }}
    QSlider:disabled::sub-page:horizontal {{ background: {c.border}; }}
    QLabel#assetPicture {{ background: {c.hover}; border-radius: 8px; color: {c.muted}; font-size: 11px; }}
    QTableWidget#cells {{ background: {c.surface}; border: 1px solid {c.border}; border-radius: 8px; gridline-color: {c.border}; }}
    QTableWidget#cells QHeaderView::section, QTableWidget#cells QTableCornerButton::section {{ background: {c.hover}; color: {c.muted}; border: none; padding: 3px; font-size: 11px; }}
    QTableWidget#cells QLineEdit {{ border-radius: 0; padding: 0 4px; }}
    QLabel#texWhy {{ color: {c.muted}; }}
    QLabel#windowSubtitle {{ font-family: '{title}'; font-size: 13px; color: {c.muted}; }}

    /* segmented control */
    QFrame#segmented {{ background: {c.surface2}; border: 1px solid {c.border}; border-radius: 8px; qproperty-pill: {c.card if not c.dark else c.pressed}; }}
    QFrame#segmentedBare {{ background: {c.bg}; border: none; qproperty-pill: {c.pressed}; }}
    QFrame#segmentedBare QToolButton {{ border: none; border-radius: 6px; padding: 4px 10px; margin: 0 1px; }}
    QFrame#segmentedBare QToolButton:hover {{ background: {c.hover}; }}
    QFrame#segmentedBare QToolButton:checked {{ background: transparent; }}
    QFrame#segmented QToolButton {{ border: none; border-radius: 6px; padding: 3px 9px; margin: 1px; color: {c.muted}; }}
    QFrame#segmented QToolButton:hover {{ color: {c.text}; }}
    QFrame#segmented QToolButton:checked {{ background: transparent; color: {c.text}; }}

    /* buttons */
    QPushButton {{ background: {c.surface2}; color: {c.text}; border: 1px solid {c.border}; border-radius: 8px; padding: 6px 14px; }}
    QPushButton:hover {{ background: {c.hover}; }}
    QPushButton:pressed {{ background: {c.pressed}; }}
    QPushButton:default, QPushButton#primary {{ background: {c.accent}; color: {c.on_accent}; border: 1px solid {c.accent}; font-weight: 600; }}
    QPushButton:default {{ padding: 6px 10px; }}  /* its bold text was measured as a regular one */
    QPushButton#primary:hover {{ background: {P.mix(c.accent, c.text, 0.12)}; }}
    QPushButton#splitMain, QToolButton#splitMore {{ background: {c.accent}; color: {c.on_accent}; border: none; font-weight: 600; }}
    QPushButton#splitMain {{ padding: 7px 10px; border-radius: 0; border-top-left-radius: 8px; border-bottom-left-radius: 8px; }}
    QToolButton#splitMore {{ padding: 0 7px; border-left: 1px solid {P.mix(c.accent, c.on_accent, 0.45)}; border-radius: 0;
        border-top-right-radius: 8px; border-bottom-right-radius: 8px; }}
    QToolButton#splitMore::menu-indicator {{ image: none; width: 0; }}
    QPushButton#splitMain:hover, QToolButton#splitMore:hover {{ background: {P.mix(c.accent, c.text, 0.12)}; }}
    QPushButton#plain {{ background: transparent; border: none; color: {c.accent}; padding: 4px 6px; }}
    QPushButton#plain:hover {{ text-decoration: underline; }}
    QToolButton {{ border: none; border-radius: 6px; padding: 3px; color: {c.text}; }}
    QToolButton:hover {{ background: {c.hover}; }}
    QToolButton:checked {{ background: {c.pressed}; }}

    /* inputs */
    QLineEdit, QComboBox, QSpinBox, QPlainTextEdit#plain, QTextBrowser, QFontComboBox {{
        background: {c.surface2}; color: {c.text}; border: 1px solid {c.border}; border-radius: 7px; padding: 5px 8px;
        selection-background-color: {c.selection}; selection-color: {c.text}; }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit#plain:focus {{ border: 1px solid {c.accent}; }}
    QLineEdit#search {{ border-radius: 9px; padding: 6px 10px; }}
    QComboBox::drop-down {{ border: none; width: 18px; }}
    QComboBox QAbstractItemView {{ background: {c.surface2}; border: 1px solid {c.border}; border-radius: 8px; padding: 4px;
        selection-background-color: {c.accent}; selection-color: {c.on_accent}; }}
    QCheckBox {{ spacing: 8px; color: {c.text}; }}
    QDialogButtonBox {{ dialogbuttonbox-buttons-have-icons: 0; }}
    QLineEdit#titleField {{ padding: 0 8px; }}

    /* sidebar and lists */
    QWidget#sidebar, QWidget#sidebar QTreeView, QWidget#sidebar QTreeWidget, QWidget#sidebar QListWidget {{ background: {c.sidebar}; border: none; }}
    QWidget#sidebar QLabel#muted, QWidget#sidebar QTextBrowser {{ font-size: 12px; }}
    QTextBrowser#problems {{ background: {c.sidebar}; border: none; border-radius: 0; }}
    QWidget#sidebarTabs {{ background: {c.sidebar}; border-bottom: 1px solid {c.border}; }}
    QTreeView, QTreeWidget, QListWidget, QListView {{ background: {c.bg}; border: none; color: {c.text}; }}
    QTreeView::item, QTreeWidget::item, QListWidget::item {{ padding: 3px 4px; border-radius: 6px; }}
    QTreeView::item:hover, QTreeWidget::item:hover, QListWidget::item:hover {{ background: {c.hover}; }}
    QTreeView::item:selected, QTreeWidget::item:selected, QListWidget::item:selected {{ background: {c.accent_soft}; color: {c.text}; }}
    QListWidget::item:disabled {{ color: {c.faint}; background: transparent; }}
    QTreeWidget#outline {{ padding-top: 8px; }}
    QHeaderView::section {{ background: {c.bg}; color: {c.muted}; border: none; border-bottom: 1px solid {c.border}; padding: 4px 6px; }}
    QTreeView#fileTree {{ selection-background-color: transparent; show-decoration-selected: 0; }}
    QTreeView#fileTree::item {{ padding: 3px 2px; border-radius: 0; }}
    QTreeView#fileTree::item:hover, QTreeView#fileTree::item:selected {{ background: transparent; }}
    QLabel#smallNote {{ color: {c.muted}; font-size: 11px; }}
    QLabel#sidebarTitle {{ color: {c.muted}; font-size: 12px; font-weight: 600; letter-spacing: 0.4px; }}
    QWidget#sidebar > QFrame#segmentedBare {{ background: transparent; }}
    QWidget#sidebar QLabel#sidebarTitle {{ padding: 13px 14px 5px 14px; }}
    QWidget#sidebar QLabel#sidebarTitle[files="true"] {{ padding-bottom: 1px; }}
    QLabel#sectionTitle {{ color: {c.muted}; font-size: 11px; font-weight: 600; letter-spacing: 0.4px; }}

    /* the column at the right edge */
    QWidget#sidePanel {{ background: {c.bg}; }}
    QToolButton#pageButton {{ border-radius: 7px; padding: 5px 11px; color: {c.muted}; }}
    QToolButton#pageButton:checked {{ background: {c.surface2}; color: {c.text}; }}
    QListWidget#palette::item {{ padding: 0; }}

    /* editor tabs */
    QTabWidget#editorTabs::pane {{ border: none; }}
    QTabBar {{ background: transparent; }}
    QTabBar::tab {{ background: transparent; color: {c.muted}; padding: 6px 14px; margin: 4px 2px 4px 2px; border-radius: 7px; }}
    QTabBar#editorTabBar {{ border-bottom: 1px solid {c.border}; }}
    QTabBar#editorTabBar::tab {{ height: 20px; margin: 7px 0 7px 7px; }}
    QWidget#stripFill {{ background: {c.bg}; border-bottom: 1px solid {c.border}; }}
    QTabBar::tab:selected {{ background: {c.surface2}; color: {c.text}; }}
    QTabBar[smooth="true"] {{ qproperty-pill: {c.surface2}; }}
    QTabBar[smooth="true"]::tab:selected {{ background: transparent; }}
    QTabBar::tab:hover:!selected {{ background: {c.hover}; }}
    QTabWidget::pane {{ border: none; }}
    QToolButton#tabClose {{ padding: 1px; border-radius: 4px; }}
    QToolButton#tabClose:hover {{ background: {c.pressed}; }}
    QTabWidget#prefs QTabBar::tab, QTabBar#galleryTabs::tab {{ padding: 6px 16px; }}
    QTabWidget#prefs::pane {{ margin-top: 9px; }}

    /* splitters, scrollbars */
    QSplitter::handle {{ background: {c.border}; }}
    QSplitter::handle:horizontal {{ width: 1px; }}
    QSplitter#apart::handle {{ background: transparent; }}
    QFrame#card {{ background: {c.surface2}; border: 1px solid {c.border}; border-radius: 7px; }}
    QFrame#card QListWidget {{ background: transparent; }}
    QSplitter::handle:vertical {{ height: 1px; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
    QScrollBar::handle {{ background: {P.mix(c.bg, c.text, 0.25)}; border-radius: 3px; min-height: 28px; min-width: 28px; }}
    QScrollBar::handle:hover {{ background: {P.mix(c.bg, c.text, 0.4)}; }}
    QScrollArea#choices QScrollBar:vertical {{ background: {c.surface2}; border: 1px solid {c.border}; width: 12px; margin: 0; border-radius: 6px; }}
    QScrollArea#choices QScrollBar::handle {{ background: {P.mix(c.bg, c.text, 0.55)}; margin: 2px; border-radius: 3px; }}
    QScrollArea#choices QScrollBar::handle:hover {{ background: {P.mix(c.bg, c.text, 0.7)}; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none; height: 0; width: 0; }}

    /* typeset bar */
    QWidget#typesetBar {{ background: {c.toolbar}; border-top: 1px solid {c.border}; }}
    QWidget#typesetBar QLabel {{ color: {c.muted}; }}
    QWidget#typesetBar QLabel#totals {{ font-family: '{display}'; }}
    QWidget#typesetBar QToolButton {{ font-family: '{mono}'; color: {c.muted}; padding: 2px 6px; }}
    QFrame#barLine {{ background: {c.border}; border: none; }}
    QWidget#typesetBar QToolButton:hover {{ color: {c.text}; }}
    QWidget#pdfBar {{ background: {c.bg}; border-bottom: 1px solid {c.border}; }}
    QWidget#pdfBar QLabel {{ font-family: '{display}'; color: {c.muted}; }}
    QWidget#pdfPane {{ background: {P.mix(c.bg, "#000000", 0.18 if c.dark else 0.06)}; }}

    QFrame#quickLine {{ background: {c.faint}; border: none; }}
    QComboBoxPrivateContainer {{ background: transparent; border: none; }}
    QMenu {{ background: {c.surface2}; color: {c.text}; border: 1px solid {c.border}; border-radius: 9px; padding: 5px; }}
    QMenu::item {{ padding: 5px 22px 5px 12px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {c.accent}; color: {c.on_accent}; }}
    QMenu::separator {{ height: 1px; background: {c.border}; margin: 4px 6px; }}
    QMenuBar {{ background: {c.bg}; color: {c.text}; font-family: '{display}'; }}
    QToolBar#titlebar QMenuBar {{ background: transparent; }}
    QMenuBar::item {{ background: transparent; padding: 3px 7px; }}
    QMenuBar::item:selected {{ background: {c.hover}; border-radius: 5px; }}
    QStatusBar {{ background: {c.toolbar}; color: {c.muted}; border-top: 1px solid {c.border}; }}
    QDockWidget {{ color: {c.text}; }}
    QMainWindow::separator {{ background: {c.border}; width: 1px; height: 1px; }}
    QLabel#muted {{ color: {c.muted}; }}
    QFrame#texNotice {{ background: {c.toolbar}; border: none; border-top: 1px solid {c.border}; }}
    QFrame#texNotice QLabel {{ background: transparent; }}
    QFrame#texNotice QProgressBar {{ background: {c.hover}; border: none; border-radius: 3px; }}
    QFrame#texNotice QProgressBar::chunk {{ background: {c.accent}; border-radius: 3px; }}
    QFrame#noteCard {{ background: {c.hover}; border: 1px solid {c.border}; border-radius: 8px; }}
    QFrame#noteCard QLabel {{ background: transparent; }}
    QToolButton#noteAction {{ color: {c.accent}; border: none; background: transparent; padding: 1px 5px; font-size: 12px; }}
    QToolButton#noteAction:hover {{ background: {c.pressed}; border-radius: 5px; }}
    QLabel#h1 {{ font-size: 26px; font-weight: 700; color: {c.text}; }}
    QLabel#h2 {{ font-size: 15px; font-weight: 600; color: {c.text}; }}
    QLabel#cardTitle {{ font-weight: 600; color: {c.text}; }}
    QLabel#cardSubtitle {{ color: {c.muted}; font-size: 11px; }}
    QDialog#sheet {{ background: {c.bg}; }}
    """
