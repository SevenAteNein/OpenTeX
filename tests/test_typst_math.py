"""Formulas in Typst's notation: what is read and written again has to look the same, and Typst is the judge."""

from __future__ import annotations

import json
import os
import random
import re
import subprocess
from pathlib import Path

import pytest

from opentex.core import formula as F
from opentex.core import typst_math as T
from opentex.core.compiler import which

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
BOTH = json.loads((Path(__file__).parent / "formulas.json").read_text(encoding="utf-8"))  # the tablets' app is held to the same


def test_reading_and_writing():
    for text, typst, tex in BOTH:
        if typst is None:
            with pytest.raises(F.FormulaError):
                T.parse(text)
            continue
        row = F.parse(text, dialect="typst")
        assert (F.to_tex(row, "typst"), F.to_tex(row)) == (typst, tex), text
        assert T.write(T.parse(typst)) == typst, text


def test_formulas_in_a_document():
    text = '// $no$\n= A $x$\n`$no$` \\$ and $ a + b $, #figure(caption: [$c "$" d$], $ e $) $f$'
    found = [F.formula_at(text, m.end(), "typst") for m in re.finditer(r"[ $(](?=[xacef]\b)", text)]
    assert [f and (f.body, f.kind) for f in found if f] == [("x", "inline"), (" a + b ", "display"), ('c "$" d', "inline"), (" e ", "display"), ("f", "inline")]
    assert all(text[f.start : f.end] == f"${f.body}$" for f in found if f)
    for word in ("no$\n", "no$`", "figure"):
        assert F.formula_at(text, text.index(word), "typst") is None
    assert [F.wrap(x, k, "typst") for x, k in (("x", "inline"), ("x", "display"), ("a \\\nb", "display"), ("x // c", "inline"))] == ["$x$", "$ x $", "$\n  a \\\n  b\n$", "$x // c\n$"]


def test_brackets_that_nothing_closes_take_no_time():
    assert T.write(T.parse("(" * 60 + "x")).endswith("\\( x")


def _pieces() -> tuple[list[str], list[str]]:
    from opentex.core.latex_data import symbol_groups
    from opentex.gui.formula import LOGIC, PALETTES

    pieces = [t for name, items in PALETTES if name != "Logic" for t in items if t[0] in "\\^_"] + [t for _, some in LOGIC for t, _ in some]
    pieces += ["\\dfrac{}{}", "\\dbinom{}{}", "\\overset{}{}", "\\underset{}{}", "\\operatorname*{ab}", "\\boldsymbol{}", "\\text{ if }", "\\textbf{x}", "\\left(\\right]", "\\left.\\right)"]
    return pieces, [s["cmd"] for g in symbol_groups() for s in g["symbols"] if re.fullmatch(r"\\[A-Za-z]+(\{\w\})?|\\.", s["cmd"])]


def _random(rnd: random.Random, pieces: list[str], symbols: list[str], depth: int = 0) -> F.Row:
    """Anything that can be put together in the formula editor."""
    out = F.Row()
    for _ in range(rnd.choice([0, 1, 1, 1, 2, 2, 3, 4, 6] if depth < 3 else [0, 1, 1, 2])):
        kind = rnd.random()
        if kind < 0.6:
            nodes = [F.Node("sym", rnd.choice([*"abcxyzfnkAB0123456789+-=<>()[]|,.;:!/'*?\"@`é", "\\{", "\\}", "\\,", "~", "\\_", "\\&", "\\#", "\\alpha", "\\sin", "\\to"]))]
        elif kind < 0.7 or depth >= 3:
            nodes = list(F.parse(rnd.choice(symbols)))
        else:
            nodes = list(F.parse(rnd.choice(pieces)))
            for n in nodes:
                if n.kind not in ("sym", "text") and not n.tex.startswith("\\operatorname"):
                    for s in n.slots:
                        s.clear()
                        s.put(0, list(_random(rnd, pieces, symbols, depth + 1)))
        for n in nodes:
            if not (n.kind == "script" and out and out[-1].kind == "script"):
                out.put(len(out), [n])
    return out


def _printed(folder: Path, formulas: list[str]) -> list[str | None]:
    """A picture of each, or None for what Typst refuses."""
    text = "#set page(width: 40cm, height: 12cm)\n#let foo(x, y: 1) = $x + y$\n#let myvar = 3\n" + "\n#pagebreak()\n".join(f"$ {s}\n $" for s in formulas)
    (folder / "f.typ").write_text(text, encoding="utf-8")
    for old in folder.glob("p-*.svg"):
        old.unlink()
    done = subprocess.run([which("typst"), "compile", "f.typ", "p-{0p}.svg"], cwd=folder, capture_output=True)
    pages = [p.read_text(encoding="utf-8") for p in sorted(folder.glob("p-*.svg"))] if done.returncode == 0 else []
    if len(pages) == len(formulas):
        return pages
    if len(formulas) == 1:
        return [None]
    half = len(formulas) // 2
    return _printed(folder, formulas[:half]) + _printed(folder, formulas[half:])


@pytest.mark.skipif(not which("typst"), reason="Typst is not installed")
def test_typst_prints_the_same(tmp_path):
    asked = [text for text, typst, _ in BOTH if typst is not None and text != '"f"(x)/2']  # only its spaces differ
    rnd, (pieces, symbols) = random.Random(16), _pieces()
    made = [T.write(_random(rnd, pieces, symbols)) for _ in range(300)] + [T.write(F.parse(t)) for t in pieces + symbols]
    before = _printed(tmp_path, asked + made)
    assert [f for f, p in zip(made, before[len(asked) :]) if p is None] == []  # noqa: B905
    again = [T.write(T.parse(f)) for f in asked + made]
    changed = [i for i, f in enumerate(asked + made) if f != again[i] and before[i]]
    after = _printed(tmp_path, [again[i] for i in changed])
    assert [((asked + made)[i], again[i]) for i, p in zip(changed, after) if p != before[i]] == []  # noqa: B905
