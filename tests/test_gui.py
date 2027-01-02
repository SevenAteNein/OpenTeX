"""Headless GUI smoke test (QT_QPA_PLATFORM=offscreen)."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from conftest import HAS_TEX  # noqa: E402
from opentex.core.compiler import which  # noqa: E402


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
        clear = ws.last_result.ok and not ws.last_result.diagnostics
        assert (ws.issues.currentWidget() is ws.all_clear) == clear
    w.close_project()
    w.close()


def test_gallery_previews_and_tilt(tmp_path):
    from PySide6.QtCore import QPointF

    from opentex.gui.gallery import NewProjectDialog
    from opentex.gui.theme import apply_theme

    app = QApplication.instance() or QApplication([])
    colors = apply_theme(app, "opentex:OpenTeX", "dark")
    assert colors.dark and colors.logo == "#ffffff"
    d = NewProjectDialog(colors)
    cards = d.grid.cards
    assert len(cards) >= 15 and all(c.pm is not None for c in cards)
    card = cards[1]
    # hovering turns the page away from the pointer, leaving restores it
    card._target = QPointF(1, 0)
    card._hover_target = 1.0
    card._start()
    for _ in range(50):  # as long as it takes on a busy computer
        _wait(100)
        if card._tilt.x() > 0.9 and card._hover > 0.9:
            break
    assert card._tilt.x() > 0.9 and card._hover > 0.9
    r = card.page_rect()
    height = lambda x: (lambda t: t.map(QPointF(x, r.bottom())).y() - t.map(QPointF(x, r.top())).y())(card._transform(r))  # noqa: E731
    assert height(r.right()) < height(r.left()) - 2  # the pointer is on the right, and that side gives way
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
    ws.set_layout(3)
    assert ws.center.isHidden() and not ws.pdf.isHidden()
    ws.set_layout(2)
    assert ws.scroll_link and s.scroll_link and w.a_link.isChecked() and not ws.center.isHidden()
    ws.set_layout(1)
    assert not ws.scroll_link and not w.a_link.isChecked()
    s.theme_source, s.appearance = "opentex:Graphite", "light"
    w.reapply_theme()
    assert not w.colors.dark and w.colors.name == "Graphite"
    w.close_project()
    w.close()


@pytest.mark.skipif(not HAS_TEX, reason="needs TeX for SyncTeX data")
def test_linked_scrolling_follows_both_ways(tmp_path):
    from opentex.core import synctex
    from opentex.core.project import create_project
    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    s = Settings(projects_dir=str(tmp_path))
    p = create_project(tmp_path, "Linked", "article")
    w = MainWindow(s, app)
    w.resize(1400, 800)
    w.show()
    w.open_project(str(p.root))
    ws = w.workspace
    ws.compile()
    for _ in range(600):
        if not ws.compiling:
            break
        _wait(200)
    _wait(500)
    assert ws._syncdata is not None and ws.pdf.renderer.page_count >= 2
    ed = ws.current_editor()
    pages = {it.text(0): it.data(0, Qt.UserRole + 1) for it in ws.outline.entries()}
    assert pages["Introduction"] == 1 and pages["Conclusion"] == 2
    w.a_link.trigger()  # the toolbar button
    assert ws.scroll_link and s.scroll_link
    frac = ws.LINK_FRACTION

    # Editor → PDF: put a line from the second page at the reading line.
    second = next(b.line for b in ws._syncdata.pages[2] if b.kind == "hbox" and b.line > 20)
    ed.scroll_line_to_fraction(second, frac)
    _wait(400)
    assert ws.pdf.point_at(frac)[0] == 2, "the PDF should have followed to page 2"

    # PDF → editor: scroll the PDF back to the top of page 1.
    ws.pdf.scroll_to_point(1, 120, frac)
    _wait(400)
    line = ed.line_at_fraction(frac)
    assert line < second, "the source should have followed back up"
    page, x, y = ws.pdf.point_at(frac)
    # Between two paragraphs, which one is nearer depends on a pixel.
    hits = [synctex.inverse(ws._syncdata, page, x, y + by)[1] for by in (-6, 0, 6)]
    assert min(abs(h - line) for h in hits) <= 3, (hits, line)

    # Nothing keeps moving once the user stops.
    before = (ws.pdf.scroll.verticalScrollBar().value(), ed.verticalScrollBar().value())
    _wait(600)
    assert (ws.pdf.scroll.verticalScrollBar().value(), ed.verticalScrollBar().value()) == before

    w.a_link.trigger()
    assert not ws.scroll_link
    w.close_project()
    w.close()


def test_popover_files_column_and_remote_edits(tmp_path):
    from opentex.core.project import Project, create_project
    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow
    from opentex.gui.popover import ProjectPopover

    app = QApplication.instance() or QApplication([])
    s = Settings(projects_dir=str(tmp_path))
    p = create_project(tmp_path, "Demo", "blank")
    w = MainWindow(s, app)
    w.show()
    w.open_project(str(p.root))
    ws = w.workspace

    # the popover: choices go to the project, permissions to this machine's settings only
    pop = ProjectPopover(ws.project, s, w.colors)
    pop.engine.setCurrentIndex(pop.engine.findData("lualatex"))
    pop.format.setCurrentIndex(pop.format.findData("amslatex"))
    pop.hide_temp.click()
    pop.shell.click()
    saved = Project(p.root)
    assert (saved.meta.engine, saved.meta.format, saved.meta.hide_temp) == ("lualatex", "amslatex", False)
    assert Settings.load().permitted(saved.root) == {"shell"}
    assert "shell" not in (p.root / ".opentex" / "project.json").read_text()
    pop.close()

    # files a compile made move below the wave
    (p.root / "main.log").write_text("x")
    ws.refresh_generated()
    assert ws.made.files == ["main.log"] and not ws.made.isHidden()
    _wait(400)
    rows = [ws.proxy.index(i, 0, ws.tree.rootIndex()).data() for i in range(ws.proxy.rowCount(ws.tree.rootIndex()))]
    assert "main.tex" in rows and "main.log" not in rows

    # somebody else's edit leaves this caret with its text, also beyond the BMP
    ed = ws.current_editor()
    ed.setPlainText("a𝔸b\u00a0c\nend")
    cur = ed.textCursor()
    cur.setPosition(5)
    ed.setTextCursor(cur)
    assert ed.caret() == 4
    ed.apply_operation([1, "𝔹\n", -1, 7])
    assert ed.text() == "a𝔹\nb\u00a0c\nend" and ed.caret() == 5
    ed.set_carets([(1, "#ff0000", "Ada")])
    assert not ed.grab().toImage().isNull()
    w.close_project()
    w.close()


@pytest.mark.skipif(not which("typst"), reason="Typst is not installed")
def test_a_typst_outline_has_pages_and_the_lines_near_the_cursor_stand_out(tmp_path):
    from opentex.core.project import Project
    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "main.typ").write_text("= One\n\nWords.\n#pagebreak()\n\n== Two\n\nMore.\n\n\n\nEnd.\n", encoding="utf-8")
    p = Project(tmp_path / "p")
    p.meta.main, p.meta.format = "main.typ", "typst"
    p.save_meta()
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False), app)
    w.resize(1300, 800)
    w.show()
    w.open_project(str(p.root))
    ws = w.workspace
    ws._refresh_analysis()
    one, two = ws.outline.entries()
    assert (one.data(0, Qt.UserRole), one.data(0, Qt.UserRole + 1)) == (1, None)  # not compiled yet
    ws.compile()
    for _ in range(100):
        _wait(100)
        if not ws.compiling:
            break
    _wait(100)
    one, two = ws.outline.entries()
    assert [it.data(0, Qt.UserRole + 1) for it in (one, two)] == [1, 2] and two.data(0, Qt.AccessibleTextRole) == "Two, 2 (ln. 6)"

    ed = ws.current_editor()
    ed.go_to_line(6)
    _wait(50)
    shot = ed.gutter.grab().toImage()
    paper, tall, k = QColor(ws.colors.surface), ed.fontMetrics().height(), shot.devicePixelRatio()

    def ink(line: int) -> int:
        """How far the number stands out from the paper."""
        top = ed.blockBoundingGeometry(ed.document().findBlockByNumber(line - 1)).translated(ed.contentOffset()).top()
        rows = range(int(top * k), int((top + tall) * k))
        return max(abs(shot.pixelColor(x, y).lightness() - paper.lightness()) for y in rows for x in range(int(10 * k), shot.width()))

    assert ink(6) > ink(7) > ink(8) > ink(9) and ink(6) > ink(5) > ink(4) > ink(3) and abs(ink(9) - ink(3)) < 12
    w.close_project()
    w.close()
