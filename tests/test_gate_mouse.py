"""Can a gate actually be clicked, dragged and drawn? Reported from the bench.

The complaint: on FSC-H against FSC-A, with a narrow gate drawn around the singlet
diagonal, it is not possible to click inside the gate. It was true, and the cause was
not the narrowness itself but what pyqtgraph puts on top of a polygon. Each edge of a
PolyLineROI is a child item that claims the mouse within four pixels of the line and
answers a click by inserting a vertex. A singlet gate is two long edges a few pixels
apart, so the edges are the whole interior: every click inside landed on an edge, which
meant

  - double-clicking into the population did nothing,
  - right-clicking raised no menu,
  - dragging the gate did not move it, because the edge takes the drag and discards it,
  - and the gate silently gained two vertices per click, which were written back to the
    workspace. Four clicks took a four-vertex singlet gate to twelve.

The last of those is the serious one: a gating application quietly rewriting the gate
definition the user drew. None of it was covered by a test, because nothing in the suite
had ever sent a mouse event - every test called the handlers directly, which proves the
handlers work and says nothing about whether the click reaches them.

These tests drive the real press/move/release stream. See tests/mouse.py.
"""
import numpy as np
import pytest

pytest.importorskip("PySide6")

from PySide6 import QtCore

from cytolux import transforms as tx
from cytolux.engine import Workspace
from cytolux.plot import GatePlot

from helpers import FakeSample, attach
from mouse import at, click, double_click, drag, rois, unthrottled, vertex_count

T = 262144.0
LIN = tx.linear(T)


def singlets(n=20000, seed=3):
    """FSC-A against FSC-H: one tight diagonal, which is what a singlet gate encloses."""
    rng = np.random.default_rng(seed)
    a = rng.normal(0.45 * T, 0.06 * T, n)
    return {"FSC-A": a, "FSC-H": a * 0.95 + rng.normal(0, 0.012 * T, n)}


def poly(vertices):
    return {"type": "poly", "dims": ["FSC-A", "FSC-H"], "xf": [LIN, LIN],
            "vertices": vertices}


def box(x0, y0, x1, y1):
    return {"type": "rect", "dims": ["FSC-A", "FSC-H"], "xf": [LIN, LIN],
            "min": [x0, y0], "max": [x1, y1]}


# The reported shape: a band 0.05 of the axis thick along the diagonal, which on a
# 700-pixel plot is about 35 pixels - wide enough to see, far too narrow to survive
# two eight-pixel edge strips.
NARROW_POLY = poly([[0.10, 0.095], [0.90, 0.875], [0.90, 0.925], [0.10, 0.145]])
WIDE_POLY = poly([[0.20, 0.20], [0.80, 0.20], [0.80, 0.80], [0.20, 0.80]])
NARROW_RECT = box(0.40, 0.10, 0.43, 0.90)     # about 19 pixels wide
WIDE_RECT = box(0.20, 0.10, 0.80, 0.90)


@pytest.fixture(scope="module")
def app():
    from PySide6 import QtWidgets
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def make_plot(app):
    """Build a plot showing `gates`, and hand back the plot with its signals recorded."""
    built = []

    def build(gates, size=700):
        ws = Workspace()
        for i, g in enumerate(gates):
            ws.add_pop("root", f"G{i}", g)
        s = attach(ws, FakeSample("singlets.fcs", singlets()))
        p = GatePlot()
        p.resize(size, size)
        p.show()
        p.show_population(dict(ws=ws, sample=s, pop="root", x="FSC-A", y="FSC-H",
                               xf_x=LIN, xf_y=LIN,
                               gates=[(f"/G{i}", ws.gate_for(f"/G{i}", s.name))
                                      for i in range(len(gates))]))
        log = {"opened": [], "menu": [], "edited": [], "created": [], "refused": []}
        p.gate_open.connect(log["opened"].append)
        p.gate_menu.connect(lambda path, pos: log["menu"].append(path))
        p.gate_edited.connect(lambda path, g: log["edited"].append(g))
        p.gate_created.connect(lambda tool, geom: log["created"].append(geom))
        p.vb.draw_rejected.connect(log["refused"].append)
        built.append(p)
        return p, ws, log

    with unthrottled():
        yield build
    for p in built:
        p.close()


# --- inside a narrow gate -----------------------------------------------------------
# Points chosen to sit inside the band at several places along it, including right up
# against an edge, because that is where the user's hand actually lands.
INSIDE_NARROW_POLY = [(0.20, 0.215), (0.50, 0.500), (0.50, 0.510), (0.80, 0.785)]


@pytest.mark.parametrize("x,y", INSIDE_NARROW_POLY)
def test_double_click_inside_a_narrow_polygon_opens_it(make_plot, x, y):
    p, _, log = make_plot([NARROW_POLY])
    double_click(p, x, y)
    assert log["opened"] == ["/G0"], "the click never reached the gate"


@pytest.mark.parametrize("x,y", INSIDE_NARROW_POLY)
def test_clicking_inside_a_narrow_polygon_does_not_rewrite_it(make_plot, x, y):
    """The data-integrity half: a click must not change the gate the user drew."""
    p, _, log = make_plot([NARROW_POLY])
    roi = rois(p)[0]
    before = vertex_count(roi)
    for _ in range(4):
        click(p, x, y)
    assert vertex_count(roi) == before, "clicking inside the gate added vertices"
    assert log["edited"] == [], "clicking inside the gate saved a changed gate"


def test_right_click_inside_a_narrow_polygon_raises_the_gate_menu(make_plot):
    p, _, log = make_plot([NARROW_POLY])
    click(p, 0.5, 0.505, button=QtCore.Qt.RightButton)
    assert log["menu"] == ["/G0"]


def test_a_narrow_polygon_can_be_dragged(make_plot):
    """The edges used to take the drag and throw it away, so the gate was stuck."""
    p, _, log = make_plot([NARROW_POLY])
    drag(p, (0.5, 0.505), (0.55, 0.555))
    assert log["edited"], "dragging inside the gate did not move it"
    moved = np.asarray(log["edited"][-1]["vertices"], float)
    start = np.asarray(NARROW_POLY["vertices"], float)
    assert np.all(moved[:, 0] > start[:, 0]), "gate did not follow the pointer"
    assert len(moved) == len(start), "the drag changed the outline as well"


def test_a_narrow_rectangle_can_be_clicked_and_dragged(make_plot):
    p, _, log = make_plot([NARROW_RECT])
    double_click(p, 0.415, 0.5)
    assert log["opened"] == ["/G0"]
    drag(p, (0.415, 0.5), (0.515, 0.5))
    assert log["edited"], "the rectangle did not move"
    g = log["edited"][-1]
    width = g["max"][0] - g["min"][0]
    assert width == pytest.approx(0.03, abs=0.005), "the drag resized instead of moving"


# --- a wide gate must keep working --------------------------------------------------

def test_a_wide_polygon_still_opens_and_moves(make_plot):
    p, _, log = make_plot([WIDE_POLY])
    double_click(p, 0.5, 0.5)
    assert log["opened"] == ["/G0"]
    # Off the label, which sits in the middle of a gate this size and is draggable in
    # its own right; anywhere else inside the gate still takes hold of the gate.
    drag(p, (0.3, 0.3), (0.35, 0.35))
    assert log["edited"]


# --- editing the outline on purpose -------------------------------------------------

def test_alt_click_on_an_edge_still_inserts_a_vertex(make_plot):
    """Vertex insertion is not removed, only taken off the plain click. Alt is the
    deliberate gesture, so the outline can still be refined on a gate already drawn."""
    p, _, _ = make_plot([NARROW_POLY])
    roi = rois(p)[0]
    before = vertex_count(roi)
    click(p, 0.5, 0.485, modifiers=QtCore.Qt.AltModifier)
    assert vertex_count(roi) == before + 1


def test_dragging_a_vertex_still_edits_the_gate(make_plot):
    p, _, log = make_plot([NARROW_POLY])
    roi = rois(p)[0]
    h = roi.getHandles()[0]
    start = p.vb.mapSceneToView(h.scenePos())
    drag(p, (start.x(), start.y()), (start.x() + 0.05, start.y() + 0.05))
    assert log["edited"], "a vertex could not be dragged"


# --- drawing ------------------------------------------------------------------------

def test_a_thin_gate_can_be_drawn(make_plot):
    """The old test was `width > 0.005` of the x axis. A deliberate thin gate on a large
    plot fell under it and vanished with no message, so the user drew it again and again
    and nothing appeared."""
    p, _, log = make_plot([], size=1400)
    p.set_tool("rect")
    drag(p, (0.5, 0.1), (0.506, 0.9))
    assert log["created"], f"thin gate refused: {log['refused']}"
    left, top, right, bottom = log["created"][-1]
    assert right - left == pytest.approx(0.006, abs=0.002)


def test_a_slip_of_the_hand_does_not_become_a_gate(make_plot):
    """Two pixels across and twenty down is a slipped click, not a gate - but it is far
    enough to register as a drag, so it has to be refused out loud rather than dropped."""
    p, _, log = make_plot([], size=700)
    p.set_tool("rect")
    drag(p, (0.5, 0.5), (0.503, 0.53))
    assert log["created"] == []
    assert any("narrow" in r.lower() for r in log["refused"]), log["refused"]


def test_a_flat_swipe_does_not_become_a_gate_of_no_height(make_plot):
    """Height was never checked at all, so a horizontal swipe produced a gate of zero
    area: saved, listed in the tree, and matching no events for the rest of time."""
    p, _, log = make_plot([], size=700)
    p.set_tool("rect")
    drag(p, (0.3, 0.5), (0.7, 0.5))
    assert log["created"] == []
    assert any("flat" in r.lower() for r in log["refused"]), log["refused"]


def test_the_draw_threshold_follows_pixels_not_axis_fraction(make_plot):
    """The same gate, in axis units, refused on a small plot and accepted on a large
    one - because what matters is whether there is anything on screen to see or grab."""
    small, _, small_log = make_plot([], size=400)
    small.set_tool("rect")
    drag(small, (0.5, 0.1), (0.506, 0.9))
    big, _, big_log = make_plot([], size=1400)
    big.set_tool("rect")
    drag(big, (0.5, 0.1), (0.506, 0.9))
    assert small_log["created"] == []
    assert big_log["created"]


def test_a_gate_can_be_drawn_on_top_of_an_existing_one(make_plot):
    """An ROI grabs any drag starting on top of it, so with the rectangle tool in hand
    the drag moved the gate underneath instead of drawing. The one place you could not
    draw a gate was where the events are."""
    p, _, log = make_plot([WIDE_RECT])
    p.set_tool("rect")
    drag(p, (0.3, 0.3), (0.6, 0.6))
    assert log["created"], "drawing over an existing gate moved it instead"
    assert log["edited"] == [], "the existing gate was moved"


def test_the_pointer_tool_hands_the_gates_back(make_plot):
    """The lock is only for as long as a drawing tool is held."""
    p, _, log = make_plot([WIDE_RECT])
    p.set_tool("rect")
    p.set_tool("pointer")
    drag(p, (0.3, 0.3), (0.35, 0.3))
    assert log["edited"], "gates stayed locked after the tool was put down"


def test_a_redraw_does_not_release_the_lock(make_plot):
    """Gate items are rebuilt on every redraw, so the lock has to be re-applied to the
    new ones or it lapses the first time a statistic changes."""
    p, ws, log = make_plot([WIDE_RECT])
    p.set_tool("rect")
    p.show_population(p.ctx)
    drag(p, (0.3, 0.3), (0.6, 0.6))
    assert log["created"]
    assert log["edited"] == []


# --- handles ------------------------------------------------------------------------

def test_handles_shrink_so_they_cannot_bury_a_small_gate(make_plot):
    """Four fourteen-pixel discs on a nineteen-pixel gate meet in the middle and hide
    the events the gate was drawn around."""
    narrow, _, _ = make_plot([NARROW_RECT])
    wide, _, _ = make_plot([WIDE_RECT])
    r_narrow = {h.radius for h in rois(narrow)[0].getHandles()}
    r_wide = {h.radius for h in rois(wide)[0].getHandles()}
    assert max(r_narrow) < max(r_wide)
    assert min(r_narrow) >= 3, "handles must stay big enough to aim at"
    assert max(r_wide) == pytest.approx(7)
