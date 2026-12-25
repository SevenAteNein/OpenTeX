"""Where the lines of a Typst document are in its PDF."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from opentex.core import places, synctex
from opentex.core.compiler import Compiler, compile_project, which
from opentex.core.project import Project

HERE = Path(__file__).parent
typst = pytest.mark.skipif(not which("typst"), reason="Typst is not installed")

MAIN = """#import "lib.typ": boxed
#set page(paper: "a5")
#set heading(numbering: "1.1")
#outline()
= Beginning
First words of a paragraph, which is long enough to be printed on several lines, as many are; here come more of its words.
Another line of source in the same paragraph.
#boxed[
  Inside a box
]
#figure(table(columns: 1, [Cell]), caption: [
  Written below
])
#pagebreak()
#include "parts/two.typ"
Afterwards
"""
LIB = "#let boxed(text) = block(inset: 5pt)[#text]\n"
TWO = "= Second part\n\nIts only paragraph.\n"


def _project(tmp_path, main=MAIN) -> Project:
    (tmp_path / "parts").mkdir()
    (tmp_path / "main.typ").write_text(main, encoding="utf-8")
    (tmp_path / "lib.typ").write_text(LIB, encoding="utf-8")
    (tmp_path / "parts" / "two.typ").write_text(TWO, encoding="utf-8")
    p = Project(tmp_path)
    p.meta.main, p.meta.format = "main.typ", "typst"
    p.save_meta()
    return p


def test_the_marks_and_what_is_written():
    """The same file is what the tablets' version is held to."""
    for case in json.loads((HERE / "marks.json").read_text(encoding="utf-8")):
        if "found" in case:
            marks = [places.Mark(*m) for m in case["marks"]]
            assert places.synctex(case["found"], marks, ["main.typ", "parts/a.typ"]) == case["synctex"]
            continue
        marks = []
        assert places.mark(case["text"], 0, marks, case["careful"]) == places.HEAD + case["marked"], case["name"]
        assert [[m.line, m.kind] for m in marks] == case["marks"]


def test_the_text_itself_stays():
    for case in json.loads((HERE / "marks.json").read_text(encoding="utf-8")):
        if "text" in case:
            bare = places.re.sub(r"#opentex-(?:at|start|end|head)\(\d+\);", "", case["marked"])
            assert bare == case["text"], case["name"]


@typst
def test_from_the_source_to_the_pdf_and_back(tmp_path):
    p = _project(tmp_path)
    before = {f: (p.root / f).read_bytes() for f in p.files()}
    res = compile_project(p)
    assert res.ok and res.synctex == p.synctex_path(), res.output
    assert {f: (p.root / f).read_bytes() for f in p.files()} == before
    assert b"opentex-at" not in res.pdf.read_bytes()
    data = synctex.load_synctex(res.synctex)
    lines = MAIN.split("\n")
    below = 0.0
    for start in ("= Beginning", "First words", "Another line", "  Inside", "  Written"):
        at = next(k for k, x in enumerate(lines) if x.startswith(start)) + 1
        boxes = synctex.forward(data, "main.typ", at)
        assert boxes and {(b.page, b.line) for b in boxes} == {(1, at)}, start
        assert boxes[-1].y >= below, start  # a printed line may have two of the source
        below = boxes[-1].y
        b = boxes[-1]
        assert synctex.inverse(data, 1, b.x + b.width / 2, b.y + b.height / 2) == ("main.typ", at)
    assert len(synctex.forward(data, "main.typ", 6)) > 1  # each printed line of it
    assert [b.page for b in synctex.forward(data, "parts/two.typ", 3)] == [2]
    b = synctex.forward(data, "parts/two.typ", 1)[0]
    assert synctex.inverse(data, 2, b.x + 5, b.y + 5) == ("parts/two.typ", 1)


@typst
def test_documents_that_look_into_their_contents(tmp_path):
    strict = '#show heading: it => { assert(it.body.has("text")); it }\n= One\nWords here.\n'
    res = compile_project(_project(tmp_path, strict))
    assert res.ok and res.synctex, res.output
    assert synctex.forward(synctex.load_synctex(res.synctex), "main.typ", 3)[0].line == 3


@typst
def test_no_places_are_better_than_wrong_ones(tmp_path, monkeypatch):
    p = _project(tmp_path)
    assert compile_project(p).synctex
    (p.root / "main.typ").write_text("= One\n#nothing\n", encoding="utf-8")
    res = compile_project(p)
    assert not res.ok and p.synctex_path().is_file()  # that PDF is still there, and so are its places
    monkeypatch.setattr(places.Finder, "_ask", lambda self, careful: 1 / 0)
    (p.root / "main.typ").write_text("= One\n", encoding="utf-8")
    res = compile_project(p)
    assert res.ok and res.synctex is None and not p.synctex_path().exists()


@typst
def test_what_never_ends_is_stopped(tmp_path, monkeypatch):
    p = _project(tmp_path)
    monkeypatch.setattr(places.Finder, "_ask", lambda self, careful: time.sleep(60))
    c = Compiler(p, permits=set())
    places.threading.Timer(1.5, c.cancel).start()
    t0 = time.time()
    c.run()
    assert time.time() - t0 < 8


@typst
def test_scrolling_together(tmp_path):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    text = "".join(f"= Part {n}\n" + "".join(f"Paragraph {k} of part {n} says something.\n\n" for k in range(12)) for n in range(1, 13))
    p = _project(tmp_path, text)
    compile_project(p)
    w = MainWindow(Settings(projects_dir=str(tmp_path / "all"), auto_compile=False), app)
    w.resize(1300, 800)
    w.show()
    w.open_project(str(p.root))
    ws = w.workspace
    app.processEvents()
    try:
        ws.set_layout(2)
        QTest.qWait(600)
        ed = ws.current_editor()
        assert ws._syncdata and ws.linked._map("main.typ", ed)
        bar, pdf = ed.verticalScrollBar(), ws.pdf.scroll.verticalScrollBar()
        bar.setValue(bar.maximum() // 2)
        QTest.qWait(900)
        middle = pdf.value()
        assert 0.3 < middle / pdf.maximum() < 0.7
        page, _x, y = ws.pdf.point_at(ws.LINK_FRACTION)
        line = synctex.inverse(ws._syncdata, page, 100, y)[1]
        assert abs(line - ed.position_at_fraction(ws.LINK_FRACTION)) < 4
        pdf.setValue(pdf.maximum())
        QTest.qWait(900)
        assert bar.value() > bar.maximum() * 0.85
        # The word at the cursor, marked in the PDF
        ws.position.set_on(True)
        cur = ed.textCursor()
        cur.setPosition(text.index("Paragraph 7 of part 9") + len("Paragraph 7 of "))
        ed.setTextCursor(cur)
        QTest.qWait(300)
        strong = [m for pg in ws.pdf.pages for m in pg.marks if m.strong]
        assert len(strong) == 1
    finally:
        w.close()
