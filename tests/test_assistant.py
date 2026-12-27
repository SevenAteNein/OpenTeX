"""The AI assistant beside the issues, and the file of its conversations. No request leaves: `chat` is replaced."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QUrl  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QFontComboBox  # noqa: E402

from opentex.core import dialogue  # noqa: E402
from opentex.core.compiler import CompileResult  # noqa: E402
from opentex.core.logparser import Diagnostic  # noqa: E402
from opentex.core.project import create_project  # noqa: E402
from opentex.core.settings import Settings  # noqa: E402
from opentex.gui import ai_panel  # noqa: E402
from opentex.gui import app as gui  # noqa: E402
from opentex.gui.bubble import RIGHT  # noqa: E402
from opentex.gui.collab import shareable  # noqa: E402
from opentex.gui.dialogs import FontChoice, SettingsForm  # noqa: E402


@pytest.fixture
def window(tmp_path, monkeypatch):
    a = QApplication.instance() or QApplication([])
    p = create_project(tmp_path, "Paper")
    w = gui.MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False), a)
    w.offer_tex = lambda *_: None
    w.resize(1200, 800)
    w.show()
    w.open_project(str(p.root))
    w.asked = []
    monkeypatch.setattr(ai_panel.ai, "get_key", lambda _p: "")
    monkeypatch.setattr(ai_panel.ai, "chat", lambda _c, msgs: w.asked.append(msgs) or "It is **not** defined.\n```latex\n\\foo")
    yield w
    w.close()


def _report(w):
    ws = w.ws
    ws._reported = ws.last_result = CompileResult(
        ok=False, message="Compiled with 1 error.", duration=1, log="", backend="latexmk",
        diagnostics=[
            Diagnostic("error", "Undefined control sequence.", "main.tex", 8, "l.8 \\foo"),
            Diagnostic("warning", "Reference `a' undefined", "main.tex", 9),
            Diagnostic("badbox", "Overfull \\hbox (3pt too wide)", "main.tex", 10),
        ],
    )  # fmt: skip
    ws.redraw_issues()
    ws.show_issues()
    QTest.qWait(400)
    return ws


def _symbols(ws):
    """The middle of every symbol."""
    view, found = ws.problems.viewport().rect(), {}
    for y in range(0, view.height(), 3):
        for x in range(view.width() // 2, view.width(), 3):
            a = ws.problems.anchorAt(QPoint(x, y))
            if a.startswith("ask:"):
                found.setdefault(a, QPoint(x, y))
    return found


def _wait(w):
    for _ in range(300):
        QTest.qWait(10)
        if not w.ai_panel.busy:
            return


def test_a_symbol_beside_every_issue_once_the_assistant_is_active(window):
    ws = _report(window)
    assert not _symbols(ws)
    window.activate_ai()
    QTest.qWait(50)
    found = _symbols(ws)
    assert sorted(found) == ["ask:0", "ask:1", "ask:2"]
    for at in found.values():
        text, where = ws.problems.tip_at(at)
        assert text == "Ask for an explanation from your AI Assistant?" and where.contains(at) and 10 < where.width() < 24
        assert where.right() > ws.problems.viewport().width() - 40
    assert ws.problems.tip_side == RIGHT and ws.problems.tip_at(QPoint(3, 3))[0] == ""


def test_a_click_begins_a_conversation_that_is_kept(window):
    w, ws = window, _report(window)
    w.activate_ai()
    ws.problems.anchorClicked.emit(QUrl("ask:0"))
    _wait(w)
    QTest.qWait(300)
    assert w.a_ai.isChecked() and w.ai_panel.isVisible()
    sent = w.asked[0][0]["content"]
    assert "l.8 \\foo" in sent and "Undefined control sequence." in sent and "\n8: " in sent
    kept = ws.project.root / dialogue.FILE
    first = kept.read_text(encoding="utf-8")
    assert first.startswith("# ") and "## Undefined control sequence. (main.tex:8)" in first and first.count("```") == 2
    w.ai_panel.ask("And then?")
    _wait(w)
    assert len(w.asked[1]) == 3
    ws.problems.anchorClicked.emit(QUrl("ask:1"))
    _wait(w)
    assert len(w.asked[2]) == 1  # another conversation
    text = kept.read_text(encoding="utf-8")
    assert text.startswith(first.rstrip()) and text.count("\n## ") == 2 and "> And then?" in text
    assert not shareable(dialogue.FILE)


def test_an_open_dialogue_goes_on_in_the_editor(window):
    w, ws = window, window.ws
    kept = ws.project.root / dialogue.FILE
    kept.write_text("My notes 𝔸\n", encoding="utf-8")
    ed = ws.open_file(dialogue.FILE)
    w.ai_panel.ask("Why?")
    _wait(w)
    assert ed.text() == kept.read_text(encoding="utf-8") and ed.text().startswith("My notes 𝔸\n\n## Why?")
    assert w.settings.ai_active  # it has answered


def test_nothing_is_kept_against_the_users_will(window, monkeypatch):
    w = window
    w.settings.ai_dialogue = False
    w.ai_panel.ask("Why?")
    _wait(w)
    assert len(w.ai_panel.history) == 2
    w.settings.ai_dialogue, w.settings.ai_active = True, False
    w.ai_panel.clear()

    def fails(*_a):
        raise ai_panel.ai.AIError("no")

    monkeypatch.setattr(ai_panel.ai, "chat", fails)
    w.ai_panel.ask("Why?")
    _wait(w)
    assert not (w.ws.project.root / dialogue.FILE).exists() and not w.settings.ai_active


def test_an_answer_that_comes_too_late_is_dropped(window):
    panel = window.ai_panel
    panel.ask("Why?")
    panel.clear()
    QTest.qWait(200)
    assert panel.history == [] and not panel.busy


def test_fonts_show_themselves(window):
    form = SettingsForm(window.settings, [], window)
    assert not form.findChildren(QFontComboBox) and len(form.findChildren(FontChoice)) == 5
    box = form.ui_font
    height = box.sizeHint().height()
    for i in range(2, min(box.count(), 8)):
        box.setCurrentIndex(i)
        box.grab()
        assert box.sizeHint().height() == height
    form.auto_display.box.setChecked(False)
    last = form.display.count() - 1  # it may be the only one: Qt finds none of Windows' fonts without a screen
    form.display.setCurrentIndex(last)
    form.apply()
    assert window.settings.display_font == form.display.itemText(last) != "" and window.settings.editor_font == ""
    form.deleteLater()
