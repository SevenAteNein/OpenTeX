"""Counting the words of a TeXmacs document, as `latex.count_words` does it for LaTeX."""

from __future__ import annotations

import re

from .latex import WordCount

TOKEN = re.compile(
    r"\\<(?P<symbol>[^<>\\]*)\\>|\\(?P<escaped>[^\n])|<#[0-9A-Fa-f\s]*>|</[^<>]*>(?P<end>)"
    r"|<(?P<block>\\|\|)?(?P<name>(?:[^<>|\\]|\\.)*)(?=[|>])|(?P<bar>\|)|(?P<close>>)|(?P<text>[^<>|\\]+)"
)
INLINE = {"math"}
DISPLAY = {"equation", "equation*", "eqnarray", "eqnarray*", "align", "align*", "gather", "gather*", "multline", "multline*",
           "flalign", "flalign*", "alignat", "alignat*", "math-display"}  # fmt: skip
HEADINGS = {f"{x}{star}" for x in ("part", "chapter", "section", "subsection", "subsubsection", "paragraph") for star in ("", "*")}
FLOATS = {"big-figure", "big-table", "small-figure", "small-table"}
# No words of the text: what is set, what is made by itself, and what refers to something.
SILENT = {"TeXmacs", "style", "initial", "references", "auxiliary", "attachments", "project", "hide-preamble", "preamble", "associate", "assign",
          "provide", "macro", "drd-props", "use-package", "use-module", "label", "reference", "pageref", "eqref", "smart-ref", "image", "graphics",
          "vspace", "vspace*", "hspace", "hspace*", "space", "cwith", "twith", "bibliography", "bibliography*", "bib-list", "table-of-contents",
          "the-index", "the-glossary", "list-of-figures", "list-of-tables", "index", "subindex", "subsubindex", "glossary", "tag", "value", "date",
          "include", "slink", "verbatim-code", "verbatim", "code", "program", "session", "script-input", "script-output",
          "nocite", "write", "set-binding", "new-counter", "minipage-width"}  # fmt: skip
LAST = {"with", "style-with", "color", "minipage", "font-magnify"}  # settings, then the text
FIRST = {"hlink", "href", "action", "resize", "move", "clipped"}  # the text, then where it leads or how it is placed
WITHIN = {"with", "em", "strong", "underline", "strike-through", "hlink", "rsup", "rsub"}  # may be a part of a word
# In TeXmacs' own encoding (that of TeX's Cork fonts), most of these are letters, such as the ő of Erdős. Which one does not matter here.
CORK = {**{i: "x" for i in range(0x80, 0xBD)}, 0x9F: " ", 0xBD: " ", 0xBE: " ", 0xBF: " ", 0xD7: "x", 0xF7: "x"}
WORD = re.compile(r"[^\W\d_][\w'’-]*|\d+(?:[.,]\d+)*")


def _said(name: str, parts: list[str]) -> str:
    if not parts or name in SILENT or name in INLINE or name in DISPLAY or name.startswith("cite") or name.endswith(("-code", "-comment")):
        return " "
    if name in LAST:
        return parts[-1]
    if name in FIRST:
        return parts[0]
    return " ".join(parts)


def text_of(tm: str, count: WordCount | None = None) -> str:
    """What one reads in it, without formulas."""
    # An element that is open: its name, what it says so far, and whether its text follows after its head
    # (<\\name|…> … </name>).
    open_: list[tuple[str, list[str], bool]] = [("", [""], False)]
    head = False  # within that head
    heads: list[bool] = []

    def close() -> None:
        nonlocal head
        name, parts, _ = open_.pop()
        head = heads.pop()
        if count:
            count.math_inline += name in INLINE
            count.math_display += name in DISPLAY
            count.headers += name in HEADINGS
            count.floats += name in FLOATS
        around = "" if name in WITHIN else " "
        if to := open_[-1][1]:
            to[-1] += around + _said(name, parts) + around

    for m in TOKEN.finditer(tm):
        kind = m.lastgroup
        parts = open_[-1][1]
        if m["name"] is not None:
            if m["block"] == "|" and len(open_) > 1:  # <|name>: another part of the same block
                parts.append("")
                head = True
                continue
            heads.append(head)
            open_.append((m["name"].replace("\\", ""), [], bool(m["block"])))
            head = True
        elif kind == "bar":
            if head:
                parts.append("")
        elif kind == "close":
            if head and open_[-1][2]:
                parts.append("")
                head = False
            elif len(open_) > 1:
                close()
        elif m["end"] is not None:
            if len(open_) > 1:
                close()
        elif not parts:
            continue
        elif m["symbol"] is not None:
            code = m["symbol"]
            parts[-1] += chr(int(code[1:], 16)) if re.fullmatch(r"#[0-9A-Fa-f]{1,5}", code) else " "
        elif m["escaped"] is not None:
            parts[-1] += {";": ""}.get(m["escaped"], m["escaped"])
        elif m["text"]:
            parts[-1] += m["text"]
    while len(open_) > 1:
        close()
    return open_[0][1][0]


def count_texmacs(tm: bytes) -> WordCount:
    wc = WordCount()
    words = WORD.findall(text_of(tm.decode("latin-1").translate(CORK), wc))
    wc.words, wc.characters = len(words), sum(map(len, words))
    return wc
