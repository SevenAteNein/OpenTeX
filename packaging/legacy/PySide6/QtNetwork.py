"""PySide2.QtNetwork, as Qt 6 has it."""

from PySide2.QtNetwork import *  # noqa: F403

from . import _patch

_patch.fill("QtNetwork", globals())
