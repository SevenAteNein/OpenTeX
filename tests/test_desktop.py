import sys

import pytest

from opentex.core import desktop

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="Linux/BSD launchers")


def test_installs_launcher_and_icon_once(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "system"))
    monkeypatch.delenv("OPENTEX_NO_DESKTOP_ENTRY", raising=False)
    monkeypatch.setattr(desktop.sys, "platform", "linux")
    f = desktop.ensure_desktop_entry()
    assert f == tmp_path / "data" / "applications" / "opentex.desktop"
    text = f.read_text()
    assert "Name=OpenTeX" in text and "Icon=opentex" in text and "Exec=" in text and "%f" in text
    assert (tmp_path / "data" / "icons" / "hicolor" / "scalable" / "apps" / "opentex.svg").read_bytes().startswith(b"<?xml")
    # an existing launcher (e.g. from a package) is left alone
    f.write_text("[Desktop Entry]\nName=Custom\n")
    assert desktop.ensure_desktop_entry() == f and "Custom" in f.read_text()


def test_system_launcher_wins(tmp_path, monkeypatch):
    sysapps = tmp_path / "system" / "applications"
    sysapps.mkdir(parents=True)
    (sysapps / "opentex.desktop").write_text("[Desktop Entry]\n")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "system"))
    monkeypatch.setattr(desktop.sys, "platform", "linux")
    assert desktop.ensure_desktop_entry() == sysapps / "opentex.desktop"
    assert not (tmp_path / "data" / "applications").exists()


def test_skipped_on_macos(monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    assert desktop.ensure_desktop_entry() is None
