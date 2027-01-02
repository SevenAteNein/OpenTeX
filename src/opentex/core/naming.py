"""What a document calls itself in its source.

TeX has no rule for the name of a document, only for that of its file (\\jobname). What comes closest: the title that the PDF is
given (hyperref's `pdftitle`), and the one on its first page (\\title). Typst has `#set document(title: …)`, ConTeXt
`\\setupdocument[title=…]`."""

from __future__ import annotations

import re

from .latex import mask_latex

NOTHING = {"", "untitled", "title", "your title", "document", "unbenannt", "titel", "ohne titel", "sans titre", "sin título"}


def _group(text: str, at: int, pair: str = "{}") -> str | None:
    """What is between the braces that begin at `at`"""
    depth = 0
    for i in range(at, min(len(text), at + 2000)):
        c = text[i]
        if c == pair[0] and text[i - 1] != "\\":
            depth += 1
        elif c == pair[1] and text[i - 1] != "\\":
            depth -= 1
            if not depth:
                return text[at + 1 : i]
    return None


def _words(tex: str) -> str:
    """Its words, without commands. What is only in a footnote or thanks does not belong to it."""
    s = tex
    while m := re.search(r"\\(?:thanks|footnote\w*|vspace|hspace|label)\*?\s*(?=\{)", s):
        inside = _group(s, m.end())
        if inside is None:
            break
        s = s[: m.start()] + s[m.end() + len(inside) + 2 :]
    s = re.sub(r"\\\\(?:\[[^\]]*\])?|\\(?:newline|linebreak|par|and|quad|qquad)\b|~", " ", s)
    s = re.sub(r"\\([%&$#_{}])", r"\1", s)
    s = re.sub(r"\\texorpdfstring\s*\{[^{}]*\}", "", s)
    s = re.sub(r"\\[A-Za-z]+\*?(?:\[[^\]]{0,1000}\])?", " ", s)
    s = re.sub(r"(?<!\\)[{}$]", "", s).replace("---", "—").replace("--", "–").replace("``", "“").replace("''", "”")
    return " ".join(s.split()).strip(" .,:;–—")


def title_in(text: str, fmt: str = "latex") -> str:
    """The title that a source gives its document; nothing if it has none, or only a placeholder"""
    found = []
    if fmt == "typst":
        for m in re.finditer(r"#set\s+document\s*\([^)]*?title:\s*(?:\"((?:[^\"\\]|\\.)*)\"|\[([^\]]*)\])", text, re.S):
            found.append(m[1] if m[1] is not None else re.sub(r"[*_#]", "", m[2]))
    else:
        shown = mask_latex(text)
        for m in re.finditer(r"\bpdftitle\s*=\s*(?=\{)", shown):
            found.append(_words(_group(text, m.end()) or ""))
        if fmt == "context":
            for m in re.finditer(r"\\setupdocument\s*\[[^\]]*?\btitle\s*=\s*(?:(?=\{)|([^,\]]*))", shown, re.S):
                found.append(_words(text[m.start(1) : m.end(1)] if m[1] is not None else _group(text, m.end()) or ""))
        for m in re.finditer(r"\\title\s*(?:\[[^\]]*\])?\s*(?=\{)", shown):
            found.append(_words(_group(text, m.end()) or ""))
    for name in found:
        name = " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name).split())
        if name.lower() not in NOTHING and re.search(r"\w", name):
            return name if len(name) <= 90 else name[:90].rsplit(" ", 1)[0] + " …"
    return ""
