"""What the formats, engines, and citation tools are, in a few words, and where there is more."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QHelpEvent, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QApplication

from opentex.core.i18n import N, tr

from .theme import Colors

ABOUT = {
    "latex": (
        N("LaTeX is the most widely used way to write TeX: you say what something is, and a document class decides how it looks. "
          "Most journals and universities expect it."),
        "https://www.latex-project.org/",
    ),
    "amslatex": (
        N("AMS-LaTeX is LaTeX with the document classes and formulas of the American Mathematical Society. It suits mathematical papers and "
          "books."),
        "https://www.ams.org/arc/resources/amslatex-about.html",
    ),
    "revtex": (
        N("REVTeX is LaTeX with the document class of the American Physical Society. The Physical Review and AIP journals expect it. Its "
          "bibliography needs BibTeX."),
        "https://journals.aps.org/revtex",
    ),
    "context": (
        N("ConTeXt is a complete typesetting system on top of TeX, with a consistent set of commands and close control of the design. LaTeX "
          "packages do not work in it."),
        "https://wiki.contextgarden.net/",
    ),
    "etex": (
        N("e-TeX is TeX with additions that LaTeX relies on today. It writes a DVI file, which is then turned into the PDF: the way for "
          "documents from before pdfTeX."),
        "https://ctan.org/pkg/etex",
    ),
    "omega": (
        N("Omega was the first TeX for Unicode and for scripts that run in other directions. It lives on as Aleph, which is what runs here. "
          "It is only for documents in Plain TeX, as LaTeX has outgrown it."),
        "https://ctan.org/pkg/aleph",
    ),
    "plain": (
        N("Plain TeX is TeX with only Donald Knuth’s own small set of commands. It suits those who want to decide everything themselves."),
        "https://ctan.org/pkg/plain",
    ),
    "typst": (
        N("Typst is a younger typesetting system with a lighter markup and very quick compiles. It is not TeX, so LaTeX packages do not "
          "work in it."),
        "https://typst.app/open-source/",
    ),
    "texmacs": (
        N("GNU TeXmacs is a word processor for science: you write on the finished page, formulas included. It has a format of its own."),
        "https://www.texmacs.org/",
    ),
    "pdflatex": (
        N("pdfTeX turns TeX straight into a PDF. It is the quickest and the usual choice, and what most journals and arXiv expect. It uses the "
          "fonts that come with TeX."),
        "https://www.tug.org/applications/pdftex/",
    ),
    "xelatex": (
        N("XeTeX is TeX for Unicode and for the fonts installed on your computer. It suits texts in several scripts, and typefaces of "
          "your own choice."),
        "https://tug.org/xetex/",
    ),
    "lualatex": (
        N("LuaTeX does what XeTeX does and can also be programmed in Lua. It is the most flexible one, and often the slowest."),
        "https://www.luatex.org/",
    ),
    "tectonic": (
        N("Tectonic is a modern build of XeTeX in a single program. It downloads the packages a document needs and repeats its runs by itself."),
        "https://tectonic-typesetting.github.io/",
    ),
    "auto": (
        N("The citation engine sorts your sources and builds the bibliography. With “automatic”, the document decides: biber "
          "or BibTeX for biblatex, whichever it asks for, and BibTeX for everything else."),
        "https://www.overleaf.com/learn/latex/Bibliography_management_in_LaTeX",
    ),
    "biber": (
        N("biber makes the bibliography for the package biblatex. It understands Unicode and sorts by the rules of many languages."),
        "https://ctan.org/pkg/biber",
    ),
    "bibtex": (
        N("BibTeX is the classic way to make a bibliography from a .bib file. Many journals supply a style (.bst) for it."),
        "https://ctan.org/pkg/bibtex",
    ),
    "none": (N("No program is run for the bibliography: for documents without one, or with one written by hand."), "https://ctan.org/topic/bibliography"),
}  # fmt: skip


def about(key: str) -> tuple[str, str]:
    """The words, and the address of a page with more."""
    text, page = ABOUT[key]
    return tr(text), page


def host(page: str) -> str:
    return re.sub(r"^www\.", "", urlsplit(page).hostname or "")


class InfoDot(QAbstractButton):
    """A small i in a circle: hovering explains what is selected beside it, and a click leads to more."""

    def __init__(self, name: str, colours: Colors, key):
        super().__init__()
        self.c, self.key = colours, key
        self.setFixedSize(16, 16)
        self.setAccessibleName(tr("About: {what}", what=name))
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(about(self.key())[1])))

    def event(self, ev) -> bool:
        if ev.type() == ev.Type.HoverEnter:
            self.update()
        return super().event(ev)

    def tip_at(self, _at):
        text, page = about(self.key())
        more = tr("Click for more: {site}", site=host(page))
        return f"<qt>{text}<br><span style='color:{self.c.muted}'>{more}</span></qt>", self.rect()

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        colour = QColor(self.c.text if self.underMouse() or self.hasFocus() else self.c.muted)
        p.setPen(QPen(colour, 1.2))
        p.drawEllipse(QRectF(1.5, 1.5, 13, 13))
        p.setPen(QPen(colour, 1.5, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(8, 7.6), QPointF(8, 11))
        p.drawPoint(QPointF(8, 5))


class Explain(InfoDot):
    """The same with a text of its own: hovering shows it, and so does a click."""

    def __init__(self, name: str, colours: Colors, text: str):
        super().__init__(name, colours, lambda: "")
        self.text = text
        self.setAccessibleDescription(re.sub(r"<[^>]+>", " ", text))
        self.setCursor(Qt.WhatsThisCursor)
        self.clicked.disconnect()
        self.clicked.connect(self._show)

    def tip_at(self, _at):
        return f"<qt>{self.text}</qt>", self.rect()

    def _show(self) -> None:
        middle = self.rect().center()
        QApplication.sendEvent(self, QHelpEvent(QEvent.ToolTip, middle, self.mapToGlobal(middle)))
