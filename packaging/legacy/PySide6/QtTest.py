"""PySide2.QtTest, as Qt 6 has it."""

from PySide2.QtTest import *  # noqa: F403

from . import _patch

_patch.fill("QtTest", globals())
