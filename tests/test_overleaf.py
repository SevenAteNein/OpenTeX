import io

import pytest

from opentex.core import overleaf

SOURCE = r"""\documentclass{article}
\usepackage{amsmath, house}  % \usepackage{notthis}
\begin{filecontents}{own.bib}
\input{inside}
\end{filecontents}
\begin{document}
A &amp; B \includegraphics[width=3cm]{pic} \includegraphics{example-image-a} \input{part}
\bibliography{own}
\end{document}
"""
PAGE = f"""<h1 class="h2">Tom &amp; Ada’s Paper</h1>
<a href="/project/new/template/7?id=1&amp;latexEngine=xelatex&amp;mainFile=paper.tex&amp;templateName=X">Open</a>
<div class="t"><div><b>Author:</b></div><div>Ada</div></div>
<div><div><b>Abstract:</b></div><div class="x"><p>Short.</p></div></div>
<pre class="p"><code>{SOURCE.replace("<", "&lt;")}</code></pre>"""
LINK = "https://www.overleaf.com/latex/templates/some-paper/abcdefghijkl"


@pytest.mark.parametrize("link", [LINK, LINK + "/", LINK + ".pdf", LINK[8:], LINK.replace("www", "de") + "?x=1", f"  {LINK}#a "])
def test_links(link):
    assert overleaf.address(link) == LINK


@pytest.mark.parametrize(
    "link",
    ["", "paper", "https://overleaf.com.evil.org/latex/templates/a/abcdefghijkl", "https://www.overleaf.com/project/123",
     "file:///latex/templates/a/abcdefghijkl", "https://evil.org/?https://www.overleaf.com/latex/templates/a/abcdefghijkl"],
)  # fmt: skip
def test_other_links(link):
    with pytest.raises(overleaf.OverleafError) as e:
        overleaf.address(link)
    assert e.value.what == "link"


def test_page():
    f = overleaf.read(PAGE, LINK)
    assert (f.name, f.main, f.engine, f.author, f.about) == ("Tom & Ada’s Paper", "paper.tex", "xelatex", "Ada", "Short.")
    assert "A & B" in f.text and f.text.startswith("\\documentclass")
    assert f.missing == ["house.sty", "pic", "part.tex"]
    odd = overleaf.read(PAGE.replace("mainFile=paper.tex", "mainFile=../../x.tex"), LINK)
    assert odd.main == "main.tex"
    with pytest.raises(overleaf.OverleafError):
        overleaf.read("<h1>Nothing</h1>", LINK)


class _Answer(io.BytesIO):
    def __init__(self, data, url):
        super().__init__(data)
        self.url = url

    def geturl(self):
        return self.url


def test_get(monkeypatch, tmp_path):
    monkeypatch.setattr(overleaf, "fetch", lambda url, *_: _Answer(b"%PDF-1.5" if url.endswith(".pdf") else PAGE.encode(), url))
    found = overleaf.get(LINK)
    found.write(tmp_path)
    assert (tmp_path / "paper.tex").read_text(encoding="utf-8") == found.text and (tmp_path / "paper.pdf").is_file()

    def broken(url, *_):
        raise OSError("no network")

    monkeypatch.setattr(overleaf, "fetch", broken)
    with pytest.raises(overleaf.OverleafError) as e:
        overleaf.get(LINK)
    assert e.value.what == "offline"
