"""Linked scrolling: the map between source and PDF, and the glide."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QScrollBar  # noqa: E402

from opentex.gui import motion  # noqa: E402
from opentex.gui.linked import Glide, ScrollMap  # noqa: E402


def pixel(page, y):
    return (page - 1) * 800 + y


def test_places_between_known_lines_are_interpolated():
    m = ScrollMap([(10, 1, 100.0), (20, 1, 300.0), (30, 2, 50.0)])
    assert m.to_pdf(9.5, pixel) == 100 and m.to_pdf(14.5, pixel) == 200
    assert m.to_pdf(24.5, pixel) == (300 + 850) / 2  # across the gap between two pages
    for line in (9.5, 12.25, 19.5, 27.0):
        y = m.to_pdf(line, pixel)
        assert m.to_source(1 + int(y // 800), y % 800, pixel) == pytest.approx(line)


def test_what_is_out_of_order_does_not_turn_it_back():
    m = ScrollMap([(10, 1, 100.0), (12, 1, 700.0), (15, 1, 200.0), (20, 1, 300.0)], ends=(40, 2, 800.0))  # 12: a footnote
    ys = [m.to_pdf(x / 4, pixel) for x in range(170)]
    assert ys == sorted(ys) and ys[0] == 0 and ys[-1] == 1600


def test_no_points_is_no_map():
    assert not ScrollMap([]) and not ScrollMap([], ends=(3, 1, 800.0))


def test_the_glide_arrives_in_small_steps(monkeypatch):
    _app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(motion, "on", lambda: True)
    bar, seen = QScrollBar(), []
    bar.setRange(0, 500)
    bar.valueChanged.connect(seen.append)
    glide = Glide()
    glide.to(bar, 400)
    for _ in range(100):
        QTest.qWait(20)
        if not glide.active():
            break
    assert bar.value() == 400 and seen == sorted(seen) and len(seen) > 4
    monkeypatch.setattr(motion, "on", lambda: False)
    glide.to(bar, 9999)
    assert bar.value() == 500 and not glide.active()
