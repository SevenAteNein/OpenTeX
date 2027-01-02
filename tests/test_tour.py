"""The welcome on the very first start, and the guided walkthrough"""

import json

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from opentex.core.project import create_project  # noqa: E402
from opentex.core.settings import Settings, config_dir  # noqa: E402


def test_who_is_new():
    assert Settings.load().welcomed is False
    s = Settings.load()
    s.save()  # closed without an answer: it is asked again
    assert Settings.load().welcomed is False
    old = {k: v for k, v in json.loads(Settings.path().read_text(encoding="utf-8")).items() if k != "welcomed"}
    Settings.path().write_text(json.dumps(old), encoding="utf-8")
    assert Settings.load().welcomed is True  # an update
    Settings.path().write_text("{ broken", encoding="utf-8")
    assert Settings.load().welcomed is True
    Settings.path().unlink()
    (config_dir() / "attendance.json").write_text("{}", encoding="utf-8")
    assert Settings.load().welcomed is True  # the settings were deleted, but it was used


@pytest.fixture
def window(tmp_path, monkeypatch):
    from opentex.gui import motion
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("opentex.gui.workspace.Workspace.compile", lambda self, *a, **k: None)
    monkeypatch.setattr("opentex.gui.tour.has_tex", lambda: True)
    made = []

    def make(welcomed=False, size=(1280, 800)):
        s = Settings(projects_dir=str(tmp_path / "projects"), welcomed=welcomed, animations=False, check_updates=False)
        w = MainWindow(s, app)
        motion.enabled = False
        w.resize(*size)
        w.show()
        QTest.qWait(50)
        made.append(w)
        return w

    yield make
    for w in made:
        w.close()


def test_the_welcome(window, tmp_path):
    w = window()
    page = w.dashboard
    assert page.welcome.isVisible() and not page.empty.isVisible()
    page.welcome.buttons[2].click()  # I know what I'm doing!
    assert not page.welcome.isVisible() and page.empty.isVisible() and w.touring is None and Settings.load().welcomed
    w.settings.welcomed = False
    create_project(w.settings.projects_dir, "Already here", "blank")
    page.refresh()
    assert not page.welcome.isVisible()
    w.open_project(str(tmp_path / "projects" / "Already here"))
    assert w.settings.welcomed


@pytest.mark.parametrize(("which", "size"), [(0, (1280, 800)), (1, (1280, 800)), (0, (900, 620)), (1, (760, 560))])
def test_from_beginning_to_end(window, which, size):
    w = window(size=size)
    w.dashboard.welcome.buttons[which].click()
    t, seen = w.touring, []
    while not t.over:
        QTest.qWait(5)
        seen.append(t.step.title)
        assert t.rect() == w.rect() and t.rect().contains(t.card.geometry()), seen[-1]
        assert t.goal.isEmpty() or not t.side or not t.card.geometry().intersects(t.goal.toRect()), seen[-1]
        assert len(seen) < 40
        t.b_next.click()
    assert len(seen) == len(set(seen)) >= len(t.steps) - 1  # one of them may have no room
    assert ("Try it: your name" in seen) is (which == 0) and "Make pages of it" in seen
    assert w.workspace.project.name == "First steps" and w.settings.welcomed


def test_what_can_be_used_meanwhile(window):
    w = window()
    w.tour("new")
    t = w.touring
    while t.step.title != "Try it: your name":
        assert w.childAt(t.goal.center().toPoint()) is t  # only to be looked at
        t.b_next.click()
    at = t.goal.center().toPoint()
    assert w.childAt(at) is w.ed.viewport() and w.childAt(QPoint(5, 5)) is t and w.focusWidget() is w.ed
    w.ed.setPlainText(w.ed.toPlainText().replace("\\author{Your Name}", ""))  # they have taken it out
    t._follow()
    assert t.goal.toRect().contains(w.ed.viewport().mapTo(w, w.ed.viewport().rect().center()))
    t.b_next.click()
    t.setFocus()
    QTest.keyClick(t, Qt.Key_Left)
    assert t.step.title == "Try it: your name"
    QTest.keyClick(t, Qt.Key_Escape)
    assert t.over


def test_again_from_the_help_menu(window, tmp_path):
    w = window(welcomed=True)
    mine = create_project(w.settings.projects_dir, "Mine", "blank")
    w.open_project(str(mine.root))
    w.a_tour.trigger()
    t = w.touring
    assert t.choices.isVisible() and "opened again" in t.text.text()
    w.a_tour.trigger()
    assert w.touring is t
    t.b_end.click()
    assert t.over and w.workspace.project.root == mine.root  # nothing has happened to it
    w.a_tour.trigger()
    t = w.touring
    t.start("familiar")
    while not t.over:
        t.b_next.click()
    assert w.workspace.project.root == mine.root
    w.a_tour.trigger()
    w.touring.start("familiar")
    while w.workspace is None:
        w.touring.b_next.click()
    assert [p.name for p in (tmp_path / "projects").iterdir() if p.name.startswith("First")] == ["First steps"]  # the same again
    w.close_project()
    w.touring and w.touring._follow()
    assert w.touring.over


def test_not_while_co_working(window):
    w = window(welcomed=True)
    w.open_project(str(create_project(w.settings.projects_dir, "Shared", "blank").root))
    w.workspace.session = object()
    try:
        w.a_tour.trigger()
        assert w.touring is None and w.workspace.project.name == "Shared"
    finally:
        w.workspace.session = None


@pytest.mark.parametrize("code", ["en", "de"])
def test_the_practice_document(tmp_path, code):
    from conftest import HAS_TEX
    from opentex.core import i18n
    from opentex.core.compiler import Compiler
    from opentex.gui.tour import practice

    i18n.use(code)
    try:
        p = practice(tmp_path)
        text = (p.root / "main.tex").read_text(encoding="utf-8")
        assert all(x in text for x in ("\\section{", "\\[", "\\author{")) and ("babel" in (p.root / "formatting.tex").read_text(encoding="utf-8")) is (code == "de")
        assert practice(tmp_path).root == p.root
        if HAS_TEX:
            done = Compiler(p).run()
            assert done.ok and not done.diagnostics, done.diagnostics
    finally:
        i18n.use("en")
