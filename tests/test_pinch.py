"""Two fingers on a touchpad: the PDF and the source grow and shrink."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QNativeGestureEvent, QPainter, QPdfWriter, QWheelEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from opentex.core.project import create_project  # noqa: E402
from opentex.core.settings import Settings  # noqa: E402


@pytest.fixture
def window(tmp_path):
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    s = Settings(projects_dir=str(tmp_path), auto_compile=False, language="en", tex_declined=True)
    w = MainWindow(s, app)
    w.resize(1300, 800)
    w.show()
    w.open_project(str(create_project(tmp_path, "Demo", "blank").root))
    out = tmp_path / "pages.pdf"
    writer = QPdfWriter(str(out))
    p = QPainter(writer)
    for n in range(4):
        writer.newPage() if n else None
        p.drawText(500, 500, f"Page {n}")
    p.end()
    assert w.workspace.pdf.load(out)
    QTest.qWait(150)
    yield w
    w.close()


def pinch(widget, at: QPoint, by: float, kind=Qt.ZoomNativeGesture) -> None:
    here, there = QPointF(at), QPointF(widget.mapToGlobal(at))
    try:
        from PySide6.QtGui import QPointingDevice

        ev = QNativeGestureEvent(kind, QPointingDevice.primaryPointingDevice(), 2, here, here, there, by, QPointF())
    except ImportError:  # Qt 5
        ev = QNativeGestureEvent(kind, here, here, there, by, 0, 0)
    QApplication.sendEvent(widget, ev)


def wheel(widget, at: QPoint, delta: int, keys=Qt.ControlModifier) -> None:
    """Straight to what listens: Qt hands only real ones on, from the page to what it lies in."""
    there = QPointF(widget.mapToGlobal(at))
    QApplication.sendEvent(
        widget, QWheelEvent(QPointF(at), there, QPoint(), QPoint(0, delta), Qt.NoButton, keys, Qt.NoScrollPhase, False)
    )


def under(pdf, spot: QPoint):
    """Which page is there, and where on it, in points."""
    scale = pdf.zoom * pdf.base_scale
    for pg in pdf.pages:
        at = pg.mapFromGlobal(pdf.scroll.viewport().mapToGlobal(spot))
        if pg.rect().contains(at):
            return pg, at, (pg.index, at.x() / scale, at.y() / scale)
    raise AssertionError("no page there")


def test_the_pdf_grows_around_the_fingers(window):
    pdf = window.workspace.pdf
    pdf.go_to_page(2)
    QTest.qWait(80)
    spot = QPoint(pdf.scroll.viewport().width() // 3, 300)
    zoom, (page, _, before) = pdf.zoom, under(pdf, spot)
    drawn = page._img
    for _ in range(12):
        page, at, _ = under(pdf, spot)
        pinch(page, at, 0.08)
    assert pdf.zoom == pytest.approx(zoom * 1.08**12) and not pdf.fit_width
    after = under(pdf, spot)[2]
    assert after[0] == before[0] and after[1:] == pytest.approx(before[1:], abs=3)
    assert drawn is not None and pdf.pages[before[0]]._img is drawn  # stretched, and not rendered twelve times
    QTest.qWait(400)
    now = pdf.pages[before[0]]
    assert not pdf.pinch.active and now._img is not drawn and now._img_scale == pytest.approx(pdf.zoom * pdf.base_scale * now.devicePixelRatioF())
    assert under(pdf, spot)[2][1:] == pytest.approx(before[1:], abs=3)
    pinch(now, QPoint(5, 5), 0.1)
    pinch(now, QPoint(5, 5), 0, Qt.EndNativeGesture)
    assert not pdf.pinch.active


def test_a_wheel_with_ctrl_zooms_by_how_far_it_turned(window):
    pdf = window.workspace.pdf
    page, at = pdf.scroll.viewport(), QPoint(200, 300)
    zoom = pdf.zoom
    wheel(page, at, 120)
    assert pdf.zoom == pytest.approx(zoom * 1.1)
    for _ in range(10):  # a touchpad on Windows
        wheel(page, at, -12)
    assert pdf.zoom == pytest.approx(zoom)
    wheel(page, at, -120, Qt.NoModifier)
    assert pdf.zoom == pytest.approx(zoom)


def test_the_source_grows_in_whole_sizes(window):
    w = window
    ed, s = w.workspace.current_editor(), w.settings
    size, zoom = s.editor_font_size, w.workspace.pdf.zoom
    text = ed.toPlainText()
    for _ in range(10):
        pinch(ed.viewport(), QPoint(50, 50), 0.03)
    assert ed.font().pointSize() == s.editor_font_size == round(size * 1.03**10) > size
    pinch(ed.viewport(), QPoint(50, 50), 0, Qt.EndNativeGesture)
    for _ in range(200):
        wheel(ed.viewport(), QPoint(50, 50), -60)
    assert ed.font().pointSize() == 8
    for _ in range(30):
        wheel(ed.viewport(), QPoint(50, 50), 120)
    assert ed.font().pointSize() == 32
    assert ed.toPlainText() == text and w.workspace.pdf.zoom == zoom


def test_a_texmacs_document_grows_around_the_fingers(window):
    from types import SimpleNamespace

    from opentex.gui.texmacs_page import Canvas

    canvas = Canvas(SimpleNamespace(ready=False), window.colors)
    canvas.resize(700, 600)
    canvas.count = 5
    canvas.show()
    QTest.qWait(20)
    canvas.fit()
    canvas.verticalScrollBar().setValue(1500)
    spot = QPoint(400, 200)
    scale, before = canvas.scale, canvas._point(QPointF(spot))
    for _ in range(10):
        pinch(canvas.viewport(), spot, 0.08)
    assert canvas.scale == pytest.approx(scale * 1.08**10)
    pinch(canvas.viewport(), spot, 0, Qt.EndNativeGesture)
    unit = canvas._point(QPointF(spot.x() + 10, spot.y()))[0] - canvas._point(QPointF(spot))[0]
    assert canvas._point(QPointF(spot)) == pytest.approx(before, abs=unit)  # to ten pixels, of ten steps
    canvas.close()


def test_a_double_tap_returns_to_the_width_of_the_window(window):
    pdf = window.workspace.pdf
    jumps = []
    pdf.inverse_search.connect(lambda *a: jumps.append(a))
    pdf.fit_to_width()  # the window may have got its last size only now
    fit, spot = pdf.zoom, QPoint(300, 300)
    for tap in ("click", "fingers"):
        pdf.set_zoom(fit * 2)
        QTest.qWait(80)
        page, at, _ = under(pdf, spot)
        if tap == "click":
            QTest.mouseDClick(page, Qt.LeftButton, Qt.NoModifier, at)
        else:
            pinch(page, at, 0, Qt.SmartZoomNativeGesture)
        assert pdf.zoom == pytest.approx(fit) and pdf.fit_width and not jumps
        QTest.qWait(80)
    page, at, _ = under(pdf, spot)
    QTest.mouseDClick(page, Qt.LeftButton, Qt.NoModifier, at)
    assert len(jumps) == 1  # nothing to undo: to the source, as ever


def test_the_pdf_is_in_place_when_a_sidebar_has_slid(window):
    w = window
    ws, pdf = w.workspace, w.workspace.pdf
    pdf.fit_to_width()
    QTest.qWait(200)

    def place():
        p = pdf.pages[0]
        return p.mapTo(w, QPoint(0, 0)), p.size()

    for do in (ws.toggle_sidebar, ws.toggle_sidebar, w.a_palette.trigger, w.a_palette.trigger):
        do()
        at_once = place()  # this is what the end of the slide shows
        QTest.qWait(500)
        assert place() == at_once
