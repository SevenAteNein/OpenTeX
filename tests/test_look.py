"""Small things one sees: the circle in a tab, the list of commands, and the cards."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QTabBar  # noqa: E402

from opentex.core.project import create_project  # noqa: E402
from opentex.core.settings import Settings  # noqa: E402
from opentex.gui import app as gui  # noqa: E402
from opentex.gui.widgets import TiltCard  # noqa: E402


@pytest.fixture
def window(tmp_path):
    a = QApplication.instance() or QApplication([])
    p = create_project(tmp_path, "Paper")
    w = gui.MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, auto_save_ms=0), a)
    w.offer_tex = lambda *_: None
    w.resize(1200, 820)
    w.show()
    w.open_project(str(p.root))
    yield w
    w.workspace.current_editor().document().setModified(False)
    w.close()


def test_a_circle_turns_while_there_is_something_to_save(window):
    ed, bar = window.workspace.open_file("main.tex"), window.workspace.tabs.tabBar()
    wide = bar.tabRect(0).width()
    ed.insertPlainText("x")
    QTest.qWait(400)
    circle = bar.tabButton(0, QTabBar.LeftSide)
    assert circle.isVisible() and bar.tabRect(0).width() > wide + 10 and bar.tabText(0) == "main.tex"  # the name has moved over
    window.workspace.save_editor(ed)
    QTest.qWait(400)
    assert bar.tabRect(0).width() == wide and not circle.timer.isActive()


def test_the_list_of_commands(window):
    ed = window.workspace.open_file("main.tex")
    ed.setFocus()
    QTest.keyClicks(ed, "\\textb")
    QTest.qWait(60)
    popup = ed.completer.popup()
    assert popup.isVisible() and popup.typed == "textb" and type(popup.itemDelegate()).__name__ == "_Row"
    assert popup.currentIndex().data(Qt.ToolTipRole) == "Bold"
    popup.grab()
    popup.hide()


def test_a_card_gives_way_under_the_cursor():
    _app = QApplication.instance() or QApplication([])
    card = TiltCard(None, "A")
    card._tilt, card._hover = QPointF(1, 0), 1.0
    r = card.page_rect()
    t = card._transform(r)
    high = lambda x: t.map(QPointF(x, r.bottom())).y() - t.map(QPointF(x, r.top())).y()  # noqa: E731
    assert high(r.right()) < high(r.left())  # the cursor is on the right, and that side is farther away
