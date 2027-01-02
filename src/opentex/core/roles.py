"""What each file and folder is to the document.

A long document is often spread over folders: the root reads a file that sets up one part, and that reads the part's
chapters. Starting at the root, this follows who reads whom. A file that reads others is a branch's configuration, one that
reads none is a leaf, and the folders that hold them are branches."""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

PACKAGES = (".sty", ".cls", ".dtx", ".ins", ".bbx", ".cbx", ".lbx", ".bst")
SOURCES = (".tex", ".rnw", ".rtex", ".mkiv", ".mkxl", ".typ")
EMBEDS = (
    ".png", ".jpg", ".jpeg", ".pdf", ".eps", ".ps", ".svg", ".gif", ".bmp", ".tif", ".tiff", ".webp",
    ".otf", ".ttf", ".ttc", ".woff", ".woff2", ".pfb", ".pfm", ".afm", ".tfm", ".vf", ".fd",
)  # fmt: skip
PROSE = 100  # a file with more words of its own than this is a part of the text, whatever else it reads

_COMMENT = re.compile(r"(?<!\\)%.*")
_TYPST_COMMENT = re.compile(r"(?<!:)//.*|/\*[\s\S]*?(?:\*/|\Z)")
_PACKAGE = re.compile(r"\\(?:usepackage|RequirePackage|usemodule)\b")
_DEFINES = re.compile(
    r"\\(?:(?:re|provide|declare)?newcommand|renewcommand|providecommand|(?:New|Renew|Provide|Declare)(?:Document|Expandable\w*)?(?:Command|Environment)"
    r"|DeclareRobustCommand|DeclareMathOperator|DeclarePairedDelimiter\w*|(?:re)?newenvironment|newtheorem|newif|newcounter|newlength|[egx]?def|let"
    r"|define|definestartstop|long|protected|global|cs_(?:g?set|new)\w*)(?![A-Za-z])"
)
_BESIDE = re.compile(r"\\(?:makeat(?:letter|other)|Provides(?:File|ExplFile)|endinput|ExplSyntax(?:On|Off))\b")
_TWO = re.compile(r"\\(?:sub)?(?:import|includefrom|inputfrom)\*?\s*\{([^{}]*)\}\s*\{([^{}]+)\}")
_READS = re.compile(r"\\(?:input|include|subfile|subfileinclude|InputIfFileExists|component|product)(?![A-Za-z@])\s*(?:\{([^{}]+)\}|([^\s\\{}\[\]%$,]+))")
_OTHER = re.compile(r"\\[A-Za-z@]+\*?\s*(?:\[[^\]]{0,5000}\]\s*)?\{([^{}\s]{0,2000}(?:/[^{}\s]{1,2000}|\.(?:tex|typ)))\}")  # a command of the document's own
_TYPST_READS = re.compile(r"\binclude\s*\(?\s*\"([^\"]+)\"")
_UNKNOWN = re.compile(r"\\[A-Za-z@]+\s*|(?<!#)#+\d")  # a part of a name that only TeX knows


@dataclass
class Facts:
    """What a source's text tells, whoever reads it."""

    reads: list[str] = field(default_factory=list)
    kind: str = ""  # "macros" or "format"
    words: int = 0


def _mostly_definitions(text: str) -> bool:
    depth = lines = defines = 0
    for line in text.splitlines():
        line = line.strip()
        if line and depth == 0 and not _BESIDE.match(line):
            lines += 1
            defines += bool(_DEFINES.match(line))
        plain = re.sub(r"\\.", "", line)
        depth = max(0, depth + plain.count("{") - plain.count("}"))
    return defines > 0 and 2 * defines > lines


def facts(rel: str, text: str, words: int = 0) -> Facts:
    if rel.lower().endswith(".typ"):
        return Facts(_TYPST_READS.findall(_TYPST_COMMENT.sub("", text)), "", words)
    text = _COMMENT.sub("", text)
    kind = ""
    if "\\begin{document}" not in text and "\\starttext" not in text:
        kind = "format" if _PACKAGE.search(text) else "macros" if _mostly_definitions(text) else ""
    reads = [posixpath.join(a.strip(), b.strip()) for a, b in _TWO.findall(text)]
    reads += [(a or b).strip() for a, b in _READS.findall(text)] + _OTHER.findall(text)
    return Facts(list(dict.fromkeys(reads)), kind, words)


def by_name(rel: str, main: str) -> str:
    """What the name alone tells."""
    name = posixpath.basename(rel).lower()
    stem, suffix = posixpath.splitext(name)
    if rel == main:
        return "root"
    if suffix == ".bib":
        return "bib"
    if suffix in PACKAGES:  # a class or package called like the document is there for it alone
        return "format" if suffix in (".sty", ".cls") and stem == posixpath.splitext(posixpath.basename(main))[0].lower() else "package"
    if name in ("makefile", "gnumakefile") or suffix == ".mk":
        return "makefile"
    if name.startswith("mt-") and suffix == ".cfg":
        return "pidgin"
    if suffix in (*SOURCES, ".ts"):
        if stem in ("formatting", "preamble"):
            return "format"
        if stem in ("aliases", "macros", "commands", "definitions", "shortcuts"):
            return "macros"
    return ""


def _targets(said: str, reader: str, main: str, sources: dict[str, str]) -> list[str]:
    """The sources that a name in `reader` means. TeX looks from the main document's folder, some packages from the reader's."""
    places = dict.fromkeys(posixpath.dirname(f) for f in (main, reader))
    unknown = _UNKNOWN.search(said)
    for place in places:
        path = posixpath.normpath(posixpath.join(place, said)).lower()
        if unknown:  # as in \input{chapters/#1}: whatever fits
            pieces = _UNKNOWN.split(path)
            if sum(c.isalnum() for c in "".join(pieces)) < 3:
                return []
            fits = re.compile("[^/]*".join(map(re.escape, pieces)) + r"(?:\.\w+)?")
            found = [rel for low, rel in sources.items() if fits.fullmatch(low)]
        else:
            found = [sources[p] for p in (path, *(path + s for s in SOURCES)) if p in sources][:1]
        if found:
            return found
    return []


def find(files: Iterable[str], main: str, known: Callable[[str], Facts | None]) -> dict[str, str]:
    """The role of every file and folder that has one, as a key of gui/filetree.py's ROLES."""
    files = list(files)
    roles = {}
    for rel in files:
        told = known(rel)
        role = by_name(rel, main) or (told.kind if told else "")
        if role:
            roles[rel] = role
    sources = {rel.lower(): rel for rel in files if rel.lower().endswith(SOURCES)}
    seen, waiting = {main}, [main]
    while waiting:
        rel = waiting.pop()
        told = known(rel)
        parts = [t for said in (told.reads if told else ()) for t in _targets(said, rel, main, sources) if t != rel]
        parts = [t for t in dict.fromkeys(parts) if roles.get(t) not in ("root", "format", "macros")]
        if rel != main:
            roles[rel] = "config" if parts and told.words <= PROSE else "leaf"
        for t in parts:
            if t not in seen:
                seen.add(t)
                waiting.append(t)
    within: dict[str, list[str]] = {}
    for rel in files:
        folder = posixpath.dirname(rel)
        while folder:
            within.setdefault(folder, []).append(rel)
            folder = posixpath.dirname(folder)
    for folder, inside in within.items():
        if any(roles.get(f) in ("leaf", "config") for f in inside):
            roles[folder] = "branch"
        elif 2 * sum(f.lower().endswith(EMBEDS) for f in inside) > len(inside):
            roles[folder] = "embeds"
    return roles
