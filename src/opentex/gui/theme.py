"""Light and dark palettes plus a small stylesheet."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication


@dataclass(frozen=True)
class Colors:
    dark: bool
    bg: str
    surface: str
    surface2: str
    border: str
    text: str
    muted: str
    accent: str
    # syntax
    command: str
    environment: str
    math: str
    comment: str
    brace: str
    argument: str
    number: str
    error: str
    warning: str
    current_line: str


def colors_for(dark: bool, accent: str = "#7c3aed") -> Colors:
    if dark:
        return Colors(
            True,
            "#16161d",
            "#1e1e27",
            "#262632",
            "#33333f",
            "#e6e6ef",
            "#9a9aae",
            accent,
            "#c4a5ff",
            "#ff9e64",
            "#7dcfff",
            "#6b7089",
            "#e0af68",
            "#9ece6a",
            "#ff9e64",
            "#f7768e",
            "#e0af68",
            "#22222c",
        )
    return Colors(
        False,
        "#f6f6f9",
        "#ffffff",
        "#f0f0f5",
        "#dcdce4",
        "#1d1d27",
        "#6b6b80",
        accent,
        "#6d28d9",
        "#c2410c",
        "#0369a1",
        "#8a8aa0",
        "#b45309",
        "#15803d",
        "#c2410c",
        "#dc2626",
        "#d97706",
        "#f3f0ff",
    )


def system_is_dark() -> bool:
    hints = QGuiApplication.styleHints()
    try:
        return hints.colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:  # Qt < 6.5
        return QGuiApplication.palette().color(QPalette.Window).lightness() < 128


def apply_theme(app: QApplication, mode: str, accent: str) -> Colors:
    dark = system_is_dark() if mode == "system" else mode == "dark"
    c = colors_for(dark, accent)
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(c.bg))
    pal.setColor(QPalette.WindowText, QColor(c.text))
    pal.setColor(QPalette.Base, QColor(c.surface))
    pal.setColor(QPalette.AlternateBase, QColor(c.surface2))
    pal.setColor(QPalette.Text, QColor(c.text))
    pal.setColor(QPalette.Button, QColor(c.surface2))
    pal.setColor(QPalette.ButtonText, QColor(c.text))
    pal.setColor(QPalette.ToolTipBase, QColor(c.surface))
    pal.setColor(QPalette.ToolTipText, QColor(c.text))
    pal.setColor(QPalette.PlaceholderText, QColor(c.muted))
    pal.setColor(QPalette.Highlight, QColor(c.accent))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.Link, QColor(c.accent))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(c.muted))
    app.setPalette(pal)
    app.setStyleSheet(
        f"""
        QToolBar {{ border: none; spacing: 4px; padding: 4px; background: {c.bg}; }}
        QToolButton {{ padding: 4px 8px; border-radius: 6px; }}
        QToolButton:hover {{ background: {c.surface2}; }}
        QPushButton {{ padding: 5px 12px; border-radius: 6px; border: 1px solid {c.border}; background: {c.surface}; }}
        QPushButton:hover {{ border-color: {c.accent}; }}
        QPushButton#primary {{ background: {c.accent}; color: white; border: none; font-weight: 600; }}
        QLineEdit, QComboBox, QSpinBox, QPlainTextEdit#plain, QTextBrowser {{
            border: 1px solid {c.border}; border-radius: 6px; padding: 4px; background: {c.surface}; }}
        QTabBar::tab {{ padding: 5px 12px; border: none; background: transparent; color: {c.muted}; }}
        QTabBar::tab:selected {{ color: {c.text}; border-bottom: 2px solid {c.accent}; }}
        QTreeView, QListView, QListWidget, QTreeWidget {{ border: none; background: {c.bg}; }}
        QSplitter::handle {{ background: {c.border}; }}
        QStatusBar {{ background: {c.bg}; color: {c.muted}; }}
        QDockWidget::title {{ padding: 4px; background: {c.bg}; }}
        QLabel#muted {{ color: {c.muted}; }}
        QLabel#h1 {{ font-size: 22px; font-weight: 700; }}
        QLabel#h2 {{ font-size: 15px; font-weight: 600; }}
        QFrame#card {{ background: {c.surface}; border: 1px solid {c.border}; border-radius: 10px; }}
        QFrame#card:hover {{ border-color: {c.accent}; }}
        """
    )
    return c
