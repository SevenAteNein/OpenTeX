r"""Drawings made with TikZ and its relatives, on their way from one format into another.

TikZ runs in LaTeX, ConTeXt, and Plain TeX: there the code itself moves, with the libraries, colours, styles, and macros it needs.
Typst and TeXmacs have no TikZ. A drawing is compiled by itself for them and stands in the document as a picture; the code is
kept beside the picture (drawings/main-1.tikz), and a translation back to TeX takes it from there.

While a document is translated, a drawing is a picture by the name of opentex-drawing-3.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from .calm import calm
from .compiler import program, tool_env

NAME = "opentex-drawing-"
FOLDER = "drawings"
KINDS = ("tikzpicture", "tikzcd", "circuitikz", "forest", "pspicture", "picture")
_BEGIN = re.compile(rf"\\begin\s*\{{(?P<kind>{'|'.join(KINDS)})(?P<star>\*?)\}}|\\tikz(?![A-Za-z@])")
_WRAP = re.compile(r"\\(?:resizebox\*?\s*\{[^{}]*\}\s*\{[^{}]*\}|scalebox\s*\{[^{}]*\}|adjustbox\s*\{[^{}]*\})\s*\{\s*(?:%[^\n]*\n\s*)?$")
_VERBATIM = re.compile(r"\\begin\{(verbatim\*?|lstlisting|minted|Verbatim|comment)\}.*?\\end\{\1\}|\\(?:verb|lstinline)\*?(?:\[[^\]]*\])?([^A-Za-z\s*]).*?\2|(?<!\\)%[^\n]*", re.S)
_BEGIN_DOCUMENT = re.compile(r"^[^%\n]*?\\begin\s*\{document\}", re.M)
_TIMEOUT = 90

# The colours that every LaTeX document with xcolor knows.
_COLORS = {
    "red": (1, 0, 0), "green": (0, 1, 0), "blue": (0, 0, 1), "cyan": (0, 1, 1), "magenta": (1, 0, 1), "yellow": (1, 1, 0), "black": (0, 0, 0),
    "white": (1, 1, 1), "gray": (0.5, 0.5, 0.5), "darkgray": (0.25, 0.25, 0.25), "lightgray": (0.75, 0.75, 0.75), "brown": (0.75, 0.5, 0.25),
    "lime": (0.75, 1, 0), "olive": (0.5, 0.5, 0), "orange": (1, 0.5, 0), "pink": (1, 0.75, 0.75), "purple": (0.75, 0, 0.25), "teal": (0, 0.5, 0.5),
    "violet": (0.5, 0, 0.5),
}  # fmt: skip
_PRIMARY = ("red", "green", "blue", "cyan", "magenta", "yellow", "black", "white")

# What LaTeX has for the words in a drawing, and the others have not.
_WORDS = {
    "context": {
        "textbf": "#1{{\\bf#1}}", "textit": "#1{{\\it#1}}", "emph": "#1{{\\em#1}}", "textsf": "#1{{\\ss#1}}", "texttt": "#1{{\\tt#1}}", "textrm": "#1{{\\rm#1}}",
        "bfseries": "{\\bf}", "itshape": "{\\it}", "sffamily": "{\\ss}", "ttfamily": "{\\tt}", "rmfamily": "{\\rm}", "normalfont": "{\\tf}",
        "tiny": "{\\tfxx}", "scriptsize": "{\\tfxx}", "footnotesize": "{\\tfx}", "small": "{\\tfx}", "normalsize": "{\\tf}",
        "large": "{\\tfa}", "Large": "{\\tfb}", "LARGE": "{\\tfc}", "huge": "{\\tfd}",
    },
    "plain": {
        "textbf": "#1{{\\bf#1}}", "textit": "#1{{\\it#1}}", "emph": "#1{{\\it#1}}", "textsf": "#1{{\\drawingsans#1}}", "texttt": "#1{{\\tt#1}}", "textrm": "#1{{\\rm#1}}",
        "bfseries": "{\\bf}", "itshape": "{\\it}", "sffamily": "{\\drawingsans}", "ttfamily": "{\\tt}", "rmfamily": "{\\rm}", "normalfont": "{\\rm}",
        "tiny": "{\\drawingsize{500}}", "scriptsize": "{\\drawingsize{700}}", "footnotesize": "{\\drawingsize{800}}", "small": "{\\drawingsize{900}}", "normalsize": "{\\drawingsize{1000}}",
        "large": "{\\drawingsize{1200}}", "Large": "{\\drawingsize{1440}}", "LARGE": "{\\drawingsize{1728}}", "huge": "{\\drawingsize{2074}}", "text": "#1{\\hbox{#1}}",
    },
}  # fmt: skip
_HELPERS = {
    "drawingsize": "\\def\\drawingsize#1{\\font\\drawrm=cmr10 scaled#1 \\font\\drawbf=cmbx10 scaled#1 \\font\\drawit=cmti10 scaled#1 "
    "\\font\\drawmi=cmmi10 scaled#1 \\font\\drawsy=cmsy10 scaled#1 \\textfont0=\\drawrm \\textfont1=\\drawmi \\textfont2=\\drawsy "
    "\\def\\rm{\\fam0\\drawrm}\\def\\bf{\\drawbf}\\def\\it{\\drawit}\\rm}",
    "drawingsans": "\\def\\drawingsans{\\font\\drawss=cmss10 \\drawss}",
}

_PACKAGES = re.compile(r"tikz|tikz-.*|pgf.*|circuitikz|forest|pst-.*|pstricks.*|xcolor|color|amsmath|amssymb|amsfonts|mathtools|bm|siunitx|physics|picture|pict2e|xfp|ifthen|calc|etoolbox|graphicx|adjustbox")
_FONTS = re.compile(r"fontenc|inputenc|fontspec|unicode-math|lmodern|newtx.*|newpx.*|libertin.*|mathptmx|mathpazo|times|helvet|courier|charter|fourier|kpfonts|cmbright|sourcesanspro|FiraSans|roboto|inconsolata|txfonts|pxfonts|palatino|tgtermes|tgpagella|tgheros|cfr-lm")


# ── pieces of TeX ──


def _end(tex: str, at: int, pair: str = "{}") -> int:
    """Where the group that begins at `at` ends, or -1. Within [ … ] what is in braces does not count."""
    depth, braces, i = 0, 0, at
    while i < len(tex):
        c = tex[i]
        if c == "\\":
            i += 2
            continue
        if c == "%":
            i = tex.find("\n", i)
            if i < 0:
                return -1
        elif pair != "{}" and c in "{}":
            braces += 1 if c == "{" else -1
        elif c == pair[0] and not braces:
            depth += 1
        elif c == pair[1] and not braces:
            depth -= 1
            if not depth:
                return i + 1
        i += 1
    return -1


def _skip(tex: str, at: int) -> int:
    return re.compile(r"(?:\s|%[^\n]*\n)*").match(tex, at).end()


def _arguments(tex: str, at: int) -> int:
    """Behind all [ … ] and { … } that follow."""
    while True:
        begin = _skip(tex, at)
        pair = {"{": "{}", "[": "[]"}.get(tex[begin : begin + 1])
        end = _end(tex, begin, pair) if pair else -1
        if end < 0:
            return at
        at = end


def _inline_end(tex: str, at: int) -> int:
    r"""Where \tikz …; or \tikz{…} ends."""
    at = _skip(tex, at)
    while tex[at : at + 1] == "[":
        if (end := _end(tex, at, "[]")) < 0:
            return -1
        at = _skip(tex, end)
    if tex[at : at + 1] == "{":
        return _end(tex, at)
    while at < len(tex):
        if tex[at] == ";":
            return at + 1
        if tex[at] == "{":
            at = _end(tex, at)
            if at < 0:
                return -1
            continue
        if tex[at] == "}" or tex.startswith("\n\n", at):
            return -1
        at += 2 if tex[at] == "\\" else 1
    return -1


def _hidden(tex: str) -> list[tuple[int, int]]:
    return [m.span() for m in _VERBATIM.finditer(calm(tex))]


_SHOWN = (("\\[", "\\]"), ("$$", "$$"), ("\\begin{equation*}", "\\end{equation*}"), ("\\begin{displaymath}", "\\end{displaymath}"))


def _displayed(tex: str, start: int, end: int) -> tuple[int, int]:
    """With the displayed formula that holds nothing but this drawing."""
    before, after = tex[:start].rstrip(), _skip(tex, end)
    for a, b in _SHOWN:
        if before.endswith(a) and (stop := re.compile(r"[.,;]?\s*").match(tex, after).end()) and tex.startswith(b, stop):
            return len(before) - len(a), stop + len(b)
    return start, end


def find(tex: str) -> list[tuple[int, int]]:
    """From where to where each drawing goes, with what scales it."""
    out, at, hidden = [], 0, _hidden(tex)
    while m := _BEGIN.search(tex, at):
        at = m.end()
        if inside := next((h for h in hidden if h[0] <= m.start() < h[1]), None):
            at = max(at, inside[1])
            continue
        if kind := m["kind"]:
            depth, end = 1, -1
            for n in re.compile(rf"\\(begin|end)\s*\{{{kind}\*?\}}").finditer(tex, m.end()):
                depth += 1 if n[1] == "begin" else -1
                if not depth:
                    end = n.end()
                    break
        else:
            end = _inline_end(tex, m.end())
        if end < 0:
            continue
        start = m.start()
        while (wrap := _WRAP.search(tex, max(0, start - 200), start)) and tex[(close := _skip(tex, end)) : close + 1] == "}":
            start, end = wrap.start(), close + 1
        out.append((start, end))
        at = end
    return out


# ── what a drawing needs ──


@dataclass
class Needs:
    packages: list[str] = field(default_factory=list)  # \usepackage lines
    libraries: list[str] = field(default_factory=list)
    plots: list[str] = field(default_factory=list)  # libraries of pgfplots
    colors: dict[str, tuple[str, str]] = field(default_factory=dict)  # name: model, values; the model "" is another colour
    lines: list[str] = field(default_factory=list)  # styles and macros, in LaTeX's words

    def add(self, other: Needs) -> None:
        for name in ("packages", "libraries", "plots", "lines"):
            mine = getattr(self, name)
            mine += [x for x in getattr(other, name) if x not in mine]
        for k, v in other.colors.items():
            self.colors.setdefault(k, v)

    def latex(self, there: str = "") -> str:
        """For a LaTeX document's preamble, without what it has already."""
        loaded = {p.strip() for m in re.finditer(r"\\usepackage\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}", there) for p in m[1].split(",")}
        out = [p for p in self.packages if not {x.strip() for x in re.search(r"\{([^{}]*)\}\s*$", p)[1].split(",")} <= loaded]
        out += [f"\\usetikzlibrary{{{','.join(self.libraries)}}}"] if self.libraries else []
        out += [f"\\usepgfplotslibrary{{{','.join(self.plots)}}}"] if self.plots else []
        for name, (model, values) in self.colors.items():
            out.append(f"\\definecolor{{{name}}}{{{model}}}{{{values}}}" if model else f"\\colorlet{{{name}}}{{{values}}}")
        lines = [x for x in self.lines if not (m := _MACRO.match(x)) or not re.search(rf"\\(?:re|provide)?(?:new)?command\*?\s*\{{?\s*\\{m[1]}(?![A-Za-z])", there)]
        return "\n".join(x for x in [*out, *lines] if x not in there)


def _statement(tex: str, at: int) -> int:
    r"""Where \newcommand{\x}[2][a]{…} or \def\x#1{…} that begins at `at` ends."""
    m = re.compile(r"\\\w+\*?\s*").match(tex, at)
    if tex.startswith(("\\def", "\\edef", "\\gdef"), at):
        brace = tex.find("{", m.end())
        return _end(tex, brace) if brace > 0 else -1
    end = m.end()
    if tex[end : end + 1] == "\\":
        end = re.compile(r"\\\w+").match(tex, end).end()
    return _arguments(tex, end)


_MACRO = re.compile(r"\\(?:(?:re|provide)?newcommand|providecommand|DeclareMathOperator|DeclareRobustCommand|newlength|setlength|pgfmathsetmacro|pgfmathsetlengthmacro|pgfmathdeclarefunction|e?def|gdef)\*?\s*\{?\s*\\?(\w+)")
_SET = re.compile(r"\\(?:tikzset|pgfplotsset|pgfkeys|pgfplotscreateplotcyclelist|pgfplotstableread|pgfdeclarelayer|pgfsetlayers|psset|ctikzset|forestset)\s*(?=[\[{])|\\tikzstyle\b")


def needs_of(preamble: str, code: str) -> Needs:
    """What of the preamble these drawings use."""
    need = Needs()
    text = re.sub(r"(?<!\\)%[^\n]*", "", preamble)
    for m in re.finditer(r"\\(?:usepackage|RequirePackage)\s*(\[[^\]]{0,5000}\])?\s*\{([^}]{0,2000})\}", text):
        names = [p.strip() for p in m[2].split(",") if _PACKAGES.fullmatch(p.strip()) or _FONTS.fullmatch(p.strip())]
        if names:
            need.packages.append(f"\\usepackage{m[1] or ''}{{{','.join(names)}}}")
    loaded = "".join(need.packages)
    if "pgfplots" not in loaded and "{axis}" in code:
        need.packages.append("\\usepackage{pgfplots}")
    if "tikzcd" in code and "tikz-cd" not in loaded:
        need.packages.append("\\usepackage{tikz-cd}")
    if "\\tikz" in code + "".join(re.findall(r"\\begin\{tikz\w+\}", code)) or "{tikzpicture}" in code:
        if not re.search(r"\{(?:[^}]{0,5000},)?(?:tikz|pgfplots|circuitikz|forest|tikz-cd)\b", "".join(need.packages)):
            need.packages.append("\\usepackage{tikz}")
    for m in re.finditer(r"\\setmainfont\s*(?:\[[^\]]*\])?\s*\{[^}]*\}(?:\s*\[[^\]]*\])?|\\setsansfont\s*(?:\[[^\]]*\])?\s*\{[^}]*\}(?:\s*\[[^\]]*\])?", text):
        need.lines.append(m[0])
    for name, into in (("usetikzlibrary", need.libraries), ("usepgfplotslibrary", need.plots)):
        for m in re.finditer(rf"\\{name}\s*\{{([^}}]*)\}}", text):
            into += [x for x in (y.strip() for y in m[1].split(",")) if x and x not in into]
    found: list[tuple[int, int, str]] = []
    for m in _SET.finditer(text):
        end = _arguments(text, m.end())
        if m[0].startswith("\\tikzstyle"):
            end = _end(text, text.find("[", m.end()), "[]")
        if end > 0 and not re.search(r"\\only|<#\d>", text[m.start() : end]):  # what fades in and out on slides
            found.append((m.start(), end, ""))
    for m in _MACRO.finditer(text):
        if (end := _statement(text, m.start())) > 0 and not any(a <= m.start() < b for a, b, _ in found):
            found.append((m.start(), end, m[1]))
    used, taken = code + "".join(text[a:b] for a, b, name in found if not name), set()
    while more := [x for x in found if x[2] and x not in taken and re.search(rf"\\{x[2]}(?![A-Za-z])", used)]:
        taken.update(more)
        used += "".join(text[a:b] for a, b, _ in more)
    need.lines += [text[a:b].strip() for a, b, name in sorted(found) if not name or (a, b, name) in taken]
    colors: dict[str, tuple[str, str]] = {}
    for m in re.finditer(r"\\(?:definecolor|providecolor)\s*\{([^}]*)\}\s*\{([^}]*)\}\s*\{([^}]*)\}|\\colorlet\s*\{([^}]*)\}\s*\{([^}]*)\}", text):
        colors[m[1] or m[4]] = (m[2], m[3]) if m[1] else ("", m[5])
    wanted: set[str] = set()
    while more := {c for c in colors if c not in wanted and re.search(rf"(?<![\w\\]){re.escape(c)}(?!\w)", used)}:
        wanted |= more
        used += " ".join(" " + colors[c][1] for c in more if not colors[c][0])
    need.colors = {c: v for c, v in colors.items() if c in wanted}
    return need


# ── colours ──


def _rgb(color: str, known: dict[str, tuple[str, str]], depth: int = 0) -> tuple[float, ...] | None:
    """red, accent!20, or accent!50!black as three numbers."""
    if depth > 8:
        return None
    first, *rest = color.strip().split("!")
    if first in known:
        model, values = known[first]
        if not model:
            now = _rgb(values, known, depth + 1)
        else:
            try:
                v = [float(x) for x in values.split(",")] if model != "HTML" else [int(values[i : i + 2], 16) for i in (0, 2, 4)]
                now = {
                    "HTML": lambda: tuple(x / 255 for x in v), "RGB": lambda: tuple(x / 255 for x in v), "rgb": lambda: tuple(v), "gray": lambda: (v[0],) * 3,
                    "cmyk": lambda: tuple(1 - min(1, x + v[3]) for x in v[:3]), "cmy": lambda: tuple(1 - x for x in v),
                }[model]()  # fmt: skip
            except (KeyError, ValueError, IndexError):
                return None
    else:
        now = _COLORS.get(first)
    while now and rest:
        part, *rest = rest
        other = _rgb(rest.pop(0), known, depth + 1) if rest else (1.0, 1.0, 1.0)
        try:
            share = float(part) / 100
        except ValueError:
            return None
        now = tuple(share * a + (1 - share) * b for a, b in zip(now, other)) if other else None  # noqa: B905
    return now


def _hex(rgb) -> str:
    return "".join(f"{min(255, max(0, round(255 * x))):02X}" for x in rgb)


# ── ConTeXt and Plain TeX ──

_ENVIRONMENTS = "tikzpicture|scope|axis|semilogxaxis|semilogyaxis|loglogaxis|polaraxis|ternaryaxis|groupplot|pgfonlayer|tikzcd|circuitikz"


def _math(code: str, change) -> str:
    """The formulas in a drawing in the other's words; ($(A)!0.5!(B)$) is none."""
    return re.sub(r"(\(\s*\$[^$]*\$)|(?<!\\)\$((?:[^$\\]|\\.)+)\$", lambda m: m[1] or f"${change(m[2])}$", code)


def spoken(code: str, language: str, change=None, more: str = "") -> str:
    """A drawing's code as ConTeXt or Plain TeX has it. `more` is what its styles say."""
    light = language == "context" and re.search(r"\\(?:textbf|bfseries|bf)(?![A-Za-z])", code + more)  # else formulas in bold words are bold there
    if change:
        code = _math(code, lambda tex: ("\\mr " if light else "") + change(tex))
    start, stop = ("\\\\start", "\\\\stop") if language == "context" else ("\\\\", "\\\\end")
    code = re.sub(rf"\\begin\s*\{{({_ENVIRONMENTS})\}}", rf"{start}\1", code)
    return re.sub(rf"\\end\s*\{{({_ENVIRONMENTS})\}}", rf"{stop}\1", code)


def head(need: Needs, code: str, language: str) -> str:
    """What `code`, in ConTeXt or Plain TeX, wants to have before the document."""
    everything = code + "\n".join(need.lines)
    plots = "axis" in code or "pgfplots" in "".join(need.packages) and "\\addplot" in everything
    square = language == "context"
    out = ["\\usemodule[tikz]", *(["\\usemodule[pgfplots]"] if plots else [])] if square else ["\\input pgfplots" if plots else "\\input tikz"]
    a, b = "[]" if square else "{}"
    libraries = [x for x in need.libraries if x != "babel"] + (["cd"] if "tikzcd" in code and "cd" not in need.libraries else [])
    out += [f"\\usetikzlibrary{a}{','.join(libraries)}{b}"] if libraries else []
    out += [f"\\usepgfplotslibrary{a}{','.join(need.plots)}{b}"] if need.plots and plots else []
    colors = {**{c: ("", c) for c in _COLORS if square and c not in _PRIMARY and re.search(rf"(?<![\w\\]){c}(?!\w)", everything)}, **need.colors}
    for name, (_, values) in colors.items():
        if rgb := _rgb(name, need.colors):
            out.append(f"\\definecolor[{name}][h={_hex(rgb)}]" if square else f"\\definecolor{{{name}}}{{rgb}}{{{','.join(f'{x:.5g}' for x in rgb)}}}")
        else:
            out.append(f"\\definecolor{a}{name}{b}{a}{values}{b}")
    words = {k: v for k, v in _WORDS[language].items() if re.search(rf"\\{k}(?![A-Za-z])", everything)}
    out += [v for k, v in _HELPERS.items() if any(f"\\{k}" in w for w in words.values())]
    out += [f"\\def\\{k}{v}" for k, v in words.items()]
    for line in need.lines:
        if line.startswith(("\\set", "\\usepackage")) or not plots and line.startswith("\\pgfplots"):
            continue
        if m := re.match(r"\\(?:re|provide)?(?:new)?command\*?\s*\{?\s*\\(\w+)\s*\}?\s*(?:\[(\d)\])?\s*(?=\{)", line):
            line = f"\\def\\{m[1]}{''.join(f'#{n + 1}' for n in range(int(m[2] or 0)))}{line[m.end() :]}"
        out.append(line)
    return "\n".join(out)


def _from_other(code: str, language: str) -> str:
    from .readers import context_math, plain_math  # it reads this module in turn, by way of others

    if language == "context":
        code = _math(code.replace("$\\mr ", "$"), context_math)
        return re.sub(rf"\\(start|stop)({_ENVIRONMENTS})(?![A-Za-z])", lambda m: f"\\{'begin' if m[1] == 'start' else 'end'}{{{m[2]}}}", code)
    code = _math(code, plain_math)
    return re.sub(rf"\\(end)?({_ENVIRONMENTS})(?![A-Za-z])", lambda m: f"\\{'end' if m[1] else 'begin'}{{{m[2]}}}", code)


WIDE = 455  # pt: a line of a page with the margins that translations have


# ── a drawing by itself ──

_MARK, _MARK_END = "% ── the drawing ──", "% ── end of the drawing ──"


def _squeezed(text: str) -> str:
    """What makes one drawing another: neither its name nor how the code is spaced."""
    return re.sub(r"\s+", "", re.sub(r"^%[^\n]*\n%[^\n]*\n", "", text))


def _alone(need: Needs, code: str, size: str) -> str:
    """A LaTeX document that is nothing but the drawing. Its page is as large as that."""
    head_ = need.latex()
    if "\\definecolor" in head_ + code and "xcolor" not in head_ and "tikz" not in head_:
        head_ = "\\usepackage{xcolor}\n" + head_
    return f"""% The code of the picture PICTURE.pdf, for the formats that cannot draw it themselves.
% A translation back to TeX takes it from here. To renew the picture after a change, compile this file with LaTeX.
\\documentclass[{size}]{{article}}
{head_}
\\newsavebox\\drawing
\\begin{{document}}
\\setlength\\textwidth{{16cm}}\\setlength\\linewidth{{\\textwidth}}\\setlength\\columnwidth{{\\textwidth}}
\\begin{{lrbox}}\\drawing
{_MARK}
{code}
{_MARK_END}
\\end{{lrbox}}
\\ifdefined\\pagewidth\\else\\let\\pagewidth\\pdfpagewidth\\let\\pageheight\\pdfpageheight\\fi
\\hoffset=\\dimexpr1bp-1in\\relax \\voffset=\\hoffset
\\pagewidth=\\dimexpr\\wd\\drawing+2bp\\relax \\pageheight=\\dimexpr\\ht\\drawing+\\dp\\drawing+2bp\\relax
\\shipout\\box\\drawing
\\end{{document}}
"""


def _run(args: list[str], folder: Path) -> tuple[bool, str]:
    kwargs = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    try:
        done = subprocess.run(args, cwd=folder, env=tool_env(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=_TIMEOUT, **kwargs)
    except (OSError, subprocess.TimeoutExpired):
        return False, ""
    said = done.stdout.decode("utf-8", "replace")
    return done.returncode == 0 and not re.search(r"^! ", said, re.M), said


def _engine(tex: str) -> str | None:
    order = ("lualatex", "xelatex") if re.search(r"fontspec|unicode-math|\\setmainfont", tex) else ("pdflatex", "lualatex", "xelatex")
    return next((exe for e in order if (exe := program(e))), None)


def _compile(tex: str, target: Path) -> bool:
    """The document's only page as a PDF."""
    exe = _engine(tex)
    if not exe:
        return False
    with tempfile.TemporaryDirectory(prefix="opentex-") as d:
        work = Path(d).resolve()
        (work / "drawing.tex").write_text(tex, encoding="utf-8", newline="")
        good, said = _run([exe, "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", "drawing.tex"], work)
        if good and "Rerun to get" in said:
            good, _ = _run([exe, "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", "drawing.tex"], work)
        made = work / "drawing.pdf"
        if not good or not made.is_file():
            return False
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(made, target)
    return True


def _breadth(pdf: bytes) -> float:
    """How wide the first page is, in points. Most engines write that into a compressed part of the file."""
    box = re.compile(rb"/MediaBox\s*\[\s*([\d.-]+)\s+[\d.-]+\s+([\d.-]+)")
    m = box.search(pdf)
    for part in re.finditer(rb"/ObjStm\b.*?stream\r?\n", pdf, re.S):
        if m:
            break
        try:
            m = box.search(zlib.decompressobj().decompress(pdf[part.end() :]))
        except zlib.error:
            continue
    return float(m[2]) - float(m[1]) if m else 0.0


def _typst_reads_pdf() -> bool:
    exe = program("typst")
    said = _run([exe, "--version"], Path.cwd())[1] if exe else ""
    m = re.search(r"(?<!\d)(\d+)\.(\d+)", said)
    return not m or (int(m[1]), int(m[2])) >= (0, 14)


# ── the drawings of one document ──


class Drawings:
    """The drawings of a document that is being translated."""

    def __init__(self, folder: Path, stem: str = "drawing") -> None:
        self.folder, self.stem = folder, stem
        self.codes: list[str] = []  # in LaTeX's words
        self.needs = Needs()
        self.each: list[Needs] = []
        self.size = "10pt"
        self.files: dict[int, str] = {}  # those that have a picture already

    def _keep(self, code: str, need: Needs, file: str = "") -> str:
        if code in self.codes:
            return f"{NAME}{self.codes.index(code) + 1}"
        self.codes.append(code)
        self.each.append(need)
        self.needs.add(need)
        if file:
            self.files[len(self.codes)] = file
        return f"{NAME}{len(self.codes)}"

    def number(self, name: str) -> int:
        m = re.fullmatch(re.escape(NAME) + r"(\d+)", name)
        return int(m[1]) if m and int(m[1]) <= len(self.codes) else 0

    def from_picture(self, name: str) -> str:
        """The drawing whose picture this is, or the name as it was."""
        path = self.folder / name
        beside = path.with_suffix(".tikz")
        try:
            if NAME in name or not beside.is_file():
                return name
            text = beside.read_text(encoding="utf-8")
        except (OSError, ValueError):
            return name
        if _MARK not in text or _MARK_END not in text:
            return name
        code = text.split(_MARK, 1)[1].rsplit(_MARK_END, 1)[0].strip("\n")
        preamble = _BEGIN_DOCUMENT.split(text)[0]
        if m := re.search(r"\\documentclass\[(\d+pt)\]", preamble):
            self.size = m[1]
        return self._keep(code, needs_of(preamble, code), name)

    # ── out of a document ──

    def take(self, tex: str, before: str = "") -> str:
        """LaTeX without its drawings, each of them a picture instead. `before` is a preamble that is in another file."""
        begin = _BEGIN_DOCUMENT.search(tex)
        preamble = before or (tex[: begin.start()] if begin else "")
        if m := re.search(r"\\documentclass\s*\[[^\]]*?\b(1[0-2]pt)\b", tex):
            self.size = m[1]
        out, at = "", 0
        for start, end in find(tex):
            code = tex[start:end]
            if re.search(r"(?<!#)#[1-9]", re.sub(r"\\(?:newcommand|def|tikzset)\b.*|/\.(?:style|code)[^{]*\{.*", "", code)):
                continue  # a macro's, which gets the rest of it where it is used
            whole = _displayed(tex, start, end) if "{tikzcd}" in code else (start, end)
            code = re.sub(r"onslide\s*=\s*<[^<>]*>\s*\{([^{}]*)\}", r"\1", code)
            code = re.sub(r"(?<=[A-Za-z\]])<\d*-?\d*>(?=\s*[\[({\\])", "", code) if "beamer" in tex[:3000] else code
            made = f"\\includegraphics{{{self._keep(code, needs_of(preamble, code))}}}"
            out += tex[at : whole[0]] + (made if whole == (start, end) else f"\n\n\\begin{{center}}{made}\\end{{center}}\n\n")
            at = whole[1]
        tex = out + tex[at:]
        return re.sub(r"\\includegraphics\s*(\[[^\]]*\])?\s*\{([^{}]+)\}", self._picture, tex)

    def _picture(self, m: re.Match) -> str:
        name = self.from_picture(m[2].strip())
        return m[0] if name == m[2].strip() else f"\\includegraphics{{{name}}}"

    def take_other(self, text: str, language: str) -> str:
        """ConTeXt or Plain TeX without its drawings, and without what only they need."""
        kinds = "tikzpicture|tikzcd|circuitikz"
        start, stop = (rf"\\start({kinds})", "\\\\stop") if language == "context" else (rf"\\({kinds})", "\\\\end")
        if not re.search(rf"{start}(?![A-Za-z])|\\tikz(?![A-Za-z])", text):
            return text
        begin = re.search(r"\\starttext(?![A-Za-z])", text) if language == "context" else re.search(rf"^(?!\s*\\def)[^\n%]*(?:{start}|\\tikz)(?![A-Za-z])", text, re.M)
        before = text[: begin.start()] if begin else text
        latex = before
        if language == "context":
            latex = re.sub(r"\\use(tikz|pgfplots)library\s*\[([^\]]*)\]", r"\\use\1library{\2}", latex)
            latex = re.sub(r"\\definecolor\s*\[([^\]]*)\]\s*\[h=(\w{6})\]", r"\\definecolor{\1}{HTML}{\2}", latex)
            latex = re.sub(r"\\definecolor\s*\[([^\]]*)\]\s*\[r=([\d.]+),\s*g=([\d.]+),\s*b=([\d.]+)\]", r"\\definecolor{\1}{rgb}{\2,\3,\4}", latex)
            latex = re.sub(r"\\definecolor\s*\[([^\]]*)\]\s*\[s=([\d.]+)\]", r"\\definecolor{\1}{gray}{\2}", latex)

        def hexed(m: re.Match) -> str:
            v = [255 * float(x) for x in m[2].split(",")]
            exact = len(v) == 3 and all(abs(x - round(x)) < 0.01 for x in v)
            return f"\\definecolor{{{m[1]}}}{{HTML}}{{{_hex([x / 255 for x in v])}}}" if exact else m[0]

        latex = re.sub(r"\\definecolor\{([^}]*)\}\{rgb\}\{([\d.,\s]+)\}", hexed, latex)
        for word in (*_WORDS[language], *_HELPERS):  # ours
            rest = _WORDS[language].get(word)
            ours = f"\\def\\{word}{rest}" if rest else _HELPERS[word]
            latex = latex.replace(ours + "\n", "")
            text = text.replace(ours + "\n", "", 1)

        def macro(m: re.Match) -> str:
            count = len(m[2]) // 2
            return f"\\newcommand{{\\{m[1]}}}{f'[{count}]' if count else ''}{{"

        latex = re.sub(r"\\def\s*\\(\w+)((?:#\d)*)\{", macro, latex)
        plots = "pgfplots" in before
        latex = ("\\usepackage{pgfplots}\n" if plots else "") + latex
        rx = re.compile(rf"{start}(?![A-Za-z]).*?{stop}\1(?![A-Za-z])|\\tikz(?![A-Za-z])", re.S)
        out, at = "", 0
        while m := rx.search(text, at):
            end = m.end() if m[1] else _inline_end(text, m.end())
            if end < 0:
                out, at = out + text[at : m.end()], m.end()
                continue
            code = _from_other(text[m.start() : end], language)
            need = needs_of(latex, code)
            need.libraries = [x for x in need.libraries if x != "cd"]  # LaTeX has a package for it
            need.colors = {c: v for c, v in need.colors.items() if c not in _COLORS or _hex(_rgb(c, need.colors) or (2, 2, 2)) != _hex(_COLORS[c])}
            name = self._keep(code, need)
            out += text[at : m.start()] + (f"\\externalfigure[{name}]" if language == "context" else f"\\picture{{}}{{{name}}}")
            at = end
        text = out + text[at:]
        # The reader of the rest has no use for these.
        a, b = ("\\[", "\\]") if language == "context" else ("\\{", "\\}")
        text = re.sub(rf"^[ \t]*\\use(?:tikz|pgfplots)library\s*{a}[^\]}}]*{b}[ \t]*\n?|^[ \t]*\\usemodule\s*\[(?:tikz|pgfplots)\][ \t]*\n?|^[ \t]*\\input (?:tikz|pgfplots)\b[ \t]*\n?", "", text, flags=re.M)
        while m := re.search(r"^[ \t]*\\(?:tikzset|pgfplotsset)\s*(?=\{)", text, re.M):
            end = _end(text, m.end())
            if end < 0:
                break
            text = text[: m.start()] + text[end:].lstrip("\n")
        for c in self.needs.colors:  # colours and macros that nothing else uses
            line = rf"^[ \t]*\\definecolor\s*{a}{re.escape(c)}{b}\s*{a}[^\]}}\n]*{b}(?:\{{[^}}\n]*\}})?[ \t]*\n?"
            if not re.search(rf"\\(?:text)?color\s*[\[{{]{re.escape(c)}\b", text):
                text = re.sub(line, "", text, flags=re.M)
        for m in reversed(list(_MACRO.finditer(text))):
            end = _statement(text, m.start())
            if end > 0 and m[0].startswith("\\def") and any(re.search(rf"\\{m[1]}(?![A-Za-z])", c) for c in self.codes):
                if not re.search(rf"\\{m[1]}(?![A-Za-z])", text[: m.start()] + text[end:]):
                    text = text[: m.start()] + text[end:].lstrip("\n")
        return text

    def unburdened(self, tex: str) -> str:
        """Without the macros in the preamble that were for the drawings only."""
        while begin := _BEGIN_DOCUMENT.search(tex):
            for m in _MACRO.finditer(tex, 0, begin.start()):
                end = _statement(tex, m.start())
                if end > 0 and "newcommand" in m[0] and not re.search(rf"\\{m[1]}(?![A-Za-z])", tex[: m.start()] + tex[end:]):
                    if any(re.search(rf"\\{m[1]}(?![A-Za-z])", c) for c in self.codes) or NAME in tex[m.start() : end] or "\\tikz" in tex[m.start() : end]:
                        tex = tex[: m.start()] + tex[end:]
                        break
            else:
                break
        return tex

    # ── into a document ──

    def is_wide(self, file: str) -> bool:
        """Whether the picture is wider than a line."""
        try:
            return _breadth((self.folder / file).with_suffix(".pdf").read_bytes()) > WIDE
        except OSError:
            return False

    def into_latex(self, tex: str) -> str:
        used = []

        def put(m: re.Match) -> str:
            n = self.number(m[1])
            used.append(n)
            return self.codes[n - 1] if n else ""

        tex = re.sub(rf"\\includegraphics\s*(?:\[[^\]]*\])?\s*\{{({re.escape(NAME)}\d+)\}}", put, tex)
        if not (begin := _BEGIN_DOCUMENT.search(tex)) or not used:
            return tex
        need = Needs()
        for n in sorted(set(used) - {0}):
            need.add(self.each[n - 1])
        need.packages = [p for p in need.packages if not all(_FONTS.fullmatch(x) for x in re.search(r"\{([^{}]*)\}$", p)[1].split(","))]
        need.lines = [x for x in need.lines if not x.startswith(("\\setmainfont", "\\setsansfont"))]
        lines = need.latex(tex[: begin.start()])
        return f"{tex[: begin.start()]}{lines}\n{tex[begin.start() :]}" if lines else tex

    def pictures(self, numbers: list[int], language: str) -> dict[int, str]:
        """Compile these drawings, each by itself. Returns the files that came of it, seen from the document."""
        svg = language == "typst" and not _typst_reads_pdf()
        place = self.folder / FOLDER
        there = {_squeezed(p.read_text(encoding="utf-8", errors="replace")): p.stem for p in sorted(place.glob("*.tikz"))}
        names, k = {}, 0
        for n in numbers:  # another drawing may have the name already: leave it alone
            k = max(k + 1, n)
            while any((place / f"{self.stem}-{k}{s}").exists() for s in (".tikz", ".pdf", ".svg")):
                k += 1
            names[n] = f"{self.stem}-{k}"

        def make(n: int) -> tuple[int, str]:
            if (known := self.files.get(n)) and (self.folder / known).is_file() and not (svg and not known.endswith(".svg")):
                return n, known
            text = _alone(self.each[n - 1], self.codes[n - 1], self.size)
            same = there.get(_squeezed(text))  # from an earlier translation
            name = same or names[n]
            target = self.folder / FOLDER / f"{name}.pdf"
            beside = target.with_suffix(".tikz")
            text = text.replace("PICTURE", name, 1)
            if not (same and target.is_file()):
                if not _compile(text, target):
                    return n, ""
                beside.write_text(text, encoding="utf-8", newline="")
            if svg:
                from .exports import _svg_pages  # it reads this module in turn

                try:
                    target.with_suffix(".svg").write_text(_svg_pages(target)[0], encoding="utf-8", newline="")
                except Exception:  # noqa: BLE001 - whatever is missing for that, the drawing is
                    return n, ""
                return n, f"{FOLDER}/{name}.svg"
            return n, f"{FOLDER}/{name}.pdf"

        with ThreadPoolExecutor(4) as pool:
            return dict(pool.map(make, numbers))

    def runs(self, numbers: list[int], language: str, change=None, definitions=None) -> set[int]:
        """Which of these ConTeXt or Plain TeX can draw itself, on its own pages."""
        exe = program("context" if language == "context" else "pdftex") or (program("luatex") if language == "plain" else None)
        likely = {n for n in numbers if not re.search(r"\\begin\s*\{(?!(?:" + _ENVIRONMENTS + r")\})|\\(?:resizebox|scalebox|adjustbox)", self.codes[n - 1])}
        likely -= {n for n in likely if language == "context" and "{tikzcd}" in self.codes[n - 1]}
        if not exe:
            return likely

        def good(some: list[int]) -> bool:
            codes = [spoken(self.codes[n - 1], language, change, "".join(self.each[n - 1].lines)) for n in some]
            need = Needs()
            for n in some:
                need.add(self.each[n - 1])
            # As it stands in the document, and once more to see how wide it is.
            measured = [f"\\setbox0\\hbox\\bgroup\n{c}\\egroup\\message{{[drawing {n} is \\the\\wd0]}}" for n, c in zip(some, codes)]  # noqa: B905
            top, body = head(need, "\n".join(codes), language), "\n\n".join([*codes, *measured])
            macros = "\n".join(definitions(body)) if definitions else ""
            tex = f"{top}\n\\starttext\n{body}\n\\stoptext\n" if language == "context" else f"{macros}\n{top}\n{body}\n\\bye\n"
            with tempfile.TemporaryDirectory(prefix="opentex-") as d:
                work = Path(d).resolve()
                (work / "drawing.tex").write_text(tex, encoding="utf-8", newline="")
                args = ["--batchmode", "--once"] if language == "context" else ["-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape"]
                done, said = _run([exe, *args, "drawing.tex"], work)
                log = work / "drawing.log"  # ConTeXt says nothing elsewhere
                said += log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
                for m in re.finditer(r"\[drawing\s+(\d+)\s+is\s+([\d.]+)pt\]", said):
                    if float(m[2]) > WIDE:
                        wide.add(int(m[1]))
                return done and "tex error" not in said

        some, wide = sorted(likely), set()
        if not some or good(some):
            return set(some) - wide
        if len(some) == 1:
            return set()
        with ThreadPoolExecutor(4) as pool:
            return {n for n, ok in zip(some, pool.map(lambda n: good([n]), some)) if ok} - wide  # noqa: B905
