"""What stands on the pages of a PDF, and where: letters with their fonts, rules, pictures, and links.

PyMuPDF reads it where it is installed. Nix on Linux goes without, and has pdfminer.six and Poppler instead. Both are asked for
the same few things here; what the letters mean together is up to pdftree.py. All places count from the upper left corner of
the page, in points."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

SPACES = frozenset(" \u00a0\u2002\u2003\u2009\u200a\u202f\t\r\n")
_LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st"}
_EX = re.compile(r"CMEX|LMMathExt|MathExtension|EUEX|txex|pxex|NewTXMI_ex|rtxmiEX", re.I)
_MATH = re.compile(r"CMMI|CMSY|CMBSY|CMMIB|MSAM|MSBM|EUFM|EUFB|EUSM|EURM|RSFS|LMMath|Math|MTMI|MTSY|MTEX|txsy|txmi|pxsy|pxmi|rtxmi|NewTXMI|Symbol|wasy|stmary|BBOLD|dsrom|bbm", re.I)
_BOLD = re.compile(r"bold|CMBX|CMSSBX|CMBSY|CMMIB|SFBX|SFSX|black|heavy|demi|-Bd|BdCn|LMRoman\w*-Bold|EUFB|NimbusRomNo9L-Medi|Medi\b|MediItal", re.I)
_ITALIC = re.compile(r"ital|obliq|CMTI|CMSL|CMBXTI|SFTI|SFSL|slant|-It\b|BdIt|\bIt$|CMITT", re.I)
_MONO = re.compile(r"CMTT|CMITT|CMSLTT|SFTT|SFST|mono|courier|typewriter|consol|menlo|LMTypewriter|Inconsolata|Nimbus.?Mon|txtt|DejaVuSansM", re.I)
_CAPS = re.compile(r"CMCSC|SFCC|SFXC|caps|smallcap|-SC\b", re.I)
_SANS = re.compile(r"CMSS|SFSS|SFSX|sans|helvet|arial|NimbusSan|calibri|verdana", re.I)


@dataclass
class Font:
    name: str
    bold: bool
    italic: bool
    mono: bool
    caps: bool
    sans: bool
    math: bool
    extension: bool  # TeX's font of large signs, which hang below their place

    @classmethod
    def named(cls, name: str, flags: int = 0) -> Font:
        name = re.sub(r"^[A-Z]{6}\+", "", name)
        is_math = bool(_MATH.search(name) or _EX.search(name))
        return cls(
            name, bool(_BOLD.search(name)) or bool(flags & 16) and not is_math, bool(_ITALIC.search(name)) or bool(flags & 2) and not is_math,
            bool(_MONO.search(name)) or bool(flags & 8) and not is_math, bool(_CAPS.search(name)), bool(_SANS.search(name)), is_math, bool(_EX.search(name)),
        )  # fmt: skip


@dataclass
class Char:
    c: str
    font: Font
    size: float
    x0: float
    x1: float
    y: float  # the line that it stands on
    space: bool = False  # a space was typed before it
    up: float = 0.0  # how far it reaches above and below that line
    down: float = 0.0
    hidden: bool = False  # not to be seen: the text behind a scan

    @property
    def top(self) -> float:
        return self.y - self.up

    @property
    def bottom(self) -> float:
        return self.y + self.down

    @property
    def mid(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def hangs(self) -> bool:
        """Its place says nothing about the line that it belongs to."""
        return self.font.extension or self.c == "√" and self.down > 0.5 * self.size


@dataclass
class Box:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def w(self) -> float:
        return self.x1 - self.x0

    @property
    def h(self) -> float:
        return self.y1 - self.y0

    def near(self, o: Box, by: float = 0) -> bool:
        return self.x0 - by <= o.x1 and o.x0 - by <= self.x1 and self.y0 - by <= o.y1 and o.y0 - by <= self.y1

    def joined(self, o: Box) -> Box:
        return Box(min(self.x0, o.x0), min(self.y0, o.y0), max(self.x1, o.x1), max(self.y1, o.y1))

    def holds(self, x: float, y: float, by: float = 0) -> bool:
        return self.x0 - by <= x <= self.x1 + by and self.y0 - by <= y <= self.y1 + by


@dataclass
class Link:
    box: Box
    uri: str = ""
    name: str = ""  # of a place in the document, as TeX calls it: equation.2.1, cite.knuth


@dataclass
class Entry:
    """A field that a PDF viewer fills in"""

    box: Box
    env: str  # text, check, or choice
    name: str
    about: str = ""
    preset: str = ""
    choices: list[str] = field(default_factory=list)
    most: int = 0
    lines: bool = False
    boxes: bool = False
    required: bool = False
    on: bool = False


@dataclass
class Page:
    n: int  # from 0
    w: float
    h: float
    chars: list[Char] = field(default_factory=list)
    rules: list[Box] = field(default_factory=list)  # thin lines, horizontal or vertical
    pictures: list[Box] = field(default_factory=list)
    drawings: list[Box] = field(default_factory=list)  # anything else that is drawn
    links: list[Link] = field(default_factory=list)
    entries: list[Entry] = field(default_factory=list)
    recognized: bool = False  # a scan, with what an OCR program read in it


@dataclass
class Pdf:
    pages: list[Page]
    toc: list[tuple[int, str]]  # level, title
    about: dict[str, str]
    names: dict[str, tuple[int, float, float]] = field(default_factory=dict)  # places that links go to: page, x, y


class PdfError(Exception):
    """what: "locked" (it wants a password), "broken", or "reader" (nothing here can read one)"""

    def __init__(self, what: str, said: str = ""):
        super().__init__(said or what)
        self.what = what


def _reach(c: str, font: Font, size: float) -> tuple[float, float]:
    """How far a sign reaches up and down. The boxes in a PDF are those of the whole font, and much too large for that."""
    if font.extension:
        return _hanging(c, size)
    if c in "∑∏∐⋃⋂⋁⋀⨁⨂⨀⨄⨆":
        return 0.85 * size, 0.35 * size
    if c in "∫∬∭∮":
        return 0.9 * size, 0.35 * size
    if c in "()[]{}|∥⟨⟩⌈⌉⌊⌋√/":
        if c == "√" and re.search(r"CMSY|MathSymbols|MTSY|txsy|pxsy", font.name, re.I):
            return 0.04 * size, 0.96 * size  # in TeX's own fonts it hangs, like the large ones
        return 0.75 * size, 0.25 * size
    if c in "acemnorsuvwxzαεικνοπσςτυωı":
        return 0.45 * size, 0.0
    if c in "gpqyηγμρφχψ,;ȷ":
        return 0.45 * size, 0.2 * size
    if c in ".…_":
        return 0.12 * size, 0.0
    if c in "−-–—=+<>≤≥≈∼≡×·⋅→←∈⊂⊃∪∩±∓∗":
        return 0.5 * size, 0.0
    return 0.7 * size, 0.0


# Heights of the signs in TeX's extension font by their number, in ems. All begin at their line and hang below it.
_DEEP = {
    **dict.fromkeys((*range(0, 12), 14, 15, 46, 47, 104, 105) , 1.2), **dict.fromkeys((12, 13), 0.6), **dict.fromkeys((16, 17, 68, 69, 70, 71, 110, 111, 106, 107, 108, 109), 1.8),
    **dict.fromkeys(range(18, 32), 2.4), **dict.fromkeys(range(32, 46), 3.0), **dict.fromkeys(range(48, 56), 1.8), **dict.fromkeys((56, 57, 58, 59), 0.9),
    **dict.fromkeys((60, 61), 1.8), **dict.fromkeys((62, 63, 66, 67), 0.6), **dict.fromkeys((64, 65), 1.8), 72: 1.11, 73: 2.22, 74: 1.0, 75: 1.4, 76: 1.0, 77: 1.4, 78: 1.0, 79: 1.4,
    **dict.fromkeys(range(80, 88), 1.0), **dict.fromkeys(range(88, 96), 1.4), 82: 1.11, 90: 2.22, 96: 1.0, 97: 1.4, 112: 1.2, 113: 1.8, 114: 2.4, 115: 3.0, 116: 1.8, 117: 0.6, 118: 0.6,
}  # fmt: skip


# The pieces of tall brackets, which Adobe gave numbers of its own
_PIECES = {0xF8EB + i: chr(n) for i, n in enumerate((48, 66, 64, 50, 54, 52, 56, 60, 58, 62, 0, 49, 67, 65, 51, 55, 53, 57, 61, 59)) if n}


def _hanging(c: str, size: float) -> tuple[float, float]:
    code = ord(c)
    if 98 <= code <= 103:  # wide hats and tildes stand above
        return 0.75 * size, -0.55 * size
    if 122 <= code <= 125:
        return 0.12 * size, 0.0
    return 0.04 * size, _DEEP.get(code, 1.2) * size


_SYMBOLS = {0xB7: "•", 0xA7: "▪", 0xD8: "➢", 0xFC: "✓", 0x6F: "○", 0x2D: "–", 0xA8: "□", 0x6E: "■", 0xFE: "☑", 0xFD: "☒", 0xDE: "⇒", 0xAE: "→", 0xB0: "°", 0xB1: "±", 0xA3: "≤", 0xB3: "≥", 0xB4: "×", 0xB9: "≠", 0xBB: "≈", 0xA5: "∞", 0x76: "•"}
_DINGS = {**_SYMBOLS, 0xA8: "☐", 0x6F: "☐", 0x71: "☐", 0x72: "☐", 0x78: "☒", 0xFB: "✗", 0x6C: "●", 0xE0: "→", 0xF0: "→", 0xA1: "○", 0xB7: "•", 0x9F: "•", 0xAE: "→"}
_RECOGNIZED = re.compile(r"GlyphLess|HiddenHorz|invisible|OCR[-_ ]?(?:hidden|font)", re.I)  # the fonts in which OCR programs hide the text


def _recognized(page: Page) -> None:
    """The text behind a picture of the page: what an OCR program thinks that it says. Where its words are is known, but neither
    the width of a letter nor the exact size of a line is."""
    whole = [p for p in page.pictures if p.w > 0.8 * page.w and p.h > 0.8 * page.h]
    if not whole or not page.chars or sum(bool(c.hidden or _RECOGNIZED.search(c.font.name)) for c in page.chars) < 0.6 * len(page.chars):
        return
    page.recognized = True
    page.pictures, page.drawings, page.rules = [], [], []
    plain = Font.named("Recognized")
    words: list[list[Char]] = []
    for c in page.chars:
        if c.space or not words or c.x0 - words[-1][-1].x1 > 0.12 * c.size or abs(c.y - words[-1][-1].y) > 0.5 * c.size or c.x0 < words[-1][-1].x0:
            words.append([])
        words[-1].append(c)
    lines: list[list[list[Char]]] = []
    for w in sorted(words, key=lambda w: w[0].y):
        mine = next((i for i in reversed(lines[-4:]) if abs(i[-1][0].y - w[0].y) < 0.35 * w[0].size), None)
        mine.append(w) if mine is not None else lines.append([w])
    sizes: dict[float, int] = {}
    for i in lines:
        many = sum(map(len, i))
        size = round(sorted(c.size for w in i for c in w)[many // 2])
        sizes[size] = sizes.get(size, 0) + many
    body = max(sizes, key=lambda s: sizes[s])
    heads: list[float] = []  # of the larger lines: what is nearly the same size is the same
    for s in sorted(sizes, reverse=True):
        if s > 1.22 * body and (not heads or s < 0.84 * heads[-1]):
            heads.append(s)
    out = []
    for i in lines:
        i.sort(key=lambda w: w[0].x0)
        many = sum(map(len, i))
        size = sorted(c.size for w in i for c in w)[many // 2]
        size = float(body if abs(size - body) < 0.22 * body else min(heads, key=lambda s: abs(s - size)) if size > body and heads else round(size))  # noqa: B023
        y = sorted(w[0].y for w in i)[len(i) // 2]
        for n, w in enumerate(i):
            if not n and len(w) == 1 and w[0].c in "e¢©*°«o®" and len(i) > 1 and i[1][0].x0 - w[0].x1 > 0.7 * size:
                w[0].c = "•"  # which they seldom know
            for a, b in zip(w, w[1:]):  # noqa: B905 - Python 3.8
                a.x1 = b.x0
            for c in w:
                c.font, c.size, c.y, c.space = plain, size, y, c is w[0] and n > 0
                c.up, c.down = _reach(c.c, plain, size)
            if n and w[0].x0 - out[-1].x1 < 0.2 * size:
                out[-1].x1 = w[0].x0 - 0.2 * size
            out += w
    page.chars = out


def _char(c: str, font: Font, size: float, x0: float, x1: float, y: float, space: bool) -> list[Char]:
    if font.extension:
        c = _PIECES.get(ord(c), c)
        return [Char(c, font, size, x0, x1, y, space, *_reach(c, font, size))]
    if "\uf020" <= c <= "\uf0ff":  # the numbers of fonts that have signs instead of letters, as Word writes them
        c = (_DINGS if "ding" in font.name.lower() else _SYMBOLS).get(ord(c) - 0xF000, c)
    c = _LIGATURES.get(c, c)
    if c == "\x88" and not font.math:  # the number of the bullet in TeX's font of text signs
        c = "•"
    if len(c) == 1 and not font.math and unicodedata.category(c) in ("Cc", "Cf"):
        return []
    step = (x1 - x0) / max(1, len(c))
    return [Char(s, font, size, x0 + i * step, x0 + (i + 1) * step, y, space and not i, *_reach(s, font, size)) for i, s in enumerate(c)]


def _sort_box(page: Page, box: Box, filled: bool = True) -> None:
    if box.w < 1.6 and box.h < 1.6 or box.x1 < 0 or box.y1 < 0 or box.x0 > page.w or box.y0 > page.h:
        return
    if min(box.w, box.h) < 1.6:
        page.rules.append(box)
    elif box.w < 0.97 * page.w or box.h < 0.97 * page.h:  # and no coloured paper
        page.drawings.append(box)


def _accents(chars: list[Char]) -> list[Char]:
    """Older fonts of TeX print the accent first, and the letter below it."""
    marks = {"\u00a8": "\u0308", "\u00b4": "\u0301", "`": "\u0300", "\u02c6": "\u0302", "\u02dc": "\u0303", "\u02c7": "\u030c", "\u02da": "\u030a", "\u02d8": "\u0306", "\u00af": "\u0304", "\u02d9": "\u0307", "\u02dd": "\u030b"}
    out: list[Char] = []
    i = 0
    while i < len(chars):
        a = chars[i]
        b = chars[i + 1] if i + 1 < len(chars) else None
        if b and a.c in marks and not a.font.math and not b.font.math and b.c.isalpha() and abs(a.mid - b.mid) < 0.25 * a.size and a.font.name == b.font.name:
            letter = {"ı": "i", "ȷ": "j"}.get(b.c, b.c)
            whole = unicodedata.normalize("NFC", letter + marks[a.c])
            if len(whole) == 1:
                out.append(Char(whole, b.font, b.size, b.x0, b.x1, b.y, a.space or b.space, b.up, b.down))
                i += 2
                continue
        if a.c == "\u00b8" and out and not a.font.math:  # a cedilla, printed after its letter
            whole = unicodedata.normalize("NFC", out[-1].c + "\u0327")
            if len(whole) == 1:
                out[-1].c = whole
                i += 1
                continue
        out.append(a)
        i += 1
    return out


# ───────────────────────────── the two readers ─────────────────────────────


def read(path: Path, seen=lambda done, all_: None, only: str = "") -> Pdf:
    """`seen` is told how many pages there are and have been read. `only`: "pymupdf" or "pdfminer\""""
    order = [only] if only else ["pymupdf", "pdfminer"]
    for name in order:
        try:
            __import__(name)
        except ImportError:
            continue
        return (_by_pymupdf if name == "pymupdf" else _by_pdfminer)(Path(path), seen)
    raise PdfError("reader")


def _lying(p) -> int:
    """By how much a page has to be turned so that most of its text is upright"""
    ways: dict[tuple[int, int], int] = {}
    for block in p.get_text("dict")["blocks"]:
        for line in block.get("lines", ()):
            way = round(line["dir"][0]), round(line["dir"][1])
            ways[way] = ways.get(way, 0) + sum(len(s["text"]) for s in line["spans"])
    if not ways or sum(ways.values()) < 40:
        return 0
    return {(0, 1): 270, (0, -1): 90, (-1, 0): 180}.get(max(ways, key=lambda w: ways[w]), 0)


def _by_pymupdf(path: Path, seen) -> Pdf:
    import pymupdf

    pymupdf.TOOLS.mupdf_display_errors(False)
    try:
        doc = pymupdf.open(path)
    except Exception as e:  # noqa: BLE001 - it has its own kinds of errors
        raise PdfError("broken", str(e)) from None
    with doc:
        if doc.needs_pass:
            raise PdfError("locked")
        if not len(doc):
            raise PdfError("broken", "no pages")
        fonts: dict[tuple[str, int], Font] = {}
        flags = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_INHIBIT_SPACES | pymupdf.TEXT_MEDIABOX_CLIP | getattr(pymupdf, "TEXT_CID_FOR_UNKNOWN_UNICODE", 128)
        pages = []
        for n, p in enumerate(doc):
            if p.rotation:
                p.remove_rotation()
            if turn := _lying(p):
                p.set_rotation(turn)
                p.remove_rotation()
            page = Page(n, p.rect.width, p.rect.height)
            space = False
            for block in p.get_text("rawdict", flags=flags)["blocks"]:
                for line in block.get("lines", ()):
                    space = True
                    if abs(line["dir"][1]) > 0.05:  # along the margin, or within a drawing
                        continue
                    for span in line["spans"]:
                        key = (span["font"], span["flags"] & 26)
                        font = fonts.get(key) or fonts.setdefault(key, Font.named(*key))
                        for ch in span["chars"]:
                            c = ch["c"]
                            if c in SPACES and not (font.extension or font.math and c != " "):
                                space = True
                                continue
                            x0, _, x1, _ = ch["bbox"]
                            made = _char(c, font, span["size"], x0, x1, ch["origin"][1], space)
                            if not span.get("alpha", 255):
                                for k in made:
                                    k.hidden = True
                            page.chars += made
                            space = False
            page.chars = _accents(page.chars)
            for d in p.get_cdrawings():
                if d.get("type") == "s" and len(d["items"]) > 1 and all(i[0] == "l" for i in d["items"]) and len(d["items"]) < 200:
                    for item in d["items"]:  # each line for itself: a grid is often one path
                        (ax, ay), (bx, by) = item[1], item[2]
                        _sort_box(page, Box(min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)))
                else:
                    white = d.get("fill") and not d.get("color") and min(d["fill"]) > 0.99
                    if not white:
                        _sort_box(page, Box(*d["rect"]))
            page.pictures = [Box(*i["bbox"]) for i in p.get_image_info() if i["bbox"][2] - i["bbox"][0] > 8 and i["bbox"][3] - i["bbox"][1] > 8]
            if page.chars and any(b.w > 0.8 * page.w for b in page.pictures) and not any(c.hidden for c in page.chars):  # older ones do not say it of the letters
                ways = [t.get("type") == 3 for t in p.get_texttrace() for _ in t["chars"]]
                if sum(ways) > 0.6 * len(ways):
                    for c in page.chars:
                        c.hidden = True
            _recognized(page)
            for w in p.widgets() or ():
                env = {"Text": "text", "CheckBox": "check", "RadioButton": "check", "ComboBox": "choice", "ListBox": "choice"}.get(w.field_type_string)
                if env:
                    flags, said = w.field_flags or 0, str(w.field_value or "")
                    page.entries.append(Entry(
                        Box(*w.rect), env, w.field_name or "", w.field_label or "", "" if env == "check" or "\\" in said else said,
                        [c if isinstance(c, str) else c[-1] for c in w.choice_values or ()], w.text_maxlen or 0 if env == "text" else 0, bool(flags & 1 << 12) and env == "text",
                        bool(flags & 1 << 24) and env == "text", bool(flags & 2), env == "check" and (said in ("Yes", "On", "True", "1") or bool(said) and said == w.on_state()),
                    ))  # fmt: skip
            for link in p.get_links():
                box = Box(*link["from"])
                if link.get("uri"):
                    page.links.append(Link(box, uri=link["uri"]))
                elif link.get("nameddest") or link.get("name"):
                    page.links.append(Link(box, name=str(link.get("nameddest") or link["name"])))
            pages.append(page)
            seen(n + 1, len(doc))
        toc = [(level, title) for level, title, *_ in doc.get_toc()]
        names = {}
        try:
            for name, to in doc.resolve_names().items():
                if to.get("to") and 0 <= to.get("page", -1) < len(pages):
                    x, y = to["to"]
                    names[name] = (to["page"], x, pages[to["page"]].h - y)
        except Exception:  # noqa: BLE001 - a broken list of places: the links stay text
            pass
        return Pdf(pages, toc, {k: v for k, v in (doc.metadata or {}).items() if v}, names)


def _by_pdfminer(path: Path, seen) -> Pdf:
    from pdfminer.converter import PDFLayoutAnalyzer
    from pdfminer.layout import LTChar, LTCurve, LTFigure, LTImage, LTLine
    from pdfminer.pdfdocument import PDFDocument, PDFPasswordIncorrect
    from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
    from pdfminer.pdfpage import PDFPage
    from pdfminer.pdfparser import PDFParser
    from pdfminer.pdftypes import resolve1
    from pdfminer.psparser import literal_name
    from pdfminer.utils import decode_text

    out: list[Page] = []

    class Device(PDFLayoutAnalyzer):
        def receive_layout(self, page):
            self.got = page

    def text_of(v) -> str:
        v = resolve1(v)
        return decode_text(v) if isinstance(v, bytes) else literal_name(v) if v is not None and not isinstance(v, (str, int, list, dict)) else str(v or "")

    with open(path, "rb") as f:
        try:
            doc = PDFDocument(PDFParser(f))
            found = list(PDFPage.create_pages(doc))
        except PDFPasswordIncorrect:
            raise PdfError("locked") from None
        except Exception as e:  # noqa: BLE001
            raise PdfError("broken", str(e)) from None
        if not found:
            raise PdfError("broken", "no pages")
        tools = PDFResourceManager()
        device = Device(tools, laparams=None)
        run = PDFPageInterpreter(tools, device)
        fonts: dict[str, Font] = {}
        for n, p in enumerate(found):
            p.rotate = 0
            run.process_page(p)
            got = device.got
            page = Page(n, got.width, got.height)
            space = True
            items = [got]
            while items:
                x = items.pop(0)
                if isinstance(x, LTChar):
                    a, b, _c, d, _e, base = x.matrix
                    if abs(b) > 0.05 * abs(a) or not a:
                        continue
                    c = x.get_text()
                    font = fonts.get(x.fontname) or fonts.setdefault(x.fontname, Font.named(x.fontname))
                    if m := re.fullmatch(r"\(cid:(\d+)\)", c):
                        c = chr(int(m[1])) if font.math or m[1] == "136" else "\ufffd"
                    if c in SPACES and not (font.extension or font.math and c != " "):
                        space = True
                        continue
                    size = x.height  # of a letter's box, which is as high as the font is large
                    page.chars += _char(c, font, size, x.x0, x.x1, got.height - base, space)
                    space = False
                elif isinstance(x, LTImage):
                    if x.width > 8 and x.height > 8:
                        page.pictures.append(Box(x.x0, got.height - x.y1, x.x1, got.height - x.y0))
                elif isinstance(x, LTFigure):
                    items[:0] = list(x)
                elif isinstance(x, LTCurve):
                    fill = x.non_stroking_color
                    fill = fill if isinstance(fill, (tuple, list)) else (fill,)
                    if x.fill and not x.stroke and len(fill) in (1, 3) and all(isinstance(v, (int, float)) and v > 0.99 for v in fill):
                        continue
                    box = Box(x.x0, got.height - x.y1, x.x1, got.height - x.y0)
                    if isinstance(x, LTLine) and x.linewidth and min(box.w, box.h) < 0.1:
                        half = x.linewidth / 2
                        box = Box(box.x0, box.y0 - half, box.x1, box.y1 + half) if box.w > box.h else Box(box.x0 - half, box.y0, box.x1 + half, box.y1)
                    _sort_box(page, box)
                elif hasattr(x, "__iter__"):
                    items[:0] = list(x)
            page.chars = _accents(page.chars)
            _recognized(page)
            for note in resolve1(p.annots) or ():
                try:
                    a = resolve1(note)
                    if literal_name(a.get("Subtype")) == "Widget" and (made := _entry(a, got.height, resolve1, text_of, literal_name)):
                        page.entries.append(made)
                        continue
                    x0, y0, x1, y1 = (float(resolve1(v)) for v in resolve1(a["Rect"]))
                    act = resolve1(a.get("A")) or {}
                    box = Box(x0, got.height - y1, x1, got.height - y0)
                    if act.get("URI"):
                        page.links.append(Link(box, uri=text_of(act["URI"])))
                    elif isinstance(where := resolve1(act.get("D") or a.get("Dest")), bytes):
                        page.links.append(Link(box, name=text_of(where)))
                except Exception:  # noqa: BLE001 - one broken note is not worth the document
                    continue
            out.append(page)
            seen(n + 1, len(found))
        try:
            toc = [(level, title) for level, title, *_ in doc.get_outlines()]
        except Exception:  # noqa: BLE001 - there is none
            toc = []
        about = {k.lower(): text_of(v) for info in doc.info for k, v in info.items() if text_of(v)}
        numbers = {p.pageid: i for i, p in enumerate(found)}
        names = {}
        try:
            for name, to in _names(resolve1(resolve1(doc.catalog["Names"])["Dests"]), resolve1):
                to = resolve1(to)
                to = resolve1(to["D"]) if isinstance(to, dict) else to
                if to[0].objid in numbers and len(to) > 3:
                    i = numbers[to[0].objid]
                    names[text_of(name)] = (i, float(to[2] or 0), out[i].h - float(to[3] or 0))
        except Exception:  # noqa: BLE001
            pass
    return Pdf(out, toc, about, names)


def _entry(a: dict, high: float, resolve, text_of, literal) -> Entry | None:
    def get(key):  # a field inherits from the one around it
        at = a
        for _ in range(8):
            if at is None:
                return None
            if key in at:
                return resolve(at[key])
            at = resolve(at.get("Parent"))
        return None

    kind = get("FT")
    env = {"Tx": "text", "Btn": "check", "Ch": "choice"}.get(literal(kind) if kind else "")
    flags = int(get("Ff") or 0)
    if not env or env == "check" and flags & 1 << 16:  # a button to press
        return None
    x0, y0, x1, y1 = (float(resolve(v)) for v in resolve(a["Rect"]))
    names, at = [], a
    while at is not None and len(names) < 8:
        if "T" in at:
            names.insert(0, text_of(at["T"]))
        at = resolve(at.get("Parent"))
    choices = [text_of(resolve(c)[-1] if isinstance(resolve(c), list) else c) for c in get("Opt") or ()] if env == "choice" else []
    said = text_of(get("V")) if get("V") is not None else ""
    return Entry(
        Box(x0, high - y1, x1, high - y0), env, ".".join(names), text_of(get("TU")) if get("TU") else "", "" if env == "check" else said, choices,
        int(get("MaxLen") or 0), bool(flags & 1 << 12) and env == "text", bool(flags & 1 << 24) and env == "text", bool(flags & 2), env == "check" and said in ("Yes", "On", "1"),
    )  # fmt: skip


def _names(node: dict, resolve) -> list:
    out = []
    pairs = resolve(node.get("Names")) or []
    out += zip(pairs[::2], pairs[1::2])  # noqa: B905 - Python 3.8
    for kid in resolve(node.get("Kids")) or ():
        out += _names(resolve(kid), resolve)
    return out


# ───────────────────────────── cutting out ─────────────────────────────


def cut(path: Path, places: list[tuple[int, Box, Path]]) -> list[Path]:
    """Parts of pages as PDFs of their own, so that drawings stay drawings. Returns those that were made."""
    try:
        import pymupdf
    except ImportError:
        return _cut_by_poppler(path, places)
    made = []
    with pymupdf.open(path) as doc:
        for n, box, to in places:
            if doc[n].rotation:
                doc[n].remove_rotation()
            clip = pymupdf.Rect(box.x0, box.y0, box.x1, box.y1) & doc[n].rect
            with pymupdf.open() as new:
                page = new.new_page(width=clip.width, height=clip.height)
                page.show_pdf_page(page.rect, doc, n, clip=clip)
                to.parent.mkdir(parents=True, exist_ok=True)
                new.save(to, garbage=3, deflate=True)
            made.append(to)
    return made


def _cut_by_poppler(path: Path, places: list[tuple[int, Box, Path]]) -> list[Path]:
    import subprocess

    from .compiler import program, tool_env

    exe = program("pdftocairo")
    made = []
    for n, box, to in places if exe else ():
        to.parent.mkdir(parents=True, exist_ok=True)
        x, y, w, h = round(box.x0), round(box.y0), max(1, round(box.w)), max(1, round(box.h))
        args = [exe, "-pdf", "-f", str(n + 1), "-l", str(n + 1), "-x", str(x), "-y", str(y), "-W", str(w), "-H", str(h), "-paperw", str(w), "-paperh", str(h)]
        if subprocess.run([*args, str(path), str(to)], env=tool_env(), stdin=subprocess.DEVNULL, capture_output=True, timeout=60).returncode == 0:
            made.append(to)
    return made
