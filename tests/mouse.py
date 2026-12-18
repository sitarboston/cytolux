"""Send real mouse events to a plot, the way a user's hand would.

Qt's own QTest.mouseClick is not enough here. pyqtgraph does not use Qt's click and
drag delivery: GraphicsScene watches the raw press/move/release stream and synthesises
its own MouseClickEvent and MouseDragEvent, decides for itself which item is near
enough to the cursor to receive them, and rate-limits move events. So a test that wants
to know whether a gate can actually be clicked has to drive that same stream - press,
some moves, release - rather than call a handler directly. Calling the handler proves
only that the handler works, which was never in doubt; what was broken was which item
the handler got called on.
"""
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

_KINDS = {
    "move": QtCore.QEvent.MouseMove,
    "press": QtCore.QEvent.MouseButtonPress,
    "release": QtCore.QEvent.MouseButtonRelease,
    "dblclick": QtCore.QEvent.MouseButtonDblClick,
}


class unthrottled:
    """pyqtgraph drops move events above 100 a second, and a test sends its whole drag
    inside one millisecond, so without this every drag arrives as a single move and no
    drag is ever recognised."""

    def __enter__(self):
        self._old = pg.getConfigOption("mouseRateLimit")
        pg.setConfigOption("mouseRateLimit", 0)
        return self

    def __exit__(self, *exc):
        pg.setConfigOption("mouseRateLimit", self._old)
        return False


def at(plot, x, y):
    """Widget-space point for a position in view (display) coordinates."""
    return plot.mapFromScene(plot.vb.mapViewToScene(QtCore.QPointF(x, y)))


def _send(plot, kind, pos, button=QtCore.Qt.LeftButton, buttons=None,
          modifiers=QtCore.Qt.NoModifier):
    if buttons is None:
        buttons = QtCore.Qt.NoButton if kind == "release" else button
    ev = QtGui.QMouseEvent(
        _KINDS[kind], QtCore.QPointF(pos), QtCore.QPointF(plot.mapToGlobal(pos)),
        QtCore.Qt.NoButton if kind == "move" else button, buttons, modifiers)
    QtWidgets.QApplication.sendEvent(plot.viewport(), ev)
    QtWidgets.QApplication.processEvents()


def click(plot, x, y, button=QtCore.Qt.LeftButton, modifiers=QtCore.Qt.NoModifier):
    """One click at a view-space position, hover included: pyqtgraph decides which item
    owns a click from the hover that preceded it, so a click with no hover is not a
    click a user could make."""
    p = at(plot, x, y)
    _send(plot, "move", p, buttons=QtCore.Qt.NoButton, modifiers=modifiers)
    _send(plot, "press", p, button, modifiers=modifiers)
    _send(plot, "release", p, button, modifiers=modifiers)


def double_click(plot, x, y):
    p = at(plot, x, y)
    _send(plot, "move", p, buttons=QtCore.Qt.NoButton)
    _send(plot, "press", p)
    _send(plot, "release", p)
    _send(plot, "dblclick", p)
    _send(plot, "release", p)


def drag(plot, start, end, button=QtCore.Qt.LeftButton, steps=12):
    """Press at `start`, move in `steps` increments, release at `end`."""
    a, b = at(plot, *start), at(plot, *end)
    _send(plot, "move", a, buttons=QtCore.Qt.NoButton)
    _send(plot, "press", a, button)
    for i in range(1, steps + 1):
        f = i / steps
        _send(plot, "move",
              QtCore.QPoint(round(a.x() + (b.x() - a.x()) * f),
                            round(a.y() + (b.y() - a.y()) * f)),
              button=button, buttons=button)
    _send(plot, "release", b, button)


def rois(plot):
    return [it for it in plot.gate_items if isinstance(it, pg.ROI)]


def vertex_count(roi):
    return len(roi.getState()["points"])
