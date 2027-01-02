"""One form for documents on their way from one format to another.

Pandoc reads a document into a tree. What it makes of labels, references, captions, and numbered formulas depends on the
format and on Pandoc's version, and some of it gets lost when the tree is written. `prepare_*` puts a source into words that
Pandoc understands, `tidy` brings its tree into the form below, and `ready_for` says the same in the words of the target.

  headings, tables, figures   carry their label as their id
  numbered formulas           Span (label, ["formula"]) [Math DisplayMath]; those without a number are not in a Span
  references                  Link with reference-type "ref" or "eqref" (in parentheses) and reference = the label
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from . import formula, rewrite, textfile
from .calm import calmly
from .project import CONTEXT_SUFFIXES

AUTO, BARE = "opentex-ref-auto:", "opentex-ref-bare:"  # a reference with its word ("Section 1") or without
CITE = "opentex-cite"  # Pandoc reads Typst's citations, but neither a page nor that the author belongs to the sentence
WORDS = {
    "en": {"head": "Section", "formula": "Equation", "table": "Table", "figure": "Figure"},
    "de": {"head": "Abschnitt", "formula": "Gleichung", "table": "Tabelle", "figure": "Abbildung"},
}
REFERENCES = {"de": "Literatur", "es": "Referencias", "fr": "Références", "it": "Riferimenti bibliografici", "pt": "Referências", "nl": "Referenties"}
ABSTRACT = {"en": "Abstract", "de": "Zusammenfassung", "es": "Resumen", "fr": "Résumé", "it": "Sommario", "pt": "Resumo", "nl": "Samenvatting", "pl": "Streszczenie"}


BLOCKS = {"Plain", "Para", "LineBlock", "CodeBlock", "RawBlock", "BlockQuote", "OrderedList", "BulletList", "DefinitionList", "Header",
          "HorizontalRule", "Table", "Figure", "Div"}  # fmt: skip
INLINES = {"Str", "Emph", "Underline", "Strong", "Strikeout", "Superscript", "Subscript", "SmallCaps", "Quoted", "Cite", "Code", "Space",
           "SoftBreak", "LineBreak", "Math", "RawInline", "Link", "Image", "Note", "Span"}  # fmt: skip

# ── making pieces of the tree ──


def el(kind: str, content=None) -> dict:
    return {"t": kind} if content is None else {"t": kind, "c": content}


def raw(fmt: str, text: str, block: bool = False) -> dict:
    return el("RawBlock" if block else "RawInline", [fmt, text])


def words(text: str) -> list[dict]:
    out: list[dict] = []
    for i, w in enumerate(text.split(" ")):
        out += ([el("Space")] if i else []) + ([el("Str", w)] if w else [])
    return out


def reference(kind: str, label: str) -> dict:
    return el("Link", [["", [], [["reference-type", kind], ["reference", label]]], [el("Str", f"[{label}]")], ["#" + label, ""]])


def reference_of(x: dict) -> tuple[str, str] | None:
    if x.get("t") != "Link":
        return None
    given = dict(x["c"][0][2])
    return (given["reference-type"], given["reference"]) if given.get("reference") else None


def plain_text(x) -> str:
    """The words of a part of the tree."""
    if isinstance(x, list):
        return "".join(plain_text(i) for i in x)
    if not isinstance(x, dict):
        return ""
    kind, c = x.get("t"), x.get("c")
    if kind == "Str":
        return c
    if kind in ("Space", "SoftBreak", "LineBreak"):
        return " "
    if kind in ("Code", "Math", "CodeBlock"):
        return c[1]
    return plain_text(c)


_PIECES = BLOCKS | INLINES


def walk(x, change):
    """Every list of pieces, the innermost first, goes through `change`, which returns the list to put in its place."""
    # A long document has millions of parts, most of them words and spaces, so this avoids every call that is not needed.
    if isinstance(x, list):
        out = [walk(i, change) if isinstance(i, (list, dict)) else i for i in x]
        for i in out:
            if not isinstance(i, dict) or i.get("t") not in _PIECES:
                return out
        return change(out) if out else out
    if isinstance(x, dict):
        return {k: walk(v, change) if isinstance(v, (list, dict)) else v for k, v in x.items()}
    return x


# ── LaTeX before Pandoc reads it ──

_CODE = re.compile(
    r"\\begin\{(verbatim\*?|Verbatim|lstlisting|minted|alltt|comment)\}.*?\\end\{\1\}|\\verb\*?([^A-Za-z\s*]).*?\2|(?<!\\)%[^\n]*", re.S
)
_NUMBERED = re.compile(r"\\begin\{(equation|align|gather|multline|eqnarray|flalign|alignat)\}(.*?)\\end\{\1\}", re.S)


# Where text is not text: code, comments, and formulas.
_NO_TEXT = re.compile(
    _CODE.pattern.replace("\\2", "(?P=bar)").replace("([^A-Za-z\\s*])", "(?P<bar>[^A-Za-z\\s*])")
    + r"|\\\\|\\\[.*?\\\]|\\\(.*?\\\)|\\[^A-Za-z]|\$\$.*?\$\$|\$(?:\\.|[^$\\])*\$"
    r"|\\begin\{((?:equation|align|gather|multline|eqnarray|flalign|alignat|displaymath|math)\*?)\}.*?\\end\{\3\}",
    re.S,
)
# Characters that Pandoc leaves out without a word when they are written as commands.
CHARACTERS = {
    "textbar": "|", "textunderscore": "\\_", "textbraceleft": "\\{", "textbraceright": "\\}", "textquotedbl": '"', "textendash": "\u2013", "textemdash": "\u2014",
    "textellipsis": "…", "textperiodcentered": "·", "texteuro": "€", "euro": "€", "EUR": "€", "textcent": "¢", "texttrademark": "™", "textdagger": "†",
    "textdaggerdbl": "‡", "textperthousand": "‰", "texttimes": "×", "textdiv": "÷", "textpm": "±", "textminus": "−", "textonesuperior": "¹",
    "texttwosuperior": "²", "textthreesuperior": "³", "textordfeminine": "ª", "textordmasculine": "º", "guillemotleft": "«", "guillemotright": "»",
    "guilsinglleft": "‹", "guilsinglright": "›", "flqq": "«", "frqq": "»", "flq": "‹", "frq": "›", "quotedblbase": "„", "quotesinglbase": "‚", "glqq": "„",
    "grqq": "\u201c", "glq": "‚", "grq": "\u2018", "textexclamdown": "¡", "textquestiondown": "¿", "textvisiblespace": "␣", "textleftarrow": "←",
    "textrightarrow": "→", "textuparrow": "↑", "textdownarrow": "↓", "textnumero": "№", "textlnot": "¬", "textcurrency": "¤", "textohm": "Ω",
    "textasteriskcentered": "∗", "textinterrobang": "‽", "dh": "ð", "DH": "Ð", "th": "þ", "TH": "Þ", "ng": "ŋ", "NG": "Ŋ", "dj": "đ", "DJ": "Đ", "SS": "ẞ",
    "dag": "†", "ddag": "‡", "LaTeXe": "LaTeX2e", "thinspace": "\\,", "enspace": "\u2002", "quad": "\u2003", "qquad": "\u2003\u2003", "nobreakspace": "~", "IJ": "Ĳ",
    "ij": "ĳ", "textreferencemark": "※",
}  # fmt: skip
_CHARACTER = re.compile(rf"\\({'|'.join(sorted(CHARACTERS, key=len, reverse=True))})(?![A-Za-z@])(?:\{{\}}|[ \t]+)?")
# Boxes and the like: what is in them is text all the same.
_AROUND = {"fbox": "mbox", "frame": "mbox", "textls": "mbox", "marginpar": "footnote", "marginnote": "footnote", "sidenote": "footnote", "textmd": "mbox", "pageref": "ref",
           "Name": "mbox"}  # fmt: skip


@calmly
def low_quotes(tex: str) -> str:
    """Two commas are a quotation mark only in the encoding T1."""
    return outside_code(tex, lambda s: re.sub(r",,(?![\s,$])", "„", s), _FORMULAS_AND_CODE)


_FORMULAS_AND_CODE = re.compile(rf"(?:{_CODE.pattern})|(?:{formula._FORMULAS.pattern})", _CODE.flags | formula._FORMULAS.flags)


def outside_code(text: str, change, code: re.Pattern = _CODE) -> str:
    out, at = [], 0
    for m in code.finditer(text):
        out += [change(text[at : m.start()]), m[0]]
        at = m.end()
    return "".join([*out, change(text[at:])])


_READS = re.compile(r"\\(input|include|subfile|component|product)(?![A-Za-z@])\s*(?:\{([^{}]+)\}|([^\s\\{}\[\]%$,]+)[ \t]?)")


def whole(tex: str, folder: Path, root: Path, depth: int = 0) -> str:
    """The document with the files that it reads, those outside the project apart."""

    def put(m: re.Match) -> str:
        name = (m[2] or m[3]).strip()
        for path in (p for place in dict.fromkeys((folder, root)) for p in (place / name, *(place / (name + s) for s in (".tex", *CONTEXT_SUFFIXES)))):
            try:
                if path.suffix in (".tex", *CONTEXT_SUFFIXES) and root.resolve() in path.resolve().parents and path.is_file():
                    text = textfile.read(path)
                    # A part that can also stand by itself.
                    if inside := re.search(r"\\begin\s*\{document\}(.*?)\\end\s*\{document\}", text, re.S):
                        text = inside[1]
                    text = re.sub(r"\\(?:start|stop)(?:component|product)(?![A-Za-z])[ \t]*[^\s\\]*|\\(?:project|product|environment)[ \t]+[^\s\\]+", "", text)
                    return whole(text, folder, root, depth + 1)
            except OSError:
                pass
        return m[0]

    if depth > 8:
        return tex
    return outside_code(tex, lambda t: _READS.sub(put, t))


def _counting(m: re.Match) -> str:
    """How a list counts, in the words that Pandoc knows: [(a)], and a counter (enumitem's label= and start= are not among them)."""
    how, defined = m[1] or "", m[2] or ""
    out, shown = "\\begin{enumerate}", ""
    if kind := re.search(r"label\s*=\s*\{?((?:[^,\]{}\\]|\\(?:alph|Alph|roman|Roman|arabic)\s*\*)*)", how):
        shown = kind[1]
    elif defined:
        shown = defined
    elif how and "=" not in how:
        shown = how
    out += f"[{re.sub(_COUNTER, lambda k: _LIKE[k[1]], shown)}]" if re.search(_COUNTER, shown) else f"[{shown}]" if shown and shown == how else ""
    if start := re.search(r"start\s*=\s*(\d+)", how):
        out += f"\n\\setcounter{{enumi}}{{{int(start[1]) - 1}}}"
    return out + "\n"


_LIKE = {"alph": "a", "Alph": "A", "roman": "i", "Roman": "I", "arabic": "1"}
_COUNTER = r"\\(alph|Alph|roman|Roman|arabic)\s*(?:\*|\{enum[iv]+\})"
_LIST = re.compile(
    r"\\begin\{enumerate\}(?:\s*\[((?:[^\[\]]|\[[^\]]*\])*)\])?(?:\s*\\(?:def|renewcommand)\s*\{?\\labelenum[iv]+\}?\s*\{((?:[^{}]|\{[^{}]*\})*)\})?"
)


def _ready_text(tex: str) -> str:
    tex = _CHARACTER.sub(lambda m: CHARACTERS[m[1]], tex)
    tex = re.sub(rf"\\({'|'.join(_AROUND)})\s*(?:\[[^\]]*\])?(?=\{{)", lambda m: "\\" + _AROUND[m[1]], tex)
    tex = re.sub(r"\\(?:framebox|makebox|raisebox\s*\{[^{}]*\})(?:\s*\[[^\]]*\]){0,2}(?=\{)", r"\\mbox", tex)
    # Rules within tables, of which Pandoc makes cells.
    tex = re.sub(r"\\(?:cmidrule|cline|specialrule)\s*(?:\[[^\]]*\])?(?:\([^)]*\))?(?:\{[^}]*\})+|\\addlinespace(?:\[[^\]]*\])?", "", tex)
    return re.sub(r"\\setcounter\{enum[iv]+\}", r"\\setcounter{enumi}", _LIST.sub(_counting, tex))


_DESIGN = re.compile(
    r"maketitle|tableofcontents|listof\w+|(?:h|v|add|par|)space\w*|\w*skip|\w*fill?|\w*page\w*|noindent|indent|centering|ragged\w+|flushleft|flushright|tiny|scriptsize|footnotesize|"
    r"small|normalsize|large|Large|LARGE|huge|Huge|set\w*|\w*style|\w*color|definecolor|\w*rule|index|printindex|makeindex|glossary|label\w*|protect|phantomsection|hypertarget|"
    r"footnotemark|selectfont|font\w*|rm|sf|bf|normalfont|\w*family|\w*series|\w*shape|linebreak|sloppy|fussy|FloatBarrier|balance|appendix|frontmatter|mainmatter|backmatter|"
    r"add\w+|write|immediate|let|def|edef|gdef|global|begingroup|endgroup|makeat\w+|relax|\w*penalty|looseness|linespread|lineskip|baselineskip|hfuzz|IEEE(?!author)\w*|bibliography|"
    r"nocite|printbibliography|noaffiliation|hang\w+|\w+width|\w+height|markboth|markright|[be]group|corref|cortext|\w*running|short\w+|leftheader|journal\w*|copyright\w+|pubyear|access|DOI|"
    r"appnotes|bsp|lstset|tikz|tikzset|AtBegin\w+|usetikzlibrary|pgfplotsset|titleformat|titlespacing|fancy\w+|geometry|hypersetup|pagestyle|graphicspath|DeclareGraphics\w+|DeclareMath\w+|theoremstyle|newtheorem|numberwithin|allowdisplaybreaks|hline|toprule|midrule|bottomrule|today|/|-|,|!|;|:|@",
)
_QUIET_ENVIRONMENTS = {"multicols", "spacing", "singlespace", "doublespace", "onehalfspace", "landscape", "adjustwidth", "small", "footnotesize", "large", "sloppypar", "widetext",
                       "frontmatter", "acknowledgments", "keywords", "subfigure", "threeparttable", "center", "flushleft", "flushright", "wrapfigure", "appendices", "columns", "column", "titlepage", "acks", "acknowledgement",
                       "acknowledgements", "addendum", "methods", "affiliations", "tcolorbox"}  # fmt: skip


# Of what comes before the document begins, only this would be missed.
_ABOUT = {"affiliation", "affil", "institute", "address", "email", "orcid", "dedicatory", "authorsaffiliations", "Email"}


def skipped(log: list[dict], begin: int = 0) -> list[str]:
    """What Pandoc says it left out, without what is only the design. `begin` is the line at which the document begins."""
    out = []
    for m in log:
        if m.get("type") != "SkippedContent":
            continue
        if m.get("line", begin) < begin and not re.match(rf"\\(?:{'|'.join(_ABOUT)})(?![A-Za-z])", str(m.get("contents", "")).strip()):
            continue
        said = str(m.get("contents", "")).strip()
        if env := re.match(r"\\(begin|end)\{(\w+)\*?\}", said):
            if env[1] == "begin" and env[2] not in _QUIET_ENVIRONMENTS and not re.fullmatch(r"tikzpicture|pspicture|tikzcd|picture", env[2]):
                out.append(env[2])
        elif (name := re.match(r"\\([A-Za-z@]+)", said)) and not _DESIGN.fullmatch(name[1]):
            out.append(name[1])
    return out


def _ready_formulas(tex: str) -> str:
    tex = re.sub(r"(?:(?<!\s)\s+)?\\qedhere(?![A-Za-z])", "", tex)
    tex = re.sub(r"\\(coloneqq|eqqcolon)(?![A-Za-z])", lambda m: ":=" if m[1] == "coloneqq" else "=:", tex)
    tex = re.sub(r"\\(?:framebox|makebox)(?:\s*\[[^\]]*\]){1,2}(?=\{)", r"\\mbox", tex)  # within commands of the document's own too
    return re.sub(r"(\\begin\{(?:description|itemize|tcolorbox)\})\s*\[[^\]=]{0,2000}=[^\]]{0,5000}\]", r"\1", tex)


def named(names) -> list[str]:
    """Commands that did not come along, by their names."""
    names = sorted(set(names))
    return [", ".join("\\" + n for n in names[:6]) + (", …" if len(names) > 6 else "")] if names else []


@calmly
def prepare_latex(tex: str, take=None) -> str:
    """Give each numbered formula a label to be known by, refer to each by one label only, and put in Pandoc's words what it
    would leave out. `take` gets the text to take the drawings out."""
    if re.search(r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{beamer\}", tex):
        tex = rewrite.slides(tex)
    if "{tikzposter}" in tex:
        tex = rewrite.poster(tex)
    if take:
        tex = take(tex)
    tex = outside_code(tex, rewrite.small_drawings)
    tex = rewrite.bibliography(rewrite.front(rewrite.boxed_theorems(rewrite.delimiters(tex))))
    if "siunitx" in tex:
        tex = outside_code(rewrite.columns_of_numbers(tex), lambda t: rewrite.QUANTITY.sub(lambda q: f"${rewrite.quantities(q[0])}$", t), _NO_TEXT)
        tex = outside_code(tex, rewrite.quantities)
    tex = outside_code(tex, _ready_formulas)
    begin = re.search(r"^[^%\n]*?\\begin\s*\{document\}", tex, re.M)
    at = begin.end() if begin else 0
    front = re.sub(r"\\(title|author|date|thanks|subtitle|institute)\b(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*", lambda m: _ready_text(m[0]), tex[:at], count=0) if at else ""
    tex = front + outside_code(tex[at:], _ready_text, _NO_TEXT)
    taken = set(re.findall(r"\\label\{([^}]{0,2000})\}", tex))
    other: dict[str, str] = {}
    formulas: set[str] = set()
    n = 0

    def number(m: re.Match) -> str:
        nonlocal n
        body = re.sub(r"\\(?:notag|nonumber)(?![A-Za-z])", "", m[2])
        labels = re.findall(r"\\label\{([^}]{0,2000})\}", body)
        body = re.sub(r"(?:(?<!\s)\s+)?\\label\{[^}]{0,2000}\}", "", body)
        if not labels:
            n += 1
            while f"eq:{n}" in taken:
                n += 1
            labels = [f"eq:{n}"]
            taken.add(labels[0])
        other.update({x: labels[0] for x in labels[1:]})
        formulas.add(labels[0])
        lead = re.match(r"\{[^}]*\}", body) if m[1] == "alignat" else None
        rest = body[lead.end() :] if lead else body
        return f"\\begin{{{m[1]}}}{lead[0] if lead else ''}\\label{{{labels[0]}}}{rest}\\end{{{m[1]}}}"

    def refer(text: str) -> str:
        text = re.sub(r"\\(eqref|ref|autoref|cref|Cref)\{([^},]{0,2000})\}", lambda m: f"\\{m[1]}{{{other.get(m[2], m[2])}}}", text)
        return re.sub(r"\(\\ref\{([^}]{0,2000})\}\)", lambda m: f"\\eqref{{{m[1]}}}" if m[1] in formulas else m[0], text)

    tex = outside_code(tex, lambda t: re.sub(r"\\(?:notag|nonumber)(?![A-Za-z])", "", _NUMBERED.sub(number, t)))
    return outside_code(tex, refer)


# ── Typst before Pandoc reads it ──

_RAW = re.compile(r"(`{3,}).*?\1|`[^`\n]*`|(?<!:)//[^\n]*|/\*.*?\*/", re.S)
_HEADER = re.compile(r'^(?:#let horizontalrule = .*|#set (?:page|par|heading|math\.equation|text)\(.*\)|#show math\.equation.*)\n', re.M)


def _bracketed(text: str, at: int) -> int:
    """Where the [ … ] that begins at `at` ends, or -1."""
    depth = 0
    i = at
    while i < len(text):
        if text[i] == "\\":
            i += 1
        elif text[i] == "[":
            depth += 1
        elif text[i] == "]":
            depth -= 1
            if not depth:
                return i + 1
        i += 1
    return -1


@calmly
def prepare_typst(text: str) -> tuple[str, dict[str, object]]:
    """The text, and what its head says: title, authors, date, abstract, and language, each in Typst."""
    about: dict[str, object] = {}
    if m := re.search(r'^#set text\([^)\n]*lang: *"(\w+)"', text, re.M):
        about["lang"] = m[1]
    ours = text.startswith("#let horizontalrule")
    text = _HEADER.sub("", text) if ours else text

    def take(opening: str, start: int) -> tuple[str, int] | None:
        """The content of `opening`[…], with what closes the opening."""
        m = re.compile(r"\s*" + re.escape(opening)).match(text, start)
        end = _bracketed(text, m.end() - 1) if m else -1
        if end < 0:
            return None
        inside, after = text[m.end() : end - 1], end
        while text[after : after + 1] == "]":
            after += 1
        return inside.strip(), after

    if ours:
        at = 0
        if got := take('#align(center)[#text(1.5em, weight: "bold")[', at):
            about["title"], at = got
        authors = []
        while not re.match(r"\s*#align\(center\)\[\n", text[at:]) and not take("#align(center)[#text(1em)[", at) and not take("#align(center)[*", at) and (got := take("#align(center)[", at)):
            authors.append(got[0])
            at = got[1]
        if authors:
            about["author"] = authors
        if got := take("#align(center)[#text(1em)[", at):
            about["date"], at = got
        if (head := take("#align(center)[", at)) and re.fullmatch(r"\*[^*]+\*", head[0]) and (got := take("#pad(x: 2em)[", head[1])):
            about["abstract"], at = got
        text = text[at:]

    labels = set(re.findall(r"<([\w:.-]+)>", re.sub(r"\(\s*<[\w:.-]+>", "", _RAW.sub("", text))))  # but not those in #cite(<…>)

    def refer(t: str) -> str:
        def link(kind: str, label: str, more: str = "") -> str:
            return f'#link("{kind}{label}")[x]{more}'

        t = re.sub(r"#ref\(\s*<([\w:.-]+)>\s*,\s*supplement:\s*(?:none|\[\s*\])\s*,?\s*\)", lambda m: link(BARE, m[1]), t)
        t = re.sub(r"#ref\(\s*<([\w:.-]+)>\s*\)", lambda m: link(AUTO, m[1]), t)

        def cite(m: re.Match) -> str:
            form, page = re.search(r'form:\s*"(\w+)"', m[2]), re.search(r"supplement:\s*(\[[^\]]*\])", m[2])
            if (form and form[1] not in ("normal", "prose")) or not (form or page):
                return m[0]
            text_ = "-text" if form and form[1] == "prose" else ""
            return f'#link("{CITE}{text_}{"" if page else "-bare"}:{m[1]}"){page[1] if page else "[x]"}'

        t = re.sub(r"#cite\(\s*<([\w:.-]+)>((?:[^()\[\]]|\[[^\]]*\])*)\);?", cite, t)

        def at_sign(m: re.Match) -> str:
            name = m[1].rstrip(".:")
            rest = m[1][len(name) :]
            if name in labels:
                if m[2]:  # @label[word]
                    return f"{m[2][1:-1]}~{link(BARE, name)}{rest}" if m[2] != "[]" else link(BARE, name, rest)
                return link(AUTO, name, rest)
            if m[2] and not rest:
                return f'#link("{CITE}:{name}"){m[2]}'
            return f"#cite(<{name}>);{rest}{m[2] or ''}" if ":" in name else m[0]

        return re.sub(r"(?<![\w\\])@([\w:.-]*\w[\w:.-]*)(\[[^\]\n]*\])?", at_sign, t)

    return outside_code(text, refer, _RAW), about


# ── after reading ──

_LABEL = re.compile(r"(?:(?<!\s)\s+)?\\label\{([^}]{0,2000})\}\s*")
_AS = {"equation": "", "align": "aligned", "flalign": "aligned", "alignat": "aligned", "gather": "gathered", "multline": "gathered", "eqnarray": "aligned"}


def _formula(tex: str) -> tuple[str, str]:
    """The formula without its label and the environment that numbers it; and the label."""
    label = m[1] if (m := _LABEL.search(tex)) else ""
    tex = _LABEL.sub(" ", tex).strip()
    if m := re.fullmatch(r"\\begin\{(\w+)(\*?)\}(.*)\\end\{\1\2\}", tex, re.S):
        if m[1] in _AS and f"\\end{{{m[1]}{m[2]}}}" not in m[3]:
            body = m[3].strip()
            if m[1] == "alignat":
                body = re.sub(r"^\{\d+\}", "", body).strip()
            if m[1] == "eqnarray":
                body = "\\\\".join(re.sub(r"&(.*?)&", r"&\1", line, count=1, flags=re.S) for line in body.split("\\\\"))
            tex = f"\\begin{{{_AS[m[1]]}}}\n{body}\n\\end{{{_AS[m[1]]}}}" if _AS[m[1]] else body
    # The last line of an alignment needs no \\.
    return re.sub(r"\\\\\s*(\\end\{(?:aligned|gathered)\})$", r"\n\1", tex), label


def _is_formula(x: dict) -> bool:
    return x.get("t") == "Math" and x["c"][0]["t"] == "DisplayMath"


def _label_only(x: dict) -> str:
    return x["c"][0][0] if x.get("t") == "Span" and x["c"][0][0] and not x["c"][1] else ""


def _formulas(row: list[dict]) -> list[dict]:
    out: list[dict] = []
    for x in row:
        inside = [i for i in x["c"][1] if i.get("t") not in ("Space", "SoftBreak")] if x.get("t") == "Span" else []
        if len(inside) == 1 and (_is_formula(inside[0]) or inside[0].get("t") == "Span" and "formula" in inside[0]["c"][0][1]):
            if _is_formula(inside[0]):
                inside[0]["c"][1], label = _formula(inside[0]["c"][1])
                name = x["c"][0][0] or label
                out.append(el("Span", [[name, ["formula"], []], [inside[0]]]) if name else inside[0])
            else:
                out.append(inside[0])
        elif _is_formula(x):
            x["c"][1], label = _formula(x["c"][1])
            out.append(el("Span", [[label, ["formula"], []], [x]]) if label else x)
        elif (name := _label_only(x)) and out:
            back = len(out) - 1
            while back >= 0 and out[back].get("t") in ("Space", "SoftBreak"):
                back -= 1
            if back >= 0 and _is_formula(out[back]):
                out[back:] = [el("Span", [[name, ["formula"], []], [out[back]]])]
            else:
                out.append(x)
        else:
            out.append(x)
    return out


def _table_in(blocks: list[dict]) -> dict | None:
    """The table that is all there is in these blocks."""
    while len(blocks) == 1 and blocks[0].get("t") == "Div":
        blocks = blocks[0]["c"][1]
    return blocks[0] if len(blocks) == 1 and blocks[0].get("t") == "Table" else None


# Pandoc would put these too close to what is around them. They are replaced once it has written the rest.
MIDDLE, MIDDLE_END = "//opentex-middle", "//opentex-middle-end"


def in_the_middle(text: str) -> str:
    text = re.sub(rf"(?:(?<!\n)\n+)?^{MIDDLE_END}\n*", "\n]\n\n", text, flags=re.M)
    return re.sub(rf"(?:(?<!\n)\n+)?^{MIDDLE}\n+", "\n\n#align(center)[\n", text, flags=re.M)


def _centered(x: dict) -> dict:
    """What stands in the middle is a Div of the class center, whichever format says so."""
    if x.get("t") == "Div" and ["align", "center"] in x["c"][0][2]:
        return el("Div", [[x["c"][0][0], ["center"], []], x["c"][1]])
    if x.get("t") == "Para" and len(x["c"]) == 1 and x["c"][0].get("t") == "Span" and ["align", "center"] in x["c"][0]["c"][0][2]:
        inside = x["c"][0]["c"][1]
        while inside and inside[0].get("t") in ("SoftBreak", "Space"):
            inside = inside[1:]
        while inside and inside[-1].get("t") in ("SoftBreak", "Space"):
            inside = inside[:-1]
        return el("Div", [["", ["center"], []], [el("Para", inside)]])
    return x


def _blocks(row: list[dict]) -> list[dict]:
    """Captions and labels go to the thing they belong to."""
    out: list[dict] = []
    for x in row:
        x = _centered(x)
        kind = x.get("t")
        if kind == "Figure":  # it is in the middle anyway, and Pandoc would take the parts for figures beside each other
            while any(b.get("t") == "Div" and "center" in b["c"][0][1] for b in x["c"][2]):
                x["c"][2] = [i for b in x["c"][2] for i in (b["c"][1] if b.get("t") == "Div" and "center" in b["c"][0][1] else [b])]
        if kind == "Figure" and (table := _table_in(x["c"][2])):
            if x["c"][1][1]:
                table["c"][1] = x["c"][1]
            table["c"][0][0] = table["c"][0][0] or x["c"][0][0]
            x, kind = table, "Table"
        elif kind == "Div" and len(x["c"][1]) == 1 and x["c"][1][0].get("t") in ("Table", "Figure"):
            inside = x["c"][1][0]
            inside["c"][0][0] = inside["c"][0][0] or x["c"][0][0]
            x, kind = inside, inside["t"]
        elif kind in ("Para", "Plain") and x["c"] and out and (name := _label_only(x["c"][0])):
            before = out[-1]
            attr = before["c"][1] if before.get("t") == "Header" else before["c"][0] if before.get("t") in ("Table", "Figure") else None
            if attr is not None and not attr[0]:
                attr[0] = name
                rest = x["c"][1:]
                while rest and rest[0].get("t") in ("Space", "SoftBreak"):
                    rest = rest[1:]
                if not rest:
                    continue
                x = el(kind, rest)
        if kind in ("Table", "Figure"):  # a label within the caption
            for part in x["c"][1][1]:
                if part.get("t") in ("Para", "Plain"):
                    kept = []
                    for i in part["c"]:
                        if name := _label_only(i):
                            x["c"][0][0] = x["c"][0][0] or name
                        else:
                            kept.append(i)
                    while kept and kept[-1].get("t") in ("Space", "SoftBreak"):
                        kept.pop()
                    part["c"] = kept
        out.append(x)
    return out


def kinds(doc: dict) -> dict[str, str]:
    """What each label belongs to: head, formula, table, or figure."""
    found: dict[str, str] = {}

    def look(row: list[dict]) -> list[dict]:
        for x in row:
            kind = x.get("t")
            if kind == "Header" and x["c"][1][0]:
                found[x["c"][1][0]] = "head"
            elif kind in ("Table", "Figure") and x["c"][0][0]:
                found[x["c"][0][0]] = kind.lower()
            elif kind == "Span" and "formula" in x["c"][0][1]:
                found[x["c"][0][0]] = "formula"
        return row

    walk(doc["blocks"], look)
    return found


def language(doc: dict) -> str:
    said = doc["meta"].get("lang") or {}
    return said["c"] if said.get("t") == "MetaString" else plain_text(said)


def tidy(doc: dict) -> dict:
    """The tree in the form that this module's head describes."""

    def change(row: list[dict]) -> list[dict]:
        return _blocks(row) if any(x.get("t") in BLOCKS for x in row) else _formulas(row)

    doc = {**doc, "meta": walk(doc["meta"], change), "blocks": walk(doc["blocks"], change)}
    known = kinds(doc)
    say = WORDS.get(language(doc)[:2], WORDS["en"])

    def refer(row: list[dict]) -> list[dict]:
        out: list[dict] = []
        for x in row:
            url = x["c"][2][0] if x.get("t") == "Link" else ""
            if url.startswith(CITE):
                how, key = url.split(":", 1)
                page = [] if how.endswith("-bare") else x["c"][1]
                about = {"citationId": key, "citationPrefix": [], "citationSuffix": page, "citationNoteNum": 0, "citationHash": 0,
                         "citationMode": el("AuthorInText" if "-text" in how else "NormalCitation")}  # fmt: skip
                out.append(el("Cite", [[about], [el("Str", f"[{key}]")]]))
            elif url.startswith((AUTO, BARE)):
                label = url.split(":", 1)[1]
                kind = known.get(label, "head")
                if url.startswith(AUTO):
                    out.append(el("Str", say[kind] + "\u00a0"))
                out.append(reference("eqref" if kind == "formula" else "ref", label))
            elif (r := reference_of(x)) and r[0] in ("ref+label", "ref+Label", "autoref"):  # \cref, \autoref
                kind = known.get(r[1], "head")
                out += [el("Str", say[kind] + "\u00a0"), reference("eqref" if kind == "formula" else "ref", r[1])]
            elif x.get("t") == "Span" and not x["c"][1] and not x["c"][0][0]:
                continue
            else:
                out.append(x)
        return out

    def signs(row: list[dict]) -> list[dict]:
        for x in row:
            if x["t"] == "Str":  # the end of a proof
                x["c"] = x["c"].replace("\u25fb", "\u25a1")
            elif x["t"] == "Math":
                x["c"][1] = re.sub(r"\\mathop\s*\{\s*\\mathrm\s*\{([^{}]*)\}\s*\}(\\limits)?", lambda m: f"\\operatorname{'*' if m[2] else ''}{{{m[1]}}}", x["c"][1])
        return row

    doc["blocks"] = walk(walk(doc["blocks"], refer), signs)
    doc["meta"] = walk(doc["meta"], refer)
    return doc


# ── before writing ──


def _simple(blocks: list[dict]) -> list[dict] | None:
    """The words of a table's cell, if that is all it has."""
    if not blocks:
        return []
    return blocks[0]["c"] if len(blocks) == 1 and blocks[0].get("t") in ("Plain", "Para") else None


def rows_of(table: dict) -> tuple[list[list[list[dict]]], int, bool]:
    """A table's rows, cells as blocks, with those that span several filled up; how many are the head; and if all is simple."""
    _, _, columns, head, bodies, foot = table["c"]
    rows = [*head[1]]
    heads = len(rows)
    for body in bodies:
        rows += [*body[2], *body[3]]
    rows += foot[1]
    out: list[list[list[dict]]] = []
    simple, below = True, {}
    for _, cells in rows:
        line: list[list[dict]] = []
        cells = list(cells)
        while len(line) < len(columns):
            at = len(line)
            if below.get(at, 0):
                below[at] -= 1
                line.append([])
            elif cells:
                _, _, down, across, blocks = cells.pop(0)
                simple = simple and _simple(blocks) is not None and down == across == 1
                line += [blocks, *([] for _ in range(across - 1))]
                for k in range(across):
                    below[at + k] = down - 1
            else:
                line.append([])
        out.append(line[: len(columns)])
    return out, heads, simple


def side(column: list, letters: str = "lcr") -> str:
    return {"AlignCenter": letters[1], "AlignRight": letters[2]}.get(column[0]["t"], letters[0])


def _latex_table(x: dict) -> list[dict]:
    attr, (_, caption), columns, *_ = x["c"]
    rows, heads, simple = rows_of(x)
    if not simple:
        return [x]
    floats = bool(caption or attr[0])
    row = [raw("latex", ("\\begin{table}[htbp]\n\\centering\n" if floats else "\\begin{center}\n") + f"\\begin{{tabular}}{{{''.join(map(side, columns))}}}\n\\hline\n")]
    for i, cells in enumerate(rows):
        for j, blocks in enumerate(cells):
            row += ([raw("latex", " & ")] if j else []) + (_simple(blocks) or [])
        row.append(raw("latex", " \\\\\n" + ("\\hline\n" if i + 1 == heads else "")))
    row.append(raw("latex", "\\hline\n\\end{tabular}\n"))
    if floats:
        said = [i for b in caption for i in (b["c"] if b.get("t") in ("Plain", "Para") else [])]
        row += [raw("latex", "\\caption{"), *said, raw("latex", "}")] if said else []
        row.append(raw("latex", (f"\\label{{{attr[0]}}}" if attr[0] else "") + "\n\\end{table}"))
    else:
        row.append(raw("latex", "\\end{center}"))
    return [el("Plain", row)]


@lru_cache(maxsize=None)
def signs() -> dict[str, str]:
    """Characters by the command that a formula has for them."""
    found = {c: k for k, c in formula.characters().items() if len(c) == 1 and ord(c) > 127 and re.fullmatch(r"\\[A-Za-z]+", k)}
    return {**found, "→": "\\to", "≤": "\\le", "≥": "\\ge", "≠": "\\ne", "±": "\\pm", "×": "\\times"}


def ready_for(doc: dict, family: str, unicode: bool = False, apart: bool = False) -> dict:
    """The tree in words that Pandoc's writer for LaTeX or Typst gets right. `apart`: a table with lists or the like in its cells
    is written as what they hold, one after the other (TeXmacs would lose it)."""
    known = kinds(doc)

    def change(row: list[dict]) -> list[dict]:
        out: list[dict] = []
        for x in row:
            kind = x.get("t")
            if ref := reference_of(x):
                name, label = ref
                if family == "tex":
                    x = raw("latex", f"\\{'eqref' if name == 'eqref' else 'ref'}{{{label}}}")
                elif label in known:
                    x = raw("typst", f"#ref(<{label}>, supplement: none);")
                else:
                    x = el("Str", "??")
            elif kind == "Str" and family == "tex" and re.search("[\u2006\u2009\u202f\u200b]", x["c"]):  # these are no letters to LaTeX
                parts = re.split("([\u2006\u2009\u202f]|\u200b)", x["c"])
                out += [raw("latex", "\\hspace{0pt}" if s == "\u200b" else "\\,") if s in "\u2006\u2009\u202f\u200b" else el("Str", s) for s in parts if s]
                continue
            elif kind == "Str" and family == "tex" and not unicode and re.search("[\u0370-\u03ff\u2190-\u22ff\u2a00-\u2aff]", x["c"]):  # signs that only formulas have there
                for s in re.split("([\u0370-\u03ff\u2190-\u22ff\u2a00-\u2aff])", x["c"]):
                    if s:
                        out.append(raw("latex", f"${signs()[s]}$") if s in signs() and s not in "←→↑↓−∗" else el("Str", s))
                continue
            elif kind == "Span" and "formula" in x["c"][0][1] and family == "tex":
                tex = x["c"][1][0]["c"][1]
                x = raw("latex", f"\n\\begin{{equation}}\\label{{{x['c'][0][0]}}}\n{tex}\n\\end{{equation}}\n")
            elif _is_formula(x) and family == "tex":
                x = raw("latex", f"\n\\[\n{x['c'][1]}\n\\]\n")
            elif kind == "Table" and family == "tex":
                rows, _, simple = rows_of(x)
                if apart and not simple and any(_simple(cell) is None for line in rows for cell in line):
                    out += [el("Para", b["c"]) if b["t"] == "Plain" else b for line in rows for cell in line for b in cell]
                else:
                    out += _latex_table(x)
                continue
            elif kind == "Image" and family == "tex":
                width = dict(x["c"][0][2]).get("width", "")
                width = f"{float(width[:-1]) / 100:g}\\linewidth" if re.fullmatch(r"[\d.]+%", width) else width
                x = raw("latex", f"\\includegraphics{f'[width={width}]' if width else ''}{{{x['c'][2][0]}}}")
            elif kind == "CodeBlock" and family == "tex":
                x = el("CodeBlock", [["", [], []], x["c"][1]])
            elif kind in ("Underline", "Strikeout") and family == "tex":  # Pandoc's \\ul and \\st want a package that accents break
                name = "sout" if kind == "Strikeout" else "uline" if len(plain_text(x["c"])) > 30 else "underline"
                out += [raw("latex", f"\\{name}{{"), *x["c"], raw("latex", "}")]
                continue
            elif kind == "OrderedList" and family == "typst" and (x["c"][0][0] != 1 or x["c"][0][1]["t"] not in ("DefaultStyle", "Decimal")):
                # With "#set enum" Pandoc would, on the way back, count this list like the ones within it.
                (start, style, delimiter), items = x["c"]
                sign = {"LowerAlpha": "a", "UpperAlpha": "A", "LowerRoman": "i", "UpperRoman": "I"}.get(style["t"], "1")
                sign = {"OneParen": f"{sign})", "TwoParens": f"({sign})"}.get(delimiter["t"], f"{sign}.")
                out.append(raw("typst", f'#enum(numbering: "{sign}", start: {start},', True))
                for item in items:
                    out += [raw("typst", "[", True), *item, raw("typst", "],", True)]
                x = raw("typst", ")", True)
            elif kind == "Div" and "center" in x["c"][0][1]:
                begin, end = (MIDDLE, MIDDLE_END) if family == "typst" else ("\\begin{center}", "\\end{center}")
                out += [raw("typst" if family == "typst" else "latex", begin, True), *x["c"][1]]
                x = raw("typst" if family == "typst" else "latex", end, True)
            elif kind == "Header" and family == "typst" and "unnumbered" in x["c"][1][1]:
                x["c"][1][1] = ["unnumbered"]
            out.append(x)
        return out

    if family == "tex":  # a formula with a number is not to be taken for one without

        def keep(row: list[dict]) -> list[dict]:
            for x in row:
                if x.get("t") == "Span" and "formula" in x["c"][0][1]:
                    x["c"] = [x["c"][0], [el("Math", [el("InlineMath"), x["c"][1][0]["c"][1]])]]
            return row

        doc = {**doc, "blocks": walk(doc["blocks"], keep)}
    meta = walk(doc["meta"], change)
    return {**doc, "blocks": walk(doc["blocks"], change), "meta": _no_lists(meta) if family == "typst" else meta}


def _no_lists(meta: dict) -> dict:
    """“3. Mai” as the date would begin a list in Typst: Pandoc takes care of that everywhere but here."""
    for x in meta.values():
        if x.get("t") == "MetaList":
            _no_lists(dict(enumerate(x["c"])))
        elif x.get("t") == "MetaMap":
            _no_lists(x["c"])
        elif x.get("t") == "MetaInlines" and x["c"] and x["c"][0].get("t") == "Str" and re.fullmatch(r"\d+\.|[-+/]|=+", x["c"][0]["c"]):
            x["c"][0] = raw("typst", "\\" + x["c"][0]["c"])
    return meta


# ── LaTeX as TeXmacs writes it ──


def _one(tex: str, name: str, form: str) -> str:
    """\\name{…} said otherwise, with the braces that TeXmacs puts around it."""
    pattern = re.compile(rf"\\{name}(?![A-Za-z])\s*(?=\{{)")
    at = 0
    while m := pattern.search(tex, at):
        depth, i = 0, m.end()
        while i < len(tex):
            depth += {"{": 1, "}": -1}.get(tex[i], 0) if tex[i - 1] != "\\" else 0
            i += 1
            if not depth:
                break
        start, end = m.start(), i
        if tex[start - 1 : start] == "{" and tex[end : end + 1] == "}":
            start, end = start - 1, end + 1
        tex = tex[:start] + form.replace("%s", tex[m.end() + 1 : i - 1]) + tex[end:]
        at = start
    return tex


_ARRAY = re.compile(r"\\left\s*(\(|\[|\\\{|\||\\\|)\s*\\begin\{array\}\{([lcr]+)\}((?:(?!\\begin\{array\}).)*?)\\end\{array\}\s*\\right\s*(\)|\]|\\\}|\||\\\||\.)", re.S)


def _matrix(m: re.Match) -> str:
    name = {"()": "pmatrix", "[]": "bmatrix", "\\{\\}": "Bmatrix", "||": "vmatrix", "\\|\\|": "Vmatrix", "\\{.": "cases"}.get(m[1] + m[4], "")
    if not name or (name == "cases" and len(m[2]) != 2):
        return m[0].replace("{array}", "{ARRAY}")
    return f"\\begin{{{name}}}{m[3]}\\end{{{name}}}"


LISTS = {"alpha": "\\alph*)", "Alpha": "\\Alph*)", "roman": "\\roman*)", "Roman": "\\Roman*)", "numeric": "\\arabic*."}
_MARK = "OPENTEXLIST"  # how a list counts, taken through TeXmacs as the first word of its first item


@calmly
def lists_for_texmacs(tex: str) -> str:
    """TeXmacs would lose lists that count in letters, or from another number, on the way back."""

    def mark(m: re.Match) -> str:
        how, defined = m[1] or "", m[2] or ""
        kind = re.search(r"\\(alph|Alph|roman|Roman)(?![A-Za-z])", how + defined)
        if not kind and "=" not in how and (letter := re.search(r"[aAiI]", how)):
            kind = {"a": "alpha", "A": "Alpha", "i": "roman", "I": "Roman"}[letter[0]]
        else:
            kind = {"alph": "alpha", "Alph": "Alpha"}.get(kind[1], kind[1]) if kind else "numeric"
        start = re.search(r"start\s*=\s*(\d+)", how)
        n = int(start[1]) if start else 1
        if m[3]:
            n = int(m[3]) + 1
        if n == 1 and kind == "numeric":
            return "\\begin{enumerate}\n\\item"
        return f"\\begin{{enumerate}}\n\\item {_MARK}{kind}{n}. "

    listed = re.compile(_LIST.pattern + r"(?:\s*\\setcounter\{enum[iv]+\}\{(\d+)\})?(?:\s*\\tightlist)?\s*\\item(?![A-Za-z])")
    return outside_code(tex, lambda t: listed.sub(mark, t))


def marked_lists(tm: bytes) -> bytes:
    """The marks of `lists_for_texmacs` made TeXmacs' own kinds of lists."""
    pattern = re.compile(rb"<(\\?)enumerate(>|\|)((?:\s|<assign\|[^>]*>)*<item>)" + _MARK.encode() + rb"(\w+?)(\d+)\.\s*")
    while m := pattern.search(tm):
        kind, n = m[4], int(m[5])
        start = b"" if n == 1 else b"<assign|item-nr|%d>" % (n - 1)
        name = b"enumerate-" + kind
        end = _closing(tm, m.end(), b"enumerate") if m[1] else -1
        if end >= 0:
            tm = tm[:end] + b"</" + name + b">" + tm[end + len(b"</enumerate>") :]
        tm = tm[: m.start()] + b"<" + m[1] + name + m[2] + start + m[3] + tm[m.end() :]
    return tm


def _closing(tm: bytes, at: int, name: bytes) -> int:
    depth = 1
    for m in re.compile(rb"<(\\|/)" + name + rb">").finditer(tm, at):
        depth += 1 if m[1] == b"\\" else -1
        if not depth:
            return m.start()
    return -1


def lists_from_texmacs(tm: bytes) -> bytes:
    """The reverse of `marked_lists`, for TeXmacs to write as LaTeX."""
    pattern = re.compile(rb"<(\\?)enumerate-(alpha|Alpha|roman|Roman|numeric)(>|\|)((?:\s|<assign\|item-nr\|(\d+)>)*)<item>")

    def mark(m: re.Match) -> bytes:
        return b"<%benumerate%b<item>%b%b%d. " % (m[1], m[3], _MARK.encode(), m[2], int(m[5] or 0) + 1)

    tm = re.sub(rb"</enumerate-(?:alpha|Alpha|roman|Roman|numeric)>", b"</enumerate>", pattern.sub(mark, tm))
    return re.sub(rb"(<\\?enumerate(?:>|\|))\s*<assign\|item-nr\|(\d+)>\s*<item>", lambda m: b"%b<item>%bnumeric%d. " % (m[1], _MARK.encode(), int(m[2]) + 1), tm)


# How TeXmacs writes signs within the text: as commands that only formulas know.
_TEXT_SIGNS = {
    "times": "\\texttimes{}", "pm": "\\textpm{}", "bullet": "\\textbullet{}", "dagger": "\\textdagger{}", "ddagger": "\\textdaggerdbl{}", "div": "\\textdiv{}",
    "centerdot": "\\textperiodcentered{}", "cdot": "\\textperiodcentered{}", "neg": "\\textlnot{}", "rightarrow": "\\textrightarrow{}",
    "leftarrow": "\\textleftarrow{}", "uparrow": "\\textuparrow{}", "downarrow": "\\textdownarrow{}", "euro": "\\texteuro{}", "textmu": "\\textmu{}",
}  # fmt: skip


def _text_signs(tex: str) -> str:
    def put(m: re.Match) -> str:
        name = m[1]
        if name in _TEXT_SIGNS:
            return _TEXT_SIGNS[name]
        return f"$\\{name}$" if "\\" + name in formula.characters() and name not in ("dots", "ldots", "ss", "o", "O", "l", "L", "i", "j", "ae", "AE", "oe", "OE", "aa", "AA", "S", "P") else m[0]

    return re.sub(r"\{\\([A-Za-z]+)\}", put, tex)


@calmly
def clean_texmacs(tex: str) -> str:
    """Its own macros in LaTeX's words, so that nothing piles up when a document goes back and forth."""
    tex = re.sub(r"(?<!%)%{5,} Start TeXmacs macros.*?%{5,} End TeXmacs macros\n", _known_macros, tex, flags=re.S)
    for name, form in (("tmem", "\\emph{%s}"), ("tmtextbf", "\\textbf{%s}"), ("tmtextit", "\\textit{%s}"), ("tmtexttt", "\\texttt{%s}"),
                       ("tmtextsc", "\\textsc{%s}"), ("tmtextrm", "\\textrm{%s}"), ("tmtextsf", "\\textsf{%s}"), ("tmstrong", "\\textbf{%s}"),
                       ("tmverbatim", "\\texttt{%s}"), ("quoteenv", "\n\n\\begin{quote}\n%s\n\\end{quote}\n\n")):  # fmt: skip
        tex = _one(tex, name, form)
    tex = re.sub(r"(?<!\s)\s+(?=\\thanks\s*\{)", "", tex)
    for name, form in (("tmaffiliation", " \\\\ %s"), ("tmmisc", "\\thanks{%s}"), ("tmnote", "\\thanks{%s}"), ("tmemail", " \\\\ \\texttt{%s}"), ("tmhomepage", " \\\\ \\url{%s}")):  # what is said of an author
        if name in tex:
            tex = re.sub(rf"\\newcommand\{{\\{name}\}}[^\n]*\n", "", tex)
            tex = _one(re.sub(rf"(?<!\s)\s+(?=\\{name}\s*\{{)", "", tex), name, form)
    tex = re.sub(r"\{\\textbar(?:\{\})?\}|\\textbar(?![A-Za-z])(?:\{\}| )?", "|", tex)
    tex = re.sub(r"\\([\"'`^~=.])(?:\{\\([ij])\}|\\([ij])(?![A-Za-z]))", lambda m: f"\\{m[1]}{{{m[2] or m[3]}}}", tex)  # the dot goes by itself
    tex = re.sub(r"\\catcode`\\([<>|])=\\active\s*\\def\1\{\s*\\fontencoding[^\n]*\n", "", tex)
    for name, form in (("tmrsub", "\\textsubscript{%s}"), ("tmrsup", "\\textsuperscript{%s}")):
        tex = _one(tex, name, form)
    tex = re.sub(r"(\\text(?:sub|super)script)\{\$\\(?:textrm|text|mathrm)\{([^{}$]*)\}\$\}", r"\1{\2}", tex)
    tex = re.sub(r"\$_\{\\(?:textrm|text|mathrm)\{([^{}$]*)\}\}\$", r"\\textsubscript{\1}", tex)
    tex = re.sub(r"\\textrm\{\\text\{([^{}$]*)\}( ?)\}", r"\\text{\1\2}", tex)
    tex = re.sub(r"\\resizebox\{([^{}]*)\}\{!\}\{\\includegraphics\{([^{}]*)\}\}", r"\\includegraphics[width=\1]{\2}", tex)
    n = 1
    while n:  # brackets around an array are a matrix, the innermost first
        tex, n = _ARRAY.subn(_matrix, tex)
    tex = re.sub(r"\\(begin|end)\{(?:quoteenv|tmquote)\}", r"\\\1{quote}", tex)

    def code(m: re.Match) -> str:
        said = re.sub(r"\\textbackslash(?:\{\})?[ \n]?", "\0", m[2])
        said = re.sub(r"\\text(?:asciitilde|asciicircum)(?:\{\})?", lambda x: "~" if "tilde" in x[0] else "^", said)
        said = re.sub(r"\\([{}%$#&_])", r"\1", said).replace("\0", "\\").strip("\n")
        return f"\\begin{{verbatim}}\n{said}\n\\end{{verbatim}}\n"

    tex = re.sub(r"\\begin\{(alltt|tmcode|tmverbatim)\}(?:\[[^\]]*\])?(.*?)\\end\{\1\}[ \t]*\n?", code, tex, flags=re.S)
    tex = tex.replace("{ARRAY}", "{array}")
    # A label before the caption names the section and not the table.
    tex = re.sub(r"(\\label\{[^}]*\})\s*((?:\\end\{(?:center|tabular\*?)\}|\s|\\ )*)(\\caption\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\})", r"\2\3\1", tex)
    tex = re.sub(r"\n[ \t]*\\[ \t]*\n([ \t]*\\caption)", r"\n\1", tex)

    tex = outside_code(tex, _text_signs, _NO_TEXT)
    tex = low_quotes(tex)
    # An empty line ends a formula with an error.
    tex = re.sub(r"\\begin\{(equation|align|gather|multline|eqnarray)(\*?)\}.*?\\end\{\1\2\}|\\\[.*?\\\]", lambda m: re.sub(r"\n(?:[ \t]*\n)+", "\n", m[0]), tex, flags=re.S)
    tex = re.sub(r"\\strikethrough(?=\s*\{)", r"\\sout", tex)
    if "\\sout{" in tex and "{ulem}" not in tex:
        tex = tex.replace("\\begin{document}", "\\usepackage[normalem]{ulem}\n\n\\begin{document}", 1)
    if not re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*\bamsmath\b", tex):
        tex = tex.replace("\\begin{document}", "\\usepackage{amsmath}\n\n\\begin{document}", 1)

    def counted(m: re.Match) -> str:
        start = "" if m[2] == "1" else f",start={m[2]}"
        return f"\\begin{{enumerate}}[label={LISTS[m[1]]}{start}]\n\\item "

    if _MARK in tex:
        tex = re.sub(rf"\\begin\{{enumerate\}}\s*\\item\s*{_MARK}(alpha|Alpha|roman|Roman|numeric)(\d+)\.\s*", counted, tex)
        tex = tex.replace("\\begin{document}", "\\usepackage{enumitem}\n\n\\begin{document}", 1)

    def link(m: re.Match) -> str:
        return m[1] + re.sub(r"\\([_&~])", r"\1", m[2].replace("\\\\", "\\")) + "}"

    tex = re.sub(r"(\\(?:href|url)\{)((?:[^{}\\]|\\.)*)\}", link, tex)
    return re.sub(r"\{\\hspace\{0\.17em\}\}|\\hspace\{0\.17em\}", r"\\,", tex)


def _known_macros(m: re.Match) -> str:
    """The definitions that are still needed: those of the document's own."""
    ours = r"tmem|tmtextbf|tmtextit|tmtexttt|tmtextsc|tmtextrm|tmtextsf|tmstrong|tmverbatim|quoteenv|tmquote|tmcode"
    kept = [line for line in m[0].split("\n") if not re.match(rf"\\(?:newcommand|newenvironment)\{{\\?(?:{ours})\}}|%", line)]
    return "\n".join(kept) + "\n" if any(x.strip() for x in kept) else ""
