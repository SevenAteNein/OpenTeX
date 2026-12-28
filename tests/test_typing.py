"""Keys that type nothing leave the caret where it is."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture
def editor(tmp_path):
    from opentex.core.project import create_project
    from opentex.core.settings import Settings
    from opentex.gui import app as gui

    app = QApplication.instance() or QApplication([])
    root = create_project(tmp_path, "Paper", "blank").root
    (root / "main.tex").write_text("one\n(two)\n\nthree\n", encoding="utf-8")
    w = app.opentex_window = gui.MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, animations=False), app)
    w.offer_tex = lambda *_: None
    w.show()
    w.open_project(str(root))
    yield w.workspace.current_editor()
    w.close_project()
    w.close()
    del app.opentex_window


@pytest.mark.parametrize("key", ["Key_Shift", "Key_Control", "Key_Alt", "Key_Meta", "Key_CapsLock", "Key_AltGr", "Key_F13"])
def test_a_key_that_types_nothing(editor, key):
    text = editor.toPlainText()
    for at in (0, 3, 8, 9, 10, 15):  # within a line, at the end of one, before a bracket, and on an empty line
        cur = editor.textCursor()
        cur.setPosition(at)
        editor.setTextCursor(cur)
        for kind in (QEvent.KeyPress, QEvent.KeyRelease):  # Qt 5's QTest does not know all of them
            QApplication.sendEvent(editor, QKeyEvent(kind, getattr(Qt, key), Qt.NoModifier, ""))
        assert editor.textCursor().position() == at and editor.toPlainText() == text


def test_a_capital_letter_at_the_end_of_a_line(editor):
    cur = editor.textCursor()
    cur.setPosition(3)
    editor.setTextCursor(cur)
    QTest.keyPress(editor, Qt.Key_Shift, Qt.ShiftModifier)
    QTest.keyClick(editor, "A", Qt.ShiftModifier)
    QTest.keyRelease(editor, Qt.Key_Shift)
    assert editor.toPlainText().startswith("oneA\n(two)")


def test_a_closing_bracket_is_still_stepped_over(editor):
    cur = editor.textCursor()
    cur.setPosition(8)
    editor.setTextCursor(cur)
    QTest.keyClick(editor, ")")
    assert editor.textCursor().position() == 9 and "(two)\n" in editor.toPlainText()
