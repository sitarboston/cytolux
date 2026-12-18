"""Adding a statistic to a plate froze the window. Reported from the bench.

An intensity statistic - a geometric mean MFI, say - needs the sample's events: on a
96-well plate that is a gigabyte off disk, gated, and then done again for the next well
because only six samples' events fit in memory. One column over 96 wells measured eight
seconds the first time. That part is real work and some of it is unavoidable.

What was not real work was doing it again on every redraw. The table was rebuilt from
nothing every time it was shown - on each visit to the tab, each gate edit, each new
column - and each rebuild cost another three seconds for numbers that had not changed.

So: the values are cached and thrown away when something they depend on changes, and
the first pass reports where it has got to and can be stopped.
"""
import numpy as np
import pytest

pytest.importorskip("PySide6")

from cytolux import transforms as tx
from cytolux.engine import Workspace, compute_stat

from helpers import FakeSample, attach

T = 262144.0


def panel(n=2000, seed=0):
    rng = np.random.default_rng(seed)
    return {c: rng.normal(0.4 * T, 0.1 * T, n) for c in ("FSC-A", "CD4", "CD8")}


def box(lo=0.1, hi=0.95):
    xf = tx.biex(T)
    return {"type": "rect", "dims": ["CD4", "CD8"], "xf": [dict(xf), dict(xf)],
            "min": [lo, lo], "max": [hi, hi]}


MFI = {"pop": "/Cells", "stat": "Geometric mean", "channel": "CD4"}


@pytest.fixture
def ws():
    w = Workspace()
    w.add_pop("root", "Cells", box())
    for i in range(4):
        attach(w, FakeSample("s%d.fcs" % i, panel(seed=i)))
    return w


def test_a_statistic_is_computed_once(ws, monkeypatch):
    s = ws.samples[0]
    calls = []
    import cytolux.engine as eng
    real = eng.compute_stat
    monkeypatch.setattr(eng, "compute_stat", lambda w, sam, d: calls.append(1) or real(w, sam, d))
    for _ in range(5):
        ws.stat_value(s, MFI)
    assert len(calls) == 1, "the table recomputed a value it already had"


def test_the_cached_value_is_the_computed_value(ws):
    """A cache that answers differently from the thing it is standing in for is worse
    than no cache at all."""
    for s in ws.samples:
        assert ws.stat_value(s, MFI) == compute_stat(ws, s, MFI)


def test_each_sample_keeps_its_own_value(ws):
    vals = [ws.stat_value(s, MFI) for s in ws.samples]
    assert len(set(vals)) == len(vals), "one sample's number was handed to another"


def test_two_statistics_on_one_sample_are_told_apart(ws):
    s = ws.samples[0]
    geo = ws.stat_value(s, MFI)
    med = ws.stat_value(s, dict(MFI, stat="Median"))
    assert geo != med


def test_two_channels_are_told_apart(ws):
    s = ws.samples[0]
    assert ws.stat_value(s, MFI) != ws.stat_value(s, dict(MFI, channel="CD8"))


# --- when the cache has to be dropped ------------------------------------------------

def test_moving_a_gate_drops_the_value(ws):
    s = ws.samples[0]
    before = ws.stat_value(s, MFI)
    ws.pop("/Cells")["gate"] = box(0.6, 0.99)
    ws.changed()
    assert not ws.have_stat(s, MFI), "a stale number survived a gate edit"
    assert ws.stat_value(s, MFI) != before


def test_switching_compensation_drops_the_value(ws):
    s = ws.samples[0]
    ws.stat_value(s, MFI)
    ws.comp_mode = "none"
    ws.changed(events=True)
    assert not ws.have_stat(s, MFI)


def test_undo_drops_the_value(ws):
    s = ws.samples[0]
    before = ws.stat_value(s, MFI)
    ws.pop("/Cells")["gate"] = box(0.6, 0.99)
    ws.changed()
    ws.stat_value(s, MFI)
    ws.undo()
    assert ws.stat_value(s, MFI) == before


def test_have_stat_reports_what_is_waiting(ws):
    s = ws.samples[0]
    assert not ws.have_stat(s, MFI)
    ws.stat_value(s, MFI)
    assert ws.have_stat(s, MFI)


# --- the window ------------------------------------------------------------------------

@pytest.fixture(scope="module")
def app():
    from PySide6 import QtWidgets
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def win(app, ws):
    from cytolux.app import MainWindow
    w = MainWindow()
    w.ws = ws
    w._fill_samples()
    yield w
    w.dirty = False
    w.close()


def test_showing_the_table_twice_computes_nothing_the_second_time(win, monkeypatch):
    win.ws.stat_defs = [MFI]
    win._refresh_table()
    import cytolux.engine as eng
    monkeypatch.setattr(eng, "compute_stat",
                        lambda *a: pytest.fail("the table recomputed a cached column"))
    win._refresh_table()


def test_the_table_shows_a_number_for_every_sample(win):
    win.ws.stat_defs = [MFI]
    win._refresh_table()
    col = len(win.ws.annot_cols)
    for r in range(len(win.ws.samples)):
        assert win.table.item(r, col).text() not in ("", None)


def test_a_small_table_does_not_raise_a_progress_dialog(win, monkeypatch):
    """Four samples is not worth a dialog box; ninety-six is."""
    from PySide6 import QtWidgets
    monkeypatch.setattr(QtWidgets, "QProgressDialog",
                        lambda *a, **k: pytest.fail("a dialog for a handful of cells"))
    win.ws.stat_defs = [MFI]
    win._refresh_table()


def test_a_big_table_is_reported_and_can_be_stopped(win, monkeypatch):
    """The complaint was the freeze, not the wait: there was no progress and no way
    out. Stopping leaves the rest blank rather than wrong."""
    from PySide6 import QtWidgets
    made = {}

    class Fake:
        def __init__(self, text, cancel, lo, hi, parent):
            made["text"], made["n"] = text, hi
            self.value = 0

        def setWindowTitle(self, t): pass
        def setWindowModality(self, m): pass
        def setMinimumDuration(self, ms): pass
        def setValue(self, v): self.value = v
        def wasCanceled(self): return self.value >= 2

    monkeypatch.setattr(QtWidgets, "QProgressDialog", Fake)
    monkeypatch.setattr(win, "SLOW_TABLE_CELLS", 2)
    win.ws.stat_defs = [MFI, dict(MFI, stat="Median")]
    win._refresh_table()
    assert made["n"] == len(win.ws.samples)
    col = len(win.ws.annot_cols)
    assert win.table.item(0, col) is not None, "nothing was filled in before the stop"
    assert win.table.item(3, col) is None, "it carried on after it was stopped"
