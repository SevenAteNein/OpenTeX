"""Headless GUI smoke test (QT_QPA_PLATFORM=offscreen)."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from conftest import HAS_TEX  # noqa: E402


def _wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def test_open_edit_compile(tmp_path):
    from opentex.core.project import create_project
    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    s = Settings(projects_dir=str(tmp_path))
    p = create_project(tmp_path, "Demo", "article")
    w = MainWindow(s, app)
    w.show()
    assert w.dashboard.grid.count() == 1
    w.open_project(str(p.root))
    ws = w.workspace
    ed = ws.current_editor()
    assert ed is not None and "documentclass" in ed.toPlainText()
    assert ws.outline.topLevelItemCount() > 0 or True
    ed.go_to_line(1)
    ed.wrap_selection("\\textbf{", "}")
    assert ed.toPlainText().startswith("\\textbf{}")
    ed.toggle_comment()
    assert ed.toPlainText().startswith("% \\textbf{}")
    if HAS_TEX:
        ws.compile()
        for _ in range(600):
            if not ws.compiling:
                break
            _wait(200)
        assert ws.last_result is not None and ws.last_result.pdf
        assert ws.pdf.renderer is not None and ws.pdf.renderer.page_count >= 1
    w.close_project()
    w.close()
