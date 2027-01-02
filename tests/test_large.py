"""Documents that are far longer, deeper, or stranger than anybody would write"""

import os
import random
import re
import sys
import threading
import time

import pytest

from opentex.core import asciimath, comments, compiler, formula, latex, logparser, ot, overleaf, rewrite, tree, typst_math
from opentex.core.calm import calm, spans
from opentex.core.project import Project, create_project, walk

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# What is opened again and again and never closed, and what is merely long
STRANGE = [
    "\\section{", "\\cite{", "\\label[", "\\documentclass[", "\\begin{verbatim}", "\\[", "\\(", "$", "{", "}", "[", "{}", "/*", "@article{k, a = ", '"', "<a",
    " ", "\n", "x", "\\", "%", "\\verb|", "\\usepackage[a", "\\begin{frame}\n", "\\begin{equation}", "\\textbf{a ", "\\thanks{", "&", "\\\\",
]  # fmt: skip
READERS = [
    latex.mask_latex, latex.analyze_latex, latex.count_words, latex.lint_latex, latex.parse_bibtex, logparser.parse_latex_log, overleaf.missing,
    rewrite.slides, tree.prepare_latex, tree.low_quotes, tree.lists_for_texmacs, tree.clean_texmacs, tree.prepare_typst,
]  # fmt: skip


@pytest.mark.parametrize("read", READERS, ids=lambda f: f.__name__)
def test_no_text_takes_for_ever(read):
    """Sixteen times as long may take some forty times as long, and not 256 times."""
    for what in STRANGE:
        times = []
        for n in (2_000, 32_000):
            text = (what * n)[:n]
            best = 9.0
            for _ in range(2):
                began = time.perf_counter()
                read(text)
                best = min(best, time.perf_counter() - began)
            times.append(best)
        assert times[1] < 0.15 or times[1] < 60 * times[0], (what, times)


def test_what_is_never_closed_is_kept():
    text = "a \\[ x \\] b\n" + "\\[ y\n" * 50 + "\\begin{verbatim}\n" * 40
    quiet = calm(text)
    assert len(quiet) == len(text) and quiet.startswith("a \\[ x \\] b\n") and "\\[" not in quiet[12:]
    assert tree.low_quotes(text) == text  # and nothing of it is left behind
    assert calm("\\[ y" * 5) == "\\[ y" * 5


def test_spans_as_a_pattern_finds_them():
    rng = random.Random(5)
    opens, both = re.compile(r"\\\[|\$\$"), re.compile(r"\\\[.*?\\\]|\$\$.*?\$\$", re.S)
    for _ in range(2000):
        text = "".join(rng.choice(["\\[", "\\]", "$$", "$", "x", "\n"]) for _ in range(rng.randrange(30)))
        found = spans(text, opens, lambda m: {"\\[": "\\]"}.get(m[0], m[0]))
        assert found == [m.span() for m in both.finditer(text)], text


def test_groups_found_one_by_one_and_all_at_once():
    rng = random.Random(6)
    for _ in range(1000):
        text = "".join(rng.choice(["{", "}", "[", "]", "\\", "x", "\\{"]) for _ in range(rng.randrange(40)))
        groups = latex._Groups(text)
        groups._left = 0
        escaped = {m.end() - 1 for m in re.finditer(r"\\.", text)}  # no command's argument begins there
        for k in set(range(len(text))) - escaped:
            for o, c in ("{}", "[]"):
                assert groups.end(k, o, c) == latex._read_group(text, k, o, c), (text, k)


def test_what_two_texts_have_in_common():
    rng = random.Random(7)
    for _ in range(500):
        a = "".join(rng.choice("ab") for _ in range(rng.choice([0, 3, 50, 70_000])))
        i = rng.randint(0, len(a))
        b = a[:i] + rng.choice(["", "a", "xyz"]) + a[i + rng.randint(0, 2) :]
        start, end = ot.alike(a, b)
        most = min(len(a), len(b))
        assert a[:start] == b[:start] and (start == most or a[start] != b[start])
        assert a[len(a) - end :] == b[len(b) - end :] and start + end <= most
        op = ot.diff(a, b)
        assert (ot.apply(op, a) if op else a) == b


def test_braces_within_braces():
    """A thousand levels are too many for the formula tools. They say so, or leave it as it is, and do not break."""
    deep = "{" * 5000 + "x" + "}" * 5000
    formula.parse(deep)
    formula.parse(deep, lines=True)
    asciimath.from_tex(deep)
    typst_math.parse("(" * 5000 + "x" + ")" * 5000)
    typst_math.parse("[" * 5000)


def test_log_in_one_line():
    log = "(./main.tex " + "(./part.tex) [1] " * 50_000 + "\n! Undefined control sequence.\nl.7 \\foo\n"
    assert logparser.parse_latex_log(log, ["main.tex", "part.tex"], "main.tex")[0].line == 7
    assert logparser.unwrap_log_lines(("x" * 79 + "\n") * 3 + "y") == ["x" * 237 + "y"]


def test_passage_far_away():
    text = "the " + "x" * 10_000 + " the"
    assert comments.locate(text, 5_000, "the", 2000) is None
    assert comments.locate(text, 9_000, "the", 2000) == (10_005, 10_008)
    assert comments.locate(text, 9_000, "the") == (10_005, 10_008)
    assert comments.locate(text, 0, "the", 2000) == (0, 3)


def test_folders(tmp_path):
    deep = tmp_path
    for i in range(40):
        deep = deep / f"d{i}"
    deep.mkdir(parents=True)
    for p in (deep / "x.tex", tmp_path / "ß b'c%.tex", tmp_path / ".git" / "no.tex", tmp_path / "a" / "b.tex"):
        p.parent.mkdir(exist_ok=True)
        p.write_text("x", encoding="utf-8")
    want = {"ß b'c%.tex", "a/b.tex", "/".join(f"d{i}" for i in range(40)) + "/x.tex"}
    if hasattr(os, "symlink") and os.name != "nt":
        os.symlink(tmp_path, tmp_path / "loop")
        os.symlink(tmp_path / "nowhere", tmp_path / "dangling.tex")
    assert set(walk(tmp_path)) == want


CHILD = "import sys\nwhile True: {}"
PARENT = "import subprocess, sys\nsubprocess.run([sys.executable, '-c', sys.argv[1]])"  # as latexmk does with TeX


@pytest.mark.parametrize("does", ["pass", "print('and on')"])
def test_stop_ends_what_was_started_by_what_was_started(tmp_path, monkeypatch, does):
    p = create_project(tmp_path, "Endless", "article")
    monkeypatch.setattr(compiler, "MOST_LINES", 10**9)
    c = compiler.Compiler(p, permits=set(), timeout=60)
    threading.Timer(1.0, c.cancel).start()
    began = time.monotonic()
    c._run([sys.executable, "-c", PARENT, CHILD.format(does)], p.root)
    assert time.monotonic() - began < 20


def test_a_document_without_an_end_is_stopped(tmp_path, monkeypatch):
    p = create_project(tmp_path, "Endless", "article")
    monkeypatch.setattr(compiler, "MOST_LINES", 2000)
    c = compiler.Compiler(p, permits=set(), timeout=60)
    c._run([sys.executable, "-c", PARENT, CHILD.format("print('and on')")], p.root)
    assert len(c._output) < 2010 and [d.code for d in c._notes] == ["endless"]


def test_an_endless_log_is_read_at_both_ends(tmp_path, monkeypatch):
    p = create_project(tmp_path, "Log", "article")
    monkeypatch.setattr(compiler, "MOST_LOG", 100)
    (p.root / "x.log").write_text("begin" + "x" * 1000 + "end", encoding="utf-8")
    said = compiler.Compiler(p, permits=set())._read(p.root / "x.log")
    assert said.startswith("begin") and said.endswith("end") and len(said) < 120


def test_what_compiling_looks_for_is_found_quickly():
    """Each of these took seconds to hours: it read the rest of the text again from every place where it could have begun."""
    from opentex.core import authors, dialects, drawings, formula, latex, report, roles, tinytex

    n = 100_000
    began = time.monotonic()
    for t in ("\n" * n, " \n" * n, " " * n, "a" * n, "#" * n, "/*" * n, "\\usepackage{" * (n // 12), "\\usepackage[" * (n // 12), "\\[" * n, ", " * (n // 10)):
        for rx in (compiler.RX_CHUNK, compiler.RX_SAGETEX, compiler.RX_PYTHONTEX, dialects._LOADED, tinytex._USES, roles._UNKNOWN):
            rx.search(t)
        latex._BIB_NAME.match(t)
        roles._TYPST_COMMENT.sub("", t)
        drawings.find(t)
        formula.formula_at(t, len(t) // 2)
        report.scrub(t)
        authors._clean(t)
    assert time.monotonic() - began < 30
    assert compiler.RX_CHUNK.search("a\n\n  <<x>>=\n")
    assert formula.formula_at("a \\[" + "\\[" * 50 + " x^2 $b$", 110).body == "b"


# ── in the window ──


@pytest.fixture(scope="module")
def app():
    return pytest.importorskip("PySide6.QtWidgets").QApplication.instance() or pytest.importorskip("PySide6.QtWidgets").QApplication([])


def until(cond, ms=20_000):
    from PySide6.QtCore import QEventLoop, QTimer

    for _ in range(ms // 10):
        if cond():
            return True
        loop = QEventLoop()
        QTimer.singleShot(10, loop.quit)
        loop.exec()
    return cond()


@pytest.fixture
def colours(app):
    from opentex.gui.theme import apply_theme

    return apply_theme(app, "opentex", "dark")


def _colours_of(ed) -> list:
    out, block = [], ed.document().begin()
    while block.isValid():
        out.append((block.userState(), [(f.start, f.length, f.format.foreground().color().name()) for f in block.layout().formats()]))
        block = block.next()
    return out


def test_colours_come_bit_by_bit_and_are_the_same(colours):
    from PySide6.QtGui import QTextCursor

    from opentex.gui.editor import CodeEditor, LatexHighlighter

    text = "\\section{A} $x$ % no\n\\begin{verbatim}\n\\no{1}\n\\end{verbatim}\n\\[ a\n+ b \\]\n" * 1500
    slow, quick = CodeEditor(colours), CodeEditor(colours)
    slow.highlighter.AT_ONCE = 1e9
    slow.setPlainText(text)
    quick.setPlainText(text)
    changed = []
    quick.textChanged.connect(lambda: changed.append(1))
    assert until(lambda: not quick.highlighter.waiting())
    assert isinstance(quick.highlighter, LatexHighlighter) and _colours_of(slow) == _colours_of(quick)
    assert not changed and not quick.document().isUndoAvailable()  # colours are no change of the text
    for ed in (slow, quick):  # everything after it is a comment now
        cur = QTextCursor(ed.document())
        cur.insertText("\\begin{comment}\n")
    assert until(lambda: not quick.highlighter.waiting()) and _colours_of(slow) == _colours_of(quick)
    assert len(quick.steps.undoable()) == 1


def test_steps_keep_up_with_a_long_text(colours):
    from PySide6.QtGui import QTextCursor

    from opentex.gui.editor import CodeEditor

    rng = random.Random(8)
    for first in ("x" * 150_000, "𝔸 " + "x" * 150_000):
        ed = CodeEditor(colours)
        ed.setPlainText(first)
        for _ in range(60):
            cur = QTextCursor(ed.document())
            at = rng.randrange(1000)
            cur.setPosition(at)
            cur.setPosition(at + rng.choice([0, 0, 5]), QTextCursor.KeepAnchor)
            cur.insertText(rng.choice(["a", "b\nc", "𝔸", "", "\u00a0"]))
            if rng.random() < 0.2:
                ed.undo()
            assert ed.steps._was == ed.document().toRawText()


def test_replacing_in_thousands_of_places(colours, monkeypatch):
    from PySide6.QtGui import QTextCursor

    from opentex.gui import editor
    from opentex.gui.editor import CodeEditor

    for what, new in (("a b\n", "xyz"), ("a 𝔸\n", ""), ("a b\n", "𝔸")):
        ed = CodeEditor(colours)
        ed.setPlainText(what * 5000)
        cur = ed.textCursor()
        cur.setPosition(ed.document().findBlockByNumber(3000).position() + 2)
        ed.setTextCursor(cur)
        every = len(what)
        ed.change([(every * i, every * i + 1, new) for i in range(5000)])
        assert ed.text() == what.replace("a", new) * 5000
        caret = ed.textCursor()
        assert caret.blockNumber() == 3000
        caret.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
        assert caret.selectedText() == what.strip()[2:]
        ed.undo()
        assert ed.text() == what * 5000
    # Comments stay with their passages, and it is the same as one by one.
    rng = random.Random(9)
    for _ in range(40):
        text = "".join(rng.choice("aaab𝔸 \n") for _ in range(900))
        edits = [(i, i + 1, rng.choice(["", "xy", "𝔸"])) for i, c in enumerate(text) if c == "a"]
        marks = [(str(k), a, a + 7, "tip") for k, a in enumerate(rng.sample(range(890), 3))]
        caret, seen = rng.randrange(900), []
        for at_once in (True, False):
            ed = CodeEditor(colours)
            ed.setPlainText(text)
            ed.set_marks(marks)
            cur = ed.textCursor()
            cur.setPosition(caret)
            ed.setTextCursor(cur)
            if at_once:
                assert len(edits) > editor.SEVERAL
                ed.change(edits)
            else:
                with monkeypatch.context() as m:
                    m.setattr(editor, "SEVERAL", 10**9)
                    ed.change(edits)
            seen.append((ed.text(), ed.marks(), ed.caret()))
        assert seen[0] == seen[1]
    ed = CodeEditor(colours)
    ed.setPlainText("an old word and an old word")
    ed.set_marks([("i", 3, 11, "tip")])
    ed.change([(3, 6, "new"), (7, 11, "phrase"), (19, 22, "new")])
    assert ed.text() == "an new phrase and an new word" and ed.marks()["i"] == (3, 13)


def test_a_picture_written_as_text(colours):
    from PySide6.QtCore import QMimeData
    from PySide6.QtGui import QTextCursor, QTextOption

    from opentex.gui.editor import CodeEditor

    ed = CodeEditor(colours)
    ed.resize(600, 400)
    ed.show()
    from PySide6.QtCore import qVersion

    for text in ("one\n" + "A" * 2_000_000 + "\ntwo", "\0" * 1_000_000):
        if "\0" in text and qVersion().startswith("5."):
            continue  # it takes no null characters
        began = time.perf_counter()
        ed.setPlainText(text)
        ed.grab()
        assert time.perf_counter() - began < 20  # it took minutes
    ed.setPlainText("words in a line")
    assert ed.wordWrapMode() == QTextOption.WrapAtWordBoundaryOrAnywhere
    QTextCursor(ed.document()).insertText("B" * 30_000)
    assert until(lambda: ed.wordWrapMode() == QTextOption.WrapAnywhere)
    # Pasted, or from somebody else: Qt must not lay it out with the usual way first.
    picture = QMimeData()
    picture.setText("C" * 2_000_000)
    for comes in (lambda: ed.insertFromMimeData(picture), lambda: ed.apply_operation([5, "D" * 2_000_000, len(ed.text()) - 5])):
        ed.setPlainText("words in a line")
        began = time.perf_counter()
        comes()
        ed.grab()
        assert time.perf_counter() - began < 20 and len(ed.text()) > 2_000_000


def test_line_numbers_make_way_for_the_text(colours):
    """Where they left no room at all, Qt needed half a minute for each change of the size."""
    from PySide6.QtWidgets import QApplication

    from opentex.gui.editor import CodeEditor

    ed = CodeEditor(colours)
    ed.set_font_size(40)
    ed.setPlainText("x" * 100_000)
    ed.resize(600, 400)
    ed.show()
    assert ed.gutter.width() > 50
    for width in (130, 110, 90):
        ed.resize(width, 400)
        QApplication.processEvents()
        assert ed.gutter.width() == 0 and ed.viewport().width() > width - 30
    ed.resize(600, 400)
    QApplication.processEvents()
    assert ed.gutter.width() > 50 and ed.viewport().width() < 560


def test_marks_of_a_search_follow_the_view(colours):
    from opentex.gui.editor import CodeEditor

    ed = CodeEditor(colours)
    ed.resize(600, 400)
    ed.setPlainText("a word\n" * 20_000)
    ed.show()
    ed.set_hits([(7 * i + 2, 7 * i + 6) for i in range(20_000)])
    assert len(ed.extraSelections()) < 1000
    ed.verticalScrollBar().setValue(15_000)
    assert until(lambda: any(s.cursor.selectionStart() == 7 * 15_003 + 2 for s in ed.extraSelections()))


def test_a_file_that_cannot_be_shown(app, tmp_path, monkeypatch):
    from opentex.gui import workspace

    p = create_project(tmp_path, "Odd", "article")
    (p.root / "odd.tex").write_text("x", encoding="utf-8")
    w = _window(app, p.root, tmp_path)
    try:
        said = []
        monkeypatch.setattr(w.workspace, "flash", lambda text, *_: said.append(text))
        monkeypatch.setattr(workspace.textfile, "read", lambda *_: (_ for _ in ()).throw(PermissionError(13, "no", "odd.tex")))
        assert w.workspace.open_file("odd.tex") is None and "odd.tex" in said[0]
        assert "odd.tex" not in w.workspace.editors
    finally:
        w.close_project(go_home=False)
        w.close()


def _pdf(path, pages):
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    for i in range(pages):
        doc.new_page().insert_text((72, 72), f"Words of page {i + 1}")
    doc.save(path)
    return path


def test_only_pages_in_view_are_rendered(app, tmp_path):
    from opentex.gui import pdfview

    path = _pdf(tmp_path / "long.pdf", 400)
    view = pdfview.PdfView()
    view.resize(700, 800)
    view.show()
    assert view.load(path)
    until(lambda: False, 400)
    with_picture = lambda: [p.index for p in view.pages if p._img is not None]  # noqa: E731
    assert 1 <= len(with_picture()) <= 6  # it was every page, after each compile
    for n in range(1, 120, 2):
        view.go_to_page(n)
        app.processEvents()
    assert len(with_picture()) <= pdfview.PICTURES + 3
    view.set_zoom(6.0)
    until(lambda: False, 100)
    assert view.container.height() <= pdfview.HIGHEST + 100
    view.go_to_page(400)
    assert view.current_page() == 400
    # A search goes on after the first moment, and does not miss what is at the end.
    view.find(["page 399"])
    assert until(lambda: view.pages[398].hits)
    view.find(["of page"], near=(300, 0))
    assert until(lambda: all(p.hits for p in view.pages)) and [p.index for p in view.pages if any(now for _r, now in p.hits)] == [299]
    view.choose_all()
    said = view.chosen_text()
    assert said.startswith("Words of page 1\n") and said.endswith("Words of page 400") and said.count("\n") == 399


def _window(app, root, tmp_path):
    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow

    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, tex_declined=True, check_updates=False, animations=False), app)
    w.show()
    w.open_project(str(root))
    return w


def test_a_project_of_many_files(app, tmp_path):
    p = create_project(tmp_path, "Many", "article")
    for i in range(600):
        (p.root / f"c{i}.tex").write_text(f"\\section{{Part {i}}}\\label{{l{i}}}\nfour words are here\n", encoding="utf-8")
    w = _window(app, p.root, tmp_path)
    try:
        ws = w.workspace
        assert ws is not None
        ws.refresh_totals()
        assert until(lambda: f"{len(p.files())} files" in ws.totals)
        assert until(lambda: len({n for n, _ in ws._complete("label")} & {f"l{i}" for i in range(600)}) == 600)
    finally:
        w.close_project(go_home=False)
        w.close()


def test_a_long_document_is_analyzed_beside_the_window(app, tmp_path):
    p = create_project(tmp_path, "Long", "article")
    body = "".join(f"\\section{{Part {i}}}\\label{{l{i}}}\n" + "words of text\n" * 40 for i in range(1500))
    (p.root / "main.tex").write_text("\\documentclass{article}\n\\begin{document}\n" + body + "\\end{document}\n", encoding="utf-8")
    w = _window(app, p.root, tmp_path)
    try:
        ws = w.workspace
        ed = ws.open_file("main.tex")
        assert until(lambda: len(ws.outline.entries()) == 1500 and not ws.aside.busy())
        items = ws.outline.entries()
        ed.textCursor().insertText("\n\n")
        line = ws.outline._rows[5][0]
        ws._refresh_analysis()
        assert until(lambda: ws.outline._rows[5][0] == line + 2)
        assert ws.outline.entries()[5] is items[5]  # the same rows, further down
    finally:
        w.close_project(go_home=False)
        w.close()


def test_a_hundred_thousand_lines_while_it_compiles(app, tmp_path):
    from opentex.gui import workspace

    p = create_project(tmp_path, "Loud", "article")
    w = _window(app, p.root, tmp_path)
    try:
        ws = w.workspace
        ws._progress = workspace.Progress()
        ws._worker = worker = workspace._CompileWorker(p, None, set())
        told = []
        worker.spoken.connect(lambda: told.append(1))
        worker.spoken.connect(ws._compile_output)
        for i in range(100_000):
            worker._say(f"line {i}")
        assert len(told) == 1
        assert until(lambda: ws.output.toPlainText().endswith("line 99999"))
        assert ws.output.blockCount() == 20_000 and ws.output.number(0) == 80_001
        worker._say("the last")
        assert until(lambda: ws.output.toPlainText().endswith("the last"))
        ws._worker = None
    finally:
        w.close_project(go_home=False)
        w.close()


def test_a_long_log_of_the_last_time_does_not_hold_up_the_opening(app, tmp_path):
    from PySide6.QtGui import QFont

    from opentex.gui.logview import LONG, LogView

    p = create_project(tmp_path, "Long log", "article")
    pdf = p.pdf_path()
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.write_bytes(b"%PDF-1.4")
    pdf.with_suffix(".log").write_text("".join(f"! Undefined control sequence {i}.\nl.{i} x\n" for i in range(60_000)))
    w = _window(app, p.root, tmp_path)
    try:
        ws = w.workspace
        assert ws._reported is None
        assert until(lambda: ws._reported is not None) and len(ws._problem_items) > 50
    finally:
        w.close_project(go_home=False)
        w.close()
    v = LogView(QFont("Courier"))
    v.show_all("x" * (3 * LONG + 7) + "\nend")
    assert v.blockCount() == 5 and v.toPlainText().replace("\n", "") == "x" * (3 * LONG + 7) + "end"


def test_copying_and_pasting_a_long_text(app, colours):
    from PySide6.QtWidgets import QApplication

    from opentex.gui.editor import CodeEditor

    ed = CodeEditor(colours)
    ed.setPlainText("\\emph{one}\u00a0two  𝔸\n" * 100_000)
    began = time.monotonic()
    ed.selectAll()
    ed.copy()
    copied = QApplication.clipboard().text()
    assert copied == ed.text() and not QApplication.clipboard().mimeData().hasHtml()
    ed.cut()
    assert ed.text() == ""
    ed.paste()
    ed.copy()
    assert ed.text() == copied
    assert time.monotonic() - began < 15


@pytest.mark.parametrize("how", ["delete", "type", "cut", "paste"])
def test_a_selection_from_within_a_long_line_over_many_others(app, colours, how):
    """Qt joined the long line with each of the others, one after the other."""
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent, QTextCursor
    from PySide6.QtWidgets import QApplication

    from opentex.gui.editor import CodeEditor

    text = "first\n" + "B" * 300_000 + "\n" * 40_000 + "the last one"
    ed = CodeEditor(colours)
    ed.setPlainText(text)
    cur = ed.textCursor()
    cur.setPosition(206)
    cur.setPosition(len(text) - 8, QTextCursor.KeepAnchor)
    ed.setTextCursor(cur)
    QApplication.clipboard().setText("QQ")
    press = lambda key, said="": ed.keyPressEvent(QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, said))  # noqa: E731
    began = time.monotonic()
    {"delete": lambda: press(Qt.Key_Delete), "type": lambda: press(Qt.Key_X, "x"), "cut": ed.cut, "paste": ed.paste}[how]()
    assert time.monotonic() - began < 3
    assert ed.text() == text[:206] + {"type": "x", "paste": "QQ"}.get(how, "") + "last one"
    assert QApplication.clipboard().text() == (text[206:-8] if how == "cut" else "QQ")
    while ed.document().isUndoAvailable():
        ed.undo()
    assert ed.text() == text


def test_brackets_of_typst_that_are_never_closed():
    from opentex.core import assets_typst

    began = time.monotonic()
    found = assets_typst.find_assets("#figure(image(\"a.png\"), caption: [A (b]) " + "#figure( [ #table( " * 20_000)
    assert time.monotonic() - began < 10 and found[0].title("#figure(image(\"a.png\"), caption: [A (b]) ")


def test_the_pages_of_the_next_pdf_take_the_place_of_the_old_ones(app):
    """Exchanging thousands of them held up the window for seconds after each compile."""
    pymupdf = pytest.importorskip("pymupdf")
    from opentex.gui.pdfview import PdfView

    def pdf(pages: int, wide: int = 300) -> bytes:
        d = pymupdf.open()
        for _ in range(pages):
            d.new_page(width=wide, height=400)
        return d.tobytes()

    v = PdfView()
    v.fit_width = False
    v.show_data(pdf(5))
    old = list(v.pages)
    old[1].highlights.append(None)
    v.show_data(pdf(7, 200))
    assert v.pages[:5] == old and [p.index for p in v.pages] == list(range(7)) and not old[1].highlights
    assert v.pages[1].size() == v.pages[6].size() == v.pages[1].sizeHint()
    v.show_data(pdf(3))
    assert v.pages == old[:3] and v.vbox.count() == 3
    v.clear()
    assert not v.pages and v.vbox.count() == 0


def test_zooming_renders_only_what_is_seen_then(app):
    pymupdf = pytest.importorskip("pymupdf")
    from opentex.gui.pdfview import PdfView

    d = pymupdf.open()
    for _ in range(200):
        d.new_page(width=300, height=400)
    v = PdfView()
    v.resize(600, 500)
    v.show()
    v.show_data(d.tobytes())
    until = time.monotonic() + 0.3
    while time.monotonic() < until:  # it goes back to where it was scrolled to before
        app.processEvents()
    v.set_zoom(0.2)
    v.scroll.verticalScrollBar().setValue(v.scroll.verticalScrollBar().maximum() // 2)
    for _ in range(5):
        app.processEvents()
    real, rendered = v.renderer.render, []
    v.renderer.render = lambda i, scale: rendered.append(i) or real(i, scale)
    v._ahead.stop()
    at = v.current_page()
    v.set_zoom(5)
    for _ in range(3):
        app.processEvents()
    v._ahead.stop()
    assert len(set(rendered)) <= 4 and abs(v.current_page() - at) <= 3
    v.close()


def test_what_is_put_in_bold_keeps_its_comments(app, colours):
    from PySide6.QtGui import QTextCursor

    from opentex.gui.editor import CodeEditor

    ed = CodeEditor(colours)
    text = "Some \U0001d538 words\nand some more of them"
    ed.setPlainText(text)
    at = text.index("words"), text.index("more")
    ed.set_marks([("one", at[0], at[0] + 5, "a comment"), ("all", 5, at[1], "another")])
    cur = ed.textCursor()
    cur.setPosition(5)
    cur.setPosition(at[1] + 1, QTextCursor.KeepAnchor)  # the letter before counts as two for Qt
    ed.setTextCursor(cur)
    ed.wrap_selection("\\textbf{", "}")
    now = ed.text()
    assert now == text[:5] + "\\textbf{" + text[5 : at[1]] + "}" + text[at[1] :]
    where = ed.marks()
    assert {k: now[a:b] for k, (a, b) in where.items()} == {"one": "words", "all": text[5 : at[1]]}
    assert not ed.textCursor().hasSelection() and ed.textCursor().position() == at[1] + 1 + 9
    ed.undo()
    assert ed.text() == text


def test_what_is_replaced_or_put_in_brackets_keeps_its_comments(app, colours):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent, QTextCursor

    from opentex.gui.editor import CodeEditor

    ed = CodeEditor(colours)
    ed.setPlainText("Some words here")
    ed.set_marks([("one", 5, 10, "a comment")])
    said = lambda: {k: ed.text()[a:b] for k, (a, b) in ed.marks().items()}  # noqa: E731
    cur = ed.textCursor()
    cur.setPosition(5)
    cur.setPosition(10, QTextCursor.KeepAnchor)
    ed.setTextCursor(cur)
    ed.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_BraceLeft, Qt.NoModifier, "{"))
    assert ed.text() == "Some {words} here" and said() == {"one": "words"} and ed.textCursor().position() == 11
    ed.undo()
    assert ed.text() == "Some words here" and said() == {"one": "words"}
    ed.replace_range(5, 10, "others")
    assert ed.text() == "Some others here" and said() == {"one": "others"} and ed.textCursor().position() == 11


@pytest.mark.parametrize("backwards", [False, True])
@pytest.mark.parametrize("behind", ["", "%", "s", "$"])
def test_a_bracket_goes_around_what_is_selected(app, colours, backwards, behind):
    """Selected from right to left, or before a letter, it was replaced by the bracket."""
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent, QTextCursor

    from opentex.gui.editor import CodeEditor

    for pair in ("{}", "()", "[]", "$$"):
        ed = CodeEditor(colours)
        ed.setPlainText("a word" + behind)
        cur = ed.textCursor()
        cur.setPosition(6 if backwards else 2)
        cur.setPosition(2 if backwards else 6, QTextCursor.KeepAnchor)
        ed.setTextCursor(cur)
        ed.keyPressEvent(QKeyEvent(QEvent.KeyPress, 0, Qt.NoModifier, pair[0]))
        assert ed.text() == f"a {pair[0]}word{pair[1]}{behind}"


def test_comments_stay_when_a_file_changes_elsewhere(app, tmp_path):
    """The same word is close by, and the nearer one after the change."""
    from opentex.core.comments import Comments
    from opentex.core.project import create_project
    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow

    text = "word one\nword two\nword three\n"
    p = create_project(tmp_path, "F", "article")
    p.main_path.write_text(text, encoding="utf-8")
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, tex_declined=True, check_updates=False), app)
    w.open_project(str(p.root))
    ws = w.workspace
    ed, rel, at = ws.current_editor(), p.meta.main, text.index("word two")
    ws.comments.apply(Comments.add(rel, at, at + 4, "word", "Me", "a comment"))
    ws._place_comments(ed)
    on = lambda: [ed.text()[a : b + 4] for a, b in ed.marks().values()]  # noqa: E731
    assert on() == ["word two"]
    p.main_path.write_text("A new line before it\n" + text.replace("one", "one, and more of it"), encoding="utf-8")
    ws.reload_from_disk()
    assert on() == ["word two"]
    ws.add_to_file(rel, lambda old: "First of all\n" + old, ws._me())
    assert ed.text().startswith("First of all\nA new line") and on() == ["word two"]
    w.close_project()
    w.close()


def test_what_threads_say_arrives_or_is_forgotten(app):
    """A thread that spoke for a window which was being deleted just then took the app along."""
    import threading

    from PySide6.QtCore import QObject, Signal

    from opentex.gui.post import tell

    class Window(QObject):
        said = Signal(int)

    here, heard, threads = Window(), [], []
    here.said.connect(heard.append)
    nested = Window()
    nested.said.connect(lambda n: app.processEvents())  # as a dialog does
    for n in range(40):
        gone = Window()
        gone.said.connect(lambda n: heard.append("gone"))
        t = threading.Thread(target=lambda gone=gone, n=n: [tell(who, "said", n) for who in (gone, nested, here)])
        t.start()
        threads.append(t)
        gone.deleteLater()
        app.sendPostedEvents(gone, 52)  # DeferredDelete
        del gone
    for t in threads:
        t.join()
    until = time.monotonic() + 5
    while len([n for n in heard if n != "gone"]) < 40 and time.monotonic() < until:
        app.processEvents()
    assert sorted(n for n in heard if n != "gone") == list(range(40))


@pytest.mark.skipif(sys.platform == "win32", reason="needs a shell")
def test_stop_while_a_program_is_just_being_started(tmp_path, monkeypatch):
    """There was nothing to stop yet, and then it ran on to its end."""
    import subprocess

    from opentex.core import compiler
    from opentex.core.project import create_project

    c = compiler.Compiler(create_project(tmp_path, "P", "article"), permits=set())
    real = subprocess.Popen

    def popen(*args, **kwargs):
        p = real(*args, **kwargs)
        c.cancel()  # before the compiler knows of it
        return p

    monkeypatch.setattr(compiler.subprocess, "Popen", popen)
    began = time.monotonic()
    c._run(["sleep", "20"], tmp_path)
    assert time.monotonic() - began < 5


def test_a_project_closed_while_a_compile_does_not_end(app, tmp_path, monkeypatch):
    """Its thread was deleted while it ran, and the app was gone."""
    import threading

    from opentex.core.project import create_project
    from opentex.core.settings import Settings
    from opentex.gui import workspace
    from opentex.gui.app import MainWindow

    go_on, done = threading.Event(), threading.Event()

    def run(self):
        go_on.wait(20)
        done.set()
        return workspace.CompileResult(True, "latexmk")

    monkeypatch.setattr(workspace.Compiler, "run", run)
    p = create_project(tmp_path, "F", "article")
    w = MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, tex_declined=True, check_updates=False), app)
    w.open_project(str(p.root))
    w.workspace.compile()
    app.processEvents()
    w.close_project()
    for _ in range(20):
        app.processEvents()
    (thread, _worker), *_ = workspace._late
    assert thread.isRunning()
    go_on.set()
    assert thread.wait(5000) and done.is_set()
    app.processEvents()
    w.close()


def test_thousands_of_comments(app, colours):
    from opentex.core.comments import Comment
    from opentex.gui import notes_panel

    panel = notes_panel.NotesPanel(colours)
    all_ = [Comment(f"id{i}", "main.tex", i, i + 1, "q", "me", f"said {i}", 1.0) for i in range(3000)]
    panel.entries = lambda: [(c, f"line {c.start}") for c in all_]
    panel.refresh()
    assert len(panel.cards) == notes_panel.CARDS
    card = panel.cards["id3"]
    all_[5].text = "something else"
    panel.refresh()
    assert panel.cards["id3"] is card
    panel.activate("id2500")
    assert "id2500" in panel.cards and "id3" not in panel.cards
    panel._further(True)
    assert "id2400" in panel.cards
    all_[:] = all_[:2]
    panel.refresh()
    assert set(panel.cards) == {"id0", "id1"}


def test_the_encoding_is_read_again_when_the_main_document_changes(tmp_path):
    p = create_project(tmp_path, "Enc", "article")
    p = Project(p.root)
    before = p.encoding()
    main = p.main_path
    main.write_text("\\documentclass{article}\n\\usepackage[latin1]{inputenc}\n\\begin{document}x\\end{document}\n", encoding="utf-8")
    assert p.encoding() != before or "latin" in p.encoding().lower() or "8859" in p.encoding()
