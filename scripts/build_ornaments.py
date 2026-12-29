"""The pictures of the ornaments in the Asset wizard: data/ornaments.json, from the fonts and drawings of LaTeX's packages.

    python scripts/build_ornaments.py

Needs TeX with adforn, fourier-orns, pifont, and pgfornament (texlive-fonts-extra), and PyMuPDF. Each entry has the code,
the package, the group, a size, and an outline as an SVG path, so that nobody needs the fonts to see it."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

import pymupdf

OUT = Path(__file__).resolve().parents[1] / "src" / "opentex" / "data" / "ornaments.json"

FOURIER = """aldineleft aldineright aldine aldinesmall floweroneleft floweroneright leafNE leafNW leafSE leafSW leafright leafleft
 decofourright decofourleft decothreeright decothreeleft decoone decotwo decosix starredbullet lefthand righthand
 oldpilcrowone oldpilcrowtwo oldpilcrowthree oldpilcrowfour oldpilcrowfive oldpilcrowsix noway warning caution bomb""".split()


def wanted() -> list[tuple[str, str, str]]:
    """(group, code, package)"""
    adf = Path(subprocess.run(["kpsewhich", "adforn.sty"], capture_output=True, text=True, check=True).stdout.strip()).read_text(encoding="latin-1")
    out = []
    for name, n in re.findall(r"\\newcommand\*\{\\(adf[a-zA-Z]+)\}\{\\adforn\{(\d+)\}\}", adf):
        group = "flourish" if "flourish" in name or "waves" in name else "leaf" if "leaf" in name or "flower" in name else "sign"
        out.append((group, f"\\{name}", "adforn"))
        assert n
    for name in FOURIER:
        group = "leaf" if re.match("aldine|flower|leaf", name) else "flourish" if name.startswith("deco") else "sign"
        out.append((group, f"\\{name}", "fourier-orns"))
    for n in [*range(33, 127), *range(161, 240), *range(241, 255)]:
        if n not in range(172, 192) and n not in range(192, 212):  # digits in circles
            out.append(("leaf" if n in (102, 103, 166, 167) else "dingbat", f"\\ding{{{n}}}", "pifont"))
    out += [(_drawing(n), f"\\pgfornament[width=3cm]{{{n}}}", "pgfornament") for n in range(1, 197)]
    return out


def _drawing(n: int) -> str:
    if n in (*range(45, 50), *range(55, 61), *range(68, 77), *range(80, 90), 101):
        return "break"
    if n in (*range(33, 43), 53, 54, *range(61, 65), 131, 132, 194, 195):
        return "corner"
    return "ornament" if n < 90 else "picture"


def outline(svg: str) -> tuple[str, float, float]:
    """All shapes of a page in one path, with its upper left corner at 0, 0"""
    shapes = dict(re.findall(r'<path id="([^"]+)" d="([^"]*)"', svg))
    parts = []
    for tag in re.findall(r"<(?:use|path)\b[^>]*>", svg[svg.rfind("</defs>") + 1 :] if "</defs>" in svg else svg):
        m = re.search(r'transform="matrix\(([^)]*)\)"', tag)
        t = [float(x) for x in re.split(r"[ ,]+", m[1])] if m else [1, 0, 0, 1, 0, 0]
        use = re.search(r'href="#([^"]+)"', tag)
        d = shapes.get(use[1], "") if use else (re.search(r' d="([^"]*)"', tag) or ["", ""])[1]
        if d and 'fill="#ffffff"' not in tag:
            parts.append(_moved(d, t))
    points = [p for part in parts for _, ps in part for p in ps]
    if not points:
        return "", 0, 0
    x0, y0 = min(p[0] for p in points), min(p[1] for p in points)
    w, h = max(p[0] for p in points) - x0, max(p[1] for p in points) - y0
    k = 1000 / max(w, h)
    say = lambda v: str(round(v * k))  # noqa: E731
    d = "".join(op + " ".join(f"{say(x - x0)} {say(y - y0)}" for x, y in ps) for part in parts for op, ps in part)
    return d, round(w * k), round(h * k)


def _moved(d: str, t: list[float]) -> list[tuple[str, list[tuple[float, float]]]]:
    out, at = [], (0.0, 0.0)
    put = lambda x, y: (t[0] * x + t[2] * y + t[4], t[1] * x + t[3] * y + t[5])  # noqa: E731
    for op, args in re.findall(r"([MLHVCQZz])([^MLHVCQZz]*)", d):
        n = [float(x) for x in re.findall(r"-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?", args)]
        if op in "Zz":
            out.append(("Z", []))
        elif op == "H":
            for x in n:
                at = (x, at[1])
                out.append(("L", [put(*at)]))
        elif op == "V":
            for y in n:
                at = (at[0], y)
                out.append(("L", [put(*at)]))
        else:
            size = {"M": 1, "L": 1, "Q": 2, "C": 3}[op]
            pairs = list(zip(n[::2], n[1::2]))  # noqa: B905 - Python 3.8
            for i in range(0, len(pairs), size):
                out.append(("L" if op == "M" and i else op, [put(*p) for p in pairs[i : i + size]]))
            at = pairs[-1]
    return out


def main() -> None:
    all_ = wanted()
    tex = "\\documentclass{article}\\usepackage[paperwidth=6in,paperheight=6in,margin=1in]{geometry}\\pagestyle{empty}\\parindent0pt\n"
    tex += "\\usepackage{adforn,fourier-orns,pifont,pgfornament}\\begin{document}\n"
    tex += "\\newpage\n".join(f"\\mbox{{}}\\fontsize{{72}}{{72}}\\selectfont {code}\n" for _, code, _ in all_)
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "o.tex").write_text(tex + "\\end{document}\n")
        subprocess.run(["pdflatex", "-interaction=batchmode", "o.tex"], cwd=tmp, capture_output=True, timeout=300)
        doc = pymupdf.open(Path(tmp) / "o.pdf")
        assert len(doc) == len(all_), (len(doc), len(all_))
        out = []
        for (group, code, package), page in zip(all_, doc):  # noqa: B905 - Python 3.8
            d, w, h = outline(page.get_svg_image(text_as_path=1))
            if d:
                out.append({"group": group, "code": code, "package": package, "w": w, "h": h, "d": d})
            else:
                print("nothing to see of", code)
    OUT.write_text("[\n" + ",\n".join(json.dumps(o, separators=(",", ":")) for o in out) + "\n]\n")
    print(f"{len(out)} ornaments, {OUT.stat().st_size >> 10} KB")


if __name__ == "__main__":
    main()
