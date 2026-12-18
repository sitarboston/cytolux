"""The gating plot: density / dot / histogram display, FlowJo-style axes, gate drawing and editing."""
import math

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from . import brand
from . import theme
from . import transforms as tx
from .engine import find_quads, gate_outline, reexpress_rect

pg.setConfigOptions(antialias=True, imageAxisOrder="col-major")

HANDLE_RADIUS = 7


class Palette:
    """Pens and brushes for one background.

    The plot is drawn twice against two different backgrounds - the dark canvas on
    screen, and white paper in an exported figure - and a pen that works on one is
    invisible on the other. Holding them in one object that can be switched, rather
    than in module constants, is what lets `export_png` repaint the same plot in ink
    without the rest of the drawing code knowing which background it is on.
    """

    def __init__(self, figure=False):
        self.set(figure)

    def set(self, figure=False):
        c = theme.plot_colors(figure)
        self.figure = bool(figure)
        self.colors = c
        self.gate = pg.mkPen(c["gate"], width=1.8)
        self.gate_hover = pg.mkPen(c["gate_hover"], width=2.4)
        self.readonly = pg.mkPen(c["readonly"], width=1.4, style=QtCore.Qt.DashLine)
        self.draw = pg.mkPen(c["draw"], width=1.6, style=QtCore.Qt.DashLine)
        self.contour = pg.mkPen(c["contour"], width=1.1)
        self.handle_pen = pg.mkPen(c["handle_pen"], width=1.6)
        self.handle_brush = pg.mkBrush(*c["handle_fill"])
        self.quad = pg.mkPen(c["gate"], width=1.5)
        self.quad_hover = pg.mkPen(c["gate_hover"], width=2.4)
        self.axis = pg.mkPen(c["axis"])
        self.ink = pg.mkColor(c["ink"])
        self.label_fg = pg.mkColor(c["label_fg"])
        self.label_bg = pg.mkBrush(*c["label_bg"])
        self.dots = pg.mkBrush(*c["dots"])
        self.curve = pg.mkPen(c["curve"], width=1.8)
        self.curve_fill = pg.mkBrush(*c["curve_fill"])
        self.range_fill = pg.mkBrush(*(pg.mkColor(c["gate_hover"]).getRgb()[:3] + (46,)))
        return self


PAL = Palette()


def pseudocolor_lut():
    """Pseudocolor density ramp: blue -> cyan -> green -> yellow -> orange -> red.

    FlowJo's ramp is five stops with long flat runs between them, and on a dark canvas
    that reads as a wash: the lower two thirds of every plot is one undifferentiated
    blue, so the shoulder of a population - which is the part you are gating on - has
    no colour of its own. Seven saturated stops put a distinct hue on each sixth of the
    range, and lifting the dark end off pure blue (62, 86, 255 rather than 0, 0, 255)
    keeps the sparse events visible against a near-black background instead of sinking
    into it.

    Empty bins stay fully transparent, so the canvas shows through and an empty plot is
    the background colour rather than a blue field.
    """
    stops = np.array([0.0, 0.16, 0.33, 0.50, 0.66, 0.82, 1.0])
    cols = np.array([[62, 86, 255], [0, 150, 255], [0, 214, 224], [36, 214, 92],
                     [168, 230, 36], [255, 186, 28], [238, 36, 48]], float)
    x = np.linspace(0, 1, 256)
    lut = np.zeros((256, 4), np.uint8)
    for c in range(3):
        lut[:, c] = np.interp(x, stops, cols[:, c])
    lut[:, 3] = 255
    lut[0] = (0, 0, 0, 0)
    return lut


LUT = pseudocolor_lut()


class TransformAxis(pg.AxisItem):
    """Axis whose ticks are placed by the channel transform (decades on biex/log, raw values on linear)."""

    def __init__(self, orientation):
        super().__init__(orientation)
        self.spec = tx.linear(262144)
        self._labels = {}
        self.enableAutoSIPrefix(False)

    def set_spec(self, spec):
        self.spec = spec
        major, minor = tx.ticks(spec)
        self._major = major
        self._minor = minor
        self._labels = {round(p, 6): lab for p, lab in major}
        self.picture = None
        self.update()

    def tickValues(self, minVal, maxVal, size):
        major, minor = tx.ticks(self.spec)
        return [(1.0, [p for p, _ in major]), (0.5, minor)]

    def tickStrings(self, values, scale, spacing):
        out = []
        for v in values:
            lab = self._labels.get(round(v, 6), "")
            out.append(_pretty(lab))
        return out


def _pretty(lab):
    sup = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")
    if "10^" in lab:
        sign = "-" if lab.startswith("-") else ""
        e = lab.split("^")[1]
        return f"{sign}10{e.translate(sup)}"
    return lab


class PolyGateROI(pg.PolyLineROI):
    """A polygon gate.

    pyqtgraph's PolyLineROI is a drawing primitive, not a gate. Each edge is a child
    item that sits above the polygon, grabs clicks within four pixels of the line, and
    responds by inserting a vertex. On a wide gate the edges are a thin frame and that
    behaviour is merely surprising. On a narrow one it is fatal: the singlet gate drawn
    on FSC-H against FSC-A is two long edges a few pixels apart, so the edges *are* the
    interior. Every click inside such a gate lands on an edge, which means the click
    never reaches the gate (no context menu, no double-click to step into the
    population) and the gate silently gains two vertices. Four clicks took a four-vertex
    singlet gate to twelve, each one written back into the workspace.

    Here an edge is part of the gate rather than a control of its own: clicking one is
    clicking the gate. A vertex can still be inserted, with Alt held, so the capability
    remains but cannot be triggered by accident.
    """

    def addSegment(self, *args, **kwargs):
        out = super().addSegment(*args, **kwargs)
        for seg in self.segments:
            # Right-clicks too, so the gate's own menu opens from an edge as well as
            # from the middle. Without this the click falls through to pyqtgraph's
            # handle menu, or to nothing at all on a gate with no middle left.
            seg.setAcceptedMouseButtons(QtCore.Qt.LeftButton | QtCore.Qt.RightButton)
            seg.mouseDragEvent = self._segment_drag
        return out

    def _segment_drag(self, ev):
        """Dragging an edge drags the gate.

        pyqtgraph's segments claim the left-button drag so as not to compete with the
        polygon underneath, and then discard it. On a wide gate what is discarded is a
        few pixels of frame. On a narrow gate the two strips meet in the middle, so the
        gate cannot be moved at all: every grab inside it is thrown away. Re-pointing
        the event at the polygon puts the drag back where it belongs, with the
        coordinates resolved in the polygon's own frame rather than the edge's.
        """
        ev.currentItem = self
        self.mouseDragEvent(ev)

    def segmentClicked(self, segment, ev=None, pos=None):
        """Forward the click to the gate instead of editing the outline.

        Alt+click keeps pyqtgraph's behaviour and inserts a vertex at the click, which
        is the one case where the user has asked for the outline to change.
        """
        if ev is not None and (ev.modifiers() & QtCore.Qt.AltModifier):
            super().segmentClicked(segment, ev=ev, pos=pos)
            return
        if ev is not None:
            self.sigClicked.emit(self, ev)


class GateLabel(pg.TextItem):
    """A population's name and percentage, movable on its own.

    The label is drawn in the middle of its gate, which is the right place on a plot
    with one gate and exactly the wrong place on a plot with several. On a crowded
    scatter the names land on top of one another; on a singlet gate the label is wider
    than the gate it belongs to and covers the events it is describing. Until now the
    only way to move a label out of the way was to move the gate, which is to change
    the measurement in order to tidy the picture - so the labels stayed where they fell
    and plots went into slide decks unreadable.

    Here the label takes the drag itself and the gate does not move. Clicks are still
    passed through to the gate: a double-click on a label steps into the population and
    a right-click opens the gate's menu, because to the eye the label is part of the
    gate, and only a drag says otherwise.

    The offset is held in display coordinates (the 0..1 of the plot) relative to the
    gate's own anchor, not as an absolute position, so a label that has been nudged
    clear of its neighbours stays in the same relation to its gate when the gate is
    moved, the sample is changed, or the axes are rescaled.
    """

    def __init__(self, path, text, anchor=(0.5, 0.5)):
        super().__init__(text, color=PAL.label_fg, anchor=anchor, fill=PAL.label_bg)
        self.path = path
        self.home = (0.0, 0.0)
        self.offset = (0.0, 0.0)
        self.moved = None          # callback(path, (dx, dy)), set by the plot
        self.clicked = None        # callback(path, ev)
        self.setZValue(30)         # above gates and their handles, or it cannot be grabbed
        self.setAcceptedMouseButtons(QtCore.Qt.LeftButton | QtCore.Qt.RightButton)
        self.setAcceptHoverEvents(True)
        self.setCursor(QtCore.Qt.OpenHandCursor)
        self._from = (0.0, 0.0)

    def place(self, x, y, offset=(0.0, 0.0)):
        self.home = (float(x), float(y))
        self.offset = (float(offset[0]), float(offset[1]))
        self._position()

    def _position(self):
        self.setPos(self.home[0] + self.offset[0], self.home[1] + self.offset[1])

    def hoverEvent(self, ev):
        if not ev.isExit() and ev.acceptDrags(QtCore.Qt.LeftButton):
            self.setCursor(QtCore.Qt.ClosedHandCursor)
        else:
            self.setCursor(QtCore.Qt.OpenHandCursor)

    def mouseDragEvent(self, ev):
        if ev.button() != QtCore.Qt.LeftButton:
            ev.ignore()
            return
        vb = self.getViewBox()
        if vb is None:
            ev.ignore()
            return
        ev.accept()
        if ev.isStart():
            self._from = self.offset
        p0 = vb.mapSceneToView(ev.buttonDownScenePos())
        p1 = vb.mapSceneToView(ev.scenePos())
        self.offset = (self._from[0] + p1.x() - p0.x(), self._from[1] + p1.y() - p0.y())
        self._position()
        if ev.isFinish() and self.moved is not None:
            self.moved(self.path, self.offset)

    def mouseClickEvent(self, ev):
        """A click is the gate's, not the label's - only a drag belongs to the label."""
        if self.clicked is None:
            ev.ignore()
            return
        ev.accept()
        self.clicked(self.path, ev)


class GateView(pg.ViewBox):
    """ViewBox that turns mouse gestures into gate shapes when a drawing tool is active."""

    shape_drawn = QtCore.Signal(str, object)   # tool, geometry
    draw_rejected = QtCore.Signal(str)         # why nothing was created

    MIN_DRAW_PX = 4            # smaller than this in either direction is a stray click

    def __init__(self):
        super().__init__(enableMenu=False)
        self.tool = "pointer"
        self.hist_mode = False
        self._start = None
        self._temp = None
        self._poly = []
        self.setMouseEnabled(False, False)

    def set_tool(self, tool):
        self.tool = tool
        self._cancel()

    def _cancel(self):
        if self._temp is not None:
            self.removeItem(self._temp)
            self._temp = None
        self._poly = []
        self._start = None

    def keyPressEvent(self, ev):
        if ev.key() == QtCore.Qt.Key_Escape:
            self._cancel()
        elif ev.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter) and len(self._poly) >= 3:
            self._finish_poly()
        else:
            super().keyPressEvent(ev)

    def mouseDragEvent(self, ev, axis=None):
        if self.tool not in ("rect", "ellipse", "range") or ev.button() != QtCore.Qt.LeftButton:
            ev.ignore()
            return
        ev.accept()
        p = self.mapSceneToView(ev.scenePos())
        if ev.isStart():
            self._start = self.mapSceneToView(ev.buttonDownScenePos())
            if self.tool == "ellipse":
                self._temp = QtWidgets.QGraphicsEllipseItem()
            else:
                self._temp = QtWidgets.QGraphicsRectItem()
            self._temp.setPen(PAL.draw)
            self.addItem(self._temp)
        if self._start is None or self._temp is None:
            return
        x0, y0 = self._start.x(), self._start.y()
        x1, y1 = p.x(), p.y()
        if self.tool == "range":
            y0, y1 = 0, self.viewRange()[1][1]
        r = QtCore.QRectF(QtCore.QPointF(min(x0, x1), min(y0, y1)), QtCore.QPointF(max(x0, x1), max(y0, y1)))
        self._temp.setRect(r)
        if ev.isFinish():
            self._cancel()
            ok, why = self._big_enough(r)
            if ok:
                self.shape_drawn.emit(self.tool, (r.left(), r.top(), r.right(), r.bottom()))
            else:
                self.draw_rejected.emit(why)

    def _big_enough(self, r):
        """Is this drag a gate, or a slipped click?

        The test used to be `width > 0.005` of the x axis, which got it wrong in both
        directions. A tall narrow gate - a singlet gate, or any tight gate on a scatter
        channel - is a few thousandths of the axis wide and was thrown away without a
        word, so the user drew it again and again and nothing appeared. Meanwhile height
        was never checked at all, so a horizontal swipe produced a gate of zero area that
        was saved, listed in the tree and matched no events ever.

        Four device pixels on each axis that the gate actually has is the real question:
        below that there is nothing to see and nothing to grab, whatever fraction of the
        axis it works out to.
        """
        px, py = self.viewPixelSize()
        if r.width() < self.MIN_DRAW_PX * px:
            return False, "Too narrow to be a gate - drag further across."
        if not self.hist_mode and self.tool != "range" and r.height() < self.MIN_DRAW_PX * py:
            return False, "Too flat to be a gate - a gate of no height holds no events."
        return True, ""

    def mouseClickEvent(self, ev):
        if ev.button() != QtCore.Qt.LeftButton:
            if ev.button() == QtCore.Qt.RightButton and self._poly:
                self._cancel()
            ev.ignore()
            return
        p = self.mapSceneToView(ev.scenePos())
        if self.tool == "quad":
            ev.accept()
            self.shape_drawn.emit("quad", (p.x(), p.y()))
        elif self.tool == "poly":
            ev.accept()
            if ev.double():
                if len(self._poly) >= 3:
                    self._finish_poly()
                return
            if len(self._poly) >= 3:
                # close when clicking near the first vertex (in screen pixels)
                first = self.mapViewToScene(QtCore.QPointF(*self._poly[0]))
                if (first - ev.scenePos()).manhattanLength() < 10:
                    self._finish_poly()
                    return
            self._poly.append((p.x(), p.y()))
            if self._temp is None:
                self._temp = pg.PlotCurveItem(pen=PAL.draw)
                self.addItem(self._temp)
            pts = np.array(self._poly)
            self._temp.setData(pts[:, 0], pts[:, 1])
        else:
            ev.ignore()

    def hoverEvent(self, ev):
        if self.tool == "poly" and self._poly and not ev.isExit() and self._temp is not None:
            p = self.mapSceneToView(ev.scenePos())
            pts = np.array(self._poly + [(p.x(), p.y())])
            self._temp.setData(pts[:, 0], pts[:, 1])

    def _finish_poly(self):
        pts = list(self._poly)
        self._cancel()
        self.shape_drawn.emit("poly", pts)


class GatePlot(pg.PlotWidget):
    """Shows one population of one sample on two axes, plus the child gates drawn on those axes."""

    gate_created = QtCore.Signal(str, object)          # tool, geometry dict in display coords
    gate_edited = QtCore.Signal(str, object)           # path, new gate dict
    gate_open = QtCore.Signal(str)                     # path (double-click / menu)
    gate_menu = QtCore.Signal(str, object)             # path, global pos
    label_moved = QtCore.Signal(str, object)           # path, (dx, dy) in display units

    quad_moved = QtCore.Signal(object, float, float)

    def __init__(self):
        self.vb = GateView()
        self.ax_x = TransformAxis("bottom")
        self.ax_y = TransformAxis("left")
        super().__init__(viewBox=self.vb, axisItems={"bottom": self.ax_x, "left": self.ax_y})
        self.setBackground(theme.CANVAS)
        self.getPlotItem().hideButtons()
        self.vb.shape_drawn.connect(self._on_drawn)
        self.image = pg.ImageItem()
        self.image.setLookupTable(LUT)
        self.addItem(self.image)
        self.scatter = pg.ScatterPlotItem(size=2, pen=None, brush=PAL.dots)
        self.addItem(self.scatter)
        self.curve = pg.PlotCurveItem(pen=PAL.curve, brush=PAL.curve_fill, fillLevel=0)
        self.addItem(self.curve)
        self._apply_palette()
        self.setRenderHints(QtGui.QPainter.Antialiasing |
                            QtGui.QPainter.TextAntialiasing |
                            QtGui.QPainter.SmoothPixmapTransform)
        self.gate_items = []
        self.mode = "density"
        self.n_contours = 8
        self.contour_items = []
        self.smooth = True
        self.ctx = None
        self.bins_override = None     # set only while exporting at a fixed size
        self.figure_mode = False      # True only while exporting: no editing furniture

    def _apply_palette(self):
        """Point the canvas, the axes and the shared items at the current palette.

        Called on construction and whenever the palette is switched for an export, so
        the axis ink follows the paper it is printed on.
        """
        self.setBackground(theme.FIGURE if PAL.figure else theme.CANVAS)
        for ax in (self.ax_x, self.ax_y):
            ax.setPen(PAL.axis)
            ax.setTextPen(PAL.axis)
            ax.setStyle(tickLength=-5)
        self.getPlotItem().getAxis("left").setTextPen(PAL.axis)
        self.scatter.setBrush(PAL.dots)
        self.curve.setPen(PAL.curve)
        self.curve.setBrush(PAL.curve_fill)

    # ------------------------------------------------------------------ resolution
    MIN_BINS, MAX_BINS = 256, 1024

    def grid_bins(self):
        """How fine to make the density grid, in bins across the plot.

        The old fixed 256 was the reason plots looked blocky: a 256-wide image stretched
        across a 900-pixel plot gives every bin three or four screen pixels, and twice
        that on a high-DPI display, so the eye reads the grid instead of the data. Match
        the grid to the device pixels actually available and the blocks disappear.
        """
        if self.bins_override:
            return int(self.bins_override)
        r = self.vb.boundingRect()
        px = max(r.width(), r.height()) * self.devicePixelRatioF()
        if px < 2:                       # not laid out yet
            return self.MIN_BINS
        n = 1 << max(0, int(math.ceil(math.log2(max(px, 1)))))
        return int(min(self.MAX_BINS, max(self.MIN_BINS, n)))

    # ------------------------------------------------------------------ display
    def show_population(self, ctx):
        """ctx: dict(ws, sample, pop, x, y (None = histogram), xf_x, xf_y, gates=[(path, gate)])"""
        self.ctx = ctx
        ws, s = ctx["ws"], ctx["sample"]
        ed = ws.events(s)
        mask = ws.masks(s)[ctx["pop"]]
        X = tx.apply(ctx["xf_x"], ed.col(ctx["x"])[mask])
        hist = ctx["y"] is None
        self.vb.hist_mode = hist
        self.ax_x.set_spec(ctx["xf_x"])
        self.setLabel("bottom", self._axis_label(ws, ctx["x"], s))
        self.image.clear()
        self.scatter.clear()
        self.curve.setData([], [])
        self._clear_contours()
        if hist:
            self.ax_y.setStyle(showValues=True)
            self.ax_y.set_spec(tx.linear(1))
            h, edges = np.histogram(np.clip(X, 0, 1), bins=self.grid_bins(), range=(0, 1))
            if self.smooth and h.size > 5:
                k = np.array([1, 2, 3, 2, 1], float)
                h = np.convolve(h, k / k.sum(), mode="same")
            top = max(h.max(), 1) * 1.08
            yy = h / top
            xs = np.repeat(edges, 2)[1:-1]
            self.curve.setData(xs, np.repeat(yy, 2))
            self.ax_y.set_spec({"kind": "linear", "T": top})
            self.setLabel("left", "Count")
        else:
            Y = tx.apply(ctx["xf_y"], ed.col(ctx["y"])[mask])
            self.ax_y.set_spec(ctx["xf_y"])
            self.setLabel("left", self._axis_label(ws, ctx["y"], s))
            if self.mode == "density":
                H, _, _ = np.histogram2d(np.clip(X, 0, 1), np.clip(Y, 0, 1),
                                         bins=self.grid_bins(), range=[[0, 1], [0, 1]])
                lvl = density_levels(H, self.smooth)
                self.image.setImage(lvl, levels=(0, 255), autoLevels=False)
                self.image.setRect(QtCore.QRectF(0, 0, 1, 1))
            elif self.mode == "contour":
                self._draw_contours(np.clip(X, 0, 1), np.clip(Y, 0, 1))
            else:
                n = len(X)
                if n > 60000:
                    idx = np.random.default_rng(0).choice(n, 60000, replace=False)
                    X, Y = X[idx], Y[idx]
                self.scatter.setData(np.clip(X, 0, 1), np.clip(Y, 0, 1))
        self.vb.setRange(xRange=(0, 1), yRange=(0, 1), padding=0.01)
        self._draw_gates()

    # ------------------------------------------------------------------ quadrants
    def _draw_quads(self, stats):
        """Draw any quadrant family as one crosshair, and report which paths it covers.

        Four rectangles with four sets of drag handles is how the gates are stored, but
        it is not how anybody thinks about a CD4/CD8 or CD69/CD25 plot. One crosshair
        with the four percentages in the corners is, and dragging either arm moves the
        whole family together.
        """
        ctx = self.ctx
        if ctx["y"] is None:
            return set()
        here = {path: g for path, g in ctx["gates"]}
        pops = [{"path": p, "parent": "_"} for p in here]
        covered = set()
        for (cx, cy), members in find_quads(pops, lambda p: here[p["path"]]):
            g = here[members[("+", "+")]]
            if g["dims"] == [ctx["x"], ctx["y"]]:
                self._add_quad(members, cx, cy, stats, swap=False)
            elif g["dims"] == [ctx["y"], ctx["x"]]:
                self._add_quad(members, cy, cx, stats, swap=True)
            else:
                continue
            covered |= set(members.values())
        return covered

    def _add_quad(self, members, cx, cy, stats, swap):
        vline = pg.InfiniteLine(pos=cx, angle=90, movable=True, pen=PAL.quad,
                                hoverPen=PAL.quad_hover, bounds=[0, 1])
        hline = pg.InfiniteLine(pos=cy, angle=0, movable=True, pen=PAL.quad,
                                hoverPen=PAL.quad_hover, bounds=[0, 1])
        for ln in (vline, hline):
            ln.setZValue(20)
            self.addItem(ln)
            self.gate_items.append(ln)

        def moved():
            x, y = float(vline.value()), float(hline.value())
            self.quad_moved.emit(members, y if swap else x, x if swap else y)

        vline.sigPositionChangeFinished.connect(moved)
        hline.sigPositionChangeFinished.connect(moved)

        inset = 0.02
        for signs, path in members.items():
            sx, sy = signs
            if swap:
                sx, sy = sy, sx
            px = (1 - inset) if sx == "+" else inset
            py = (1 - inset) if sy == "+" else inset
            pct = stats.get(path, (0, 0.0, 0.0))[1]
            self._place_label(path, "%s\n%.2f%%" % (_quad_name(path), pct), px, py,
                              anchor=(1 if sx == "+" else 0, 0 if sy == "+" else 1))

    # ------------------------------------------------------------------ contours
    CONTOUR_BINS = 160          # contours are vector paths; they do not need a fine grid
    CONTOUR_BW = 0.073          # bandwidth constant, see _contour_sigma

    def _axis_label(self, ws, dim, s):
        """On screen, name the detector as well as the marker, because that is what you
        need while gating. In a figure, the detector is noise: a reader wants CD8-APC-A,
        not Comp-RL1-A :: CD8-APC-A."""
        full = ws.label(dim, s)
        return full.split(" :: ")[-1] if self.figure_mode else full

    def _handle_items(self):
        for it in self.gate_items:
            for h in getattr(it, "handles", []):
                item = h.get("item") if isinstance(h, dict) else None
                if item is not None:
                    yield item

    def _contour_sigma(self, n_events):
        """Smoothing bandwidth, as a fraction of the axis, for a sample of this size.

        A fixed bandwidth is wrong, and visibly so: a gate holding three thousand events
        binned as finely as one holding a hundred thousand produces contours that trace
        counting noise, dozens of little closed rings that look like structure and are
        not. Bandwidth has to widen as events get scarcer. The exponent is the standard
        one for a two-dimensional kernel density estimate (Scott's rule, n**-1/6); the
        constant is set so a typical 50,000-event population gets about one percent of
        the axis, which is where these plots have always been drawn.
        """
        return self.CONTOUR_BW * max(n_events, 1) ** (-1.0 / 6.0)

    def _clear_contours(self):
        for it in getattr(self, "contour_items", []):
            self.removeItem(it)
        self.contour_items = []

    def _draw_contours(self, X, Y):
        """Equal-probability density contours, with the sparse events left as dots.

        This is the figure convention in the published CAR-T literature: black lines on
        white, each enclosing a known share of the cells, and the stragglers drawn
        individually so a rare population is visible rather than smoothed away. Contours
        are paths rather than pixels, so they stay sharp at any export size, which a
        pseudocolor image cannot do.
        """
        n = self.CONTOUR_BINS
        H, _, _ = np.histogram2d(X, Y, bins=n, range=[[0, 1], [0, 1]])
        S = _smooth2d(H, sigma=max(1.0, self._contour_sigma(len(X)) * n))
        levels = contour_levels(S, self.n_contours)
        scale = QtGui.QTransform().scale(1.0 / n, 1.0 / n).translate(0.5, 0.5)
        for lv in levels:
            it = pg.IsocurveItem(data=S, level=lv, pen=PAL.contour)
            it.setTransform(scale)
            it.setZValue(5)
            self.addItem(it)
            self.contour_items.append(it)
        if levels:
            # events sitting below the outermost contour: too sparse to have been drawn
            ix = np.clip((X * n).astype(int), 0, n - 1)
            iy = np.clip((Y * n).astype(int), 0, n - 1)
            out = S[ix, iy] < levels[0]
            if out.any():
                self.scatter.setData(X[out], Y[out])

    def _clear_gates(self):
        for it in self.gate_items:
            self.removeItem(it)
        self.gate_items = []

    def _draw_gates(self):
        self._clear_gates()
        ctx = self.ctx
        ws, s = ctx["ws"], ctx["sample"]
        stats = ws.stats(s)
        drawn = self._draw_quads(stats)
        for path, g in ctx["gates"]:
            if path in drawn:
                continue
            dims = g["dims"]
            if ctx["y"] is None:
                if len(dims) != 1 or dims[0] != ctx["x"]:
                    continue
                self._add_range(path, g, stats)
                continue
            if len(dims) != 2:
                continue
            if dims == [ctx["x"], ctx["y"]]:
                swap = False
            elif dims == [ctx["y"], ctx["x"]]:
                swap = True
            else:
                continue
            self._add_gate(path, g, swap, stats)
        # Gates are rebuilt on every redraw, so a tool held across a redraw has to be
        # re-applied to the new items or the lock silently lapses.
        self._apply_tool_lock()

    def _label(self, path, stats, x, y, extent=None):
        name = path.rsplit("/", 1)[1]
        pct = stats.get(path, (0, 0.0, 0.0))[1]
        self._place_label(path, f"{name}\n{pct:.2f}%", x, y, extent=extent)

    def label_offset(self, path):
        """Where this label has been dragged to, relative to its gate."""
        ws = (self.ctx or {}).get("ws")
        off = getattr(ws, "label_offsets", {}).get(path) if ws is not None else None
        return (float(off[0]), float(off[1])) if off else (0.0, 0.0)

    def _place_label(self, path, text, x, y, anchor=(0.5, 0.5), extent=None):
        t = GateLabel(path, text, anchor=anchor)
        off = self.label_offset(path)
        if off == (0.0, 0.0) and extent is not None:
            off = self._clear_of_gate(t, extent, y)
        t.place(x, y, off)
        t.moved = lambda p, off: self.label_moved.emit(p, tuple(off))
        t.clicked = self._roi_clicked
        self.addItem(t)
        self.gate_items.append(t)
        return t

    def _clear_of_gate(self, label, extent, y):
        """Move a label that is bigger than its gate off the top of it.

        Two things go wrong when a label sits in the middle of a gate smaller than the
        label itself, and a singlet gate is always smaller than the label: the text
        covers the very events the gate was drawn around, and - because the label has to
        be above the gate to be grabbable - it covers the only place the gate can be
        taken hold of, so a narrow gate becomes impossible to move. Parking the label
        just above the gate it belongs to settles both: the events show, the gate is
        draggable from the inside again, and the name is still plainly attached to its
        gate.

        Only the automatic position. A label the user has dragged somewhere stays where
        they put it.
        """
        px, py = self.vb.viewPixelSize()
        if not (px > 0 and py > 0):
            return (0.0, 0.0)
        r = label.boundingRect()          # device pixels: a TextItem ignores the view
        lw, lh = r.width() * px, r.height() * py
        if lw <= abs(extent[0]) and lh <= abs(extent[1]):
            return (0.0, 0.0)             # it fits where it belongs
        up = abs(extent[1]) / 2 + lh * 0.62
        # above the gate, unless that would put it off the top of the plot
        return (0.0, -up if y + up > 0.97 else up)

    def _add_range(self, path, g, stats):
        xf = self.ctx["xf_x"]
        lo = tx.convert(g["min"][0], g["xf"][0], xf)
        hi = tx.convert(g["max"][0], g["xf"][0], xf)
        lo = -0.05 if lo is None else lo
        hi = 1.05 if hi is None else hi
        item = pg.LinearRegionItem(values=(lo, hi), brush=PAL.range_fill,
                                   pen=PAL.gate, movable=True)
        self.addItem(item)
        self.gate_items.append(item)

        def done():
            a, b = item.getRegion()
            ng = dict(g, xf=[xf], min=[a if a > -0.04 else None], max=[b if b < 1.04 else None])
            self.gate_edited.emit(path, ng)
        item.sigRegionChangeFinished.connect(done)
        self._label(path, stats, (max(lo, 0) + min(hi, 1)) / 2, 0.92)

    def _add_gate(self, path, g, swap, stats):
        ctx = self.ctx
        xf_x, xf_y = ctx["xf_x"], ctx["xf_y"]
        gx, gy = (g["xf"][1], g["xf"][0]) if swap else (g["xf"][0], g["xf"][1])
        native = tx.same(gx, xf_x) and tx.same(gy, xf_y)
        t = g["type"]
        roi = None
        ext = None
        if t == "rect":
            gg = reexpress_rect(g, [xf_y, xf_x] if swap else [xf_x, xf_y])
            lo, hi = list(gg["min"]), list(gg["max"])
            if swap:
                lo, hi = lo[::-1], hi[::-1]
            open_ = [lo[0] is None, lo[1] is None, hi[0] is None, hi[1] is None]
            x0 = -0.02 if lo[0] is None else lo[0]
            y0 = -0.02 if lo[1] is None else lo[1]
            x1 = 1.02 if hi[0] is None else hi[0]
            y1 = 1.02 if hi[1] is None else hi[1]
            roi = pg.RectROI((x0, y0), (x1 - x0, y1 - y0), pen=PAL.gate, hoverPen=PAL.gate_hover,
                             invertible=True)
            for h in ([0, 0], [1, 0], [0, 1]):
                roi.addScaleHandle(h, [1 - h[0], 1 - h[1]])

            def done(r=roi):
                pos, size = r.pos(), r.size()
                X0, Y0, X1, Y1 = pos.x(), pos.y(), pos.x() + size.x(), pos.y() + size.y()
                X0, X1 = min(X0, X1), max(X0, X1)
                Y0, Y1 = min(Y0, Y1), max(Y0, Y1)
                mn = [None if X0 <= -0.015 else X0, None if Y0 <= -0.015 else Y0]
                mx = [None if X1 >= 1.015 else X1, None if Y1 >= 1.015 else Y1]
                if swap:
                    mn, mx = mn[::-1], mx[::-1]
                ng = dict(g, xf=[xf_y, xf_x] if swap else [xf_x, xf_y], min=mn, max=mx)
                self.gate_edited.emit(path, ng)
            cx, cy = (max(x0, 0) + min(x1, 1)) / 2, (max(y0, 0) + min(y1, 1)) / 2
            ext = (min(x1, 1) - max(x0, 0), min(y1, 1) - max(y0, 0))
        elif native and t == "poly":
            v = np.asarray(g["vertices"], float)
            if swap:
                v = v[:, ::-1]
            roi = PolyGateROI(v.tolist(), closed=True, pen=PAL.gate, hoverPen=PAL.gate_hover)

            def done(r=roi):
                pts = [r.mapToParent(p) for p in r.getState()["points"]]
                verts = [[p.x(), p.y()] for p in pts]
                if swap:
                    verts = [[b, a] for a, b in verts]
                self.gate_edited.emit(path, dict(g, vertices=verts))
            cx, cy = v[:, 0].mean(), v[:, 1].mean()
            ext = span_through(v, cx, cy)
        elif native and t == "ellipse":
            (cx, cy), (a, b), ang = g["center"], g["axes"], g.get("angle", 0.0)
            if swap:
                cx, cy = cy, cx
                ang = 90.0 - ang
            th = math.radians(ang)
            # ROI position is its local (0,0) corner, rotated about itself
            px = cx - (a * math.cos(th) - b * math.sin(th))
            py = cy - (a * math.sin(th) + b * math.cos(th))
            roi = pg.EllipseROI((px, py), (2 * a, 2 * b), angle=ang, pen=PAL.gate,
                                hoverPen=PAL.gate_hover, removable=False)
            # pyqtgraph gives an ellipse one corner handle on its bounding box, which is
            # an awkward thing to aim at and scales both axes at once. Four handles on
            # the ellipse itself, at the ends of its two axes, is what you reach for:
            # pinch the top to change the height, the side to change the width. All four
            # scale about the centre, so the gate stays where it was put.
            for h in list(roi.getHandles()):
                roi.removeHandle(h)
            for pos in ([0.5, 1], [0.5, 0], [1, 0.5], [0, 0.5]):
                roi.addScaleHandle(pos, [0.5, 0.5])
            roi.addRotateHandle([0.854, 0.854], [0.5, 0.5])

            def done(r=roi):
                size = r.size()
                c = r.mapToParent(QtCore.QPointF(size.x() / 2, size.y() / 2))
                A, B, ANG = abs(size.x()) / 2, abs(size.y()) / 2, r.angle()
                C = [c.x(), c.y()]
                if swap:
                    C = C[::-1]
                    ANG = 90.0 - ANG
                self.gate_edited.emit(path, dict(g, center=C, axes=[A, B], angle=ANG))
            ext = (2 * a, 2 * b) if swap is False else (2 * b, 2 * a)
        if roi is not None:
            roi.sigRegionChangeFinished.connect(done)
            roi.setAcceptedMouseButtons(QtCore.Qt.LeftButton | QtCore.Qt.RightButton)
            roi.sigClicked.connect(lambda r, ev, p=path: self._roi_clicked(p, ev))
            self.addItem(roi)
            # after addItem: handle sizing needs the view box to know how big the gate
            # is in pixels
            self._style_handles(roi)
            self.gate_items.append(roi)
        else:
            # drawn on other axes (e.g. a FlowJo polygon on linear, viewed on biex): true outline, read-only
            pts = gate_outline(g, xf_x, xf_y, swap=swap)
            c = pg.PlotCurveItem(pts[:, 0], pts[:, 1], pen=PAL.readonly)
            c.setToolTip("Gate drawn on different axis scales. Switch the axes to match it, "
                         "or right-click the gate in the tree to convert it, to edit.")
            self.addItem(c)
            self.gate_items.append(c)
            inside = pts[(pts[:, 0] >= 0) & (pts[:, 0] <= 1) & (pts[:, 1] >= 0) & (pts[:, 1] <= 1)]
            cx, cy = (inside.mean(0) if len(inside) else (0.5, 0.5))
            ext = ((pts[:, 0].max() - pts[:, 0].min()), (pts[:, 1].max() - pts[:, 1].min()))
        self._label(path, stats, cx, cy, extent=ext)

    @staticmethod
    def _style_handles(roi):
        """Make the grab points obvious, without burying a small gate under them.

        pyqtgraph draws handles as small faint dots, which is fine once you know they
        are there and no help at all when you are hunting for the place to pinch. These
        are larger, filled white and outlined in the gate's own red, so a gate announces
        where it can be taken hold of.

        Size has to follow the gate, though. A singlet gate twenty pixels wide, with a
        fourteen-pixel disc on each corner, is a gate you cannot see: the handles meet
        in the middle and hide the events the gate was drawn around. Capping the radius
        at a quarter of the gate's shorter side leaves the inside of every gate visible,
        at whatever size it is drawn.
        """
        r = roi.boundingRect()
        vb = roi.getViewBox()
        side = None
        if vb is not None:
            px, py = vb.viewPixelSize()
            if px > 0 and py > 0:
                side = min(abs(r.width()) / px, abs(r.height()) / py)
        radius = HANDLE_RADIUS if side is None else max(3, min(HANDLE_RADIUS, side / 4))
        for h in roi.getHandles():
            h.radius = radius
            h.pen = PAL.handle_pen
            h.currentPen = PAL.handle_pen
            h.brush = PAL.handle_brush
            h.buildPath()
            h.update()

    def _roi_clicked(self, path, ev):
        if ev.button() == QtCore.Qt.RightButton:
            self.gate_menu.emit(path, ev.screenPos().toPoint())
        elif ev.double():
            self.gate_open.emit(path)

    # ------------------------------------------------------------------ drawing
    def set_tool(self, tool):
        self.vb.set_tool(tool)
        self._apply_tool_lock()

    def _apply_tool_lock(self):
        """While a drawing tool is held, existing gates stop taking the mouse.

        A gate on screen is an ROI, and an ROI grabs any drag that starts on top of it.
        With the rectangle tool in hand and the pointer over an existing gate, the drag
        therefore moved that gate instead of drawing the new one - so the one thing you
        could not do was draw a gate where the events are, which is the only place
        anybody wants to draw one. Sibling gates on a crowded plot were unreachable.

        The lock comes off the moment the pointer tool comes back, so editing is
        unaffected.
        """
        locked = self.vb.tool != "pointer"
        for it in self.gate_items:
            if isinstance(it, pg.ROI):
                if not hasattr(it, "_cytolux_translatable"):
                    it._cytolux_translatable = it.translatable
                    it._cytolux_buttons = it.acceptedMouseButtons()
                it.translatable = False if locked else it._cytolux_translatable
                it.setAcceptedMouseButtons(QtCore.Qt.NoButton if locked
                                           else it._cytolux_buttons)
                it.setAcceptHoverEvents(not locked)
                for h in it.getHandles():
                    if not hasattr(h, "_cytolux_buttons"):
                        h._cytolux_buttons = h.acceptedMouseButtons()
                    h.setAcceptedMouseButtons(QtCore.Qt.NoButton if locked
                                              else h._cytolux_buttons)
                    h.setVisible(not locked)
            elif isinstance(it, GateLabel):
                # A label sits above everything, so if it kept the mouse it would be a
                # hole in the plot you cannot draw a gate through.
                it.setAcceptedMouseButtons(
                    QtCore.Qt.NoButton if locked
                    else QtCore.Qt.LeftButton | QtCore.Qt.RightButton)
                it.setAcceptHoverEvents(not locked)
            elif isinstance(it, (pg.InfiniteLine, pg.LinearRegionItem)):
                if not hasattr(it, "_cytolux_movable"):
                    it._cytolux_movable = it.movable
                it.setMovable(False if locked else it._cytolux_movable)

    def _on_drawn(self, tool, geom):
        if self.ctx is None:
            return
        self.gate_created.emit(tool, geom)

    def export_png(self, path, width=3000, dpi=300, figure=True):
        """Export at a size worth putting in a figure, not a screenshot of the window.

        `figure` strips the editing furniture: drag handles come off the gates and the
        axes lose their detector prefixes, so what lands in the file is a figure rather
        than a picture of the application.

        It also repaints in ink on white. The screen palette is built for a dark canvas,
        where the gate outlines and the labels are near-white; printed on a figure's
        white paper those are nothing at all, so the whole plot is drawn again from
        `theme.FIGURE_PLOT` before the exporter sees it.

        The density grid is recomputed at the export size first. Without that, enlarging
        the picture only enlarges the blocks: the resolution of a density plot is the
        resolution of the grid it was binned on, not the size of the canvas it is
        painted onto. The PNG is then stamped with its real dpi, so Word and Illustrator
        place it at the right physical size instead of guessing at 96.
        """
        from pyqtgraph.exporters import ImageExporter
        old, old_fig = self.bins_override, self.figure_mode
        try:
            self.bins_override = int(min(2048, max(self.MIN_BINS, width)))
            self.figure_mode = bool(figure)
            PAL.set(self.figure_mode)
            self._apply_palette()
            if self.ctx is not None:
                self.show_population(self.ctx)
            if self.figure_mode:
                # The square drag handles belong to editing, not to the data. Leaving
                # them in is the difference between a screenshot and a figure.
                for h in self._handle_items():
                    h.setVisible(False)
            ex = ImageExporter(self.getPlotItem())
            ex.parameters()["width"] = int(width)
            ex.export(path)
        finally:
            self.bins_override, self.figure_mode = old, old_fig
            PAL.set(old_fig)
            self._apply_palette()
            if self.ctx is not None:
                self.show_population(self.ctx)
        img = QtGui.QImage(path)
        if not img.isNull():
            if dpi:
                per_m = int(round(dpi / 0.0254))
                img.setDotsPerMeterX(per_m)
                img.setDotsPerMeterY(per_m)
            # The author travels inside the file rather than across the picture: a
            # name printed over the data would make the figure unusable in a paper.
            for k, v in brand.png_metadata().items():
                img.setText(k, v)
            img.save(path)
        return path


def span_through(v, cx, cy):
    """How much room a polygon has at (cx, cy): the width and height of the gate there.

    The bounding box is the wrong measure and wrong in the direction that matters. A
    singlet gate is a band half the plot wide and half the plot tall whose inside is
    thirty pixels thick, so by its box it has room for any label and in fact has room
    for none. Measuring the chords through the point - how far the gate reaches left and
    right of it, and above and below it - gives the space actually available, which is
    what decides whether a label can sit there without covering the gate.
    """
    v = np.asarray(v, float)
    def chord(axis, at_other, at_self):
        a, b = v[:, axis], v[:, 1 - axis]
        n = len(v)
        cuts = []
        for i in range(n):
            j = (i + 1) % n
            b0, b1 = b[i], b[j]
            if (b0 > at_other) == (b1 > at_other):
                continue                       # this edge does not cross the line
            t = (at_other - b0) / (b1 - b0)
            cuts.append(a[i] + t * (a[j] - a[i]))
        below = [c for c in cuts if c <= at_self]
        above = [c for c in cuts if c >= at_self]
        if not below or not above:
            return 0.0
        return min(above) - max(below)
    return (chord(0, cy, cx), chord(1, cx, cy))


def _quad_name(path):
    """A corner label, not an essay. FlowJo writes a quadrant's full definition into
    its name, so the imported population is called "Q2: CD69-Brilliant Violet 605-A+ ,
    CD25-Brilliant Violet 421-A+". In the corner of a plot, "Q2" is what is wanted."""
    name = path.rsplit("/", 1)[-1]
    head = name.split(":", 1)[0].strip()
    if len(head) <= 4 and head:
        return head
    return name if len(name) <= 18 else name[:17] + "…"


def contour_levels(S, n=8):
    """Density thresholds that enclose equally spaced shares of the events.

    Contours at evenly spaced *densities* crowd into the peak and say nothing about
    where the cells are. Contours at evenly spaced *probabilities* each enclose a known
    fraction, so the spacing of the lines is itself the shape of the distribution,
    which is how these figures are meant to be read.
    """
    v = S[S > 0].ravel()
    if v.size < 2:
        return []
    order = np.sort(v)[::-1]
    cum = np.cumsum(order)
    cum /= cum[-1]
    out = []
    for f in np.linspace(1.0 / (n + 1), n / (n + 1.0), n):
        i = int(np.searchsorted(cum, f))
        lv = float(order[min(i, order.size - 1)])
        if not out or lv < out[-1]:
            out.append(lv)
    return sorted(out)


GAMMA = 0.8          # see density_levels
TOP_PERCENTILE = 99.5


def density_levels(H, smooth=True):
    """Colour levels 0..255 (0 = empty). Smoothed where events are dense; every occupied bin
    stays visible, and lone events stay small dots instead of smoothed blobs.

    Two things decide how much colour a plot has, and both were set wrongly.

    The scale was pinned to the single densest bin. On a real file that bin is almost
    never a population: it is the pile-up at the edge of the axis, where every event
    that ran off scale is stacked into one column. On an NHP scatter plot that column
    is three times denser than the lymphocyte peak, so it took the whole top of the
    ramp and left the actual cells - every population in the file - drawn in the bottom
    third, which is one flat blue.

    So the top of the ramp is taken from the data and not from the clipping. The edge
    bins are left out of the measurement: events beyond the axis were clipped onto them
    on the way in, so they are known to be a mixture of cells and everything that ran
    off scale, and they are the one place in the grid whose height means nothing. Of
    what remains, the 99.5th percentile of the occupied bins sets the top, which leaves
    a half-percent of genuinely dense bins to saturate - the core of a population, which
    should be at the end of the ramp. The pile-up still shows, drawn at the top of the
    scale instead of defining it.

    The level is then the log of the count, which is right - a cytometry population
    spans three or four orders of magnitude of density and a linear ramp shows only the
    peak - but log of a count is bottom-weighted, so the gamma reaches into the crowd
    at the low end and spreads it across cyan and green. That is what makes a shoulder
    visible.

    Neither changes a number. They change which colour a given count is drawn in.
    """
    S = _smooth2d(H) if smooth else H
    img = np.log1p(S)
    mx = _top_level(img, H)
    show = (H > 0) | (S > 0.35)
    return np.where(show, 1 + 254 * np.clip(img / mx, 0, 1) ** GAMMA, 0)


def _top_level(img, H):
    """The value that should come out red: the busiest real bin, ignoring the clipping."""
    inner_img, inner_H = img[1:-1, 1:-1], H[1:-1, 1:-1]
    for a, b in ((inner_img, inner_H), (img, H)):
        occupied = a[b > 0]
        if occupied.size:
            mx = float(np.percentile(occupied, TOP_PERCENTILE))
            if mx > 0:
                return mx
    return max(float(img.max()), 1.0)


def _smooth2d(H, sigma=None, truncate=2.5):
    """Gaussian blur of the density grid.

    Single precision and a kernel truncated at 2.5 sigma rather than scipy's default 4:
    the grid is 1024 bins across on a large window, and at the default this one call was
    the largest single cost in redrawing a plot - about 40 ms of every sample switch,
    paid again on every gate edit. A 2.5-sigma kernel carries 98.8% of the weight, and
    the difference it makes to a density image is below one level of 255.
    """
    from scipy.ndimage import gaussian_filter
    if sigma is None:
        sigma = 1.6 * H.shape[0] / 256
    return gaussian_filter(np.asarray(H, dtype=np.float32), sigma=sigma,
                           mode="nearest", truncate=truncate)
