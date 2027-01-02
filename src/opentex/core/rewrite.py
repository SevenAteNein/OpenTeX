"""What some common LaTeX packages and classes add, said in LaTeX's own words, for Pandoc and through it for every other format:
quantities (siunitx), delimiters (mathtools), boxes that are theorems (tcolorbox), slides (beamer), a bibliography written by
hand, and abstracts and keywords however a journal's class wants them. Each function gives the text back as it is where there
is nothing of the kind."""

from __future__ import annotations

import re

from . import authors
from .calm import calmly

ARG = r"\{((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}"  # {…}, with two more levels inside
OPTION = r"(?:\s*\[[^\]]*\])?"

# ── siunitx ──

UNITS = {
    "metre": "m", "meter": "m", "gram": "g", "second": "s", "ampere": "A", "kelvin": "K", "mole": "mol", "candela": "cd", "kilogram": "kg", "hertz": "Hz",
    "newton": "N", "pascal": "Pa", "joule": "J", "watt": "W", "coulomb": "C", "volt": "V", "farad": "F", "siemens": "S", "weber": "Wb", "tesla": "T",
    "henry": "H", "lumen": "lm", "lux": "lx", "becquerel": "Bq", "gray": "Gy", "sievert": "Sv", "katal": "kat", "radian": "rad", "steradian": "sr",
    "minute": "min", "hour": "h", "day": "d", "hectare": "ha", "litre": "l", "liter": "L", "tonne": "t", "electronvolt": "eV", "dalton": "Da", "bar": "bar",
    "barn": "b", "decibel": "dB", "neper": "Np", "bel": "B", "bit": "bit", "byte": "B", "astronomicalunit": "au", "parsec": "pc", "gauss": "G",
}  # fmt: skip
PREFIXES = {
    "yocto": "y", "zepto": "z", "atto": "a", "femto": "f", "pico": "p", "nano": "n", "milli": "m", "centi": "c", "deci": "d", "deca": "da", "hecto": "h",
    "kilo": "k", "mega": "M", "giga": "G", "tera": "T", "peta": "P", "exa": "E", "zetta": "Z", "yotta": "Y",
}  # fmt: skip
SHORT = {
    "m": "metre", "mm": "milli metre", "cm": "centi metre", "km": "kilo metre", "nm": "nano metre", "um": "micro metre", "s": "second", "ms": "milli second", "us": "micro second",
    "ns": "nano second", "g": "gram", "kg": "kilogram", "mg": "milli gram", "K": "kelvin", "N": "newton", "J": "joule", "kJ": "kilo joule", "W": "watt",
    "kW": "kilo watt", "V": "volt", "A": "ampere", "mA": "milli ampere", "Hz": "hertz", "kHz": "kilo hertz", "MHz": "mega hertz", "GHz": "giga hertz", "Pa": "pascal",
    "kPa": "kilo pascal", "mol": "mole", "eV": "electronvolt", "keV": "kilo electronvolt", "MeV": "mega electronvolt", "GeV": "giga electronvolt",
}  # fmt: skip
SIGNS = {"percent": "\\%", "ohm": "\\Omega", "degree": "{}^{\\circ}", "degreeCelsius": "{}^{\\circ}\\mathrm{C}", "celsius": "{}^{\\circ}\\mathrm{C}",
         "arcminute": "'", "arcsecond": "''", "angstrom": "\\text{Å}"}  # fmt: skip


def number(said: str) -> str:
    said = said.strip().replace("+-", "\\pm ").replace(",", ".")
    said = re.sub(r"(?:(?<!\s)\s+)?\\pm\s*", " \\\\pm ", said)
    said = re.sub(r"^\s*[eE]([+-]?\d+)$", r"10^{\1}", said)
    said = re.sub(r"(?<=[\d.)])\s*[eEdD]\s*([+-]?)(\d+)", lambda m: f" \\times 10^{{{'-' if m[1] == '-' else ''}{m[2]}}}", said)
    said = re.sub(r"(?<=\d)\s*x\s*(?=\d)", " \\\\times ", said)
    return said if not (" \\pm " in said and "\\times" in said) else said.replace(" \\times", ") \\times", 1).join(("(", ""))


def unit(said: str) -> str:
    """\\metre\\per\\second\\squared, or m.s^{-2}."""
    if "\\" not in said:
        parts = [p for p in re.split(r"[.~\s]+", said.strip()) if p]
        made = [re.sub(r"^([^\^_/]+)", r"\\mathrm{\1}", p) if p[0].isalpha() else p for p in parts]
        return "\\,".join(re.sub(r"/([A-Za-z]+)", r"/\\mathrm{\1}", p) for p in made)
    words = []
    for w, arg in re.findall(r"\\([A-Za-z]+)\s*(?:\{([^{}]*)\})?", said):
        words += [(x, "") for x in SHORT[w].split()] if w in SHORT else [(w, arg)]
    out, prefix, under, power, i = [], "", False, "", 0
    while i < len(words):
        w, arg = words[i]
        i += 1
        if w == "per":
            under = True
        elif w in ("square", "cubic"):
            power = "2" if w == "square" else "3"
        elif w == "raiseto":
            power = arg
        elif w == "micro":
            prefix = "\\mu "
        elif w in PREFIXES:
            prefix += PREFIXES[w]
        elif w in ("of", "cancel", "highlight"):
            continue
        else:
            if i < len(words) and words[i][0] in ("squared", "cubed", "tothe"):
                power = {"squared": "2", "cubed": "3"}.get(words[i][0], words[i][1])
                i += 1
            name = SIGNS.get(w) or f"\\mathrm{{{UNITS.get(w, w)}}}"
            if prefix.startswith("\\mu"):
                name = prefix + name
            elif prefix and name.startswith("\\mathrm{"):
                name = "\\mathrm{" + prefix + name[8:]
            elif prefix:
                name = f"\\mathrm{{{prefix}}}{name}"
            if under or power:
                power = f"{'-' if under else ''}{power or '1'}"
                name = f"{name}^{{{power}}}"
            out.append(name)
            prefix, under, power = "", False, ""
    return "\\,".join(out)


def angle(said: str) -> str:
    return "".join(number(p) + sign for p, sign in zip(said.split(";"), ("^{\\circ}", "'", "''")) if p.strip())  # noqa: B905


def _quantity(value: str, of: str) -> str:
    of = unit(of)
    return f"{number(value)}{'' if of.startswith('{}^') else chr(92) + ','}{of}"


QUANTITY = re.compile(
    rf"\\(?:(?P<two>qty|SI|numrange){OPTION}\s*{ARG}\s*(?:\[[^\]]*\])?\s*{ARG}|(?P<three>qtyrange|SIrange){OPTION}\s*{ARG}\s*{ARG}\s*{ARG}"
    rf"|(?P<one>num|ang|unit|si){OPTION}\s*{ARG})"
)


def quantities(tex: str) -> str:
    """The formula for each quantity, to be put where formulas can stand."""

    def made(m: re.Match) -> str:
        if m["one"]:
            said = m[m.re.groupindex["one"] + 1]
            return {"num": number, "ang": angle}.get(m["one"], unit)(said)
        if m["two"]:
            a, b = m[2], m[3]
            return f"{number(a)}\\text{{–}}{number(b)}" if m["two"] == "numrange" else _quantity(a, b)
        a, b, of = m[5], m[6], m[7]
        return f"{number(a)}\\text{{–}}{_quantity(b, of)}"

    return QUANTITY.sub(made, tex)


def columns_of_numbers(tex: str) -> str:
    """siunitx's S columns: to the right, as numbers are."""

    def made(m: re.Match) -> str:
        return m[1] + "{" + re.sub(r"\bS\s*\[[^\]]{0,2000}\]|[Ss](?![a-z]{2})", "r", m[2]) + "}"

    return re.sub(r"(\\begin\{(?:tabular|longtable|tabularx|array)\}(?:\s*\[[^\]]*\])?(?:\s*\{[^{}]*\}(?=\s*\{))?\s*)" + ARG, made, tex)


# ── mathtools, tcolorbox ──


def delimiters(tex: str) -> str:
    """\\DeclarePairedDelimiter{\\abs}{\\lvert}{\\rvert} as an ordinary command."""
    names = []

    def made(m: re.Match) -> str:
        names.append(m[1])
        left, right = (x.strip() for x in (m[2], m[3]))
        return f"\\newcommand{{\\{m[1]}}}[1]{{\\left{left} #1\\right{right}}}"

    tex = re.sub(rf"\\DeclarePairedDelimiter\s*\{{?\s*\\([A-Za-z]+)\s*\}}?\s*{ARG}\s*{ARG}", made, tex)
    for name in names:
        tex = re.sub(rf"\\{name}(?:\*|\s*\[[^\]]*\])(?=\s*\{{)", lambda _m, n=name: f"\\{n}", tex)
    return tex


def boxed_theorems(tex: str) -> str:
    """\\newtcbtheorem{theorem}{Theorem}{…}{thm}, and \\begin{theorem}{Title}{label}."""
    for m in list(re.finditer(rf"\\newtcbtheorem{OPTION}\s*{ARG}\s*{ARG}\s*{ARG}\s*{ARG}", tex)):
        name, title, prefix = m[1], m[2], m[4]
        tex = tex.replace(m[0], f"\\newtheorem{{{name}}}{{{title}}}\n\\newtheorem*{{{name}*}}{{{title}}}")
        tex = re.sub(rf"(\\begin\{{{re.escape(name)}\*\}}){OPTION}\s*{ARG}(?:\s*\{{\s*\}})?", lambda b: b[1] + (f"[{b[2]}]" if b[2].strip() else ""), tex)

        def begin(b: re.Match, name=name, prefix=prefix) -> str:
            title = f"[{b[1]}]" if b[1].strip() else ""
            return f"\\begin{{{name}}}{title}" + (f"\\label{{{prefix}:{b[2]}}}" if b[2].strip() else "")

        tex = re.sub(rf"\\begin\{{{re.escape(name)}\}}{OPTION}\s*{ARG}\s*{ARG}", begin, tex)
    return tex


# ── beamer ──


@calmly
def slides(tex: str) -> str:
    """Beamer's frames and blocks are unknown to Pandoc: a heading starts a slide."""
    tex = re.sub(r"\\(?:uncover|only|onslide|visible|invisible)\s*<[^<>]*>", "", tex)
    tex = re.sub(r"(\\(?:item|alert|begin\{\w+\*?\}))\s*<[^<>]*>", r"\1", tex)
    tex = re.sub(r"(\\begin\{(?:itemize|enumerate|description)\})\s*\[<[^\]]*\]", r"\1", tex)
    tex = re.sub(r"\\pause(?![A-Za-z])", "", tex)
    tex = re.sub(r"\\begin\{column\}\s*(?:\[[^\]]*\])?\s*" + ARG, r"\\begin{column}", tex)
    tex = re.sub(r"\\begin\{columns\}\s*\[[^\]]*\]", r"\\begin{columns}", tex)
    tex = re.sub(r"\\begin\{(block|alertblock|exampleblock)\}\s*" + ARG, r"\n\n\\textbf{\2}\n\n", tex)
    tex = re.sub(r"\\end\{(?:block|alertblock|exampleblock)\}", "\n\n", tex)

    def frame(m: re.Match) -> str:
        title, inside = m[1] or "", m[3]
        if t := re.search(r"\\frametitle\s*(?:<[^<>]*>)?\s*" + ARG, inside):
            title, inside = t[1], inside.replace(t[0], "", 1)
        inside = re.sub(r"\\framesubtitle\s*" + ARG, r"\n\n\\emph{\1}\n\n", inside)
        inside = re.sub(r"\\(?:titlepage|maketitle|tableofcontents(?:\[[^\]]*\])?|centering)(?![A-Za-z])", "", inside)
        if not re.sub(r"(?<!\\)%.*", "", inside).strip():  # the title has a slide already, and a table of contents nothing to show
            return ""
        subtitle = f"\\emph{{{m[2]}}}\n\n" if m[2] else ""
        return f"\n\n\\subsection*{{{title}}}\n\n{subtitle}{inside}\n\n"

    tex = re.sub(r"\\subsection\*?\s*(?:\[[^\]]*\])?\s*" + ARG, "", tex)  # shown in the outline, not on a slide
    head = r"\\begin\{frame\}\s*(?:<[^<>]*>)?\s*(?:\[[^\]]*\])?(?:[ \t]*" + ARG + r")?(?:[ \t]*" + ARG + r")?"
    return re.sub(head + r"(.*?)\\end\{frame\}", frame, tex, flags=re.S)


def _group(tex: str, at: int) -> int:
    """Where the {…} that begins at `at` ends; -1 if it does not."""
    depth, i = 0, at
    while i < len(tex):
        c = tex[i]
        if c == "\\":
            i += 1
        elif c in "{}":
            depth += 1 if c == "{" else -1
            if not depth:
                return i + 1
        i += 1
    return -1


def poster(tex: str) -> str:
    """tikzposter's \\block{Title}{Words} as a heading and what it is about."""
    tex = re.sub(r"\\(?:column|subcolumn)\s*\{[^{}]*\}|\\(?:begin|end)\s*\{(?:sub)?columns\}", "", tex)
    tex = re.sub(r"(?m)^[ \t]*%[^\n]*\n", "", tex)  # a block in a comment is none
    figure = r"\\begin\{tikzfigure\}\s*(?:\[((?:[^\[\]{}]|\{[^{}]*\})*)\])?(.*?)\\end\{tikzfigure\}"
    tex = re.sub(figure, lambda m: f"\\begin{{figure}}{m[2]}" + (f"\\caption{{{m[1]}}}" if m[1] else "") + "\\end{figure}", tex, flags=re.S)
    rx = re.compile(r"\\(block|innerblock|note)(?![A-Za-z])\s*(?:\[[^\]]*\]\s*)?(?=\{)")
    while m := rx.search(tex):
        end = _group(tex, m.end())
        title, words = tex[m.end() + 1 : end - 1], ""
        if end > 0 and m[1] != "note" and (n := re.compile(r"\s*(?=\{)").match(tex, end)):
            last = _group(tex, n.end())
            title, words, end = title, tex[n.end() + 1 : last - 1], last
        if end < 0:
            break
        head = "" if not title.strip() else f"\\section*{{{title}}}" if m[1] == "block" else title if m[1] == "note" else f"\\textbf{{{title}}}"
        tex = f"{tex[: m.start()]}\n\n{head}\n\n{words}\n\n{tex[end:]}"
    return tex


# ── what journals' classes want in their own way ──

KEYWORDS = {"german": "Schlagwörter", "spanish": "Palabras clave", "french": "Mots-clés", "italian": "Parole chiave", "portuguese": "Palavras-chave"}
REFERENCES = {"german": "Literatur", "spanish": "Referencias", "french": "Références", "italian": "Riferimenti bibliografici",
              "portuguese": "Referências", "dutch": "Referenties"}  # fmt: skip


def in_language(words: dict[str, str], tex: str, otherwise: str) -> str:
    return next((word for name, word in words.items() if re.search(rf"\\(?:usepackage|documentclass)\s*\[[^\]]*{name}", tex)), otherwise)


_LANGUAGES = {  # babel's and polyglossia's names, and TeXmacs' where they differ
    **{name: "german" for name in ("ngerman", "austrian", "naustrian", "nswissgerman", "swissgerman")}, "francais": "french", "acadian": "french",
    "canadien": "french", "brazil": "portuguese", "brazilian": "portuguese", "portuges": "portuguese", "magyar": "hungarian", "slovenian": "slovene",
    "american": "english", "usenglish": "english", "ukenglish": "british", "polutonikogreek": "greek", "mexican": "spanish",
}  # fmt: skip
TEXMACS_LANGUAGES = {"british", "bulgarian", "chinese", "croatian", "czech", "danish", "dutch", "english", "finnish", "french", "german", "greek", "hungarian",
                     "italian", "japanese", "korean", "polish", "portuguese", "romanian", "russian", "slovak", "slovene", "spanish", "swedish", "ukrainian"}  # fmt: skip
QUOTES = {"german": "„“‚‘", "czech": "„“‚‘", "slovak": "„“‚‘", "slovene": "„“‚‘", "bulgarian": "„“‚‘", "polish": "„”‚’", "romanian": "„”«»", "hungarian": "„”»«",
          "croatian": "„”‚’", "french": "«»“”", "italian": "«»“”", "spanish": "«»“”", "portuguese": "«»“”", "russian": "«»„“", "ukrainian": "«»„“",
          "greek": "«»“”", "swedish": "””’’", "finnish": "””’’"}  # fmt: skip


def main_language(tex: str) -> str:
    """The name that TeXmacs has for the language of a document, or nothing."""
    m = re.search(r"^[^%\n]*\\(?:setmainlanguage|setdefaultlanguage)\s*(?:\[[^\]]*\])?\s*\{(\w+)\}", tex, re.M)
    name = m[1] if m else ""
    if not name and (m := re.search(r"^[^%\n]*\\usepackage\s*\[([^\]]*)\]\s*\{babel\}", tex, re.M)):
        given = [x.strip() for x in m[1].split(",") if x.strip()]
        plain = [x for x in given if "=" not in x]
        name = next((x.split("=")[1].strip() for x in given if x.startswith("main")), plain[-1] if plain else "")
    name = _LANGUAGES.get(name.lower(), name.lower())
    return name if name in TEXMACS_LANGUAGES else ""


def quotes(tex: str, name: str, depth: int = 0) -> str:
    """csquotes: the marks that its command would set."""
    signs = QUOTES.get(name, "“”‘’")
    left, right = signs[2 * (depth % 2)], signs[2 * (depth % 2) + 1]
    return re.sub(r"\\enquote(\*?)\s*" + ARG, lambda m: (signs[2] if m[1] else left) + quotes(m[2], name, depth + 1) + (signs[3] if m[1] else right), tex)


def small_drawings(tex: str) -> str:
    """\\tikz …; within a line: its coordinates are no words."""
    return re.sub(r"\\tikz(?![A-Za-z])\s*(?:\[[^\]]*\]\s*)?(?:" + ARG + r"|(?:[^;{}]|\{[^{}]*\})*;)", "", tex)


def for_texmacs(tex: str) -> str:
    """Without the commands whose names TeXmacs would print, as it knows none of them."""
    tex = re.sub(r"\\addcontentsline\s*\{[^{}]*\}\s*\{[^{}]*\}\s*" + ARG + r"|\\phantomsection(?![A-Za-z])(?:\{\})?", "", tex)
    tex = re.sub(r"\\rule\s*(?:\[[^\]]*\]\s*)?" + ARG + r"\s*" + ARG, "", tex)
    tex = re.sub(r"\\nolinkurl\s*" + ARG, r"\\texttt{\1}", tex)
    for name, begin, end in (("affiliations", "\\begin{itemize}", "\\end{itemize}"), ("addendum", "\\begin{description}", "\\end{description}"), ("methods", "\\section*{Methods}", "")):
        tex = tex.replace(f"\\begin{{{name}}}", begin).replace(f"\\end{{{name}}}", end)
    return tex


def who(tex: str) -> str:
    """The authors in LaTeX's plain form, and below the title what else a class has commands for."""
    tex, about = authors.plain(tex)
    if about and (m := re.search(r"^[^%\n]*?\\maketitle(?![A-Za-z])", tex, re.M) or re.search(r"^[^%\n]*?\\begin\s*\{document\}", tex, re.M)):
        tex = tex[: m.end()] + "\n\n" + "\n\n".join(about) + "\n\n" + tex[m.end() :]
    return tex


def front(tex: str) -> str:
    """An abstract and keywords given as commands, or before the document begins."""
    begin = re.search(r"^[^%\n]*?\\begin\s*\{document\}", tex, re.M)
    if not begin:
        return tex
    tex = re.sub(r"\\acks\s*" + ARG, r"\n\n\\textbf{Acknowledgements.} \1\n\n", tex)
    tex = re.sub(r"\\IEEEPARstart\s*" + ARG + r"\s*" + ARG, r"\1\2", who(tex))  # a large first letter
    begin = re.search(r"^[^%\n]*?\\begin\s*\{document\}", tex, re.M)
    word, early = in_language(KEYWORDS, tex, "Keywords"), []

    def keywords(said: str) -> str:
        said = re.sub(r"(?:(?<!\s)\s+)?\\(?:sep|and)(?![A-Za-z])\s*", ", ", said).strip().rstrip(",")
        return f"\n\n\\textbf{{{word}:}} {said}\n\n" if said else ""

    def put(m: re.Match) -> str:
        made = f"\n\\begin{{abstract}}\n{m['abstract']}\n\\end{{abstract}}\n" if m["abstract"] is not None else keywords(m["words"] or m["inside"] or "")
        if m.start() < begin.start():
            early.append(made)
            return ""
        return made

    one, two = ARG.replace("((", "(?P<abstract>(", 1), ARG.replace("((", "(?P<words>(", 1)
    rx = rf"\\abstract\s*{one}|\\keywords\s*{two}|\\begin\{{(?P<env>keywords?|IEEEkeywords)\}}(?P<inside>.*?)\\end\{{(?P=env)\}}"
    if re.search(r"\\(?:re)?newcommand\*?\s*\{?\\(?:abstract|keywords)|\\def\s*\\(?:abstract|keywords)", tex):
        return tex
    tex = re.sub(rx, put, tex, flags=re.S)
    if early:
        begin = re.search(r"^[^%\n]*?\\begin\s*\{document\}", tex, re.M)
        tex = tex[: begin.end()] + "\n" + "".join(early) + tex[begin.end() :]
    return tex


def bibliography(tex: str) -> str:
    """A list of sources written by hand: numbered here, as nothing else would."""
    m = re.search(r"\\begin\{thebibliography\}\s*" + ARG + r"(.*?)\\end\{thebibliography\}", tex, re.S)
    if not m:
        return tex
    parts = re.split(r"\\bibitem\s*(?:\[((?:[^\[\]{}]|\{[^{}]*\})*)\])?\s*\{([^{}]*)\}", m[2])
    marks, items = {}, []
    for i in range(1, len(parts), 3):
        mark = (parts[i] or "").strip()
        mark = re.sub(r"\((\d{4}\w?)\).*$", r" \1", mark) if mark else str(len(items) + 1)
        marks[parts[i + 1].strip()] = mark
        items.append(f"\\item[{{[{mark}]}}] {parts[i + 2].strip()}")
    title = in_language(REFERENCES, tex, "References")
    listed = f"\n\n\\section*{{{title}}}\n\\begin{{description}}\n" + "\n".join(items) + "\n\\end{description}\n" if items else ""
    tex = tex[: m.start()] + listed + tex[m.end() :]

    def cite(c: re.Match) -> str:
        note = f", {c[2]}" if c[2] else f", {c[1]}" if c[1] else ""
        return "[" + ", ".join(marks.get(k.strip(), "?") for k in c[3].split(",")) + note + "]"

    return re.sub(r"\\(?:cite[a-zA-Z]*|parencite|textcite)\*?\s*(?:\[([^\]]*)\])?(?:\[([^\]]*)\])?\s*\{([^{}]*)\}", cite, tex)
