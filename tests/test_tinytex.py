"""TinyTeX for those who have no TeX: setting it up, and finding the packages a document lacks."""

import os
import sys
import tarfile
import time

import pytest

from opentex.core import tinytex

# As TeX writes them, broken after 79 characters where it does that.
SAYS = {
    "! LaTeX Error: File `microtype.sty' not found.": "microtype.sty",
    "! LaTeX Error: File `IEEEtran.cls' not found.": "IEEEtran.cls",
    "main.tex:12: LaTeX Error: File `tikzfill.image.sty' not found.": "tikzfill.image.sty",
    "! Package tikz Error: I did not find the tikz library 'arrows.meta'. I looked for": "tikzlibraryarrows.meta.code.tex",
    "Package babel Error: Unknown option 'spanish'. Either you misspelled it\nor the language": "spanish.ldf",
    'Package fontspec Error: The font "TeX Gyre Heros" cannot be found': "texgyreheros-regular.otf",
    'Package fontspec Error: The font "texgyreheros-bold" cannot be found': "texgyreheros-bold.otf",
    "! Font T1/cmr/m/n/10=ecrm1000 at 10.0pt not loadable: Metric (TFM) file not found.": "ecrm1000.tfm",
    "I couldn't open style file IEEEtran.bst": "IEEEtran.bst",
}


@pytest.mark.parametrize("log, file", SAYS.items())
def test_what_is_missing(log, file):
    import re

    assert any(re.fullmatch(p, file) for p in tinytex.missing(log)), tinytex.missing(log)


def test_a_good_log_misses_nothing():
    assert tinytex.missing("(./main.tex\nOutput written on main.pdf (2 pages).\nLaTeX Warning: Reference `x' undefined") == []
    for own in (
        "! LaTeX Error: File `chapter1.tex' not found.",
        "! LaTeX Error: File `photo.png' not found.",
        "LaTeX Error: File `plot' not found.",
    ):
        assert tinytex.missing(own) == []
    assert tinytex.missing('Package fontspec Error: The font "x&calc|y" cannot be found') == []
    assert tinytex.missing("sh: biber: command not found") == ["=biber"]


@pytest.fixture
def small(tmp_path):
    """An archive with no more than what is looked for."""
    name = "windows" if sys.platform == "win32" else "here"
    d = tmp_path / "TinyTeX" / "bin" / name
    d.mkdir(parents=True)
    (d / tinytex._exe("pdflatex")).write_text("")
    archive = tmp_path / "tinytex.tar.xz"
    with tarfile.open(archive, "w:xz") as t:
        t.add(tmp_path / "TinyTeX", "TinyTeX")
    return archive


def test_set_up_from_the_bundle(small):
    assert not tinytex.installed()
    said = []
    where = tinytex.install(lambda what, _how: said.append(what), bundled=small)
    assert where == tinytex.root() and tinytex.installed() and said[-1] == "TeX is ready"
    assert tinytex.is_ours(str(tinytex.bin_dir() / "pdflatex")) and not tinytex.is_ours("/usr/bin/pdflatex")
    assert [p.name for p in where.parent.iterdir() if "opentex-tex" in p.name] == []
    (where / "mine").write_text("x")
    assert tinytex.install(bundled=small) == where and (where / "mine").exists()  # nothing is replaced


def test_something_else_in_its_place_is_left_alone(small):
    tinytex.root().mkdir(parents=True)
    (tinytex.root() / "thesis.tex").write_text("x")
    with pytest.raises(tinytex.TinyTexError, match="in the way"):
        tinytex.install(bundled=small)
    assert (tinytex.root() / "thesis.tex").exists()


def test_a_wrong_download_is_not_used(small, monkeypatch):
    a = {"version": "v1", "name": small.name, "size": small.stat().st_size, "sha256": "0" * 64}
    monkeypatch.setattr(tinytex, "asset", lambda: a)
    monkeypatch.setattr(tinytex, "bundle", lambda: None)
    monkeypatch.setattr(tinytex, "fetch", lambda *_a, **_k: open(small, "rb"))
    with pytest.raises(tinytex.TinyTexError, match="checksum"):
        tinytex.install()
    assert not tinytex.root().exists()
    with pytest.raises(tinytex.Cancelled):
        tinytex.install(cancelled=lambda: True)


def test_the_notice(small, tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from opentex.core.settings import Settings
    from opentex.gui import app as gui

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(gui, "has_tex", tinytex.installed)
    monkeypatch.setattr(tinytex, "bundle", lambda: None)
    monkeypatch.setattr(tinytex, "asset", lambda: {"size": 70 << 20})
    w = gui.MainWindow(Settings(projects_dir=str(tmp_path)), app)
    w.show()
    w.offer_tex()
    assert w.tex.isVisible() and "70 MB" in w.tex.text.text() and not tinytex.installed()
    w.tex.no.click()
    assert not w.tex.isVisible() and w.settings.tex_declined
    w.offer_tex()
    assert not w.tex.isVisible()  # not at every start
    monkeypatch.setattr(tinytex, "bundle", lambda: small)
    w.offer_tex(asked=True)  # this app came with a TeX: no question
    computer = {"darwin": "Mac", "win32": "PC"}.get(sys.platform, "computer")
    assert w.tex.why.isVisible() and f"Because your {computer} doesn't" in w.tex.why.text()
    assert w.tex.why.fontInfo().pointSizeF() < w.tex.text.fontInfo().pointSizeF()
    for _ in range(100):
        time.sleep(0.03)  # QTest.qWait would keep Python's lock, and the thread waiting
        app.processEvents()
        if not w.tex.working:
            break
    assert tinytex.installed() and "ready" in w.tex.text.text(), w.tex.text.text()
    assert not w.tex.why.isVisible()
    w.close()


def test_tlmgr_first_updates_itself(monkeypatch, tmp_path):
    """And says on Windows that all went well when it did nothing."""
    there = tmp_path / "tlpkg" / "tlpobj"
    there.mkdir(parents=True)
    asked = []

    def tlmgr(args, *_):
        asked.append(args[0])
        if "update" not in asked:
            return "tlmgr itself needs to be updated.\nTerminating"
        if "pgf" in args:
            (there / "pgf.tlpobj").write_text("")
        return ""

    monkeypatch.setattr(tinytex, "_tlmgr", tlmgr)
    tinytex.add(["pgf"], at=tmp_path)
    assert asked == ["install", "update", "install"]
    with pytest.raises(tinytex.TinyTexError, match="Not installed: nosuch"):
        tinytex.add(["pgf", "nosuch"], at=tmp_path)


def test_what_ctan_lacks_is_asked_once(monkeypatch):
    asked = []
    monkeypatch.setattr(tinytex, "_nowhere", set())
    monkeypatch.setattr(tinytex, "_tlmgr", lambda args, *_: asked.append(args[-1]) or "pgf:\n\ttexmf-dist/tex/latex/pgf/tikz.sty\n")
    assert tinytex.search([r"tikz\.sty", r"mine\.sty"]) == ["pgf"]
    assert tinytex.search([r"mine\.sty"]) == [] and len(asked) == 1
