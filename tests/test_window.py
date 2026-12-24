"""The window's own pieces: its language, tooltips, the popover's boxes and the size of the source."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, QLocale, QPoint, QRect, QSize  # noqa: E402
from PySide6.QtGui import QHelpEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialogButtonBox  # noqa: E402

from opentex.core import i18n  # noqa: E402


@pytest.fixture
def window(tmp_path):
    from opentex.core.project import create_project
    from opentex.core.settings import Settings
    from opentex.gui import language
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    before = QLocale()
    s = Settings(projects_dir=str(tmp_path), auto_compile=False, language="en")
    w = MainWindow(s, app)
    w.show()
    w.open_project(str(create_project(tmp_path, "Demo", "article").root))
    made = [w]
    yield made
    made[-1].close()
    language.apply("en")
    QLocale.setDefault(before)
    app.opentex_window = None


def test_another_language(own_german, window):
    w = window[0]
    ed = w.workspace.current_editor()
    ed.go_to_line(5)
    ed.insertPlainText("% kept\n")
    row = ed.textCursor().blockNumber()
    w.settings.language = "de"
    assert w.can_reopen()
    new = w.reopen()
    window.append(new)
    assert not w.isVisible() and new.isVisible()
    assert new.a_settings.text().startswith("Einstellungen") and new.workspace.status_text.text() == "Bereit"
    assert new.menuBar().actions()[0].text() == "&Datei"
    ed = new.workspace.current_editor()
    QTest.qWait(50)
    assert "% kept" in ed.toPlainText() and ed.textCursor().blockNumber() == row
    # Qt's own buttons, and numbers
    box = QDialogButtonBox(QDialogButtonBox.Cancel)
    assert box.button(QDialogButtonBox.Cancel).text().replace("&", "") == "Abbrechen"
    assert QLocale().toString(1234) == "1.234"
    assert QCoreApplication.translate("Somewhere", "Hide %1") == "Hide %1"  # what nobody translates stays
    from opentex.gui.dialogs import SettingsDialog
    from opentex.gui.help import TOPICS, page

    dlg = SettingsDialog(new.settings, new.registry.plugins, new)
    assert dlg.language.currentText() == "Deutsch" and dlg.language.count() == 3
    assert "Donald Knuth" in page("What is TeX and LaTeX?") and all("{iroh}" not in page(t) for t in TOPICS)
    new.settings.language = "en"
    window.append(new.reopen())
    assert window[-1].a_settings.text().startswith("Settings") and i18n.language() == "en"


def test_shortcuts_are_unique(window):
    keys = [k.toString() for a in window[0].actions() for k in a.shortcuts()]
    assert len(keys) == len(set(keys)), sorted(k for k in keys if keys.count(k) > 1)


def test_source_zoom(window):
    w = window[0]
    ed = w.workspace.current_editor()
    size = w.settings.editor_font_size
    w.a_src_in.trigger() if hasattr(w, "a_src_in") else w._zoom_source(1)
    assert w.settings.editor_font_size == size + 1 and ed.font().pointSize() == size + 1
    for _ in range(40):
        w._zoom_source(-1)
    assert w.settings.editor_font_size == 8


@pytest.mark.parametrize("words", ["", "A much longer name than any of them:"])
def test_popover_boxes_are_aligned(window, words, monkeypatch):
    from opentex.gui.popover import ProjectPopover

    if words:
        monkeypatch.setitem(i18n._texts, "Citation engine:", words)
    w = window[0]
    pop = ProjectPopover(w.workspace.project, w.settings, w.colors, False, w)
    pop.show()
    QTest.qWait(20)
    boxes = [(b.mapTo(pop, QPoint(0, 0)).x(), b.width()) for b in (pop.format, pop.engine, pop.bib)]
    pop.close()
    assert len(set(boxes)) == 1 and abs(boxes[0][0] - pop.width() / 2) <= 2


def test_where_a_bubble_goes():
    from opentex.gui.bubble import ABOVE, BELOW, LEFT, RIGHT, place

    area, box = QRect(0, 0, 1000, 700), QSize(200, 30)
    for target, side in (
        (QRect(480, 100, 40, 40), BELOW),
        (QRect(480, 655, 40, 40), ABOVE),
        (QRect(955, 300, 40, 40), LEFT),
        (QRect(5, 300, 40, 40), RIGHT),
    ):
        where, spot, tip = place(target, box, 7, area)
        assert where == side and area.contains(spot) and not spot.intersects(target)
        middle = target.center().x() - spot.left() if side in (BELOW, ABOVE) else target.center().y() - spot.top()
        assert tip == middle
        assert abs(tip - (spot.width() if side in (BELOW, ABOVE) else spot.height()) / 2) <= 1


def test_tooltips_point_at_their_button(window):
    from opentex.gui.bubble import Tips

    w = window[0]
    tips = w.app.findChild(Tips)
    b = w.toolbar.widgetForAction(w.a_sync)
    w.app.sendEvent(b, QHelpEvent(QEvent.ToolTip, b.rect().center(), b.mapToGlobal(b.rect().center())))
    assert tips.shown and tips.shown.text.text()
    tips.hide()
    assert not tips.shown


def _until(what, ms=3000):
    for _ in range(ms // 10):
        if what():
            return True
        QTest.qWait(10)
    return False


def test_offer_of_an_update(window, monkeypatch):
    from opentex.core import updates as u
    from opentex.gui.dialogs import SettingsDialog

    w = window[0]
    w.close_project()
    up, notice = w.updates, w.dashboard.updates
    up._way = u.Way(u.PIPX, [["x"]])
    assert notice.isHidden()
    monkeypatch.setattr(u, "newest", lambda _way: "99.1.2")
    monkeypatch.setattr(u, "install", lambda _way, _v, say, _stop: say("Installing") or ["new"])
    up.check()
    assert _until(lambda: up.state == "available") and not notice.isHidden()
    assert notice.title.text() == "A new update is available: ver.99.1.2"
    assert "Settings &gt; General" in notice.text.text()
    # bottom right
    QTest.qWait(50)
    corner = notice.mapTo(w.dashboard, notice.rect().bottomRight())
    assert w.dashboard.width() - corner.x() < 40 and w.dashboard.height() - corner.y() < 40
    dlg = SettingsDialog(w.settings, [], w)
    assert dlg.check_updates.isChecked() and not dlg.update_on_close.isChecked() and dlg.update_on_close.isEnabled()
    assert "Update now" in dlg.update_state.text()
    dlg.update_on_close.box.click()
    dlg.apply()
    assert w.settings.update_on_close
    notice._follow("now")
    assert _until(lambda: up.state == "ready")
    assert "restart" in notice.text.text().lower() and "restart" in dlg.update_state.text().lower()


def test_update_after_closing(window, monkeypatch):
    from opentex.core import updates as u

    w = window[0]
    up = w.updates
    up._way = u.Way(u.PIPX, [["x"]])
    done = []
    monkeypatch.setattr(u, "newest", lambda _way: "99.1.2")
    monkeypatch.setattr(u, "install", lambda _way, v, _say, _stop: done.append(v) or ["new"])
    monkeypatch.setattr(u, "finish_on_windows", lambda *_a: done.append("windows"))
    assert not up.after_closing() and not done  # not wanted
    w.settings.update_on_close = True
    assert not up.after_closing() and done[0] in ("99.1.2", "windows")
    # A configuration that needs a password is left alone.
    done.clear()
    up.state, up._way = "idle", u.Way(u.NIXOS)
    assert not up.after_closing() and not done
