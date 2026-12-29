"""The Asset wizard's window: what is done in it, and what stands in the source then"""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QTableWidgetSelectionRange  # noqa: E402

from conftest import needs_tex  # noqa: E402
from opentex.core.project import create_project  # noqa: E402
from opentex.core.settings import Settings  # noqa: E402

BODY = r"""\documentclass{article}
\usepackage{graphicx}
\begin{document}
Before.

\begin{figure}[tb]
  \centering
  \includegraphics[width=0.5\linewidth]{a.png} % keep
  \caption{One}\label{fig:a}
\end{figure}

See \ref{fig:a}. It was a dark night.

\begin{table}
  \begin{tabular}{lr}
    \hline
    A & 1 \\
    B & 2 \\
    \hline
  \end{tabular}
\end{table}

End \ding{167} here.
\end{document}
"""


def _picture(path, colour="red"):
    im = QImage(60, 40, QImage.Format_RGB32)
    im.fill(QColor(colour))
    assert im.save(str(path))


@pytest.fixture
def window(tmp_path):
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    p = create_project(tmp_path, "P", "blank")
    p.write_text("main.tex", BODY)
    _picture(p.root / "a.png")
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, language="en", tex_declined=True, auto_save_ms=0), app)
    w.show()
    w.open_project(str(p.root))
    yield w
    if w.asset_window:
        w.asset_window.close()


def _open(w, at=None):
    ed = w.workspace.current_editor()
    if at is not None:
        cur = ed.textCursor()
        cur.setPosition(ed.text().index(at))
        ed.setTextCursor(cur)
    w.assets()
    return ed, w.asset_window


def _write(field, text):
    field.selectAll()
    QTest.keyClicks(field, text) if text else QTest.keyClick(field, Qt.Key_Backspace)
    QTest.keyClick(field, Qt.Key_Return)


def test_a_figure_that_is_there(window):
    ed, z = _open(window, "One}")
    assert z.kind == "figure" and z.f["caption"].text() == "One" and z.how_wide.text() == "50 %" and not z.shown.pixmap().isNull()
    _write(z.f["caption"], "Two")
    assert ed.text() == BODY.replace("{One}", "{Two}") and z.list.item(1).text().startswith("Two")
    z.slide.setValue(80)
    z._now()
    _write(z.f["label"], "fig:b")
    want = BODY.replace("{One}", "{Two}").replace("0.5\\linewidth", "0.8\\linewidth").replace("fig:a", "fig:b")
    assert ed.text() == want
    z.f["place"].setCurrentIndex(z.f["place"].findData("right"))
    z.f["place"].activated.emit(0)
    assert "\\begin{wrapfigure}{r}{0.8\\textwidth}" in ed.text() and "\\usepackage{wrapfig}\n\\begin{document}" in ed.text()
    assert z.f["place"].currentData() == "right" and z.how_wide.text() == "80 %"
    ed.undo()  # the package goes along
    assert ed.text() == want
    for _ in range(3):
        ed.undo()
    assert ed.text() == BODY
    QTest.qWait(500)
    assert z.f["caption"].text() == "One"  # it follows the source
    z.b_remove.click()
    assert "figure" not in ed.text().replace("wrapfig", "") and z.at is None


def test_wrong_width_changes_nothing(window):
    ed, z = _open(window, "One}")
    _write(z.how_wide, "wide")
    assert ed.text() == BODY and "80 %" in z.note.text()
    _write(z.how_wide, "4,5 cm")
    assert "[width=4.5cm]" in ed.text()


def test_a_new_figure(window, tmp_path, monkeypatch):
    ed, z = _open(window, "It was")
    assert z.at is None and not z.b_ok.isEnabled()
    away = tmp_path / "elsewhere"
    away.mkdir()
    _picture(away / "my #1 photo.png", "blue")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(away / "my #1 photo.png"), ""))
    z._file_chosen(z.file.count() - 1)
    root = window.workspace.project.root
    assert z.new_files == ["figures/my-1-photo.png"] and (root / "figures/my-1-photo.png").is_file()
    z.f["caption"].setText("New")
    z._preview()
    assert z.b_ok.isEnabled()
    z.b_ok.click()
    text = ed.text()
    assert "dark night.\n\\begin{figure}[htbp]\n  \\centering\n  \\includegraphics[width=0.8\\linewidth]{figures/my-1-photo.png}\n  \\caption{New}\n\\end{figure}\n" in text
    assert z.asset and z.asset.title(text) == "New" and z.b_remove.isVisible()
    ed.undo()
    assert ed.text() == BODY


def test_a_table(window):
    ed, z = _open(window, "B &")
    assert z.kind == "table" and z.cells.rowCount() == 2 and z.lines.currentData() == "own"
    z.cells.item(1, 1).setText("7")
    assert ed.text() == BODY.replace("B & 2", "B & 7")
    z.cells.setCurrentCell(0, 1)
    z._grid("col+")
    z._grid("row-")
    z.cells.setRangeSelected(QTableWidgetSelectionRange(0, 0, 0, 1), True)
    z._grid("merge")
    assert "\\multicolumn{2}{c}{}" in ed.text() and z.cells.columnSpan(0, 0) == 2
    z.lines.setCurrentIndex(z.lines.findData("booktabs"))
    z._grid("lines")
    text = ed.text()
    assert "\\toprule" in text and "\\hline" not in text and "\\usepackage{booktabs}" in text
    QGuiApplication.clipboard().setText("x\t5%\ny\t6")
    z.cells.setCurrentCell(2, 0)
    QTest.keyClick(z.cells, Qt.Key_V, Qt.ControlModifier)
    assert "x " in ed.text() and "5\\%" in ed.text() and z.cells.rowCount() == 4


def test_a_new_table(window):
    ed, z = _open(window, "It was")
    z.tabs.setCurrentIndex(1)
    z.cells.item(0, 0).setText("Name")
    z.cells.item(1, 0).setText("Ada")
    z.t["caption"].setText("People")
    z._preview()
    z.b_ok.click()
    text = ed.text()
    assert "\\caption{People}\n  \\begin{tabular}{lll}\n    \\toprule\n    Name &" in text and "\\usepackage{booktabs}" in text
    z.cells.item(1, 0).setText("Grace")  # it goes on in the document
    assert "Grace  &" in ed.text() and "Ada" not in ed.text()


def test_ornaments(window):
    ed, z = _open(window, "\\ding")
    assert z.kind == "ornament" and z.group.currentData() == "leaf"
    chosen = [b for b in z.buttons if b.isChecked()]
    assert [b.entry["code"] for b in chosen] == ["\\ding{167}"]
    other = next(b for b in z.buttons if b.entry["code"] == "\\aldine")
    other.click()
    assert "End \\aldine here." in ed.text() and "\\usepackage{fourier-orns}" in ed.text()
    z.list.setCurrentRow(0)
    z.group.setCurrentIndex(z.group.findData("break"))
    z.buttons[3].click()
    z.how.setCurrentIndex(1)
    _write(z.wide, "5 cm")
    assert "\\pgfornament[width=5cm]{" in z.code.toPlainText()
    z.b_ok.click()
    assert "\\begin{center}\n  \\pgfornament[width=5cm]{" in ed.text() and z.asset.env == "pgfornament"
    _write(z.wide, "2 cm")
    assert "\\pgfornament[width=2cm]{" in ed.text()


def test_a_large_letter(window):
    ed, z = _open(window, "Before")
    z.tabs.setCurrentIndex(2)
    z.b_letter.click()
    assert "\\lettrine{B}{efore}." in ed.text() and "\\usepackage{lettrine}" in ed.text() and z.letter.isVisible()
    z.deep.setValue(4)
    _write(z.letter_fields["lhang"], "0.3")
    assert "\\lettrine[lines=4,lhang=0.3]{B}{efore}" in ed.text()
    z.b_remove.click()
    assert "Before." in ed.text() and "\\lettrine" not in ed.text()


def test_it_can_be_detached_and_knows_its_documents(window):
    _ed, z = _open(window)
    assert z.button is window.b_assets
    z.detach()
    assert z.button is None and z.isVisible()
    window.workspace.project.write_text("b.typ", "= Hello")
    window.workspace.open_file("b.typ")
    window._show_undo()
    assert not window.b_assets.isEnabled()


@needs_tex
def test_tex_likes_the_result(window):
    from opentex.core.compiler import compile_project

    ed, z = _open(window, "One}")
    z.f["place"].setCurrentIndex(z.f["place"].findData("left"))
    z.f["place"].activated.emit(0)
    z.turn.setValue(10)
    _write(z.crop[0], "5")
    z.tabs.setCurrentIndex(1)
    z.list.setCurrentRow(1)
    z.lines.setCurrentIndex(z.lines.findData("lines"))
    z._grid("lines")
    window.workspace.project.write_text("main.tex", ed.text().replace("\\begin{document}", "\\usepackage{pifont}\n\\begin{document}"))
    r = compile_project(window.workspace.project, backend="engine")
    assert r.ok and not r.errors, [d.message for d in r.diagnostics]
