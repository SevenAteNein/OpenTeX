"""The user's own templates, and the window that they are in."""

import os

import pytest

from conftest import needs_tex
from opentex.core import templates as tpl
from opentex.core.compiler import compile_project
from opentex.core.project import create_project

TEX = "% !TEX program = xelatex\n\\documentclass{article}\n\\begin{document}\nHello\n\\end{document}\n"


def _folder(at, name="Lab notes"):
    d = at / name
    (d / "figures").mkdir(parents=True)
    (d / "main.tex").write_text(TEX, encoding="utf-8")
    (d / "figures" / "a.txt").write_text("a", encoding="utf-8")
    (d / ".git").mkdir()
    (d / ".git" / "config").write_text("x", encoding="utf-8")
    (d / ".DS_Store").write_text("x", encoding="utf-8")
    return d


def test_import_use_and_sort(tmp_path):
    d = _folder(tmp_path)
    t = tpl.add_custom(d, "Größe & Co: <b>", "lualatex", "Mine", ["basic", "letter"])
    assert t.custom and t.folder.parent == tpl.custom_dir() and t.categories == ["basic", "letter"]
    again = tpl.add_custom(d, "Größe & Co: <b>", "pdflatex")
    assert again.id != t.id and len(tpl.custom_templates()) == 2
    p = create_project(tmp_path / "out", "New", t.id)
    assert sorted(f for f in p.files()) == ["figures/a.txt", "main.tex"]
    assert p.effective_engine() == "lualatex"  # what was chosen, not what the document said
    assert (d / "main.tex").read_text(encoding="utf-8") == TEX  # the original is as it was
    tpl.set_categories(t, ["cv"])
    assert tpl.get_template(t.id).categories == ["cv"]
    article = tpl.get_template("article")
    tpl.set_categories(article, ["basic", "academic"])
    assert tpl.get_template("article").categories == ["basic", "academic"]
    tpl.set_categories(article, [article.category])
    assert tpl._moved() == {}


def test_legal_templates_are_in_two_groups():
    inside = tpl.within("legal")
    assert inside == {"legal", "petition", "parliamentary"}
    found = {c: {t.id for t in tpl.list_templates() if t.category == c} for c in inside}
    assert found["petition"] == {"petition-district-court", "petition-circuit-court"} and not found["legal"]
    chambers = ("us-senate", "us-house", "texas-senate", "texas-house", "bundestag", "bundesrat")
    assert found["parliamentary"] == {f"bill-{c}" for c in chambers}


def test_grants_and_letters():
    found = {c: {t.id for t in tpl.list_templates() if t.category == c} for c in ("grant", "grant-application", "statement", "letter")}
    assert tpl.within("grant") == {"grant", "grant-application"} and tpl.within("statement") == {"statement"} and not found["grant"]
    funders = ("nsf", "nih", "cdc", "neh", "wenner-gren", "max-planck", "dfg", "erc")
    assert found["grant-application"] == {f"grant-{f}" for f in funders}
    assert found["statement"] == {"cover-letter", "statement-of-purpose"} and found["letter"] == {"formal-letter"}


@needs_tex
def test_a_part_that_is_too_long(tmp_path):
    p = create_project(tmp_path, "g", "grant-max-planck")  # needs no BibTeX
    r = compile_project(p, backend="engine")
    assert r.ok and not r.diagnostics, [d.message for d in r.diagnostics]
    text = p.read_text("parts/summary.tex")
    p.write_text("parts/summary.tex", text.replace("\\end{upload}", "\\clearpage More.\n\\end{upload}"))
    r = compile_project(p, backend="engine")
    said = [d for d in r.diagnostics if "Research summary: 2 pages, but 1 allowed" in d.message]
    assert r.ok and said and said[0].severity == "warning" and said[0].file == "parts/summary.tex"


def test_nobody_adds_to_the_journals(tmp_path):
    fixed = next(c for c in tpl.categories() if c.get("fixed"))
    assert fixed == {"id": "journal", "label": "Journal-specified templates", "parent": "academic", "fixed": True}
    assert fixed not in tpl.open_categories() and tpl.within("academic") == {"academic", "journal"}
    t = tpl.add_custom(_folder(tmp_path), "Mine", "pdflatex", into=["journal", "basic"])
    assert t.categories == ["basic"]
    tpl.set_categories(t, ["journal"])
    assert tpl.get_template(t.id).categories == []
    tpl.set_categories(tpl.get_template("article"), ["academic", "journal"])
    assert tpl.get_template("article").categories == ["academic"]
    ours = tpl.get_template("journal-ieee")
    tpl.set_categories(ours, ["basic"])
    assert tpl.get_template(ours.id).categories == ["journal", "basic"]
    tpl.set_categories(ours, [])
    assert tpl.get_template(ours.id).categories == ["journal"] and tpl._moved() == {}


def test_what_is_not_a_template(tmp_path, monkeypatch):
    (tmp_path / "empty").mkdir()
    (tmp_path / "text").mkdir()
    (tmp_path / "text" / "a.txt").write_text("a")
    for name, what in (("empty", "empty"), ("text", "no-document")):
        with pytest.raises(tpl.TemplateError) as e:
            tpl.survey(tmp_path / name)
        assert e.value.what == what
    monkeypatch.setattr(tpl, "MOST_FILES", 1)
    with pytest.raises(tpl.TemplateError) as e:
        tpl.survey(_folder(tmp_path))
    assert e.value.what == "large"
    broken = tpl.custom_dir() / "broken"
    broken.mkdir(parents=True)
    (broken / "template.json").write_text("[1", encoding="utf-8")
    assert tpl.custom_templates() == []


def test_other_formats_keep_theirs(tmp_path):
    d = tmp_path / "t"
    d.mkdir()
    (d / "main.typ").write_text("= Hello", encoding="utf-8")
    t = tpl.add_custom(d, "Notes", "pdflatex")
    assert t.format == "typst" and create_project(tmp_path / "out", "N", t.id).meta.format == "typst"


@pytest.fixture
def gallery(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from opentex.gui import gallery as g
    from opentex.gui.theme import apply_theme

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(g.Previews, "make", lambda self, t, pdf=None: None)
    d = g.NewProjectDialog(apply_theme(app, "opentex", "dark"))
    d.show()
    yield d
    d.close()


def _row(d, key):
    from PySide6.QtCore import Qt

    return next(i for i in range(d.cats.count()) if d.cats.item(i).data(Qt.UserRole) == key)


def _seen(d):
    return {c.template.id for c in d.grid.cards if not c.isHidden()}


def test_window(gallery, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    from opentex.gui import gallery as g

    d = gallery
    assert not d.cats.item(_row(d, g.CUSTOM)).flags() & Qt.ItemIsEnabled and d.tab_row.isHidden()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(_folder(tmp_path)))

    def fill(form):
        assert form.name.text() == "Lab notes" and form.engine.currentData() == "xelatex"
        form.about.setText("Mine")
        form.boxes["basic"].setChecked(True)
        return True

    monkeypatch.setattr(g.TemplateForm, "exec", fill)
    d.b_import.click()
    assert d.category() == g.CUSTOM and d.selected.name == "Lab notes" and d.name.text() == "Lab notes"
    assert _seen(d) == {d.selected.id} and d.tab_row.isHidden()

    d.cats.setCurrentRow(_row(d, "basic"))
    everything = _seen(d)
    assert not d.tab_row.isHidden() and "“" in d.tabs.tabText(0) and d.selected.id in everything
    d.tabs.setCurrentIndex(1)
    assert _seen(d) == everything - {d.selected.id}
    d.tabs.setCurrentIndex(2)
    assert _seen(d) == {d.selected.id}

    card = d.card(d.selected.id)
    m = d.menu(card)
    first = m.actions()[0]
    sub = first.menu()
    next(a for a in sub.actions() if a.isChecked()).trigger()  # out of "Basic"
    assert _seen(d) == set() and not d.none.isHidden()
    built_in = d.menu(d.card("article"))
    assert not any("Remove" in a.text() for a in built_in.actions())

    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    gone = []
    monkeypatch.setattr(g.QFile, "moveToTrash", lambda path: gone.append(path) or True)
    d.cats.setCurrentRow(_row(d, g.CUSTOM))
    d._remove(card)
    assert gone and d.category() == g.ALL and not d.cats.item(_row(d, g.CUSTOM)).flags() & Qt.ItemIsEnabled
    assert d.selected.id == "article"


def test_journals_in_the_window(gallery):
    from opentex.gui import gallery as g

    d = gallery
    at = _row(d, "journal")
    assert at == _row(d, "academic") + 1 and d.cats.item(at).data(g.INDENT) and not d.cats.item(at - 1).data(g.INDENT)
    needed = d.cats.fontMetrics().horizontalAdvance(d.cats.item(at).text()) + d.cats.item(at).data(g.INDENT)
    assert d.cats.viewport().width() >= needed
    d.cats.setCurrentRow(at)
    journals = _seen(d)
    assert len(journals) == 17 and all(i.startswith("journal-") for i in journals)
    assert d.tab_row.isHidden() and d._into() == []  # there is nothing of the user's own in here
    d.cats.setCurrentRow(at - 1)
    assert journals < _seen(d) and "article" in _seen(d) and d._into() == ["academic"]
    menu = d.menu(d.card("article"))
    first = menu.actions()[0]
    sub = first.menu()
    names = [a.text() for a in sub.actions()]
    assert "Academic" in names and "Journal-specified templates" not in names
    assert "journal" not in g.TemplateForm("x", "x", "pdflatex").boxes


def test_overleaf_field(tmp_path, monkeypatch):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMessageBox

    from opentex.core import overleaf
    from opentex.gui import gallery, motion
    from opentex.gui.theme import colors_for

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(motion, "on", lambda: False)
    d = gallery.NewProjectDialog(colors_for(True))
    d.show()
    names = [d.cats.item(i).text() for i in range(d.cats.count())]
    assert names[-5:] == ["Petitions", "Parliamentary", "Grants", "Grant applications", "Cover letters and declarative statements"]
    box = d.imports
    assert box.drawer.height() == 0
    box.menu.actions()[0].trigger()
    app.processEvents()
    assert box.drawer.height() > 30 and box.link.isVisible()
    box.link.setText("https://example.org/x")
    box.fetch()
    assert "overleaf.com" in box.note.text() and box.link.isEnabled()

    found = overleaf.Found("https://www.overleaf.com/latex/templates/a/abcdefghijkl", "A Paper", "paper.tex", TEX, "lualatex", "About it")
    monkeypatch.setattr(overleaf, "get", lambda url: found)
    monkeypatch.setattr(gallery.TemplateForm, "exec", lambda self: True)
    monkeypatch.setattr(gallery.Previews, "make", lambda *a: None)
    box.link.setText(found.url)
    box.fetch()
    for _ in range(100):
        QTest.qWait(10)
        if d.selected.custom:
            break
    t = d.selected
    assert (t.name, t.engine, t.main, t.description) == ("A Paper", "lualatex", "paper.tex", "About it")
    assert not box.link.text() and not box.drawer.open

    # one that is more than a file: its .zip, or nothing
    found.missing = ["fig.png"]
    shown = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: shown.append(self.informativeText()))
    d._from_overleaf(found)
    assert "fig.png" in shown[0] and len(tpl.custom_templates()) == 1
    d.close()
