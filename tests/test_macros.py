"""The Macros menu, the Sigma button, and what follows from another kind of LaTeX."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from opentex.core.compiler import Compiler, which  # noqa: E402
from opentex.core.dialects import AROUND, STYLES, context_heads, fits, lacks_package, with_class  # noqa: E402
from opentex.core.project import Project, create_project  # noqa: E402
from opentex.core.settings import Settings  # noqa: E402


@pytest.fixture
def window(tmp_path):
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    p = create_project(tmp_path, "Demo", "blank")
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, live_compile=False), app)
    w.show()
    w.open_project(str(p.root))
    yield w
    for ed in w.workspace.editors.values() if w.workspace else ():
        ed.document().setModified(False)
    w.close_project()
    w.close()


def _write(w, text, name="main.tex"):
    ws = w.workspace
    ws.open_file(name)
    ed = ws.editors[name]
    ed.setPlainText(text)
    return ed


def _names(menu):
    return [a.text() if not a.isSeparator() else "-" for a in menu.actions()]


def test_menu_and_custom_macros(window, monkeypatch):
    from opentex.gui import app as A

    w = window
    bar = [a.text().replace("&", "") for a in w.menus.actions()]
    assert bar[bar.index("Macros") - 1] == "Tools" and bar[bar.index("Macros") + 1] == "Help"
    styles = ["Bold", "Italic", "Underline", "Strikethrough"]
    assert _names(w.macro_menu) == [*styles, "-", "Add a custom macro", "Remove or change a custom macro"]
    assert not w.a_macros.isEnabled()

    def fill(dialog):
        assert not dialog.box.button(dialog.box.StandardButton.Ok).isEnabled()
        dialog.name.setText("R & D")
        dialog.before.setPlainText("\\vec{")
        dialog.after.setPlainText("}")
        dialog.keys.setKeySequence("Ctrl+B")
        assert "Bold" in dialog.clash.text() and not dialog.box.button(dialog.box.StandardButton.Ok).isEnabled()
        dialog.keys.setKeySequence("Ctrl+Alt+V")
        assert dialog.box.button(dialog.box.StandardButton.Ok).isEnabled()
        return True

    monkeypatch.setattr(A.MacroDialog, "exec", fill)
    w.a_add_macro.trigger()
    assert _names(w.macro_menu)[4:6] == ["R && D", "-"] and w.a_macros.isEnabled()
    assert Settings.load().macros == [{"name": "R & D", "before": "\\vec{", "after": "}", "shortcut": "Ctrl+Alt+V"}]
    ed = _write(w, "x")
    ed.selectAll()
    w._macro_actions[0].trigger()
    assert ed.text() == "\\vec{x}"

    def remove(dialog):
        monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
        dialog.list.setCurrentRow(0)
        dialog.remove()
        return True

    monkeypatch.setattr(A.MacrosDialog, "exec", remove)
    w.a_macros.trigger()
    assert not w.settings.macros and not w.a_macros.isEnabled() and "R && D" not in _names(w.macro_menu)


def test_settings_made_by_hand_do_no_harm(window):
    window.settings.macros = [{"name": ""}, "no", {"name": "Only a name"}]
    window._fill_macros()
    assert "Only a name" in _names(window.macro_menu)


def test_strikethrough_brings_its_package(window):
    ed = _write(window, "\\documentclass{article}\n\\begin{document}\nOld\n\\end{document}\n")
    cur = ed.textCursor()
    at = ed.text().index("Old")
    cur.setPosition(at)
    cur.setPosition(at + 3, cur.MoveMode.KeepAnchor)
    ed.setTextCursor(cur)
    window.a_strike.trigger()
    assert "\\usepackage[normalem]{ulem}\n\\begin{document}\n\\sout{Old}" in ed.text()
    ed.undo()
    assert "ulem" not in ed.text() and "sout" not in ed.text()  # both are one step
    window.a_underline.trigger()
    assert "\\underline{" in ed.text()


def test_styles_in_other_formats(window):
    (window.workspace.project.root / "a.typ").write_text("x")
    ed = _write(window, "x", "a.typ")
    ed.selectAll()
    window.a_underline.trigger()
    assert ed.text() == "#underline[x]" and window.b_formula.isEnabled()


@pytest.mark.parametrize("kind", ["latex", "plain", "context", "typst"])
def test_styles_compile(tmp_path, kind):
    tool = {"latex": "pdflatex", "plain": "pdftex"}.get(kind, kind)
    if not which(tool):
        pytest.skip(f"needs {tool}")
    words = "".join(f"a {a}word{b} b\n" for a, b in (AROUND[kind][s] for s in STYLES))
    text = {
        "latex": "\\documentclass{article}\\usepackage[normalem]{ulem}\\begin{document}\n%s\\end{document}",
        "plain": "%s\\bye",
        "context": "\\starttext\n%s\\stoptext",
        "typst": "%s",
    }[kind] % words
    (tmp_path / ("main.typ" if kind == "typst" else "main.tex")).write_text(text)
    p = Project(tmp_path)
    p.meta.format = kind
    r = Compiler(p, permits=set()).run()
    assert r.ok, (r.message, r.output[-1500:])


def test_formula_editor_in_the_document(window):
    window.workspace.project.write_text("formatting.tex", "")
    ed = _write(window, "\\documentclass{article}\n\\begin{document}\nIf $a+b$ then\n\\end{document}\n")
    cur = ed.textCursor()
    cur.setPosition(ed.text().index("+b"))
    ed.setTextCursor(cur)
    window.b_formula.click()
    f = window.formula_window
    assert f.found and f.tex.toPlainText() == "a+b" and f.b_ok.text() == "Update"
    f.canvas.set_formula(f.canvas.root)
    f._insert("\\mathbb{R}")
    assert f.tex.toPlainText() == "a + b\\mathbb{R}" and "amssymb" in f.note.text()
    f.tex.setPlainText("\\frac{1}")
    assert not f.b_ok.isEnabled() and "not complete" in f.note.text()
    f.tex.setPlainText("\\frac{1}{\\mathbb{R}}")
    assert f.canvas.root[0].kind == "frac"
    f.accept()
    assert "If $\\frac{1}{\\mathbb{R}}$ then" in ed.text() and "\\usepackage{amssymb}\n\\begin{document}" in ed.text()
    ed.undo()
    assert "If $a+b$ then" in ed.text() and "amssymb" not in ed.text()
    cur = ed.textCursor()
    cur.setPosition(ed.text().index(" then"))
    cur.insertText(" ")
    ed.setTextCursor(cur)
    window.a_formula.trigger()
    f = window.formula_window
    assert not f.found
    f.tex.setPlainText("x")
    f.kind.setCurrentIndex(f.kind.findData("equation"))
    f.accept()
    assert "\\begin{equation}\n  x\n\\end{equation}" in ed.text()


def test_formula_editor_in_a_typst_document(window):
    (window.workspace.project.root / "a.typ").write_text("x")
    ed = _write(window, "= One\nIf $a/b$ then #text($c$).\n\n", "a.typ")
    cur = ed.textCursor()
    cur.setPosition(ed.text().index("/b"))
    ed.setTextCursor(cur)
    window.b_formula.click()
    f = window.formula_window
    assert f.tex.toPlainText() == "a/b" and f.b_ok.text() == "Update" and f.b_copy.text() == "Copy Typst"
    assert [f.kind.itemData(i) for i in range(f.kind.count())] == ["inline", "display"]
    f.canvas.select_all()
    f._insert("\\sqrt{}")
    f.canvas.at = (f.canvas.root, 1)
    f._insert("^{}")
    f.canvas.type_text("alpha ")
    assert f.tex.toPlainText() == "sqrt(a/b)^alpha" and not f.note.text()
    f.canvas.select_all()
    f.canvas.copy()
    f.canvas.paste()
    assert f.tex.toPlainText() == "sqrt(a/b)^alpha"
    f.tex.setPlainText("sqrt(")
    assert not f.b_ok.isEnabled()
    f.tex.setPlainText("mat(1, 0; 0, 1) // the unit")
    assert f.canvas.root[0].kind == "matrix"
    f.kind.setCurrentIndex(1)
    f.accept()
    assert "If $\n  mat(1, 0; 0, 1) // the unit\n$ then #text($c$)" in ed.text()
    cur = ed.textCursor()
    cur.setPosition(len(ed.text()))
    ed.setTextCursor(cur)
    window.a_formula.trigger()
    f = window.formula_window
    assert not f.found and f.kind.currentData() == "display"
    window.app.clipboard().setText("\\[ \\frac{\\pi}{2} \\]")
    f.canvas.paste()  # TeX is understood too
    f.accept()
    assert ed.text().endswith("\n$ pi/2 $")


def test_document_classes():
    text = "% \\documentclass{x}\n\\documentclass[12pt, ngerman]{report}\n"
    a, b, new = with_class(text, "amslatex")
    assert text[a:b] == "\\documentclass[12pt, ngerman]{report}" and new == "\\documentclass[12pt]{amsbook}"
    assert with_class(text, "latex") is None and with_class("no class", "revtex") is None
    assert with_class("\\documentclass{amsart}", "revtex")[2] == "\\documentclass[aps,reprint,amsmath,amssymb]{revtex4-2}"
    assert with_class("\\documentclass[aps,prl]{revtex4-2}", "latex")[2] == "\\documentclass{article}"
    assert fits("\\documentclass{amsproc}", "amslatex")


def test_another_kind_of_latex_offers_its_class(window, monkeypatch):
    ed = _write(window, "\\documentclass{article}\n\\begin{document}\nHi\n\\end{document}\n")
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: asked.append(a[2]) or QMessageBox.Yes)
    monkeypatch.setattr(window.workspace, "compile", lambda *a, **k: None)
    window.project_options()
    from opentex.gui.popover import ProjectPopover

    pop = window.findChild(ProjectPopover)
    pop.format.setCurrentIndex(pop.format.findData("amslatex"))
    from PySide6.QtTest import QTest

    for _ in range(100):  # the question waits until the list is gone
        if asked:
            break
        QTest.qWait(50)
    assert "amsart" in asked[0] and ed.text().startswith("\\documentclass{amsart}\n")
    assert window.workspace.project.meta.format == "amslatex"
    ed.undo()
    assert ed.text().startswith("\\documentclass{article}\n")


def test_omega_is_for_plain_tex_and_permissions_are_kept(window, monkeypatch):
    from opentex.gui import popover

    monkeypatch.setattr(popover, "which", lambda tool: None)
    ws = window.workspace
    pop = popover.ProjectPopover(ws.project, window.settings, window.colors, False, window)
    item = pop.engine.model().item(pop.engine.findData("omega"))
    assert not item.isEnabled()
    pop.format.setCurrentIndex(pop.format.findData("plain"))
    assert item.isEnabled() and not pop.sympy.isEnabled() and pop.shell.isEnabled()
    pop.engine.setCurrentIndex(pop.engine.findData("omega"))
    pop.format.setCurrentIndex(pop.format.findData("latex"))
    assert pop.engine.currentData() == "pdflatex" and pop.maple.isEnabled()
    for box in (pop.sympy, pop.scribble, pop.maple, pop.wolfram):
        box.click()
    assert window.settings.permitted(ws.project.root) == {"sympy", "scribble", "maple", "wolfram"} and not ws.can_be_live()
    pop = popover.ProjectPopover(ws.project, window.settings, window.colors, True, window)
    assert not any(b.isEnabled() for b in (pop.r, pop.sympy, pop.scribble, pop.maple, pop.wolfram, pop.shell))


def test_packages_that_are_there():
    assert lacks_package(["\\usepackage{amsmath}"], "amssymb")
    assert not lacks_package(["\\usepackage[x]{a, amssymb}"], "amssymb")
    assert not lacks_package(["\\documentclass[aps,amsmath]{revtex4-2}"], "amsmath")
    assert not lacks_package(["\\documentclass{amsart}"], "amsmath") and lacks_package(["%\\usepackage{ulem}"], "ulem")


def test_outline_of_context():
    text = "\\startchapter[title={One, two},reference=a]\n% \\section{no}\n\\startsection[reference=b,title=Three]\n\\subsection[c]{Four}\n\\stopsection"
    assert context_heads(text) == [(1, 1, "One, two"), (2, 3, "Three"), (3, 4, "Four")]
