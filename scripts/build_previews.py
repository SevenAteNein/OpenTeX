"""Render each built-in template's first page to data/templates/<id>/preview.png.

Run after changing a template (needs TeX and PyMuPDF):

    python scripts/build_previews.py            # every template
    python scripts/build_previews.py cv thesis  # only these

The image is the plain page; the app rounds its corners when it draws it.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pymupdf  # noqa: E402

from opentex.core.compiler import compile_project  # noqa: E402
from opentex.core.project import create_project  # noqa: E402
from opentex.core.templates import list_templates  # noqa: E402

WIDTH = 480  # pixels; cards show previews at up to 240 logical pixels (2x)
TEMPLATES = ROOT / "src" / "opentex" / "data" / "templates"


def main(ids: list[str]) -> int:
    failed = []
    with tempfile.TemporaryDirectory() as tmp:
        for t in list_templates():
            if ids and t.id not in ids:
                continue
            project = create_project(tmp, t.id, t.id)
            result = compile_project(project)
            if not result.pdf:
                failed.append(t.id)
                print(f"{t.id}: no PDF ({result.message})")
                continue
            page = pymupdf.open(result.pdf)[0]
            zoom = WIDTH / page.rect.width
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            out = TEMPLATES / t.id / "preview.png"
            pix.save(out)
            print(f"{t.id}: {pix.width}x{pix.height}, {out.stat().st_size // 1024} KB")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
