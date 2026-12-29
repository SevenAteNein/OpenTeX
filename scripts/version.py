"""Say what version this is, everywhere that has to know, and which change of the repository.

    python scripts/version.py 1.2.3    a new version
    python scripts/version.py          the same version, but another change

Run it right before the commit, once everything that is on GitHub is in this copy: the number in parentheses, as in
"1.2.3 (136)", is how many commits there are with the one to come. It stands in the source as neither a flake's download of
GitHub nor a shallow clone could count them."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NUMBER = r"\d+(?:\.\d+)+"
PLACES = {  # file: (what stands before the version, how often)
    "src/opentex/__init__.py": (r'^__version__ = "', 1),
    "pyproject.toml": (r'^version = "', 1),
    "nix/package.nix": (r'^\s*version = "', 1),
    "nix/web.nix": (r'^  version = "', 1),
    "mobile/web/package.json": (r'^  "version": "', 1),
    "mobile/web/package-lock.json": (r'^(?:  |      )"version": "', 2),  # the first two are the app's own
    "mobile/android/app/build.gradle.kts": (r'^\s*versionName = "', 1),
    "mobile/ios/OpenTeX.xcodeproj/project.pbxproj": (r"\bMARKETING_VERSION = ", 2),
}
COUNTS = {
    "src/opentex/__init__.py": (r"^__commit__ = ", 1),
    "mobile/android/app/build.gradle.kts": (r"^\s*versionCode = ", 1),
    "mobile/ios/OpenTeX.xcodeproj/project.pbxproj": (r"\bCURRENT_PROJECT_VERSION = ", 2),
}


def put(places: dict[str, tuple[str, int]], what: str, new: str) -> None:
    for name, (before, times) in places.items():
        f = ROOT / name
        text, n = re.subn(f"({before}){what}", lambda m: m[1] + new, f.read_text(encoding="utf-8"), count=times, flags=re.M)
        if n != times:
            sys.exit(f"{name}: found {n} places instead of {times}")
        f.write_text(text, encoding="utf-8", newline="")


def main(args: list[str]) -> None:
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()  # noqa: E731
    if git("rev-parse", "--is-shallow-repository") == "true":
        sys.exit("This clone is shallow, and has not all commits: git fetch --unshallow")
    if args:
        if not re.fullmatch(NUMBER, args[0]):
            sys.exit(__doc__)
        put(PLACES, NUMBER, args[0])
    count = int(git("rev-list", "--count", "HEAD")) + 1
    put(COUNTS, r"\d+", str(count))
    print(re.search(f'"({NUMBER})"', (ROOT / "src/opentex/__init__.py").read_text())[1], f"({count})")


if __name__ == "__main__":
    main(sys.argv[1:])
