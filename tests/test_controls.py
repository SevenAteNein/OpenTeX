"""The number fields' chevrons, the console's letters, the symbols that explain, and the bubbles of the Files column."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QPointF, QRect, QSize, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QSpinBox  # noqa: E402

from opentex import VERSION, __commit__, __version__  # noqa: E402
from opentex.core.project import create_project  # noqa: E402
from opentex.core.settings import Settings  # noqa: E402
from opentex.gui import app as gui  # noqa: E402
from opentex.gui.about_tools import Explain  # noqa: E402
from opentex.gui.bubble import BELOW, LEFT, RIGHT, place  # noqa: E402
from opentex.gui.dialogs import SettingsForm  # noqa: E402
from opentex.gui.widgets import Stepper  # noqa: E402


@pytest.fixture(autouse=True)
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(tmp_path, app):
    p = create_project(tmp_path, "Paper")
    w = gui.MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False), app)
    w.offer_tex = lambda *_: None
    w.show()
    w.open_project(str(p.root))
    yield w
    w.close()


def test_chevrons_step():
    b = Stepper(minimum=0, maximum=1000, singleStep=250, value=500, suffix=" ms")
    b.show()
    c = b.chevrons
    up, down = QPoint(c.width() // 2, 3), QPoint(c.width() // 2, c.height() - 3)
    QTest.mouseClick(c, Qt.LeftButton, Qt.NoModifier, up)
    assert b.value() == 750
    QTest.mouseClick(c, Qt.LeftButton, Qt.NoModifier, down)
    QTest.mouseClick(c, Qt.LeftButton, Qt.NoModifier, down)
    assert b.value() == 250 and b.can(1) and b.can(-1)
    QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, up)
    QTest.qWait(1000)  # held
    assert b.value() == 1000 and not b.can(1)
    QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, up)
    b.grab()


def test_no_number_field_has_the_systems_buttons(window):
    form = SettingsForm(window.settings, [], window)
    boxes = form.findChildren(QSpinBox)
    assert len(boxes) >= 5 and all(isinstance(b, Stepper) for b in boxes)
    dots = form.findChildren(Explain)
    assert len(dots) == 1 and "1" in dots[0].tip_at(QPoint(1, 1))[0]
    form.deleteLater()


def test_the_consoles_letters(window):
    ws, usual = window.ws, QApplication.font().pointSizeF()
    ws.zoom_logs(1.1)
    assert ws.output.font().pointSizeF() == ws.rawlog.font().pointSizeF() == window.settings.console_font_size > usual
    ws.output.pinch.zoomed.emit(1.5, QPointF(1, 1))
    ws.output.pinch.ended.emit()
    big = window.settings.console_font_size
    assert big > usual + 2
    assert Settings.load().console_font_size == big
    ws.apply_settings(window.settings, window.colors)
    assert ws.output.font().pointSizeF() == big
    for _ in range(60):
        ws.zoom_logs(1 / 1.15)
    assert window.settings.console_font_size == 6
    ws.zoom_logs(0)
    assert window.settings.console_font_size == 0 and ws.output.font().pointSizeF() == usual


def test_bubbles_go_where_they_are_wanted():
    area, target = QRect(0, 0, 800, 600), QRect(300, 100, 40, 30)
    assert place(target, QSize(200, 20), 7, area)[0] == BELOW
    side, spot, tip = place(target, QSize(200, 20), 7, area, first=RIGHT)
    assert side == RIGHT and spot.left() > target.right() and spot.top() + tip == target.center().y()
    assert place(QRect(650, 100, 40, 30), QSize(200, 20), 7, area, first=RIGHT)[0] == BELOW
    assert place(QRect(700, 100, 40, 30), QSize(200, 20), 7, area, first=LEFT)[0] == LEFT


def test_the_files_bubbles(window):
    ws = window.ws
    assert ws.tree.tip_side == ws.fork.tip_side == ws.made.tip_side == RIGHT
    text, where = ws.fork.tip_at(ws.fork.ICON.center())
    assert text and where == ws.fork.ICON and not ws.fork.tip_at(QPoint(200, 5))[0]


def test_the_number_of_the_change():
    assert VERSION == f"{__version__} ({__commit__})" and __commit__ >= 135
