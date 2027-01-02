r"""Racket, Scribble, Maple, and Wolfram code inside a LaTeX document.

    \begin{racketcode} … \end{racketcode}    runs; what it prints becomes part of the document
    \racket{(expt 2 10)}                     the value
    \begin{scribble} … \end{scribble}        a text in Scribble, set by it
    \begin{maplecode} … \end{maplecode}      runs; what it prints becomes part of the document
    \maple{int(x^2, x)}                      the result, as TeX
    \begin{wolframcode} … \end{wolframcode}  runs; what it prints becomes part of the document
    \wolfram{Integrate[x^2, x]}              the result, as TeX

A language's code runs from the top of the document to its end, included files where they are included, so a later piece
knows what an earlier one defined. The results go into copies of the sources, line for line, so that messages and SyncTeX
still name the right lines. (R is run by knitr, Python by PythonTeX, and SageMath by either PythonTeX or SageTeX: core/compiler.py.)"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

LANGUAGES = {"scribble": ("racketcode", "racket", "scribble"), "maple": ("maplecode", "maple"), "wolfram": ("wolframcode", "wolfram")}  # a permission, and its pieces
_BLOCKS = ("racketcode", "scribble", "maplecode", "wolframcode")
_ESCAPED = r"(?<!\\)(?:\\\\)*"
RX = re.compile(
    rf"(?P<comment>{_ESCAPED}%[^\n]*)"
    r"|(?P<verbatim>\\begin\{(?P<env>verbatim\*?|lstlisting|minted|comment|Verbatim)\}.*?\\end\{(?P=env)\})"
    r"|\\verb\*?(?P<bar>[^A-Za-z\s*]).*?(?P=bar)"
    r"|\\(?:input|include|subfile)\s*\{(?P<file>[^{}]+)\}"
    r"|\\begin\{(?P<block>racketcode|scribble|maplecode|wolframcode)\}(?P<body>.*?)\\end\{(?P=block)\}"
    r"|\\(?P<inline>racket|maple|wolfram)(?=\{)",
    re.S,
)
MARK = "@@opentex:"
RX_MARK = re.compile(rf"^{re.escape(MARK)}(\d+)@@$", re.M)
RX_WHERE = re.compile(r"\.rkt:(\d+):\d*:?\s*(.*)")


@dataclass
class Piece:
    kind: str  # racketcode, racket, scribble, maplecode, maple, wolframcode, or wolfram
    code: str
    file: str
    line: int
    start: int  # in the file
    end: int
    result: str | None = None

    @property
    def language(self) -> str:
        return next(language for language, kinds in LANGUAGES.items() if self.kind in kinds)


@dataclass
class Run:
    """What came of one program."""

    errors: list[tuple[str, int, str]] = field(default_factory=list)  # file, line, message


def _group(text: str, at: int) -> int:
    """Where the {…} that begins at `at` ends; -1 if it does not."""
    depth, i = 0, at
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 1
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if not depth:
                return i + 1
        i += 1
    return -1


def _defined(texts: dict[str, str]) -> set[str]:
    """Names among ours that the document gives a meaning of its own."""
    everything = "\n".join(texts.values())
    names = set(re.findall(r"\\(?:(?:re)?new|provide|Declare\w*)command\*?\s*\{?\s*\\(racket|maple|wolfram)(?![A-Za-z])", everything))
    names |= set(re.findall(r"\\def\s*\\(racket|maple|wolfram)(?![A-Za-z])", everything))
    return names | set(re.findall(r"\\(?:re)?newenvironment\*?\s*\{(racketcode|scribble|maplecode|wolframcode)\}", everything))


def find(texts: dict[str, str], main: str) -> list[Piece]:
    """The pieces of code in the order in which TeX meets them. `texts` has the sources by their paths."""
    if not any(re.search(r"\\(?:racket|maple|wolfram)\s*\{|\\begin\{(?:racketcode|scribble|maplecode|wolframcode)\}", t) for t in texts.values()):
        return []
    theirs, seen, found = _defined(texts), set(), []

    def read(rel: str) -> None:
        if rel in seen or rel not in texts:
            return
        seen.add(rel)
        text, at = texts[rel], 0
        while m := RX.search(text, at):
            at = m.end()
            line = text.count("\n", 0, m.start()) + 1
            if name := m["file"]:
                name = PurePosixPath(name.strip()).as_posix()
                read(name if name in texts else name + ".tex")
            elif m["block"] and m["block"] not in theirs:
                found.append(Piece(m["block"], m["body"], rel, line, m.start(), m.end()))
            elif m["inline"] and m["inline"] not in theirs:
                end = _group(text, m.end())
                if end > 0:
                    found.append(Piece(m["inline"], text[m.end() + 1 : end - 1], rel, line, m.start(), end))
                    at = end

    for rel in (main, *sorted(texts)):  # those that nothing includes come last
        read(rel)
    return found


# ── Racket ──


def racket_script(pieces: list[Piece]) -> tuple[str, list[tuple[int, Piece]]]:
    """One module with all the code, and the line at which each piece begins in it."""
    lines = [
        "#lang racket",
        "(current-print (lambda (v) (unless (void? v) (display v) (newline))))",
        "(define (opentex:mark n) (printf \"\\n%s~a@@\\n\" n) (flush-output))" % MARK,
    ]
    places = []
    for n, p in enumerate(pieces):
        if p.kind not in ("racketcode", "racket"):
            continue
        lines.append(f"(opentex:mark {n})")
        places.append((len(lines) + 1, p))
        lines += p.code.split("\n")
    lines.append(f"(opentex:mark {len(pieces)})")
    return "\n".join(lines) + "\n", places


def racket_errors(said: str, places: list[tuple[int, Piece]], pieces: list[Piece]) -> list[tuple[str, int, str]]:
    """Racket names the line only of what it could not read; of the rest we know the piece, by the last mark."""
    marks = list(RX_MARK.finditer(said))
    at = pieces[int(marks[-1][1])] if marks and int(marks[-1][1]) < len(pieces) else None
    said = said[marks[-1].end() if marks else 0 :].strip()
    if not said:
        return []
    m = RX_WHERE.search(said)
    if m:
        for begin, p in reversed(places):
            if int(m[1]) >= begin:
                line = p.line + int(m[1]) - begin
                rest = m[2] or next(iter(said[m.end() :].strip().splitlines()), "")
                return [(p.file, line, rest.strip() or said.splitlines()[0])]
    at = at or places[0][1]
    return [(at.file, at.line, said.splitlines()[0])]


def scribble_source(p: Piece) -> str:
    code = p.code.lstrip("\n") if p.code.lstrip().startswith("#lang") else p.code
    return code if code.lstrip().startswith("#lang") else "#lang scribble/base" + (code if code.startswith("\n") else "\n" + code)


# ── Maple ──


def _ended(code: str) -> str:
    """Maple wants a colon or a semicolon after each statement."""
    bare = re.sub(r"#[^\n]*", "", code).rstrip()
    return code if not bare or bare[-1] in ":;" else code + "\n:"


def maple_script(pieces: list[Piece]) -> str:
    lines = ["interface(prettyprint = 0, errorbreak = 0, screenwidth = infinity):"]
    for n, p in enumerate(pieces):
        if p.language != "maple":
            continue
        lines.append(f'printf("\\n{MARK}{n}@@\\n"):')
        lines.append(_ended(p.code) if p.kind == "maplecode" else f"latex({p.code.strip().rstrip(';:')}):")
    lines.append(f'printf("\\n{MARK}{len(pieces)}@@\\n"):')
    return "\n".join(lines) + "\n"


def take_results(said: str, pieces: list[Piece]) -> None:
    """Give each piece what was printed between its mark and the next."""
    marks = list(RX_MARK.finditer(said))
    for i, m in enumerate(marks[:-1]):
        after, n = marks[i + 1], int(m[1])
        if n < len(pieces):
            pieces[n].result = said[m.end() : after.start()].strip("\n")


def maple_errors(pieces: list[Piece]) -> list[tuple[str, int, str]]:
    """Maple goes on after an error, and says so among its results."""
    out = []
    for p in pieces:
        if p.language == "maple" and p.result and (m := re.search(r"^(?:Error,|syntax error,) ?(.*)$", p.result, re.M)):
            out.append((p.file, p.line, m[1].strip() or m[0]))
            p.result = None
    return out


# ── Wolfram ──


def _wolfram_string(code: str) -> str:
    """In characters that every Wolfram reads alike, on one line."""

    def sign(c: str) -> str:
        if c in '\\"':
            return "\\" + c
        if c == "\n":
            return "\\n"
        if " " <= c <= "~":
            return c
        return f"\\:{ord(c):04x}" if ord(c) < 0x10000 else f"\\|{ord(c):06x}"

    return '"' + "".join(sign(c) for c in code) + '"'


def wolfram_script(pieces: list[Piece]) -> str:
    """Each piece is read by itself: what is wrong with one does not keep the others from running."""
    lines = [
        '$CharacterEncoding = "UTF-8";',
        "SetOptions[$Output, PageWidth -> Infinity];",
        "$MessagePrePrint = Function[x, ToString[Unevaluated[x], InputForm], HoldAllComplete];",
    ]
    for n, p in enumerate(pieces):
        if p.language != "wolfram":
            continue
        lines.append(f'Print["\\n{MARK}{n}@@"];')
        code = _wolfram_string(p.code.strip())
        lines.append(f"ToExpression[{code}, InputForm];" if p.kind == "wolframcode" else f"Print[ToString[ToExpression[{code}, InputForm], TeXForm]];")
    lines.append(f'Print["\\n{MARK}{len(pieces)}@@"];')
    return "\n".join(lines) + "\n"


def wolfram_errors(pieces: list[Piece]) -> list[tuple[str, int, str]]:
    """Its messages, as in “Power::infy: Infinite expression 1/0 encountered.”, stand among the results."""
    out = []
    for p in pieces:
        if p.language != "wolfram" or not p.result:
            continue
        said = re.findall(r"^[^\S\n]*([A-Z$][\w$`]*::\w+: .*)$", p.result, re.M)
        out += [(p.file, p.line, m.strip()) for m in dict.fromkeys(said)]
        rest = re.sub(r"^[^\S\n]*[A-Z$][\w$`]*::\w+: .*\n?", "", p.result, flags=re.M).strip("\n")
        p.result = None if said and ("$Failed" in rest or not rest.strip() or p.kind == "wolfram") else rest
    return out


# ── back into the sources ──


def _as_code(p: Piece) -> str:
    """Code that did not run is shown as it is."""
    if p.kind in _BLOCKS:
        body = p.code if p.code.startswith("\n") else "\n" + p.code
        return "\\begin{verbatim}" + body + ("" if body.endswith("\n") else "\n") + "\\end{verbatim}"
    return "\\texttt{\\detokenize{" + p.code + "}}"


def _as_result(p: Piece) -> str:
    if p.result is None:
        return "\\textbf{??}"
    if p.kind in _BLOCKS:
        return p.result
    return " ".join(p.result.split("\n")).strip()


def weave(texts: dict[str, str], pieces: list[Piece], ran: set[str], results: dict[int, str], preamble: str = "") -> dict[str, str]:
    """The sources with the results in place of the code. `ran` has the languages that may run; a block's result is read
    from the file that `results` names, so that the lines after it keep their numbers."""
    out = {}
    for rel, text in texts.items():
        parts, at = [], 0
        for n, p in enumerate(pieces):
            if p.file != rel:
                continue
            parts.append(text[at : p.start])
            at, breaks = p.end, text.count("\n", p.start, p.end)
            if p.language not in ran:
                new = _as_code(p)
                breaks -= new.count("\n")
            elif n in results:
                new = f"\\input{{{results[n]}}}"
            else:
                new = _as_result(p)
            # Line ends after a comment sign: they count, but do not end a paragraph.
            parts.append(new + "%\n" * max(0, breaks))
        if parts:
            out[rel] = "".join(parts) + text[at:]
    if preamble:
        for rel in (r for r, t in texts.items() if "\\begin{document}" in t):
            out[rel] = out.get(rel, texts[rel]).replace("\\begin{document}", preamble + "\\begin{document}", 1)
            break
    return out
