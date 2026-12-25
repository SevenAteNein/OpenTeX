"""Pandoc's tree of a document written as ConTeXt or as Plain TeX (see tree.py for the tree)."""

from __future__ import annotations

import re
import unicodedata

from . import drawings
from . import formula as F
from .tree import ABSTRACT, _simple, el, kinds, language, reference_of, rows_of, side, signs, words


def _format(doc: dict, name: str) -> list[dict]:
    """One of the document's particulars (title, date …) as words."""
    x = doc["meta"].get(name)
    if not x:
        return []
    if x["t"] == "MetaInlines":
        return x["c"]
    if x["t"] == "MetaBlocks":
        return [i for b in x["c"] for i in (b["c"] if b.get("t") in ("Plain", "Para") else [])]
    return words(x["c"]) if x["t"] == "MetaString" else []


def _several(doc: dict, name: str) -> list[list[dict]]:
    x = doc["meta"].get(name)
    if not x:
        return []
    parts = x["c"] if x["t"] == "MetaList" else [x]
    return [row for p in parts if (row := _format({"meta": {"x": p}}, "x"))]


class Writer:
    """What the two have in common: going through the tree, and taking note of what cannot be said."""

    dialect = ""

    def __init__(self, doc: dict):
        self.doc = doc
        self.lost: set[str] = set()  # characters and kinds of things
        self.known = kinds(doc)
        self.lang = language(doc)[:2] or "en"
        self.notes = 0

    drawn = None
    STARTS = ""

    def drawing(self, name: str) -> str:
        """The code of a drawing, if this is the name of one."""
        n = self.drawn.number(name) if self.drawn else 0
        if not n:
            return ""
        self.codes = {**getattr(self, "codes", {}), n: drawings.spoken(self.drawn.codes[n - 1], self.dialect, self.math, "".join(self.drawn.each[n - 1].lines))}
        return self.codes[n]

    def for_drawings(self) -> str:
        if not (codes := getattr(self, "codes", {})):
            return ""
        need = drawings.Needs()
        for n in sorted(codes):
            need.add(self.drawn.each[n - 1])
        return drawings.head(need, "\n".join(codes.values()), self.dialect) + "\n"

    def math(self, tex: str) -> str:
        try:
            return F.to_tex(F.parse(tex), self.dialect)
        except F.FormulaError:
            return tex

    def inlines(self, row: list[dict]) -> str:
        return "".join(self.inline(x) for x in row)

    def inline(self, x: dict) -> str:
        kind, c = x["t"], x.get("c")
        if kind == "Str":
            return self.text(c)
        if kind == "Space":
            return " "
        if kind == "SoftBreak":
            return "\n"
        if kind == "Math":
            return self.formula(c[1], "") if c[0]["t"] == "DisplayMath" else f"${self.math(c[1])}$"
        if kind == "Span":
            if "formula" in c[0][1]:
                return self.formula(c[1][0]["c"][1], c[0][0])
            return self.inlines(c[1])
        if ref := reference_of(x):
            return self.reference(*ref) if ref[1] in self.known else "??"
        if kind == "Cite":
            return self.inlines(c[1])
        if kind == "RawInline":
            return ""
        return getattr(self, "i_" + kind.lower())(c)

    def blocks(self, row: list[dict]) -> str:
        return "\n\n".join(s for x in row if (s := self.block(x)))

    def block(self, x: dict) -> str:
        kind, c = x["t"], x.get("c")
        if kind in ("Para", "Plain"):
            said = self.inlines(c).strip()
            return self.STARTS + said if said.startswith("\\starttikz") else said  # a drawing starts no paragraph there
        if kind == "LineBlock":
            return self.br.join(self.inlines(line) for line in c)
        if kind == "Div":
            inside = self.blocks(c[1])
            return self.CENTER % inside if inside and "center" in c[0][1] else inside
        if kind == "RawBlock":
            return ""
        return getattr(self, "b_" + kind.lower())(c)

    def cell(self, blocks: list[dict]) -> str:
        simple = _simple(blocks)
        return self.inlines(simple) if simple is not None else " ".join(self.inlines(b["c"]) for b in blocks if b["t"] in ("Para", "Plain"))

    def caption(self, blocks: list[dict]) -> str:
        return " ".join(self.inlines(b["c"]) for b in blocks if b["t"] in ("Para", "Plain")).replace("\n", " ").strip()


def _width(attr: list) -> str:
    """How wide a picture is, in TeX's words: part of the line, or a length."""
    given = dict(attr[2]).get("width", "")
    if m := re.fullmatch(r"([\d.]+)%", given):
        return f"{float(m[1]) / 100:g}\\hsize"
    return given if re.fullmatch(r"[\d.]+(?:cm|mm|in|pt)", given) else ""


# ── ConTeXt ──

CONTEXT_HEAD = """\\mainlanguage[{lang}]
\\setuppagenumbering[location={{footer,middle}}]
\\setupwhitespace[medium]
\\setupinteraction[state=start,style=,color=]
\\setuphead[section][style=\\bfb]
\\setuphead[subsection][style=\\bfa]
\\setuphead[subsubsection][style=\\bf]
"""
_LEVELS = ("section", "subsection", "subsubsection", "subsubsubsection", "subsubsubsubsection")
_UNNUMBERED = ("subject", "subsubject", "subsubsubject", "subsubsubsubject", "subsubsubsubsubject")


class Context(Writer):
    dialect = "context"
    STARTS = "\\dontleavehmode\n"
    CENTER = "\\startalignment[middle]\n%s\n\\stopalignment"
    br = "\\crlf\n"
    SIGNS = {
        "\\": "\\letterbackslash{}", "{": "\\{", "}": "\\}", "%": "\\%", "$": "\\$", "#": "\\#", "&": "\\&", "^": "\\letterhat{}",
        "~": "\\lettertilde{}", "|": "\\letterbar{}", "_": "\\_", "\u00a0": "~", "\u2009": "\\thinspace{}", "\u2006": "\\thinspace{}", "\u202f": "\\thinspace{}",
    }  # fmt: skip

    def text(self, t: str) -> str:
        return "".join(self.SIGNS.get(c, c) for c in t)

    def write(self) -> str:
        head = CONTEXT_HEAD.format(lang=self.lang)
        body = self.blocks(self.doc["blocks"])
        front = self.front()
        head += self.for_drawings()
        for name, meaning in _CONTEXT_LACKS.items():
            if re.search(re.escape(name) + r"(?![A-Za-z])", body):
                head += f"\\define{name}{{{meaning}}}\n"
        if "\\startdescription" in body:
            head += "\\definedescription[description][alternative=hanging,width=fit,headstyle=bold,title=yes]\n"
        return f"{head}\n\\starttext\n\n{front}{body}\n\n\\stoptext\n"

    def front(self) -> str:
        title, authors, date = _format(self.doc, "title"), _several(self.doc, "author"), _format(self.doc, "date")
        out = ""
        if title or authors or date:
            lines = [f"  {{\\bfd\\setupinterlinespace {self.inlines(title)}\\endgraf}} \\par"] if title else []
            lines += [f"  {self.inlines(a)} \\par" for a in authors]
            lines += [f"  {{\\tfx {self.inlines(date)}}} \\par"] if date else []
            out = "\\startalignment[middle]\n" + "\n".join(lines) + "\n\\stopalignment\n\n\\blank[big]\n\n"
        if (x := self.doc["meta"].get("abstract")) and (blocks := x["c"] if x["t"] == "MetaBlocks" else [el("Para", _format(self.doc, "abstract"))]):
            word = ABSTRACT.get(self.lang, ABSTRACT["en"])
            out += f"\\startnarrower\n{{\\bf {word}.}} {self.blocks(blocks)}\n\\stopnarrower\n\n"
        return out

    def formula(self, tex: str, label: str) -> str:
        made = f"\\startformula\n  {self.math(tex)}\n\\stopformula"
        return f"\n\\startplaceformula[reference={label}]\n{made}\n\\stopplaceformula\n" if label else f"\n{made}\n"

    def reference(self, kind: str, label: str) -> str:
        return f"(\\in[{label}])" if kind == "eqref" else f"\\in[{label}]"

    def i_emph(self, c):
        return f"{{\\em {self.inlines(c)}}}"

    def i_strong(self, c):
        return f"{{\\bf {self.inlines(c)}}}"

    def i_underline(self, c):
        return f"\\underbar{{{self.inlines(c)}}}"

    def i_strikeout(self, c):
        return f"\\overstrike{{{self.inlines(c)}}}"

    def i_superscript(self, c):
        return f"\\high{{{self.inlines(c)}}}"

    def i_subscript(self, c):
        return f"\\low{{{self.inlines(c)}}}"

    def i_smallcaps(self, c):
        return f"{{\\sc {self.inlines(c)}}}"

    def i_quoted(self, c):
        return f"\\{'quote' if c[0]['t'] == 'SingleQuote' else 'quotation'}{{{self.inlines(c[1])}}}"

    def i_code(self, c):
        return f"{{\\tt {self.text(c[1])}}}"

    def i_linebreak(self, _c):
        return "\\crlf\n"

    def i_link(self, c):
        url = "".join({"%": "\\letterpercent{}", "#": "\\letterhash{}", "\\": "", "{": "", "}": ""}.get(s, s) for s in c[2][0])
        if url.startswith("\\letterhash{}"):
            return self.inlines(c[1])
        return f"\\goto{{{self.inlines(c[1])}}}[url({url})]"

    def i_image(self, c):
        width = _width(c[0]).replace("\\hsize", "\\textwidth")
        if code := self.drawing(c[2][0]):
            return code
        return f"\\externalfigure[{c[2][0]}]" + (f"[width={width}]" if width else "")

    def i_note(self, c):
        return f"\\footnote{{{self.blocks(c)}}}"

    def b_header(self, c):
        level, (label, classes, _), title = c
        names = _UNNUMBERED if "unnumbered" in classes else _LEVELS
        return f"\\{names[min(level, len(names)) - 1]}" + (f"[{label}]" if label else "") + f"{{{self.inlines(title)}}}"

    def b_codeblock(self, c):
        return f"\\starttyping\n{c[1]}\n\\stoptyping"

    def b_blockquote(self, c):
        return f"\\startblockquote\n{self.blocks(c)}\n\\stopblockquote"

    def _items(self, items, options: str) -> str:
        packed = all(b["t"] != "Para" for i in items for b in i[:1])
        options = ",".join(o for o in (options, "packed" if packed else "") if o)
        inside = "\n".join("\\startitem\n" + re.sub(r"^(?=.)", "  ", self.blocks(i), flags=re.M) + "\n\\stopitem" for i in items)
        if "\\starttyping" in inside:  # there every space counts
            inside = "\n".join(f"\\startitem\n{self.blocks(i)}\n\\stopitem" for i in items)
        return f"\\startitemize{f'[{options}]' if options else ''}\n{inside}\n\\stopitemize"

    def b_bulletlist(self, c):
        return self._items(c, "")

    def b_orderedlist(self, c):
        (start, style, _), items = c
        kind = {"LowerAlpha": "a", "UpperAlpha": "A", "LowerRoman": "r", "UpperRoman": "R"}.get(style["t"], "n")
        made = self._items(items, kind)
        return made.replace("]\n", f"][start={start}]\n", 1) if start != 1 else made

    def b_definitionlist(self, c):
        return "\n\n".join(
            f"\\startdescription{{{self.inlines(term)}}}\n  " + "\n\n".join(self.blocks(d) for d in told) + "\n\\stopdescription" for term, told in c
        )

    def b_horizontalrule(self, _c):
        return "\\thinrule"

    def b_table(self, c):
        rows, heads, _ = rows_of({"c": c})
        lines = [f"\\starttabulate[|{'|'.join(map(side, c[2]))}|]", "\\HL"]
        for i, cells in enumerate(rows):
            lines.append("\\NC " + " \\NC ".join(self.cell(x) for x in cells) + " \\NC\\NR")
            if i + 1 == heads:
                lines.append("\\HL")
        made = "\n".join([*lines, "\\HL", "\\stoptabulate"])
        said, label = self.caption(c[1][1]), c[0][0]
        if not said and not label:
            return f"\\startalignment[middle]\n{made}\n\\stopalignment"
        return f"\\startplacetable[title={{{said}}}{f',reference={label}' if label else ''},location=force]\n{made}\n\\stopplacetable"

    def b_figure(self, c):
        said, label = self.caption(c[1][1]), c[0][0]
        return f"\\startplacefigure[title={{{said}}}{f',reference={label}' if label else ''},location=here]\n{self.blocks(c[2])}\n\\stopplacefigure"


# ── Plain TeX ──

BEGIN, END = "% ── what this document uses beyond Plain TeX ──", "% ── the document ──"
_ACCENTS = {
    "\u0300": "\\`", "\u0301": "\\'", "\u0302": "\\^", "\u0303": "\\~", "\u0304": "\\=", "\u0306": "\\u ", "\u0307": "\\.", "\u0308": '\\"',
    "\u030b": "\\H ", "\u030c": "\\v ", "\u0323": "\\d ", "\u0327": "\\c ", "\u0331": "\\b ", "\u0328": "\\ogonek ", "\u030a": "\\ring ",
}  # fmt: skip
_LETTERS = {
    "ß": "\\ss", "ø": "\\o", "Ø": "\\O", "æ": "\\ae", "Æ": "\\AE", "œ": "\\oe", "Œ": "\\OE", "å": "\\aa", "Å": "\\AA", "ł": "\\l", "Ł": "\\L",
    "ı": "\\i", "§": "\\S", "¶": "\\P", "†": "\\dag", "‡": "\\ddag", "©": "\\copyright", "…": "\\dots",
}  # fmt: skip
# Each definition and those it needs; only what the document uses is written.
DEFINITIONS: dict[str, tuple[str, str]] = {
    "\\ref": ("\\label", "\\def\\ref#1{\\expandafter\\ifx\\csname r:#1\\endcsname\\relax ??\\else\\csname r:#1\\endcsname\\fi}"),
    "\\eqref": ("\\ref", "\\def\\eqref#1{(\\ref{#1})}"),
    "\\label": (
        "",
        "\\newread\\labels \\openin\\labels=\\jobname.aux\n"
        "\\def\\setlabel#1#2{\\expandafter\\gdef\\csname r:#1\\endcsname{#2}}\n"
        "\\ifeof\\labels\\else\\closein\\labels\\input \\jobname.aux \\fi\n"
        "\\newwrite\\newlabels \\immediate\\openout\\newlabels=\\jobname.aux\n"
        "\\def\\label#1{\\immediate\\write\\newlabels{\\string\\setlabel{#1}{\\number\\sectionnumber\\ifnum\\subsectionnumber>0 "
        ".\\number\\subsectionnumber\\fi\\ifnum\\subsubsectionnumber>0 .\\number\\subsubsectionnumber\\fi}}}",
    ),
    "\\sectionnumber": ("", "\\newcount\\sectionnumber \\newcount\\subsectionnumber \\newcount\\subsubsectionnumber"),
    "\\section": (
        "\\sectionnumber \\heading",
        "\\def\\section#1{\\advance\\sectionnumber by1 \\subsectionnumber=0 \\subsubsectionnumber=0 \\heading\\sectionfont{\\number\\sectionnumber\\quad#1}}",
    ),
    "\\subsection": (
        "\\section",
        "\\def\\subsection#1{\\advance\\subsectionnumber by1 \\subsubsectionnumber=0 "
        "\\heading\\bf{\\number\\sectionnumber.\\number\\subsectionnumber\\quad#1}}",
    ),
    "\\subsubsection": (
        "\\subsection",
        "\\def\\subsubsection#1{\\advance\\subsubsectionnumber by1 "
        "\\heading\\it{\\number\\sectionnumber.\\number\\subsectionnumber.\\number\\subsubsectionnumber\\quad#1}}",
    ),
    "\\unnumbered": ("\\heading", "\\def\\unnumbered#1{\\heading\\sectionfont{#1}}"),
    "\\heading": (
        "",
        "\\font\\sectionfont=cmbx12\n\\def\\heading#1#2{\\bigbreak\\noindent{#1#2}\\par\\nobreak\\medskip\\noindent\\ignorespaces}",
    ),
    "\\title": ("", "\\font\\titlefont=cmbx12 scaled\\magstep2\n\\def\\title#1{{\\leftskip=0pt plus1fill \\rightskip=\\leftskip \\parfillskip=0pt \\parindent=0pt "
        "\\hyphenpenalty=10000 \\baselineskip=18pt \\titlefont#1\\par}\\medskip}"),
    "\\author": ("", "\\def\\author#1{{\\leftskip=0pt plus1fill \\rightskip=\\leftskip \\parfillskip=0pt \\parindent=0pt #1\\par}\\smallskip}"),
    "\\date": ("", "\\def\\date#1{\\smallskip\\centerline{#1}\\bigskip}"),
    "\\beginabstract": ("", "\\def\\beginabstract#1{\\begingroup\\narrower\\smallskip\\noindent{\\bf#1.} \\ignorespaces}\n\\def\\endabstract{\\par\\endgroup\\bigskip}"),
    "\\beginquote": ("", "\\def\\beginquote{\\par\\begingroup\\narrower\\smallskip\\noindent\\ignorespaces}\n\\def\\endquote{\\par\\endgroup\\smallskip\\noindent\\ignorespaces}"),
    "\\begincentered": (
        "",
        "\\def\\begincentered{\\par\\begingroup\\leftskip=0pt plus1fil \\rightskip=\\leftskip \\parfillskip=0pt \\parindent=0pt \\ignorespaces}\n"
        "\\def\\endcentered{\\par\\endgroup}",
    ),
    "\\formulanumber": (
        "\\label",
        "\\newcount\\lastformula\n\\def\\formulanumber#1{\\global\\advance\\lastformula by1 (\\number\\lastformula)"
        "\\immediate\\write\\newlabels{\\string\\setlabel{#1}{\\number\\lastformula}}}",
    ),
    "\\tablecaption": (
        "\\label \\captioned",
        "\\newcount\\lasttable\n\\def\\tablecaption#1{\\global\\advance\\lasttable by1 "
        "\\immediate\\write\\newlabels{\\string\\setlabel{#1}{\\number\\lasttable}}\\captioned{TABLE \\number\\lasttable}}",
    ),
    "\\figurecaption": (
        "\\label \\captioned",
        "\\newcount\\lastfigure\n\\def\\figurecaption#1{\\global\\advance\\lastfigure by1 "
        "\\immediate\\write\\newlabels{\\string\\setlabel{#1}{\\number\\lastfigure}}\\captioned{FIGURE \\number\\lastfigure}}",
    ),
    "\\captioned": ("", "\\def\\captioned#1#2{\\centerline{{\\bf#1:} #2}\\bigskip}"),
    "\\itemitemitem": ("", "\\def\\itemitemitem{\\par\\indent\\indent\\hangindent3\\parindent\\textindent}"),
    "\\term": ("", "\\def\\term#1{\\par\\hangindent2\\parindent\\noindent{\\bf#1}\\enspace\\ignorespaces}"),
    "\\beginverbatim": (
        "",
        "\\def\\beginverbatim{\\par\\begingroup\\medskip\\tt\\parindent0pt\\parskip0pt\\obeylines\\spaces\\literal}\n"
        "{\\obeyspaces\\global\\let =\\ }\n"
        "\\def\\spaces{\\obeyspaces\\def\\par{\\leavevmode\\endgraf}}\n"
        "{\\catcode`\\|=0 \\catcode`\\[=1 \\catcode`\\]=2 |catcode`|{=12 |catcode`|}=12 |catcode`|\\=12 |obeylines |gdef|literal[|catcode`|\\=12 "
        "|catcode`|{=12 |catcode`|}=12 |catcode`|$=12 |catcode`|&=12 |catcode`|#=12 |catcode`|^=12 |catcode`|_=12 |catcode`|~=12 |catcode`|%=12 "
        "|literalA]|gdef|literalA^^M#1\\endverbatim[#1|endgroup|medskip|noindent|ignorespaces]]",
    ),
    "\\leftguillemet": ("", "\\def\\leftguillemet{\\leavevmode\\raise.25ex\\hbox{$\\scriptscriptstyle\\ll$}}"),
    "\\rightguillemet": ("", "\\def\\rightguillemet{\\leavevmode\\raise.25ex\\hbox{$\\scriptscriptstyle\\gg$}}"),
    "\\euro": ("", "\\def\\euro{\\leavevmode\\hbox{\\rlap{\\kern.05em\\raise.1ex\\hbox{=}}C}}"),
    "\\high": ("", "\\def\\high#1{\\leavevmode\\raise.7ex\\hbox{\\sevenrm#1}}"),
    "\\low": ("", "\\def\\low#1{\\leavevmode\\lower.4ex\\hbox{\\sevenrm#1}}"),
    "\\under": ("", "\\def\\under#1{$\\underline{\\hbox{#1}}$}"),
    "\\strike": ("", "\\def\\strike#1{\\leavevmode\\setbox0=\\hbox{#1}\\rlap{\\vrule height.65ex depth-.55ex width\\wd0}\\box0{}}"),
    "\\sc": ("", "\\font\\sc=cmcsc10"),
    "\\ogonek": ("", "\\def\\ogonek#1{\\setbox0=\\hbox{#1}\\leavevmode\\rlap{\\lower.35ex\\hbox to\\wd0{\\hfil$\\scriptscriptstyle\\lhook$}}\\box0{}}"),
    "\\ring": ("", "\\def\\ring#1{{\\accent23 #1}}"),
    "\\href": (
        "",
        "\\def\\href{\\begingroup\\catcode`\\#=12 \\catcode`\\%=12 \\catcode`\\&=12 \\catcode`\\_=12 \\catcode`\\~=12 \\catcode`\\^=12 \\hrefA}\n"
        "\\def\\hrefA#1{\\endgroup\\hrefB{#1}}\n"
        "\\def\\hrefB#1#2{\\ifx\\pdfstartlink\\undefined#2\\else\\leavevmode\\pdfstartlink attr{/Border[0 0 0]} "
        "user{/Subtype/Link/A<</S/URI/URI(#1)>>}#2\\pdfendlink\\fi}",
    ),
    "\\picture": (
        "",
        "\\def\\picture#1#2{\\hbox{\\ifx\\XeTeXpicfile\\undefined\\ifx\\pdfximage\\undefined\\ifx\\saveimageresource\\undefined[#2]\\else"
        "\\saveimageresource#1{#2}\\useimageresource\\lastsavedimageresourceindex\\fi\\else\\pdfximage#1{#2}\\pdfrefximage\\pdflastximage\\fi"
        "\\else\\xetexpicture#2.pdf\\relax \"#2\" #1 \\fi}}\n"
        "\\def\\xetexpicture#1.pdf#2\\relax{\\def\\rest{#2}\\ifx\\rest\\empty\\XeTeXpicfile\\else\\XeTeXpdffile\\fi}",
    ),
    "\\Bbb": ("", "\\input amssym"),
    "\\iint": ("", "\\def\\iint{\\int\\mkern-9mu\\int}"),
    "\\iiint": ("", "\\def\\iiint{\\int\\mkern-9mu\\int\\mkern-9mu\\int}"),
    "\\oiint": ("", "\\def\\oiint{\\oint\\mkern-12mu\\oint}"),
    "\\iddots": ("", "\\def\\iddots{\\mathinner{\\mkern1mu\\raise1pt\\hbox{.}\\mkern2mu\\raise4pt\\hbox{.}\\mkern2mu\\raise7pt\\vbox{\\kern7pt\\hbox{.}}\\mkern1mu}}"),
    "\\mathring": ("", "\\def\\mathring{\\mathaccent\"7017 }"),
    "\\dddot": ("", "\\def\\dddot#1{\\mathop{#1}\\limits^{\\hbox{...}}}"),
    "\\impliedby": ("", "\\def\\impliedby{\\Longleftarrow}"),
    "\\mathsection": ("", "\\def\\mathsection{\\hbox{\\S}}"),
    "\\mathparagraph": ("", "\\def\\mathparagraph{\\hbox{\\P}}"),
    "\\degree": ("", "\\def\\degree{^\\circ}"),
    "\\operator": ("", "\\def\\operator#1{\\mathop{\\rm #1}\\nolimits}"),
}  # fmt: skip


class Plain(Writer):
    dialect = "plain"
    CENTER = "\\begincentered\n%s\n\\endcentered"
    br = "\\hfil\\break\n"
    SIGNS = {
        "\\": "$\\backslash$", "{": "$\\{$", "}": "$\\}$", "%": "\\%", "$": "\\$", "#": "\\#", "&": "\\&", "_": "\\_", "~": "\\char126{}", "^": "\\char94{}",
        "<": "$<$", ">": "$>$", "|": "$|$", "\u00a0": "~", "\u2009": "\\thinspace{}", "\u2006": "\\thinspace{}", "\u202f": "\\thinspace{}", "\u200b": "",
        "\u2013": "--", "\u2014": "---", "\u201c": "``", "\u201d": "''", "\u2018": "`", "\u2019": "'", "¿": "?`", "¡": "!`", "\u00ad": "\\-",
        "·": "$\\cdot$", "°": "$^\\circ$", "\u2011": "-", "•": "$\\bullet$", "«": "\\leftguillemet{}", "»": "\\rightguillemet{}", "€": "\\euro{}",
        "„": ",,", "\u2002": "\\enspace{}", "\u2003": "\\quad{}",
    }  # fmt: skip

    def __init__(self, doc: dict):
        super().__init__(doc)
        self.tt = False
        self.level = 0

    def text(self, t: str) -> str:
        return "".join(self.sign(c) for c in unicodedata.normalize("NFC", t))

    def sign(self, c: str) -> str:
        if self.tt and c in "\\{}%$#&_~^<>|\"'`-":  # the typewriter font has them all where ASCII has them
            return c if c in "<>|\"'-" else f"\\char{ord(c)}{{}}"
        if c in self.SIGNS:
            return self.SIGNS[c]
        if ord(c) < 127:
            return c
        if c in _LETTERS:
            return _LETTERS[c] + "{}"
        apart = unicodedata.normalize("NFD", c)
        if len(apart) == 2 and apart[0].isascii() and apart[1] in _ACCENTS:
            letter = {"i": "\\i", "j": "\\j"}.get(apart[0], apart[0]) if apart[1] not in "\u0323\u0327\u0331\u0328" else apart[0]
            return f"{{{_ACCENTS[apart[1]]}{letter}}}"
        if c in signs():
            return f"${self.math(signs()[c])}$"
        self.lost.add(c)
        return c

    def math(self, tex: str) -> str:
        return for_plain(super().math(tex))

    def write(self) -> str:
        body = self.front() + self.blocks(self.doc["blocks"])
        head = "\n".join([f"% language: {self.lang}", BEGIN, *self.definitions(body), END])
        return f"{head}\n{self.for_drawings()}\n{body}\n\n\\bye\n"

    def definitions(self, body: str) -> list[str]:
        """The macros that this text uses."""
        used: list[str] = []

        def need(name: str) -> None:
            if name in used or name not in DEFINITIONS:
                return
            for other in re.findall(r"\\[A-Za-z]+", DEFINITIONS[name][0]):
                need(other)
            used.append(name)

        shown = re.sub(r"\\beginverbatim.*?\\endverbatim", r"\\beginverbatim", body, flags=re.S)
        for name in re.findall(r"\\[A-Za-z]+", shown):
            need(name)
        if "\\label" in used:  # it writes the number of the section
            need("\\sectionnumber")
        if set(_ams()) & set(re.findall(r"\\[A-Za-z]+", shown)):
            need("\\Bbb")
        order = [n for n in DEFINITIONS if n in used]
        first = [n for n in ("\\sectionnumber", "\\label") if n in order]
        order = [*first, *(n for n in order if n not in first)]
        return [DEFINITIONS[n][1] for n in order]

    def front(self) -> str:
        title, authors, date = _format(self.doc, "title"), _several(self.doc, "author"), _format(self.doc, "date")
        lines = [f"\\title{{{self.inlines(title)}}}"] if title else []
        lines += [f"\\author{{{self.inlines(a)}}}" for a in authors]
        lines += [f"\\date{{{self.inlines(date)}}}"] if date else []
        out = "\n".join(lines) + "\n\n" if lines else ""
        if (x := self.doc["meta"].get("abstract")) and (blocks := x["c"] if x["t"] == "MetaBlocks" else [el("Para", _format(self.doc, "abstract"))]):
            out += f"\\beginabstract{{{ABSTRACT.get(self.lang, ABSTRACT['en'])}}}\n{self.blocks(blocks)}\n\\endabstract\n\n"
        return out

    def formula(self, tex: str, label: str) -> str:
        return f"\n$$\n  {self.math(tex)}" + (f"\n  \\eqno\\formulanumber{{{label}}}" if label else "") + "\n$$\n"

    def reference(self, kind: str, label: str) -> str:
        return f"\\{kind}{{{label}}}"

    def _font(self, name: str, c, after: str = "") -> str:
        return f"{{\\{name} {self.inlines(c)}{after}}}"

    def i_emph(self, c):
        return self._font("it", c, "\\/")

    def i_strong(self, c):
        return self._font("bf", c)

    def i_smallcaps(self, c):
        return self._font("sc", c)

    def i_underline(self, c):
        return f"\\under{{{self.inlines(c)}}}"

    def i_strikeout(self, c):
        return f"\\strike{{{self.inlines(c)}}}"

    def i_superscript(self, c):
        return f"\\high{{{self.inlines(c)}}}"

    def i_subscript(self, c):
        return f"\\low{{{self.inlines(c)}}}"

    def i_quoted(self, c):
        return f"`{self.inlines(c[1])}'" if c[0]["t"] == "SingleQuote" else f"``{self.inlines(c[1])}''"

    def i_code(self, c):
        self.tt = True
        try:
            return f"{{\\tt {self.text(c[1])}}}"
        finally:
            self.tt = False

    def i_linebreak(self, _c):
        return self.br

    def i_link(self, c):
        url = c[2][0]
        if url.startswith("#") or re.search(r"[\\{}]", url):
            return self.inlines(c[1])
        return f"\\href{{{url}}}{{{self.inlines(c[1])}}}"

    def i_image(self, c):
        if code := self.drawing(c[2][0]):
            return code
        width = _width(c[0])
        return f"\\picture{{{'width' + width if width else ''}}}{{{c[2][0]}}}"

    def i_note(self, c):
        self.notes += 1
        return f"\\footnote{{$^{{{self.notes}}}$}}{{{self.blocks(c)}}}"

    def b_header(self, c):
        level, (label, classes, _), title = c
        name = "unnumbered" if "unnumbered" in classes else ("section", "subsection", "subsubsection")[min(level, 3) - 1]
        return f"\\{name}{{{self.inlines(title)}}}" + (f"\\label{{{label}}}" if label else "")

    def b_codeblock(self, c):
        return f"\\beginverbatim\n{c[1]}\n\\endverbatim"

    def b_blockquote(self, c):
        return f"\\beginquote\n{self.blocks(c)}\n\\endquote"

    def _items(self, items, marks) -> str:
        self.level += 1
        name = "\\item" + "item" * (min(self.level, 3) - 1)
        out = []
        for mark, item in zip(marks, items):  # noqa: B905
            first = True
            for b in item:
                made = self.block(b)
                if b["t"] in ("BulletList", "OrderedList", "DefinitionList", "CodeBlock"):
                    out.append(made)
                else:
                    out.append(f"{name}{{{mark if first else ''}}} {made}")
                first = False
        self.level -= 1
        return "\n".join(out) + ("" if self.level else "\n\\smallskip")

    def b_bulletlist(self, c):
        return self._items(c, ["$\\bullet$"] * len(c))

    def b_orderedlist(self, c):
        (start, style, _), items = c

        def mark(n: int) -> str:
            if style["t"] in ("LowerAlpha", "UpperAlpha") and n < 27:
                return chr((96 if style["t"] == "LowerAlpha" else 64) + n) + "."
            if style["t"] in ("LowerRoman", "UpperRoman"):
                return ("\\romannumeral" + str(n) + "." if style["t"] == "LowerRoman" else f"\\uppercase\\expandafter{{\\romannumeral{n}}}.")
            return f"{n}."

        return self._items(items, [mark(n) for n in range(start, start + len(items))])

    def b_definitionlist(self, c):
        return "\n".join(f"\\term{{{self.inlines(term)}}} " + "\n\n".join(self.blocks(d) for d in told) for term, told in c) + "\n\\smallskip"

    def b_horizontalrule(self, _c):
        return "\\medskip\\hrule\\medskip"

    def b_table(self, c):
        rows, heads, _ = rows_of({"c": c})
        ways = {"l": "\\quad#\\hfil\\quad", "c": "\\quad\\hfil#\\hfil\\quad", "r": "\\quad\\hfil#\\quad"}
        lines = ["\\vbox{\\halign{\\strut" + "&".join(ways[side(x)] for x in c[2]) + "\\cr", "\\noalign{\\hrule}"]
        for i, cells in enumerate(rows):
            lines.append(" & ".join(self.cell(x) for x in cells) + " \\cr")
            if i + 1 == heads:
                lines.append("\\noalign{\\hrule}")
        made = "$$\n" + "\n".join(lines) + "\n\\noalign{\\hrule}}}\n$$"
        said, label = self.caption(c[1][1]), c[0][0]
        return made + (f"\n\\tablecaption{{{label}}}{{{said}}}" if said or label else "")

    def b_figure(self, c):
        said, label = self.caption(c[1][1]), c[0][0]
        return f"\\midinsert\n\\centerline{{{self.blocks(c[2])}}}\n\\smallskip\n\\figurecaption{{{label}}}{{{said}}}\n\\endinsert"


def _ams() -> frozenset:
    return frozenset({"\\Bbb", "\\frak", *(k for k, p in F._packages().items() if p == "amssymb")})


# Commands that LaTeX has for formulas and ConTeXt has not.
_CONTEXT_LACKS = {"\\mathsection": "\\text{§}", "\\mathparagraph": "\\text{¶}", "\\iddots": "\\mathinner{⋰}", "\\gneq": "\\mathrel{⪈}", "\\diagup": "\\mathrel{/}",
                  "\\diagdown": "\\mathrel{\\backslash}", "\\degree": "^\\circ", "\\backprime": "‵"}  # fmt: skip


def for_plain(tex: str) -> str:
    """What is left of LaTeX's own commands in a formula, in words that Plain TeX has."""
    tex = re.sub(r"\\mathbb\s*\{([^{}]*)\}", r"{\\Bbb \1}", tex)
    tex = re.sub(r"\\mathfrak\s*\{([^{}]*)\}", r"{\\frak \1}", tex)
    tex = re.sub(r"\\(?:overrightarrow|overleftarrow)", lambda m: m[0], tex)
    tex = re.sub(r"\\mathop\{\\rm ([A-Za-z]+)\}(?!\\limits)", r"\\operator{\1}", tex)
    for ours, plain in (("\\lVert", "\\Vert"), ("\\rVert", "\\Vert"), ("\\lvert", "\\vert"), ("\\rvert", "\\vert"), ("\\implies", "\\Longrightarrow"),
                        ("\\iff", "\\Longleftrightarrow"), ("\\dotsc", "\\ldots"), ("\\dotsb", "\\cdots"), ("\\lbrack", "["), ("\\rbrack", "]")):  # fmt: skip
        tex = re.sub(re.escape(ours) + r"(?![A-Za-z])", lambda _m, p=plain: p, tex)
    return tex


def write(doc: dict, family: str, drawn=None) -> tuple[str, set[str]]:
    """The document, and what could not be said in it. `drawn` are its drawings, if it has any: their code is put where the
    document has a picture by the name of one."""
    w = {"context": Context, "plain": Plain}[family](doc)
    w.drawn = drawn
    return w.write(), w.lost

