"""TeXmacs without an icon in the Dock: a bundle of links whose Info.plist says so."""

import plistlib
import sys

import pytest

from opentex.core.background import without_dock_icon

mac = pytest.mark.skipif(sys.platform != "darwin", reason="macOS")


def _app(root, version="1", **info):
    c = root / "TeXmacs.app" / "Contents"
    for d in ("MacOS", "Resources", "Frameworks"):
        (c / d).mkdir(parents=True, exist_ok=True)
    (c / "Resources" / "x").write_text(version)
    (c / "MacOS" / "TeXmacs").write_text("#!/bin/sh\n")
    (c / "Info.plist").write_bytes(plistlib.dumps({"CFBundleExecutable": "TeXmacs", "CFBundleVersion": version, **info}))
    return c


@mac
def test_bundle_of_links(tmp_path):
    c, place = _app(tmp_path / "a"), tmp_path / "cache" / "TeXmacs.app"
    before = (c / "Info.plist").read_bytes()
    exe = without_dock_icon(str(c / "MacOS" / "TeXmacs"), place)
    assert exe == str(place / "Contents" / "MacOS" / "TeXmacs")
    assert plistlib.loads((place / "Contents" / "Info.plist").read_bytes())["LSUIElement"] is True
    assert (place / "Contents" / "Resources" / "x").read_text() == "1"
    assert (c / "Info.plist").read_bytes() == before
    made = (place / "Contents").stat().st_ino
    assert without_dock_icon(str(c / "MacOS" / "TeXmacs"), place) == exe
    assert (place / "Contents").stat().st_ino == made  # kept
    _app(tmp_path / "a", version="2")  # updated
    without_dock_icon(str(c / "MacOS" / "TeXmacs"), place)
    assert plistlib.loads((place / "Contents" / "Info.plist").read_bytes())["CFBundleVersion"] == "2"
    assert (c / "Resources" / "x").read_text() == "2"  # replacing the links leaves what they lead to
    assert [p.name for p in place.parent.iterdir()] == ["TeXmacs.app"]


@mac
def test_nothing_to_do(tmp_path):
    c, place = _app(tmp_path, LSUIElement=True), tmp_path / "cache" / "TeXmacs.app"
    assert without_dock_icon(str(c / "MacOS" / "TeXmacs"), place) == str(c / "MacOS" / "TeXmacs")
    script = tmp_path / "texmacs"
    script.write_text("#!/bin/sh\n")
    assert without_dock_icon(str(script), place) == str(script)
    assert not place.exists()


@pytest.mark.skipif(sys.platform == "darwin", reason="other systems")
def test_elsewhere_as_it_is():
    assert without_dock_icon("/usr/bin/texmacs") == "/usr/bin/texmacs"
