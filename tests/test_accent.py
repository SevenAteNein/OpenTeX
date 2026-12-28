"""The accent's colour: the bins to choose it from, what it does to the theme, and OpenTeX's icon in its colours."""

import json
import os
from pathlib import Path

import pytest

from opentex.core import oklch
from opentex.core.palettes import contrast

CASES = json.loads((Path(__file__).parent / "oklch.json").read_text(encoding="utf-8"))


def test_colours_as_the_eye_sees_them():
    assert [round(x, 3) for x in oklch.from_hex("#ffffff")[:2]] == [1, 0] and oklch.to_hex(1, 0, 0) == "#ffffff"
    lum, chroma, hue = oklch.from_hex("#ff0000")  # as in the CSS Color specification
    assert (round(lum, 3), round(chroma, 3), round(hue, 1)) == (0.628, 0.258, 29.2)
    for colour in ("#8b7cf6", "#123456", "#fedcba", "#00ff00", "#000000"):
        assert oklch.to_hex(*oklch.from_hex(colour)) == colour
    assert not oklch.shown(0.9, 0.28, 270) and oklch.to_hex(0.9, 0.28, 270) == oklch.to_hex(0.9, 0.4, 270)


@pytest.mark.parametrize("accent", CASES)
def test_the_same_as_on_tablets(accent):
    want = CASES[accent]
    assert list(oklch.nearest(accent)) == want["bin"] and list(oklch.gradient(accent)) == want["gradient"]


def test_the_gradient_goes_with_the_accent():
    assert oklch.gradient() == oklch.gradient("#8B7CF6") == oklch.GRADIENT
    light, main, _deep = map(oklch.from_hex, oklch.GRADIENT)
    for hue in range(0, 360, 45):
        a, b, _ = map(oklch.from_hex, oklch.gradient(oklch.to_hex(0.65, 0.1, hue)))
        turned = ((b[2] - a[2]) - (main[2] - light[2]) + 180) % 360 - 180
        assert abs(turned) < 4 and a[0] > b[0] + 0.1
    for level in oklch.LEVELS:  # the letters on it are white
        assert contrast("#ffffff", oklch.gradient(oklch.to_hex(level, 0.12, 140))[1]) > 3


pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QWheelEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_bins(app, monkeypatch):
    from opentex.gui import motion
    from opentex.gui.accent import GRAY, TOP, AccentPopover
    from opentex.gui.theme import colors_for

    monkeypatch.setattr(motion, "on", lambda: False)
    pop, got = AccentPopover(colors_for(True), "", "#8b7cf6"), []
    pop.chosen.connect(got.append)
    b = pop.bins
    was = b.level
    pop.up.click()
    assert b.level == was + 1 and b.lum == oklch.LEVELS[b.level]

    def turn(by):
        at = QPointF(20, 20)
        b.wheelEvent(QWheelEvent(at, at, QPoint(), QPoint(0, by), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))

    turn(-60)
    assert b.level == was + 1  # half a step, as a touchpad does
    turn(-60)
    assert b.level == was
    turn(120 * 50)
    assert b.level == TOP and not pop.up.isEnabled() and pop.down.isEnabled()
    b.go(was - TOP)
    QTest.mouseClick(b, Qt.LeftButton, Qt.NoModifier, b.place(GRAY - 2, 0).center().toPoint())
    assert got == [oklch.to_hex(oklch.LEVELS[was], oklch.CHROMAS[GRAY - 2], 0)] and got[0] in pop.told.text()
    QTest.keyClick(b, Qt.Key_Right)
    assert (b.row, b.col) == (GRAY - 2, 1) and len(got) == 2
    b.go(TOP)
    assert b.colour(0, 18) is None and b.bin_at(b.place(0, 18).center()) is None  # no screen shows that
    pop.grab()
    pop.own.click()
    assert got[-1] == ""


@pytest.mark.parametrize("appearance", ["dark", "light"])
def test_the_theme_takes_it(app, appearance):
    from opentex.gui.theme import apply_theme, colors_from_roles, resolve, with_accent

    own = apply_theme(app, appearance=appearance)
    assert apply_theme(app, appearance=appearance, accent="nonsense").accent == own.accent
    for level in oklch.LEVELS:
        for hue in range(0, 360, 60):
            roles = resolve("opentex:OpenTeX", appearance)[0]
            c = colors_from_roles(with_accent(roles, oklch.to_hex(level, 0.2, hue)), appearance == "dark")
            assert contrast(c.accent, c.surface) >= 2.55 and contrast(c.on_accent, c.accent) >= 3
    apply_theme(app)


def test_the_settings_change_it(app, tmp_path):
    from opentex.core.settings import Settings
    from opentex.gui.accent import icon_svg
    from opentex.gui.app import MainWindow
    from opentex.gui.dialogs import SettingsForm

    assert icon_svg() == icon_svg("#8b7cf6") != icon_svg("#2ea043") and oklch.gradient("#2ea043")[1].encode() in icon_svg("#2ea043")
    w = MainWindow(Settings(projects_dir=str(tmp_path)), app)
    try:
        own = w.colors.accent
        form = SettingsForm(w.settings, [], w)
        assert form.accent.accent == "" and form._own_accent() == own
        form.accent._set("#2ea043")
        form.apply()
        w.reapply_theme()
        assert w.settings.accent == "#2ea043" == w.colors.accent and Settings.load().accent in ("", "#2ea043")
        form.accent._set("")
        form.apply()
        w.reapply_theme()
        assert w.colors.accent == own and w._icon_of == ""
    finally:
        w.close()


def test_the_launcher_s_icon(tmp_path, monkeypatch):
    from opentex.core import desktop

    monkeypatch.setattr(desktop.sys, "platform", "linux")
    monkeypatch.setattr(desktop, "_data_home", lambda: tmp_path / "data")
    desktop.colour_icon(b"<svg/>")
    assert not (tmp_path / "data").exists()  # somebody else provides one
    f = tmp_path / "data" / "icons" / "hicolor" / "scalable" / "apps" / f"{desktop.DESKTOP_ID}.svg"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"old")
    desktop.colour_icon(b"<svg/>")
    assert f.read_bytes() == b"<svg/>"
