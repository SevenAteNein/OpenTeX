"""Moving a document between LaTeX, Plain TeX, ConTeXt, Typst, and GNU TeXmacs.

TeXmacs itself translates between LaTeX and TeXmacs. All else goes through
Pandoc's tree of the document (tree.py), which Pandoc reads from LaTeX and
Typst and writes as such; readers.py and writers.py do the same for ConTeXt
and Plain TeX, which Pandoc does not read. A translation is always written to a
new file: nothing that exists is changed. Going back to a document that has not
been overtaken by edits needs no translation at all.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path

from . import authors, drawings, readers, rewrite, tree, writers
from .compiler import program, tool_env
from .dialects import changed_class, fits, with_class
from .i18n import ntr, tr
from .project import CONTEXT_SUFFIXES, LATEX, SOURCE_SUFFIXES, TEX, Project

FAMILY = {**dict.fromkeys(TEX, "tex"), "context": "context", "typst": "typst", "texmacs": "texmacs"}
SUFFIXES = {"tex": SOURCE_SUFFIXES, "context": CONTEXT_SUFFIXES, "typst": (".typ",), "texmacs": (".tm",)}
SYNCED = ("tex", "context", "typst")  # whose PDF tells where each line went
NAMES = {"tex": "LaTeX", "plain": "Plain TeX", "context": "ConTeXt", "typst": "Typst", "texmacs": "TeXmacs"}
EMPTY = {
    "typst": '#set page(numbering: "1")\n#set heading(numbering: "1.1")\n\n= {title}\n\n',
    "context": "\\setuppagenumbering[location=footer]\n\n\\starttext\n\n\\startsection[title={{{title}}}]\n\n\\stopsection\n\n\\stoptext\n",
}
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
    """tex, context, typst, or texmacs, by the file's name."""
    return next((f for f, suffixes in SUFFIXES.items() if rel.endswith(suffixes)), "tex")


def in_format(rel: str, project: Project) -> bool:
    """Whether a source can belong to the project's document as it is now, and not to one in another format."""
    family, want = family_of(rel), FAMILY[project.meta.format]
    return family == want or (want == "context" and family == "tex" and project.meta.main.endswith(".tex"))


def _state(project: Project, main: str) -> str:
    """A fingerprint of all sources that belong to this document, other translations of it apart."""
    h = hashlib.sha256()
    others = {t.get(k) for t in project.meta.translations for k in ("from", "to")} - {main}
    for rel in project.files():
        if rel.endswith(SUFFIXES[family_of(main)]) and rel not in others:
            h.update(rel.encode() + b"\0" + hashlib.sha256((project.root / rel).read_bytes()).digest())
    return h.hexdigest()


def counterpart(project: Project, language: str) -> str | None:
    """A document in that language which says the same as the current one, as far as edits tell."""
    main = project.meta.main
    now = _state(project, main)
    for t in reversed(project.meta.translations):
        a, b = t.get("from"), t.get("to")
        written = {a: t.get("from_language"), b: t.get("to_language")}
        # Back to the original, if the translation was not edited; or to the translation, if the original was not.
        for here, there, then in ((b, a, t.get("to_state")), (a, b, t.get("from_state"))):
            if here == main and isinstance(there, str) and (written[there] or family_of(there)) == language and then == now and (project.root / there).is_file():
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
    # The text gets its width from the margins; "auto" says so to what asks for that width, such as the title.
    lines.append("    <associate|page-width-margin|false>\n    <associate|par-width|auto>\n")
    return tm.replace(b"<\\collection>\n", b"<\\collection>\n" + "".join(lines).encode())


def _in_its_language(tm: bytes, name: str) -> bytes:
    """TeXmacs' translation leaves it out, and with it the words for “Abstract”, and where words may be divided."""
    if name in ("", "english") or b"<associate|language|" in tm:
        return tm
    line = f"    <associate|language|{name}>\n".encode()
    if tm.count(b"<\\collection>\n") == 1:
        return tm.replace(b"<\\collection>\n", b"<\\collection>\n" + line)
    return re.sub(rb"</body>\s*$", lambda _: b"</body>\n\n<\\initial>\n  <\\collection>\n" + line + b"  </collection>\n</initial>\n", tm)


def left_out(said: str, tex: str) -> list[str]:
    """What Pandoc could not take along, by its warnings and by what it is known not to draw."""
    lost = []
    if n := said.count("Could not convert TeX math"):
        lost.append(ntr("{n} formula", "{n} formulas", n))
    if n := len(re.findall(r"^[^%\n]*\\(?:begin\{(?:tikzpicture|pspicture|tikzcd|picture)\}|tikz(?![A-Za-z]))", tex, flags=re.M)):
        lost.append(ntr("{n} drawing", "{n} drawings", n))
    return lost


def is_latex(text: str) -> bool:
    return bool(re.search(r"^[^%\n]*\\(?:documentclass|documentstyle|begin\s*\{document\})", text, re.M))


def _language(rel: str, project: Project) -> str:
    """tex, plain, context, typst, or texmacs: what the document is written in, whatever the project calls it."""
    family = family_of(rel)
    if family != "tex" or project.meta.format != "plain":
        return family
    try:
        return "tex" if is_latex(project.read_text(rel)) else "plain"
    except (OSError, ValueError):
        return "plain"


def needs_translation(project: Project, fmt: str) -> bool:
    """Whether another format is another language for the main document, and not just another name or class for it."""
    main = project.meta.main
    if FAMILY[fmt] != "tex" or family_of(main) != "tex" or project.meta.format not in TEX:
        return FAMILY[fmt] != FAMILY[project.meta.format]
    try:
        text = project.read_text(main)
    except (OSError, ValueError):
        return False
    if fmt == "plain":
        return is_latex(text)
    return bool(re.search(r"^[^%\n]*\\(?:bye|beginsection)(?![A-Za-z])", text, re.M)) and not is_latex(text)


# ── through Pandoc's tree ──

_BABEL = {"de": "ngerman", "fr": "french", "es": "spanish", "it": "italian", "nl": "dutch", "pl": "polish", "pt": "portuguese"}


def _tree(args: list[str], folder: Path, work: Path) -> tuple[dict, str]:
    said = _run(["pandoc", "-t", "json", "-o", str(work / "tree.json"), f"--log={work / 'log.json'}", *args], folder)
    return json.loads((work / "tree.json").read_text(encoding="utf-8")), said


def _read_latex(tex: str, folder: Path, root: Path, work: Path, drawn: drawings.Drawings | None = None) -> tuple[dict, list[str]]:
    whole = tree.whole(tex, folder, root)

    def take(text: str) -> str:
        nonlocal whole
        text = drawn.take(text)
        whole = text.split("\\begin{document}", 1)[-1]  # any drawing that is still in it is lost
        return text

    tex = tree.prepare_latex(whole, take if drawn is not None else None)
    (work / "source.tex").write_text(tex, encoding="utf-8", newline="")
    doc, said = _tree(["-f", "latex-auto_identifiers", str(work / "source.tex")], folder, work)
    if not doc["meta"].get("lang") and (m := re.search(r"\\usepackage\s*\[([^\]]*)\]\s*\{babel\}", tex)):
        last = m[1].split(",")[-1].strip()
        if lang := {**{v: k for k, v in _BABEL.items()}, "german": "de"}.get(last):
            doc["meta"]["lang"] = tree.el("MetaString", lang)
    lost = left_out(said, whole)
    try:
        begin = re.search(r"^[^%\n]*?\\begin\s*\{document\}", tex, re.M)
        lost += tree.named(tree.skipped(json.loads((work / "log.json").read_text(encoding="utf-8")), tex.count("\n", 0, begin.end()) + 1 if begin else 0))
    except (OSError, ValueError):
        pass
    return tree.tidy(doc), lost


def _beside(text: str, folder: Path, work: Path) -> None:
    """The files that a Typst document reads, for its copy in `work`."""
    for name in re.findall(r"#(?:import|include)\s*\(?\s*\"([^\"@:]+\.typ)\"", text):
        source, copy = folder / name, work / name
        if ".." in Path(name).parts or Path(name).is_absolute() or copy.exists() or not source.is_file():
            continue
        copy.parent.mkdir(parents=True, exist_ok=True)
        part = source.read_text(encoding="utf-8", errors="replace")
        copy.write_text(part, encoding="utf-8", newline="")
        _beside(part, source.parent, copy.parent)


def _read_typst(text: str, folder: Path, work: Path, drawn: drawings.Drawings | None = None) -> dict:
    text, about = tree.prepare_typst(text)
    _beside(text, folder, work)

    def read(part: str) -> dict:
        (work / "source.typ").write_text(part, encoding="utf-8", newline="")
        doc = _tree(["-f", "typst", str(work / "source.typ")], folder, work)[0]

        def here(row: list[dict]) -> list[dict]:
            for x in row:
                if x.get("t") == "Image":  # newer versions of Pandoc look for it beside the copy that they read
                    x["c"][2][0] = re.sub(rf"^(?:{re.escape(str(work))}|{re.escape(work.as_posix())})[\\/]", "", x["c"][2][0])
                    if drawn is not None:
                        x["c"][2][0] = drawn.from_picture(x["c"][2][0])
            return row

        return {**doc, "blocks": tree.walk(doc["blocks"], here)}

    doc = read(text)

    def words(part: str) -> list:
        return next((b["c"] for b in read(part)["blocks"] if b["t"] in ("Para", "Plain")), [])

    meta = doc["meta"]
    for name in ("title", "date"):
        if about.get(name):
            meta[name] = tree.el("MetaInlines", words(str(about[name])))
    if about.get("author"):
        meta["author"] = tree.el("MetaList", [tree.el("MetaInlines", words(a)) for a in about["author"]])
    if about.get("abstract"):
        meta["abstract"] = tree.el("MetaBlocks", read(str(about["abstract"]))["blocks"])
    if about.get("lang"):
        meta["lang"] = tree.el("MetaString", about["lang"])
    if m := re.search(r"^#bibliography\((.*?)\)", text, re.M | re.S):
        files_ = re.findall(r'"([^"]+\.bib)"', m[1])
        meta["bibliography"] = tree.el("MetaList", [tree.el("MetaString", f) for f in files_])
    blocks = doc["blocks"]  # some versions of Pandoc add an empty bibliography
    if blocks and blocks[-1].get("t") == "Div" and blocks[-1]["c"][0][0] == "refs" and not blocks[-1]["c"][1]:
        its = len(blocks) > 1 and blocks[-2].get("t") == "Header" and not re.search(rf"^=+ *{re.escape(tree.plain_text(blocks[-2]['c'][2]))}", text, re.M)
        doc["blocks"] = blocks[:-2] if its else blocks[:-1]
    return tree.tidy(doc)


def _uses(doc: dict, kinds: set[str]) -> bool:
    found = []
    tree.walk(doc["blocks"], lambda row: found.extend(x for x in row if x.get("t") in kinds) or row)
    return bool(found)


# Names that newer versions of Typst have given up. The signs themselves are understood by all.
_BY_SIGN = {
    "sect.big": "⋂", "sect.sq": "⊓", "sect": "∩", "angle.l": "⟨", "angle.r": "⟩", "times.circle.big": "⨂", "times.circle": "⊗", "minus.circle": "⊖",
    "chevron.l": "⟨", "chevron.r": "⟩", "dot.circle.big": "⨀", "dot.circle": "⊙", "planck.reduce": "ℏ",
}  # fmt: skip
_OLD_NAMES = re.compile(rf'"(?:\\.|[^"\\])*"|(?<![\w.])({"|".join(map(re.escape, _BY_SIGN))})(?![\w.])')
_TYPST_FORMULA = re.compile(r"(?P<fence>`{3,}).*?(?P=fence)|`[^`\n]*`|\\.|(?P<formula>\$(?:\\.|[^$\\])*\$)", re.S)


def _write(doc: dict, target: Path, language: str, fmt: str, engine: str, work: Path, apart: bool = False, drawn: drawings.Drawings | None = None, more: list[str] | None = None) -> list[str]:
    """A tree as a document. Returns what could not be said in it."""
    folder = target.parent
    lost = []
    if drawn is not None and drawn.codes:
        doc, lost = _settle(doc, "texmacs" if apart else language, drawn)
    lang = tree.language(doc)
    if language in ("context", "plain"):
        if _uses(doc, {"Cite"}):
            (work / "cited.json").write_text(json.dumps(doc), encoding="utf-8")
            doc, _ = _tree(["-f", "json", "--citeproc", "-M", f"reference-section-title={tree.REFERENCES.get(lang[:2], 'References')}", str(work / "cited.json")], folder, work)
        text, strange = writers.write(doc, language, drawn)
        target.write_text(text, encoding="utf-8", newline="")
        return lost + ([ntr("{n} character", "{n} characters", len(strange))] if strange else [])
    ready = tree.ready_for(doc, language, engine in ("xelatex", "lualatex"), apart)
    (work / "ready.json").write_text(json.dumps(ready), encoding="utf-8")
    data = files("opentex") / "data"
    (template := work / f"template.{'typ' if language == 'typst' else 'tex'}").write_text((data / f"translate.{'typ' if language == 'typst' else 'tex'}").read_text(encoding="utf-8"), encoding="utf-8")
    args = ["pandoc", "-f", "json", "-t", "typst" if language == "typst" else "latex", f"--template={template}", "-o", str(target)]
    if language == "typst":
        args += ["-V", f"abstract-word={tree.ABSTRACT.get(lang[:2], tree.ABSTRACT['en'])}"]
    else:
        args += ["--wrap=preserve", "-V", "tightlist=true"]
        args += ["-V", "unicode=true"] if engine in ("xelatex", "lualatex") else []
        args += ["-V", f"babel={_BABEL[lang[:2]]}"] if lang[:2] in _BABEL else []
        args += ["-V", "abstract-first=true"] if fmt in ("amslatex", "revtex") else []
        args += ["--natbib", "-V", "natbib=true"] if doc["meta"].get("bibliography") else []
        args += ["-V", "tables=true"] if _uses(ready, {"Table"}) else []
        args += ["-V", "strikeout=true"] if _uses(doc, {"Strikeout", "Underline"}) else []
    said = _run([*args, *(more or []), str(work / "ready.json")], folder)
    text = target.read_text(encoding="utf-8")
    if language == "typst":
        text = tree.in_the_middle(text)
        # Older versions of Pandoc, such as Ubuntu's, write citations as Typst had them before 0.9.
        text = re.sub(r'#cite\(((?:"[^"\n]+"(?:,\s*)?)+)\)', lambda m: " ".join(f"#cite(<{k}>)" for k in re.findall(r'"([^"]+)"', m[1])), text)
        # Pandoc escapes file names as if they were prose.
        text = _TYPST_FORMULA.sub(lambda m: re.sub(_OLD_NAMES, lambda n: n[0] if n[0][0] == '"' else _BY_SIGN[n[1]], m[0]) if m["formula"] else m[0], text)
        text = re.sub(r"^#bibliography\(.*\)$", lambda m: m[0].replace("\\", ""), text, flags=re.M)
    else:
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r"^\\bibliography\{[^{}]*\}", lambda m: re.sub(r"\.bib(?=[,}])", "", m[0]), text, flags=re.M)
        if change := with_class(text, fmt if fmt in LATEX else "latex"):
            text = text[: change[0]] + change[2] + text[change[1] :]
        if fmt in ("amslatex", "revtex"):
            people, spans, _ = authors.read(text, kind="article")
            if any(a.detailed for a in people):
                text = authors.replace(text, spans, authors.commands(people, fmt))
        text = drawn.into_latex(text) if drawn is not None else text
    target.write_text(text, encoding="utf-8", newline="")
    return lost + left_out(said, "")


def _settle(doc: dict, language: str, drawn: drawings.Drawings) -> tuple[dict, list[str]]:
    """Make pictures of the drawings that the other format cannot draw itself. Returns what of them is lost."""
    names: list[str] = []

    def shown(row: list[dict]) -> list[dict]:  # a formula that is nothing but a drawing
        for i, x in enumerate(row):
            if x.get("t") == "Math" and (m := re.fullmatch(rf"\s*\\includegraphics\{{({drawings.NAME}\d+)\}}[.,;]?\s*", re.sub(r"\\label\{[^}]*\}", "", x["c"][1]))):
                row[i] = tree.el("Image", [["", [], []], [], [m[1], ""]])
        return row

    if language != "tex":
        doc = {**doc, "blocks": tree.walk(doc["blocks"], shown)}

    def look(row: list[dict]) -> list[dict]:
        names.extend(x["c"][2][0] for x in row if x.get("t") == "Image" and drawn.number(x["c"][2][0]))
        return row

    tree.walk(doc["blocks"], look)
    numbers = sorted({drawn.number(n) for n in names})
    if not numbers or language == "tex":
        return doc, []
    writer = {"context": writers.Context, "plain": writers.Plain}.get(language)
    live: set[int] = set()
    if writer:
        w = writer({"meta": {}, "blocks": []})
        live = drawn.runs(numbers, language, w.math, w.definitions if language == "plain" else None)
    made = drawn.pictures([n for n in numbers if n not in live], language)

    def put(row: list[dict]) -> list[dict]:
        out = []
        for x in row:
            if x.get("t") == "Image" and (n := drawn.number(x["c"][2][0])) and n not in live:
                if not made[n]:
                    continue
                attr = [x["c"][0][0], x["c"][0][1], [["width", "100%"]]] if drawn.is_wide(made[n]) else x["c"][0]
                x = tree.el("Image", [attr, x["c"][1], [made[n], x["c"][2][1]]])
            out.append(x)
        return out

    gone = sum(not made[n] for n in made)
    return {**doc, "blocks": tree.walk(doc["blocks"], put)}, [ntr("{n} drawing", "{n} drawings", gone)] if gone else []


def _step(source: Path, target: Path, root: Path, a: str = "", b: str = "", fmt: str = "latex", engine: str = "pdflatex") -> list[str]:
    """Translate one file into another. Returns what did not come along, if that is known."""
    a, b = a or family_of(source.name), b or family_of(target.name)
    if (a, b) == ("tex", "texmacs"):
        text = source.read_text(encoding="utf-8", errors="replace")
        drawn, gone = drawings.Drawings(target.parent, target.stem), []
        shown = drawn.take(tree.whole(text, source.parent, root))
        if drawn.codes:
            made = drawn.pictures([n for n in range(1, len(drawn.codes) + 1) if f"{{{drawings.NAME}{n}}}" in shown], "texmacs")
            for n, file in made.items():
                wide = "[width=\\linewidth]" if file and drawn.is_wide(file) else ""
                there = f"\\includegraphics{wide}{{{file}}}" if file else ""
                shown = shown.replace(f"\\includegraphics{{{drawings.NAME}{n}}}", there)
            missing = sum(not f for f in made.values())
            gone = [ntr("{n} drawing", "{n} drawings", missing)] if missing else []
        _to_texmacs(source, target, drawn.unburdened(shown) if drawn.codes else None)
        if not program("pandoc") or not target.is_file():
            return left_out("", tree.whole(text, source.parent, root))
        # TeXmacs knows the classes of journals better than Pandoc does. Of slides, posters, and much that is made by
        # hand it keeps little, though, and does not say so: compare the words.
        with tempfile.TemporaryDirectory(prefix="opentex-") as d:
            work = Path(d).resolve()
            try:
                doc, lost = _read_latex(text, source.parent, root, work, drawings.Drawings(target.parent, target.stem))
            except TranslateError:
                return left_out("", tree.whole(text, source.parent, root))
            if _missing(doc, target.read_bytes()) > 0.04:
                return _through_tree(source, target, root, a, b, fmt, engine, work)
            return gone + [x for x in lost if not x.startswith("\\")]  # what TeXmacs does not know is shown by its name there
    elif (a, b) == ("texmacs", "tex") and fmt not in ("amslatex", "revtex"):
        _from_texmacs(source, target)
        if target.is_file():
            drawn = drawings.Drawings(target.parent, target.stem)
            text = drawn.take(target.read_text(encoding="utf-8", errors="replace"))
            if drawn.codes:
                target.write_text(drawn.into_latex(text), encoding="utf-8", newline="")
    else:
        with tempfile.TemporaryDirectory(prefix="opentex-") as d:
            work = Path(d).resolve()
            return _through_tree(source, target, root, a, b, fmt, engine, work)
    if not target.is_file() or not target.stat().st_size:
        raise TranslateError(tr("The translation came out empty."))
    return []


def _missing(doc: dict, tm: bytes) -> float:
    """How much of a document's words did not get into TeXmacs' version of it: 0 to 1."""
    words = set(re.findall(r"(?<![A-Za-z\\])[A-Za-z]{4,}(?![A-Za-z])", tree.plain_text(tree.walk(doc["blocks"], _without_formulas))))
    text = re.sub(r"<[\\/]?[a-z*-]+[|>]", " ", tm.decode("latin-1"))
    there = set(re.findall(r"[A-Za-z]{4,}", text))
    return len([w for w in words if w not in there]) / len(words) if len(words) > 20 else 0.0


def _without_formulas(row: list[dict]) -> list[dict]:
    return [x for x in row if x.get("t") not in ("Math", "RawInline", "RawBlock", "Cite")]


def _through_tree(source: Path, target: Path, root: Path, a: str, b: str, fmt: str, engine: str, work: Path) -> list[str]:
    lost: list[str] = []
    folder = source.parent
    drawn = drawings.Drawings(target.parent, target.stem)
    text = _texmacs_as_latex(source) if a == "texmacs" else source.read_text(encoding="utf-8", errors="replace")
    if a == "typst":
        doc = _read_typst(text, folder, work, drawn)
    else:
        if a in ("context", "plain"):
            text, unknown = readers.read(drawn.take_other(tree.whole(text, folder, root), a), a)
            lost += tree.named(unknown)
        doc, missing = _read_latex(text, folder, root, work, drawn)
        lost += missing
    if not doc["blocks"] and not doc["meta"]:
        raise TranslateError(tr("The translation came out empty."))
    if b == "texmacs":
        between = target.with_name(".opentex-translation.tex")  # beside the source, so that pictures are found
        try:
            lost += _write(doc, between, "tex", "latex", "pdflatex", work, True, drawn)
            _to_texmacs(between, target)
        finally:
            between.unlink(missing_ok=True)
    else:
        lost += _write(doc, target, b, fmt, engine, work, drawn=drawn)
    if not target.is_file() or not target.stat().st_size:
        raise TranslateError(tr("The translation came out empty."))
    return lost


# ── by TeXmacs itself ──


def _to_texmacs(source: Path, target: Path, tex: str | None = None) -> None:
    """`tex` is what the source says, if it is not to be read as it is."""
    eased = source.with_name(".opentex-eased.tex")
    tex = source.read_text(encoding="utf-8", errors="replace") if tex is None else tex
    if re.match("ams|aom", authors.class_of(tex)) and any(a.detailed for a in authors.read(tex)[0]):
        tex = changed_class(tex, "latex")  # its own style for AMS-LaTeX prints errors where addresses belong
    try:
        # It knows \cite, but not what natbib and biblatex add to it.
        ready = re.sub(r"\\(?:paren|auto|text|foot)?cite[pt]?\*?(?=[\[{])", r"\\cite", tex if re.match("revtex", authors.class_of(tex)) else rewrite.who(tex))  # it knows how that names authors
        ready = re.sub(r"\\uline(?=\s*\{)", r"\\underline", ready)
        name = rewrite.main_language(_preamble(tex, source.parent))
        ready = tree.outside_code(ready, lambda s: rewrite.for_texmacs(rewrite.quotes(s, name)))
        eased.write_text(tree.lists_for_texmacs(ready), encoding="utf-8", newline="")
        _run(["texmacs", "-s", "-c", str(eased), str(target), "-q"], source.parent)
    finally:
        eased.unlink(missing_ok=True)
    if not target.is_file():
        return
    tm = _in_its_language(_with_margins(target.read_bytes(), _margins(tex, source.parent)), name)
    if bib := re.search(r"\\addbibresource\{([\w./ -]+?)(?:\.bib)?\}", _preamble(tex, source.parent)):
        name = bib[1].encode()
        ours = b"<\\bibliography|bib|tm-plain|" + name + b">\n    <\\bib-list|0>\n      \\;\n    </bib-list>\n  </bibliography>"
        tm = tm.replace(b"<printbibliography>", ours, 1)
    tm = re.sub(rb"(<next-line>\s*<vspace\*\|[^<>|]*>)\s+", rb"\1", tm)  # TeX ignores it there; here, it would push a centred line aside
    # It reads the names of these characters, but would print the names.
    for word, sign in ((b"textasciitilde", b"~"), (b"textless", b"\\<less\\>"), (b"textgreater", b"\\<gtr\\>"), (b"textbar", b"\\|")):
        tm = re.sub(rb"<" + word + rb"(?:\|\s*)?>", lambda _, sign=sign: sign, tm)
    # Its own styles for bibliographies need no BibTeX, and natbib's are none of them.
    style = {b"plain": b"plain", b"abbrv": b"abbrv", b"alpha": b"alpha", b"unsrt": b"unsrt", b"ieeetr": b"ieeetr", b"ieeetran": b"ieeetr", b"siam": b"siam", b"acm": b"acm"}
    tm = re.sub(rb"(<\\bibliography\|bib\|)([\w-]+)(?=\|)",
                lambda m: m[0] if m[2].startswith(b"tm-") else m[1] + b"tm-" + style.get(re.sub(rb"nat$", b"", m[2].lower()), b"plain"), tm)  # fmt: skip
    target.write_bytes(tree.marked_lists(tm.replace(b"<sout|", b"<strike-through|")))


def _texmacs_as_latex(source: Path) -> str:
    """Made beside the source: anywhere else TeXmacs would make copies of the pictures, with other names."""
    between = source.with_name(".opentex-made.tex")
    try:
        _from_texmacs(source, between)
        return between.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise TranslateError(tr("The translation came out empty.")) from None
    finally:
        between.unlink(missing_ok=True)


def _from_texmacs(source: Path, target: Path) -> None:
    tm = source.read_bytes()
    # TeXmacs' own styles for journals would give their class, and commands that only it knows.
    marked = re.sub(rb"(<style\|(?:<tuple\|)?)(?:amsart|amsproc|aomart|(?:old-)?revtex[\w-]*|aip|aps)(?=[|>])", rb"\1article", tree.lists_from_texmacs(tm))
    copy = source.with_name(".opentex-eased.tm") if marked != tm else source
    try:
        if copy != source:
            copy.write_bytes(marked)
        _run(["texmacs", "-s", "-c", str(copy), str(target), "-q"], source.parent)
    finally:
        if copy != source:
            copy.unlink(missing_ok=True)
    if target.is_file():
        tex = tree.clean_texmacs(target.read_text(encoding="utf-8", errors="replace"))
        if m := re.search(rb"<\\?bibliography\|[^|<>]*\|(?:tm-)?([\w-]+)\|([^|<>\s][^|<>]*)>", tm):  # only what it made of the list came along
            name = re.sub(r"\.bib$", "", m[2].decode("utf-8", "replace"))
            ours = f"\\bibliographystyle{{{m[1].decode()}}}\n\\bibliography{{{name}}}"
            tex = re.sub(r"\\begin\{thebibliography\}.*?\\end\{thebibliography\}", lambda _: ours, tex, count=1, flags=re.S)
        target.write_text(tex, encoding="utf-8", newline="")


def _free_name(project: Project, language: str) -> str:
    """main.typ, else main-from-tex.typ, main-from-tex-2.typ, …"""
    base = re.sub(r"-from-(?:tex|latex|plain|context|typst|texmacs)(?:-\d+)?$", "", Path(project.meta.main).with_suffix("").as_posix())
    suffix, origin = SUFFIXES["tex" if language == "plain" else language][0], _language(project.meta.main, project)
    if language == "plain" and origin == "tex":
        origin = "latex"
    rel, i = base + suffix, 1
    while (project.root / rel).exists():
        rel = f"{base}-from-{origin}{f'-{i}' if i > 1 else ''}{suffix}"
        i += 1
    return rel


def translate(project: Project, fmt: str) -> Outcome:
    """Find or make the project's document in another format. Does not touch the project's settings."""
    main = project.meta.main
    origin, language = _language(main, project), "plain" if fmt == "plain" else FAMILY[fmt]
    known = counterpart(project, language)
    if known and known != main and (project.meta.format == fmt or fmt not in ("amslatex", "revtex") or fits(project.read_text(known), fmt)):
        return Outcome(known, fmt, False)
    source = project.root / main
    if not source.is_file():
        raise TranslateError(tr("The main document, {main}, does not exist.", main=main))
    if origin == language:
        return Outcome(main, fmt, False)
    before = _state(project, main)
    rel = _free_name(project, language)
    target = project.root / rel
    try:
        lost = _step(source, target, project.root, origin, language, fmt, project.meta.engine)
    except TranslateError:
        target.unlink(missing_ok=True)
        raise
    project.meta.translations = [
        *project.meta.translations[-20:],
        {"from": main, "from_state": before, "from_language": origin, "to": rel, "to_state": "", "to_language": language},
    ]
    project.meta.translations[-1]["to_state"] = _state(project, rel)
    return Outcome(rel, fmt, True, lost or [])


def possible(a: str, b: str) -> bool:
    """Whether a document in format `a` can be had in format `b` with the programs that are there."""
    ways = {FAMILY[a], FAMILY[b]}
    if len(ways) == 1:
        return True
    return (program("texmacs") is not None or "texmacs" not in ways) and (program("pandoc") is not None or ways == {"tex", "texmacs"})


def start_empty(project: Project, fmt: str = "typst") -> Outcome:
    """A document in Typst or ConTeXt to begin with, where nothing could be translated."""
    rel = _free_name(project, FAMILY[fmt])
    if fmt == "typst":
        title = re.sub(r"([\\#*_`$<>@\[\]])", r"\\\1", project.name)
    else:
        title = re.sub(r"[\\{}]", "", project.name)
        title = re.sub(r"([#$%&_])", r"\\\1", title).replace("^", "\\letterhat ").replace("~", "\\lettertilde ")
    (project.root / rel).write_text(EMPTY[fmt].format(title=title), encoding="utf-8", newline="")
    return Outcome(rel, fmt, True)
