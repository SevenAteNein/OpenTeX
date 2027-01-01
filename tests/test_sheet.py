"""Popovers and dialogs that are a part of the main window (gui/sheet.py): on Linux, a desktop may put a title bar on any window."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from opentex.core.project import create_project  # noqa: E402
from opentex.core.settings import Settings  # noqa: E402
from opentex.gui import app as gui  # noqa: E402
from opentex.gui import sheet  # noqa: E402


@pytest.fixture
def window(tmp_path):
    a = QApplication.instance() or QApplication([])
    p = create_project(tmp_path, "Paper")
    w = gui.MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False), a)
    w.offer_tex = lambda *_: None
    w.resize(1200, 820)
    w.show()
    w.open_project(str(p.root))
    yield w
    w.close()


def test_the_wizard_is_no_window_until_it_is_detached(window):
    window.assets()
    z = window.asset_window
    assert not z.isWindow() and z.window() is window and window.rect().contains(z.geometry())
    tip = window.b_assets.mapTo(window, QPoint(window.b_assets.width() // 2, 0)).x()
    assert abs(z.x() + z._tip - tip) < 2  # it points at its button
    window.resize(1000, 760)
    QTest.qWait(20)
    assert window.rect().contains(z.geometry())
    z.detach()
    assert z.isWindow() and z.isVisible()
    z.close()


def test_the_main_windows_shortcuts_rest_meanwhile(window):
    window.assets()
    z = window.asset_window
    z.f["caption"].setFocus()
    before = len(window.workspace.project.files())
    QTest.keyClick(z, Qt.Key_F, Qt.ControlModifier)
    ed = window.workspace.current_editor()
    assert not any(b.isVisible() for b in window.findChildren(gui.QWidget) if type(b).__name__ == "FindBar") and ed is not None
    assert len(window.workspace.project.files()) == before


def test_new_project_lies_upon_the_window(window):
    seen = {}

    def look():
        veil = next(v for v in window.findChildren(sheet.Veil))
        d = veil.dialog
        seen["window"] = d.isWindow()
        seen["within"] = window.rect().contains(d.geometry())
        d.search.setFocus()
        for _ in range(40):
            QTest.keyClick(QApplication.focusWidget() or d, Qt.Key_Tab)
            assert d.isAncestorOf(veil.focusWidget() or d.search)
        window.resize(1100, 700)
        seen["still"] = window.rect().contains(d.geometry())
        QTest.keyClick(d, Qt.Key_Escape)

    QTimer.singleShot(300, look)
    window.new_project()
    assert seen == {"window": False, "within": True, "still": True}
    assert not [v for v in window.findChildren(sheet.Veil) if v.isVisible()]
