"""PySide2.QtGui, as Qt 6 has it."""

from PySide2.QtGui import *  # noqa: F403

from . import _patch

_patch.fill("QtGui", globals())
