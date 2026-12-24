import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from opentex.core.settings import Settings
from opentex.gui import foldericon


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def seen(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(foldericon.QGuiApplication, "platformName", lambda: "cocoa")
    for name in ("_finder", "_explorer", "_linux"):
        monkeypatch.setattr(foldericon, name, seen.append)
    return seen


def test_only_its_own_folder_and_only_once(seen, tmp_path):
    folder = tmp_path / foldericon.default_projects_dir().name
    s = Settings(projects_dir=str(folder))
    foldericon.dress(s)
    assert not seen  # there is none yet
    folder.mkdir()
    foldericon.dress(s)
    foldericon.dress(Settings.load())
    assert seen == [folder] and Settings.load().dressed == str(folder)
    foldericon.dress(Settings(projects_dir=str(tmp_path)))  # somebody's own folder
    assert seen == [folder]


def test_the_picture(app):
    img = foldericon.picture(256)
    assert img.pixelColor(2, 2).alpha() == 0
    left, right = img.pixelColor(20, 150), img.pixelColor(240, 90)
    assert left.alpha() == right.alpha() == 255 and left.green() > right.green()  # from light blue to violet


@pytest.mark.skipif(sys.platform == "win32", reason="Dolphin's note")
def test_linux_leaves_an_icon_alone(monkeypatch, tmp_path, app):
    monkeypatch.setattr(foldericon.shutil, "which", lambda _name: None)
    foldericon._linux(tmp_path)
    note = tmp_path / ".directory"
    picture = Path(note.read_text().split("Icon=")[1].strip())
    assert picture.is_file()
    note.write_text("mine")
    foldericon._linux(tmp_path)
    assert note.read_text() == "mine"
