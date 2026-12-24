"""PySide2.QtWidgets, as Qt 6 has it."""

from PySide2.QtWidgets import *  # noqa: F403

from . import _patch

_patch.fill("QtWidgets", globals())
