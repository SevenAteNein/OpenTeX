"""Typst and GNU TeXmacs beside TeX."""

import os
import time

import pytest
from test_exports import _can_draw

from opentex.core import translate as tr
from opentex.core.compiler import compile_project, which
from opentex.core.project import Project, create_project

HAS_TYPST, HAS_PANDOC, HAS_TEXMACS = (bool(which(t)) for t in ("typst", "pandoc", "texmacs"))
typst = pytest.mark.skipif(not (HAS_TYPST and HAS_PANDOC), reason="Typst or Pandoc is not installed")
texmacs = pytest.mark.skipif(not HAS_TEXMACS, reason="GNU TeXmacs is not installed")


@pytest.fixture(autouse=True)
def _own_texmacs_home(tmp_path_factory, monkeypatch):
    monkeypatch.setenv("TEXMACS_HOME_PATH", str(tmp_path_factory.getbasetemp() / "texmacs"))
    (tmp_path_factory.getbasetemp() / "texmacs").mkdir(exist_ok=True)


def _switch(p: Project, fmt: str) -> tr.Outcome:
    out = tr.translate(p, fmt)
    p.meta.main, p.meta.format = out.main, out.format
    p.save_meta()
    return out


@pytest.fixture
def copying(monkeypatch):
    """Translation without the tools: the text with a mark."""

    def step(source, target, root, *_):
        target.write_text(f"[{target.suffix}] " + source.read_text(encoding="utf-8"), encoding="utf-8")
        return []

    monkeypatch.setattr(tr, "_step", step)


def test_nothing_is_overwritten(tmp_path, copying):
    p = create_project(tmp_path, "P", "article")
    original = (p.root / "main.tex").read_bytes()
    assert _switch(p, "typst") == tr.Outcome("main.typ", "typst", True)
    # Not edited: back to the original, and forth again, without another translation.
    assert _switch(p, "latex") == tr.Outcome("main.tex", "latex", False)
    assert _switch(Project(p.root), "typst") == tr.Outcome("main.typ", "typst", False)
    p = Project(p.root)
    # Edited: a translation of its own, and the original stays.
    (p.root / "main.typ").write_text("new", encoding="utf-8")
    assert _switch(p, "latex") == tr.Outcome("main-from-typst.tex", "latex", True)
    assert (p.root / "main.tex").read_bytes() == original
    assert (p.root / "main-from-typst.tex").read_text(encoding="utf-8") == "[.tex] new"
    # Edits of the translation survive going back and forth.
    (p.root / "main-from-typst.tex").write_text("newer", encoding="utf-8")
    assert _switch(p, "typst").main == "main-from-tex.typ"
    assert _switch(p, "latex").main == "main-from-typst.tex"
    # Between the two that are not TeX.
    p.meta.main, p.meta.format = "main.typ", "typst"
    assert _switch(p, "texmacs").main == "main.tm"
    assert (p.root / "main.tm").read_text(encoding="utf-8") == "[.tm] new"
    # Plain TeX is a format of its own, though its files end like LaTeX's.
    p.meta.main, p.meta.format = "main.tex", "latex"
    assert _switch(p, "plain") == tr.Outcome("main-from-latex.tex", "plain", True)
    assert _switch(p, "latex") == tr.Outcome("main.tex", "latex", False)
    assert (p.root / "main.tex").read_bytes() == original
    assert not list(p.root.glob(".opentex-translation*"))


def test_failure_leaves_nothing(tmp_path, monkeypatch):
    p = create_project(tmp_path, "P", "blank")
    before = sorted(f.name for f in p.root.iterdir())
    monkeypatch.setattr(tr, "program", lambda _t: None)
    with pytest.raises(tr.TranslateError, match="pandoc.org"):
        tr.translate(p, "typst")
    with pytest.raises(tr.TranslateError, match="texmacs.org"):
        tr.translate(p, "texmacs")
    assert sorted(f.name for f in p.root.iterdir()) == before and not p.meta.translations
    assert "= P" in (p.root / tr.start_empty(p).main).read_text(encoding="utf-8")


def test_projects_without_latex(tmp_path):
    for name, fmt in (("main.typ", "typst"), ("main.tm", "texmacs")):
        root = tmp_path / fmt
        root.mkdir()
        (root / name).write_text("= Hi\n")
        p = Project(root)
        assert (p.meta.main, p.meta.format) == (name, fmt)


def test_margins_come_along(tmp_path):
    (tmp_path / "formatting.tex").write_text("% \\usepackage[margin=9cm]{geometry}\n\\usepackage[margin=2.5cm,\n top=1in]{geometry}\n")
    got = tr._margins("\\documentclass{article}\\input{formatting}\\begin{document}", tmp_path)
    assert got == {"left": "2.5cm", "right": "2.5cm", "top": "1in", "bottom": "2.5cm"}
    made = tr._with_margins(b"<\\collection>\n", got)
    assert b"<associate|page-odd|2.5cm>" in made and b"<associate|par-width|auto>" in made  # else the title is not in the middle
    assert tr._with_margins(b"<\\collection>\n", {}) == b"<\\collection>\n"


@typst
def test_typst(tmp_path):
    p = create_project(tmp_path, "P", "article")
    out = _switch(p, "typst")
    text = (p.root / out.main).read_text(encoding="utf-8")
    assert out.lost == ([] if _can_draw() else ["1 drawing"]) and "begin{align}" not in text and "@" in text and "#ref(<sec:model>" in text
    assert "= Introduction" in text and '#bibliography(("references.bib", ))' in text
    res = compile_project(p)
    assert res.ok and res.pdf.stat().st_size > 5000, res.output
    (p.root / out.main).write_text("= One\n#nothing\n", encoding="utf-8")
    res = compile_project(p)
    assert not res.ok and [(d.file, d.line) for d in res.errors] == [("main.typ", 2)], res.output
    (p.root / out.main).write_text("= One\n*Bold* and $x^2$.\n", encoding="utf-8")
    back = _switch(p, "latex")
    assert "\\section{One}" in (p.root / back.main).read_text(encoding="utf-8")


@texmacs
def test_texmacs(tmp_path):
    p = create_project(tmp_path, "P", "blank")
    source = "\\documentclass{article}\\begin{document}\\section{Café}Straße 中 $\\frac{a}{b}$\\end{document}\n"
    p.write_text("main.tex", source)
    out = _switch(p, "texmacs")
    raw = (p.root / out.main).read_bytes()
    assert raw.startswith(b"<TeXmacs|") and b"<frac|a|b>" in raw
    res = compile_project(p)
    assert res.ok and res.pdf.stat().st_size > 2000, res.output
    with (p.root / out.main).open("ab") as f:
        f.write(b"\n")
    back = _switch(p, "latex")
    text = (p.root / back.main).read_text(encoding="utf-8")
    assert back.main == "main-from-texmacs.tex" and "\\frac{a}{b}" in text and "Stra" in text


def until(cond, seconds=8):
    from PySide6.QtTest import QTest

    end = time.monotonic() + seconds
    while not cond() and time.monotonic() < end:
        QTest.qWait(10)
    return cond()


def choose(page, *names):
    """An entry of TeXmacs' own menus."""
    n = 0
    for name in names:
        page.engine.send("menu", n)
        entries = page.engine.wait("menu", 5000)[2]
        n = next((e[3] for e in entries if e[0] in ("sub", "item") and e[1] == name), None)
        assert n, (name, [e[1] for e in entries if len(e) > 1])
    page.act("run", n)


def test_window(tmp_path, monkeypatch, copying):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QMessageBox

    from opentex.core.settings import Settings
    from opentex.gui import help as pages
    from opentex.gui import texmacs_page
    from opentex.gui.app import MainWindow
    from opentex.gui.popover import ProjectPopover
    from opentex.gui.texmacs_page import TexmacsPage

    monkeypatch.setattr(texmacs_page, "program", lambda _t: None)  # test_writing_in_texmacs has the real one
    app = QApplication.instance() or QApplication([])
    w = MainWindow(Settings(projects_dir=str(tmp_path)), app)
    p = create_project(tmp_path, "P", "blank")
    w.show()
    w.open_project(str(p.root))
    ws = w.workspace
    compiled = []
    ws.compile = lambda: (compiled.append(ws.project.meta.main), setattr(ws, "_main_stamp", ws._stamp_of_main()))

    # Typst: no question; the TeX distribution folds away and what is below moves up.
    w.project_options()
    pop = w.findChild(ProjectPopover)
    tall, bib = pop.height(), pop.bib.mapTo(pop, pop.bib.rect().topLeft()).y()
    assert pop.format.mapTo(pop, pop.format.rect().topLeft()).y() < pop.engine.mapTo(pop, pop.engine.rect().topLeft()).y() < bib
    pop.format.setCurrentIndex(pop.format.findData("typst"))
    assert until(lambda: ws.project.meta.main == "main.typ" and pop.fold.isHidden())
    assert pop.height() < tall and pop.bib.mapTo(pop, pop.bib.rect().topLeft()).y() < bib and not pop.shell.isEnabled()
    assert compiled == ["main.typ"] and ws.current_editor().typst
    pop.format.setCurrentIndex(pop.format.findData("latex"))
    assert until(lambda: ws.project.meta.main == "main.tex" and pop.height() == tall) and pop.shell.isEnabled()
    pop.close()

    # TeXmacs: asked first.
    asked = []
    answer = [QMessageBox.No]
    monkeypatch.setattr(QMessageBox, "question", lambda *a: (asked.append(a[2]), answer[0])[1])
    w.change_format("texmacs")
    assert "Are you ready to proceed?" in asked[0] and ws.project.meta.format == "latex" and not ws.translation
    answer[0] = QMessageBox.Yes
    w.change_format("texmacs")
    assert until(lambda: ws.project.meta.main == "main.tm")
    page = ws.tabs.currentWidget()
    assert until(lambda: "not found" in page.title.text())
    assert ws.layout_ctl.isHidden() and ws.pdf.isHidden() and not ws.center.isHidden()
    assert isinstance(page, TexmacsPage) and ws.current_editor() is None and ws.current_rel() == "main.tm"
    w._watch()
    n = len(compiled)
    (p.root / "main.tm").write_text("saved in TeXmacs", encoding="utf-8")
    assert until(lambda: len(compiled) > n)

    # Editing in Typst.
    ws.close_tab(ws.tabs.currentIndex())
    ed = ws.open_file("main.typ")
    assert not ws.layout_ctl.isHidden() and not ws.pdf.isHidden()
    ed.setPlainText("= One <a>\n\n== Two\n/* x\n= no */ word // c\n")
    ws._refresh_analysis()
    assert ws.outline.topLevelItem(0).text(0) == "One" and ws.outline.topLevelItem(0).child(0).text(0) == "Two"
    ed.go_to_line(3)
    ed.toggle_comment()
    assert ed.text().splitlines()[2] == "// == Two"

    topics = [a.text() for a in w.help_menu.actions() if a.text()]
    assert topics[:2] == ["Report a problem…", "Send OpenTeX feedback…"] and topics[4] == "Guided walkthrough…" and topics[5:9] == list(pages.TOPICS)
    for t in pages.TOPICS:
        w.show_help(t)
        assert not {"{iroh}", "{typst}", "{texmacs}"} & set(pages.page(t).split())
    w.close_project()
    w.close()


def test_nothing_starts_after_closing(tmp_path):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_save_ms=50), app)
    w.open_project(str(create_project(tmp_path, "P", "blank").root))
    ws = w.workspace
    ws.current_editor().insertPlainText("% typed")
    assert ws._save_timer.isActive()
    w.close_project()
    assert not any(t.isActive() for t in ws.findChildren(QTimer))
    ws.compile()
    assert ws._thread is None
    assert "% typed" in (tmp_path / "P" / "main.tex").read_text(encoding="utf-8")
    w.close()


def test_no_tool_is_said(tmp_path, monkeypatch):
    from opentex.core import compiler

    p = create_project(tmp_path, "P", "blank")
    monkeypatch.setattr(compiler, "which", lambda _t: None)
    for fmt, site in (("typst", "typst.app"), ("texmacs", "texmacs.org")):
        p.meta.format = fmt
        res = compiler.Compiler(p, permits=set()).run()
        assert not res.ok and site in res.message


def test_key_names():
    pytest.importorskip("PySide6")
    from PySide6.QtCore import Qt

    from opentex.gui.texmacs_page import key_name

    no, ctrl, shift, alt = Qt.NoModifier, Qt.ControlModifier, Qt.ShiftModifier, Qt.AltModifier
    assert key_name(Qt.Key_A, "a", no) == "a" and key_name(Qt.Key_A, "A", shift) == "A" and key_name(0, "é", no) == "é"
    assert key_name(Qt.Key_Left, "", shift) == "S-left" and key_name(Qt.Key_Space, " ", no) == "space"
    assert key_name(Qt.Key_E, "\x05", ctrl, mac=False) == "C-e" and key_name(Qt.Key_E, "e", ctrl, mac=True) == "M-e"
    assert key_name(Qt.Key_F5, "", no) == "F5" and key_name(Qt.Key_Shift, "", shift) == ""
    assert key_name(Qt.Key_L, "@", alt, mac=True) == "@"


@texmacs
def test_writing_in_texmacs(tmp_path):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QInputMethodEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMenu

    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    root = tmp_path / "Tm"
    root.mkdir()
    doc = root / "main.tm"
    version = "2.1.5"
    doc.write_text(f"<TeXmacs|{version}>\n\n<style|generic>\n\n<\\body>\n  First words.\n</body>\n", encoding="ascii")
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_save_ms=0), app)
    w.show()
    w.open_project(str(root))
    ws = w.workspace
    page = ws.texmacs_pages()[0]
    assert until(lambda: page.live, 60), page.title.text()
    canvas = page.canvas
    assert until(lambda: 0 in canvas.pages, 20) and ws.layout_ctl.isHidden() and ws.pdf.isHidden()
    assert not page.modified  # opening it changes nothing

    # Clicks land where the page is shown, also before the first save.
    QTest.mouseClick(canvas.viewport(), Qt.LeftButton, pos=canvas._place(400, 90).toPoint())
    assert until(lambda: 125 < canvas.caret[0] < 150), canvas.caret
    assert 88 < canvas.caret[1] < 97, canvas.caret
    typed = QInputMethodEvent()
    typed.setCommitString(" Größe ")
    QApplication.sendEvent(canvas, typed)
    QTest.keyClicks(canvas, "$a/b")
    QTest.keyClick(canvas, Qt.Key_Right)
    QTest.keyClick(canvas, Qt.Key_Right)
    assert until(lambda: page.modified, 20)
    ws.save_all(wait=True)
    raw = doc.read_bytes()
    assert b"First words. Gr\xf6\xffe <math|a/b>" in raw and b"page-medium" not in raw and not page.modified, raw
    assert until(lambda: canvas.pages[0][0] == canvas.version)

    # TeXmacs' own menus, and undo. The menu is another one within a formula.
    QTest.keyClick(canvas, Qt.Key_Home)
    menu = QMenu()
    page.fill_top(menu, "Insert")
    names = {a.text(): a for a in menu.actions()}
    assert "Section" in names, list(names)
    sub = names["Section"].menu()
    sub.aboutToShow.emit()
    next(a for a in sub.actions() if a.text() == "Section").trigger()
    QTest.keyClicks(canvas, "New")
    ws.save_all(wait=True)
    assert until(lambda: b"<section|New>" in doc.read_bytes() or ws.save_all(wait=True), 10), doc.read_bytes()

    def body():
        ws.save_all(wait=True)
        return doc.read_bytes().split(b"<\\body>")[1].split(b"</body>")[0].strip()

    # One step at a time, across the saves; redo is the way back.
    states = [body()]
    for _ in range(2):
        canvas.do("undo")
        states.append(body())
    assert b"<section|New>" in states[0] and b"<section|>" in states[1], states
    assert b"section" not in states[2] and b"First words. Gr\xf6\xffe <math|a/b>" in states[2], states
    for before in (states[1], states[0]):
        canvas.do("redo")
        assert body() == before, states
    canvas.do("undo")
    canvas.do("undo")
    assert body() == states[2]

    # Another page format from TeXmacs' menu is saved; how the page is shown here is not.
    choose(page, "Focus", "A4", "Letter")
    raw = body() and doc.read_bytes()
    assert b"page-type|letter" in raw and b"page-medium" not in raw and b"page-border" not in raw, raw

    # The clipboard, and what others write into the file.
    canvas.do("all")
    canvas.do("copy")
    assert until(lambda: "First words." in QGuiApplication.clipboard().text())
    before = page.engine
    doc.write_bytes(doc.read_bytes().replace(b"First", b"Other"))
    ws.follow_texmacs()
    assert page.engine is not before and until(lambda: page.live and page.canvas.pages, 60)

    done = []
    ws.compiled.connect(done.append)
    ws.compile()
    assert until(lambda: done, 20) and done[0].ok and done[0].pdf.stat().st_size > 1000

    process = page.engine._process
    w.close_project()
    assert process.poll() is not None
    assert b"Other words." in doc.read_bytes()
    w.close()


@texmacs
def test_texmacs_toolbar_and_fonts(tmp_path):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMenu, QToolButton

    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow
    from opentex.gui.popover import PopMenu
    from opentex.gui.texmacs_bar import FontPopover

    app = QApplication.instance() or QApplication([])
    root = tmp_path / "Tm"
    root.mkdir()
    doc = root / "main.tm"
    doc.write_text("<TeXmacs|2.1.5>\n\n<style|generic>\n\n<\\body>\n  First words.\n</body>\n", encoding="ascii")
    (root / "notes.tex").write_text("Notes\n", encoding="ascii")
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_save_ms=0, auto_compile=False), app)
    w.resize(1600, 900)
    w.show()
    w.open_project(str(root))
    ws, bar = w.workspace, w.tm_bar
    page = ws.texmacs_pages()[0]
    assert ws.totals.startswith("7 lines • 2 words")  # of the document, and not of notes.tex, which is in another format
    assert bar.isHidden()  # nothing to press before TeXmacs answers
    assert until(lambda: page.live, 60), page.title.text()
    assert until(lambda: bar.isVisible() and page.font[0], 20) and page.font[1:] == ("Regular", "10")

    # In the middle of the free space, left of Compile, and never pushing it out.
    def left(x):
        return x.mapTo(w, QPoint(0, 0)).x()

    assert bar.menus.isVisible() and bar.one.isHidden()
    from PySide6.QtWidgets import QFrame

    def lines():
        return [left(x.findChild(QFrame)) for x in (bar.line, bar.end)]

    for width, rows in ((1500, 2), (1600, 2), (2300, 1)):  # each half in the middle between its lines
        w.resize(width, 900)
        assert until(lambda width=width, rows=rows: w.width() == width and len({b.y() for b, _ in bar.icons}) == rows), width
        QTest.qWait(50)
        first, second = lines()
        assert abs((left(bar) - 7 + first) / 2 - (left(bar.fonts) + left(bar.quick) + bar.quick.width()) / 2) < 5
        assert abs((first + second) / 2 - (left(bar.menus) + bar.menus.width() / 2)) < 3
        assert left(bar) + bar.width() <= left(w.typeset_btn)
    for width in (1000, 800, 640):
        w.resize(width, 700)
        assert until(lambda width=width: w.width() == width and bar.one.isVisible() and bar.menus.isHidden())  # no text keeps it wider
        assert w.typeset_btn.isVisible() and left(w.typeset_btn) + w.typeset_btn.width() <= w.width(), w.width()
    w.resize(1600, 900)
    assert until(lambda: bar.menus.isVisible())

    # It belongs to the page: another file has no use for it.
    ws.open_file("notes.tex")
    assert until(lambda: bar.isHidden())
    ws.open_file("main.tm")
    assert until(lambda: bar.isVisible())

    # While a sidebar comes or goes, the page glides to its new size: no jump at the end.
    from opentex.gui import motion

    def edges():
        im = w.grab().toImage()
        light = [x for x in range(im.width()) if im.pixelColor(x, round(300 * im.devicePixelRatio())).lightness() > 240]
        return light[0], light[-1]

    motion.enabled = True
    for _ in range(2):
        before = edges()
        w.workspace.toggle_sidebar()
        veil = w.findChildren(motion._Drawer)[-1]
        veil.run.pause()
        seen = []
        for t in (0, 0.25, 0.5, 0.75, 1):
            veil._step(t)
            seen.append(edges())
        veil.close()
        after = edges()
        assert before != after
        for i, at in enumerate(seen):
            assert all(abs(x - (p + (q - p) * i / 4)) <= 2 for x, p, q in zip(at, before, after, strict=True)), (before, seen, after)
    motion.enabled = False

    # One click goes from one of its menus to another, or to the fonts, or to any other button.
    def shown(kind):
        return next((x for x in app.topLevelWidgets() if isinstance(x, kind) and x.isVisible()), None)

    def press_beside(popup, b):
        QTest.mouseClick(popup, Qt.LeftButton, pos=popup.mapFromGlobal(b.mapToGlobal(b.rect().center())))

    buttons = {b.text(): b for b in bar.menus.findChildren(QToolButton)}
    assert list(buttons) == [*page.MENUS, "Citations"]
    buttons["Insert"].click()
    m = shown(PopMenu)
    assert m.button is buttons["Insert"] and m.actions()
    tip = m.mapToGlobal(QPoint(round(m._tip), 0)).x()
    assert abs(tip - buttons["Insert"].mapToGlobal(buttons["Insert"].rect().center()).x()) <= 1
    edge = m.screen().availableGeometry().right() - 8
    assert abs(m._tip - m.width() / 2) <= 1 or abs(m.geometry().right() - edge) <= 2  # in the middle, if there is room
    sub = next(a.menu() for a in m.actions() if a.menu() and a.isEnabled())
    m.setActiveAction(sub.menuAction())
    assert until(sub.isVisible)
    m.close()
    # Even if TeXmacs is too busy to say what is in it: then it says so, and asks again the next time.
    entries, page._entries = page._entries, lambda n: [] if n else entries(0)
    other = QMenu()
    page._open_sub(other, 1)
    assert [a.isEnabled() for a in other.actions()] == [False]
    page._entries = lambda n: [["item", "There", True, 1, False]]
    page._open_sub(other, 1)
    assert [a.text() for a in other.actions()] == ["There"]
    page._entries = entries
    buttons["Insert"].click()
    m = shown(PopMenu)
    sub = next(a.menu() for a in m.actions() if a.menu() and a.isEnabled())
    m.setActiveAction(sub.menuAction())
    assert until(sub.isVisible)
    press_beside(sub, buttons["Format"])
    assert until(lambda: shown(PopMenu) and shown(PopMenu).button is buttons["Format"])
    press_beside(shown(PopMenu), buttons["Format"])  # its own only closes it
    QTest.qWait(50)
    assert not shown(PopMenu)
    buttons["Go"].click()
    press_beside(shown(PopMenu), bar.font_button)
    assert until(lambda: shown(FontPopover), 20)
    press_beside(shown(FontPopover), buttons["Citations"])
    assert until(lambda: shown(PopMenu) and shown(PopMenu).button is buttons["Citations"]) and not shown(FontPopover)
    shown(PopMenu).close()
    assert until(lambda: w.findChild(FontPopover) is None)

    def popover():
        assert until(lambda: w.findChild(FontPopover), 20)
        return w.findChild(FontPopover)

    def gone():
        return until(lambda: w.findChild(FontPopover) is None)

    # The selection gets another font, in one step that undo takes back.
    page.canvas.do("all")
    assert until(lambda: page.canvas.selected)
    bar.font_button.click()
    pop = popover()
    assert pop.chosen() == page.font and pop.part.isChecked() and not page.modified
    other = next(f for f in ("TeX Gyre Pagella", "TeX Gyre Termes", "Stix") if f in pop.styles and f != page.font[0])
    pop.search.setText(other.lower())
    assert pop.chosen()[0] == other
    pop.size_box.setCurrentText("14")
    pop.use()
    assert gone() and until(lambda: page.font[::2] == (other, "14"), 20), page.font
    ws.save_all(wait=True)
    raw = doc.read_text(encoding="latin-1")
    assert "First words." in raw and "font-base-size|14" in raw and "font|" in raw, raw
    page.canvas.do("undo")
    ws.save_all(wait=True)
    raw = doc.read_text(encoding="latin-1")
    assert "First words." in raw and "font" not in raw, raw

    # What is typed next, without a selection. Keys right after each other still count one by one.
    QTest.keyClick(page.canvas, Qt.Key_Left)
    QTest.keyClick(page.canvas, Qt.Key_End)
    assert until(lambda: not page.canvas.selected)
    bar.font_button.click()
    pop = popover()
    pop.size_box.setCurrentText("20")
    pop.use()
    assert gone() and until(lambda: page.font[2] == "20", 20)
    QTest.keyClicks(page.canvas, "Big")
    ws.save_all(wait=True)
    raw = doc.read_text(encoding="latin-1")
    assert "First words.<with|font-base-size|20|Big>" in raw, raw

    # The whole document, from TeXmacs' own menu entry.
    choose(page, "Document", "Font")
    pop = popover()
    assert pop.all.isChecked() and pop.chosen()[2] == "10"
    pop.size_box.setCurrentText("12")
    pop.use()
    assert gone()
    ws.save_all(wait=True)
    raw = doc.read_text(encoding="latin-1")
    assert "<associate|font-base-size|12>" in raw, raw

    # What needs a window says so.
    said = []
    page.failed.connect(said.append)
    choose(page, "Edit", "Search")
    assert until(lambda: said) and "window" in said[0]

    page.engine._process.kill()
    assert until(lambda: bar.isHidden())
    w.close_project()
    w.close()


@texmacs
def test_comments_in_a_texmacs_document(tmp_path):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    root = tmp_path / "Tm"
    root.mkdir()
    doc = root / "main.tm"
    body = "<section|Intro>\n\n  First words of Gr\xf6\xffe with <math|\\<alpha\\>+<frac|a|b>> and more.\n\n  <strong|Bold> and plain.\n\n  Third."
    doc.write_text(f"<TeXmacs|2.1.5>\n\n<style|generic>\n\n<\\body>\n  {body}\n</body>\n", encoding="latin-1")
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_save_ms=0), app)
    w.show()
    w.open_project(str(root))
    ws = w.workspace
    page = ws.texmacs_pages()[0]
    assert until(lambda: page.live, 60), page.title.text()
    canvas = page.canvas
    assert until(lambda: 0 in canvas.pages, 20)

    # Without a selection, a comment is about the paragraph.
    for y in (300, 90):  # below the last line, and in the first ones
        QTest.mouseClick(canvas.viewport(), Qt.LeftButton, pos=canvas._place(400, y).toPoint())
        QTest.qWait(300)
        ws._about = None
        w.a_note.trigger()
        assert until(lambda: ws._about)
        assert ws._about[3] == {300: "Third.", 90: "Intro"}[y]

    said = page.text
    assert said == "Intro\nFirst words of Größe with α+a b and more.\nBold and plain.\nThird."
    for quote in ("Größe with α", "Bold and"):
        ws._about = ("main.tm", said.index(quote), said.index(quote) + len(quote), quote)
        ws._add_comment(f"About {quote}", False)
    one, two = ws.comments.of("main.tm")
    assert until(lambda: canvas.marks.keys() == {one.id, two.id}) and not page.modified
    assert "page 1" in [place for _, place in ws._comment_entries()]
    (x, y), _, tip = canvas.marks[one.id]
    assert "About Größe" in tip and canvas._mark_at(canvas._place(x + 5, y - 2)) == one.id
    assert canvas._mark_at(QPointF(2, 2)) == ""

    # They stay with their passage: while something is written before it, and when it is deleted and comes back.
    before = two.start
    QTest.mouseClick(canvas.viewport(), Qt.LeftButton, pos=canvas._place(400, 90).toPoint())
    QTest.keyClicks(canvas, "duction")
    assert until(lambda: two.start == before + 7) and (one.quote, two.quote) == ("Größe with α", "Bold and")
    ws._go_to_comment(two.id)
    assert until(lambda: canvas.selected and canvas.ends)
    QTest.keyClick(canvas, Qt.Key_Backspace)
    assert until(lambda: two.lost) and two.id not in canvas.marks and not one.lost
    canvas.do("undo")
    assert until(lambda: not two.lost and two.id in canvas.marks) and two.quote == "Bold and"

    # Nothing of it is in the document. When that is opened again, they are found again.
    ws.save_all(wait=True)
    raw = doc.read_bytes()
    assert b"About" not in raw and b"<section|Intro>duction" in raw and b"<strong|Bold> and plain." in raw
    doc.write_bytes(raw.replace(b"First words", b"The very first words"))
    ws.follow_texmacs()
    assert until(lambda: page.live and page.spots, 60)
    assert until(lambda: page.canvas.marks.keys() == {one.id, two.id})
    assert page.text[one.start : one.end] == "Größe with α" and page.text[two.start : two.end] == "Bold and"
    w.close_project()
    w.close()


def test_which_formats_a_new_project_can_have(monkeypatch):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from opentex.gui import gallery
    from opentex.gui.theme import colors_for

    _app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(gallery.Previews, "make", lambda *a: None)
    there = {"texmacs", "pandoc"}
    monkeypatch.setattr(tr, "program", lambda name: name if name in there else None)
    d = gallery.NewProjectDialog(colors_for(True))
    offered = lambda: [a.text().split()[3] for a in d.formats.actions()]  # noqa: E731
    d._select(d.card("report"))
    assert offered() == ["TeXmacs", "Typst"]  # it is in LaTeX already
    d.formats.actions()[1].trigger()
    assert d.format == "typst" and d.result() == 1  # accepted
    d._select(d.card("context-article"))
    assert offered() == ["TeXmacs", "Typst", "LaTeX"]
    there.remove("pandoc")
    d._select(d.card("blank"))
    assert offered() == ["TeXmacs"]
    there.clear()
    d._select(d.card("context-article"))
    assert offered() == [] and d.b_as.isHidden()  # no list without anything in it
    d.close()


@pytest.mark.skipif(not (HAS_TYPST and HAS_PANDOC), reason="Typst or Pandoc is not installed")
def test_a_new_project_in_another_format(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from opentex.core.settings import Settings
    from opentex.gui import app as app_module
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])

    class Dialog:
        format = "typst"

        def __init__(self, *_):
            pass

        def exec(self):
            return True

        def result_value(self):
            return "Mine", "article"

        def was_named(self):
            return True

    monkeypatch.setattr(app_module, "NewProjectDialog", Dialog)
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False), app)
    w.new_project()
    ws = w.workspace
    assert until(lambda: ws.project.meta.format == "typst", 40) and ws.project.meta.main == "main.typ"
    assert until(lambda: ws.last_result, 20) and ws.last_result.ok and ws.last_result.pdf
    assert (tmp_path / "Mine" / "main.tex").is_file()  # the template as it was
    w.close_project()
    w.close()


@texmacs
def test_selecting_and_citing_in_a_texmacs_document(tmp_path):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    root = tmp_path / "Tm"
    root.mkdir()
    doc = root / "main.tm"
    doc.write_text("<TeXmacs|2.1.5>\n\n<style|generic>\n\n<\\body>\n  First words of it.\n\n  Second line.\n</body>\n", encoding="ascii")
    (root / "refs.bib").write_text("@book{knuth, title={The TeXbook}, author={Knuth, D.}, year={1984}}\n", encoding="ascii")
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_save_ms=0, auto_compile=True), app)
    w.resize(1600, 900)
    w.show()
    w.open_project(str(root))
    page = w.workspace.texmacs_pages()[0]
    said = []
    page.failed.connect(said.append)
    canvas, bar = page.canvas, w.tm_bar
    assert until(lambda: page.live, 60) and until(lambda: 0 in canvas.pages and canvas._lines())
    assert until(lambda: bar.isVisible() and page.font[0], 20)
    said_first = "Compiling in TeXmacs begins as soon as you type or toggle a manual refresh."
    assert w.workspace.status_text.text() == said_first
    # It is Refresh, even where the PDF is made by itself.
    assert w.typeset_btn.isVisible() and w.typeset_btn.text() == "Refresh!" and not w.b_formula.isVisible()
    first, second = canvas._lines()[:2]
    view = canvas.viewport()

    def at(line, x):
        return canvas._place(line[0] + x, line[3] - 3).toPoint()

    def body():
        page.save(wait=True)
        return doc.read_text(encoding="latin-1").split("body>")[1]

    def move(at):  # that of QTest is only the pointer's in Qt 5
        ev = QMouseEvent(QEvent.MouseMove, QPointF(at), QPointF(view.mapToGlobal(at)), Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
        app.sendEvent(view, ev)

    def drag(a, b):
        QTest.mousePress(view, Qt.LeftButton, pos=a)
        for k in range(1, 5):
            move((QPointF(a) + QPointF(b - a) * k / 4).toPoint())
        QTest.mouseRelease(view, Qt.LeftButton, pos=b)

    # Beyond the line's end, so that it is all of it
    def whole_line():  # just after its start, TeXmacs may still be too busy for the mouse
        drag(at(first, 1), at(first, first[2] - first[0] + 8))
        return until(lambda: canvas._selection() and canvas._selection()[0].width() > (first[2] - first[0]) * 0.9, 3)

    assert until(whole_line)
    assert len(canvas._selection()) == 1
    page.act("with", "underline")
    assert until(lambda: "<underline|First words of it.>" in body())
    page.act("undo")
    assert until(lambda: "underline" not in body())

    drag(at(second, 30), at(first, 20))  # upwards
    assert until(lambda: len(canvas._selection()) == 2)
    QTest.mouseClick(view, Qt.LeftButton, pos=at(second, 1))
    assert until(lambda: not canvas.selected and not canvas.ends)
    QTest.mouseClick(view, Qt.LeftButton, Qt.ShiftModifier, pos=at(second, second[2] - second[0] + 8))
    assert until(lambda: canvas.selected and canvas.ends)
    QTest.mouseClick(view, Qt.LeftButton, pos=at(second, 1))
    assert until(lambda: not canvas.selected)
    QTest.qWait(QApplication.doubleClickInterval() + 50)
    QTest.mouseDClick(view, Qt.LeftButton, pos=at(first, 8))
    assert until(lambda: canvas.selected and canvas.ends)
    canvas.do("copy")
    assert until(lambda: app.clipboard().text().strip() == "First")
    canvas.do("all")
    assert until(lambda: len(canvas._selection()) == 2)

    QTest.mouseClick(view, Qt.LeftButton, pos=at(second, second[2] - second[0] + 8))
    assert until(lambda: not canvas.selected)
    m = bar._citations(bar)
    bar._fill_citations(m)
    acts = {a.text(): a for a in m.actions()}
    acts["knuth — The TeXbook"].trigger()
    assert until(lambda: "Second line.<cite|knuth>" in body())
    QTest.keyClick(canvas, Qt.Key_Return)
    acts["Insert the bibliography"].trigger()
    assert until(lambda: "bibliography|bib|tm-plain|refs" in body())
    w.typeset_btn.click()
    assert until(lambda: "Knuth" in body(), 30)  # the list was made from the file
    assert not said  # without BibTeX, TeXmacs remarks on it in a window

    # TeXmacs' Edit menu is in that of the window, without what is there already.
    def edit(*names):
        w._fill_edit()
        acts = w.edit_menu.actions()
        for n in names:
            a = next(a for a in acts if a.text() == n)
            acts = a.menu().actions() if a.menu() else []
        return a

    assert "Edit" not in page.MENUS
    w._fill_edit()
    names = [a.text() for a in w.edit_menu.actions() if a.text()]
    assert names[:6] == ["Undo", "Redo", "Cut", "Copy", "Paste", "Select all"] and len(names) == len(set(names))
    assert "Copy to" in names and "Paste from" in names and not {"Preferences", "Spell"} & set(names)
    canvas.setFocus()
    QTest.mouseClick(view, Qt.LeftButton, pos=at(first, 1))
    QTest.keyClick(canvas, Qt.Key_End, Qt.ShiftModifier)
    assert until(lambda: canvas.selected)
    page.act("with", "bold")
    assert until(lambda: "bold" in body().split("Second")[0])
    QTest.keyClick(canvas, Qt.Key_Home)
    QTest.keyClick(canvas, Qt.Key_End, Qt.ShiftModifier)
    assert until(lambda: canvas.selected)
    edit("Copy to", "LaTeX").trigger()
    assert until(lambda: "\\textbf{First words of it.}" in app.clipboard().text()), app.clipboard().text()
    QTest.keyClick(canvas, Qt.Key_End)
    app.clipboard().setText("Größe \\emph{slanted}\n\nand $x^2$ % no\nmore")
    edit("Paste from", "LaTeX").trigger()
    assert until(lambda: "<em|slanted>" in body() and "Gr\xf6\xffe" in body() and "<math|x<rsup|2>>" in body() and "% no" not in body()), body()
    edit("Undo").trigger()
    assert until(lambda: "slanted" not in body())
    edit("Select all").trigger()
    assert until(lambda: canvas.selected)
    w.close_project()
    w.close()
