"""What somebody reports says nothing about who they are."""

import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from opentex.core import report
from opentex.core.paths import config_dir
from opentex.core.project import create_project


def test_names_are_taken_out(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "_user", lambda: "gracehopper")
    monkeypatch.setattr(report.platform, "node", lambda: "flowmatic.local")
    root = tmp_path / "Projects" / "Secret plan"
    said = report.scrub(
        f'File "{root / "chapters" / "my diary.tex"}", line 3\n{Path.home() / "x" / "y.py"}\n{root.parent}/Other/a.bib is gone\n'
        "opentex://abcdef@relay.example.org/topsecretcode joined\nwrite to grace@navy.example.mil\nsk-abcdefghijklmnop1234 and Bearer abcdefghijklmno\n"
        "from 192.168.1.20 and 127.0.0.1, version 6.11.2, GraceHopper on flowmatic, OpenTeX 0.29.2.1",
        root, tmp_path / "Projects",
    )  # fmt: skip
    for secret in ("Secret", "diary", "Other", "topsecret", "navy", "abcdefghijkl", "192.168", "race", "flowmatic", str(Path.home())):
        assert secret not in said, said
    for kept in (".tex", "line 3", "127.0.0.1", "6.11.2", "0.29.2.1", ".bib", "~", "<invitation>", "<e-mail>"):
        assert kept in said


def test_about_a_project(tmp_path):
    p = create_project(tmp_path, "Secret plan", "article")
    said = report.as_text("Project", report.about_project(p))
    assert "2 × .tex" in said and "pdflatex" in said and "Secret" not in said and "main" not in said


def test_the_last_errors():
    assert report.last_errors() == ""
    config_dir().mkdir(parents=True, exist_ok=True)
    long = "\n".join(f"line {n}" for n in range(90))
    (config_dir() / "errors.log").write_text("".join(f"2027-01-0{n} 10:00:00  0.29  linux\nTraceback {n}\n{long}\n\n" for n in range(1, 6)))
    said = report.last_errors()
    assert "Traceback 2" not in said and "Traceback 3" in said and "Traceback 5" in said and "…" in said and "line 89" in said and "line 40" not in said


def test_the_address_fits():
    link, whole = report.address("A & B", "Größe\n" * 20)
    q = parse_qs(urlsplit(link).query)
    assert whole and q["title"] == ["A & B"] and q["body"] == ["Größe\n" * 20] and link.startswith("https://github.com/SevenAteNein/OpenTeX/issues/new?")
    link, whole = report.address("x", "ä" * 9000)
    assert not whole and len(link) <= report.MOST and parse_qs(urlsplit(link).query)["body"][0].endswith("please paste it here.)")


def test_the_dialog(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QDesktopServices, QGuiApplication
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    _ = QApplication.instance() or QApplication([])
    from opentex.gui.reporting import ReportDialog

    went = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: went.append(bytes(url.toEncoded()).decode()) or True)
    d = ReportDialog(create_project(tmp_path, "Secret plan", "article"), str(tmp_path))
    for _n in range(200):
        if d.found:
            break
        QTest.qWait(50)
    assert "### System" in d.details.toPlainText() and "### Project" in d.details.toPlainText() and "Found" in d.details.toPlainText() and not went
    d.about.box.setChecked(False)
    assert "### Project" not in d.details.toPlainText()
    d.title.setText("The PDF is blank")
    d.happened.setPlainText("I pressed Compile.")
    d.details.appendPlainText("My own line")
    d.copy()
    assert "I pressed Compile." in QGuiApplication.clipboard().text() and "My own line" in QGuiApplication.clipboard().text()
    d.send()
    said = parse_qs(urlsplit(went[0]).query)
    assert said["title"] == ["The PDF is blank"] and "My own line" in said["body"][0] and "Secret" not in went[0]
    d.deleteLater()
