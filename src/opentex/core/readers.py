"""ConTeXt and Plain TeX put into LaTeX, which Pandoc reads.

They read what people usually write in the two, and all that writers.py writes. A command that they do not know is left out,
its text kept, and its name noted: whoever translates is told how many there were. Setting up the design is not text either,
but it is not expected to come along, so nobody is told about that.
"""

from __future__ import annotations

import re

from .tree import low_quotes
from .writers import BEGIN, END

_TOKEN = re.compile(r"\\(?:[A-Za-z@]+|.|\n)|%[^\n]*(?:\n[ \t]*|$)|\$\$?|[{}\[\]]|[^\\%${}\[\]]+", re.S)
FONTS = {
    "bf": "textbf", "bfa": "textbf", "bfb": "textbf", "bfc": "textbf", "bfd": "textbf", "it": "emph", "em": "emph", "sl": "emph", "tt": "texttt",
    "sc": "textsc", "bi": "bi", "bs": "bi", "itbf": "bi",
    **dict.fromkeys(("rm", "tf", "tfa", "tfb", "tfc", "tfd", "tfx", "tfxx", "ss", "sevenrm", "fiverm", "tenrm", "sectionfont", "titlefont"), ""),
    "tenbf": "textbf", "tenit": "emph", "tensl": "emph", "tentt": "texttt", "bold": "textbf", "italic": "emph", "slanted": "emph", "mono": "texttt",
}  # fmt: skip


_TAKING = ("bold", "italic", "slanted", "mono")  # these also take a text: \\bold{…}


# Signs that Plain TeX has only within formulas, though they are text.
_TEXT_SIGNS = {
    **{x: x for x in ("\\{", "\\}", "<", ">", "|")}, "\\backslash": "\\textbackslash{}", "\\cdot": "·", "\\times": "×", "\\pm": "±", "\\bullet": "•",
    "^\\circ": "°", "\\div": "÷", "\\neg": "¬",
}  # fmt: skip


def _balanced(text: str, at: int, pair: str = "{}") -> int:
    """Behind the group that begins at `at`; the end of the text if it does not end."""
    depth, i = 0, at
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 1
        elif c == pair[0]:
            depth += 1
        elif c == pair[1]:
            depth -= 1
            if not depth:
                return i + 1
        elif pair == "[]" and c == "{":
            i = _balanced(text, i) - 1
        i += 1
    return len(text)


def _math_end(text: str, at: int, word: str) -> int:
    """Where the formula that began before `at` ends: at its dollars, not at those of a text within it. -1 if nowhere."""
    depth = 0
    while at < len(text):
        c = text[at]
        if c == "\\":
            at += 2
            continue
        if not depth and text.startswith(word, at):
            return at
        depth += (c == "{") - (c == "}")
        if depth < 0:
            break
        at += 1
    return -1


def _hide(text: str) -> tuple[str, list[str]]:
    """A table's formulas may have rows and columns of their own: put them aside."""
    kept: list[str] = []

    out, at = [], 0
    while at < len(text):
        if text[at] == "\\":
            out.append(text[at : at + 2])
            at += 2
        elif text[at] == "$" and (end := _math_end(text, at + 1, "$")) >= 0:
            kept.append(text[at : end + 1])
            out.append(f"\x04{len(kept) - 1}\x05")
            at = end + 1
        else:
            out.append(text[at])
            at += 1
    return "".join(out), kept


def _show(text: str, kept: list[str]) -> str:
    return re.sub(r"\x04(\d+)\x05", lambda m: kept[int(m[1])], text)


def options(text: str) -> dict[str, str]:
    """title={…},reference=… — and words without a value, with an empty one."""
    out: dict[str, str] = {}
    at = 0
    while at < len(text):
        end = at
        while end < len(text) and text[end] != ",":
            end = _balanced(text, end) if text[end] == "{" else _balanced(text, end, "[]") if text[end] == "[" else end + (2 if text[end] == "\\" else 1)
        key, eq, value = text[at:end].partition("=")
        value = value.strip()
        if value.startswith("{") and _balanced(value, 0) == len(value):
            value = value[1:-1]
        if key.strip():
            out[key.strip()] = value if eq else ""
        at = end + 1
    return out


def _table(aligns: str, rows: list[list[str]], heads: int, caption: str | None, label: str) -> str:
    aligns = (aligns + "l" * 99)[: max([len(r) for r in rows] or [1])]
    lines = ["\\hline"]
    for i, r in enumerate(rows):
        lines.append(" & ".join(r) + " \\\\")
        if i + 1 == heads:
            lines.append("\\hline")
    made = f"\\begin{{tabular}}{{{aligns}}}\n" + "\n".join([*lines, "\\hline"]) + "\n\\end{tabular}"
    if caption is None and not label:
        return f"\n\n{made}\n\n"
    said = f"\\caption{{{caption}}}" if caption else ""
    return f"\n\n\\begin{{table}}[htbp]\n\\centering\n{made}\n{said}{f'{chr(92)}label{{{label}}}' if label else ''}\n\\end{{table}}\n\n"


def _document(front: dict, body: str, lang: str, own: str) -> str:
    babel = {"de": "ngerman", "fr": "french", "es": "spanish", "it": "italian", "nl": "dutch", "pl": "polish", "pt": "portuguese"}.get(lang[:2])
    head = ["\\documentclass{article}", "\\usepackage{amsmath,amssymb,graphicx,hyperref,ulem}"]
    head += [f"\\usepackage[{babel}]{{babel}}"] if babel else []
    head += [own] if own else []
    if front.get("title"):
        head.append(f"\\title{{{front['title']}}}")
    if front.get("author"):
        head.append(f"\\author{{{' {} and '.join(front['author']).replace(' {} and ', ' ' + chr(92) + 'and ')}}}")
    if front.get("date"):
        head.append(f"\\date{{{front['date']}}}")
    abstract = f"\\begin{{abstract}}\n{front['abstract']}\n\\end{{abstract}}\n\n" if front.get("abstract") else ""
    maketitle = "\\maketitle\n" if front else ""
    return "\n".join(head) + f"\n\\begin{{document}}\n{maketitle}{abstract}{body}\n\\end{{document}}\n"


class Reader:
    """Goes through the text; `c_name` says what becomes of \\name."""

    def __init__(self, text: str):
        self.text, self.at = text, 0
        self.unknown: set[str] = set()
        self.own: dict[str, str] = {}  # macros that the document defines, in LaTeX's words
        self.front: dict = {}
        self.lang = "en"

    # ── moving on ──

    def spaces(self, lines: bool = True) -> None:
        m = re.compile(r"(?:[ \t]|%[^\n]*\n|\n(?![ \t]*\n))*" if lines else r"[ \t]*").match(self.text, self.at)
        self.at = m.end()

    def given(self) -> str | None:
        """The text of the […] that comes now, if one does."""
        m = re.compile(r"(?:[ \t]|\n(?![ \t]*\n)|%[^\n]*\n)*\[").match(self.text, self.at)
        if not m:
            return None
        start = m.end()
        self.at = _balanced(self.text, start - 1, "[]")
        return self.text[start : self.at - 1]

    def group(self) -> str:
        """The text of the {…} that comes now, or the next piece."""
        self.spaces()
        if self.text[self.at : self.at + 1] == "{":
            start = self.at + 1
            self.at = _balanced(self.text, self.at)
            return self.text[start : self.at - 1]
        m = re.compile(r"\\(?:[A-Za-z]+|.)|.", re.S).match(self.text, self.at)
        if not m:
            return ""
        self.at = m.end()
        return m[0]

    def has_group(self) -> bool:
        return bool(re.compile(r"[ \t]*(?:\n[ \t]*)?\{").match(self.text, self.at))

    def up_to(self, stop: str, start: str = "") -> str:
        """The text before \\stop, over those that belong to another \\start within."""
        depth = 1
        begin = self.at
        for m in re.compile(rf"\\({re.escape(stop)}|{re.escape(start) if start else '(?!)'})(?![A-Za-z])").finditer(self.text, begin):
            depth += 1 if start and m[1] == start else -1
            if not depth:
                self.at = m.end()
                return self.text[begin : m.start()]
        self.at = len(self.text)
        return self.text[begin:]

    # ── the words in between ──

    ESCAPE: dict[str, str] = {}
    FONTS = FONTS

    def words(self, t: str) -> str:
        return "".join(self.ESCAPE.get(c, c) for c in t)

    def sub(self, text: str) -> str:
        """Another text, read with what is known here."""
        kept = self.text, self.at
        self.text, self.at = text, 0
        try:
            return self.run()
        finally:
            self.text, self.at = kept

    def run(self) -> str:
        out: list[str] = []
        closing: list[str] = []
        while self.at < len(self.text):
            m = _TOKEN.match(self.text, self.at)
            word = m[0]
            start, self.at = self.at, m.end()
            if word[0] == "%":
                continue
            if word[0] == "$":
                end = start + len(word)
                stop = _math_end(self.text, end, word)
                if stop < 0 and (m := re.compile(r"(?<!\\)" + re.escape(word)).search(self.text, end)):  # its braces do not match
                    stop = m.start()
                self.at = stop + len(word) if stop >= 0 else len(self.text)
                inside = self.text[end : stop if stop >= 0 else len(self.text)]
                out.append(self.display(inside) if word == "$$" else self.inline(inside))
            elif word == "{":
                end = _balanced(self.text, start)
                self.at = end
                made = self.sub(self.text[start + 1 : end - 1])
                alone = re.fullmatch(r"\s*\\(?:textbf|emph|texttt|textsc)\{.*\}\s*|\\(?:[\"'`^~=.]|[uvHcdbkr])\{\w\}", made, re.S)
                out.append(made if alone else f"{{{made}}}" if made.strip() else made and " ")
            elif word[0] == "\\" and len(word) > 1:
                name = word[1:]
                if name in _TAKING and self.text[self.at : self.at + 1] == "{":
                    out.append(f"\\{self.FONTS[name]}{{{self.sub(self.group())}}}")
                    continue
                if name in self.FONTS:
                    self.spaces(False)
                    kind = self.FONTS[name]
                    if kind == "bi":
                        out.append("\\textbf{\\emph{")
                        closing.append("}}")
                    elif kind:
                        out.append(f"\\{kind}{{")
                        closing.append("}")
                    continue
                if name in self.own:
                    out.append(word)
                    continue
                handler = getattr(self, "c_" + name, None) if name.isalpha() else None
                made = handler() if handler else self.command(name)
                out.append(made)
            else:
                out.append(self.words(word))
        # A change of font lasts until the group ends, but no command of LaTeX's goes over the end of a paragraph.
        return "".join(out) + "".join(reversed(closing))

    def command(self, name: str) -> str:
        raise NotImplementedError

    def drop(self, name: str) -> str:
        """A command nobody here knows: its options go, its text stays."""
        self.unknown.add(name)
        while self.given() is not None:
            pass
        out = ""
        while self.text[self.at : self.at + 1] == "{":
            out += self.sub(self.group())
        self.spaces(False)
        return out

    def c_input(self) -> str:
        """A file that is not in the project: its name is no text."""
        self.unknown.add("input")
        if m := re.compile(r"\s*(?:\{[^{}]*\}|[^\s\\{}]+)").match(self.text, self.at):
            self.at = m.end()
        return ""

    c_component = c_product = c_environment = c_project = c_input

    def define(self, name: str, count: int, body: str) -> str:
        """A macro of the document's own."""
        if re.search(r"\\(?:catcode|expandafter|csname|futurelet|if\w*|let|advance|write|read|hbox|vbox|halign|setbox)(?![A-Za-z])", body):
            self.unknown.add(name)
            return ""
        self.own[name] = ""  # it may use itself no more than LaTeX allows
        self.own[name] = f"\\newcommand{{\\{name}}}{f'[{count}]' if count else ''}{{{self.sub(body)}}}"
        return ""

    def inline(self, tex: str) -> str:
        if tex.strip() in _TEXT_SIGNS:
            return _TEXT_SIGNS[tex.strip()]
        return f"${self.math(tex).strip()}$" if tex.strip() else ""

    def display(self, tex: str, label: str | None = None) -> str:
        tex = re.sub(r"\n\s*\n", "\n", self.math(tex).strip())
        if label is None:
            return f"\n\\[\n{tex}\n\\]\n"
        return f"\n\\begin{{equation}}{f'{chr(92)}label{{{label}}}' if label else ''}\n{tex}\n\\end{{equation}}\n"

    def math(self, tex: str) -> str:
        return tex

    def document(self, body: str) -> str:
        return _document(self.front, body, self.lang, "\n".join(v for v in self.own.values() if v))


_SAME = {  # commands that mean the same in LaTeX
    *"ss SS o O ae AE oe OE aa AA l L i j S P dag ddag copyright pounds LaTeX TeX".split(), *"\"'`^~=.%$#&_{}-/",
}
_ACCENT = set("uvHcdbtk")


def _accented(r: Reader, name: str) -> str:
    r.spaces(False)
    inside = r.group() if r.text[r.at : r.at + 1] == "{" else (re.compile(r"\\[a-zA-Z]+|.", re.S).match(r.text, r.at) or [""])[0]
    if r.text[r.at - 1 : r.at] != "}":
        r.at += len(inside)
        if len(inside) > 1:
            r.spaces(False)
    letter = {"\\i": "i", "\\j": "j"}.get(inside.strip(), inside.strip())  # its dot goes by itself
    return f"\\{name}{{{letter}}}"


# ── ConTeXt ──

_HEADS = {
    "part": "part", "title": "section*", "subject": "section*", "subsubject": "subsection*", "subsubsubject": "subsubsection*",
    "chapter": "section", "section": "section", "subsection": "subsection", "subsubsection": "subsubsection", "subsubsubsection": "paragraph",
}  # fmt: skip
_SETUP = re.compile(r"setup\w*|define\w*|enable\w*|disable\w*|use\w*|show\w*|place(?:content|bookmarks|list\w*|index|footnotes)|complete\w+|mainlanguage|language|environment|project|product|component|blank|page|"
                    r"godown|vskip|hskip|kern|noindentation|indenting|dontleavehmode|starttext|stoptext|startcomponent|stopcomponent|startproduct|stopproduct|startdocument|stopdocument|"
                    r"startfrontmatter|stopfrontmatter|startbodymatter|stopbodymatter|startbackmatter|stopbackmatter|startappendices|stopappendices|startpacked|stoppacked|smallskip|medskip|bigskip|"
                    r"unprotect|protect|noheaderandfooterlines|switchtobodyfont|resetnumber|testpage|column|writebetweenlist|writetolist|bookmark|index|frenchspacing|nonfrenchspacing|relax|removeunwantedspaces|ignorespaces")  # fmt: skip


class Context(Reader):
    ESCAPE = {"&": "\\&", "_": "\\_", "^": "\\^{}", "#": "\\#"}
    SIGNS = {"letterbackslash": "\\textbackslash{}", "letterpercent": "\\%", "letterhash": "\\#", "letterhat": "\\^{}", "lettertilde": "\\textasciitilde{}",
             "letterbar": "|", "letterunderscore": "\\_", "letterdollar": "\\$", "letterampersand": "\\&", "letteropenbrace": "\\{",
             "letterclosebrace": "\\}", "backslash": "\\textbackslash{}", "textbackslash": "\\textbackslash{}", "ldots": "\\ldots{}", "dots": "\\ldots{}",
             "unknown": "\\ldots{}", "thinspace": "\\,", "quad": " ", "space": " ", "nbsp": "~", "emdash": "---", "endash": "--", "crlf": "\\\\\n", "par": "\n\n",
             "hairline": "\n\n\\rule{\\linewidth}{0.4pt}\n\n", "thinrule": "\n\n\\rule{\\linewidth}{0.4pt}\n\n", "currentdate": "\\today{}", "CONTEXT": "ConTeXt",
             "ConTeXt": "ConTeXt", "TEX": "\\TeX{}", "TeX": "\\TeX{}", "LATEX": "\\LaTeX{}", "LUATEX": "LuaTeX", "PDFTEX": "pdfTeX", "METAPOST": "MetaPost",
             "MKIV": "MkIV", "LMTX": "LMTX", "PDF": "PDF", "XML": "XML", "euro": "€", "textbullet": "•", "percent": "\\%"}  # fmt: skip

    def read(self) -> str:
        text = self.text
        if m := re.search(r"\\(?:mainlanguage|language)\s*\[([\w-]+)\]", text):
            self.lang = m[1]
        for m in re.finditer(r"\\define(?:\[(\d)\])?\\([A-Za-z]+)\s*(?=\{)", text):
            end = _balanced(text, m.end())
            if m[2] not in ("mathsection", "mathparagraph", "iddots", "gneq", "diagup", "diagdown", "degree", "backprime") and text.count("%", text.rfind("\n", 0, m.start()) + 1, m.start()) == 0:
                self.define(m[2], int(m[1] or 0), text[m.end() + 1 : end - 1])
        text = re.sub(r"\\define(?:\[\d\])?\\[A-Za-z]+\s*(?=\{)", lambda m: "\\opentexskip", text)
        begin = re.search(r"^[^%\n]*?\\start(?:text|component|product|document)(?![A-Za-z])", text, re.M)
        if begin:
            self.front_from_setup(text[: begin.end()] + (text[begin.end() :].split("]", 1)[0] + "]" if text[begin.end() : begin.end() + 1] == "[" else ""))
            text = text[begin.end() :]
        stop = re.search(r"^[^%\n]*?(\\stop(?:text|component|product|document))(?![A-Za-z])", text, re.M)
        text = text[: stop.start(1)] if stop else text
        self.text = self.front_matter(text)
        made = self.run()
        # The title of what is referred to.
        titles = {label: title for title, label in re.findall(r"\\(?:part|chapter|(?:sub)*section)\*?\{((?:[^{}]|\{[^{}]*\})*)\}\\label\{([^{}]*)\}", made)}
        return self.document(re.sub("\x06(.*?)\x07", lambda m: f"``{titles[m[1]]}''" if m[1] in titles else f"\\ref{{{m[1]}}}", made))

    def front_from_setup(self, head: str) -> None:
        m = re.search(r"\\(?:setupdocument|startdocument)\s*(?=\[)", head)
        if not m:
            return
        o = options(head[m.end() + 1 : _balanced(head, m.end(), "[]") - 1])
        for name in ("title", "date"):
            if o.get(name):
                self.front[name] = self.sub(o[name])
        if o.get("author"):
            self.front["author"] = [self.sub(o["author"])]

    def front_matter(self, text: str) -> str:
        """A title set by hand at the top: large and in the middle, with the authors and the date below."""
        m = re.compile(r"(?:\s|%[^\n]*\n)*(?:\\starttitle\s*\[(?=[^\]]*title)((?:[^\[\]]|\[[^\]]*\])*)\]|\\title\s*(?:\[[^\]]*\])?\s*(?=\{))?").match(text)
        at = m.end() if m else 0
        titled = False
        if m and m[1] is not None:
            self.front["title"] = self.sub(options(m[1]).get("title", ""))
            text = re.sub(r"\\stoptitle(?![A-Za-z])", "", text)
            titled = True
        elif m and text[at : at + 1] == "{":
            end = _balanced(text, at)
            self.front["title"] = self.sub(text[at + 1 : end - 1])
            at, titled = end, True
        block = re.compile(r"(?:\s|%[^\n]*\n)*\\startalignment\s*\[(?:middle|center)\](.*?)\\stopalignment", re.S).match(text, at)
        if block and (titled or re.match(r"\s*\{\s*\\(?:bf|tf)[a-d]", block[1])):
            # Each author has a paragraph, whose lines say more of them.
            crlf = "" if re.search(r"\\par(?![A-Za-z])|\n[ \t]*\n", block[1].strip()) else "crlf|"
            lines = [x.strip() for x in re.split(rf"\\(?:par|{crlf}blank(?:\[[^\]]*\])?|smallskip|medskip|bigskip)(?![A-Za-z])|\n[ \t]*\n", block[1])]
            lines = [x for x in lines if x.strip("{} \n")]
            if not titled and lines:
                self.front["title"] = self.bare(lines.pop(0))
            if lines and (re.search(r"\d{4}|\\currentdate", lines[-1])):
                self.front["date"] = self.bare(lines.pop())
            if lines:
                self.front["author"] = [self.bare(x) for x in lines]
            at = block.end()
        small = re.compile(r"(?:\s|%[^\n]*\n|\\blank(?:\[[^\]]*\])?)*\\startnarrower(?:\[[^\]]*\])?\s*\{\\bf\s+(?:Abstract|Zusammenfassung)[.:]?\}[.:]?(.*?)\\stopnarrower", re.S)
        if a := small.match(text, at):
            self.front["abstract"] = self.sub(a[1]).strip()
            at = a.end()
        return text[at:]

    def bare(self, text: str) -> str:
        """Without the size and the weight that a title or a name is set in."""
        text = re.sub(r"^\{\s*\\(?:bf|tf|rm|ss)(?:[a-d]|x{1,2})?(?:\\setupinterlinespace)?(?![A-Za-z])\s*(.*?)\s*(?:\\endgraf\s*)?\}$", r"\1", text.strip(), flags=re.S)
        return self.sub(text).strip()

    def command(self, name: str) -> str:
        if name in _SAME and not name.isalpha():
            if name in "\"'`^~=.":
                return _accented(self, name)
            return "" if name in "/-" else "\\" + name
        if name in self.SIGNS:
            self.spaces(False)
            if self.text.startswith("{}", self.at):
                self.at += 2
                if self.SIGNS[name] == " ":
                    return " "
            return self.SIGNS[name]
        if name in _SAME:
            self.spaces(False)
            return f"\\{name}{{}}"
        if name in _ACCENT:
            return _accented(self, name)
        if name in (" ", "\n"):
            return " "
        if name in (",", ";", ":"):
            return "\\,"
        if name == "\\":
            return "\\\\"
        if name.startswith(("start", "stop")) and name[5 if name[2] == "a" else 4 :] in _HEADS:
            return self.heading(name[5:]) if name[2] == "a" else "\n\n"
        if name in _HEADS:
            label = (self.given() or "").split(",")[0]
            return self.head(name, self.sub(self.group()), label)
        if name in ("startsectionlevel", "stopsectionlevel"):
            self.depth = getattr(self, "depth", 0) + (1 if name == "startsectionlevel" else -1)
            return self.heading(("section", "subsection", "subsubsection", "subsubsubsection")[min(self.depth, 4) - 1]) if name[2] == "a" else "\n\n"
        if _SETUP.fullmatch(name):
            while self.given() is not None:
                pass
            if name in ("index", "language", "vskip", "hskip", "kern"):
                self.at = re.compile(r"[ \t]*(?:-?[\d.]+\s*[a-z]{2})?").match(self.text, self.at).end()
                if name == "index" and self.has_group():
                    self.group()
            return "\n\n" if name.startswith(("blank", "page", "godown", "vskip", "small", "med", "big", "place")) else ""
        if name == "opentexskip":
            self.group()
            return ""
        if name.startswith("start"):
            kind = name[5:]
            said = ""
            while (given := self.given()) is not None:
                said += given
            inside = self.up_to("stop" + kind, "start" + kind)
            if kind == "alignment" and re.search(r"middle|center", said):
                return f"\n\n\\begin{{center}}\n{self.sub(inside)}\n\\end{{center}}\n\n"
            if kind in ("alignment", "narrower", "linecorrection", "standardmakeup", "columns", "mixedcolumns", "framedtext", "color", "style", "tightblock"):
                return f"\n\n{self.sub(inside)}\n\n"
            if kind in ("luacode", "MPcode", "MPpage", "useMPgraphic", "uniqueMPgraphic", "reusableMPgraphic", "setups", "mode", "notmode", "hiding", "buffer", "tikzpicture"):
                if kind not in ("hiding", "setups"):
                    self.unknown.add(name)
                return ""
            self.unknown.add(name)
            return f"\n\n{self.sub(inside)}\n\n"
        return self.drop(name)

    # ── headings ──

    def head(self, name: str, title: str, label: str) -> str:
        mark = f"\\label{{{label.strip()}}}" if label.strip() else ""
        return f"\n\n\\{_HEADS[name]}{{{title.strip()}}}{mark}\n\n"

    def heading(self, name: str) -> str:
        o = options(self.given() or "")
        return self.head(name, self.sub(o.get("title", "")), o.get("reference", ""))

    # ── words ──

    def _in(self, form: str) -> str:
        return form % self.sub(self.group())

    def c_underbar(self):
        return self._in("\\uline{%s}")

    c_underbars = c_underbar

    def c_overstrike(self):
        return self._in("\\sout{%s}")

    c_overstrikes = c_inframedstrike = c_overstrike

    def c_high(self):
        return self._in("\\textsuperscript{%s}")

    def c_low(self):
        return self._in("\\textsubscript{%s}")

    def c_quotation(self):
        return self._in("``%s''")

    def c_quote(self):
        return self._in("`%s'")

    def c_emphasized(self):
        return self._in("\\emph{%s}")

    def c_type(self):
        self.given()
        if self.has_group():
            inside = self.group()
        else:  # \type|…|
            sign = self.text[self.at : self.at + 1]
            end = self.text.find(sign, self.at + 1)
            inside, self.at = self.text[self.at + 1 : end], end + 1
        return "\\texttt{" + literal(inside) + "}"

    c_typed = c_arg = c_type

    def c_mono(self):
        return self._in("\\texttt{%s}")

    def c_midaligned(self):
        return "\n\n" + self.sub(self.group()) + "\n\n"

    c_centerline = c_leftaligned = c_rightaligned = c_midaligned

    def c_color(self):
        self.given()
        return self.sub(self.group()) if self.has_group() else ""

    c_framed = c_inframed = c_hbox = c_mbox = c_color

    def c_footnote(self):
        self.given()
        return f"\\footnote{{{self.sub(self.group()).strip()}}}"

    c_endnote = c_footnote

    def c_math(self):
        return self.inline(self.group())

    c_mathematics = c_m = c_math

    # ── references and links ──

    def c_in(self):
        before = self.sub(self.group()) if self.has_group() else ""
        if self.has_group():
            self.group()
        label = (self.given() or "").strip()
        return (before + "~" if before else "") + f"\\ref{{{label}}}"

    def c_about(self):
        return f"\x06{(self.given() or '').strip()}\x07"

    def c_at(self):
        before = self.sub(self.group()) if self.has_group() else ""
        return (before + "~" if before else "") + f"\\pageref{{{(self.given() or '').strip()}}}"

    def c_goto(self):
        said, to = self.sub(self.group()), (self.given() or "").strip()
        if m := re.fullmatch(r"url\((.*)\)", to, re.S):
            url = re.sub(r"\\letterpercent(?:\{\})?|\\%", "%", m[1])
            url = re.sub(r"\\letterhash(?:\{\})?|\\#", "#", url)
            return f"\\href{{{self.urls.get(url, _url(url))}}}{{{said}}}"
        return said

    urls: dict[str, str] = {}

    def c_useURL(self):
        name, address, _, said = (self.given() or ""), (self.given() or ""), self.given(), self.given()
        self.urls = {**self.urls, name: address, name + " said": said or address}
        return ""

    c_useurl = c_useURL

    def c_from(self):
        name = (self.given() or "").strip()
        address = self.urls.get(name, name)
        return f"\\href{{{_url(address)}}}{{{literal(self.urls.get(name + ' said', address))}}}"

    c_url = c_hyphenatedurl = c_from

    def c_cite(self):
        self.given_keys = [self.given(), self.given()]
        return f"\\cite{{{[k for k in self.given_keys if k][-1] if any(self.given_keys) else ''}}}"

    def c_reference(self):
        label = self.given() or ""
        if self.has_group():
            self.group()
        return f"\\label{{{label}}}" if label else ""

    c_pagereference = c_textreference = c_reference

    # ── blocks ──

    def c_startitemize(self):
        first, second = self.given(), self.given()
        inside = self.up_to("stopitemize", "startitemize")
        o = options(first or "")
        kind = next((k for k in o if k in ("n", "a", "A", "r", "R", "i", "I", "g", "m")), "")
        start = options(second or first or "").get("start", "")
        items = self.items(inside)
        env = "enumerate" if kind else "itemize"
        how = {"a": "\\alph*.", "A": "\\Alph*.", "r": "\\roman*.", "i": "\\roman*.", "R": "\\Roman*.", "I": "\\Roman*."}.get(kind, "")
        how = [f"label={how}"] if how else []
        how += [f"start={start}"] if start.isdigit() and int(start) != 1 and kind else []
        how = f"[{','.join(how)}]" if how else ""
        begin = ""
        made = []
        for head, text in items:
            text = self.sub(text).strip()
            text = re.sub(r"\n[ \t]*(?:\n[ \t]*)+", "\n\n", text)
            if "packed" in o:  # an empty line would take the items apart again
                text = re.sub(r"\n\n(?=\\begin\{(?:itemize|enumerate|description)\})", "\n", text)
            made.append(f"\\item{f'[{self.sub(head)}]' if head else ''} {{}}{text}" if text.startswith("[") else f"\\item{f'[{self.sub(head)}]' if head else ''} {text}")
        between = "\n" if "packed" in o or "joinedup" in o else "\n\n"
        return f"\n\n\\begin{{{env}}}{how}\n{begin}{between.join(made)}\n\\end{{{env}}}\n\n"

    c_startitemgroup = c_startitemize

    def c_startenumerate(self):
        first = self.given()
        inside = self.up_to("stopenumerate", "startenumerate")
        kept = self.text, self.at
        self.text, self.at = f"[{first or 'n'}]{inside}\\stopitemize", 0
        made = self.c_startitemize()
        self.text, self.at = kept
        return made

    def items(self, text: str) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        depth, begin, head = 0, None, ""
        pattern = re.compile(r"%[^\n]*|\\\\|\\(start|stop)?(itemize|itemgroup|enumerate|item|head|sym|its|ran|typing)(?![A-Za-z])")
        for m in pattern.finditer(text):
            if m[2] is None:
                continue
            if m[2] in ("itemize", "itemgroup", "enumerate"):
                depth += 1 if m[1] == "start" else -1
            elif not depth and m[1] != "stop" and m[2] in ("item", "head", "sym"):
                if begin is not None:
                    out.append((head, text[begin : m.start()]))
                begin, head = m.end(), ""
                if m[2] == "sym" and (g := re.compile(r"\s*\{").match(text, begin)):
                    end = _balanced(text, g.end() - 1)
                    head, begin = text[g.end() : end - 1], end
            elif not depth and m[1] == "stop" and m[2] == "item" and begin is not None:
                out.append((head, text[begin : m.start()]))
                begin = None
        if begin is not None:
            out.append((head, text[begin:]))
        return out

    def c_startdescription(self):
        o = self.given()
        term = self.sub(self.group()) if self.has_group() else self.sub(options(o or "").get("title", ""))
        inside = self.sub(self.up_to("stopdescription", "startdescription")).strip()
        return f"\n\n\\begin{{description}}\n\\item[{{{term}}}] {inside}\n\\end{{description}}\n\n"

    def c_starttyping(self):
        self.given()
        return "\n\n\\begin{verbatim}\n" + self.up_to("stoptyping").strip("\n") + "\n\\end{verbatim}\n\n"

    def c_startblockquote(self):
        return f"\n\n\\begin{{quote}}\n{self.sub(self.up_to('stopblockquote', 'startblockquote')).strip()}\n\\end{{quote}}\n\n"

    def c_startquotation(self):
        self.given()
        return f"\n\n\\begin{{quote}}\n{self.sub(self.up_to('stopquotation', 'startquotation')).strip()}\n\\end{{quote}}\n\n"

    def c_startlines(self):
        self.given()
        return "\n\n" + " \\\\\n".join(self.sub(line) for line in self.up_to("stoplines").strip().split("\n")) + "\n\n"

    # ── formulas ──

    def c_startformula(self):
        self.given()
        return self.display(self.up_to("stopformula"))

    def c_placeformula(self):
        label = options(self.given() or "")
        label = label.get("reference") or next(iter(label), "")
        self.spaces()
        self.at += len("\\startformula") if self.text.startswith("\\startformula", self.at) else 0
        return self.display(self.up_to("stopformula"), label)

    def c_startplaceformula(self):
        label = options(self.given() or "").get("reference", "")
        inside = self.up_to("stopplaceformula")
        return self.display(re.sub(r"\\(?:start|stop)formula(?![A-Za-z])(?:\[[^\]]*\])?", "", inside), label)

    def math(self, tex: str) -> str:
        return context_math(tex)

    # ── tables and figures ──

    def _tabulate(self, text: str, template: str) -> tuple[str, list[list[str]], int]:
        aligns = "".join({"l": "l", "c": "c", "r": "r"}.get(next((x for x in col if x in "lcr"), "l")) for col in template.strip("|").split("|"))
        rows, heads = [], 0
        text, kept = _hide(text)
        text = re.sub(r"\\(?:FL|ML|LL|HL|TL|BL|TB)(?:\[[^\]]*\])?(?![A-Za-z])", "\\\\HL ", text)
        for i, line in enumerate(re.split(r"\\(?:NR|MR|AR|FR|LR|SR|NN|EQ\\NR)(?![A-Za-z])", text)):
            rule = "\\HL" in line and i == 1 and rows
            cells = [c for c in re.split(r"\\(?:NC|VL|EQ|VT)(?![A-Za-z])(?:\[[^\]]*\])?", line.replace("\\HL ", ""))]
            if rule:
                heads = 1
            cells = cells[1:]
            if cells and not cells[-1].strip():
                cells = cells[:-1]
            if cells:
                rows.append([self.sub(_show(c, kept)).strip() for c in cells])
        if heads:  # a bold head is said by being the head
            rows[0] = [re.sub(r"^\\textbf\{([^{}]*)\}$", r"\1", c) for c in rows[0]]
        return aligns, rows, heads

    def _natural(self, text: str, row: str, cell: str) -> tuple[str, list[list[str]], int]:
        """Natural and extreme tables: \\bTR \\bTD … or \\startxrow \\startxcell …"""
        start, stop = (("\\b", "\\e") if row == "TR" else ("\\start", "\\stop"))
        lines, aligns, heads = [], "", 0
        head = re.search(r"\\(?:bTABLEhead|startxtablehead)(?![A-Za-z])", text)
        body = re.search(r"\\(?:bTABLEbody|startxtablebody)(?![A-Za-z])", text)
        for r in re.finditer(re.escape(start + row) + r"(?![A-Za-z])(.*?)" + re.escape(stop + row) + r"(?![A-Za-z])", text, re.S):
            cells = []
            for c in re.finditer(re.escape(start) + rf"(?:{cell})(?![A-Za-z])(\[[^\]]*\])?(.*?)" + re.escape(stop) + rf"(?:{cell})(?![A-Za-z])", r[1], re.S):
                cells.append(self.sub(c[2]).strip())
                if not lines:
                    align = options((c[1] or "[]")[1:-1]).get("align", "right")
                    aligns += {"middle": "c", "left": "r", "center": "c"}.get(align, "l")
            lines.append(cells)
            if head and body and r.start() < body.start():
                heads += 1
        return aligns, lines, heads

    def _one_table(self, text: str):
        if m := re.search(r"\\starttabulate\s*(?:\[([^\]]*)\])?(?:\[[^\]]*\])?(.*?)\\stoptabulate", text, re.S):
            return self._tabulate(m[2], m[1] or "|l|")
        if m := re.search(r"\\starttable\s*\[([^\]]*)\](.*?)\\stoptable", text, re.S):
            return self._tabulate(m[2], m[1])
        if "\\bTABLE" in text:
            return self._natural(text, "TR", "TD|TH|TC|TN")
        if "\\startxtable" in text:
            return self._natural(text, "xrow", "xcell")
        return None

    def c_starttabulate(self):
        template = self.given() or "|l|"
        self.given()
        return _table(*self._tabulate(self.up_to("stoptabulate"), template), None, "")

    def c_starttable(self):
        template = self.given() or "|l|"
        return _table(*self._tabulate(self.up_to("stoptable"), template), None, "")

    def c_bTABLE(self):
        self.given()
        return _table(*self._natural(self.up_to("eTABLE"), "TR", "TD|TH|TC|TN"), None, "")

    def c_startxtable(self):
        self.given()
        return _table(*self._natural(self.up_to("stopxtable"), "xrow", "xcell"), None, "")

    def _placed(self, title: str | None, label: str, inside: str) -> str:
        if found := self._one_table(inside):
            return _table(*found, title or None, label)
        picture = self.sub(inside).strip()
        said = f"\\caption{{{title}}}" if title else ""
        return f"\n\n\\begin{{figure}}[htbp]\n\\centering\n{picture}\n{said}{f'{chr(92)}label{{{label}}}' if label else ''}\n\\end{{figure}}\n\n"

    def _startplace(self, kind: str) -> str:
        o = options(self.given() or "")
        title = self.sub(o.get("title", "") or o.get("caption", ""))
        return self._placed(title, o.get("reference", ""), self.up_to("stopplace" + kind))

    def c_startplacetable(self):
        return self._startplace("table")

    def c_startplacefigure(self):
        return self._startplace("figure")

    def _place(self) -> str:
        first, label = self.given(), self.given()
        title = self.sub(self.group()) if self.has_group() else ""
        self.spaces()
        if self.text[self.at : self.at + 1] == "{":
            inside = self.group()
        elif m := re.compile(r"\\(start\w+|bTABLE)").match(self.text, self.at):
            stop = "\\" + ("eTABLE" if m[1] == "bTABLE" else m[1].replace("start", "stop", 1))
            end = self.text.find(stop, self.at)
            end = len(self.text) if end < 0 else end + len(stop)
            inside, self.at = self.text[self.at : end], end
        elif m := re.compile(r"\\externalfigure\s*(?:\[[^\]]*\])+").match(self.text, self.at):
            inside, self.at = m[0], m.end()
        else:
            inside = ""
        del first
        return self._placed("" if title.strip() == "none" else title, label or "", inside)

    c_placetable = c_placefigure = _place

    def c_externalfigure(self):
        name, o = self.given() or "", options(self.given() or "")
        width = re.sub(r"\\(?:textwidth|hsize|makeupwidth)", r"\\linewidth", o.get("width", ""))
        return f"\\includegraphics{f'[width={width}]' if re.fullmatch(r'[0-9.]*(?:[a-z]{2}|{0}linewidth)'.replace('{0}', chr(92) * 2), width) else ''}{{{name}}}"


def literal(text: str) -> str:
    """A text in LaTeX that shows exactly these characters."""
    signs = {"\\": "\\textbackslash{}", "{": "\\{", "}": "\\}", "~": "\\textasciitilde{}", "^": "\\textasciicircum{}", "%": "\\%", "$": "\\$",
             "#": "\\#", "&": "\\&", "_": "\\_"}  # fmt: skip
    return "".join(signs.get(c, c) for c in text)


def _url(address: str) -> str:
    return re.sub(r"(?<!\\)([%#])", r"\\\1", address)


_FENCES = {"(": "pmatrix", "[": "bmatrix", "\\{": "Bmatrix", "\\lbrace": "Bmatrix", "|": "vmatrix", "\\vert": "vmatrix", "\\|": "Vmatrix", "\\Vert": "Vmatrix"}


_LINED = {"align": "aligned", "mathalignment": "aligned", "cases": "cases", "mathcases": "cases", "matrix": "matrix", "mathmatrix": "matrix"}
_INNER = re.compile(
    rf"\\start(?P<name>{'|'.join(_LINED)})(?![A-Za-z])\s*(?P<how>\[(?:[^\[\]{{}}]|\{{(?:\\.|[^{{}}\\])*\}})*\])?"
    rf"(?P<body>(?:(?!\\start(?:{'|'.join(_LINED)})(?![A-Za-z])).)*?)\\stop(?P=name)(?![A-Za-z])",
    re.S,
)


def context_math(tex: str) -> str:
    tex = re.sub(r"(?<!\\)%[^\n]*", "", tex)
    tex = re.sub(r"\\mfunction\s*\{([^{}]*)\}(\\limits)?", lambda m: f"\\operatorname{'*' if m[2] else ''}{{{m[1]}}}", tex)

    def made(m: re.Match) -> str:
        env = _LINED[m["name"]]
        o = options((m["how"] or "[]")[1:-1])
        left = re.sub(r"^\\left\s*", "", o.get("left", "")).strip().replace("\\,", "")
        fence = _FENCES.get(left, "matrix") if env == "matrix" else env
        rows = []
        for line in re.split(r"\\NR(?![A-Za-z])(?:\[[^\]]*\])?", m["body"]):
            cells = [c.strip() for c in re.split(r"\\(?:NC|MC)(?![A-Za-z])", line)]
            if any(cells):
                rows.append(" & ".join(cells[1:]))
        return f"\\begin{{{fence}}} " + " \\\\ ".join(rows) + f" \\end{{{fence}}}"

    n = 1
    while n:  # the innermost first
        tex, n = _INNER.subn(made, tex)
    return tex


# ── Plain TeX ──

_QUIET = re.compile(
    r"noindent|indent|smallskip|medskip|bigskip|smallbreak|medbreak|bigbreak|goodbreak|nobreak|break|vfill|vfil|hfill|hfil|hss|vss|eject|supereject|nopagenumbers|relax|"
    r"raggedright|raggedbottom|narrower|begingroup|endgroup|bgroup|egroup|ignorespaces|frenchspacing|leavevmode|par|endgraf|strut|null|global|headline|footline|magnification|"
    r"baselineskip|parskip|parindent|hsize|vsize|hoffset|voffset|leftskip|rightskip|topskip|pageno|vskip|hskip|kern|penalty|tolerance|hyphenpenalty|input|font|eightpoint|tenpoint|"
    r"twelvepoint|filbreak|allowbreak|negthinspace|advance|normalbaselines|obeylines|mainlanguage"
)


class Plain(Reader):
    FONTS = {k: v for k, v in FONTS.items() if k != "ss"}  # that is a letter here

    def read(self) -> str:
        text = self.text
        if m := re.search(r"^% language: (\w+)", text, re.M):
            self.lang = m[1]
        if BEGIN in text and END in text:
            a, b = text.index(BEGIN), text.index(END) + len(END)
            text = text[:a] + text[b:]
        text = re.sub(r"^((?:[^%\\\n]|\\[^\n])*)\\(?:bye|end)(?![A-Za-z]).*", r"\1", text, count=1, flags=re.S | re.M)
        for name, file in re.findall(r"\\font\s*\\([A-Za-z]+)\s*=?\s*([A-Za-z]\w*)", text):
            kind = next((k for k, begins in _FACES.items() if file.lower().startswith(begins)), "")
            self.FONTS = {**self.FONTS, name: kind}
        kept = []
        at = 0
        for m in re.finditer(r"\\def\s*\\([A-Za-z]+)((?:#\d)*)\s*(?=\{)", text):
            if m.start() < at:
                continue
            end = _balanced(text, m.end())
            self.define(m[1], m[2].count("#"), text[m.end() + 1 : end - 1])
            kept.append(text[at : m.start()])
            at = end
        self.text = "".join([*kept, text[at:]])
        return self.document(self.paragraphs(self.run()))

    def paragraphs(self, text: str) -> str:
        """Items stand alone in Plain TeX; LaTeX wants them in a list, which a paragraph without a mark ends."""
        out: list[str] = []
        stack: list[tuple[int, str]] = []

        def close(level: int) -> None:
            while stack and stack[-1][0] >= level:
                out.append(f"\\end{{{stack.pop()[1]}}}")

        for part in re.split(r"(\x02\d[^\x03]*\x03)", text):
            if m := re.fullmatch(r"\x02(\d)([^\x03]*)\x03", part, re.S):
                level, mark = int(m[1]), m[2].strip()
                if level == 9:  # a term
                    if not stack or stack[-1][1] != "description":
                        close(1)
                        out.append("\\begin{description}")
                        stack.append((1, "description"))
                    out.append(f"\\item[{{{mark}}}] ")
                    continue
                if not mark:
                    close(level + 1)
                    out.append("\n\n")
                    continue
                kind = _mark(mark)
                close(level + 1)
                if not stack or stack[-1][0] < level or stack[-1][1] != kind[0]:
                    close(level)
                    how = [*([f"label={kind[1]}"] if kind[1] else []), *([f"start={kind[2]}"] if kind[2] > 1 else [])]
                    out.append(f"\\begin{{{kind[0]}}}{f'[{chr(44).join(how)}]' if how else ''}")
                    stack.append((level, kind[0]))
                out.append("\\item " + (f"[{mark}] " if kind[0] == "itemize" and "bullet" not in mark and mark not in ("--", "-", "$-$", "$\\cdot$", "$\\circ$") else ""))
                continue
            if stack:
                inside, gap, rest = part.partition("\n\n")
                # Verbatim text and formulas after an item without a gap belong to it.
                out.append(inside.strip() + "\n")
                if gap:
                    if rest.strip():
                        close(1)
                        out.append("\n" + rest)
                    else:
                        out.append("")
            else:
                out.append(part)
        close(1)
        return "\n".join(out) if stack or any("\\item" in x for x in out) else "".join(out)

    def command(self, name: str) -> str:
        if name in ("u", "v", "H", "c", "d", "b", "t") or name in "\"'`^~=." and not name.isalpha():
            return _accented(self, name)
        if name in ("ogonek", "ring"):
            return _accented(self, {"ogonek": "k", "ring": "r"}[name])
        if name in ("char",):
            return self.c_char()
        if name in _SAME:
            if name.isalpha():
                self.spaces(False)
                if self.text.startswith("{}", self.at):
                    self.at += 2
                return f"\\{name}{{}}"
            return "" if name == "/" else "\\-" if name == "-" else "\\" + name
        if name in (" ", "\n"):
            return " "
        if name in ("dots", "ldots"):
            if self.text.startswith("{}", self.at):
                self.at += 2
            return "\\ldots{}"
        if name in ("thinspace", ","):
            if self.text.startswith("{}", self.at):
                self.at += 2
            return "\\,"
        if name in ("quad", "qquad", "enspace", "enskip", "space"):
            self.at += 2 if self.text.startswith("{}", self.at) else 0
            return " "
        if name in ("leftguillemet", "rightguillemet", "euro"):
            self.at += 2 if self.text.startswith("{}", self.at) else 0
            return {"leftguillemet": "«", "rightguillemet": "»", "euro": "€"}[name]
        if name in ("item", "itemitem", "itemitemitem"):
            mark = self.group()
            if roman := re.fullmatch(r"(\\uppercase\s*(?:\\expandafter)?\s*\{)?\s*\\romannumeral\s*(\d+)\s*\}?(.?)", mark.strip()):
                mark = f"@{'R' if roman[1] else 'r'}{roman[2]}"
            else:
                mark = self.sub(mark)
            return f"\x02{name.count('item')}{mark}\x03"
        if _QUIET.fullmatch(name):
            return self.quiet(name)
        return self.drop(name)

    def quiet(self, name: str) -> str:
        if name == "font":
            self.at = re.compile(r"\s*\\([A-Za-z]+)\s*=?[^\n]*").match(self.text, self.at).end()
            return ""
        if name == "input":
            m = re.compile(r"\s*(?:\{[^}]*\}|\S+)").match(self.text, self.at)
            if m and not re.search(r"amssym|epsf|graphicx|miniltx", m[0]):
                self.unknown.add("input")
            self.at = m.end() if m else self.at
            return ""
        if name in ("headline", "footline"):
            self.at = re.compile(r"\s*=?").match(self.text, self.at).end()
            self.group()
            return ""
        if name in ("par", "endgraf", "smallbreak", "medbreak", "bigbreak", "eject", "goodbreak") or name.endswith("skip") and name[0] in "smb" and name[:3] in ("sma", "med", "big"):
            return "\n\n"
        if name == "break":
            return "\\\\\n"
        # An amount: \vskip 2pt plus 1fil, \baselineskip=12pt, \magnification=\magstep1, \advance\pageno by 1
        m = re.compile(
            r"\s*(?:\\\w+\s*)?(?:(?:=|by)\s*)?-?(?:[\d.]+(?:\s*true)?(?:\s*(?:pt|in|cm|mm|em|ex|pc|bp|sp|fill?l?)|\s*)|\\magstep\w*\s*\d?|\\\w+skip|\\\w+indent)(?:\s*(?:plus|minus)\s*-?[\d.]+\s*[a-z]+)*"
        ).match(self.text, self.at)
        if name not in ("noindent", "leavevmode", "strut", "null", "relax", "hfil", "hfill", "narrower", "indent", "ignorespaces", "begingroup", "endgroup") and m:
            self.at = m.end()
        self.spaces(False)
        if name == "hfil" and self.text.startswith("\\break", self.at):
            self.at += len("\\break")
            return "\\\\\n"
        return ""

    def c_char(self):
        m = re.compile(r"\s*(?:`\\?(.)|'([0-7]+)|\"([0-9A-F]+)|(\d+))\s?").match(self.text, self.at)
        if not m:
            return ""
        self.at = m.end()
        if self.text.startswith("{}", self.at):
            self.at += 2
        return literal(m[1] or chr(int(m[2], 8) if m[2] else int(m[3], 16) if m[3] else int(m[4])))

    # ── headings and the front ──

    def c_beginsection(self):
        m = re.compile(r"(.*?)(?:\\par(?![A-Za-z])|\n[ \t]*\n|\Z)", re.S).match(self.text, self.at)
        self.at = m.end()
        title = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", m[1].strip())
        return f"\n\n\\section{'' if title != m[1].strip() else '*'}{{{self.sub(title)}}}\n\n"

    def _heading(self, name: str) -> str:
        return f"\n\n\\{name}{{{self.sub(self.group()).strip()}}}{self.label()}\n\n"

    def label(self) -> str:
        m = re.compile(r"\s*\\label\s*\{([^}]*)\}").match(self.text, self.at)
        if not m:
            return ""
        self.at = m.end()
        return f"\\label{{{m[1]}}}"

    def c_section(self):
        return self._heading("section")

    def c_subsection(self):
        return self._heading("subsection")

    def c_subsubsection(self):
        return self._heading("subsubsection")

    def c_unnumbered(self):
        return self._heading("section*")

    def c_title(self):
        self.front["title"] = self.sub(self.group())
        return ""

    def c_author(self):
        self.front.setdefault("author", []).append(self.sub(self.group()))
        return ""

    def c_date(self):
        self.front["date"] = self.sub(self.group())
        return ""

    def c_beginabstract(self):
        self.group()
        self.front["abstract"] = self.sub(self.up_to("endabstract")).strip()
        return ""

    def c_centerline(self):
        return "\n\n" + self.sub(self.group()).strip() + "\n\n"

    c_leftline = c_rightline = c_line = c_centerline

    # ── words ──

    def c_high(self):
        return f"\\textsuperscript{{{self.sub(self.group())}}}"

    def c_low(self):
        return f"\\textsubscript{{{self.sub(self.group())}}}"

    def c_under(self):
        return f"\\uline{{{self.sub(self.group())}}}"

    def c_strike(self):
        return f"\\sout{{{self.sub(self.group())}}}"

    def c_hbox(self):
        self.at = re.compile(r"\s*(?:(?:to|spread)\s*[\d.]*\s*(?:\\\w+|[a-z]{2}))?").match(self.text, self.at).end()
        return self.sub(self.group())

    c_vbox = c_vtop = c_rlap = c_llap = c_hbox

    def c_ref(self):
        return f"\\ref{{{self.group()}}}"

    def c_eqref(self):
        return f"\\eqref{{{self.group()}}}"

    def c_label(self):
        return f"\\label{{{self.group()}}}"

    def c_href(self):
        address = self.group()
        return f"\\href{{{_url(address)}}}{{{self.sub(self.group())}}}"

    def c_footnote(self):
        self.group()
        return f"\\footnote{{{self.sub(self.group()).strip()}}}"

    c_vfootnote = c_footnote

    def c_term(self):
        return f"\x029{self.sub(self.group())}\x03"

    def c_begincentered(self):
        return f"\n\n\\begin{{center}}\n{self.paragraphs(self.sub(self.up_to('endcentered', 'begincentered'))).strip()}\n\\end{{center}}\n\n"

    def c_beginquote(self):
        return f"\n\n\\begin{{quote}}\n{self.paragraphs(self.sub(self.up_to('endquote', 'beginquote'))).strip()}\n\\end{{quote}}\n\n"

    def c_beginverbatim(self):
        return "\n\\begin{verbatim}\n" + self.up_to("endverbatim").strip("\n") + "\n\\end{verbatim}\n"

    def c_proclaim(self):
        m = re.compile(r"(.*?)\.\s+(.*?)(?:\\par(?![A-Za-z])|\n[ \t]*\n|\Z)", re.S).match(self.text, self.at)
        if not m:
            return ""
        self.at = m.end()
        return f"\n\n\\textbf{{{self.sub(m[1]).strip()}.}} \\emph{{{self.sub(m[2]).strip()}}}\n\n"

    def c_hrule(self):
        self.at = re.compile(r"(?:\s*(?:height|depth|width)\s*[\d.]*\s*(?:[a-z]{2}|\\\w+))*").match(self.text, self.at).end()
        return "\n\n\\rule{\\linewidth}{0.4pt}\n\n"

    # ── pictures and tables ──

    def c_picture(self):
        width, name = self.group(), self.group()
        width = re.sub(r"\\hsize", r"\\linewidth", width.replace("width", "", 1)).strip()
        return f"\\includegraphics{f'[width={width}]' if width else ''}{{{name}}}"

    def c_midinsert(self):
        inside = self.up_to("endinsert")
        m = re.search(r"\\figurecaption\s*\{([^}]*)\}\s*(?=\{)", inside)
        if not m:
            return f"\n\n{self.sub(inside)}\n\n"
        end = _balanced(inside, m.end())
        picture, said = self.sub(inside[: m.start()]).strip(), self.sub(inside[m.end() + 1 : end - 1])
        label = f"\\label{{{m[1]}}}" if m[1] else ""
        return f"\n\n\\begin{{figure}}[htbp]\n\\centering\n{picture}\n{f'{chr(92)}caption{{{said}}}' if said else ''}{label}\n\\end{{figure}}\n\n"

    c_topinsert = c_pageinsert = c_midinsert

    def c_halign(self):
        self.at = re.compile(r"\s*(?:to\s*[\d.]*\s*(?:\\\w+|[a-z]{2}))?").match(self.text, self.at).end()
        return self.table(self.group())

    def table(self, text: str) -> str:
        rows, heads = [], 0
        aligns = ""
        text, kept = _hide(text)
        for i, line in enumerate(re.split(r"\\(?:cr|crcr)(?![A-Za-z])", text)):
            if i == 0:
                for col in re.split(r"(?<!\\)&", line):
                    before, _, after = col.partition("#")
                    left, right = "\\hfil" in before or "\\hss" in before, "\\hfil" in after or "\\hss" in after
                    aligns += "c" if left and right else "r" if left else "l"
                continue
            while m := re.match(r"\s*\\noalign\s*(?=\{)", line):
                end = _balanced(line, m.end())
                if "\\hrule" in line[m.end() : end] and len(rows) == 1:
                    heads = 1
                line = line[end:]
            if line.strip():
                cells = [re.sub(r"\\(?:hfill?|strut|omit)(?![A-Za-z])", "", c) for c in re.split(r"(?<!\\)&", line)]
                rows.append([self.sub(_show(c, kept)).strip() for c in cells])
        if heads:
            rows[0] = [re.sub(r"^\\textbf\{([^{}]*)\}$", r"\1", c) for c in rows[0]]
        said, label = None, ""
        self_at = re.compile(r"\s*(?:\$\$\s*)?\\tablecaption\s*\{([^}]*)\}\s*(?=\{)").match(self.text, self.at)
        if self_at:
            end = _balanced(self.text, self_at.end())
            said, label = self.sub(self.text[self_at.end() + 1 : end - 1]), self_at[1]
            self.at = end
        return _table(aligns, rows, heads, said, label)

    # ── formulas ──

    def display(self, tex: str, label: str | None = None) -> str:
        if m := re.search(r"\\halign(?![A-Za-z])", tex):  # a table in the middle of the page
            at = tex.index("{", m.end())
            return self.table(tex[at + 1 : _balanced(tex, at) - 1])
        if m := re.search(r"\\eqno\s*\\formulanumber\s*\{([^}]*)\}\s*$", tex):
            tex, label = tex[: m.start()], m[1]
        elif m := re.search(r"\\(?:l?eqno)(?![A-Za-z])\s*(.*)$", tex, re.S):
            tex, label = tex[: m.start()], ""
        if "\\eqalignno" in tex and label is None:
            label = ""
        return super().display(tex, label)

    def math(self, tex: str) -> str:
        return plain_math(tex)


_FACES = {"textbf": ("cmbx", "cmb1", "ecbx", "ptmb", "phvb"), "emph": ("cmti", "cmsl", "ecti", "ecsl", "ptmri", "ptmro"), "texttt": ("cmtt", "ectt", "pcrr"),
          "textsc": ("cmcsc", "eccc")}  # fmt: skip


def _mark(mark: str) -> tuple[str, str, int]:
    """What kind of list an item with this mark is in; how it counts, and from where."""
    bare = re.sub(r"[().\s{}]", "", mark)
    around = re.fullmatch(r"(\(?)[^().\s]+(\)|\.)?", mark.strip().strip("{}").strip())
    before, after = (around[1], around[2] or "") if around else ("", ".")
    if bare.isdigit():
        return "enumerate", "" if (before, after) in (("", "."), ("", "")) else f"{before}\\arabic*{after}", int(bare)
    if m := re.fullmatch(r"@([rR])(\d+)", bare):
        return "enumerate", "\\roman*." if m[1] == "r" else "\\Roman*.", int(m[2])
    if len(bare) == 1 and bare.isalpha() and bare.isascii() and bare != mark.strip():
        return "enumerate", f"{before}\\{'alph' if bare.islower() else 'Alph'}*{after}", ord(bare.lower()) - 96
    if re.fullmatch(r"[ivxlc]+", bare):
        n = 0
        value = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
        for a, b in zip(bare, bare[1:] + "i"):  # noqa: B905
            n += -value[a] if value[a] < value[b] else value[a]
        return "enumerate", f"{before}\\roman*{after}", max(n, 1)
    return "itemize", "", 1


def _groups(tex: str, name: str, make) -> str:
    """\\name{…} by what `make` makes of the inside, the innermost first."""
    pattern = re.compile(rf"\\{name}\s*(?=\{{)")
    at = len(tex)
    while found := [m for m in pattern.finditer(tex, 0) if m.start() < at]:
        m = found[-1]
        end = _balanced(tex, m.end())
        tex = tex[: m.start()] + make(tex[m.end() + 1 : end - 1]) + tex[end:]
        at = m.start()
    return tex


def _as_formula(text: str) -> str:
    """Text with formulas between dollars as part of a formula."""
    text, kept = _hide(re.sub(r"\\hbox\s*\{([^{}]*)\}", r"\1", text.strip()))
    parts = re.split(r"\x04(\d+)\x05", text)
    return "".join(kept[int(p)][1:-1] if i % 2 else f"\\text{{{p}}}" if p.strip() else p for i, p in enumerate(parts))


def plain_math(tex: str) -> str:
    """Plain TeX's own words for formulas in LaTeX's."""
    tex = re.sub(r"(?<!\\)%[^\n]*", "", tex)

    def rows(inside: str) -> str:
        return " \\\\ ".join(line.strip() for line in re.split(r"\\(?:cr|crcr)(?![A-Za-z])", inside) if line.strip())

    for name, env in (("pmatrix", "pmatrix"), ("cases", "cases"), ("matrix", "matrix"), ("eqalignno", "aligned"), ("eqalign", "aligned"), ("displaylines", "gathered")):

        def made(inside: str, env=env, name=name) -> str:
            if name == "eqalignno":  # the third column is the number
                inside = "\\cr".join("&".join(re.split(r"(?<!\\)&", line)[:2]) for line in re.split(r"\\cr(?![A-Za-z])", inside))
            if name == "cases":  # what stands in its second column is text
                inside = "\\cr".join("&".join([c if i != 1 else _as_formula(c) for i, c in enumerate(re.split(r"(?<!\\)&", line))])
                                     for line in re.split(r"\\cr(?![A-Za-z])", inside))  # fmt: skip
            return f"\\begin{{{env}}} {rows(inside)} \\end{{{env}}}"

        tex = _groups(tex, name, made)
    for left, env in (("\\[", "bmatrix"), ("\\\\\\{", "Bmatrix"), ("\\|", "vmatrix"), ("\\\\\\|", "Vmatrix")):
        right = {"bmatrix": "\\]", "Bmatrix": "\\\\\\}", "vmatrix": "\\|", "Vmatrix": "\\\\\\|"}[env]
        tex = re.sub(rf"\\left\s*{left}\s*\\begin\{{matrix\}}((?:(?!\\begin\{{matrix\}}).)*?)\\end\{{matrix\}}\s*\\right\s*{right}",
                     lambda m, env=env: f"\\begin{{{env}}}{m[1]}\\end{{{env}}}", tex, flags=re.S)  # fmt: skip
    # \root 3 \of {x}
    while m := re.search(r"\\root(?![A-Za-z])\s*(\S.{0,500}?)\s*\\of(?![A-Za-z])\s*(\{|\\[A-Za-z]+|.)", tex, re.S):
        end = _balanced(tex, m.start(2)) if m[2] == "{" else m.end()
        inside = tex[m.start(2) + 1 : end - 1] if m[2] == "{" else m[2]
        tex = f"{tex[: m.start()]}\\sqrt[{m[1]}]{{{inside}}}{tex[end:]}"
    # {\bf x}
    for font, name in (("bf", "mathbf"), ("rm", "mathrm"), ("it", "mathit"), ("tt", "mathtt"), ("cal", "mathcal"), ("Bbb", "mathbb"), ("frak", "mathfrak"), ("sevenrm", "mathrm")):
        at = 0
        while m := re.compile(rf"\{{\s*\\{font}(?![A-Za-z])\s*").search(tex, at):
            end = _balanced(tex, m.start())
            tex = f"{tex[: m.start()]}\\{name}{{{tex[m.end() : end - 1]}}}{tex[end:]}"
            at = m.start() + 1
        tex = re.sub(rf"\\{font}(?![A-Za-z])\s*(\{{[^{{}}]*\}}|[A-Za-z0-9])", lambda m, n=name: f"\\{n}{{{m[1].strip('{}')}}}", tex) if font in ("Bbb", "frak", "cal") else tex
    tex = re.sub(r"\\operator\s*\{", r"\\operatorname{", tex)
    tex = re.sub(r"\\mathop\s*\{\s*\\mathrm\{([^{}]*)\}\s*\}(?:\\nolimits)?", r"\\operatorname{\1}", tex)
    tex = re.sub(r"\\mathop\s*\{\\rm\s+([^{}]*)\}(\\limits)?", lambda m: f"\\operatorname{'*' if m[2] else ''}{{{m[1]}}}", tex)
    tex = re.sub(r"\\hbox\s*\{", r"\\text{", tex)
    tex = re.sub(r"\\oalign|\\displaystyle(?![A-Za-z])\s*", "", tex)
    return _over(tex)


def _over(tex: str) -> str:
    """{a \\over b} and {n \\choose k}, of any depth."""
    for word, name in (("over", "\\frac"), ("choose", "\\binom")):
        while m := re.search(rf"\\{word}(?![A-Za-z])\s*", tex):
            # The group around it: back to a brace that is still open.
            depth, start = 0, m.start()
            while start > 0:
                start -= 1
                c, escaped = tex[start], start > 0 and tex[start - 1] == "\\"
                if escaped or c not in "{}":
                    continue
                if c == "}":
                    depth += 1
                elif depth:
                    depth -= 1
                else:
                    break
            else:
                start = -1
            end = _balanced(tex, start) if start >= 0 else len(tex) + 1
            made = f"{name}{{{tex[start + 1 : m.start()].strip()}}}{{{tex[m.end() : end - 1].strip()}}}"
            # What the braces belong to keeps them: x^{a \over b}, \sqrt{a \over b}.
            wants = start > 0 and re.search(r"(?:[\^_]|\\(?:sqrt(?:\[[^\]]*\])?|math\w+|\w*hat|bar|vec|tilde|widetilde|\w*dot|\w*(?:line|brace)|acute|grave|check|breve))\s*$", tex[:start])
            tex = tex[: max(start, 0)] + (f"{{{made}}}" if wants else made) + tex[end:]
    return tex


def read(text: str, family: str) -> tuple[str, set[str]]:
    """The document in LaTeX, and the commands that were not understood."""
    r = {"context": Context, "plain": Plain}[family](text)
    return low_quotes(r.read()), r.unknown
