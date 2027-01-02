"""The window's own pieces: its language, tooltips, the popover's boxes, and the size of the source."""

import json
import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, QLocale, QPoint, QRect, QSize, Qt  # noqa: E402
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
    from opentex.gui.dialogs import SettingsForm
    from opentex.gui.help import TOPICS, page

    dlg = SettingsForm(new.settings, new.registry.plugins, new)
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
    clipped = []
    for lab in pop._options:
        high = lab.height()
        lab.setMinimumHeight(0)
        clipped += [lab.text()] * (high != lab.heightForWidth(lab.width()))
    ends = [(e.y(), e.y() + e.height()) for e in pop._entries]
    pop.close()
    assert not clipped
    gaps = [b[0] - a[1] for a, b in zip(ends, ends[1:], strict=False)]
    assert max(gaps) - min(gaps) <= 1 and min(gaps) >= 12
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
    b = w.b_follow
    assert w.a_follow.icon().actualSize(b.iconSize()) == b.iconSize()
    assert b.sizeHint().width() >= b.iconSize().width() + 14  # not squeezed: the padding of the others is around it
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
    from opentex.gui.dialogs import SettingsForm

    w = window[0]
    w.close_project()
    up, notice = w.updates, w.dashboard.updates
    up._way = u.Way(u.PIPX, [["x"]])
    assert notice.isHidden()
    passed = []
    monkeypatch.setattr(u, "newest", lambda _way: "99.1.2")
    monkeypatch.setattr(u, "is_tested", lambda _way, _v: bool(passed))
    monkeypatch.setattr(u, "install", lambda _way, _v, say, _stop: say("Installing") or ["new"])
    up.check()
    assert _until(lambda: up.state == "current") and notice.isHidden() and "99.1.2 has not passed" in up.said
    assert up._again.isActive()  # it looks again by itself
    passed.append(True)
    up.check()
    assert _until(lambda: up.state == "available") and not notice.isHidden()
    assert notice.title.text() == "A new update is available: ver.99.1.2"
    assert "Settings &gt; General" in notice.text.text()
    # bottom right
    QTest.qWait(50)
    corner = notice.mapTo(w.dashboard, notice.rect().bottomRight())
    assert w.dashboard.width() - corner.x() < 40 and w.dashboard.height() - corner.y() < 40
    dlg = SettingsForm(w.settings, [], w)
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
    monkeypatch.setattr(u, "is_tested", lambda _way, _v: True)
    monkeypatch.setattr(u, "install", lambda _way, v, _say, _stop: done.append(v) or ["new"])
    monkeypatch.setattr(u, "finish_on_windows", lambda *_a: done.append("windows"))
    assert not up.after_closing() and not done  # not wanted
    w.settings.update_on_close = True
    assert not up.after_closing() and done[0] in ("99.1.2", "windows")
    # A configuration that needs a password is left alone.
    done.clear()
    up.state, up._way = "idle", u.Way(u.NIXOS)
    assert not up.after_closing() and not done


def test_autosaves_in_the_settings_and_a_template_from_a_project(tmp_path, monkeypatch):
    from opentex.core import autosave, relaunch, templates
    from opentex.core.project import create_project
    from opentex.core.settings import Settings
    from opentex.gui import gallery
    from opentex.gui.app import MainWindow
    from opentex.gui.dialogs import SettingsForm

    app = QApplication.instance() or QApplication([])
    s = Settings(projects_dir=str(tmp_path / "work"), auto_compile=False, tex_declined=True, check_updates=False)
    p = create_project(tmp_path / "work", "Paper", "article")
    w = MainWindow(s, app)
    w.show()
    w.open_project(str(p.root))
    ws = w.workspace
    assert ws._copy_timer.interval() == 15 * 60000 and ws._copy_timer.isActive()
    ws.current_editor().selectAll()
    ws.current_editor().insertPlainText("new")
    ws.make_copy()
    ws._copying.join(10)
    assert len(autosave.copies(autosave.place(p.root, s))) == 1

    monkeypatch.setattr(gallery.TemplateForm, "exec", lambda form: True)
    monkeypatch.setattr(gallery.Previews, "make", lambda *a: None)
    w.a_as_template.trigger()
    (t,) = templates.custom_templates()
    assert (t.folder / "files" / "main.tex").read_text(encoding="utf-8").strip() == "new"  # it was saved before

    form = SettingsForm(s, [], w)
    assert form.minutes.text() == "every 15 minutes" and form.kept.value() == 3
    assert form.autosaves_dir.text() == str(tmp_path / "work" / "autosaves")
    form.projects_dir.setText(str(tmp_path / "other"))
    assert form.autosaves_dir.text() == str(tmp_path / "other" / "autosaves")
    form.minutes.setValue(1)
    assert form.minutes.text() == "every 1 minute"
    form.minutes.setValue(0)
    form.apply()
    assert s.autosaves_dir == "" and s.autosave_minutes == 0
    ws.apply_settings(s, w.colors)
    assert not ws._copy_timer.isActive()

    # an update in a terminal wants its place
    ws.current_editor().selectAll()
    ws.current_editor().insertPlainText("newer")
    quit_ = []
    monkeypatch.setattr(app, "quit", lambda: quit_.append(1), raising=False)
    app.opentex_window = w
    relaunch.announce()
    w.updates.make_way()
    assert (p.root / "main.tex").read_text(encoding="utf-8").strip() == "newer"
    assert json.loads((relaunch.folder() / f"{os.getpid()}.closed").read_text(encoding="utf-8")) == str(p.root) and quit_


def test_package_tip_and_dots(window):
    from opentex.gui.about_tools import InfoDot, about
    from opentex.gui.popover import ProjectPopover

    w = window[0]
    ed = w.workspace.current_editor()
    ed.setPlainText("\\usepackage{amsmath}\nPlain words\n")
    QTest.qWait(20)

    def tip(line, column):
        c = ed.textCursor()
        c.setPosition(ed.document().findBlockByNumber(line).position() + column)
        return ed.tip_at(ed.cursorRect(c).center())

    text, where = tip(0, 15)
    assert "AMS" in text and where.width() > 10
    assert not tip(0, 3)[0] and not tip(1, 3)[0]
    ed.set_diagnostics({1: ("error", "File not found")})
    assert not tip(0, 15)[0]  # the problem is more important
    ed.set_diagnostics({})
    pop = ProjectPopover(w.workspace.project, w.settings, w.colors, False, w)
    dots = pop.findChildren(InfoDot)
    assert len(dots) == 3 and about("pdflatex")[0] in dots[1].tip_at(QPoint(1, 1))[0]
    pop.show()
    for dot, box in zip(dots, (pop.format, pop.engine, pop.bib), strict=True):
        if dot.isVisible():
            here, there = (x.mapTo(pop, x.rect().center()) for x in (dot, box))
            assert dot.mapTo(pop, QPoint(0, 0)).x() >= box.mapTo(pop, box.rect().topRight()).x() and abs(here.y() - there.y()) <= 1
    pop.engine.blockSignals(True)
    pop.engine.setCurrentIndex(pop.engine.findData("lualatex"))
    assert about("lualatex")[0] in dots[1].tip_at(QPoint(1, 1))[0]
    pop.close()


def test_fonts_of_the_interface(window):
    from PySide6.QtGui import QFontDatabase

    from opentex.gui import theme
    from opentex.gui.dialogs import SettingsForm

    w = window[0]
    some = [f for f in QFontDatabase.families() if not f.startswith(".")]
    form = SettingsForm(w.settings, [], w)
    assert not form.ui_font.currentData() and not form.second_font.currentData() and not form.mono_font.currentData()
    if some:
        form.second_font.setCurrentIndex(form.second_font.findData(some[0]))
        form.apply()
        w.reapply_theme()
        assert theme.display_family() == some[0] and w.settings.second_font == some[0]
        assert w.settings.display_font == ""
        w.settings.second_font = ""
        w.reapply_theme()


def test_the_font_that_opentex_brings_along(window, monkeypatch):
    from importlib import resources

    from PySide6.QtCore import QByteArray
    from PySide6.QtGui import QFont, QFontDatabase, QFontInfo

    from opentex.gui import theme

    own = theme.DISPLAY_FONTS[-1]
    folder = resources.files("opentex") / "data" / "fonts"
    for name in theme.EMBEDDED:
        i = QFontDatabase.addApplicationFontFromData(QByteArray((folder / name).read_bytes()))
        assert QFontDatabase.applicationFontFamilies(i) == [own]
    assert "SIL OPEN FONT LICENSE" in (folder / "OFL.txt").read_text(encoding="utf-8")
    # Without the first choice, it is the one for titles and menus, and for nothing else.
    assert own in theme.families()
    monkeypatch.setattr(theme, "DISPLAY_FONTS", ("No such font", own))
    assert theme.title_family() == theme.display_family() == theme.default_font("second") == own
    assert QFontInfo(QFont(theme.display_family())).family() == own
    assert not theme.default_font("ui") and theme.default_font("mono") != own


def test_buttons_of_the_main_page_are_equally_wide(window, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    w = window[0]
    d = w.dashboard
    four = (d.b_join, d.b_zip, d.b_parse, d.b_open, d.b_new)
    asked = []
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: (asked.append(a[1]), ("", False))[1])
    d.b_join.click()
    assert asked == ["Join a live co-working session"]
    w.close_project()
    one = d.minimumSizeHint().width() + d._spared()  # for one row
    for width, rows in ((one + 40, 1), (100, 2), (one - 40, 2), (one + 40, 1)):
        w.resize(width, 700)
        QApplication.processEvents()
        places = [(b.x(), b.y(), b.width(), b.height()) for b in four]
        told = f"{rows} rows for {width}, one needs {one}, window {w.width()}, page {d.width()}: {places}"
        assert len({p[0] for p in places}) == (5 if rows == 1 else 3) and len({p[1] for p in places}) == rows, told
        assert len({p[2:] for p in places}) == 1 and places[-1][:2] == max(p[:2] for p in places), told
        assert width != 100 or w.width() < one - 200, told  # it can be made that narrow
    for b, words in ((d.b_new, "New Project"), (d.b_new, "A much longer text than that"), (d.b_zip, "One that is longer than either of them")):
        b.setText(words)
        assert len({x.sizeHint().width() for x in four}) == 1 and b.sizeHint().width() >= b.fontMetrics().horizontalAdvance(words)


def test_export_from_the_toolbar(window, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    from opentex.core.exports import FORMATS, Exported
    from opentex.core.translate import TranslateError
    from opentex.core.zipio import ARCHIVES
    from opentex.gui import exporting

    w = window[0]
    acts = w.toolbar.actions()
    at = acts.index(w.a_share)
    assert acts[at - 1] is w.a_options and acts[at + 1] is w.tb_sep and w.a_share.isEnabled()
    assert len([a for a in w.export_menu.actions() if not a.isSeparator()]) == len(FORMATS) + len(ARCHIVES)
    wanted = []
    monkeypatch.setattr(w.exporter, "ask", wanted.append)
    for column, row in (("list", 1), ("packed", 2), ("formulas", 1)):
        w.a_share.trigger()
        pop = next(p for p in w.findChildren(exporting.ExportPopover) if p.isVisible())
        assert pop.title.text() == "Export as…" and pop.list.count() + pop.formulas.count() == len(FORMATS) and pop.packed.count() == len(ARCHIVES)
        assert pop.list.item(1).text() == "SVG (images)" and pop.packed.x() > pop.list.x() and pop.packed.y() == pop.list.y()
        QTest.keyClick(pop.list, Qt.Key_Right)
        assert (pop.list.currentRow(), pop.packed.currentRow()) == (-1, 0)
        QTest.keyClick(pop.packed, Qt.Key_Right)
        QTest.keyClick(pop.formulas, Qt.Key_Right)  # there is nothing further right
        assert [x.currentRow() for x in (pop.list, pop.packed, pop.formulas)] == [-1, -1, 0] and pop.formulas.x() > pop.packed.x()
        assert pop.note.y() > pop.formulas.y() and "formulæ" in pop.note.text()
        QTest.keyClick(pop.formulas, Qt.Key_Left)
        QTest.keyClick(pop.packed, Qt.Key_Left)
        assert (pop.list.currentRow(), pop.packed.currentRow()) == (0, -1)
        at = getattr(pop, column)
        QTest.mouseClick(at.viewport(), Qt.LeftButton, pos=at.visualItemRect(at.item(row)).center())
        assert not pop.isVisible()
        QTest.qWait(1)
    assert wanted == [FORMATS[1], "tar.gz", "asciimath"]
    monkeypatch.undo()
    said = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: said.append(a[2]))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: said.append(a[2]))
    w.exporter.ask("svg")
    assert "no PDF yet" in said.pop()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(tmp_path / "out"), ""))
    w.exporter.ask("tar.xz")
    for _ in range(200):
        QTest.qWait(10)
        if not w.exporter.busy:
            break
    assert (tmp_path / "out.tar.xz").is_file() and not said
    asked = []

    def export(project, dest, fmt):
        asked.append((dest.name, fmt))
        if len(asked) > 1:
            raise TranslateError("no such luck")
        return Exported(dest, ["1 drawing"])

    monkeypatch.setattr(exporting, "export", export)
    for _ in range(2):
        w.exporter.ask("docx")
        for _ in range(100):
            QTest.qWait(10)
            if not w.exporter.busy:
                break
    assert asked == [("out.docx", "docx")] * 2 and len(said) == 1 and "no such luck" in said[0]


def test_shadows_where_the_source_goes_on(window):
    from opentex.gui import shade

    w = window[0]
    ed = w.workspace.current_editor()
    ed.setPlainText("\n".join(f"Line {i}" for i in range(400)))
    QTest.qWait(50)
    s, bar = ed.shades, ed.verticalScrollBar()

    def seen():
        return not s.above.isHidden(), not s.below.isHidden()

    bar.setValue(0)
    assert seen() == (False, True)
    bar.setValue(bar.maximum() // 2)
    assert seen() == (True, True) and s.above.much == 1
    at = ed.viewport().geometry()
    assert s.above.y() == at.top() and s.below.geometry().bottom() == at.bottom() and s.above.width() > at.width() - 1
    bar.setValue(1)
    assert 0 < s.above.much < 1  # it does not appear all at once
    bar.setValue(bar.maximum())
    assert seen() == (True, False)
    w.settings.scroll_shadows = False
    w.reapply_theme()
    assert seen() == (False, False)
    w.settings.scroll_shadows = True
    w.reapply_theme()
    assert seen() == (True, False) and shade.dark == w.colors.dark
    w.workspace.open_file("formatting.tex")
    many = len(shade._all)
    w.workspace.close_tab(w.workspace.tabs.currentIndex())
    QTest.qWait(50)
    assert len(shade._all) == many - 1
    w.reapply_theme()  # does not look for what is gone
    w.workspace.tabs.setCurrentWidget(ed)
    ed.setPlainText("Short")
    QTest.qWait(50)
    assert seen() == (False, False)
