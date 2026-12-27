"""OpenTeX.app in Applications for installations that are only a command."""

import os
import plistlib
import subprocess
import sys

import pytest

from opentex.core import macapp

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="macOS; the rest works on Linux, too")


@pytest.fixture
def mac(tmp_path, monkeypatch):
    system, own = tmp_path / "Applications", tmp_path / "home" / "Applications"
    system.mkdir()
    exe = tmp_path / "bin" / "opentex"
    exe.parent.mkdir()
    exe.write_text('#!/bin/sh\necho "started $@"\n')
    exe.chmod(0o755)
    monkeypatch.setattr(macapp.sys, "platform", "darwin")
    monkeypatch.setattr(macapp, "_folders", lambda: [system, own])
    monkeypatch.setenv("OPENTEX_COMMAND", str(exe))
    monkeypatch.delenv("OPENTEX_NO_DESKTOP_ENTRY", raising=False)
    return system, own, exe


def test_first_start_makes_an_app_that_starts_it(mac):
    system, _own, exe = mac
    app = macapp.ensure_app()
    assert app == system / "OpenTeX.app" and [p.name for p in system.iterdir()] == ["OpenTeX.app"]
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    assert info["CFBundleName"] == "OpenTeX" and (app / "Contents/Resources/icon.icns").read_bytes()[:4] == b"icns"
    said = subprocess.run([app / "Contents/MacOS/OpenTeX", "a b.tex"], capture_output=True, text=True).stdout
    assert said == "started a b.tex\n"
    made = app.stat().st_ino
    assert macapp.ensure_app() == app and app.stat().st_ino == made  # the same version: left alone


def test_a_newer_version_renews_it(mac, monkeypatch, tmp_path):
    app = macapp.ensure_app()
    monkeypatch.setattr(macapp, "__version__", "99.0")
    macapp.ensure_app()
    assert plistlib.loads((app / "Contents/Info.plist").read_bytes())["CFBundleShortVersionString"] == "99.0"
    newer = tmp_path / "newer"
    monkeypatch.setenv("OPENTEX_COMMAND", str(newer))
    assert macapp.ensure_app() == app and str(newer) in (app / "Contents/MacOS/OpenTeX").read_text()


@pytest.mark.parametrize("place", ["OpenTeX.app", "Nix Apps/OpenTeX.app"])
def test_an_installed_app_is_left_alone(mac, place):
    system, own, _exe = mac
    other = system / place / "Contents"
    other.mkdir(parents=True)
    (other / "Info.plist").write_bytes(plistlib.dumps({"CFBundleName": "OpenTeX"}))
    assert macapp.ensure_app() == system / place
    assert [p.name for p in other.iterdir()] == ["Info.plist"] and not own.exists()


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root may write anywhere")
def test_without_rights_it_goes_to_the_users_own(mac):
    system, own, _exe = mac
    system.chmod(0o555)
    try:
        assert macapp.ensure_app() == own / "OpenTeX.app"
    finally:
        system.chmod(0o755)


def test_ours_makes_way_for_one_installed_later(mac):
    system, _own, _exe = mac
    ours = macapp.ensure_app()
    later = system / "Nix Apps" / "OpenTeX.app"
    (later / "Contents").mkdir(parents=True)
    assert macapp.ensure_app() == later and not ours.exists() and later.exists()
