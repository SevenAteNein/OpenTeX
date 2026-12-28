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
    from opentex.gui.filetree import CAPSULE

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


def test_copies_have_names_of_their_own(tmp_path):
    from opentex.core.project import copy_of

    for name in ("main.tex", "Makefile", ".latexmkrc"):
        (tmp_path / name).write_text("")
    assert copy_of(tmp_path / "main.tex").name == "main-copy.tex"
    (tmp_path / "main-copy.tex").write_text("")
    assert copy_of(tmp_path / "main.tex").name == copy_of(tmp_path / "main-copy.tex").name == "main-copy-2.tex"
    assert copy_of(tmp_path / "Makefile").name == "Makefile-copy"
    assert copy_of(tmp_path / ".latexmkrc").name == ".latexmkrc-copy"
    (tmp_path / "v1.2").mkdir()
    assert copy_of(tmp_path / "v1.2").name == "v1.2-copy"


def test_the_menu_of_a_file(tmp_path, monkeypatch):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from opentex.core.project import create_project
    from opentex.core.settings import Settings
    from opentex.gui import native
    from opentex.gui.app import MainWindow
    from opentex.gui.popover import SideMenu

    app = QApplication.instance() or QApplication([])
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, language="en", tex_declined=True), app)
    w.resize(1300, 800)
    w.show()
    root = create_project(tmp_path, "Demo", "article").root
    w.open_project(str(root))
    QTest.qWait(600)
    ws, seen = w.workspace, []
    monkeypatch.setattr(native, "reveal", seen.append)

    QTest.mouseClick(ws.fork, Qt.LeftButton, Qt.NoModifier, QPoint(20, 16))
    QTest.mouseClick(ws.fork, Qt.LeftButton, Qt.NoModifier, QPoint(120, 16))  # beside the folder
    assert seen == [ws.project.root]

    def row() -> QPoint:
        top = ws.tree.rootIndex()
        rows = (ws.proxy.index(r, 0, top) for r in range(ws.proxy.rowCount(top)))
        return ws.tree.visualRect(next(i for i in rows if ws._tree_path(i).name == "main.tex")).center()

    def menu() -> SideMenu:
        ws._tree_menu(row())
        return next(m for m in app.topLevelWidgets() if isinstance(m, SideMenu) and m.isVisible())

    def choose(m: SideMenu, text: str) -> None:
        action = next(a for a in m.actions() if a.text() == text)
        action.trigger()
        m.close()
        QTest.qWait(50)

    m = menu()
    assert m.x() >= ws.files_page.mapToGlobal(QPoint(ws.files_page.width() - 10, 0)).x()  # beside the column
    assert abs(m.y() + m._tip - ws.tree.viewport().mapToGlobal(row()).y()) <= 1  # and at its file
    choose(m, "Show in file manager")
    assert seen[1:] == [ws.project.root / "main.tex"]

    ed = ws.open_file("main.tex")
    ed.appendPlainText("% not saved yet")
    choose(menu(), "Duplicate")
    copy = ws.project.root / "main-copy.tex"
    assert copy.read_text(encoding="utf-8").rstrip().endswith("% not saved yet")
    assert "main-copy.tex" in ws.prov.texts and ws.project.meta.main == "main.tex"

    asked = []
    monkeypatch.setattr(ws, "trash", asked.append)
    choose(menu(), "Delete…")
    assert asked == [ws.project.root / "main.tex"]
    w.close_project()
    w.close()


def test_folders_open_with_an_arrow(project, tmp_path, monkeypatch):
    from opentex.gui import motion
    from opentex.gui.filetree import ROOM

    (project.root / "parts").mkdir()
    (project.root / "parts" / "one.tex").write_text("One.", encoding="utf-8")
    (project.root / "zzz.txt").write_text("last", encoding="utf-8")
    w = _window(tmp_path, project.root)
    tree = w.workspace.tree
    try:
        def until(f):
            for _ in range(150):
                if f():
                    return True
                QTest.qWait(20)
            return False

        def row(name):
            top = tree.rootIndex()
            m = tree.model()
            return next((i for i in (m.index(r, 0, top) for r in range(m.rowCount(top))) if i.data() == name), None)

        assert until(lambda: row("parts") is not None and row("zzz.txt") is not None)
        monkeypatch.setattr(motion, "on", lambda: True)
        plain = tree.rowHeight(row("parts"))
        assert tree.how_open(row("parts")) == 0 and tree.room(row("parts")) == (0, 0)
        tree.expand(row("parts"))
        assert tree.how_open(row("parts")) < 1  # on its way
        assert until(lambda: tree.how_open(row("parts")) == 1 and tree.rowHeight(row("parts")) == plain + ROOM)
        after = row("parts").sibling(row("parts").row() + 1, 0)
        assert tree.room(after) == (ROOM, 0) and tree.line_of(after).height() == plain
        tree.viewport().grab()
        monkeypatch.setattr(motion, "on", lambda: False)
        tree.collapse(row("parts"))
        assert tree.how_open(row("parts")) == 0
        assert until(lambda: tree.rowHeight(row("parts")) == plain)
    finally:
        w.close_project()
        w.close()
