"""The pages of the Help menu."""

from __future__ import annotations

import html

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTextBrowser, QVBoxLayout

from opentex.core.compiler import which
from opentex.core.i18n import N, tr

from . import net
from .collab import MAX_FILE, MAX_GUESTS, PORT
from .theme import Colors

REPOSITORY = "https://www.github.com/SevenAteNein/OpenTeX"
FEEDBACK = "https://github.com/SevenAteNein/OpenTeX/issues/new"
WEBLATE = "https://hosted.weblate.org/engage/opentex/"
COWORKING = N("Troubleshooting co-working")

_TEX = N("""
<p>TeX is a typesetting program. You write plain text with commands in it, and TeX works out where every letter goes.
Donald Knuth began it in 1977 because he was unhappy with how his books looked in print. It is still the standard
for mathematics, and its line breaking is hard to beat.</p>
<p>LaTeX is a large set of commands on top of TeX, started by Leslie Lamport in the 1980s. You say what something <i>is</i>
(<tt>\\section{…}</tt>, <tt>\\begin{theorem}</tt>, <tt>\\cite{…}</tt>), and the document class decides how it looks. Numbering,
references, the table of contents, and the bibliography are kept up to date for you. Thousands of packages add the rest.</p>
<h3>In OpenTeX</h3>
<p>The popover under the sliders button offers <b>LaTeX</b> and <b>Plain TeX</b>, which is TeX with only Knuth's own small set
of commands. <b>TeX distribution</b> picks the program that does the work:</p>
<ul>
<li><b>pdfTeX</b>: the usual choice, and the fastest.</li>
<li><b>XeTeX</b> and <b>LuaTeX</b>: use the fonts installed on your computer and handle every script. LuaTeX can also be
programmed in Lua.</li>
<li><b>Tectonic</b>: a modern build of XeTeX that downloads the packages a document needs.</li>
</ul>
<p>If there is no TeX on your computer, OpenTeX sets one up: <a href="https://yihui.org/tinytex/">TinyTeX</a>, a small TeX Live
that fetches further packages when a document needs them. For all of them at once, install
<a href="https://tug.org/texlive/">TeX Live</a>,
<a href="https://tug.org/mactex/">MacTeX</a>, <a href="https://miktex.org/">MiKTeX</a> or
<a href="https://tectonic-typesetting.github.io/">Tectonic</a>.</p>
<p>To learn LaTeX: <a href="https://www.learnlatex.org/">learnlatex.org</a>.</p>
""")

_TEXMACS = N("""
<p>GNU TeXmacs is a free scientific word processor by Joris van der Hoeven and others. You see the finished page while
you write, formulas included, and still work with structure (sections, theorems, references) and not with fonts and sizes.</p>
<p>Despite its name it is neither TeX nor Emacs, though both inspired it. It has its own typesetting engine and its own
file format, <tt>.tm</tt>. It can also hold live sessions of mathematical software, and is extended in Scheme.</p>
<h3>In OpenTeX</h3>
<p>Choose <b>GNU TeXmacs</b> as the document format in the popover under the sliders button. OpenTeX has TeXmacs translate your
document into a new <tt>.tm</tt> file and leaves the original as it is. TeXmacs understands much of LaTeX but not every package, so read
the result through.</p>
<p>A <tt>.tm</tt> document has no source and preview side by side: the page itself is where you write. OpenTeX runs the
TeXmacs on your computer without a window of its own and shows you its page, so its keys work as they always do: <tt>$</tt> begins a formula,
<tt>\\alpha</tt> and Return give α, Tab goes through the variants of what is before the caret. The menus above the page are TeXmacs' own.</p>
<ul>
<li>A few dialogs, such as the one for fonts, exist only as windows of TeXmacs. For those, open the file in TeXmacs itself. When you save there, the page here follows.</li>
<li>Comments, linked scrolling, and the outline need a text source. While co-working, a <tt>.tm</tt> document cannot be
written together: the others keep the copy they got when they joined.</li>
</ul>
<p>{texmacs}</p>
""")

_TYPST = N("""
<p>Typst is a young typesetting system, made in Berlin and first released to the public in 2023. Like LaTeX it turns plain text into carefully set
pages. Its markup is lighter, its error messages are plainer, and it usually compiles in a fraction of a second. The
compiler is open source.</p>
<table cellpadding="4">
<tr><td><b>LaTeX</b></td><td><b>Typst</b></td></tr>
<tr><td><tt>\\section{Model}</tt></td><td><tt>= Model</tt></td></tr>
<tr><td><tt>\\emph{word}</tt>, <tt>\\textbf{word}</tt></td><td><tt>_word_</tt>, <tt>*word*</tt></td></tr>
<tr><td><tt>$\\frac{a}{b}$</tt></td><td><tt>$a/b$</tt></td></tr>
<tr><td><tt>\\cite{knuth}</tt></td><td><tt>@knuth</tt></td></tr>
<tr><td><tt>% comment</tt></td><td><tt>// comment</tt></td></tr>
</table>
<p>It is not TeX: LaTeX packages do not work in it, and many journals only accept LaTeX.</p>
<h3>In OpenTeX</h3>
<p>Choose <b>Typst</b> as the document format in the popover under the sliders button. If <a href="https://pandoc.org/">Pandoc</a> is installed,
your document is translated into a new <tt>.typ</tt> file, and the original stays as it is. Text, sections, formulas, and
citations usually survive; drawings (TikZ) and your own macros often do not. Typst downloads the packages a document
imports from <tt>@preview</tt> when it needs them.</p>
<p>{typst}</p>
<p>To learn Typst: <a href="https://typst.app/docs/tutorial/">the official tutorial</a>.</p>
""")

_COWORKING = N("""
<p><b>On this computer:</b> {iroh}</p>
<h3>Computers that cannot share “anywhere”</h3>
<p>That option uses <a href="https://www.iroh.computer/">iroh</a>, whose makers do not publish it for
<b>Windows on ARM</b> and <b>32-bit systems</b>. OpenTeX works there, but can only share and join over
Tailscale or within a local network. The host has to choose one of those addresses, too: an “anywhere” invitation cannot be
opened on such a computer.</p>
<h3>“The host cannot be reached”</h3>
<ul>
<li>Is the host still sharing? The host can go on with the last session, and the invitation stays the same. “Stop co-working” ends it for good.</li>
<li>Was the whole invitation copied? It is about 100 characters long. Only the <tt>opentex://</tt> at its start can be left out.</li>
<li>Do both sides have OpenTeX 0.5.0 or newer?</li>
<li>Some company, school, and hotel networks block what iroh needs. Try another network, such as a phone's hotspot.</li>
</ul>
<h3>“No relay answered”</h3>
<p>The host needs the internet to get an address. If you entered a relay of your own under Settings → Co-working, check it, or
empty the field to use the public ones.</p>
<h3>It works, but slowly</h3>
<p>The co-working column says how you are connected. “Connected through a relay” means that the two networks do not allow a
direct connection, so the encrypted data takes a detour. A VPN or a strict firewall is the usual reason.</p>
<h3>“Tailscale only” and “This network only”</h3>
<p>Here the guest connects straight to the host, so the host's firewall has to let TCP port {port} in (or the next free one: it
stands in the invitation). On NixOS, that is <tt>networking.firewall</tt>. Both need to be on the same network or tailnet. OpenTeX does not encrypt
these connections: Tailscale does, a local network does not.</p>
<h3>What to expect</h3>
<ul>
<li>Up to {guests} guests at a time, and files of up to {size} MB each.</li>
<li>Files that somebody renames or deletes are renamed or deleted for everybody. Undo can also step back through the others' edits.</li>
<li>Shell escape and R code are off while you co-work, so documents that need them compile differently.</li>
<li>Everybody compiles on their own computer: a missing package or font is missing only there.</li>
<li>The people you share with can see your IP address. Relays see it too, but never your text.</li>
</ul>
""")

TOPICS = {COWORKING: _COWORKING, N("What is TeX and LaTeX?"): _TEX, N("What is GNU TeXmacs?"): _TEXMACS, N("What is Typst?"): _TYPST}


def _found(tool: str, name: str, site: str) -> str:
    path = which(tool)
    if path:
        return tr("<b>On this computer:</b> {name} was found at <tt>{path}</tt>.", name=name, path=html.escape(path))
    return tr("<b>On this computer:</b> {name} was not found. It is free: <a href='https://{site}'>{site}</a>.", name=name, site=site)


def page(topic: str) -> str:
    """The page's HTML, with what is true of this computer filled in."""
    iroh = tr("iroh is installed, so you can share and join from anywhere.")
    if not net.available():
        iroh = tr("iroh is not installed, so you can only share and join over Tailscale or within a local network.")
    fill = {
        "{iroh}": lambda: iroh,
        "{port}": lambda: str(PORT),
        "{guests}": lambda: str(MAX_GUESTS),
        "{size}": lambda: str(MAX_FILE // 1024**2),
        "{typst}": lambda: _found("typst", "Typst", "typst.app/open-source") + "<br>" + _found("pandoc", "Pandoc", "pandoc.org"),
        "{texmacs}": lambda: _found("texmacs", "GNU TeXmacs", "www.texmacs.org"),
    }
    text = tr(TOPICS[topic])
    for mark, value in fill.items():
        if mark in text:
            text = text.replace(mark, value())
    return text


class HelpDialog(QDialog):
    def __init__(self, topic: str, colours: Colors, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr(topic))
        self.resize(620, 640)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)
        self.view.document().setDocumentMargin(12)
        self.view.document().setDefaultStyleSheet(
            f"a {{ color: {colours.accent}; }} p, li {{ margin-bottom: 6px; }} h2, h3 {{ margin-top: 12px; }}"
        )
        self.view.setHtml(f"<h2>{tr(topic)}</h2>{page(topic)}")
        lay.addWidget(self.view)
        box = QDialogButtonBox(QDialogButtonBox.Close)
        box.rejected.connect(self.reject)
        lay.addWidget(box)
