"""Folders that OpenTeX may not read, or not change."""

import os
import sys

import pytest

pytest.importorskip("PySide6")

from opentex.core import access  # noqa: E402

guarded = pytest.mark.skipif(sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0), reason="no permissions to take away")


@pytest.fixture
def folder(tmp_path):
    at = tmp_path / "Drive" / "Paper"
    (at / "parts").mkdir(parents=True)
    (at / "main.tex").write_text("\\documentclass{article}\\begin{document}Hi\\end{document}")
    (at / "parts" / "one.tex").write_text("One")
    yield at
    os.chmod(at, 0o755)
    os.chmod(at / "parts", 0o755)


@pytest.fixture
def window(tmp_path):
    from PySide6.QtWidgets import QApplication

    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    w = MainWindow(Settings(projects_dir=str(tmp_path / "Projects"), auto_compile=False), app)
    w.offer_tex = lambda *_: None
    yield w
    w.close_project()
    w.close()


def _answer(monkeypatch, *words):
    """Presses the buttons with these words, one box after the other. Returns what the boxes said."""
    from PySide6.QtWidgets import QMessageBox

    said, words = [], list(words)

    def run(box):
        said.append(box.text())
        word = words.pop(0)
        press = next(b for b in box.buttons() if word in b.text().replace("&", ""))
        monkeypatch.setattr(box, "clickedButton", lambda: press, raising=False)

    monkeypatch.setattr(QMessageBox, "exec", run)
    return said


@guarded
def test_what_is_in_the_way(folder):
    assert access.trouble(folder) is None and sorted(os.listdir(folder)) == ["main.tex", "parts"]
    os.chmod(folder, 0o555)
    assert access.trouble(folder)[0] == "fixed"
    os.chmod(folder, 0o000)
    assert access.trouble(folder)[0] == "closed"


@guarded
def test_a_read_only_folder_is_opened_as_a_copy(folder, window, tmp_path, monkeypatch):
    os.chmod(folder / "parts", 0o555)
    os.chmod(folder, 0o555)
    said = _answer(monkeypatch, "Copy to My Projects")
    window.open_project(str(folder))
    root = window.workspace.project.root
    assert "cannot save" in said[0] and root == (tmp_path / "Projects" / "Paper").resolve()
    assert (root / "parts" / "one.tex").read_text() == "One" and access.trouble(root / "parts") is None
    assert sorted(os.listdir(folder)) == ["main.tex", "parts"]


@guarded
def test_a_closed_folder_is_said_and_tried_again(folder, window, tmp_path, monkeypatch):
    from opentex.core.project import create_project

    window.open_project(str(create_project(tmp_path, "Before", "blank").root))
    os.chmod(folder, 0o000)
    said = _answer(monkeypatch, "Cancel")
    window.open_project(str(folder))
    assert "may not look into" in said[0] and window.workspace.project.name == "Before"  # still open
    from PySide6.QtWidgets import QMessageBox

    _answer(monkeypatch, "Try Again")
    press = QMessageBox.exec

    def allow(box):
        os.chmod(folder, 0o755)
        press(box)

    monkeypatch.setattr(QMessageBox, "exec", allow)
    window.open_project(str(folder))
    assert window.workspace.project.root == folder.resolve()


def test_macos_is_told_what_for(tmp_path):
    import plistlib

    from opentex.core.macapp import write_bundle

    if sys.platform == "win32":
        pytest.skip("no os.uname")
    app = write_bundle(tmp_path / "OpenTeX.app", ["/bin/echo"])
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    assert "projects" in info["NSRemovableVolumesUsageDescription"]
