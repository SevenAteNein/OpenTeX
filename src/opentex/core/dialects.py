"""What sets the kinds of TeX apart where the editor deals with them: document classes, headings, and simple commands."""

from __future__ import annotations

import re

_CLASS = re.compile(r"^(?P<lead>[^%\n]*)\\documentclass\s*(?:\[(?P<options>[^\]]*)\])?\s*\{\s*(?P<name>[\w-]+)\s*\}", re.M)
_AMS = {"amsart", "amsbook", "amsproc", "aomart"}
_BOOKS = {"book", "report", "scrbook", "scrreprt", "memoir", "amsbook"}
_KEEP = {"10pt", "11pt", "12pt", "a4paper", "letterpaper", "oneside", "twoside", "draft", "final", "fleqn", "leqno"}


def fits(text: str, fmt: str) -> bool:
    """Whether the document class is one of that format. True as well if there is none to be seen."""
    m = _CLASS.search(text)
    if not m:
        return True
    kind = "amslatex" if m["name"] in _AMS else "revtex" if m["name"].startswith("revtex") else "latex"
    return kind == fmt


def with_class(text: str, fmt: str) -> tuple[int, int, str] | None:
    """The change that gives the document a class of that format: from, to, and the new words."""
    m = _CLASS.search(text)
    if not m or fits(text, fmt):
        return None
    options = [o.strip() for o in (m["options"] or "").split(",")]
    kept = [o for o in options if o in _KEEP]
    book = m["name"] in _BOOKS
    if fmt == "revtex":
        name, kept = "revtex4-2", ["aps", "reprint", "amsmath", "amssymb", *(o for o in kept if o in ("a4paper", "letterpaper"))]
    elif fmt == "amslatex":
        name = "amsbook" if book else "amsart"
    else:
        name = "book" if book else "article"
    new = f"\\documentclass{f'[{chr(44).join(kept)}]' if kept else ''}{{{name}}}"
    return m.end("lead"), m.end(), new


def _group_end(text: str, at: int) -> int:
    depth = 0
    for i in range(at, len(text)):
        if text[i] in "{}" and text[i - 1] != "\\":
            depth += 1 if text[i] == "{" else -1
            if not depth:
                return i + 1
    return -1


_FRONT = re.compile(r"^[ \t]*\\(?:title|subtitle|author|affiliation|noaffiliation|altaffiliation|address|email|homepage|collaboration|thanks|date|keywords)(?![A-Za-z])", re.M)


def _into_document(text: str) -> str:
    """REVTeX knows the title and the authors only once the document has begun."""
    begin = re.search(r"^[^%\n]*\\begin\s*\{document\}[^\n]*\n?", text, re.M)
    if not begin:
        return text
    front, taken, at = "", "", 0
    while (m := _FRONT.search(text, at)) and m.start() < begin.start():
        end = m.end()
        while n := re.compile(r"\s*(?:\[[^\]]*\]\s*)?(?=\{)").match(text, end):
            if (stop := _group_end(text, n.end())) < 0:
                break
            end = stop
        while end < len(text) and text[end] in " \t":
            end += 1
        front += text[at : m.start()]
        taken += text[m.start() : end].strip() + "\n"
        at = end + 1 if text[end : end + 1] == "\n" else end
    return front + text[at : begin.end()] + taken + text[begin.end() :]


def class_change(text: str, fmt: str) -> tuple[int, int, str] | None:
    """What `changed_class` changes, as one replacement: from, to, and the new words."""
    new = changed_class(text, fmt)
    if new == text:
        return None
    a = 0
    while a < min(len(text), len(new)) and text[a] == new[a]:
        a += 1
    b = 0
    while b < min(len(text), len(new)) - a and text[-1 - b] == new[-1 - b]:
        b += 1
    return a, len(text) - b, new[a : len(new) - b]


def changed_class(text: str, fmt: str) -> str:
    """The document with a class of that format, the authors, and the abstract where that class wants them."""
    change = with_class(text, fmt)
    if not change:
        return text
    text = text[: change[0]] + change[2] + text[change[1] :]
    m = re.search(r"^[ \t]*\\author\s*(?=\{)", text, re.M)
    end = _group_end(text, m.end()) if m else -1
    if end > 0 and fmt != "latex":  # each by itself
        names = re.split(r"\s*\\and(?![A-Za-z])\s*", text[m.end() + 1 : end - 1].strip())
        if len(names) > 1:
            text = text[: m.start()] + "\n".join(f"\\author{{{n}}}" for n in names) + text[end:]
    elif end > 0:  # all in one
        names, last = [text[m.end() + 1 : end - 1]], end
        while n := re.compile(r"\s*\\author\s*(?=\{)").match(text, last):
            last = _group_end(text, n.end())
            if last < 0:
                break
            names.append(text[n.end() + 1 : last - 1])
        if len(names) > 1 and last > 0:
            text = text[: m.start()] + "\\author{" + " \\and ".join(names) + "}" + text[last:]
    title = re.search(r"^[ \t]*\\maketitle[ \t]*\n", text, re.M)
    abstract = re.search(r"^[ \t]*\\begin\{abstract\}.*?\\end\{abstract\}[ \t]*\n", text, re.M | re.S)
    if title and abstract:
        if fmt != "latex" and title.end() <= abstract.start():
            text = text[: title.start()] + abstract[0] + title[0] + text[title.end() : abstract.start()] + text[abstract.end() :]
        elif fmt == "latex" and abstract.end() <= title.start():
            text = text[: abstract.start()] + text[abstract.end() : title.end()] + abstract[0] + text[title.end() :]
    return _into_document(text) if fmt == "revtex" else text


_LEVELS = ("part", "chapter", "section", "subsection", "subsubsection", "subsubsubsection")
_NAMES = {"title": 1, "subject": 2, "subsubject": 3, "subsubsubject": 4, **{name: n for n, name in enumerate(_LEVELS)}}
_HEAD = re.compile(
    rf"^[^%\n]*?\\(?P<start>start)?(?P<kind>{'|'.join(sorted(_NAMES, key=len, reverse=True))})(?![A-Za-z])\s*(?P<options>\[[^\]]*\])?\s*(?:\{{(?P<title>[^\n]*)\}})?",
    re.M,
)
_TITLE = re.compile(r"\btitle\s*=\s*(?:\{(?P<braced>(?:[^{}]|\{[^{}]*\})*)\}|(?P<bare>[^,\]]*))")


def context_heads(text: str) -> list[tuple[int, int, str]]:
    """The headings of a ConTeXt document: level, line, title."""
    out = []
    for m in _HEAD.finditer(text):
        title = m["title"] or ""
        if m["start"]:
            t = _TITLE.search(m["options"] or "")
            title = (t["braced"] or t["bare"] or "") if t else ""
        if title.strip():
            out.append((_NAMES[m["kind"]], text.count("\n", 0, m.start("kind")) + 1, title.strip()))
    return out


# ── the Macros menu ──

STYLES = ("bold", "italic", "underline", "strike")
AROUND = {
    "latex": {"bold": ("\\textbf{", "}"), "italic": ("\\emph{", "}"), "underline": ("\\underline{", "}"), "strike": ("\\sout{", "}")},
    "plain": {
        "bold": ("{\\bf ", "}"),
        "italic": ("{\\it ", "\\/}"),
        "underline": ("$\\underline{\\hbox{", "}}$"),
        "strike": ("\\leavevmode\\setbox0=\\hbox{", "}\\rlap{\\vrule height.65ex depth-.55ex width\\wd0}\\box0{}"),
    },
    "context": {"bold": ("{\\bf ", "}"), "italic": ("{\\em ", "}"), "underline": ("\\underbar{", "}"), "strike": ("\\overstrike{", "}")},
    "typst": {"bold": ("*", "*"), "italic": ("_", "_"), "underline": ("#underline[", "]"), "strike": ("#strike[", "]")},
}
_LOADED = re.compile(r"^[^%\n]*?\\(?:usepackage|RequirePackage)\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}", re.M)
_WITHIN = {  # what brings it along
    "amsmath": {"mathtools", "amsart", "amsbook", "amsproc", "unicode-math", "empheq", "beamer", "acmart"},
    "amssymb": {"unicode-math", "newtxmath", "newpxmath", "beamer", "acmart"},
    "ulem": {"changes"},
}


def lacks_package(sources: list[str], name: str) -> bool:
    there = {p.strip() for s in sources for m in _LOADED.finditer(s) for p in m[1].split(",")}
    for s in sources:
        if m := _CLASS.search(s):
            there |= {m["name"], *(o.strip() for o in (m["options"] or "").split(","))}
    if name == "ulem" and any(re.search(r"\\(?:new|renew|provide)command\*?\s*\{?\\sout\b", s) for s in sources):
        return False
    return not there & {name, *_WITHIN.get(name, ())}


def load_package(name: str) -> str:
    return "\\usepackage[normalem]{ulem}" if name == "ulem" else f"\\usepackage{{{name}}}"


def preamble_end(text: str) -> int:
    """Where a \\usepackage can still go; -1 if this is not the file."""
    m = re.search(r"^[^%\n]*?(?=\\begin\s*\{document\})", text, re.M)
    return m.end() if m else -1
