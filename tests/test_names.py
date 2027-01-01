"""What a document is called, and that OpenTeX goes on with files that somebody renames or moves."""

import os

import pytest

from opentex.core.follow import Followed
from opentex.core.naming import title_in
from opentex.core.project import Project, create_project


@pytest.mark.parametrize(
    "text,fmt,name",
    [
        ("\\title{A \\emph{Fine} Day\\thanks{To \\textbf{all}}}", "latex", "A Fine Day"),
        ("% \\title{No}\n\\title[Short]{On the\\\\ Shape of $x$ --- 5\\%}", "latex", "On the Shape of x — 5%"),
        ("\\hypersetup{pdftitle={For the PDF}}\\title{On the page}", "latex", "For the PDF"),
        ("\\title{Untitled}", "latex", ""),
        ("no title", "latex", ""),
        ('#set document(title: "A \\"b\\" c", author: "x")', "typst", "A b c"),
        ("\\setupdocument[title={In ConTeXt}, author=me]", "context", "In ConTeXt"),
        ("\\title{a/b: c?}", "latex", "a b c"),
    ],
)
def test_what_a_source_calls_itself(text, fmt, name):
    assert title_in(text, fmt).replace("\\", "") == name


def test_the_name_follows_the_title_until_somebody_gives_one(tmp_path):
    p = create_project(tmp_path, "Article", "article", named=False)
    main = p.read_text("main.tex")
    assert p.meta.first_title and not p.name_from(main)  # the template's own title is nobody's choice
    assert p.name_from("\\title{My Thesis}") and p.name == "My Thesis"
    p.save_meta()
    p = Project(p.root)
    assert p.name_from("\\title{My Better Thesis}")
    p.rename("Mine")
    assert not p.name_from("\\title{Another}") and Project(p.root).name == "Mine"
    assert not create_project(tmp_path, "Chosen").name_from("\\title{Another}")


@pytest.mark.skipif(os.name == "nt", reason="Windows looks beside the old place only")
def test_a_file_is_found_wherever_it_goes(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b" / "c").mkdir(parents=True)
    f = tmp_path / "a" / "x.tex"
    f.write_text("1")
    kept = Followed(f)
    f.rename(tmp_path / "b" / "c" / "y.tex")
    assert kept.where() == tmp_path / "b" / "c" / "y.tex"
    kept.path = tmp_path / "b" / "c" / "y.tex"
    (tmp_path / "b").rename(tmp_path / "d")
    assert kept.where() == tmp_path / "d" / "c" / "y.tex"
    (tmp_path / "d" / "c" / "y.tex").unlink()
    assert kept.where() is None


pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox  # noqa: E402

from opentex.core.settings import Settings  # noqa: E402
from opentex.gui import app as gui  # noqa: E402


@pytest.fixture
def window(tmp_path):
    a = QApplication.instance() or QApplication([])
    projects = tmp_path / "projects"
    p = create_project(projects, "Paper", "article", named=False)
    w = gui.MainWindow(Settings(projects_dir=str(projects), auto_compile=False, auto_save_ms=0), a)
    w.offer_tex = lambda *_: None
    w.resize(1200, 820)
    w.show()
    w.open_project(str(p.root))
    yield w
    if w.workspace:
        w.workspace.project.meta.named = ""
        for ed in w.workspace.editors.values():
            ed.document().setModified(False)
    w.close()


def test_a_double_click_on_the_title_changes_it(window):
    label, field = window.title_label, window.title_text.field
    QTest.mouseDClick(label, Qt.LeftButton, Qt.NoModifier, QPoint(label.width() // 2, label.height() // 2))
    assert field.isVisible() and field.text() == "Paper"
    field.setText("A Better Name")
    QTest.keyClick(field, Qt.Key_Return)
    assert window.title_label.text() == "A Better Name" and not field.isVisible()
    assert Project(window.workspace.project.root).name == "A Better Name" and window.workspace.project.meta.named == ""
    window.title_text.begin()
    field.setText("No")
    QTest.keyClick(field, Qt.Key_Escape)
    assert window.title_label.text() == "A Better Name"


def _answer(window, text, accept=True):
    def do():
        box = window.findChild(QInputDialog)
        box.setTextValue(text or box.textValue())
        box.accept() if accept else box.reject()

    QTimer.singleShot(150, do)


def test_the_first_save_asks_for_a_name_once(window):
    window.save()  # nothing has been written yet: no question
    ed = window.workspace.open_file("main.tex")
    text = ed.text()
    a = text.index("\\title{")
    ed.replace_range(a, text.index("\n", a), "\\title{The Harbour}")
    seen = []
    _answer(window, "")
    QTimer.singleShot(120, lambda: seen.append(window.findChild(QInputDialog).textValue()))
    window.save()
    assert seen == ["The Harbour"] and window.workspace.project.name == "The Harbour" and window.workspace.project.meta.named == ""
    ed.insertPlainText("x")
    window.save()  # and not again


def test_closing_asks_too_and_no_is_an_answer(window):
    window.workspace.open_file("main.tex").insertPlainText("% x\n")
    _answer(window, "", accept=False)
    root = window.workspace.project.root
    window.close_project()
    assert Project(root).meta.named == "folder"
    assert (root / "main.tex").read_text(encoding="utf-8").startswith("% x")


def test_a_renamed_file_stays_open(window):
    ws = window.workspace
    ws.project.meta.named = ""
    root, ed = ws.project.root, ws.open_file("main.tex")
    ed.insertPlainText("% mine\n")
    (root / "main.tex").rename(root / "paper.tex")
    for _ in range(40):
        QTest.qWait(50)
        if "paper.tex" in ws.editors:
            break
    assert ws.editors["paper.tex"] is ed and ws.project.meta.main == "paper.tex" and ws.tabs.tabText(ws.tabs.indexOf(ed)) == "paper.tex"
    ws.save_all()
    assert (root / "paper.tex").read_text(encoding="utf-8").startswith("% mine") and not (root / "main.tex").exists()


def test_a_deleted_file_is_no_trouble(window):
    ws = window.workspace
    ws.project.meta.named = ""
    ed = ws.open_file("formatting.tex")
    (ws.project.root / "formatting.tex").unlink()
    ws.follow()
    assert ws.editors["formatting.tex"] is ed
    ed.insertPlainText("% again\n")
    ws.save_all()
    assert (ws.project.root / "formatting.tex").read_text(encoding="utf-8").startswith("% again")


def test_a_moved_project_goes_on_in_its_new_place(window, tmp_path):
    ws = window.workspace
    ws.project.meta.named = ""
    ws.open_file("main.tex").insertPlainText("% mine\n")
    old = ws.project.root
    (tmp_path / "elsewhere").mkdir()
    new = tmp_path / "elsewhere" / "Moved"
    old.rename(new)
    ws.save_all()
    QTest.qWait(50)
    assert window.workspace.project.root == new and not old.exists()
    assert (new / "main.tex").read_text(encoding="utf-8").startswith("% mine") and "main.tex" in window.workspace.editors


def test_a_file_that_left_the_project(window, tmp_path, monkeypatch):
    ws = window.workspace
    ws.project.meta.named = ""
    ed = ws.open_file("formatting.tex")
    to = tmp_path / "other.tex"
    (ws.project.root / "formatting.tex").rename(to)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: self.buttons()[[b.text() for b in self.buttons()].index("Keep a Copy Here")])
    ws.follow()
    assert ws.editors["formatting.tex"] is ed and (ws.project.root / "formatting.tex").exists() and to.exists()


def test_a_project_that_is_gone_does_not_take_the_app_along(window, tmp_path):
    import shutil

    ws = window.workspace
    ws.project.meta.named = ""
    ws.open_file("main.tex").insertPlainText("% mine\n")
    shutil.rmtree(ws.project.root)
    ws.save_all()
    window._external_change()
    assert ws._lost and ws.editors["main.tex"].text().startswith("% mine") and not ws.project.root.exists()
    window.close_project()
