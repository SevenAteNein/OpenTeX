"""Render a PDF with every available backend (PyMuPDF and/or QtPdf)."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _minimal_pdf() -> bytes:
    """A one-page 200x100 pt PDF with a filled rectangle, built by hand."""
    content = b"0 0 1 rg 20 20 160 60 re f"
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return out


def _available():
    kinds = []
    try:
        import pymupdf  # noqa: F401

        kinds.append("pymupdf")
    except ImportError:
        pass
    try:
        from PySide6 import QtPdf  # noqa: F401

        kinds.append("qtpdf")
    except ImportError:
        pass
    return kinds


@pytest.mark.parametrize("kind", _available() or [pytest.param("none", marks=pytest.mark.skip("no PDF backend"))])
def test_render(kind):
    from PySide6.QtGui import QGuiApplication

    from opentex.gui.pdfview import _Renderer

    _app = QGuiApplication.instance() or QGuiApplication([])
    r = _Renderer(_minimal_pdf(), prefer=kind)
    assert r.kind == kind and r.page_count == 1
    w, h = r.page_size(0)
    assert (round(w), round(h)) == (200, 100)
    img = r.render(0, 2.0)
    assert (img.width(), img.height()) == (400, 200)
    # the blue rectangle is drawn, the margin is white
    assert img.pixelColor(200, 100).blue() > 200 and img.pixelColor(200, 100).red() < 60
    assert img.pixelColor(5, 5).red() > 240
