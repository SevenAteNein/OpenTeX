"""Comments in the window, alone."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QTextCursor  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox  # noqa: E402

from opentex.core.project import create_project  # noqa: E402
from opentex.core.settings import Settings  # noqa: E402
from opentex.gui.app import MainWindow  # noqa: E402
from opentex.gui.workspace import NOTES  # noqa: E402


@pytest.fixture
def win(tmp_path):
    app = QApplication.instance() or QApplication([])
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False), app)
    p = create_project(tmp_path, "Paper", "article")
    p.write_text("main.tex", "𝔸lpha beta gamma\n\nThe second paragraph.\n")
    p.write_text("other.tex", "Elsewhere.\n")
    w.open_project(str(p.root))
    yield w
    w.close_project()
    w.close()


def _comment(ws, quote, text, private=False):
    ed = ws.current_editor()
    i = ed.text().index(quote)
    ed.select_span(i, i + len(quote))
    ws.begin_comment()
    ws.notes_panel.text.setPlainText(text)
    ws.notes_panel.private.setChecked(private)
    ws.notes_panel._submit()
    return next(c for c in ws.comments.all.values() if c.text == text)


def test_comment_follows_the_text(win, monkeypatch):
    ws = win.workspace
    ed = ws.current_editor()
    c = _comment(ws, "beta", "Which beta?")
    assert ws.side_stack.currentIndex() == NOTES and c.id in ws.notes_panel.cards
    span = lambda: ed.text()[c.start : c.end]  # noqa: E731

    ed.go_to_line(1)
    ed.insertPlainText("𝔹 new ")
    cur = ed.textCursor()
    cur.setPosition(ed._marks[c.id][1].position())
    cur.insertText("!!")  # behind the passage: not part of it
    ws.track_comments()
    assert span() == "beta"

    # Deleted, then undone.
    ed.select_span(c.start, c.end)
    ed.textCursor().removeSelectedText()
    ws.track_comments()
    assert c.lost and "passage deleted" in " ".join(x.text() for x in ws.notes_panel.cards[c.id].findChildren(QLabel))
    ed.undo()
    ws.track_comments()
    assert span() == "beta" and ed._marks[c.id][0].position() < ed._marks[c.id][1].position()

    # Closed, changed by another program, and opened again.
    ws.save_all()
    ws.open_file("other.tex")
    ws.close_tab(ws.tabs.indexOf(ed))
    path = ws.project.root / "main.tex"
    path.write_text("Something else first.\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    ed = ws.open_file("main.tex")
    assert span() == "beta"
    ws._go_to_comment(c.id)
    assert ed.textCursor().selectedText() == "beta" and ed._entered in ("", c.id)
    ed.moveCursor(QTextCursor.StartOfBlock)

    # Resolved comments leave the text and the list, not the project.
    ws.notes_panel.resolved.emit(c.id, True)
    assert not ws.notes_panel.cards and not ed._mark_selections()
    ws.notes_panel.b_resolved.setChecked(True)
    assert c.id in ws.notes_panel.cards
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    ws.notes_panel.deleted.emit(c.id)
    assert not ws.comments.all


def test_markup_is_shown_not_interpreted(win):
    ws = win.workspace
    c = _comment(ws, "gamma", "<img src=x> & <b>bold</b>", private=True)
    labels = [x.text() for x in ws.notes_panel.cards[c.id].findChildren(QLabel)]
    assert "<img src=x> & <b>bold</b>" in labels and any("only for me" in x for x in labels)
    assert "&lt;img" in ws.current_editor()._marks[c.id][2]
    assert (ws.project.meta_dir / "comments-private.json").exists() and not (ws.project.meta_dir / "comments.json").exists()
