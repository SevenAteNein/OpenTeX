"""The names of the sidebars, the capsules in Files, the note in Issues, and lists that need no scrolling."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPixmap  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402


def _window(tmp_path, root):
    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, language="en"), app)
    w.resize(1300, 800)
    w.show()
    w.open_project(str(root))
    return w


@pytest.fixture
def project(tmp_path):
    from opentex.core.project import create_project

    p = create_project(tmp_path, "Demo", "article")
    (p.root / "own.sty").write_text("\\ProvidesPackage{own}\n", encoding="utf-8")
    (p.root / "setup.tex").write_text("\\usepackage{xcolor}\n", encoding="utf-8")
    (p.root / "chapter.tex").write_text("Some words.\n", encoding="utf-8")
    return p


def test_capsules_say_what_a_file_is(project, tmp_path):
    from opentex.gui.filetree import CAPSULE, role_of

    pdf = project.pdf_path()
    pdf.parent.mkdir(exist_ok=True)
    pdf.write_bytes(b"%PDF-1.4\n")
    w = _window(tmp_path, project.root)
    ws = w.workspace
    try:
        for _ in range(100):
            if ws.proxy.rowCount(ws.tree.rootIndex()) >= 6:
                break
            QTest.qWait(30)
        rows = [ws.proxy.index(i, 0, ws.tree.rootIndex()) for i in range(ws.proxy.rowCount(ws.tree.rootIndex()))]
        roles = {i.data(): i.data(CAPSULE) for i in rows}
        assert roles == {
            "main.tex": "root", "formatting.tex": "format", "setup.tex": "format", "references.bib": "bib", "own.sty": "package", "chapter.tex": None,
        }  # fmt: skip
        assert ws.made.files == [ws.made.output] and ws.made.output.endswith("main.pdf")
        assert ws.tree.goes_on  # in dots, to what the compile made
        ws.set_main("chapter.tex")
        assert {i.data(): i.data(CAPSULE) for i in rows}["chapter.tex"] == "root"
        ws.left.grab()  # draws them
    finally:
        w.close_project()
        w.close()
    assert role_of("a/b.CLS", "main.tex", set()) == "package" and role_of("notes.txt", "main.tex", set()) == ""


def test_every_page_has_its_name_and_issues_their_note(project, tmp_path):
    from opentex.gui.workspace import ALL_CLEAR

    build = project.pdf_path()
    build.parent.mkdir(exist_ok=True)
    build.write_bytes(b"%PDF-1.4\n")
    log = "This is pdfTeX\n(./main.tex\n%s)\nOutput written on main.pdf (1 page, 9 bytes).\n"
    full = "Overfull \\hbox (12.0pt too wide) in paragraph at lines 3--4\n[]\\OT1/cmr/m/n/10 words\n\n"
    for text, clear, has in (("", True, True), (full, False, True), ("! Undefined control sequence.\nl.3 \\nope\n\n", False, False)):
        build.with_suffix(".log").write_text(log % text, encoding="utf-8")
        w = _window(tmp_path, project.root)
        ws = w.workspace
        try:
            names = []
            for b in ws.side_tabs.buttons:
                b.click()
                names.append(ws.side_title.text())
            assert names == ["FILES", "OUTLINE", "ISSUES", "CO-WORKING", "COMMENTS AND CHAT"]
            assert ws.side_title.alignment() & Qt.AlignHCenter
            assert (ws.issues.currentWidget() is ws.all_clear) == clear
            shown = ws.all_clear.text() if clear else ws.problems.toPlainText()
            assert (ALL_CLEAR in shown) == has, shown
        finally:
            w.close_project()
            w.close()


def test_lists_show_every_entry(project, tmp_path):
    from opentex.gui.popover import ProjectPopover

    w = _window(tmp_path, project.root)
    try:
        pop = ProjectPopover(w.workspace.project, w.settings, w.colors, False, w)
        pop.show_below(w.toolbar)
        for box in (pop.format, pop.engine, pop.bib):
            box.showPopup()
            QTest.qWait(50)
            view = box.view()
            assert view.verticalScrollBar().maximum() == 0
            assert view.viewport().height() >= sum(view.sizeHintForRow(i) for i in range(box.count()))
            box.hidePopup()
        pop.close()
    finally:
        w.close_project()
        w.close()


@pytest.mark.parametrize("out", [False, True])
@pytest.mark.parametrize("left", [False, True])
@pytest.mark.parametrize("dense", [1, 2])
def test_a_sliding_column_is_seen_once(dense, left, out):
    """Pictures with a column of one colour: however far it has come, there is as much of it as has come."""
    from PySide6.QtCore import QRect

    from opentex.gui.motion import _Drawer

    app = QApplication.instance() or QApplication([])
    w = QWidget()
    w.resize(300, 20)
    w.show()
    bare, full = QPixmap(300 * dense, 20 * dense), QPixmap()
    bare.fill(QColor("#0000ff"))
    image = QImage(300 * dense, 20 * dense, QImage.Format_RGB32)
    image.fill(QColor("#0000ff"))
    for x in range(100 * dense):
        for y in range(20 * dense):
            image.setPixelColor(x if left else 200 * dense + x, y, QColor("#ff0000"))
    full.convertFromImage(image)
    for pic in (bare, full):
        pic.setDevicePixelRatio(dense)  # as on a Retina screen
    before, after = (full, bare) if out else (bare, full)
    veil = _Drawer(w, QRect(0, 0, 300, 20), before, after, 0, None, wide=100, left=left, out=out)
    veil.run.stop()
    for t in (0.0, 0.2, 0.5, 0.8, 0.95, 1.0):
        veil.t = t
        shot = veil.grab().toImage()
        k = shot.width() / 300
        for y in (5, 15):
            red = [x for x in range(300) if shot.pixelColor(int((x + 0.5) * k), int(y * k)).red() > 20]
            assert len(red) == round(100 * (1 - t if out else t)), (t, y, len(red))
            assert not red or (red[0] == 0 if left else red[-1] == 299)
    app.processEvents()
    w.close()
