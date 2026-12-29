"""The Asset wizard as the tablet app asks for it: core/asset_desk.py"""

import json

import pytest

from opentex.core.asset_desk import desk, start

TEX = r"""\documentclass{article}
\begin{document}
\begin{figure}[tb]
  \includegraphics[width=5cm]{a}
  \caption{One}
\end{figure}

Once \ding{167}.

\begin{tabular}{lr}
  a & 5\% \\
  b & 2
\end{tabular}
\end{document}
"""


def ask(text, **q):
    out = desk({"text": text, "dialect": "latex", **q})
    return json.loads(json.dumps(out))  # plain data


def test_looking():
    out = ask(TEX, kind="figure")
    assert out["n"] is None and [(i["title"], i["line"]) for i in out["items"]] == [("One", 3)] and out["text"] == TEX and "shown" not in out
    out = ask(TEX, caret=TEX.index("5cm"))
    assert out["kind"] == "figure" and out["shown"]["width"] == "5cm" and out["shown"]["place"] == "float" and out["packages"] == ["graphicx"]
    out = ask(TEX, n=2)
    assert out["shown"]["rows"][0][1]["text"] == "5\\%" and out["shown"]["columns"] == ["l", "r"] and out["shown"]["style"] == "none"
    assert ask(TEX, n=1)["items"][0]["code"] == "\\ding{167}"


@pytest.mark.parametrize(
    "n,do,old,new",
    [
        (0, ["caption", "Two"], "{One}", "{Two}"),
        (0, ["width", "0.5\\linewidth"], "width=5cm", "width=0.5\\linewidth"),
        (0, ["place", "here", ""], "[tb]", "[H]"),
        (0, ["option", "angle", "90"], "width=5cm", "width=5cm,angle=90"),
        (0, ["trim", ["1", "", "", "2"]], "width=5cm", "width=5cm,trim=1 0 0 2,clip"),
        (1, ["code", "\\ding{42}"], "\\ding{167}", "\\ding{42}"),
        (1, ["letter", TEX.index("Once") + 2], "Once", "\\lettrine{O}{nce}"),
        (2, ["cell", 1, 1, "7"], "b & 2", "b & 7"),
    ],
)
def test_one_change(n, do, old, new):
    assert ask(TEX, n=n, do=do)["text"] == TEX.replace(old, new)


def test_a_new_table_until_it_is_there():
    text = start("table", "latex")
    for do in (["cell", 0, 0, "Name"], ["grid", 0, 1, "merge"], ["grid", 0, 0, "row-"], ["put", 2, 0], ["caption", "T"]):
        text = ask(text, n=0, do=do)["text"]
    out = ask(text, n=0)
    assert out["items"][0]["within"] == [[[2, 0]]] and out["shown"]["rows"][1][1]["span"] == 2 and out["shown"]["caption"] == "T"
    inner = ask(text, n=0, path=[[2, 0]], do=["cell", 1, 1, "deep"])
    assert inner["shown"]["path"] == [[2, 0]] and inner["shown"]["rows"][1][1]["text"] == "deep"
    assert ask(inner["text"], n=0, do=["paste", 0, 0, "a\tb\nc\td"])["shown"]["rows"][0][0]["text"] == "a"
    assert "tabular" not in ask(text, n=0, do=["remove"])["text"]


def test_typst():
    text = start("figure", "typst", ["a.png"])
    text = ask(text, dialect="typst", n=0, do=["beside", "b.png"])["text"]
    text = ask(text, dialect="typst", n=0, do=["each", True])["text"]
    out = ask(text, dialect="typst", n=0, which=1, do=["own", "Right"])
    assert out["shown"]["own"] == "Right" and out["shown"]["images"] == ["a.png", "b.png"] and not out["spread"]
    out = ask("Once upon.\n", dialect="typst", do=["letter", 3])
    assert out["imports"] == ['#import "@preview/droplet:0.3.1": dropcap\n'] and out["shown"]["env"] == "lettrine"
