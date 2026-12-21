"""Stop the mouse wheel changing drop-downs and number boxes the pointer only passes over.

Qt's default lets the wheel change a QComboBox or spin box under the pointer, with no click, and
even gives it focus. On the Config tab that silently changed fuse and lock settings while the
page was being scrolled. Installed on the application, this filter makes those widgets take
focus only by click or Tab, and sends the wheel on to the page (the scroll area around the
widget) unless the widget has focus.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QAbstractScrollArea, QAbstractSpinBox, QApplication, QComboBox

_GUARDED = (QComboBox, QAbstractSpinBox)


class WheelGuard(QObject):
    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Polish and isinstance(obj, _GUARDED):
            obj.setFocusPolicy(Qt.StrongFocus)              # not Qt.WheelFocus
        elif t == QEvent.Wheel and isinstance(obj, _GUARDED) and not obj.hasFocus():
            area = obj.parentWidget()
            while area is not None and not isinstance(area, QAbstractScrollArea):
                area = area.parentWidget()
            if area is not None:
                # scroll the page as if the pointer were over empty space
                vp = area.viewport()
                pos = vp.mapFromGlobal(ev.globalPosition())
                QApplication.sendEvent(vp, QWheelEvent(
                    pos, ev.globalPosition(), ev.pixelDelta(), ev.angleDelta(), ev.buttons(),
                    ev.modifiers(), ev.phase(), ev.inverted()))
            else:
                ev.ignore()     # nothing to scroll: Qt offers it to the parent widgets
            return True         # the drop-down itself never sees it
        return False


def install(app) -> WheelGuard:
    guard = WheelGuard(app)
    app.installEventFilter(guard)
    return guard
