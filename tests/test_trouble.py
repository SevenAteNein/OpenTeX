"""Errors that nobody expected are said, and written down. And the panels at the edge look alike."""

import sys

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from opentex.core.compiler import Compiler  # noqa: E402
from opentex.core.project import create_project  # noqa: E402
from opentex.gui import app as gui  # noqa: E402
from opentex.gui import trouble  # noqa: E402

SECTIONS = "\\documentclass{article}\n\\begin{document}\n\\section{One}\n\\subsection{Part}\n\\section{Two}\n\\end{document}\n"


@pytest.fixture
def window(tmp_path):
    from opentex.core.settings import Settings

    app = QApplication.instance() or QApplication([])
    w = app.opentex_window = gui.MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, animations=False), app)
    w.offer_tex = lambda *_: None
    w.resize(1300, 800)
    w.show()
    trouble._said.clear()
    yield w
    w.close_project()
    w.close()
    del app.opentex_window


def test_a_project_that_cannot_be_shown_says_why(window, tmp_path, monkeypatch):
    said = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: said.append(a[2]))
    root = create_project(tmp_path, "Paper", "blank").root
    real = gui.Workspace.rebuild_index
    monkeypatch.setattr(gui.Workspace, "rebuild_index", lambda _self: 1 / 0)
    window.open_project(str(root))
    assert "Paper" in said[0] and "division by zero" in said[0]
    assert window.workspace is None and window.stack.currentWidget() is window.dashboard and QApplication.overrideCursor() is None
    assert "ZeroDivisionError" in trouble.file().read_text(encoding="utf-8")
    monkeypatch.setattr(gui.Workspace, "rebuild_index", real)
    window.open_project(str(root))
    assert window.workspace.project.root == root.resolve() and len(said) == 1


def test_an_error_after_a_click_is_said_once(window, tmp_path, monkeypatch):
    window.open_project(str(create_project(tmp_path, "Paper", "blank").root))
    said = []
    monkeypatch.setattr(window, "flash", lambda text, _ms=0: said.append(text))
    monkeypatch.setattr(sys, "excepthook", trouble._caught)
    for _ in range(3):
        try:
            raise OSError(5, "Input/output error")
        except OSError:
            trouble._caught(*sys.exc_info())
    QTest.qWait(50)
    assert len(said) == 1 and said[0].startswith("Something went wrong: [Errno 5] Input/output error. Help")


def test_the_assistant_has_the_heading_of_the_command_palette(window, tmp_path):
    window.open_project(str(create_project(tmp_path, "Paper", "blank").root))

    def look(head, column):
        QTest.qWait(80)
        assert head.isVisible()
        at = head.mapTo(window, QPoint(0, 0))
        right = window.width() - head.b_close.mapTo(window, QPoint(0, 0)).x()
        return at.y(), head.height(), right, head.objectName(), head.title.font().pixelSize(), head.title.text().isupper()

    window.a_ai.setChecked(True)
    dock = window.docks[0]
    assistant = look(dock.titleBarWidget(), dock)
    assert window.ai_panel.mapTo(window, QPoint(0, 0)).y() == assistant[0] + assistant[1]  # nothing is under the heading
    dock.titleBarWidget().b_close.click()
    assert not dock.isVisible() and not window.a_ai.isChecked()
    window.command_palette()
    assert look(window.side.head, window.side) == assistant


def test_the_room_beside_the_output_button_and_the_outline(window, tmp_path):
    root = create_project(tmp_path, "Paper", "blank").root
    (root / "main.tex").write_text(SECTIONS, encoding="utf-8")
    window.open_project(str(root))
    ws = window.workspace
    QTest.qWait(80)
    bar, line, button = ws.typeset_bar, ws.bar_line.geometry(), ws.b_log.geometry()
    assert abs((bar.width() - button.right()) - (button.left() - line.right())) <= 1

    o = ws.outline
    first = o.visualItemRect(o.topLevelItem(0))
    assert first.left() > 0 and abs(o.spare() - first.left()) <= 1


def test_luatex_forgets_where_a_font_was(tmp_path, monkeypatch):
    p = create_project(tmp_path, "Paper", "blank")
    (p.root / "fonts").mkdir()
    (p.root / "fonts" / "EBGaramond12-Regular.otf").write_bytes(b"")
    kept = tmp_path / "var" / "luatex-cache" / "generic" / "fonts" / "otl"
    kept.mkdir(parents=True)
    for name in ("ebgaramond12-regular.lua", "ebgaramond12-regular.luc", "lmroman10-regular.luc"):
        (kept / name).write_text("return {}")
    c = Compiler(p, permits=set())

    def run(args, _cwd, _env=None):
        c._output += ["$ " + " ".join(args), str(tmp_path / "var") if args[-1].endswith("VAR") else ""]
        return 0

    monkeypatch.setattr(c, "_run", run)
    c._output = ["This is LuaHBTeX", "(./main.aux))"]
    assert not c._lost_font()
    c._output = ["! error:  (file ) (type 0): cannot find file ''"]
    assert c._lost_font() and [f.name for f in kept.iterdir()] == ["lmroman10-regular.luc"]
    assert not c._lost_font()  # there is nothing left to forget: no endless circle


def test_errors_are_listened_for(monkeypatch):
    monkeypatch.setattr(sys, "excepthook", sys.__excepthook__)
    trouble.listen()
    assert sys.excepthook is trouble._caught
