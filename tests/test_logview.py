"""The output and the raw log with their line numbers, and the light before the status."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QColor, QFont  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from opentex.core.project import create_project  # noqa: E402
from opentex.core.settings import Settings  # noqa: E402
from opentex.gui import app as gui  # noqa: E402
from opentex.gui import motion  # noqa: E402
from opentex.gui.logview import Light, LogView  # noqa: E402


@pytest.fixture(autouse=True)
def app():
    return QApplication.instance() or QApplication([])


def test_lines_keep_their_numbers():
    v = LogView(QFont("Courier"), most=10)
    for n in range(1, 25):
        v.add([f"line {n}"])
    assert v.blockCount() == 10 and v.number(0) == 15 and v.document().firstBlock().text() == "line 15"
    v.add(["line 25\nline 26"])
    first = v.document().firstBlock().text()
    assert first == f"line {v.number(0)}"
    v.show_all("a\nb")
    assert v.number(0) == 1 and v.toPlainText() == "a\nb"
    v.show_all("")
    v.add(["again"])
    assert v.number(0) == 1 and v.blockCount() == 1


def test_the_numbers_have_room():
    v = LogView(QFont("Courier"))
    v.resize(300, 200)
    v.show()
    narrow = v.gutter.width()
    v.show_all("\n" * 123456)
    assert v.gutter.width() > narrow and v.viewport().x() >= v.gutter.geometry().right()
    v.grab()


def test_the_light_blinks_while_something_goes_on(monkeypatch):
    monkeypatch.setattr(motion, "enabled", True)
    light = Light()
    light.show_state("#ffcc00", True)
    assert light.blinking
    light.show_state("#00ff00", False)
    assert not light.blinking
    monkeypatch.setattr(motion, "enabled", False)
    light.show_state("#ffcc00", True)
    assert not light.blinking


def test_a_long_compile_says_so(tmp_path):
    p = create_project(tmp_path, "Long")
    w = gui.MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, animations=False), QApplication.instance())
    w.offer_tex = lambda *_: None
    w.open_project(str(p.root))
    ws = w.workspace
    assert ws._long_timer.interval() == 10000
    ws._long_timer.setInterval(20)
    ws._set_status("busy", gui.tr("Compiling…"))
    assert ws.status_dot.colour == QColor(ws.colors.warning)
    QTest.qWait(80)
    assert ws.status_text.text() == "Still compiling…"
    ws._set_status("ok", "Done")
    QTest.qWait(60)
    assert ws.status_text.text() == "Done"
    w.close_project()
    w.close()
