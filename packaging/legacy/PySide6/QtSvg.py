"""PySide2.QtSvg, as Qt 6 has it."""

from PySide2.QtSvg import *  # noqa: F403

from . import _patch

_patch.fill("QtSvg", globals())
