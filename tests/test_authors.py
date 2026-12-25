"""Who wrote a document, in the commands of each journal, in LaTeX's plain form, and in other formats."""

from __future__ import annotations

from pathlib import Path

import pytest

from opentex.core import authors, dialects, rewrite

TEMPLATES = Path(authors.__file__).parent.parent / "data" / "templates"
JOURNALS = sorted(p.name for p in TEMPLATES.glob("journal-*") if p.name != "journal-ieee")


def read(tex: str, kind: str = "article") -> list[authors.Author]:
    return authors.read(f"\\documentclass{{{kind}}}\n{tex}\n\\begin{{document}}\nWords.\n\\end{{document}}\n")[0]


def template(name: str) -> str:
    return (TEMPLATES / name / "files" / "main.tex").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", JOURNALS)
def test_every_journal(name):
    people, _, _ = authors.read(template(name))
    assert [a.name for a in people] == ["Ada Example", "Ben Sample"]
    first, second = (" ".join(a.lines) for a in people)
    assert "Example University" in first and "Sample College" in second
    assert "Sample College" not in first and "Example University" not in second
    said = [*people[0].mails, *people[0].notes]
    assert name == "journal-nature" or any("ada@example.edu" in x for x in said)  # Nature's has none
    assert "\\" not in first + second


def test_ieee():
    ana, wei = authors.read(template("ieee"))[0]
    assert (ana.name, ana.lines, ana.mails) == ("Ana Souza", ["Department of Electrical Engineering", "Example University", "Lisbon, Portugal"], ["ana.souza@example.edu"])
    assert wei.name == "Wei Zhang"
    ada, ben = authors.read(template("journal-ieee"))[0]
    assert (ada.name, ben.name) == ("Ada~Example", "Ben~Sample") and "Example University" in ada.notes[0]


def test_what_belongs_to_whom():
    shared = "\\author{A}\n\\author{B}\n\\affiliation{Shared}\n\\author{C}\n\\affiliation{Own}"
    assert [a.lines for a in read(shared, "revtex4-2")] == [["Shared"], ["Shared"], ["Own"]]
    assert [a.lines for a in read(shared)] == [[], ["Shared"], ["Own"]]
    assert [a.lines for a in read("\\author{A\\inst{1,2} \\and B\\inst{2}}\\institute{X \\and Y}")] == [["X", "Y"], ["Y"]]
    assert [a.name for a in read("\\author{Smith and Sons}\\address{Here}")] == ["Smith and Sons"]
    assert read("\\author[0000-0002-1825-0097]{Ada}\\affiliation{Uni}")[0].orcid == "0000-0002-1825-0097"
    assert read("\\author{A$^{\\dagger}$}\\address{Here}")[0].name == "A\\textsuperscript{$\\dagger$}"  # nothing says what it means


def test_plain_form():
    def plain(tex: str) -> str:
        return authors.plain(f"\\documentclass{{article}}\n{tex}\n\\begin{{document}}\n")[0].split("\n", 1)[1]

    assert plain("\\author{A}\n% \\affiliation{Old}\n\\affiliation{New}") == "\\author{A \\\\ New}\n% \\affiliation{Old}\n\\begin{document}\n"
    for same in ("\\author{A \\and B}", "\\author{A \\\\ Uni \\and B\\thanks{Hi}}", "\\newcommand{\\address}[1]{#1}\n\\author{A}\\address{B}"):
        assert plain(same) == same + "\n\\begin{document}\n"
    made = plain("\\author{J\\\"org M\\\"uller, Jr.}\\email{joerg_m@example.org}\\address{K\\\"oln}")
    assert made.startswith("\\author{J\\\"org M\\\"uller, Jr. \\\\ K\\\"oln \\\\ \\href{mailto:joerg_m@example.org}{\\texttt{joerg\\_m@example.org}}}\n")
    body = "\\author{A}\n\\begin{document}\n\\section{X}\nWrite \\email{a@example.org}."
    assert "Write \\email{a@example.org}." in plain(body)


def test_what_else_is_said():
    tex = rewrite.who(template("journal-ams"))
    assert "\\maketitle\n\n\\textbf{2020 Mathematics Subject Classification:} Primary 62F10; Secondary 65C05" in tex and "\\subjclass" not in tex
    assert "\\textbf{Editor:} Name of the Editor" in rewrite.who(template("journal-jmlr"))


@pytest.mark.parametrize("name", ["ieee", *JOURNALS])
@pytest.mark.parametrize("fmt", ["latex", "amslatex", "revtex"])
def test_through_classes(name, fmt):
    """The same people come out of another class as went in."""
    tex = template(name)
    if dialects.fits(tex, fmt):
        return
    before, after = authors.read(tex)[0], authors.read(dialects.changed_class(tex, fmt))[0]
    assert [a.name for a in after] == [a.name for a in before]
    assert [", ".join(a.lines) for a in after] == [", ".join(a.lines) for a in before]
    assert [a.mails for a in after] == [a.mails for a in before]
    assert "\\subjclass" not in dialects.changed_class(tex, fmt) or fmt == "amslatex"
