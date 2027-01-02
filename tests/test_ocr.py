"""Recognizing the text of scans: core/ocr.py"""

import io
import os
from pathlib import Path

import pytest

from opentex.core import ocr
from opentex.core.parse import NeedsOcr, ParseError, parse

SCAN = Path(__file__).parent.parent / "packaging" / "scan.pdf"
works = pytest.mark.skipif(not ocr.engine() or bool(ocr.missing(["eng", "deu"])), reason="needs PyMuPDF or Tesseract, and packaging/ocr_data.py")
pandoc = pytest.mark.skipif(not ocr.program("pandoc"), reason="Pandoc is not installed")


def test_it_asks_first(tmp_path):
    pytest.importorskip("pymupdf")
    with pytest.raises(NeedsOcr) as e:
        parse(SCAN, tmp_path, languages=None)
    assert (e.value.pages, e.value.total) == (1, 1)
    with pytest.raises(ParseError, match="pictures"):
        parse(SCAN, tmp_path)
    assert not list(tmp_path.glob("scan*"))


@works
@pandoc
@pytest.mark.parametrize("turn", [0, 90, 180])
def test_a_scan(tmp_path, turn):
    f = SCAN
    if turn:
        fitz = pytest.importorskip("pymupdf")
        with fitz.open(SCAN) as d:
            d[0].set_rotation(turn)
            d.save(tmp_path / "turned.pdf")
        f = tmp_path / "turned.pdf"
    steps = []
    made = parse(f, tmp_path / "out", lambda what, share: steps.append(share), languages=["eng", "deu"])
    text = " ".join((made.root / "main.tex").read_text(encoding="utf-8").split())
    assert "Nobody had seen the lighthouse keeper since Tuesday." in text and "Größere Schiffe kamen selten." in text
    assert "A Letter from the Sea" in text and made.notes and steps == sorted(steps)


@works
def test_it_can_be_stopped(tmp_path):
    class Stop(Exception):
        pass

    def seen(_what, share):
        if share >= 0.05:
            raise Stop

    with pytest.raises(Stop):
        ocr.recognize(SCAN, [0], ["eng"], tmp_path, seen)


def test_only_what_is_known_is_taken(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr, "_folders", lambda: [tmp_path])
    monkeypatch.setattr(ocr, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(ocr.web, "fetch", lambda url: io.BytesIO(b"something else"))
    with pytest.raises(ocr.OcrError, match="not what it should be"):
        ocr.fetch("vie")
    monkeypatch.setattr(ocr.web, "fetch", lambda url: (_ for _ in ()).throw(OSError("no network")))
    with pytest.raises(ocr.OcrError, match="no network"):
        ocr.fetch("vie")
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]
    assert set(ocr.OF_LOCALE.values()) <= set(ocr.LANGUAGES)


def test_the_question(monkeypatch):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    _ = QApplication.instance() or QApplication([])
    from opentex.gui.parsing import OcrDialog

    monkeypatch.setattr(ocr, "missing", lambda languages: 4_100_000 * len(languages))
    d = OcrDialog("letter.pdf", 2, 5)
    d.first.setCurrentIndex(d.first.findData("frk"))
    d.second.setCurrentIndex(d.second.findData("lat"))
    assert "8 MB" in d.note.text()
    d._go()
    assert d.languages == ["frk", "lat"]
    assert OcrDialog("letter.pdf", 2, 5).languages == []  # left out
