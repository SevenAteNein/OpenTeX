"""Before PyInstaller: Pandoc for the system this runs on, as packaging/build/pandoc.xz. It is free software (GPL 2 or later) by
John MacFarlane and others: https://pandoc.org"""

import io
import lzma
import platform
import sys
import tarfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from opentex.core import pandoc, web  # noqa: E402

V = pandoc.VERSION
KINDS = {  # what its makers publish, and its SHA-256
    ("linux", "x86_64"): (f"pandoc-{V}-linux-amd64.tar.gz", "a69abfababda8a56969a254b09f9553a7be89ddec00d4e0fe9fd585d71a67508"),
    ("darwin", "arm64"): (f"pandoc-{V}-arm64-macOS.zip", "6e9eca844076bcbb599bbeebbba78a70f93b5307782b85c2c272872812c88875"),
    ("darwin", "x86_64"): (f"pandoc-{V}-x86_64-macOS.zip", "b9fbceabccbc8f34ac021a50483fc32f8160568d0b4b2c22d81bb29e3054fd82"),
    ("win32", "AMD64"): (f"pandoc-{V}-windows-x86_64.zip", "c97542f2800f446e788d9f74237856d995421ad1bb3cc8324286840c5f272d3a"),
}
name, digest = KINDS[sys.platform, platform.machine()]
build = Path(__file__).resolve().parent / "build"
build.mkdir(exist_ok=True)
got = build / name
if not got.is_file() or pandoc.digest(got) != digest:
    with web.fetch(f"https://github.com/jgm/pandoc/releases/download/{V}/{name}", timeout=120) as r:
        got.write_bytes(r.read())
if pandoc.digest(got) != digest:
    sys.exit(f"{name} is not what it should be")
if name.endswith(".zip"):
    with zipfile.ZipFile(got) as z:
        program = z.read(next(n for n in z.namelist() if n.endswith(("/bin/pandoc", "/pandoc.exe"))))
else:
    with tarfile.open(fileobj=io.BytesIO(got.read_bytes())) as t:
        program = t.extractfile(next(m for m in t if m.name.endswith("/bin/pandoc"))).read()
out = build / pandoc.BUNDLE
out.write_bytes(lzma.compress(program, preset=6))
print(f"{out}: {out.stat().st_size >> 20} MB, unpacked {len(program) >> 20} MB")
