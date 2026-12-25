"""Moving a document between TeX, Typst and GNU TeXmacs.

Pandoc translates between LaTeX and Typst, TeXmacs itself between LaTeX and
TeXmacs; Typst and TeXmacs meet in LaTeX. A translation is always written to a
new file: nothing that exists is changed. Going back to a document that has not
been overtaken by edits needs no translation at all.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path

from .compiler import program, tool_env
from .i18n import ntr, tr
from .project import SOURCE_SUFFIXES, Project

FAMILY = {"latex": "tex", "plain": "tex", "typst": "typst", "texmacs": "texmacs"}
SUFFIXES = {"tex": SOURCE_SUFFIXES, "typst": (".typ",), "texmacs": (".tm",)}
NAMES = {"tex": "LaTeX", "typst": "Typst", "texmacs": "TeXmacs"}
EMPTY_TYPST = '#set page(numbering: "1")\n#set heading(numbering: "1.1")\n\n= {title}\n\n'
TIMEOUT = 180


class TranslateError(Exception):
    pass


@dataclass
class Outcome:
    main: str
    format: str
    translated: bool  # False: an existing document was taken up again
    lost: list[str] = field(default_factory=list)  # what is known not to have come along


def family_of(rel: str) -> str:
    """tex, typst or texmacs, by the file's name."""
    return next((f for f, suffixes in SUFFIXES.items() if rel.endswith(suffixes)), "tex")


def _state(project: Project, family: str) -> str:
    """A fingerprint of all sources of one family."""
    h = hashlib.sha256()
    for rel in project.files():
        if rel.endswith(SUFFIXES[family]):
            h.update(rel.encode() + b"\0" + hashlib.sha256((project.root / rel).read_bytes()).digest())
    return h.hexdigest()


def counterpart(project: Project, family: str) -> str | None:
    """A document of that family which says the same as the current one, as far as edits tell."""
    main = project.meta.main
    now = _state(project, family_of(main))
    for t in reversed(project.meta.translations):
        a, b = t.get("from"), t.get("to")
        # Back to the original, if the translation was not edited; or to the translation, if the original was not.
        for here, there, then in ((b, a, t.get("to_state")), (a, b, t.get("from_state"))):
            if here == main and isinstance(there, str) and family_of(there) == family and then == now and (project.root / there).is_file():
                return there
    return None


def _run(args: list[str], cwd: Path) -> str:
    """Run a program and return what it said."""
    exe = program(args[0])
    if not exe:
        name, site = {"pandoc": ("Pandoc", "pandoc.org"), "texmacs": ("GNU TeXmacs", "www.texmacs.org"),
                      "pdftocairo": ("Poppler", "poppler.freedesktop.org")}[args[0]]  # fmt: skip
        raise TranslateError(
            tr("{name} does the translation, and it was not found on this computer. It is free: {site}", name=name, site=site)
        )
    env = tool_env()
    if args[0] == "texmacs":
        env["QT_QPA_PLATFORM"] = "offscreen"  # no window
    kwargs = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    try:
        done = subprocess.run([exe, *args[1:]], cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT, **kwargs)
    except subprocess.TimeoutExpired:
        raise TranslateError(tr("The translation took too long and was stopped.")) from None
    except OSError as e:
        raise TranslateError(str(e)) from None
    said = done.stderr.decode("utf-8", "replace").strip()
    if done.returncode != 0:
        raise TranslateError(
            "\n".join(said.splitlines()[:6])
            or tr("{name} ended with exit code {returncode}.", name=Path(exe).name, returncode=done.returncode)
        )
    return said


def _references(text: str) -> str:
    """Pandoc writes \\cref as a link with a fixed text: make it a reference where the target can take one."""
    can = set(re.findall(r"^=+ [^\n]+(?:\n[^\n<]+)*?\n?<([\w:.-]+)>", text, flags=re.M))
    can |= set(re.findall(r"(?:\$ ?|^\))\s*<([\w:.-]+)>", text, flags=re.M))

    def ref(m: re.Match) -> str:
        after = text[m.end() : m.end() + 1]
        return f"#ref(<{m[1]}>)" + (";" if after in ("(", "[", ".") else "") if m[1] in can else m[0]

    return re.sub(r"#link\(<([\w:.-]+)>\)\[(?:\d[\d.]*|\\\[[^\]]*\\\])\]", ref, text)


def _preamble(tex: str, folder: Path) -> str:
    """What comes before the document, with the files it reads."""
    preamble = re.sub(r"(?<!\\)%.*", "", tex.split("\\begin{document}")[0])
    for name in re.findall(r"\\(?:input|include)\{([^}]+)\}", preamble):
        part = folder / (name if name.endswith(".tex") else name + ".tex")
        if part.is_file():
            preamble += re.sub(r"(?<!\\)%.*", "", part.read_text(encoding="utf-8", errors="replace"))
    return preamble


def _margins(tex: str, folder: Path) -> dict[str, str]:
    """The margins that the geometry package is given."""
    preamble = _preamble(tex, folder)
    m = re.search(r"\\usepackage\s*\[([^\]]*)\]\s*\{geometry\}|\\geometry\s*\{([^}]*)\}", preamble)
    given = dict(p.split("=", 1) for p in re.sub(r"\s", "", (m[1] or m[2]) if m else "").split(",") if "=" in p)
    sides = {
        "left": ("left", "lmargin", "inner", "hmargin", "margin"), "right": ("right", "rmargin", "outer", "hmargin", "margin"),
        "top": ("top", "tmargin", "vmargin", "margin"), "bottom": ("bottom", "bmargin", "vmargin", "margin"),
    }  # fmt: skip
    found = {side: next((given[n] for n in names if n in given), "") for side, names in sides.items()}
    return {side: v for side, v in found.items() if re.fullmatch(r"\d*\.?\d+(?:mm|cm|in|pt)", v)}


def _with_margins(tm: bytes, margins: dict[str, str]) -> bytes:
    """TeXmacs leaves them out of its translation."""
    names = {"left": ("page-odd", "page-even"), "right": ("page-right",), "top": ("page-top",), "bottom": ("page-bot",)}
    lines = [f"    <associate|{n}|{v}>\n" for side, v in margins.items() for n in names[side]]
    if not {"left", "right"} <= set(margins) or tm.count(b"<\\collection>\n") != 1:
        return tm
    lines.append("    <associate|page-width-margin|false>\n")
    return tm.replace(b"<\\collection>\n", b"<\\collection>\n" + "".join(lines).encode())


def _step(source: Path, target: Path, root: Path) -> list[str]:
    """Translate one file into another. Returns what did not come along, if that is known."""
    a, b = family_of(source.name), family_of(target.name)
    if "texmacs" in (a, b):
        eased = source
        try:
            if a == "tex":  # it knows \cite, but not what natbib and biblatex add to it
                eased = source.with_name(".opentex-eased.tex")
                tex = source.read_text(encoding="utf-8", errors="replace")
                tex = re.sub(r"\\(?:paren|auto|text|foot)?cite[pt]?\*?(?=[\[{])", r"\\cite", tex)
                eased.write_text(tex, encoding="utf-8", newline="")
            _run(["texmacs", "-s", "-c", str(eased), str(target), "-q"], source.parent)
            if a == "tex" and target.is_file():
                tm = _with_margins(target.read_bytes(), _margins(tex, source.parent))
                if bib := re.search(r"\\addbibresource\{([\w./ -]+?)(?:\.bib)?\}", _preamble(tex, source.parent)):
                    name = bib[1].encode()
                    ours = b"<\\bibliography|bib|tm-plain|" + name + b">\n    <\\bib-list|0>\n      \\;\n    </bib-list>\n  </bibliography>"
                    tm = tm.replace(b"<printbibliography>", ours, 1)
                target.write_bytes(tm)
        finally:
            if eased != source:
                eased.unlink(missing_ok=True)
    elif b == "typst":
        template = files("opentex") / "data" / "translate.typ"
        tex = source.read_text(encoding="utf-8", errors="replace")
        eased = source.with_name(".opentex-eased.tex")
        try:
            # Pandoc gives up on a whole formula because of these.
            eased.write_text(re.sub(r"\\(?:notag|nonumber)(?![A-Za-z])", "", tex), encoding="utf-8", newline="")
            said = _run(["pandoc", "-f", "latex", "-t", "typst", "--template", str(template), "-o", str(target), str(eased)], root)
        finally:
            eased.unlink(missing_ok=True)
        lost = []
        if n := said.count("Could not convert TeX math"):
            lost.append(ntr("{n} formula", "{n} formulas", n))
        if n := len(re.findall(r"^[^%\n]*\\begin\{(?:tikzpicture|pspicture|tikzcd|picture)\}", tex, flags=re.M)):
            lost.append(ntr("{n} drawing", "{n} drawings", n))
        text = _references(target.read_text(encoding="utf-8"))
        # Pandoc escapes file names as if they were prose.
        text = re.sub(r"^#bibliography\(.*\)$", lambda m: m[0].replace("\\", ""), text, flags=re.M)
        target.write_text(text, encoding="utf-8", newline="")
        return lost
    else:
        _run(["pandoc", "-s", "-f", "typst", "-t", "latex", "-o", str(target), str(source)], root)
    if not target.is_file() or not target.stat().st_size:
        raise TranslateError(tr("The translation came out empty."))
    return []


def _free_name(project: Project, family: str) -> str:
    """main.typ, else main-from-tex.typ, main-from-tex-2.typ, …"""
    base = re.sub(r"-from-(?:tex|typst|texmacs)(?:-\d+)?$", "", Path(project.meta.main).with_suffix("").as_posix())
    suffix, origin = SUFFIXES[family][0], family_of(project.meta.main)
    rel, i = base + suffix, 1
    while (project.root / rel).exists():
        rel = f"{base}-from-{origin}{f'-{i}' if i > 1 else ''}{suffix}"
        i += 1
    return rel


def translate(project: Project, fmt: str) -> Outcome:
    """Find or make the project's document in another format. Does not touch the project's settings."""
    family = FAMILY[fmt]
    known = counterpart(project, family)
    if known:
        return Outcome(known, fmt, False)
    source = project.root / project.meta.main
    if not source.is_file():
        raise TranslateError(tr("The main document, {main}, does not exist.", main=project.meta.main))
    before = _state(project, family_of(project.meta.main))
    rel = _free_name(project, family)
    target = project.root / rel
    # Beside the source, so that relative paths to figures and chapters hold.
    between = source.with_name(".opentex-translation.tex")
    try:
        if {family_of(source.name), family} == {"typst", "texmacs"}:
            _step(source, between, project.root)
            lost = _step(between, target, project.root)
        else:
            lost = _step(source, target, project.root)
    except TranslateError:
        target.unlink(missing_ok=True)
        raise
    finally:
        between.unlink(missing_ok=True)
    project.meta.translations = [
        *project.meta.translations[-20:],
        {"from": project.meta.main, "from_state": before, "to": rel, "to_state": _state(project, family)},
    ]
    return Outcome(rel, "latex" if family == "tex" else fmt, True, lost or [])


def start_empty(project: Project) -> Outcome:
    """A Typst document to begin with, where nothing could be translated."""
    rel = _free_name(project, "typst")
    title = re.sub(r"([\\#*_`$<>@\[\]])", r"\\\1", project.name)
    (project.root / rel).write_text(EMPTY_TYPST.format(title=title), encoding="utf-8", newline="")
    return Outcome(rel, "typst", True)
