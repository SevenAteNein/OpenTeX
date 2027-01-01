"""Several passages at once, find and replace, and the text of the PDF."""

import shutil

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QTextCursor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from opentex.core.project import create_project  # noqa: E402
from opentex.core.settings import Settings  # noqa: E402
from opentex.gui import app as gui  # noqa: E402
from opentex.gui.pdftext import passage, printed  # noqa: E402

BODY = "\\documentclass{article}\n\\begin{document}\nThe cat 𝔸 and the \\emph{other} cat sat. Cat!\n\nAn office of\u00a0cats.\n\\end{document}\n"


@pytest.fixture
def window(tmp_path):
    a = QApplication.instance() or QApplication([])
    p = create_project(tmp_path, "Paper")
    (p.root / "main.tex").write_text(BODY, encoding="utf-8")
    w = gui.MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, auto_save_ms=0), a)
    w.offer_tex = lambda *_: None
    w.resize(1300, 820)
    w.show()
    w.open_project(str(p.root))
    yield w
    w.workspace.current_editor().document().setModified(False)
    w.close()


def _double(ed, word, n=0, mods=Qt.NoModifier):
    at = -1
    for _ in range(n + 1):
        at = ed.toPlainText().index(word, at + 1)
    c = QTextCursor(ed.document())
    c.setPosition(at + 1)
    where = ed.cursorRect(c).center()
    QTest.mouseClick(ed.viewport(), Qt.LeftButton, mods, where)
    QTest.mouseDClick(ed.viewport(), Qt.LeftButton, mods, where)


def test_macros_around_several_passages(window):
    ed = window.workspace.open_file("main.tex")
    _double(ed, "cat")
    _double(ed, "other", mods=Qt.ControlModifier)
    _double(ed, "sat", mods=Qt.ControlModifier)
    assert [c.selectedText() for c in ed.passages()] == ["cat", "other", "sat"]
    for copy in (ed.copy, lambda: QTest.keyClick(ed, Qt.Key_C, Qt.ControlModifier)):
        QGuiApplication.clipboard().clear()
        copy()
        assert QGuiApplication.clipboard().text() == "cat\nother\nsat"
    window.style_text("bold")
    assert "The \\textbf{cat} 𝔸 and the \\emph{\\textbf{other}} cat \\textbf{sat}." in ed.text() and not ed.picked
    ed.undo()
    assert ed.text() == BODY  # one step
    _double(ed, "cat")
    _double(ed, "sat", mods=Qt.ControlModifier)
    QTest.keyClick(ed, Qt.Key_Delete)
    assert "The  𝔸 and the \\emph{other} cat ." in ed.text()
    ed.undo()
    _double(ed, "cat")
    _double(ed, "sat")  # without Ctrl, only the last one
    assert [c.selectedText() for c in ed.passages()] == ["sat"]


def test_the_context_menu_has_the_macros(window):
    assert [a.text() for a in window.macro_entries()][:2] == [window.a_bold.text(), window.a_italic.text()]
    assert window.workspace.open_file("main.tex").macros() == window.macro_entries()


def test_find_counts_and_replace_says_how_many(window):
    ws, ed = window.workspace, window.workspace.open_file("main.tex")
    said = []
    ws.findbar.said.connect(said.append)
    window.ws.findbar.open(ed)
    bar = ws.findbar
    bar.find.setText("cat")
    QTest.qWait(220)
    assert bar.count.text() == "4" and len(ed.hits) == 4
    bar.find.setFocus()
    QTest.keyClick(bar.find, Qt.Key_Return)
    assert ed.textCursor().selectedText() == "cat" and bar.count.text() == "1 of 4"
    QTest.keyClick(bar.find, Qt.Key_Return)
    assert bar.count.text() == "2 of 4"
    bar.next(back=True)
    assert bar.count.text() == "1 of 4"
    bar.replace.setText("dog \\1")
    bar.replace_all()
    assert ed.text().count("dog \\1") == 4 and "of\u00a0dog" in ed.text()  # the space that does not break is still there
    assert said[-1].startswith("Replaced 4 instances of <span") and ">cat</span> with <span" in said[-1]
    bar.regex.setChecked(True)
    bar.find.setText("(off)ice")
    bar.replace.setText(r"\1-ice")
    bar.replace_all()
    assert "An off-ice" in ed.text() and said[-1].startswith("Replaced 1 instance of")
    bar.find.setText("(")
    bar.replace_all()
    bar.close_bar()
    assert not ed.hits


def test_what_a_source_looks_like_when_printed():
    assert printed("the \\emph{other} cat~sat \\cite{a}% no\n on 5\\%") == "the other cat sat on 5%"
    text = "One.\nThe \\emph{other}\n  cat sat.\nThe other"
    a, b = passage(text, 2, "other cat sat")
    assert text[a:b] == "other}\n  cat sat"
    assert passage(text, 2, "nothing like it") is None


@pytest.mark.skipif(not shutil.which("pdflatex"), reason="TeX is not installed")
def test_the_pdf_has_text_to_select(window):
    pytest.importorskip("pymupdf")
    ws = window.workspace
    ws.compile()
    for _ in range(300):
        QTest.qWait(100)
        if ws.last_result and ws.pdf.pages:
            break
    QTest.qWait(300)
    pdf = ws.pdf
    text = pdf.renderer.page_text(0)
    (a, b), *_ = text.find("office of cats")  # the PDF has a ligature there
    pdf.choice = ((0, a), (0, b))
    assert pdf.chosen_text() == "office of cats"
    pdf.copy()
    assert QGuiApplication.clipboard().text() == "office of cats"
    # With the mouse
    page = pdf.pages[0]
    first, last = text.rects(a, a + 1)[0], text.rects(b - 1, b)[0]
    spot = lambda r, side: page.on_screen(r).center().toPoint() + QPoint(side, 0)  # noqa: E731
    QTest.mousePress(page, Qt.LeftButton, Qt.NoModifier, spot(first, -3))
    pdf.stretch_choice(page.mapToGlobal(spot(last, 1)))
    assert pdf.chosen_text() == "office of cats" and pdf.chosen_on(0)
    # A highlight is a comment without words, and shows on both sides.
    ws._from_pdf("highlight", "office of cats")
    (c,) = ws.comments.all.values()
    assert c.quote == "office of\u00a0cats" and c.text == ""
    QTest.qWait(350)
    assert page.notes
    # What is searched for shows here, too, and the current one is strong.
    ws.findbar.open(ws.open_file("main.tex"))
    ws.findbar.find.setText("cat")
    ws.findbar.next()
    assert len(page.hits) == 4 and sum(now for _, now in page.hits) == 1
    ws.findbar.close_bar()
    assert not page.hits
