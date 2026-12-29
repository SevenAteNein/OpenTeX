"""Asking macOS directly."""

import sys

import pytest

pytest.importorskip("PySide6")

from ctypes import c_bool, c_void_p  # noqa: E402

from opentex.gui import native  # noqa: E402


def test_large_answers_on_intel():
    assert native._entry(native._Rect, "x86_64") == "objc_msgSend_stret"
    assert native._entry(native._Rect, "arm64") == "objc_msgSend"  # which has no other
    for small in (native._Point, c_void_p, c_bool, None):
        assert native._entry(small, "x86_64") == "objc_msgSend"


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS")
def test_a_rectangle_there_and_back():
    """As with a window's frame, but without a window."""
    value = native._send(native._class("NSValue"), "valueWithRect:", native._Rect(1, 2, 300, 400.5), types=(native._Rect,))
    r = native._send(value, "rectValue", returns=native._Rect)
    assert (r.x, r.y, r.w, r.h) == (1, 2, 300, 400.5)
    value = native._send(native._class("NSValue"), "valueWithPoint:", native._Point(5, 6.5), types=(native._Point,))
    p = native._send(value, "pointValue", returns=native._Point)
    assert (p.x, p.y) == (5, 6.5)
