"""Moving a gate's label without moving the gate. Reported from the bench.

The complaint: the name and percentage are printed in the middle of the gate, and on
any real plot that is the wrong place. Siblings on a crowded scatter write over each
other; a singlet gate is thinner than its own label, so the text covers the events the
gate was drawn around. The only way to get a label out of the way was to drag the gate,
which is to change the measurement in order to tidy the picture.

Two things had to be true at once, and they pull against each other. A label has to be
on top of its gate to be grabbable - and a gate has to stay draggable from the inside,
which is the fix that went in for the narrow-gate complaint before this one. The
resolution: a label that does not fit inside its gate is parked just clear of it, so on
exactly the gates where the conflict would bite, there is no overlap to fight over.

These tests drive the real press/move/release stream; see tests/mouse.py.
"""
import numpy as np
import pytest

pytest.importorskip("PySide6")

import pyqtgraph as pg

from cytolux import transforms as tx
from cytolux.engine import Workspace
from cytolux.plot import GatePlot, GateLabel, span_through

from helpers import FakeSample, attach
from mouse import drag, unthrottled

T = 262144.0
LIN = tx.linear(T)


def blob(n=8000, seed=5):
    rng = np.random.default_rng(seed)
    a = rng.normal(0.5 * T, 0.09 * T, n)
    return {"FSC-A": a, "FSC-H": a * 0.95 + rng.normal(0, 0.02 * T, n)}


def poly(vertices):
    return {"type": "poly", "dims": ["FSC-A", "FSC-H"], "xf": [LIN, LIN],
            "vertices": vertices}


def box(x0, y0, x1, y1):
    return {"type": "rect", "dims": ["FSC-A", "FSC-H"], "xf": [LIN, LIN],
            "min": [x0, y0], "max": [x1, y1]}


WIDE = box(0.20, 0.20, 0.80, 0.80)
# The singlet shape: a band across the plot whose inside is a few pixels thick.
NARROW = poly([[0.10, 0.095], [0.90, 0.875], [0.90, 0.925], [0.10, 0.145]])


@pytest.fixture(scope="module")
def app():
    from PySide6 import QtWidgets
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def make_plot(app):
    built = []

    def build(gates, size=700):
        ws = Workspace()
        for i, g in enumerate(gates):
            ws.add_pop("root", "G%d" % i, g)
        s = attach(ws, FakeSample("blob.fcs", blob()))
        p = GatePlot()
        p.resize(size, size)
        p.show()
        p.show_population(dict(ws=ws, sample=s, pop="root", x="FSC-A", y="FSC-H",
                               xf_x=LIN, xf_y=LIN,
                               gates=[("/G%d" % i, ws.gate_for("/G%d" % i, s.name))
                                      for i in range(len(gates))]))
        log = {"moved": [], "edited": [], "opened": [], "menu": []}
        p.label_moved.connect(lambda path, off: log["moved"].append((path, off)))
        p.gate_edited.connect(lambda path, g: log["edited"].append(g))
        p.gate_open.connect(log["opened"].append)
        p.gate_menu.connect(lambda path, pos: log["menu"].append(path))
        built.append(p)
        return p, ws, log

    with unthrottled():
        yield build
    for p in built:
        p.close()


def labels(plot):
    return [it for it in plot.gate_items if isinstance(it, GateLabel)]


def label_pos(plot, path="/G0"):
    t = [it for it in labels(plot) if it.path == path][0]
    return (t.pos().x(), t.pos().y())


# --- the complaint ------------------------------------------------------------------

def test_dragging_a_label_moves_the_label(make_plot):
    p, _, log = make_plot([WIDE])
    before = label_pos(p)
    drag(p, (0.5, 0.5), (0.62, 0.66))
    after = label_pos(p)
    assert after != before, "the label did not move"
    assert after[0] == pytest.approx(before[0] + 0.12, abs=0.01)
    assert after[1] == pytest.approx(before[1] + 0.16, abs=0.01)


def test_dragging_a_label_does_not_move_the_gate(make_plot):
    """The whole point. A label is part of the picture; a gate is the measurement."""
    p, _, log = make_plot([WIDE])
    drag(p, (0.5, 0.5), (0.62, 0.66))
    assert log["edited"] == [], "moving the label rewrote the gate"


def test_the_new_position_is_reported_once_the_drag_ends(make_plot):
    p, _, log = make_plot([WIDE])
    drag(p, (0.5, 0.5), (0.62, 0.66))
    assert len(log["moved"]) == 1, "expected one report at the end of the drag"
    path, (dx, dy) = log["moved"][0]
    assert path == "/G0"
    assert (dx, dy) == pytest.approx((0.12, 0.16), abs=0.01)


def test_the_offset_is_remembered_across_a_redraw(make_plot):
    """A label nudged clear of its neighbours has to stay there when the sample
    changes, or the work is undone on every click."""
    p, ws, _ = make_plot([WIDE])
    ws.label_offsets["/G0"] = (0.2, -0.1)
    p.show_population(p.ctx)
    x, y = label_pos(p)
    assert (x, y) == pytest.approx((0.7, 0.4), abs=0.01)


# --- clicks still belong to the gate -------------------------------------------------

def test_a_click_on_the_label_still_opens_the_population(make_plot):
    """To the eye the label is part of the gate, so a double-click on it has to do what
    a double-click on the gate does."""
    from mouse import double_click
    p, _, log = make_plot([WIDE])
    double_click(p, 0.5, 0.5)
    assert log["opened"] == ["/G0"]


def test_a_right_click_on_the_label_opens_the_gate_menu(make_plot):
    from PySide6 import QtCore
    from mouse import click
    p, _, log = make_plot([WIDE])
    click(p, 0.5, 0.5, button=QtCore.Qt.RightButton)
    assert log["menu"] == ["/G0"]


# --- the narrow gate, where the two fixes meet ---------------------------------------

def test_a_label_too_big_for_its_gate_is_parked_clear_of_it(make_plot):
    p, _, _ = make_plot([NARROW])
    t = labels(p)[0]
    assert t.offset[1] != 0.0, "the label is still sitting on top of a gate it dwarfs"
    assert t.pos().y() > 0.5, "parked below the gate, over the data"


def test_a_label_that_fits_stays_in_the_middle_of_its_gate(make_plot):
    p, _, _ = make_plot([WIDE])
    t = labels(p)[0]
    assert t.offset == (0.0, 0.0)
    assert (t.pos().x(), t.pos().y()) == pytest.approx((0.5, 0.5), abs=0.01)


def test_a_narrow_gate_is_still_draggable_from_the_inside(make_plot):
    """The fix for the previous complaint. If the label stayed centred it would be the
    only thing under the pointer, and the gate would be stuck again."""
    p, _, log = make_plot([NARROW])
    drag(p, (0.5, 0.505), (0.55, 0.555))
    assert log["edited"], "the label took the drag that should have moved the gate"


def test_a_label_the_user_placed_is_not_parked_again(make_plot):
    p, ws, _ = make_plot([NARROW])
    ws.label_offsets["/G0"] = (0.1, 0.02)
    p.show_population(p.ctx)
    assert labels(p)[0].offset == pytest.approx((0.1, 0.02))


# --- the measurement of room ---------------------------------------------------------

def test_a_diagonal_band_is_measured_by_its_thickness_not_its_box():
    """The bounding box of a singlet gate is most of the plot and says nothing about
    whether anything fits inside it."""
    v = np.array(NARROW["vertices"])
    w, h = span_through(v, v[:, 0].mean(), v[:, 1].mean())
    box = (v[:, 0].max() - v[:, 0].min(), v[:, 1].max() - v[:, 1].min())
    assert box == pytest.approx((0.8, 0.83), abs=0.01), "the box really is that big"
    # Cut the band in either direction through its middle and you cross a few hundredths
    # of the axis: a diagonal band is narrow horizontally as well as vertically, which
    # is why the box is no guide at all.
    assert w < 0.12 and h < 0.12


def test_a_square_is_measured_as_itself():
    v = np.array([[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]])
    assert span_through(v, 0.5, 0.5) == pytest.approx((0.6, 0.6))


def test_a_point_outside_the_polygon_has_no_room():
    v = np.array([[0.2, 0.2], [0.4, 0.2], [0.4, 0.4], [0.2, 0.4]])
    assert span_through(v, 0.9, 0.9) == (0.0, 0.0)


# --- while a drawing tool is held ------------------------------------------------------

def test_a_label_does_not_block_drawing_a_new_gate(make_plot):
    """A label sits above everything. If it kept the mouse with the rectangle tool in
    hand, it would be a hole in the plot you cannot draw a gate through - and it would
    be right over the densest part of the data, which is where gates get drawn."""
    p, _, log = make_plot([WIDE])
    created = []
    p.gate_created.connect(lambda tool, geom: created.append(geom))
    p.set_tool("rect")
    drag(p, (0.45, 0.45), (0.60, 0.60))
    assert created, "the label swallowed the drag that should have drawn a gate"
