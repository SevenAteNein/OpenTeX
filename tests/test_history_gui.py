"""The popover with versions and provenance, the column at the edge, the cogs, and cursors in the PDF."""

import os
import sys

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRectF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

BODY = "\\documentclass{article}\n\\begin{document}\nThe quick brown fox jumps.\n\nAnother line here.\n\\end{document}\n"


@pytest.fixture
def window(tmp_path):
    from opentex.core.project import create_project
    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    p = create_project(tmp_path, "Demo", "blank")
    p.write_text("main.tex", BODY)
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, language="en", tex_declined=True), app)
    w.resize(1400, 860)
    w.show()
    w.open_project(str(p.root))
    QTest.qWait(80)  # until the window of the last test is gone: that closes popovers
    yield w
    w.close_project()
    w.close()


def _until(done, ms=8000):
    for _ in range(ms // 20):
        if done():
            return True
        QTest.qWait(20)
    return done()


def _type(w, line, text):
    ed = w.workspace.current_editor()
    ed.go_to_line(line)
    ed.insertPlainText(text)
    w.workspace.save_all(compile_after=False)


def _history(w):
    from opentex.gui.history import HistoryPopover

    w.show_history()
    return w.findChildren(HistoryPopover)[-1]


def test_versions_in_the_popover(window):
    pop = _history(window)
    assert [pop.tabs.tabText(i) for i in range(2)] == ["Version history", "Provenance"]
    v = pop.versions
    v.label.setText("First")
    v.b_save.click()
    assert v.list.count() == 1 and v.diff.toPlainText() == "No differences from the current sources."
    pop.close()
    _type(window, 3, "Look: ")
    pop = _history(window)
    v = pop.versions
    assert "+ Look: The quick" in v.diff.toPlainText() and "- The quick" in v.diff.toPlainText()
    v.b_restore.click()
    assert v.question.isVisible() and not v.actions_row.isVisible() and pop.isVisible()
    v.b_yes.click()
    assert window.workspace.current_editor().text() == BODY and v.list.count() == 2
    assert not v.question.isVisible()
    pop.close()
    pop = _history(window)
    assert [e.action for e in pop.provenance.entries][:2] == ["restored", "edited"]
    pop.close()


def test_provenance_in_the_popover(window, monkeypatch):
    from opentex.core.compiler import CompileResult
    from opentex.gui import history

    _type(window, 3, "Look: ")
    pop = _history(window)
    pop.tabs.setCurrentIndex(1)
    page = pop.provenance
    assert page.head.isHidden() and page.list.count() == 1
    page.list.setCurrentRow(0)
    assert history.said(page.entry()) == ("You", "Edited main.tex")
    assert "+ Look: The quick" in page.source.toPlainText() and not page.head.isHidden()

    states = []

    class Fake:
        def __init__(self, project, **_kw):
            states.append(project.read_text("main.tex"))
            assert _kw["permits"] == set()

        def cancel(self):
            pass

        def run(self):
            return CompileResult(False, None, message="no TeX here")

    monkeypatch.setattr(history, "Compiler", Fake)
    history.CompiledDiff.KEPT.clear()
    page.switch.buttons[1].click()
    assert page.views.currentIndex() == 1
    assert _until(lambda: page.compiled.currentIndex() == 1)
    assert states == [BODY, BODY.replace("The quick", "Look: The quick")]
    assert "no TeX here" in page.compiled.notes[0].text()
    pop.close()


def _pdf(lines):
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    page = doc.new_page()
    for i, line in enumerate(lines):
        page.insert_text((72, 100 + 20 * i), line)
    return doc.tobytes()


def test_what_differs_between_two_pdfs(window):
    from opentex.gui.pdfview import _Renderer, differences

    old, new = (_Renderer(_pdf(t)) for t in (["one two three four", "same"], ["one 2 2 four", "same", "more here"]))
    gone, came = differences(old, new)
    assert len(gone) == 1 and len(came) == 2 and gone[0][0] == 1
    assert came[1][1].top() > came[0][1].top()
    assert differences(old, old) == ([], [])


def test_the_word_at_the_cursor():
    from opentex.gui.position import find_word

    printed = "see the ﬁrst of the three words the end".split()
    line = r"see the \emph{first} of the three words the end % the"
    printed = [w.replace("ﬁ", "fi") for w in printed]
    assert find_word(line, line.index("first"), printed) == 2
    assert find_word(line, line.index("the three") + 1, printed) == 4  # that one and not another "the"
    assert find_word(line, len(line), printed) == 8
    assert find_word(r"\section{}", 4, printed) is None and find_word("nothing alike", 3, printed) is None


def test_cursors_in_the_pdf(window, monkeypatch, tmp_path):
    from opentex.core import synctex
    from opentex.gui.collab import Peer

    ws = window.workspace
    data = _pdf(["The quick brown fox jumps.", "Another line here."])
    f = tmp_path / "x.pdf"
    f.write_bytes(data)
    ws._load_pdf(f, None)

    class Box:
        page, x, width, height = 1, 72, 300, 14

        def __init__(self, y):
            self.y = y

    ws._syncdata = object()
    monkeypatch.setattr(synctex, "forward", lambda _d, _f, line: [Box({3: 88, 5: 108}.get(line, 88))])
    monkeypatch.setattr(ws.linked, "_map", lambda *_a: None)
    ed = ws.current_editor()
    marks = lambda: [m for m in ws.pdf.pages[0].marks if m.strong]  # noqa: E731
    ed.go_to_line(3, 12)
    QTest.qWait(80)
    assert not ws.pdf.pages[0].marks  # it is off
    window.a_follow.trigger()
    assert window.settings.live_position and len(marks()) == 1
    first = QRectF(marks()[0].rect)
    ed.go_to_line(3, 18)
    assert _until(lambda: marks()[0].rect.x() > first.x())
    assert marks()[0].name == "You" and marks()[0].colour == window.colors.accent

    class Others:
        others = {1: Peer(1, "Ada", "main.tex", BODY.index("line"), 5)}
        texts = {"main.tex": BODY}
        hosting, name = True, "Me"

        def set_presence(self, *_a):
            pass

        def leave(self):
            pass

        def local_text(self, *_a):
            pass

    ws.session = Others()
    ws._show_carets()
    assert _until(lambda: len(marks()) == 2)
    ada = next(m for m in marks() if m.name == "Ada")
    page = ws.pdf.pages[0]
    assert ada.colour == Peer(1, "Ada").colour and page.tip_at(page._place(ada).center().toPoint())[0] == "Ada"
    # In the source: the same colour, and the name on hovering
    (caret,) = ed.carets
    assert caret[1:] == (ada.colour, "Ada")
    assert ed.tip_at(ed._caret_place(caret[0]).center())[0] == "Ada" and ed.tip_at(QPoint(2, 2))[0] == ""
    ws.session = None
    window.a_follow.trigger()
    assert not page.marks and not window.settings.live_position


def test_cogs_while_there_is_no_pdf(window, tmp_path):
    from opentex.gui import motion
    from opentex.gui.cogs import ANGLES, TEETH, Cogs, centres, phases

    pdf = window.workspace.pdf
    done = [0.0]
    pdf.set_busy(True, lambda: done[0])
    assert pdf.cogs.isVisible() and pdf.cogs.text == "Compilation underway — 0% complete…"
    done[0] = 0.42
    assert _until(lambda: "42%" in pdf.cogs.text) and pdf.cogs._angle > 0
    f = tmp_path / "x.pdf"
    f.write_bytes(_pdf(["There"]))
    assert pdf.load(f) and pdf.cogs.isHidden() and not pdf.cogs._timer.isActive()
    pdf.set_busy(True, lambda: 0.1)  # now there is something to look at
    assert pdf.cogs.isHidden()
    pdf.set_busy(False)
    motion.enabled = False
    try:
        still = Cogs(window.colors)
        still.resize(400, 400)
        still.show()
        QTest.qWait(300)
        assert still._angle == 0
        still.close()
    finally:
        motion.enabled = True
    # A tooth always meets a gap, and the first and the third do not touch.
    for angle in (0.0, 0.3, 2.0):
        turn = phases(angle)
        for i, at in enumerate(ANGLES):
            a = ((turn[i] - at) * TEETH[i] / 6.283185307179586) % 1
            b = ((turn[i + 1] - at - 3.141592653589793) * TEETH[i + 1] / 6.283185307179586) % 1
            assert abs((a + b) % 1 - 0.5) < 1e-6
    c = centres(1.0)
    gap = ((c[0].x() - c[2].x()) ** 2 + (c[0].y() - c[2].y()) ** 2) ** 0.5 - (TEETH[0] + TEETH[2]) / 2
    assert gap > 2


def test_settings_in_the_column_and_in_the_window(window, monkeypatch):
    from opentex.gui import motion

    window.a_settings_side.trigger()
    form = window.form
    assert window.side.isVisible() and form.isVisible() and form.rows.isVisible() and not form.tabs.tabBar().isVisible()
    form.size.setValue(17)
    monkeypatch.setattr(sys, "platform", "darwin")
    window.show_settings()  # from the menu bar: the column closes, what was entered goes along
    assert window.side.isHidden() and window.settings_window.isVisible() and window.form is form
    assert form.isVisible() and form.size.value() == 17 and form.tabs.tabBar().isVisible()
    assert [b.text() for b in form.findChildren(QPushButton) if b.isDefault() or b.autoDefault()] == ["OK"]
    window.a_settings_side.trigger()  # and back
    assert window.settings_window is None and window.side.isVisible() and window.form is form and form.size.value() == 17
    assert form.tabs.tabText(1) == "Appearance" and all(form.tabs.widget(1).isAncestorOf(x) for x in (form.still, form.size, form.wrap))
    assert "Editor" not in [form.tabs.tabText(i) for i in range(form.tabs.count())]
    form.still.box.setChecked(True)
    form.accepted.emit()
    assert window.side.isHidden() and window.form is None
    assert window.settings.editor_font_size == 17 and not window.settings.animations and not motion.enabled
    motion.enabled = True
    window.settings.animations = True
    window.a_settings_side.trigger()
    window.a_settings_side.trigger()
    assert window.side.isHidden() and window.form is None
    monkeypatch.setattr(sys, "platform", "linux")
    window.show_settings()
    assert window.settings_window is None and window.side.isVisible()
    window.side.b_close.click()
    assert window.side.isHidden() and window.form is None


def test_the_column_does_not_widen_the_window(window):
    window.resize(1200, 800)
    window.a_settings_side.trigger()
    for i in range(window.form.tabs.count()):
        window.form.tabs.setCurrentIndex(i)
        QTest.qWait(10)

    before = 1200

    def needed():  # by what is on show: without the usual fonts, that can be more than there was
        return max(before, window.stack.currentWidget().minimumSizeHint().width() + window.side.minimumWidth() + 1)

    assert window.width() <= needed()
    before = window.width()
    window.close_project()
    QTest.qWait(30)
    assert window.width() <= needed() and window.side.isVisible()


def test_the_main_screen_says_at_once_how_wide_it_has_to_be(window):
    window.close_project()
    QTest.qWait(30)
    page = window.dashboard
    for rows in (1, 2, 1):
        page._in_rows(rows)
        at_once = page.minimumSizeHint().width()
        page.layout().activate()
        assert at_once == page.minimumSizeHint().width()


def test_the_palette_in_the_column(window):
    window.a_settings_side.trigger()
    window.a_palette.trigger()
    page = window.side.page
    assert page is not None and window.form is None and page.kind == "commands"
    page.query.setText("toggle sidebar")
    assert page.list.count() == 1
    hidden = window.workspace.left.isHidden()
    QTest.keyClick(page.query, Qt.Key_Return)
    QTest.qWait(1)  # it runs once the palette is closed
    assert window.workspace.left.isHidden() != hidden and window.side.isHidden()
    window.a_quick.trigger()
    page = window.side.page
    assert page.kind == "files" and "main.tex" in [e.title for e in page.entries]
    QTest.keyClick(page.query, Qt.Key_Escape)
    assert window.side.isHidden()


def test_going_home_slides(window):
    from opentex.gui.motion import _Drawer, _Leave

    if not _until(lambda: window.isVisible()):
        pytest.skip("no window")
    window.a_toggle_files.trigger()
    assert window.findChildren(_Drawer)
    window.a_home.trigger()
    assert window.workspace is None and window.stack.currentWidget() is window.dashboard
    assert len(window.findChildren(_Leave)) == 1
    assert _until(lambda: not window.findChildren(_Leave))


@pytest.mark.parametrize("size", [11, 26])  # the larger one is longer than the view in one line
def test_brackets_stay_in_view(window, monkeypatch, size):
    import time

    from PySide6.QtGui import QFontMetricsF

    from opentex.core import provenance as P
    from opentex.core.attendance import Attendance
    from opentex.gui.bracket import Brackets, resting, wrapped

    usual = Brackets._font

    def font(self):
        f = usual(self)
        f.setPixelSize(size)
        return f

    monkeypatch.setattr(Brackets, "_font", font)

    # The label: in the middle of the view, until an end of the bracket comes.
    assert resting(0, 2000, 100, 500) == resting(-900, 1100, 100, 500) == 250
    assert resting(-1800, 200, 100, 500) == 100 and resting(-1900, 100, 100, 500) == 0
    assert resting(100, 400, 100, 500) == 250 and resting(-100, 200, 100, 500) == 100

    ws, now = window.workspace, time.time()
    ws.prov.shared_as("d" * 16)
    entry = lambda i, ended: P.Entry(
        f"{i:012x}", "Ada", False, "#4cc9f0", P.EDITED, ended - 1, ended, [["main.tex", None, "0" * 32]], synced=True
    )  # noqa: E731,E501
    ws.prov.entries = [entry(i, now - 4000 + i) for i in range(30)] + [entry(99, now - 9000)]
    ws.settings.person = "e" * 16
    monkeypatch.setattr(Attendance, "visits", lambda _s: [(now - 9900, now - 9800), (now - 8000, now - 7000), (now - 100, now)])
    pop = _history(window)
    pop.tabs.setCurrentIndex(1)
    page = pop.provenance
    QTest.qWait(50)
    b = page.brackets
    assert page.sync_bar.isHidden() and b.isVisible() and [(s.first, s.last) for s in b.spans] == [(0, 29), (30, 30)]
    left, back = (time.strftime("%d.%m.%y@%H:%M", time.localtime(t)) for t in (now - 7000, now - 100))
    assert b.spans[0].text == f"Changes in absentia from {left} to {back}"
    assert max(map(QFontMetricsF(b._font()).horizontalAdvance, b._lines[0])) < b.height()
    assert size == 11 or len(b._lines[0]) > 1
    bar = page.list.verticalScrollBar()
    assert bar.maximum() > 500
    places = []
    for at in (0, 60, 200, bar.maximum()):
        bar.setValue(at)
        places.append(b.middle(0))
    assert places[0] == places[1] == places[2] == b.height() / 2 and places[3] <= places[0]
    # One entry alone has room for its label, too.
    top, bottom = b._ends(b.spans[1])
    assert bottom - top >= max(map(QFontMetricsF(b._font()).horizontalAdvance, b._lines[1]))
    assert " ".join(wrapped(b.spans[0].text, QFontMetricsF(b._font()), 3)) == b.spans[0].text
    pop.close()
