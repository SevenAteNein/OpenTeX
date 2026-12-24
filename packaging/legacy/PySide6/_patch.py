import sys

import PySide2
from PySide2 import QtCore, QtGui, QtWidgets

VERSION = f"{PySide2.__version__} (Qt {QtCore.qVersion()})"

# ── moved to another module since Qt 5 ──
_FROM_WIDGETS = ("QAction", "QActionGroup", "QShortcut", "QUndoCommand", "QUndoGroup", "QUndoStack")


def _property(old):
    return lambda self: QtCore.QPointF(old(self))


for event in (QtGui.QMouseEvent, QtGui.QWheelEvent, QtGui.QHoverEvent, QtGui.QDropEvent):
    if not hasattr(event, "position"):
        event.position = _property(
            event.posF if event is QtGui.QHoverEvent else event.localPos if event is QtGui.QMouseEvent else event.posF
        )
for event in (QtGui.QMouseEvent, QtGui.QWheelEvent):
    if not hasattr(event, "globalPosition"):
        event.globalPosition = _property(event.globalPos)
QtGui.QEnterEvent.position = _property(QtGui.QEnterEvent.localPos)

# How far away the eye is cannot be said in Qt 5; it is 1024 there.
_rotate = QtGui.QTransform.rotate
QtGui.QTransform.rotate = lambda self, angle, axis=QtCore.Qt.ZAxis, _far=1024: _rotate(self, angle, axis)

# ── what needed an object, and is a static function now ──
_BASE = None


def _base():
    global _BASE
    _BASE = _BASE or QtGui.QFontDatabase()
    return _BASE


class QFontDatabase(QtGui.QFontDatabase):
    @staticmethod
    def families(*a):
        return _base().families(*a)

    @staticmethod
    def isFixedPitch(family, style=""):  # noqa: N802
        return _base().isFixedPitch(family, style)

    @staticmethod
    def styles(family):
        return _base().styles(family)


_set_tab_button = QtWidgets.QTabBar.setTabButton


def _tab_button(self, index, side, widget):
    if widget is not None:
        widget.setParent(self)  # PySide2 leaves it to Python, which would delete it
    _set_tab_button(self, index, side, widget)


QtWidgets.QTabBar.setTabButton = _tab_button


_single_shot = QtCore.QTimer.singleShot


def _later(ms, *rest):
    """Also with an object whose end calls it off, as in Qt 6."""
    if len(rest) == 1:
        return _single_shot(ms, rest[0])
    owner, do = rest[-2:]
    timer = QtCore.QTimer(owner)
    timer.setSingleShot(True)
    timer.timeout.connect(do)
    timer.timeout.connect(timer.deleteLater)
    timer.start(ms)


QtCore.QTimer.singleShot = staticmethod(_later)
if not hasattr(QtCore.QLibraryInfo, "path"):
    QtCore.QLibraryInfo.path = staticmethod(QtCore.QLibraryInfo.location)


_set_style, _style = QtWidgets.QApplication.setStyle, []


def _style_once(*a):
    """PySide2 crashes when the application gets the same style again."""
    if _style != [a[-1]]:
        _style[:] = [a[-1]]
        _set_style(a[-1])


QtWidgets.QApplication.setStyle = staticmethod(_style_once)


def _exec(cls):
    old = cls.exec_
    cls.exec = lambda self, *a: old(self, *a)


for cls in (QtWidgets.QDialog, QtWidgets.QMenu, QtCore.QEventLoop):
    _exec(cls)
QtWidgets.QApplication.exec = staticmethod(lambda *_: QtWidgets.QApplication.exec_())
QtCore.QCoreApplication.exec = staticmethod(lambda *_: QtCore.QCoreApplication.exec_())


def _wait(ms: int) -> None:
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec_()


def fill(module: str, names: dict) -> None:
    if module == "QtGui":
        names.update({n: getattr(QtWidgets, n) for n in _FROM_WIDGETS}, QFontDatabase=QFontDatabase)
    if module == "QtTest":
        test = names["QTest"] = sys.modules["PySide2.QtTest"].QTest
        if not hasattr(test, "qWait"):
            test.qWait = staticmethod(_wait)
