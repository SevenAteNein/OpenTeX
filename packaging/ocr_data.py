"""Before PyInstaller: what recognizing English and German needs goes into the app. Other languages are fetched when somebody wants them."""

import os
import sys
from pathlib import Path

src = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(src))
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = str(src.parent / "build" / "ocr")

from opentex.core import ocr  # noqa: E402

to = src / "opentex" / "data" / "ocr"
to.mkdir(exist_ok=True)
for language in ("eng", "deu"):
    found = ocr.fetch(language)
    if found.parent != to:
        (to / found.name).write_bytes(found.read_bytes())
    print(to / found.name)
