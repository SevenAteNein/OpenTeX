"""Templates from Overleaf's gallery.

Their pages show everybody the main file and the finished PDF. The other files of a template (pictures, its own class)
come only to those who log in, as a .zip. So what a page gives is enough for a template that is one file; for
the others, `missing` says what else is needed.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs, urlsplit

from . import packages
from .calm import calmly
from .templates import ENGINES
from .web import fetch

MOST = 8 << 20
_PLACE = re.compile(r"/(?:latex/(?:templates|examples)|articles|gallery/[\w-]+)/[^/]+/[a-z]{12}/?")


class OverleafError(Exception):
    """`what`: "link", "gone", "empty", or "offline"."""

    def __init__(self, what: str, detail: str = ""):
        super().__init__(detail or what)
        self.what = what


@dataclass
class Found:
    url: str
    name: str
    main: str
    text: str
    engine: str = "pdflatex"
    about: str = ""
    author: str = ""
    license: str = ""
    pdf: bytes | None = None
    missing: list[str] = field(default_factory=list)

    def write(self, folder: Path) -> None:
        to = folder / self.main
        to.parent.mkdir(parents=True, exist_ok=True)
        to.write_text(self.text, encoding="utf-8", newline="\n")
        if self.pdf:
            to.with_suffix(".pdf").write_bytes(self.pdf)


def address(link: str) -> str:
    """The template's page for what somebody pasted."""
    link = link.strip().strip("<>")
    parts = urlsplit(link if "://" in link else f"https://{link}")
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not (host == "overleaf.com" or host.endswith(".overleaf.com")):
        raise OverleafError("link")
    path = re.sub(r"\.pdf$", "", parts.path)
    if not _PLACE.fullmatch(path):
        raise OverleafError("link")
    return f"https://www.overleaf.com{path.rstrip('/')}"


def _plain(markup: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^<>]+>", " ", markup)).split())


def _detail(page: str, name: str) -> str:
    m = re.search(rf"<b>\s*{name}:?\s*</b>\s*</div>\s*<div[^>]*>(.*?)</div>", page, re.S)
    return _plain(m[1]) if m else ""


def _first(text: str, most: int) -> str:
    """Whole sentences, as many as fit."""
    if len(text) <= most:
        return text
    cut = text.rfind(". ", 0, most)
    return text[: cut + 1] if cut > 0 else text[: text.rfind(" ", 0, most)] + " …"


def read(page: str, url: str) -> Found:
    source = re.search(r"<pre[^>]*>\s*<code[^>]*>(.*?)</code>\s*</pre>", page, re.S)
    if not source or not source[1].strip():
        raise OverleafError("empty")
    text = html.unescape(re.sub(r"</?\w+[^>]*>", "", source[1])).replace("\r\n", "\n").strip("\n") + "\n"
    opens = re.search(r'href="(/project/new/template/[^"]+)"', page)
    asks = parse_qs(urlsplit(html.unescape(opens[1])).query) if opens else {}
    title = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
    main = PurePosixPath(asks.get("mainFile", ["main.tex"])[0])
    safe = main.suffix == ".tex" and not main.is_absolute() and ".." not in main.parts and not re.search(r'[\\:*?"<>|\x00-\x1f]', str(main))
    engine = asks.get("latexEngine", [""])[0]
    return Found(
        url=url,
        name=(_plain(title[1]) if title else "") or asks.get("templateName", ["Overleaf"])[0],
        main=str(main) if safe else "main.tex",
        text=text,
        engine=engine if engine in ENGINES else ENGINES[0],
        about=_first(_detail(page, "Abstract"), 220),
        author=_detail(page, "Author")[:80],
        license=_detail(page, "License")[:60],
        missing=missing(text),
    )


@calmly
def missing(text: str) -> list[str]:
    """The files that a document asks for and that are not part of LaTeX."""
    here = set(re.findall(r"\\begin\{filecontents\*?\}(?:\[[^\]]*\])?\{([^}]*)\}", text))
    text = re.sub(r"\\begin\{(filecontents\*?|verbatim|lstlisting)\}.*?\\end\{\1\}", "", text, flags=re.S)
    text = re.sub(r"(?<!\\)((?:\\\\)*)%.*", r"\1", text).split(r"\end{document}")[0]
    out: list[str] = []

    def need(name: str, suffix: str = "") -> None:
        name = name.strip().strip('"')
        if not name or re.search(r"[\\#{}]", name):
            return  # a macro says which
        if suffix and not PurePosixPath(name).suffix:
            name += suffix
        if name not in here and name not in out:
            out.append(name)

    for command, suffix in (("documentclass", ".cls"), ("usepackage", ".sty"), ("RequirePackage", ".sty")):
        for names in re.findall(rf"\\{command}\s*(?:\[[^\]]*\]\s*)?\{{([^}}]*)\}}", text):
            for name in names.split(","):
                if not packages.find(name.strip()):
                    need(name, suffix) if not name.strip().endswith(suffix) else need(name)
    for name in re.findall(r"\\includegraphics\s*\*?(?:\[[^\]]*\]\s*)*\{([^}]*)\}", text):
        if not name.startswith("example-"):  # part of every TeX: the package mwe
            need(name)
    for name in re.findall(r"\\(?:input|include|subfile)\s*\{([^}]{0,2000})\}", text):
        need(name, ".tex")
    for names in re.findall(r"\\bibliography\s*\{([^}]*)\}", text):
        for name in names.split(","):
            need(name, ".bib")
    for name in re.findall(r"\\(?:addbibresource|lstinputlisting|includepdf|verbatiminput)\s*(?:\[[^\]]{0,5000}\]\s*)?\{([^}]{0,2000})\}", text):
        need(name)
    return out


def get(link: str) -> Found:
    url = address(link)
    try:
        with fetch(url, 20) as r:
            if not (urlsplit(r.geturl()).hostname or "").endswith("overleaf.com"):
                raise OverleafError("gone")
            page = r.read(MOST).decode("utf-8", "replace")
    except OSError as e:
        code = getattr(e, "code", None)
        raise OverleafError("gone" if code in (404, 410) else "offline", str(getattr(e, "reason", e))) from e
    found = read(page, url)
    try:
        with fetch(url + ".pdf", 30) as r:
            pdf = r.read(MOST * 5)
        found.pdf = pdf if pdf.startswith(b"%PDF") else None
    except OSError:
        pass  # then OpenTeX compiles it for its picture
    return found
