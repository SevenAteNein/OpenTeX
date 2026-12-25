"""A document passed from hand to hand, each time into another format, still says what it said.

Nobody translates a text forty times, but many people may each do it once. The long chain below goes through every ordered pair
of formats exactly once; after each step the content is taken stock of and compared with the original's."""

from __future__ import annotations

import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from opentex.core import drawings, readers, tree
from opentex.core import translate as tr
from opentex.core.compiler import Compiler, which
from opentex.core.dialects import changed_class, fits
from opentex.core.project import FORMATS, LATEX, Project

HAS = {t: bool(which(t)) for t in ("pandoc", "typst", "texmacs", "latexmk", "pdflatex", "pdftex", "context")}
pandoc = pytest.mark.skipif(not HAS["pandoc"], reason="Pandoc is not installed")

RICH = r"""\documentclass[a4paper,11pt]{article}
\usepackage[margin=2.5cm]{geometry}
\usepackage{amsmath,amssymb,graphicx}
\usepackage[T1]{fontenc}
\usepackage[normalem]{ulem}
\usepackage{enumitem}
\usepackage{hyperref}
\title{Übergänge \& Umwege}
\author{Ada Lovelace \and Émile Größe}
\date{24 December 2026}
\begin{document}
\maketitle
\begin{abstract}
A short abstract with $\alpha$ in it.
\end{abstract}

\section{First steps}\label{sec:first}
Plain words, \emph{emphatic words}, \textbf{strong words}, \texttt{typed\_words} and \emph{both \textbf{at once}}.
Special signs: 100\,\%, A \& B, \$5, \#7, under\_score, \{braces\}, [brackets], a~tie, tilde \textasciitilde{} and hat
\textasciicircum{} and back\textbackslash slash, 1 < 2 > 0, a|b, 3 * 4, @home, 5/6, x = y, 7\,\texteuro{} \S\,3 «quoted» \copyright{} 2026, 90°, a × b, ± 1, † and •.
Accents: naïve café, Straße, Łódź, Dvořák, Åse, Ærø, œuvre, señor, ``double quotes'', `single quotes', it's, en--dash, em---dash, dots\ldots

A paragraph of its own, \underline{underlined}, \sout{struck}, H\textsubscript{2}O and 10\textsuperscript{th}.

\subsection{Lists}\label{sec:lists}
\begin{itemize}
  \item apples
  \item pears
    \begin{itemize}
      \item conference
      \item williams
    \end{itemize}
\end{itemize}
Between the lists.
\begin{enumerate}
  \item wake
  \item work with $n+1$
  \item rest
\end{enumerate}
Counted otherwise:
\begin{enumerate}[label=(\alph*), start=3]
  \item third
    \begin{enumerate}[label=\roman*.]
      \item inner
      \item innermost
    \end{enumerate}
  \item fourth
\end{enumerate}
\begin{description}
  \item[Term] its meaning
  \item[Other] another meaning
\end{description}

\subsubsection{Deeper}
Words below.

\section{Formulas}
Inline $a^2+b^2=c^2$ and $\frac{x_1}{\sqrt{y}}$ and $x < y > z$ and $\sqrt[3]{x+1}$, displayed
\begin{equation}\label{eq:gauss}
  \int_{-\infty}^{\infty} e^{-x^2}\,dx = \sqrt{\pi}
\end{equation}
as in~\eqref{eq:gauss} and Section~\ref{sec:first}. Aligned:
\begin{align}
  f(x) &= \sum_{n=0}^{\infty} \frac{x^n}{n!} \\
  g(x) &= \begin{pmatrix} 1 & 2 \\ 3 & 4 \end{pmatrix} x
\end{align}
And without a number:
\[ \lim_{h\to 0} \frac{f(x+h)-f(x)}{h} = f'(x), \quad \mathbb{R} \ni \hat{\beta} \le \mathcal{L} \cdot \mathbf{v}, \quad \operatorname{rank} A \cap B \otimes \langle C \rangle \]
Cases:
\[ |x| = \begin{cases} x & \text{if } x \ge 0 \\ -x & \text{otherwise} \end{cases} \]

\section{Tables and more}\label{sec:tables}
\begin{table}[h]
  \centering
  \begin{tabular}{lcr}
    \hline
    Item & Group & Value \\
    \hline
    First & A & 12.5 \\
    Second & B\&C & $7^2$ \\
    \hline
  \end{tabular}
  \caption{A small table}\label{tab:small}
\end{table}
Table~\ref{tab:small} has a footnote.\footnote{The note, with \emph{stress}.} A \href{https://example.org/a_b?c=d&e=1}{link here} and \url{https://example.org/plain}.

\begin{figure}[h]
  \centering
  \includegraphics[width=0.5\linewidth]{picture.png}
  \caption{A picture}\label{fig:pic}
\end{figure}
Figure~\ref{fig:pic} is above.

\begin{quote}
Quoted words stand apart.
\end{quote}
\begin{verbatim}
def f(x):  # 100% {literal} \n
    return x_1 & $y$
\end{verbatim}
The last words.
\end{document}
"""


# ── what a document says ──

_SAME = (
    (r"\\(?:left|right|limits|displaystyle|mathrm|operatorname\*?|text|mathopen|mathclose|big[lr]?|Big[lr]?|bigg[lr]?)(?![A-Za-z])", ""),
    (r"\\rightarrow(?![A-Za-z])", r"\\to"),
    (r"\\leq(?![A-Za-z])", r"\\le"),
    (r"\\geq(?![A-Za-z])", r"\\ge"),
    (r"\\(?:quad|qquad|,|;|:|!| )", ""),
    (r"\\boldsymbol|\\bm", r"\\mathbf"),
    (r"\\lvert|\\rvert|\\vert|\\mid(?![A-Za-z])", "|"),
    (r"\\widehat", r"\\hat"),
    (r"\^\{?\\prime\}?", "'"),
    (r"[{}\s~]", ""),
)


def _formula(tex: str) -> str:
    """A formula without what makes no difference to it."""
    tex = tex.replace("\\\\", "¶")  # the end of a row
    for pattern, by in _SAME:
        tex = re.sub(pattern, by, tex)
    return re.sub(r"¶+(?=\\end)", "", tex)


def stock(doc: dict) -> dict[str, list]:
    """All that a document says, by kind."""
    out: dict[str, list] = {k: [] for k in ("words", "heads", "emph", "strong", "code", "formulas", "numbered", "references", "links", "notes", "items", "tables",
                                            "captions", "pictures", "blocks", "marks", "quotes", "centred")}  # fmt: skip
    known = tree.kinds(doc)

    def words(x) -> str:
        """The words alone: formulas are counted apart."""
        if isinstance(x, list):
            return "".join(words(i) for i in x)
        if not isinstance(x, dict):
            return ""
        kind, c = x.get("t"), x.get("c")
        if kind == "Quoted":
            return ("“%s”" if c[0]["t"] == "DoubleQuote" else "‘%s’") % words(c[1])
        if kind == "Math" and c[0]["t"] == "DisplayMath":
            return " · "  # whether it stands within the paragraph or after it makes no difference
        if kind in ("Math", "Note") or tree.reference_of(x):
            return "·"
        if kind in ("Str", "Space", "SoftBreak", "LineBreak"):
            return c if kind == "Str" else " "
        if kind in ("Code", "CodeBlock"):
            return c[1] + (" " if kind == "CodeBlock" else "")
        if kind == "Link" or kind == "Image":
            return words(c[1]) if kind == "Link" or words(c[1]) != "image" else ""  # so Pandoc calls one that nothing is said about
        if kind in ("Para", "Plain", "Header"):
            return words(c if kind != "Header" else c[2]) + " "
        return words(c)

    def neat(t: str) -> str:
        t = re.sub(r"[\u00a0\u2006\u2009\u202f]", " ", t).replace("\u2019", "'").replace("\u200b", "").replace("...", "…")
        return re.sub(r"\s+", " ", t).strip()

    def look(row: list) -> list:
        for x in row:
            kind, c = x["t"], x.get("c")
            if kind == "Header":
                out["heads"].append((c[0], neat(words(c[2])), c[1][0] if re.match(r"\w+:", c[1][0]) else ""))
            elif kind == "Emph":
                out["emph"].append(neat(words(c)))
            elif kind == "Strong":
                out["strong"].append(neat(words(c)))
            elif kind in ("Underline", "Strikeout", "Superscript", "Subscript"):
                out["marks"].append((kind, neat(words(c))))
            elif kind == "Code":
                out["code"].append(neat(c[1]))
            elif kind == "Math":
                out["formulas"].append((c[0]["t"], _formula(c[1])))
            elif kind == "Span" and "formula" in c[0][1]:
                out["numbered"].append(_formula(c[1][0]["c"][1]))
            elif ref := tree.reference_of(x):
                out["references"].append((*ref, known.get(ref[1], "nothing")))
            elif kind == "Link":
                out["links"].append((c[2][0], neat(words(c[1]))))
            elif kind == "Note":
                out["notes"].append(neat(words(c)))
            elif kind in ("BulletList", "OrderedList"):
                how = (c[0][0], c[0][1]["t"].replace("DefaultStyle", "Decimal")) if kind == "OrderedList" else kind
                out["items"].append((how, [neat(words(i)) for i in (c if kind == "BulletList" else c[1])]))
            elif kind == "DefinitionList":
                out["items"] += [(neat(words(a)), neat(words(b))) for a, b in c]
            elif kind == "Table":
                rows, heads, _ = tree.rows_of(x)
                out["tables"].append(([[neat(words(cell)) for cell in r] for r in rows], heads, [tree.side(k) for k in c[2]], c[0][0]))
                out["captions"].append(neat(words(c[1][1])))
            elif kind == "Figure":
                out["captions"].append((neat(words(c[1][1])), c[0][0]))
            elif kind == "Image":
                out["pictures"].append(c[2][0])
            elif kind == "CodeBlock":
                out["blocks"].append(c[1].strip("\n"))
            elif kind == "Div" and "center" in c[0][1]:
                out["centred"].append(neat(words(c)) or len(c[1]))
            elif kind == "BlockQuote":
                out["quotes"].append(neat(words(c)))
        return row

    tree.walk(doc["blocks"], look)
    for name in ("title", "date", "author", "abstract"):
        said = doc["meta"].get(name) or {}
        out[name] = [neat(words(x)) for x in said["c"]] if said.get("t") == "MetaList" else [neat(words(said.get("c")))]
    out["thanks"] = []
    tree.walk(doc["meta"], lambda row: (out["thanks"].extend(neat(words(x["c"])) for x in row if x.get("t") == "Note"), row)[1])
    out["words"] = neat(words(doc["blocks"])).split(" ")
    for name in ("formulas", "numbered", "marks"):  # a formula on a line of its own may stand within the paragraph or after it
        out[name].sort()
    return out


def read(folder: Path, main: str, fmt: str, work: Path, drawn: drawings.Drawings | None = None) -> dict:
    """The document's tree, by the way that a translation takes. Its drawings go into `drawn`."""
    source = folder / main
    language = "plain" if fmt == "plain" else tr.FAMILY[fmt]
    work.mkdir(exist_ok=True)
    text = tr._texmacs_as_latex(source) if language == "texmacs" else source.read_text(encoding="utf-8")
    if language == "typst":
        return tr._read_typst(text, folder, work, drawn)
    if language in ("plain", "context"):
        text, unknown = readers.read(drawn.take_other(text, language) if drawn else text, language)
        assert not unknown, unknown
    return tr._read_latex(text, folder, folder, work, drawn)[0]


def pass_on(folder: Path, main: str, old: str, new: str, to: Path) -> str:
    """Another person takes the file, and nothing else than the picture and the bibliography, and wants it in their format."""
    to.mkdir()
    name = "main" + Path(main).suffix
    shutil.copyfile(folder / main, to / name)
    for beside in (*folder.glob("*.png"), *folder.glob("*.bib")):
        shutil.copyfile(beside, to / beside.name)
    if (folder / drawings.FOLDER).is_dir():
        shutil.copytree(folder / drawings.FOLDER, to / drawings.FOLDER)
    p = Project(to)
    p.meta.main, p.meta.format = name, old
    if not tr.needs_translation(p, new):
        p.write_text(name, changed_class(p.read_text(name), new))
        assert fits(p.read_text(name), new)
        made = name
    else:
        out = tr.translate(p, new)
        assert out.translated and out.format == new and out.lost == [], out
        made = out.main
    p.meta.main, p.meta.format = made, new
    p.save_meta()
    return made


def every_pair(names: list[str]) -> list[str]:
    """A round trip that takes each way from one to another exactly once."""
    ways = {a: [b for b in names if b != a] for a in names}
    path, stack = [], [names[0]]
    while stack:
        if ways[stack[-1]]:
            stack.append(ways[stack[-1]].pop())
        else:
            path.append(stack.pop())
    path.reverse()
    assert len(set(zip(path, path[1:]))) == len(path) - 1 == len(names) * (len(names) - 1)  # noqa: B905
    return path


def picture(folder: Path) -> None:
    import struct
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\0" + b"\x80\x60\xf0" * 40 for _ in range(20))
    (folder / "picture.png").write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 40, 20, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def _can_compile(fmt: str) -> bool:
    return HAS[{"typst": "typst", "texmacs": "texmacs", "context": "context", "plain": "pdftex"}.get(fmt, "pdflatex")]


def compiled_words(folder: Path) -> str:
    result = Compiler(Project(folder), permits=set()).run()
    assert result.ok, (folder.name, result.message, [(d.line, d.message) for d in result.errors][:4])
    try:
        import pymupdf
    except ImportError:
        return ""
    with pymupdf.open(str(result.pdf)) as pdf:
        return " ".join(page.get_text() for page in pdf)


def differences(first: dict, now: dict) -> dict:
    return {k: ([x for x in first[k] if x not in now[k]], [x for x in now[k] if x not in first[k]], len(first[k]), len(now[k])) for k in first if first[k] != now[k]}


GERMAN = r"""\documentclass[a4paper]{article}
\usepackage[T1]{fontenc}
\usepackage[ngerman]{babel}
\usepackage{amsmath,csquotes,natbib}
\title{Über die Größe}
\author{Jürgen Groß}
\date{3. Mai 2024}
\begin{document}
\maketitle
\begin{abstract}
Kurz gesagt: \enquote{Schöne Grüße} aus Köln.
\end{abstract}
\section{Einführung}\label{sec:ein}
Nach \citet{knuth84} und \citep[S.~3]{lamport94} gilt „fast alles“, siehe Gleichung~\eqref{eq:a} und Abschnitt~\ref{sec:ein}.
\begin{equation}\label{eq:a}
  a^2 + b^2 = c^2
\end{equation}
Straße, Maß und Übermut --- 50\,\% davon.
\bibliographystyle{plainnat}
\bibliography{refs}
\end{document}
"""
BIB = r"""@book{knuth84, author = {Donald E. Knuth}, title = {The {\TeX}book}, publisher = {Addison-Wesley}, year = 1984}
@book{lamport94, author = {Leslie Lamport}, title = {{\LaTeX}: Eine Einf{\"u}hrung}, publisher = {Addison-Wesley}, year = 1994}
"""


@pandoc
def test_in_another_language_and_with_citations(tmp_path, monkeypatch):
    """There and back, and once through all of them. Plain TeX and ConTeXt get the citations and the bibliography written out."""
    monkeypatch.setenv("TEXMACS_HOME_PATH", str(tmp_path / "texmacs-home"))
    (tmp_path / "texmacs-home").mkdir()
    there = [f for f in ("typst", "texmacs", "plain", "context") if f != "texmacs" or HAS["texmacs"]]
    ways = [[f, "latex"] for f in there] + [["revtex", *there, "amslatex"]]

    def walk(way: list[str]) -> None:
        folder = tmp_path / "-".join(way)
        (folder / "0").mkdir(parents=True)
        picture(folder / "0")
        (folder / "0/main.tex").write_text(GERMAN, encoding="utf-8")
        (folder / "0/refs.bib").write_text(BIB, encoding="utf-8")
        at, main, old, written_out = folder / "0", "main.tex", "latex", False
        first = stock(read(at, main, old, folder / "work"))
        for i, new in enumerate(way, 1):
            to = folder / f"{i}-{new}"
            main, at = pass_on(at, main, old, new, to), to
            written_out = written_out or new in ("plain", "context")
            doc = read(at, main, new, folder / "work")
            now, where = stock(doc), (way, i, new)
            assert all(now[k] == first[k] for k in ("title", "author", "date", "formulas", "references")), (where, differences(first, now))
            assert tree.language(doc)[:2] == "de", where
            said = " ".join(now["words"]) + " ".join(now["abstract"])
            assert [w for w in ("„fast", "Straße,", "Übermut", "Schöne", "Köln.") if w not in said] == [], (where, said)
            if written_out:
                assert "Lamport," in said and "1984." in said and "Einführung." in said, (where, said)
            else:
                cited: list = []
                tree.walk(doc["blocks"], lambda row, c=cited: (c.extend(y for x in row if x.get("t") == "Cite" for y in x["c"][0]), row)[1])
                pages = {c["citationId"]: tree.plain_text(c["citationSuffix"]).replace("\u00a0", " ").strip(", ") for c in cited}
                assert pages == {"knuth84": "", "lamport94": "S. 3"}, (where, pages)
            if _can_compile(new):
                pdf = compiled_words(at)
                assert not pdf or ("Knuth" in pdf and "Lamport" in pdf and "1994" in pdf and "??" not in pdf), (where, pdf)
            old = new

    with ThreadPoolExecutor(4) as pool:
        for _ in pool.map(walk, ways):
            pass


@pandoc
def test_through_every_pair_of_formats(tmp_path, monkeypatch):
    names = [f for f in FORMATS if f != "texmacs" or HAS["texmacs"]]
    monkeypatch.setenv("TEXMACS_HOME_PATH", str(tmp_path / "texmacs-home"))
    (tmp_path / "texmacs-home").mkdir()
    folder = tmp_path / "0-latex"
    folder.mkdir()
    (folder / "main.tex").write_text(RICH, encoding="utf-8")
    picture(folder)
    first = stock(read(folder, "main.tex", "latex", tmp_path / "work"))
    # What is compared must be there to begin with, or losing it would go unseen.
    assert [r[1:] for r in first["references"]] == [("eq:gauss", "formula"), ("sec:first", "head"), ("tab:small", "table"), ("fig:pic", "figure")]
    assert len(first["formulas"]) >= 10 and "Straße," in first["words"] and first["author"] == ["Ada Lovelace", "Émile Größe"]
    assert all(first[k] for k in first if k not in ("thanks", "centred")), [k for k in first if not first[k]]
    path, main, stages = every_pair(names), "main.tex", []
    for i, (old, new) in enumerate(zip(path, path[1:]), 1):  # noqa: B905
        to = tmp_path / f"{i}-{new}"
        main = pass_on(folder, main, old, new, to)
        folder = to
        stages.append((new, folder))
        now = stock(read(folder, main, new, tmp_path / "work"))
        assert now == first, (f"step {i}, {old} to {new}", differences(first, now))

    ready = [folder for fmt, folder in stages if _can_compile(fmt)]
    with ThreadPoolExecutor(4) as pool:
        for folder, said in zip(ready, pool.map(compiled_words, ready)):  # noqa: B905
            if said:
                for word in ("Lovelace", "emphatic", "williams", "another", "12.5", "Quoted", "literal", "last"):
                    assert word.casefold() in said.casefold(), (folder.name, word)  # AMS sets the authors in capitals
                assert "??" not in said and "[?" not in said, folder.name
                assert not re.search("textasciitilde|textless|textgreater|textbar", said), folder.name  # TeXmacs prints what it does not know
    assert set(LATEX) <= set(names)


DRAWN = r"""\documentclass[11pt]{article}
\usepackage{amsmath,tikz,pgfplots,tikz-cd}
\usetikzlibrary{arrows.meta,positioning,calc}
\pgfplotsset{compat=1.17}
\definecolor{accent}{HTML}{0F766E}
\colorlet{soft}{accent!20}
\tikzset{box/.style={draw=accent, fill=soft, rounded corners, font=\small\bfseries}}
\newcommand{\dotmark}{\tikz[baseline=-0.5ex]\fill[orange] (0,0) circle (0.5ex);}
\newcommand{\lab}[1]{\textit{#1}}
\usepackage{hyperref}
\title{Drawn}
\author{Ada Example\thanks{Supported by nobody.} \\ Department of Physics, Example University, Lisbon \\ \href{mailto:ada_x@example.edu}{\texttt{ada\_x@example.edu}}
  \and Ben Sample \\ Sample College, Oslo}
\date{May 2027}
\begin{document}
\maketitle
Words before the mark \dotmark{} and after it.

\begin{figure}[h]
  \centering
  \begin{tikzpicture}[x=1cm, y=1cm]
    % a comment
    \node[box] (a) {A \& $\frac{x_1}{2}$};
    \node[box, right=of a, align=center] (b) {\lab{two}\\ lines};
    \begin{scope}[shift={(0,-1.2)}] \foreach \i in {1,...,4} \fill[accent!50!black] (\i,0) circle (2pt); \end{scope}
    \draw[-{Stealth[length=2mm]}] (a) -- (b); \fill[red] ($(a)!0.5!(b)$) circle (1pt);
  \end{tikzpicture}
  \caption{Boxes}\label{fig:boxes}
\end{figure}
See Figure~\ref{fig:boxes}.

\begin{center}
\begin{tikzpicture}
\begin{axis}[xlabel={$x$}, ylabel={Share (\%)}, width=7cm, height=5cm, legend pos=north west]
  \addplot[accent, mark=*] coordinates {(0,1) (1,3) (2,2)}; \addlegendentry{One}
  \addplot[blue, domain=0:2] {x^2};
\end{axis}
\end{tikzpicture}
\end{center}

\[ \begin{tikzcd} A \arrow[r, "f"] \arrow[d] & B \arrow[d, "g"] \\ C \arrow[r] & D \end{tikzcd} \]

The last words.
\end{document}
"""


def drawn_stock(folder: Path, main: str, fmt: str, work: Path) -> dict:
    drawn = drawings.Drawings(folder)
    out = stock(read(folder, main, fmt, work, drawn))
    # Plain TeX writes a fraction in its own way, and spaces and braces around a formula say nothing.
    out["drawings"] = [re.sub(r"\s+", "", c) for c in drawn.codes]
    out["libraries"], out["styles"] = sorted(drawn.needs.libraries), sorted(re.sub(r"\s+", "", x) for x in drawn.needs.lines if "tikzset" in x or "lab" in x)
    out["colours"] = {c: drawings._hex(drawings._rgb(c, drawn.needs.colors)) for c in drawn.needs.colors}
    return out


@pandoc
@pytest.mark.skipif(not HAS["pdflatex"], reason="LaTeX is not installed")
def test_drawings_and_authors_through_every_pair(tmp_path, monkeypatch):
    names = [f for f in FORMATS if f != "texmacs" or HAS["texmacs"]]
    monkeypatch.setenv("TEXMACS_HOME_PATH", str(tmp_path / "texmacs-home"))
    (tmp_path / "texmacs-home").mkdir()
    folder = tmp_path / "0-latex"
    folder.mkdir()
    (folder / "main.tex").write_text(DRAWN, encoding="utf-8")
    first = drawn_stock(folder, "main.tex", "latex", tmp_path / "work")
    assert len(first["drawings"]) == 4 and first["colours"] == {"accent": "0F766E", "soft": "CFE4E2"} and len(first["styles"]) == 2
    assert first["author"] == ["Ada Example· Department of Physics, Example University, Lisbon ada_x@example.edu", "Ben Sample Sample College, Oslo"]
    assert first["thanks"] == ["Supported by nobody."]
    path, main, stages = every_pair(names), "main.tex", []
    for i, (old, new) in enumerate(zip(path, path[1:]), 1):  # noqa: B905
        to = tmp_path / f"{i}-{new}"
        main = pass_on(folder, main, old, new, to)
        folder = to
        stages.append((new, folder))
        now = drawn_stock(folder, main, new, tmp_path / "work")
        assert now == first, (f"step {i}, {old} to {new}", differences(first, now))
    ready = [folder for fmt, folder in stages if _can_compile(fmt)]
    with ThreadPoolExecutor(4) as pool:
        for folder, said in zip(ready, pool.map(compiled_words, ready)):  # noqa: B905
            for word in ("Lisbon", "Oslo", "example.edu", "Share", "One", "two", "last") if said else ():  # words in the drawings, too
                assert word.casefold() in said.casefold(), (folder.name, word)
