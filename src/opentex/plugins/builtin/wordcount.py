"""Word count: a "Word count" command with details (the typeset bar shows the project's total)."""

from opentex.core.i18n import N, tr
from opentex.core.latex import count_words
from opentex.core.texmacs_words import count_texmacs

PLUGIN = {"id": "wordcount", "name": N("Word count"), "description": N("Words in the current document, texcount-style.")}


def activate(api):
    def details():
        from PySide6.QtCore import QLocale
        from PySide6.QtWidgets import QMessageBox

        ws = api.workspace
        rel = ws.current_rel() if ws else None
        if rel and rel.endswith(".tm"):
            ws.tabs.currentWidget().save(True)
            wc = count_texmacs((ws.project.root / rel).read_bytes())
        else:
            wc = count_words(api.current_text())
        number = QLocale().toString
        QMessageBox.information(
            api.host,
            tr("Word count"),
            "\n".join(
                (
                    tr("Words: {n}", n=number(wc.words)),
                    tr("Characters (no spaces): {n}", n=number(wc.characters)),
                    tr("Headings: {n}", n=wc.headers),
                    tr("Floats: {n}", n=wc.floats),
                    tr("Inline math: {n}", n=wc.math_inline),
                    tr("Display math: {n}", n=wc.math_display),
                )
            ),
        )

    api.add_command("wordcount.show", tr("Word count of the current file"), details)
