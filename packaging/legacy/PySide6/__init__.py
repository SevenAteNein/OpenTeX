"""Qt 5 under the names of Qt 6, for the build that runs on Windows 7 and 8.

OpenTeX is written for PySide6, whose Qt needs Windows 10. This package stands in its place there and hands out
PySide2 (Qt 5.15), with what has moved or was renamed since put where the code looks for it.
"""

from . import _patch

__version__ = _patch.VERSION
