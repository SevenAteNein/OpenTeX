"""To-dos: finding them in a source, their tab in the outline, and what people say about one."""

import json
import os
import shutil
from pathlib import Path

import pytest

from opentex.core.latex import count_words
from opentex.core.project import create_project
from opentex.core.todos import comment_out_todos, find_todos

CASES = json.loads((Path(__file__).parent / "todos.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES["find"])
def test_finding_them(case):
    assert [[t.line, t.start, t.end, t.text] for t in find_todos(case["text"])] == case["want"]


@pytest.mark.parametrize(("source", "want"), CASES["comment_out"])
def test_tex_does_not_stop_at_them(source, want):
    assert comment_out_todos(source) == want


def test_they_are_no_words():
    assert count_words("One two\n#TODO three\n% #TODO four\n") == count_words("One two\n")


pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QFrame  # noqa: E402

SOURCE = """\\documentclass{article}
% #TODO: choose a class
\\begin{document}
\\section{One}
Text. % #TO-DO check this
\\subsection{Two}
% #TODO
\\end{document}
"""


@pytest.fixture
def ws(tmp_path):
    from opentex.core.settings import Settings
    from opentex.gui import app as gui

    app = QApplication.instance() or QApplication([])
    root = create_project(tmp_path, "Paper", "blank").root
    (root / "main.tex").write_text(SOURCE, encoding="utf-8")
    w = app.opentex_window = gui.MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, animations=False), app)
    w.offer_tex = lambda *_: None
    w.resize(1100, 700)
    w.show()
    w.open_project(str(root))
    ws = w.workspace
    ws.side_tabs.set_index(1)
    ws.side_stack.setCurrentIndex(1)
    ws._refresh_analysis()
    QTest.qWait(50)
    yield ws
    w.close_project()
    w.close()
    del app.opentex_window


def rows(ws):
    from opentex.gui.outlinetree import LINE

    return [(it.text(0), it.data(0, LINE), it.parent().text(0) if it.parent() else "") for it in ws.outline.entries()]


def click(ws, it, right=False, twice=False):
    r = ws.outline.visualItemRect(it)
    at = QPoint(r.right() - ws.outline.spare() - 12 if right else r.left() + 20, r.center().y())
    (QTest.mouseDClick if twice else QTest.mouseClick)(ws.outline.viewport(), Qt.LeftButton, Qt.NoModifier, at)


def line_of(ws):
    return ws.current_editor().textCursor().blockNumber() + 1


def test_the_tab(ws):
    page = ws.outline_page
    assert [b.text() for b in page.tabs.buttons] == ["CONTENTS", "TO-DOs"]
    assert rows(ws) == [("One", 4, ""), ("Two", 6, "One")] and ws.outline.gray == 0
    page.tabs.buttons[1].click()
    assert ws.outline.gray == 1 and page.none.isHidden()
    assert rows(ws) == [("choose a class", 2, ""), ("One", 4, ""), ("check this", 5, "One"), ("Two", 6, "One"), ("To-do", 7, "Two")]
    page.grab()
    click(ws, ws.outline.entries()[3])  # titles are still links
    assert line_of(ws) == 6
    ws.current_editor().setPlainText("\\section{One}\n")
    ws._refresh_analysis()
    assert rows(ws) == [("One", 1, "")] and not page.none.isHidden()
    page.tabs.buttons[0].click()
    assert page.none.isHidden() and ws.outline.gray == 0


def test_one_click_two_clicks_and_the_number(ws):
    ws.outline_page.tabs.buttons[1].click()
    it = ws.outline.entries()[2]
    click(ws, it, right=True)
    assert line_of(ws) == 5
    ws.current_editor().go_to_line(1)
    click(ws, it)
    click(ws, it, twice=True)
    assert line_of(ws) == 5
    QTest.qWait(400)
    assert ws._todo_box is None  # it was two clicks
    click(ws, it)
    QTest.qWait(400)
    box = ws._todo_box
    assert box and box.isVisible() and line_of(ws) == 5
    box.close()
    assert ws._todo_box is None
    ws.outline.setCurrentItem(ws.outline.entries()[4])
    QTest.keyClick(ws.outline, Qt.Key_Return)
    assert line_of(ws) == 7


def test_what_is_said_is_a_comment(ws):
    ws.outline_page.tabs.buttons[1].click()
    todo = ws.outline.entries()[2].data(0, 258)
    ws._open_todo(todo)
    box = ws._todo_box
    assert not box.now and box.private.isVisibleTo(box)
    box.text.setPlainText("Is it still true?")
    box.b_add.click()
    (c,) = ws.comments.all.values()
    assert (c.file, c.quote, c.text) == ("main.tex", "#TO-DO check this", "Is it still true?")
    assert c.id in ws.notes_panel.cards and [x.id for x in box.now] == [c.id] and not box.private.isVisibleTo(box)
    box.text.setPlainText("Yes.")
    box.b_add.click()
    assert [r.text for r in c.replies] == ["Yes."] and len(ws.comments.all) == 1
    ws.notes_panel.replied.emit(c.id, "From the column")  # and the other way round
    assert len(box.now[0].replies) == 2
    box.resolved.emit(c.id, True)
    assert c.resolved
    box.text.setPlainText("not sent")
    box.close()
    # The to-do moves, and its comment with it.
    ed = ws.current_editor()
    ed.setPlainText("% first\n" + ed.toPlainText())
    ws._refresh_analysis()
    ws._open_todo(ws.outline.entries()[2].data(0, 258))
    box = ws._todo_box
    assert [x.id for x in box.now] == [c.id] and box.text.toPlainText() == "not sent"
    box.b_all.click()
    assert ws.side_stack.currentIndex() == 4 and ws._todo_box is None


def test_the_box_has_room_for_what_is_said(ws):
    ws.outline_page.tabs.buttons[1].click()
    ws._open_todo(ws.outline.entries()[2].data(0, 258))
    box = ws._todo_box
    bar = box.scroll.verticalScrollBar()
    for n in range(1, 9):
        box.text.setPlainText("What somebody says about it, in more than one line of the box. " * 2)
        box.b_add.click()
        QTest.qWait(30)
        for card in box.scroll.widget().findChildren(QFrame, "noteCard"):
            assert card.height() >= card.layout().heightForWidth(card.width())
        assert (bar.maximum() > 0) == (box.scroll.height() == 240), n
    assert bar.maximum() > 0 and bar.value() == bar.maximum()
    box.close()


@pytest.mark.skipif(not shutil.which("pdflatex"), reason="needs TeX")
def test_a_bare_one_with_real_tex(tmp_path):
    from opentex.core.compiler import Compiler

    p = create_project(tmp_path, "Paper", "blank")
    source = "\\documentclass{article}\n#TODO: a class\n\\begin{document}\nOne.\n  #TO-DO more\n\nTwo.\n\\end{document}\n"
    main = p.root / "main.tex"
    main.write_text(source, encoding="utf-8")
    result = Compiler(p).run()
    assert result.ok and not [d for d in result.diagnostics if d.severity == "error"] and main.read_text(encoding="utf-8") == source
    main.write_text(source.replace("Two.", "\\nothing"), encoding="utf-8")
    result = Compiler(p).run()  # what TeX says is still about the user's own file
    assert [(d.file, d.line) for d in result.diagnostics if d.severity == "error"] == [("main.tex", 7)]
