import os
import time

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QTextCursor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture
def editor():
    from opentex.gui.editor import CodeEditor
    from opentex.gui.theme import apply_theme

    app = QApplication.instance() or QApplication([])
    ed = CodeEditor(apply_theme(app, "opentex", "dark"))
    ed.auto_close = False
    ed.setPlainText("one\ntwo\nthree")
    return ed


def _labels(steps):
    return [s.label() for s in steps]


def test_steps_have_names_and_can_be_jumped_to(editor):
    ed, s = editor, editor.steps
    QTest.keyClicks(ed, "ab ")
    QTest.keyClicks(ed, "c")  # one step for Qt
    ed.moveCursor(QTextCursor.End)
    QTest.keyClicks(ed, "xy")
    c = ed.textCursor()
    c.setPosition(0)
    c.setPosition(4, QTextCursor.KeepAnchor)
    c.insertText("Q")
    c.beginEditBlock()  # several places at once
    c.setPosition(0)
    c.insertText("%")
    c.setPosition(6)
    c.insertText("%")
    c.endEditBlock()
    text = ed.text()
    assert len(s.undoable()) == 4 and s.redoable() == []
    assert _labels(s.undoable())[1:] == ["Replaced “ab c” with “Q”", "Added “xy”", "Added “ab c”"]
    ed.back(3)
    assert ed.text() == "ab cone\ntwo\nthree" and len(s.undoable()) == 1
    assert _labels(s.redoable())[0] == "Added “xy”"
    ed.forth(3)
    assert ed.text() == text and s.redoable() == []
    ed.back(2)
    ed.moveCursor(QTextCursor.End)
    QTest.keyClicks(ed, "Z")  # another way on: what was undone is gone, as in the document
    assert _labels(s.undoable()) == ["Added “Z”", "Added “xy”", "Added “ab c”"] and s.redoable() == []
    ed.back(99)
    assert ed.text() == "one\ntwo\nthree" and s.undoable() == []
    ed.setPlainText("new")
    assert s.all == []


def test_letters_beyond_the_bmp_and_deleting(editor):
    ed = editor
    ed.setPlainText("𝔸𝔹 word")
    c = ed.textCursor()
    c.setPosition(5)
    c.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
    c.removeSelectedText()
    assert _labels(ed.steps.undoable()) == ["Deleted “word”"]
    ed.back()
    ed.moveCursor(QTextCursor.End)
    for _ in range(3):
        QTest.keyClick(ed, Qt.Key_Backspace)
    assert _labels(ed.steps.undoable()) == ["Deleted “ord”"]


def test_buttons(tmp_path):
    from opentex.core.project import create_project
    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow
    from opentex.gui.undo import StepsPopover

    app = QApplication.instance() or QApplication([])
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, language="en", tex_declined=True, auto_save_ms=0), app)
    w.show()
    w.open_project(str(create_project(tmp_path, "Demo", "blank").root))
    ed = w.workspace.current_editor()
    before = ed.text()
    assert not w.b_undo.isEnabled() and not w.b_redo.isEnabled()
    for i in range(12):
        c = ed.textCursor()
        c.setPosition(i * 5)
        c.insertText(f"({i})")
    assert w.b_undo.isEnabled()
    w.b_undo.click()
    assert w.b_redo.isEnabled() and len(ed.steps.undoable()) == 11
    QTest.mousePress(w.b_undo, Qt.LeftButton)
    pop, end = None, time.monotonic() + 10
    while not pop and time.monotonic() < end:
        QTest.qWait(20)
        pop = w.findChild(StepsPopover)
    assert pop and pop.list.count() == 11 and pop.list.verticalScrollBar().maximum() > 0
    QTest.mouseRelease(w.b_undo, Qt.LeftButton)
    assert len(ed.steps.undoable()) == 11  # holding is not clicking
    pop.list.setCurrentRow(4)
    assert len(pop.list.selectedItems()) == 5
    QTest.keyClick(pop.list, Qt.Key_Return)
    assert len(ed.steps.undoable()) == 6 and len(ed.steps.redoable()) == 6
    ed.back(6)
    assert ed.text() == before and not w.b_undo.isEnabled()
    w.close()


@pytest.mark.parametrize(
    "old,new,out",
    [("Your Name", "Ada Lovelace", ("Your Name", "Ada Lovelace")), ("a b c", "a x c", ("b", "x")), ("abc", "abxc", ("", "x")), ("aa", "a", ("a", ""))],
)
def test_changes_in_whole_words(old, new, out):
    from opentex.gui.undo import _differ

    assert _differ(old, new, 0)[:2] == out
