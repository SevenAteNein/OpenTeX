"""PySide2.QtCore, as Qt 6 has it."""

from PySide2.QtCore import *  # noqa: F403

from . import _patch

_patch.fill("QtCore", globals())
