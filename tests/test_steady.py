"""What once crashed OpenTeX, or raised an error, in the hands of somebody who clicks on everything."""

import os
import sys
import time

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox  # noqa: E402

from opentex.core.project import create_project  # noqa: E402
from opentex.core.settings import Settings  # noqa: E402
from opentex.gui.app import MainWindow  # noqa: E402


@pytest.fixture
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, tex_declined=True, auto_save_ms=0, animations=False), app)
    w.show()
    p = create_project(tmp_path, "Mine", "article")
    w.open_project(str(p.root))
    QTest.qWait(50)
    yield w
    w.close_project()
    w.close()


def answer(kind, seen, do, patience=60.0):
    """As soon as there is such a dialog, do this with it. On a busy computer, that can take a while: whoever gives up too early
    leaves a dialog open that nobody answers, and the tests never end."""
    until = time.monotonic() + patience
    before = [d for d in QApplication.allWidgets() if isinstance(d, kind) and d.isVisible()]

    def look():
        for d in QApplication.allWidgets():
            if isinstance(d, kind) and d.isVisible() and d not in before:
                seen.append(d.windowTitle())
                QTest.qWait(30)
                do(d)
                return
        if time.monotonic() < until:
            QTimer.singleShot(20, look)
        elif QApplication.activeModalWidget():
            QApplication.activeModalWidget().close()  # another one than was expected: fail, rather than wait

    QTimer.singleShot(0, look)


@pytest.mark.skipif(sys.platform == "win32" and sys.version_info < (3, 9), reason="Qt 5 crashes with any message box there, if the screen is a simulated one")
def test_a_question_after_choosing_a_format(window):
    seen = []
    window.project_options()
    pop = QApplication.activePopupWidget() or next(w for w in QApplication.topLevelWidgets() if w.objectName() == "popover")
    answer(QMessageBox, seen, lambda d: d.reject())
    pop.format.setCurrentIndex(pop.format.findData("amslatex"))
    QTest.qWait(200)
    assert seen


def test_a_dialog_from_the_palette(window):
    seen = []
    window.command_palette()
    page = window.side.page
    page.query.setText("About OpenTeX")
    answer(QDialog, seen, lambda d: d.reject())
    QTest.keyClick(page.query, Qt.Key_Return)
    QTest.qWait(200)
    assert seen


def test_the_help(window):
    from opentex.gui.help import HelpDialog

    topics = [a for a in window.actions() if a.text() == "Troubleshooting co-working"]
    assert topics
    topics[0].trigger()
    shown = [d for d in window.findChildren(HelpDialog) if d.isVisible()]
    assert [d.windowTitle() for d in shown] == ["Troubleshooting co-working"]
    shown[0].close()


def test_windows_let_go_of_a_file_that_is_closed(window):
    ws = window.workspace
    ed = ws.open_file("main.tex")
    window.assets()
    window.formula()
    ws.findbar.open(ed)
    ws.close_tab(ws.tabs.indexOf(ed))
    QTest.qWait(80)
    assert window.asset_window is None and window.formula_window.target is None
    ws.findbar.look()
    other = ws.open_file("formatting.tex")
    f = window.formula_window
    f.canvas.insert_tex("x^2", "latex")
    f.accept()
    assert "x^{2}" in other.text() or "x^2" in other.text()


def test_a_latin_1_document_stays_one(window):
    ws = window.workspace
    f = ws.project.root / "old.tex"
    f.write_bytes("Größe\r\nfür\r\n".encode("latin-1"))
    ed = ws.open_file("old.tex")
    assert ed.text() == "Größe\nfür\n"
    ed.insertPlainText("ß")
    ws.save_editor(ed)
    assert f.read_bytes() == "ßGröße\r\nfür\r\n".encode("latin-1")


def test_a_small_window_gives_the_source_room(window):
    window.resize(1100, 760)
    QTest.qWait(30)
    left = window.workspace.left
    window.command_palette()
    assert left.isHidden()
    window._close_side()
    assert not left.isHidden()
    window.a_ai.setChecked(True)
    assert left.isHidden() and window.width() == 1100
    window.quick_open()
    assert not any(d.isVisible() for d in window.docks)
