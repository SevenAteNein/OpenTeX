"""Pinching on a touchpad.

macOS and Wayland send gestures. Windows turns them into a wheel with Ctrl held down, in many small steps, and so a
mouse wheel with Ctrl zooms too: a whole notch is ten percent."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPointF, Qt, QTimer, Signal

NOTCH = 120  # what a mouse wheel reports for one


class Pinch(QObject):
    zoomed = Signal(float, QPointF)  # by how much since the last time, and where: in the area's viewport
    tapped = Signal(QPointF)  # twice, with two fingers
    ended = Signal()  # the fingers rest, or are gone

    def __init__(self, area):
        """`area`: something that scrolls."""
        super().__init__(area)
        self.view = area.viewport()
        self.active = False
        self._rest = QTimer(self, singleShot=True, interval=180, timeout=self._end)
        self.view.installEventFilter(self)

    def _spot(self, ev) -> QPointF:
        # What lies in the area gets the event first, so its own position can be another widget's.
        spot = ev.globalPosition() if hasattr(ev, "globalPosition") else QPointF(ev.globalPos())
        return QPointF(self.view.mapFromGlobal(spot.toPoint()))

    def _by(self, factor: float, ev) -> None:
        self.active = True
        self._rest.start()
        self.zoomed.emit(max(0.5, min(2.0, factor)), self._spot(ev))

    def _end(self) -> None:
        self._rest.stop()
        if self.active:
            self.active = False
            self.ended.emit()

    def eventFilter(self, _obj, ev) -> bool:  # noqa: N802
        if ev.type() == QEvent.NativeGesture:
            if ev.gestureType() == Qt.ZoomNativeGesture:
                self._by(1 + ev.value(), ev)
                ev.accept()
                return True
            if ev.gestureType() == Qt.SmartZoomNativeGesture:
                self.tapped.emit(self._spot(ev))
                ev.accept()
                return True
            if ev.gestureType() == Qt.EndNativeGesture:
                self._end()
        elif ev.type() == QEvent.Wheel and ev.modifiers() & Qt.ControlModifier:
            # A touchpad's scrolling runs on after the fingers left: that is not meant for zooming.
            if ev.angleDelta().y() and ev.phase() != Qt.ScrollMomentum:
                self._by(1.1 ** (ev.angleDelta().y() / NOTCH), ev)
            ev.accept()
            return True
        return False
