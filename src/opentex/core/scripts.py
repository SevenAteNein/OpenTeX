"""The user's own bash scripts, run around a compile on Linux, BSD, and macOS.

They live in one folder per user (``scripts`` in the config directory), never in
a project, so opening somebody's project cannot bring a script along:

* ``pre-*.sh``   run before every compile of a project that permits scripts,
* ``post-*.sh``  run after it.

They start in the project folder with ``OPENTEX_PROJECT``, ``OPENTEX_MAIN``,
``OPENTEX_BUILD``, and ``OPENTEX_PDF`` set; ``post-*`` scripts also get
``OPENTEX_OK`` (1 or 0).
"""

from __future__ import annotations

import sys
from pathlib import Path

from .paths import config_dir

README = """\
Scripts for OpenTeX
===================

pre-*.sh    run before a compile
post-*.sh   run after a compile

They run with bash, in name order, for projects where "Permit custom *nix bash
scripts" is ticked, starting in the project folder with these variables:

OPENTEX_PROJECT   the project folder
OPENTEX_MAIN      the main document, relative to it
OPENTEX_BUILD     the folder with the build files
OPENTEX_PDF       the PDF
OPENTEX_OK        1 or 0 (post-*.sh only)
"""


def scripts_supported() -> bool:
    return sys.platform != "win32"


def scripts_dir(create: bool = False) -> Path:
    d = config_dir() / "scripts"
    if create:
        d.mkdir(parents=True, exist_ok=True)
        readme = d / "README.txt"
        if not readme.exists():
            readme.write_text(README, encoding="utf-8")
    return d


def find_scripts(stage: str) -> list[Path]:
    """The ``pre`` or ``post`` scripts, in name order."""
    d = scripts_dir()
    return sorted(p for p in d.glob(f"{stage}-*.sh") if p.is_file()) if d.is_dir() else []
