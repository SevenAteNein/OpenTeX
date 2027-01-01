"""Forms and their fields: core/fields.py, and their tab in the Asset wizard"""

import shutil
import subprocess

import pytest

from opentex.core import assets, fields
from opentex.core.asset_desk import desk, field
from opentex.core.assets import apply

TEXT = r"""\begin{document}
% \TextField{no}
\TextField[name=full,width=7cm,maxlen=8,comb,required]{Full name: } and \CheckBox[name=ok]{I agree}
\ChoiceMenu[combo,name=state,default=Utah]{State: }{Texas,Utah}
Name: \underline{\hspace{6cm}} Date: \underline{\hspace*{1.8in}} An \underline{underlined} word.
$\square$ Yes \quad $\square$ No
"""


def test_what_is_found():
    its = fields.find(TEXT)
    assert [(a.env, fields.title(TEXT, a)) for a in its] == [
        ("text", "Full name"), ("check", "I agree"), ("choice", "State"), ("blank", "Name"), ("blank", "Date"), ("tick", "Yes"), ("tick", "No"),
    ]  # fmt: skip
    v = fields.values(TEXT, its[0])
    assert v["name"] == "full" and v["width"] == "7cm" and v["most"] == "8" and v["boxes"] and v["required"] and not v["height"]
    assert fields.values(TEXT, its[2])["choices"] == "Texas, Utah" and fields.values(TEXT, its[4]) == {"width": "1.8in", "label": ""}
    assert assets.packages(TEXT)[-3:] == ["hyperref", "form", "amssymb"]
    assert [a.kind for a in assets.find_assets(TEXT)] == ["field"] * 7


@pytest.mark.parametrize(
    "n,key,value,old,new",
    [
        (0, "width", "5cm", "width=7cm", "width=5cm"), (0, "required", False, ",required", ""), (0, "most", 0, ",maxlen=8,comb", ""), (0, "label", "Name:", "Full name: ", "Name:"),
        (1, "on", True, "name=ok", "name=ok,checked"), (1, "about", "Say yes, please", "name=ok", "name=ok,altname={Say yes, please}"),
        (2, "choices", "Ohio, Iowa", "Texas,Utah", "Ohio,Iowa"), (3, "width", "4cm", "\\hspace{6cm}", "\\hspace{4cm}"),
    ],
)  # fmt: skip
def test_one_thing_at_a_time(n, key, value, old, new):
    assert apply(TEXT, fields.change(TEXT, fields.find(TEXT)[n], key, value)) == TEXT.replace(old, new)


@pytest.mark.parametrize("dialect", ["latex", "typst"])
def test_what_is_made_is_known_again(dialect):
    given = {"label": "Größe", "width": "5cm", "count": 6, "choices": "a,b", "most": 4, "boxes": True}
    for env in fields.envs(dialect):
        code = fields.make(env, given, dialect)
        (a,) = fields.find(f"x {code} y", dialect)
        v = fields.values(f"x {code} y", a)
        assert a.env == env and all(str(v[k]).replace(" ", "") == str(given[k]) for k in v if k in given and v[k] and (env, k) != ("check", "width"))
    assert fields.name_of("Größe:") == "groe"
    assert fields.name_of("Name", {"name"}) == "name-2"


def test_the_desk():
    out = desk({"text": TEXT, "dialect": "latex", "kind": "field", "n": 0})
    assert out["shown"]["env"] == "text" and out["shown"]["values"]["name"] == "full" and len(out["items"]) == 7
    assert "width=3cm" in desk({"text": TEXT, "dialect": "latex", "n": 0, "do": ["field", "width", "3cm"]})["text"]
    assert field("blank", {"width": "3cm"}, "latex") == "\\underline{\\hspace{3cm}}"


@pytest.mark.skipif(not shutil.which("pdflatex"), reason="TeX is not installed")
def test_a_pdf_viewer_sees_the_fields(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    codes = [fields.make(env, {"label": env, "name": env, "choices": "a,b", "most": 5, "boxes": True, "width": "4cm"}) for env in fields.envs("latex")]
    source = f"\\documentclass{{article}}\\usepackage{{amssymb}}\\usepackage{{hyperref}}\n{fields.FORM}\n\\begin{{document}}" + "\n\n".join(codes) + "\\end{document}"
    (tmp_path / "f.tex").write_text(source)
    done = subprocess.run(["pdflatex", "-interaction=nonstopmode", "f.tex"], cwd=tmp_path, capture_output=True)
    assert b"\n!" not in done.stdout
    with pymupdf.open(tmp_path / "f.pdf") as doc:
        assert [(w.field_name, w.field_type_string) for w in doc[0].widgets()] == [("text", "Text"), ("check", "CheckBox"), ("choice", "ComboBox")]


pytest.importorskip("PySide6")

from test_asset_wizard import _open, _write, window  # noqa: E402, F401


def test_the_tab(window):  # noqa: F811
    ed, z = _open(window, "Before")
    z.tabs.setCurrentIndex(3)
    _write(z.q["label"], "Full name")
    z.q["most"].setValue(9)
    assert z.q["boxes"].isVisible() and not z.q["choices"].isVisible()
    z.q["boxes"].box.setChecked(True)
    z.b_ok.click()
    text = ed.text()
    assert "\\TextField[name=full-name,width=4cm,maxlen=9,comb,bordercolor={0.6 0.6 0.6}]{Full name: }" in text
    assert fields.FORM in text  # another file of the project loads hyperref already
    assert text.index(fields.FORM) < text.index("\\begin{document}")
    assert z.asset.env == "text"
    _write(z.q["width"], "50 %")
    assert "width=0.5\\linewidth" in ed.text()
    z.q["required"].box.setChecked(True)
    assert "required" in ed.text()
    z.list.setCurrentRow(0)
    assert z.q["label"].text() == "" and z.q["most"].value() == 0
    z.sort.setCurrentIndex(z.sort.findData("blank"))
    z._fill()
    assert z.q["width"].isVisible() and not z.q["label"].isVisible()
    _write(z.q["width"], "6 cm")
    z.b_ok.click()
    assert "\\underline{\\hspace{6cm}}" in ed.text()
