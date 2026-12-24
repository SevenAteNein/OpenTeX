import pytest

from opentex.core import packages


def test_what_ctan_says():
    assert packages.find("amsmath").caption.startswith("AMS")
    assert packages.find("tikz").page == "https://ctan.org/pkg/pgf"
    assert "font encodings" in packages.find("fontenc").caption  # its own words, not those of the bundle it is in
    assert packages.find("no-such-package") is None


@pytest.mark.parametrize(
    "line,at,name",
    [
        (r"\usepackage{amsmath}", 14, "amsmath"),
        (r"\usepackage[a4paper, margin=2cm]{geometry}", 36, "geometry"),
        (r"\usepackage{amsmath, tikz}", 23, "tikz"),
        (r"\documentclass[11pt]{article}", 23, "article"),
        (r"\usepackage{amsmath}", 4, None),
        (r"% \usepackage{amsmath}", 16, None),
        (r"50\% \usepackage{amsmath}", 20, "amsmath"),
        (r"\section{amsmath}", 12, None),
    ],
)
def test_loaded_at(line, at, name):
    found = packages.loaded_at(line, at)
    assert (found and found[0]) == name
    if found:
        assert line[found[1] : found[2]] == name
