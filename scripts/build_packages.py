"""Make data/packages.json.gz: what each LaTeX package and class is, in CTAN's words.

    python scripts/build_packages.py /usr/local/texlive/2026/tlpkg/texlive.tlpdb

TeX Live's package list has CTAN's descriptions and says which package a .sty file is from. Files that have an entry
of their own on CTAN although they come in a bundle (graphicx, fontenc, …) get that one, which needs the internet.
"""

from __future__ import annotations

import gzip
import html
import json
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

OUT = Path(__file__).parent.parent / "src/opentex/data/packages.json.gz"
API = "https://ctan.org/json/2.0/"
LONGEST = 460


def get(path: str):
    with urllib.request.urlopen(urllib.request.Request(API + path, headers={"User-Agent": "OpenTeX"}), timeout=40) as r:
        return json.load(r)


def short(text: str) -> str:
    """Whole sentences, as many as fit."""
    text = " ".join(text.split())
    if len(text) <= LONGEST:
        return text
    cut = max(text.rfind(end, 0, LONGEST) for end in (". ", "! ", "? "))
    return text[: cut + 1] if cut > 120 else text[: text.rfind(" ", 0, LONGEST)] + " …"


def plain(markup: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</(p|li)>", " ", markup)))


def main(tlpdb: str) -> None:
    about, files = {}, {}
    for block in Path(tlpdb).read_text(encoding="utf-8", errors="replace").split("\n\n"):
        name = re.match(r"name (\S+)", block)
        found = set(re.findall(r"^ \S*/([\w@.+-]+)\.(?:sty|cls)(?: |$)", block, re.M))
        if not name or "." in name[1] or name[1].endswith("-dev") or not found:
            continue
        one = lambda key, b=block: " ".join(re.findall(rf"^{key} (.*)$", b, re.M))  # noqa: E731
        about[name[1]] = [one("shortdesc"), short(one("longdesc")), one("catalogue").split(" ")[0] or name[1]]
        for f in found:
            files.setdefault(f, []).append(name[1])
    of = {f: f if f in names else names[0] for f, names in files.items()}
    known = {p["key"] for p in get("packages")}
    own = sorted(f for f, name in of.items() if f != name and f in known and about[name][2] != f)
    print(len(about), "packages,", len(of), "files,", len(own), "with an entry of their own")

    def fetch(key: str):
        time.sleep(0.2)
        try:
            d = get(f"pkg/{key}")
        except OSError as e:
            print(key, e)
            return key, None
        text = next((x["text"] for x in d.get("descriptions") or [] if isinstance(x, dict) and x.get("language") in (None, "en")), "")
        return key, [d.get("caption") or "", short(plain(text)), key]

    with ThreadPoolExecutor(4) as pool:
        for key, entry in pool.map(fetch, own):
            if entry:
                about[key], of[key] = entry, key
    data = {"about": dict(sorted(about.items())), "files": {f: n for f, n in sorted(of.items()) if f != n}}
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    OUT.write_bytes(gzip.compress(raw, 9, mtime=0))
    print(OUT, OUT.stat().st_size)


if __name__ == "__main__":
    main(sys.argv[1])
