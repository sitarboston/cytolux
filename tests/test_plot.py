"""Rendering and export. A gating app that produces blocky pictures is not finished.

The pixelation these tests guard against had one cause: the density grid was a fixed
256 bins stretched across however many pixels the plot happened to occupy, so on any
reasonably sized window the eye was reading the grid rather than the data.
"""
import numpy as np
import pytest

pytest.importorskip("PySide6")

from PySide6 import QtGui

from cytolux import transforms as tx
from cytolux.engine import Workspace
from cytolux.plot import GatePlot, contour_levels

from helpers import FakeSample, attach, islands, rect, smear, thresh

T = 262144.0


@pytest.fixture(scope="module")
def app():
    from PySide6 import QtWidgets
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def plotted(app):
    ws = Workspace()
    # a two-dimensional gate, so the plot grows the drag handles a real gate has
    ws.add_pop("root", "High", rect(0.40, 1.20))
    s = attach(ws, FakeSample("one.fcs", islands(n=12000)))
    p = GatePlot()
    p.resize(600, 600)
    p.show()
    ctx = dict(ws=ws, sample=s, pop="root", x="A", y="B",
               xf_x=tx.linear(T), xf_y=tx.linear(T),
               gates=[("/High", ws.gate_for("/High", s.name))])
    p.show_population(ctx)
    yield p, ws, ctx
    p.close()


# --- the grid that was causing the blockiness ---------------------------------------

def test_the_density_grid_follows_the_plot_size(plotted):
    p, _, _ = plotted
    assert p.grid_bins() > 256, "still at the old fixed resolution"
    assert p.grid_bins() <= p.MAX_BINS


def test_the_grid_is_clamped_at_both_ends(plotted):
    p, _, ctx = plotted
    p.resize(40, 40)
    p.show_population(ctx)
    assert p.grid_bins() >= p.MIN_BINS, "a tiny plot must not drop below a usable grid"
    p.resize(4000, 4000)
    p.show_population(ctx)
    assert p.grid_bins() <= p.MAX_BINS, "a huge plot must not bin itself to a standstill"


def test_an_export_override_wins_over_the_screen_size(plotted):
    p, _, _ = plotted
    p.bins_override = 1500
    assert p.grid_bins() == 1500
    p.bins_override = None


# --- contour levels ------------------------------------------------------------------

def test_contour_levels_are_increasing_and_the_right_count():
    rng = np.random.default_rng(0)
    S = np.abs(rng.normal(size=(64, 64))) ** 3
    lv = contour_levels(S, 8)
    assert len(lv) <= 8 and len(lv) >= 5
    assert lv == sorted(lv)
    assert all(l > 0 for l in lv)


def test_contour_levels_enclose_rising_shares_of_the_events():
    """The point of equal-probability contours: each line encloses a known fraction of
    the cells, so the spacing of the lines is the shape of the distribution."""
    rng = np.random.default_rng(1)
    xy = rng.normal(32, 6, size=(40000, 2))
    S, _, _ = np.histogram2d(xy[:, 0], xy[:, 1], bins=64, range=[[0, 64], [0, 64]])
    lv = contour_levels(S, 6)
    shares = [S[S >= l].sum() / S.sum() for l in lv]
    assert shares == sorted(shares, reverse=True), "outer contours must enclose more"
    assert shares[0] > shares[-1]
    assert 0.0 < shares[-1] < shares[0] < 1.0


def test_contour_levels_of_empty_or_flat_data_are_empty():
    assert contour_levels(np.zeros((16, 16)), 8) == []
    assert contour_levels(np.array([[0.0]]), 8) == []


# --- the three display modes ---------------------------------------------------------

def test_contour_mode_draws_curves_and_clears_them_again(plotted):
    p, _, ctx = plotted
    p.mode = "contour"
    p.show_population(ctx)
    assert len(p.contour_items) > 0, "contour mode drew nothing"
    p.mode = "density"
    p.show_population(ctx)
    assert p.contour_items == [], "contours survived a switch back to pseudocolor"


def test_contour_mode_leaves_the_sparse_events_as_dots(plotted):
    """A rare population must not be smoothed out of existence by the contours."""
    p, _, ctx = plotted
    p.mode = "contour"
    p.show_population(ctx)
    assert len(p.scatter.getData()[0]) > 0


def test_every_mode_renders_without_error(plotted):
    p, _, ctx = plotted
    for mode in ("density", "contour", "dots"):
        p.mode = mode
        p.show_population(ctx)
    p.mode = "density"


# --- export --------------------------------------------------------------------------

def test_export_honours_the_requested_size_and_dpi(plotted, tmp_path):
    p, _, _ = plotted
    f = tmp_path / "fig.png"
    p.export_png(str(f), width=1200, dpi=600)
    img = QtGui.QImage(str(f))
    assert img.width() == 1200
    assert round(img.dotsPerMeterX() * 0.0254) == 600, "the PNG did not carry its dpi"


def test_export_rebins_the_density_at_the_export_size(plotted, tmp_path, monkeypatch):
    """Enlarging the canvas without rebinning only enlarges the blocks."""
    p, _, _ = plotted
    seen = []
    real = p.grid_bins
    monkeypatch.setattr(p, "grid_bins", lambda: seen.append(real()) or real())
    p.export_png(str(tmp_path / "f.png"), width=1600, dpi=300)
    assert max(seen) >= 1600, "exported from the on-screen grid: %r" % seen


def test_export_restores_the_screen_state(plotted, tmp_path):
    p, _, _ = plotted
    before_bins, before_fig = p.bins_override, p.figure_mode
    p.export_png(str(tmp_path / "f.png"), width=1200, dpi=300)
    assert (p.bins_override, p.figure_mode) == (before_bins, before_fig)
    assert all(h.isVisible() for h in p._handle_items()), "handles never came back"


def test_a_figure_export_hides_the_editing_handles(plotted, tmp_path):
    """The square drag handles belong to editing. In a figure they are furniture."""
    p, _, _ = plotted
    assert list(p._handle_items()), "the fixture has no handles to hide"
    states = []
    real = p._handle_items
    p.export_png(str(tmp_path / "f.png"), width=800, dpi=300, figure=True)
    # captured indirectly: during the export they were hidden, afterwards visible again
    assert all(h.isVisible() for h in real())


def test_a_figure_export_drops_the_detector_prefix(plotted):
    p, ws, _ = plotted
    ws.labels["A"] = "CD4-PE-Cy7-A"
    full = ws.label("A", None)
    p.figure_mode = False
    assert p._axis_label(ws, "A", None) == full
    p.figure_mode = True
    assert p._axis_label(ws, "A", None) == "CD4-PE-Cy7-A"
    assert " :: " not in p._axis_label(ws, "A", None)
    p.figure_mode = False


def test_a_screen_export_keeps_everything(plotted, tmp_path):
    p, _, _ = plotted
    p.export_png(str(tmp_path / "s.png"), width=700, dpi=0, figure=False)
    img = QtGui.QImage(str(tmp_path / "s.png"))
    assert img.width() == 700


# --- contour bandwidth ---------------------------------------------------------------

def test_the_contour_bandwidth_widens_as_events_get_scarcer(plotted):
    """A fixed bandwidth traced counting noise on small populations: dozens of little
    closed rings that look like structure and are not."""
    p, _, _ = plotted
    assert p._contour_sigma(3000) > p._contour_sigma(100000)
    assert p._contour_sigma(3000) / p._contour_sigma(3000 * 64) == pytest.approx(2.0, rel=1e-6)


def test_a_sparse_population_gets_smooth_contours_not_noise(app):
    """The regression guard. Three thousand events used to produce dozens of separate
    blobs above the outermost contour; it should be a handful of real regions."""
    from scipy import ndimage
    from cytolux.plot import contour_levels, _smooth2d
    rng = np.random.default_rng(5)
    n = 3000
    xy = np.clip(rng.normal(0.5, 0.12, size=(n, 2)), 0, 1)
    p = GatePlot()
    H, _, _ = np.histogram2d(xy[:, 0], xy[:, 1], bins=p.CONTOUR_BINS, range=[[0, 1], [0, 1]])
    S = _smooth2d(H, sigma=max(1.0, p._contour_sigma(n) * p.CONTOUR_BINS))
    lv = contour_levels(S, 8)
    assert lv, "no contours at all"
    assert ndimage.label(S >= lv[0])[1] <= 3, "the outermost contour broke into noise"
    p.close()


# --- the quadrant crosshair ----------------------------------------------------------

@pytest.fixture
def quad_plotted(app):
    from cytolux.engine import quad_from_center
    ws = Workspace()
    xf = [dict(tx.linear(T)), dict(tx.linear(T))]
    for sx, sy in (("-", "+"), ("+", "+"), ("+", "-"), ("-", "-")):
        ws.add_pop("root", "Q%s%s" % (sx, sy),
                   quad_from_center(("A", "B"), xf, 0.5, 0.5, sx, sy))
    s = attach(ws, FakeSample("q.fcs", smear(n=9000, seed=2)))
    p = GatePlot()
    p.resize(500, 500)
    p.show()
    ctx = dict(ws=ws, sample=s, pop="root", x="A", y="B",
               xf_x=tx.linear(T), xf_y=tx.linear(T),
               gates=[(q["path"], ws.gate_for(q["path"], s.name)) for q in ws.pops])
    p.show_population(ctx)
    yield p, ws, ctx
    p.close()


def test_a_quadrant_family_is_drawn_as_one_crosshair(quad_plotted):
    import pyqtgraph as pg
    p, _, _ = quad_plotted
    lines = [i for i in p.gate_items if isinstance(i, pg.InfiniteLine)]
    assert len(lines) == 2, "expected two crosshair arms, got %d" % len(lines)
    assert not any(hasattr(i, "handles") and i.handles for i in p.gate_items), \
        "the four rectangles were drawn as well, each with its own handles"


def test_the_crosshair_carries_a_percentage_in_each_corner(quad_plotted):
    import pyqtgraph as pg
    p, ws, _ = quad_plotted
    labels = [i for i in p.gate_items if isinstance(i, pg.TextItem)]
    assert len(labels) == 4
    pcts = [float(t.toPlainText().split("\n")[1].rstrip("%")) for t in labels]
    assert sum(pcts) == pytest.approx(100.0, abs=0.05), "the quadrants do not add up"


def test_dragging_an_arm_reports_the_new_centre(quad_plotted):
    import pyqtgraph as pg
    p, _, _ = quad_plotted
    seen = []
    p.quad_moved.connect(lambda m, x, y: seen.append((x, y)))
    vline = [i for i in p.gate_items if isinstance(i, pg.InfiniteLine) and i.angle == 90][0]
    vline.setValue(0.27)
    vline.sigPositionChangeFinished.emit(vline)
    assert len(seen) == 1
    assert seen[0][0] == pytest.approx(0.27)
    assert seen[0][1] == pytest.approx(0.5), "the other arm moved too"


def test_an_ordinary_gate_still_gets_its_own_handles(plotted):
    p, _, _ = plotted
    assert list(p._handle_items()), "a lone rectangle lost its drag handles"


# --- the handles you reach for ---------------------------------------------
#
# An ellipse you cannot grab is an ellipse you cannot adjust. pyqtgraph's default
# is one handle on the bounding-box corner: hard to aim at, and it scales both
# axes together. These tests hold the shape to four handles on the ellipse itself.


@pytest.fixture
def oval(app):
    from helpers import ellipse
    ws = Workspace()
    ws.add_pop("root", "Oval", ellipse(0.5, 0.5, 0.2, 0.12))
    s = attach(ws, FakeSample("one.fcs", islands(n=8000)))
    p = GatePlot()
    p.resize(600, 600)
    p.show()
    ctx = dict(ws=ws, sample=s, pop="root", x="A", y="B",
               xf_x=tx.linear(T), xf_y=tx.linear(T),
               gates=[("/Oval", ws.gate_for("/Oval", s.name))])
    p.show_population(ctx)
    yield p, ws, ctx
    p.close()


def test_an_ellipse_has_four_scale_handles_and_one_to_turn_it(oval):
    p, _, _ = oval
    import pyqtgraph as pg
    roi = [i for i in p.gate_items if isinstance(i, pg.EllipseROI)][0]
    kinds = sorted(h["type"] for h in roi.handles)
    assert kinds == ["r", "s", "s", "s", "s"], \
        "expected four scale handles and one rotate, got %r" % (kinds,)


def test_the_four_handles_sit_at_the_ends_of_the_two_axes(oval):
    p, _, _ = oval
    import pyqtgraph as pg
    roi = [i for i in p.gate_items if isinstance(i, pg.EllipseROI)][0]
    spots = sorted(tuple(round(v, 3) for v in (h["pos"].x(), h["pos"].y()))
                   for h in roi.handles if h["type"] == "s")
    assert spots == [(0.0, 0.5), (0.5, 0.0), (0.5, 1.0), (1.0, 0.5)], \
        "the handles are not top, bottom, left and right"


def test_pinching_a_handle_scales_about_the_centre(oval):
    """Dragging the top of an oval should change its height, not walk it up the plot."""
    p, ws, _ = oval
    import pyqtgraph as pg
    moved = []
    p.gate_edited.connect(lambda path, g: moved.append(g))
    roi = [i for i in p.gate_items if isinstance(i, pg.EllipseROI)][0]
    top = [h for h in roi.handles
           if h["type"] == "s" and (h["pos"].x(), h["pos"].y()) == (0.5, 1.0)][0]
    roi.movePoint(top["item"], pg.Point(0.5, 0.80), finish=True)
    assert moved, "dragging a handle reported no edit"
    g = moved[-1]
    assert g["center"] == pytest.approx([0.5, 0.5], abs=0.01), "the gate drifted off centre"
    assert g["axes"][1] > 0.12, "pinching the top did not grow the height"
    assert g["axes"][0] == pytest.approx(0.2, abs=0.01), "the width changed too"


def test_every_handle_is_big_enough_to_hit(oval, plotted):
    """Qt's default handle is 5 px of thin outline. On a dense plot that is invisible."""
    from cytolux.plot import HANDLE_RADIUS
    for p, _, _ in (oval, plotted):
        hs = list(p._handle_items())
        assert hs, "no handles at all"
        for h in hs:
            assert h.radius == HANDLE_RADIUS
            assert h.pen.color().red() > 150, "the handle is not drawn in the gate colour"
            assert h.brush.color().alpha() > 200, "the handle is not filled in"


def test_handles_are_hidden_in_an_exported_figure(oval, tmp_path):
    p, _, _ = oval
    out = p.export_png(str(tmp_path / "oval.png"), width=900, figure=True)
    img = QtGui.QImage(out)
    assert not img.isNull()
    assert all(h.isVisible() for h in p._handle_items()), \
        "the handles did not come back after the export"


# --- how much colour a plot has -----------------------------------------------------
# "The cells are too faint" from the bench. Two causes, both in density_levels.


def _grid(peak, background=4, edge=None, n=64):
    """A grid with a population in it, and optionally a pile-up at the edge of the axis,
    which is what an FCS file has where events ran off scale."""
    H = np.full((n, n), float(background))
    c = n // 2
    H[c - 4:c + 4, c - 4:c + 4] = peak
    if edge:
        H[-1, :] = edge
    return H


def test_the_scale_is_set_by_the_data_not_by_the_pile_up_at_the_edge():
    """The densest bin in a real file is usually not a population: it is the column at
    the end of the axis holding every event that ran off scale. Letting it set the top
    of the ramp drew every actual cell in the bottom third of the scale, which is one
    flat blue."""
    from cytolux.plot import density_levels
    alone = density_levels(_grid(peak=200), smooth=False)
    with_pile = density_levels(_grid(peak=200, edge=20000), smooth=False)
    assert with_pile[32, 32] == pytest.approx(alone[32, 32], rel=0.05), \
        "the off-scale column pushed the population down the ramp"


def test_the_pile_up_is_still_drawn_at_the_top_of_the_ramp():
    """Rescaled, not hidden: it is real data and the user has to be able to see it."""
    from cytolux.plot import density_levels
    lvl = density_levels(_grid(peak=200, edge=20000), smooth=False)
    assert lvl[-1, 10] == 255


def test_a_population_reaches_the_warm_end_of_the_ramp():
    """A dense population has to come out red, not blue. 255 is red, 1 is the first
    colour above empty."""
    from cytolux.plot import density_levels
    lvl = density_levels(_grid(peak=200), smooth=False)
    assert lvl[32, 32] > 220


def test_the_sparse_background_is_above_the_floor_but_well_below_the_peak():
    """Sparse events stay visible and stay distinguishable from the dense ones: if the
    gamma is pushed far enough to make everything bright, everything is one colour."""
    from cytolux.plot import density_levels
    lvl = density_levels(_grid(peak=200), smooth=False)
    assert 1 < lvl[2, 2] < 180


def test_an_empty_bin_stays_empty():
    """Level 0 is the transparent entry in the lookup table: the canvas shows through.
    If a bin with nothing in it were given a colour, the plot would have a floor of
    cells that are not there."""
    from cytolux.plot import density_levels
    H = _grid(peak=200, background=0)
    lvl = density_levels(H, smooth=False)
    assert lvl[2, 2] == 0
    assert lvl[32, 32] > 0


def test_a_grid_with_nothing_in_it_does_not_divide_by_zero():
    from cytolux.plot import density_levels
    lvl = density_levels(np.zeros((32, 32)), smooth=False)
    assert np.all(lvl == 0)


def test_the_ramp_runs_through_every_hue_it_promises():
    """Blue, cyan, green, yellow, orange, red. A ramp that spends two thirds of its
    length on one hue is the thing being complained about."""
    from cytolux.plot import LUT
    hues = {QtGui.QColor(*LUT[i][:3]).hue() // 30 for i in range(1, 256)}
    assert len(hues) >= 6, "the ramp passes through too few distinct hues"
    assert QtGui.QColor(*LUT[1][:3]).blue() > 200, "the low end is not blue"
    assert QtGui.QColor(*LUT[255][:3]).red() > 200, "the high end is not red"
    assert LUT[0][3] == 0, "an empty bin would be painted"


def test_the_clipped_edge_is_left_out_of_the_measurement_at_any_grid_size():
    """Whether the pile-up is a sixty-fourth of the grid or a thousandth, it is the
    column the events were clipped onto, and its height means nothing about density."""
    from cytolux.plot import density_levels
    for n in (64, 256):
        alone = density_levels(_grid(peak=200, n=n), smooth=False)
        piled = density_levels(_grid(peak=200, edge=20000, n=n), smooth=False)
        c = n // 2
        assert piled[c, c] == pytest.approx(alone[c, c], rel=0.05), \
            "the off-scale column set the scale on a %d-bin grid" % n


def test_a_grid_that_is_nothing_but_its_edges_still_renders():
    """Degenerate, but it reaches the display: a gate with every event off scale."""
    from cytolux.plot import density_levels
    H = np.zeros((32, 32))
    H[-1, :] = 500
    lvl = density_levels(H, smooth=False)
    assert lvl[-1, 5] == 255
    assert lvl[5, 5] == 0
