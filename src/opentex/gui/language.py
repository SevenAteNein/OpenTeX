"""The interface's language: chosen in the settings, or the system's."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QLibraryInfo, QLocale, QTranslator

from opentex.core import i18n
from opentex.core.i18n import N

# What Qt writes on its own buttons and menus. Not every build of Qt comes with its translations.
QT_TEXTS = (
    N("OK"), N("Cancel"), N("&Yes"), N("&No"), N("Close"), N("Save"), N("Open"), N("Apply"), N("Discard"),
    N("&Undo"), N("&Redo"), N("Cu&t"), N("&Copy"), N("&Paste"), N("Delete"), N("Select All"), N("Copy &Link Location"),
)  # fmt: skip


class _OwnTexts(QTranslator):
    def translate(self, _context, text, _disambiguation=None, _n=-1):
        # None: not known here, ask the next one. An empty text would be shown as such.
        return i18n.tr(text) if text in QT_TEXTS and i18n.language() != i18n.SOURCE else None

    def isEmpty(self) -> bool:  # noqa: N802
        return False


_installed: list[QTranslator] = []


def apply(wanted: str) -> str:
    """Use this language (a code, or "" for the system's) for all that is built from now on."""
    system = QLocale.system()
    code = wanted if wanted in i18n.languages() else i18n.best(system.uiLanguages())
    i18n.use(code)
    QLocale.setDefault(system if system.name().split("_")[0] == code.split("_")[0] else QLocale(code))
    while _installed:
        QCoreApplication.removeTranslator(_installed.pop())
    if code != i18n.SOURCE:
        qt = QTranslator()
        if qt.load(f"qtbase_{code}", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
            _installed.append(qt)
        _installed.append(_OwnTexts())  # the last one is asked first
        for t in _installed:
            QCoreApplication.installTranslator(t)
    return code
