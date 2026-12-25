"""Compiling by itself: after edits, and while typing."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from conftest import needs_tex  # noqa: E402
from opentex.core.compiler import Compiler, CompileResult  # noqa: E402
from opentex.core.logparser import Diagnostic  # noqa: E402
from opentex.core.project import create_project  # noqa: E402
from opentex.core.settings import Settings  # noqa: E402


@pytest.fixture
def window(tmp_path):
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    s = Settings(projects_dir=str(tmp_path), auto_compile=False, language="en", tex_declined=True)
    w = MainWindow(s, app)
    w.show()
    w.open_project(str(create_project(tmp_path, "Demo", "blank").root))
    yield w, w.workspace, s
    w.close()


def _res(*kinds, **kw):
    return CompileResult("error" not in kinds, "latexmk", w_pdf, diagnostics=[Diagnostic(k, k) for k in kinds], message="x", **kw)


w_pdf = None


def test_the_button_makes_room_for_the_status(window, monkeypatch, tmp_path):
    global w_pdf
    w, ws, s = window
    w_pdf = tmp_path / "a.pdf"
    monkeypatch.setattr(type(ws), "_load_pdf", lambda *a: None)
    st = w.auto_status
    assert w.typeset_act.isVisible() and not w.auto_act.isVisible()
    for auto, live in ((True, False), (False, True)):
        s.auto_compile, s.live_compile = auto, live
        w._sync_ui()
        assert w.auto_act.isVisible() and not w.typeset_act.isVisible()
    assert st.text() == "Automatic compilation is active"
    ws._set_status("busy", "…")
    assert st.state == "ok"  # not for a moment
    for _ in range(200):  # 0.3 s, but timers can be late on a computer with much to do
        if st.state == "busy":
            break
        QTest.qWait(20)
    assert st.state == "busy" and "underway" in st.text()
    ws._compiled(_res("warning"))
    assert st.state == "warning" and "snags" in st.text()
    ws._quiet = True
    ws.side_stack.setCurrentIndex(0)
    ws._compiled(_res("error"))
    assert st.state == "error" and "bump" in st.text() and ws.side_stack.currentIndex() == 0
    st.click()
    assert ws.side_stack.currentIndex() == 2  # the problems
    ws._compiled(_res())
    assert st.state == "ok"
    w.resize(800, 600)
    QTest.qWait(10)
    if w.width() < 860:  # with Qt 5 on Windows it doesn't get that narrow
        assert st.compact and st.width() < 40


def test_the_status_is_underlined_only_when_pointed_at(window, monkeypatch):
    from PySide6.QtCore import Qt

    w, ws, s = window
    runs = []
    monkeypatch.setattr(ws, "compile", lambda *a, **kw: runs.append(1))
    s.auto_compile = True
    w._sync_ui()
    st = w.auto_status
    monkeypatch.setattr(st, "underMouse", lambda: False)
    w.activateWindow()
    ws.current_editor().setFocus()
    QTest.qWait(20)
    before = st.grab().toImage()
    QTest.mouseClick(st, Qt.LeftButton)
    QTest.qWait(20)
    assert runs and st.grab().toImage() == before
    st.setFocus(Qt.OtherFocusReason)  # handed over when what had it was hidden
    assert st.grab().toImage() == before
    monkeypatch.setattr(st, "underMouse", lambda: True)
    assert st.grab().toImage() != before


def test_when_it_compiles(window, monkeypatch):
    w, ws, s = window
    runs = []
    monkeypatch.setattr(ws, "compile", lambda live=False, quiet=False: runs.append((live, quiet)))
    ed = ws.current_editor()
    s.auto_save_ms = 50
    ed.insertPlainText("a")
    QTest.qWait(150)
    assert runs == []  # saved, no more
    s.auto_compile = True
    ed.insertPlainText("b")
    QTest.qWait(150)
    assert runs == [(False, False)]
    s.auto_save_ms, s.live_compile = 0, True
    runs.clear()
    for _ in range(20):  # without a pause
        ed.insertPlainText("c")
        QTest.qWait(100)
    assert runs and runs[0] == (True, False)
    # too slow for it, twice: from then on it waits for a pause; a quick whole compile gives it another chance
    ws._live = True
    ws._measure(_res(duration=9.0))
    assert ws.can_be_live()
    ws._measure(_res(duration=9.0))
    assert not ws.can_be_live()
    ws._live = False
    ws._measure(_res(duration=0.5))
    assert ws.can_be_live()
    # a quick run that leaves something: a whole one follows once the typing pauses
    ws._save_timer.stop()
    ws._live = True
    ws._measure(_res("warning", unsettled=True))
    assert ws._settle_timer.isActive()
    ed.insertPlainText("d")
    assert not ws._settle_timer.isActive()
    s.permit(ws.project.root, "scripts", True)
    assert not ws.can_be_live()


@needs_tex
def test_one_run_and_what_it_leaves(tmp_path):
    p = create_project(tmp_path, "Demo", "blank")
    first = Compiler(p, live=True).run()  # there is nothing to build upon: a whole one
    assert first.ok and not first.unsettled
    text = p.main_path.read_text(encoding="utf-8")

    def write(more):
        start, _, end = text.rpartition("\\end{document}")
        p.main_path.write_text(f"{start}{more}\n\\end{{document}}{end}", encoding="utf-8")
        return Compiler(p, live=True).run()

    word = write("A word.")
    assert word.ok and not word.unsettled and word.output.count("$ ") == 1
    ref = write("\\section{New}\\label{n} See \\ref{n}.")
    assert ref.unsettled
    whole = Compiler(p).run()
    assert whole.ok and not whole.warnings and not write("\\section{New}\\label{n} See \\ref{n}. More.").unsettled
    assert write("\\undefinedthing").errors


@needs_tex
def test_nothing_to_do_is_no_failure(tmp_path):
    import time

    p = create_project(tmp_path, "Demo", "blank")
    assert Compiler(p).run().ok
    time.sleep(1.2)
    again = Compiler(p).run()
    assert again.ok and "No PDF" not in again.message
