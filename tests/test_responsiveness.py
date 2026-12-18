"""Clicking from one sample to the next. Reported from the bench: it does not keep up.

Three things were making a switch cost more than it needed to, and all three are
measured here rather than asserted by eye.

The first is that every row the selection passed through got a full redraw. Arrowing
down a 96-well plate queued ninety-six of them and ran every one, so the plot trailed
the keyboard by seconds; ninety-five were of wells nobody asked to see.

The second is that gating a sample transformed the same column once per gate. A tree
asks the same question of the same axis repeatedly - five gates standing on two
compensated channels is an ordinary CAR panel - and a biex transform of a column of
150,000 events is not cheap enough to do five times.

The third is that the counts behind the tree, the gate labels and the toolbar were
computed three times for one drawing of one plot.
"""
import numpy as np
import pytest

pytest.importorskip("PySide6")

from cytolux import transforms as tx
from cytolux.engine import Workspace, build_masks

from helpers import FakeSample, attach

T = 262144.0


def panel(n=4000, seed=1):
    rng = np.random.default_rng(seed)
    return {c: rng.normal(0.4 * T, 0.1 * T, n) for c in ("FSC-A", "CD4", "CD8")}


def box(dims, lo=0.2, hi=0.9, xf=None):
    xf = xf or tx.biex(T)
    return {"type": "rect", "dims": list(dims), "xf": [dict(xf), dict(xf)],
            "min": [lo, lo], "max": [hi, hi]}


# --- the transform cache --------------------------------------------------------

@pytest.fixture
def tree():
    """Five gates standing on two channels: the shape of a real CAR panel."""
    ws = Workspace()
    ws.add_pop("root", "Lymphs", box(("FSC-A", "CD4")))
    ws.add_pop("/Lymphs", "CD4", box(("CD4", "CD8"), 0.3, 0.95))
    ws.add_pop("/Lymphs", "CD8", box(("CD4", "CD8"), 0.1, 0.4))
    ws.add_pop("/Lymphs/CD4", "CD4 CAR", box(("CD4", "CD8"), 0.5, 0.99))
    ws.add_pop("/Lymphs/CD8", "CD8 CAR", box(("CD4", "CD8"), 0.5, 0.99))
    s = attach(ws, FakeSample("one.fcs", panel()))
    return ws, s


def test_a_channel_is_transformed_once_per_tree_walk(tree, monkeypatch):
    """Not once per gate. The same (channel, scale) is asked for by four of these five
    gates, and the answer does not change between them."""
    ws, s = tree
    calls = []
    real = tx.apply

    def counted(spec, x):
        calls.append((spec["kind"], len(np.atleast_1d(x))))
        return real(spec, x)

    monkeypatch.setattr(tx, "apply", counted)
    ws.masks(s)
    full = [c for c in calls if c[1] == s.event_count]
    assert len(full) == 3, \
        "expected one transform per channel on the tree (3), got %d" % len(full)


def test_the_cache_does_not_change_any_mask(tree):
    """Speed is worth nothing if it moves a number. The masks have to be identical to
    the ones built by transforming afresh for every gate."""
    ws, s = tree
    fast = ws.masks(s)
    ed = ws.events(s)
    plain = build_masks(ed, ws.pops, lambda p: ws.gate_for(p["path"], s.name))
    assert set(fast) == set(plain)
    for path in plain:
        assert np.array_equal(fast[path], plain[path]), path


def test_two_scales_on_one_channel_are_told_apart():
    """The cache is keyed by channel *and* scale. Keying it by channel alone would
    answer a log-axis gate with the linear-axis numbers, which is a wrong population
    with no error to show for it."""
    ws = Workspace()
    ws.add_pop("root", "Lin", box(("CD4", "CD8"), 0.2, 0.9, xf=tx.linear(T)))
    ws.add_pop("root", "Biex", box(("CD4", "CD8"), 0.2, 0.9, xf=tx.biex(T)))
    s = attach(ws, FakeSample("one.fcs", panel()))
    m = ws.masks(s)
    assert int(m["/Lin"].sum()) != int(m["/Biex"].sum()), \
        "the two scales produced the same population, so one of them used the other's numbers"


# --- the statistics cache --------------------------------------------------------

def test_statistics_are_computed_once_per_sample(tree, monkeypatch):
    ws, s = tree
    built = []
    real = Workspace.masks
    monkeypatch.setattr(Workspace, "masks", lambda self, sam: built.append(sam.name) or real(self, sam))
    for _ in range(3):
        ws.stats(s)
    assert len(built) == 1, "the masks were rebuilt for a cached statistic"


def test_editing_a_gate_throws_the_statistics_away(tree):
    """A cache that outlives the thing it describes is worse than no cache."""
    ws, s = tree
    before = ws.stats(s)["/Lymphs"][0]
    ws.pop("/Lymphs")["gate"] = box(("FSC-A", "CD4"), 0.0, 0.5)
    ws.changed()
    assert ws.stats(s)["/Lymphs"][0] != before


def test_switching_compensation_throws_the_statistics_away(tree):
    ws, s = tree
    ws.stats(s)
    ws.comp_mode = "none"
    ws.changed(events=True)
    assert s.name not in ws._stats


# --- coalescing the clicks --------------------------------------------------------

@pytest.fixture(scope="module")
def app():
    from PySide6 import QtWidgets
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def win(app):
    from cytolux.app import MainWindow
    from cytolux.engine import EventData
    w = MainWindow()
    for i in range(6):
        s = FakeSample("s%d.fcs" % i, panel(seed=i))
        w.ws.samples.append(s)
        w.ws._events[s.name] = EventData(s, None)
    w.ws.add_pop("root", "Cells", box(("CD4", "CD8")))
    w._fill_samples()
    yield w
    w.dirty = False
    w.close()


def test_running_the_selection_through_a_plate_draws_once(win, monkeypatch):
    """The complaint. Nine rows passed through on the way to the tenth are nine
    samples nobody asked to see."""
    drawn = []
    monkeypatch.setattr(win, "refresh", lambda: drawn.append(win.cur_sample.name))
    for row in range(1, 6):
        win._sample_changed(row)
    assert drawn == [], "a redraw ran before the selection had settled"
    win.flush_sample_change()
    assert drawn == ["s5.fcs"], "expected one redraw, of the sample it stopped on"


def test_the_sample_it_stops_on_is_the_one_that_is_drawn(win):
    win._sample_changed(4)
    win._sample_changed(2)
    win.flush_sample_change()
    assert win.cur_sample.name == "s2.fcs"


def test_an_empty_selection_clears_the_sample(win):
    win._sample_changed(-1)
    win.flush_sample_change()
    assert win.cur_sample is None


def test_opening_files_draws_at_once(win):
    """Coalescing is for a click-through. Opening a workspace is not one, and a window
    that sat blank for its first frame would read as a failure to load."""
    win._fill_samples()
    assert win.cur_sample is not None, "nothing was drawn after the files were opened"


def test_the_next_sample_along_is_read_ahead(win):
    """Stepping through a plate is a walk in one direction, so the next sample is known
    before it is asked for."""
    win._sample_changed(1)
    win.flush_sample_change()
    win._sample_changed(2)
    win.flush_sample_change()
    win._prefetch()
    assert "s3.fcs" in win.ws._stats, "the sample ahead was not read while idle"


def test_reading_ahead_follows_the_direction_of_travel(win):
    win._sample_changed(4)
    win.flush_sample_change()
    win._sample_changed(3)
    win.flush_sample_change()
    assert win._prefetch_row == 2, "walking backwards, it read the wrong way"


def test_reading_ahead_gives_way_to_the_user(win):
    """A prefetch must never make the next click wait for it."""
    win._sample_changed(1)
    win.flush_sample_change()
    win._prefetch_row = 5
    win._sample_changed(3)          # the user has moved on; a switch is pending
    win._prefetch()
    assert "s5.fcs" not in win.ws._stats
