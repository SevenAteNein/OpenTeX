"""TinyTeX with the packages of OpenTeX's templates, for the prebuilt apps: packaging/build/tinytex.tar.xz

Run it on the system the app is for."""

import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from opentex.core import tinytex  # noqa: E402

last = ""


def say(what: str, _how_far: float) -> None:
    global last
    if (now := what.split(":")[0]) != last:
        print(now, flush=True)
        last = now


out = Path(__file__).resolve().parent / "build" / tinytex.BUNDLE
work = Path(tempfile.mkdtemp())
try:
    tree = tinytex.install(say, to=work / "TinyTeX")
    tinytex.add(tinytex.PACKAGES, print, at=tree)  # once more: this time it has to work
    for unneeded in ("tlpkg/backups", "tlpkg/tlpobj.old", "texmf-var/web2c/tlmgr.log"):
        path = tree / unneeded
        shutil.rmtree(path) if path.is_dir() else path.unlink(missing_ok=True)
    out.parent.mkdir(exist_ok=True)
    with tarfile.open(out, "w:xz", preset=6) as t:
        t.add(tree, "TinyTeX")
finally:
    shutil.rmtree(work, ignore_errors=True)
print(f"{out}: {out.stat().st_size >> 20} MB")
