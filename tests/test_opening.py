import os
import sys
from pathlib import Path

import pytest

from opentex.core import opening
from opentex.core.project import Project, create_project

PAPER = "\\documentclass{article}\n\\usepackage{fontspec}\n\\begin{document}x\\end{document}\n"


def test_a_file_of_a_project_opens_that_project(tmp_path):
    p = create_project(tmp_path, "Book", "thesis")
    part = p.root / "chapters" / "extra.tex"
    part.parent.mkdir(exist_ok=True)
    part.write_text(PAPER)
    main = p.meta.main
    assert opening.settle(part) == (p.root, "chapters/extra.tex")
    assert Project(p.root).meta.main == main  # it stays the main file


def test_the_file_opened_leads_a_new_project(tmp_path):
    d = tmp_path / "papers"
    d.mkdir()
    (d / "main.tex").write_text("\\documentclass{book}")
    (d / "letter.tex").write_text(PAPER)
    root, name = opening.settle(d / "letter.tex")
    meta = Project(root).meta
    assert (name, meta.main, meta.engine) == ("letter.tex", "letter.tex", "xelatex")


def test_a_part_does_not_lead(tmp_path):
    d = tmp_path / "papers"
    d.mkdir()
    (d / "paper.tex").write_text(PAPER)
    (d / "intro.tex").write_text("Hello")
    root, name = opening.settle(d / "intro.tex")
    assert name == "intro.tex" and Project(root).meta.main == "paper.tex"


def test_crowded_places_and_copies(tmp_path):
    downloads = tmp_path / "home" / "Downloads"
    downloads.mkdir(parents=True)
    f = downloads / "paper.tex"
    f.write_text(PAPER)
    assert opening.is_crowded(downloads, [downloads]) and opening.is_crowded(tmp_path, [downloads])
    assert not opening.is_crowded(downloads / "thesis", [downloads])
    root, name = opening.copy_into_project(f, tmp_path / "Projects")
    assert root == (tmp_path / "Projects" / "paper").resolve() and name == Project(root).meta.main == "paper.tex"
    assert [x.name for x in downloads.iterdir()] == ["paper.tex"]  # nothing of ours beside the original


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
def test_explorer_offers_opentex():
    import winreg

    from opentex.core.winassoc import PROGID, register

    base = rf"Software\OpenTeX-test-{os.getpid()}"
    register(r"C:\Apps\OpenTeX\OpenTeX.exe", base)
    register(r"C:\Apps\OpenTeX\OpenTeX.exe", base)
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{base}\{PROGID}\shell\open\command") as k:
        assert winreg.QueryValueEx(k, "")[0] == r'"C:\Apps\OpenTeX\OpenTeX.exe" "%1"'
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{base}\.tex\OpenWithProgids") as k:
        assert winreg.QueryValueEx(k, PROGID)
    for key in (
        rf"{PROGID}\shell\open\command",
        rf"{PROGID}\shell\open",
        rf"{PROGID}\shell",
        rf"{PROGID}\DefaultIcon",
        PROGID,
        r".tex\OpenWithProgids",
        ".tex",
        "",
    ):
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{base}\{key}".rstrip("\\"))


def test_the_window_opens_files(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QStandardPaths
    from PySide6.QtWidgets import QApplication, QMessageBox

    from opentex.core.settings import Settings
    from opentex.gui import app as gui

    monkeypatch.setenv("OPENTEX_NO_DESKTOP_ENTRY", "1")
    app = QApplication.instance() or gui.Application([])
    w = gui.MainWindow(Settings(projects_dir=str(tmp_path / "Projects"), auto_compile=False, language="en"), app)
    d = tmp_path / "papers"
    d.mkdir()
    (d / "letter.tex").write_text(PAPER)
    w.open_path(str(d / "letter.tex"))
    first = w.workspace
    assert first.project.root == d.resolve() and first.project.meta.main == "letter.tex"
    (d / "part.tex").write_text("Part")
    w.open_path(str(d / "part.tex"))
    assert w.workspace is first and first.current_editor().toPlainText() == "Part"  # the same project stays open

    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "loose.tex").write_text(PAPER)
    monkeypatch.setattr(QStandardPaths, "writableLocation", staticmethod(lambda _place: str(downloads)))
    for answer, root in ((QMessageBox.RejectRole, d), (QMessageBox.AcceptRole, tmp_path / "Projects" / "loose")):
        choose = lambda box, answer=answer: next(b for b in box.buttons() if box.buttonRole(b) == answer)  # noqa: E731
        monkeypatch.setattr(QMessageBox, "exec", lambda box: None)
        monkeypatch.setattr(QMessageBox, "clickedButton", choose)
        w.open_path(str(downloads / "loose.tex"))
        assert w.workspace.project.root == Path(root).resolve()
    w.close_project()
    w.close()


def test_macos_says_which_file(tmp_path):
    pytest.importorskip("PySide6")
    from types import SimpleNamespace

    from opentex.gui.app import Application

    opened = []
    fake = SimpleNamespace(_waiting=[], _open=opened.append)
    from PySide6.QtCore import QEvent

    ev = SimpleNamespace(type=lambda: QEvent.FileOpen, file=lambda: "/a/paper.tex")
    assert Application.event(fake, ev) and not opened  # no window yet
    Application.ready(fake)
    assert opened == ["/a/paper.tex"]
    Application.event(fake, ev)
    assert opened == ["/a/paper.tex"] * 2


def test_what_the_program_was_started_with_is_no_document(monkeypatch):
    """macOS passes on the script that Python runs, as if somebody had opened it."""
    pytest.importorskip("PySide6")
    import sys

    from opentex.gui.app import _is_our_start

    monkeypatch.setattr(sys, "orig_argv", ["python3", "/nix/store/x/bin/.opentex-wrapped", "/a/paper.tex"], raising=False)
    monkeypatch.setattr(sys, "argv", ["opentex", "/a/paper.tex"])
    assert _is_our_start("/nix/store/x/bin/.opentex-wrapped")
    assert not _is_our_start("/a/paper.tex") and not _is_our_start("/a/other.tex")
