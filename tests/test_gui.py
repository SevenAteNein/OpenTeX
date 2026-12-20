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
    assert len(w.dashboard.grid.cards) == 1
    w.open_project(str(p.root))
    ws = w.workspace
    ed = ws.current_editor()
    assert ed is not None and "documentclass" in ed.toPlainText()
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


def test_gallery_previews_and_tilt(tmp_path):
    from PySide6.QtCore import QPointF

    from opentex.gui.dashboard import NewProjectDialog
    from opentex.gui.theme import apply_theme

    app = QApplication.instance() or QApplication([])
    colors = apply_theme(app, "opentex:OpenTeX", "dark")
    assert colors.dark and colors.logo == "#ffffff"
    d = NewProjectDialog(colors)
    cards = d.grid.cards
    assert len(cards) >= 15 and all(c.pm is not None for c in cards)
    card = cards[1]
    # hovering tilts the page towards the pointer, leaving restores it
    card._target = QPointF(1, 0)
    card._hover_target = 1.0
    card._start()
    _wait(400)
    assert card._tilt.x() > 0.9 and card._hover > 0.9
    img = card.grab().toImage()
    assert not img.isNull()
    card.leaveEvent(None)
    _wait(500)
    assert abs(card._tilt.x()) < 0.01
    d._select(cards[2])
    assert d.selected.id == cards[2].template.id and d.name.text()
    d.close()


def test_layout_modes_and_theme_switch(tmp_path):
    from opentex.core.project import create_project
    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    s = Settings(projects_dir=str(tmp_path))
    p = create_project(tmp_path, "Demo", "blank")
    w = MainWindow(s, app)
    w.show()
    w.open_project(str(p.root))
    ws = w.workspace
    ws.set_layout(0)
    assert ws.pdf.isHidden() and not ws.center.isHidden()
    ws.set_layout(2)
    assert ws.center.isHidden() and not ws.pdf.isHidden()
    ws.set_layout(1)
    s.theme_source, s.appearance = "opentex:Graphite", "light"
    w.reapply_theme()
    assert not w.colors.dark and w.colors.name == "Graphite"
    w.close_project()
    w.close()
