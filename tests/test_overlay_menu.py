"""Select wells, right-click, overlay them. Asked for from the bench.

Comparing one marker across a dose series or a time course is the commonest thing
anyone does with a plate, and the samples are already selected when the question is
asked - so the question should be answerable where they are, rather than by leaving the
list, finding the Overlay tab and setting the source to the selection by hand.

The median marks are the other half of it. A stack of curves is only an answer if the
drift can be read off it, and comparing peak positions by eye across eight curves is
guesswork: the eye goes to the tallest curve, not to the one that moved.
"""
import numpy as np
import pytest

pytest.importorskip("PySide6")

import pyqtgraph as pg

from cytolux import transforms as tx

from helpers import FakeSample

T = 262144.0


def shifted(i, n=4000, seed=0):
    """A population that walks up the axis with i: a dose series, in other words."""
    rng = np.random.default_rng(seed + i)
    return {"FSC-A": rng.normal(0.4 * T, 0.05 * T, n),
            "CD4": rng.normal((0.2 + 0.08 * i) * T, 0.03 * T, n),
            "CD8": rng.normal(0.3 * T, 0.05 * T, n)}


@pytest.fixture(scope="module")
def app():
    from PySide6 import QtWidgets
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def win(app):
    from cytolux.app import MainWindow
    from cytolux.engine import EventData
    w = MainWindow()
    for i in range(8):
        s = FakeSample("dose%d.fcs" % i, shifted(i))
        w.ws.samples.append(s)
        w.ws._events[s.name] = EventData(s, None)
    w._fill_samples()
    yield w
    w.dirty = False
    w.close()


def select(w, rows):
    w.sample_list.clearSelection()
    for r in rows:
        w.sample_list.item(r).setSelected(True)


def menu_texts(w, rows):
    m = w._build_sample_menu(rows)
    out = []
    for a in m.actions():
        out.append(a.text())
        if a.menu():
            out += [x.text() for x in a.menu().actions()]
    return out


# --- the route in --------------------------------------------------------------------

def test_the_sample_menu_offers_a_histogram_overlay(win):
    select(win, [0, 1, 2])
    assert any("Histogram overlay" in t for t in menu_texts(win, [0, 1, 2]))


def test_the_menu_says_how_many_samples_it_will_draw(win):
    assert any("3 samples" in t for t in menu_texts(win, [0, 1, 2]))


def test_the_channels_on_the_axes_are_offered_first(win):
    """Twenty-three marker names is a list nobody reads. What is on the plot already is
    nearly always what is being compared."""
    texts = menu_texts(win, [0, 1])
    i_axis = next(i for i, t in enumerate(texts) if win.cb_x.currentData() in t)
    i_other = next(i for i, t in enumerate(texts) if "CD8" in t)
    assert i_axis < i_other or win.cb_x.currentData() == "CD8"


def test_the_removal_action_is_still_there(win):
    assert any("Remove" in t for t in menu_texts(win, [0]))


# --- what it does --------------------------------------------------------------------

def test_overlaying_draws_one_curve_per_selected_sample(win):
    win.overlay_samples([0, 1, 2], "CD4")
    assert len(win.overlay.series) == 3


def test_it_draws_the_samples_that_were_asked_for(win):
    win.overlay_samples([5, 6], "CD4")
    labels = " ".join(s.label for s in win.overlay.series)
    assert "dose5" in labels and "dose6" in labels and "dose0" not in labels


def test_it_switches_to_the_overlay_tab(win):
    win.tabs.setCurrentIndex(0)
    win.overlay_samples([0, 1], "CD4")
    assert win.tabs.currentIndex() == win.TAB_OVERLAY


def test_it_puts_the_channel_that_was_chosen_on_the_axis(win):
    win.overlay_samples([0, 1], "CD8")
    assert win.overlay.cb_channel.currentData() == "CD8"


def test_every_curve_gets_its_own_colour(win):
    win.overlay_samples([0, 1, 2, 3], "CD4")
    assert len({s.colour for s in win.overlay.series}) == 4


def test_a_few_samples_are_overlaid_and_many_are_stacked(win):
    """Past about six curves an overlaid plot is a thicket, and the drift - the reason
    for asking - is the one thing it hides."""
    win.overlay_samples(list(range(3)), "CD4")
    assert win.overlay.cb_layout.currentIndex() == 0
    win.overlay_samples(list(range(8)), "CD4")
    assert win.overlay.cb_layout.currentIndex() == 1


def test_the_layout_can_still_be_asked_for_outright(win):
    win.overlay_samples([0, 1], "CD4", stacked=True)
    assert win.overlay.cb_layout.currentIndex() == 1


def test_overlaying_leaves_the_selection_as_it_found_it(win):
    win.overlay_samples([2, 3], "CD4")
    rows = sorted(i.row() for i in win.sample_list.selectedIndexes())
    assert rows == [2, 3]


# --- the drift itself ------------------------------------------------------------------

def test_the_curves_climb_the_axis_with_the_dose(win):
    """The fixture is a population walking up the axis. If the medians do not come back
    in order, the overlay is not showing what is in the data."""
    win.overlay_samples(list(range(5)), "CD4")
    meds = [s.median for s in win.overlay.series]
    assert meds == sorted(meds)
    assert meds[-1] > meds[0] * 1.5


def test_each_curve_is_marked_at_its_median(win):
    win.overlay.chk_med.setChecked(True)
    win.overlay_samples([0, 1, 2], "CD4")
    xf = win.ws.xform("CD4", win.ws.samples[0])
    marks = _median_marks(win)
    assert len(marks) == 3
    for s, x in zip(win.overlay.series, sorted(marks)):
        assert x == pytest.approx(float(tx.apply(xf, s.median)), abs=0.02)


def test_the_marks_can_be_turned_off(win):
    win.overlay_samples([0, 1, 2], "CD4")
    win.overlay.chk_med.setChecked(False)
    win.overlay.draw()
    assert _median_marks(win) == []


def test_a_median_off_the_end_of_the_axis_is_not_drawn(win):
    """Nothing is gained by a mark on the frame, and a tick at x=0 reads as a real
    population sitting at the bottom of the scale."""
    from cytolux.engine import EventData
    s = FakeSample("offscale.fcs", {"FSC-A": np.full(500, 0.3 * T),
                                    "CD4": np.full(500, 50.0 * T),
                                    "CD8": np.full(500, 0.3 * T)})
    win.ws.samples.append(s)
    win.ws._events[s.name] = EventData(s, None)
    win._fill_samples()
    win.overlay_samples([win.sample_list.count() - 1], "CD4")
    assert _median_marks(win) == []


def _median_marks(win):
    """The x of each dashed vertical tick on the overlay plot."""
    from PySide6 import QtCore
    out = []
    for it in win.overlay.plot.getPlotItem().items:
        if not isinstance(it, pg.PlotCurveItem):
            continue
        x, y = it.getData()
        if x is None or len(x) != 2 or x[0] != x[1]:
            continue
        if it.opts["pen"].style() == QtCore.Qt.DashLine:
            out.append(float(x[0]))
    return out
