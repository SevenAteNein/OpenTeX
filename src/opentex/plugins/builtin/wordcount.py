"""Word count: a status-bar item and a "Word count" command with details."""

from opentex.core.latex import count_words

PLUGIN = {"id": "wordcount", "name": "Word count", "description": "Words in the current document, texcount-style."}


def activate(api):
    def compute(ws) -> str:
        ed = ws.current_editor() if ws else None
        if not ed or not str(ed.path or "").endswith(".tex"):
            return ""
        return f"{count_words(ed.toPlainText()).words:,} words"

    def details():
        from PySide6.QtWidgets import QMessageBox

        wc = count_words(api.current_text())
        QMessageBox.information(
            api.host,
            "Word count",
            f"Words: {wc.words:,}\nCharacters (no spaces): {wc.characters:,}\n"
            f"Headings: {wc.headers}\nFloats: {wc.floats}\n"
            f"Inline math: {wc.math_inline}\nDisplay math: {wc.math_display}",
        )

    api.add_status_item("wordcount", compute)
    api.add_command("wordcount.show", "Word count of the current file", details)
