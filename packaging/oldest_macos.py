"""Fail if anything in an app needs a newer macOS than this one: python packaging/oldest_macos.py dist/OpenTeX.app 12.0"""

import re
import subprocess
import sys
from pathlib import Path

MAGIC = {b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"}  # programs and libraries: for one processor, or for several


def number(text: str) -> tuple[int, ...]:
    return tuple(int(n) for n in text.split("."))[:2]


app, wanted = Path(sys.argv[1]), number(sys.argv[2])
seen, new = 0, []
for f in app.rglob("*"):
    if f.is_symlink() or not f.is_file():
        continue
    with f.open("rb") as b:
        if b.read(4) not in MAGIC:
            continue
    said = subprocess.run(["otool", "-arch", "x86_64", "-l", str(f)], capture_output=True, text=True).stdout
    # LC_BUILD_VERSION says "minos", and the older LC_VERSION_MIN_MACOSX "version"
    found = re.findall(r"^\s*minos ([\d.]+)", said, re.M) or re.findall(r"LC_VERSION_MIN_MACOSX\n\s*cmdsize \d+\n\s*version ([\d.]+)", said)
    seen += bool(found)
    if found and max(map(number, found)) > wanted:
        new.append(f"{f.relative_to(app)}: {max(found, key=number)}")
print(f"{seen} programs and libraries, {len(new)} of them for a newer macOS than {sys.argv[2]}", *new, sep="\n")
sys.exit(bool(new) or not seen)
