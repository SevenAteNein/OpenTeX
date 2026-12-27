"""The animations are only decoration: what they lead to is there at once, and nothing stays behind."""

import os
import sys

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture
def window(tmp_path):
    from opentex.core.project import create_project
    from opentex.core.settings import Settings
    from opentex.gui import motion
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False), app)
    w.resize(1300, 800)
    w.show()
    w.open_project(str(create_project(tmp_path, "Demo", "article").root))
    yield w
    motion.enabled = True
    w.close_project()
    w.close()


def _alike(a, b) -> bool:
    """The same picture, but for how Qt rounds what is seen through a shadow."""
    from PySide6.QtGui import QImage

    if a.size() != b.size():
        return False
    kept = [x.convertToFormat(QImage.Format_RGB32) for x in (a, b)]  # what constBits() shows is gone with its picture
    a, b = (bytes(x.constBits()) for x in kept)
    return a == b or all(abs(x - y) <= 2 for x, y in zip(a, b, strict=True) if x != y)


def _where(a, b) -> tuple:
    """From where to where two pictures differ"""
    if a.size() != b.size():
        return a.size(), b.size()
    at = [(x, y) for x in range(a.width()) for y in range(a.height()) if a.pixel(x, y) != b.pixel(x, y)]
    if not at:
        return ()
    xs, ys = zip(*at, strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def _still(window) -> None:
    """Waits until the project has been read: it changes the window several times, on a slow computer for long."""
    files = window.workspace.fs
    _until(lambda: files.rowCount(files.index(files.rootPath())) > 0)
    same, last = 0, None
    for _ in range(300):
        QTest.qWait(30)
        now = window.grab().toImage()
        same = same + 1 if now == last and not window.workspace._analysis_timer.isActive() else 0
        if same == 10:
            return
        last = now
    raise AssertionError("the window does not come to rest")


def _until(done):
    for _ in range(100):
        if done():
            return
        QTest.qWait(30)


def _veils(w):
    from opentex.gui.motion import _Veil

    return w.findChildren(_Veil)


def test_tabs_change_at_once_and_veils_go(window):
    ws = window.workspace
    for i in (1, 3, 2):  # faster than any animation
        QTest.mouseClick(ws.side_tabs.buttons[i], Qt.LeftButton)
        assert ws.side_stack.currentIndex() == i
    ws.open_file("formatting.tex")
    bar = ws.tabs.tabBar()
    QTest.mouseClick(bar, Qt.LeftButton, pos=bar.tabRect(0).center() - QPoint(10, 0))
    assert ws.tabs.currentIndex() == 0
    hidden = ws.left.isHidden()
    window.a_toggle_files.trigger()
    assert ws.left.isHidden() != hidden
    window.a_toggle_files.trigger()
    _until(lambda: not _veils(window))
    assert not _veils(window)
    chosen = ws.side_tabs.buttons[2].geometry()
    _until(lambda: chosen.contains(ws.side_tabs._pill.rect.toRect()))
    assert chosen.contains(ws.side_tabs._pill.rect.toRect())


def test_motion_can_be_turned_off(window):
    from opentex.gui import motion

    _until(lambda: not _veils(window))
    motion.enabled = False
    ws = window.workspace
    QTest.mouseClick(ws.side_tabs.buttons[1], Qt.LeftButton)
    assert ws.side_stack.currentIndex() == 1 and not _veils(window)
    assert ws.side_tabs.buttons[1].geometry().contains(ws.side_tabs._pill.rect.toRect())


@pytest.mark.parametrize("again", [False, True])
def test_compile_button_is_centred_and_keeps_its_width(window, again):
    b = window.typeset_btn
    if again:
        window.reapply_theme()
    QTest.qWait(50)
    line = window.title_line.mapTo(window, QPoint(0, window.title_line.height())).y()
    top = b.mapTo(window, QPoint(0, 0)).y()
    edge = window.toolbar.mapTo(window, QPoint(0, window.toolbar.height())).y()
    assert abs((top - line) - (edge - top - b.height())) <= 1
    assert b.icon().isNull() or b.toolButtonStyle() == Qt.ToolButtonTextOnly
    width = b.width()
    b.setText("Stop")
    QApplication.processEvents()
    assert b.width() == width


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS")
def test_native_calls_do_no_harm(window):
    from opentex.gui import native

    native.name_app("OpenTeX")
    native.name_in_dock("OpenTeX")  # offscreen: nothing
    assert native.reduced_motion() is False and not window.joined


def test_title_and_path_are_in_the_middle_of_their_row(window):
    a, b, row = window.title_label, window.subtitle_label, window.titlebar
    QTest.qWait(50)
    above = a.mapTo(row, QPoint()).y() + a.fontMetrics().ascent() - a.fontMetrics().capHeight()
    below = row.height() - 1 - (b.mapTo(row, QPoint()).y() + b.fontMetrics().ascent())
    assert abs(above - below) <= 1.5


def test_the_output_slides_in_and_out(window):
    from opentex.gui.motion import _Tray

    _still(window)
    ws = window.workspace
    for shown in (True, False):
        ws.b_log.click()
        assert ws.bottom.isVisible() == shown  # at once
        veil = window.findChildren(_Tray)[-1]
        veil.run.pause()
        veil._step(1.0)
        seen = window.grab().toImage()
        veil.close()
        QTest.qWait(30)
        assert not _veils(window) and _alike(window.grab().toImage(), seen)  # no jump at the end
    from opentex.gui import motion

    motion.enabled = False
    ws.b_log.click()
    assert ws.bottom.isVisible() and not _veils(window)


def test_the_line_before_the_output_button_is_in_the_middle(window):
    ws = window.workspace
    QTest.qWait(50)
    im = ws.typeset_bar.grab().toImage()
    s = im.devicePixelRatio()
    at, ground = ws.bar_line.x() * s, im.pixelColor(2, round(6 * s)).lightness()
    rows = range(round(9 * s), round(im.height() - 9 * s))
    ink = [x for x in range(im.width()) if any(abs(im.pixelColor(x, y).lightness() - ground) > 18 for y in rows)]
    left, right = at - max(x for x in ink if x < at - 1), min(x for x in ink if x > at + s) - at
    assert abs(left - right) <= 8 * s, (left, right)  # fonts differ


def test_the_assistant_the_palette_and_the_sidebar_slide_alike(window):
    from PySide6.QtGui import QPainter
    from PySide6.QtWidgets import QAbstractButton

    from opentex.gui.motion import DRAWER, _Drawer

    _still(window)
    dock = window.docks[0]
    close = dock.findChild(QAbstractButton, "qt_dockwidget_closebutton")
    pairs = [
        ((window.a_ai.trigger, dock, False, True), (close.click, dock, False, False)),
        ((window.command_palette, window.side, False, True), (window.command_palette, window.side, False, False)),
        ((window.a_toggle_files.trigger, window.workspace.left, True, False), (window.a_toggle_files.trigger, window.workspace.left, True, True)),
    ]

    def slide(go, column, left, shown):
        go()
        assert column.isVisible() == shown and window.a_ai.isChecked() == dock.isVisible()  # at once
        (veil,) = (v for v in window.findChildren(_Drawer) if v.isVisible())
        assert veil.run.duration() == DRAWER and veil.left == left and veil.out != shown
        veil.run.pause()
        assert veil.before.toImage().pixelColor(veil.width() - 2, 200).alpha() == 255 == veil.after.toImage().pixelColor(veil.width() - 2, 200).alpha()
        veil._step(1.0)
        place = veil.geometry()
        seen = window.grab(place).toImage()
        veil.close()
        window.setFocus()  # no cursor that blinks
        QTest.qWait(30)
        now = window.grab(place)
        whole = now.copy()  # around what is in a dock, only the window itself has a colour
        whole.fill(window.palette().window().color())
        p = QPainter(whole)
        p.drawPixmap(0, 0, now)
        p.end()
        assert not _veils(window)
        if column is window.side and shown:  # its field has the focus, but not yet in the picture
            return None
        return None if _alike(whole.toImage(), seen) else (column.objectName(), shown, _where(whole.toImage(), seen))

    for pair in pairs:
        # A jump at the end is there every time. What changes once came from elsewhere, such as the list of files.
        jumps = []
        for _ in range(3):
            found = [x for x in (slide(*way) for way in pair) if x]
            if not found:
                break
            jumps.append(found)
            _still(window)
        assert len(jumps) < 3, jumps
