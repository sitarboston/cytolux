"""Transforms must be exactly invertible, monotonic, and stable across save/load."""
import math

import numpy as np
import pytest

from cytolux import transforms as tx

T = 262144.0
SPECS = [
    tx.linear(T),
    tx.log(T),
    tx.log(T, decades=4),
    tx.biex(T),
    tx.biex(T, W=1.0),
    tx.wspbiex(T),
]
IDS = ["linear", "log5", "log4", "biex", "biex-w1", "wspbiex"]


@pytest.mark.parametrize("spec", SPECS, ids=IDS)
def test_round_trip(spec):
    raw = np.array([1.0, 10.0, 100.0, 1e3, 1e4, 1e5, 2e5])
    back = tx.inverse(spec, tx.apply(spec, raw))
    assert np.allclose(back, raw, rtol=1e-4, atol=1e-3)


def test_logicle_round_trips_far_negatives():
    """logicle keeps off-scale negatives as negative display values, so they invert exactly."""
    spec = tx.biex(T)
    raw = np.array([-5000.0, -500.0, -50.0, 0.0, 50.0, 500.0, 5000.0])
    back = tx.inverse(spec, tx.apply(spec, raw))
    assert np.allclose(back, raw, rtol=1e-3, atol=1.0)


def test_wspbiex_round_trips_within_scale():
    """FlowJo's own biex only represents down to its bottom of scale, so test inside it."""
    spec = tx.wspbiex(T)
    floor = float(tx.inverse(spec, 0.0))
    raw = np.array([floor * 0.5, -50.0, 0.0, 50.0, 500.0, 5000.0])
    back = tx.inverse(spec, tx.apply(spec, raw))
    assert np.allclose(back, raw, rtol=1e-3, atol=1.0)


def test_wspbiex_clamps_below_bottom_of_scale():
    """Pinned behaviour, not a defect: FlowJo's biex collapses everything below its floor
    onto display 0, so those events are indistinguishable. A gate whose lower edge sits at
    display 0 therefore catches every event below the floor, exactly as FlowJo shows it.
    If FlowKit ever changes this, that is a FlowJo-agreement change and CI should say so."""
    spec = tx.wspbiex(T)
    floor = float(tx.inverse(spec, 0.0))
    assert floor == pytest.approx(-132.287, abs=0.01)
    for raw in (-5000.0, -500.0, -200.0):
        assert float(tx.apply(spec, raw)) == pytest.approx(0.0, abs=1e-9)
    assert float(tx.apply(spec, -100.0)) > 0.0


@pytest.mark.parametrize("spec", SPECS, ids=IDS)
def test_monotonic(spec):
    raw = np.linspace(1.0, T, 500)
    disp = tx.apply(spec, raw)
    assert np.all(np.diff(disp) > 0), "transform must be strictly increasing"


def test_linear_endpoints():
    spec = tx.linear(T)
    assert tx.apply(spec, 0.0) == pytest.approx(0.0)
    assert tx.apply(spec, T) == pytest.approx(1.0)
    assert tx.apply(spec, T / 2) == pytest.approx(0.5)


def test_log_top_of_scale():
    spec = tx.log(T, decades=5)
    assert float(tx.apply(spec, T)) == pytest.approx(1.0, abs=1e-9)


def test_biex_default_M_tracks_T():
    assert tx.biex(262144.0)["M"] == pytest.approx(4.5)
    assert tx.biex(26214.4)["M"] == pytest.approx(3.5)


def test_convert_is_identity_for_same_spec():
    spec = tx.biex(T)
    assert tx.convert(0.37, spec, spec) == 0.37


def test_convert_preserves_the_raw_value():
    """Re-expressing a display coordinate in another axis must not move the event."""
    src, dst = tx.biex(T), tx.log(T)
    raw = 1234.0
    v_src = float(tx.apply(src, raw))
    v_dst = tx.convert(v_src, src, dst)
    assert float(tx.inverse(dst, v_dst)) == pytest.approx(raw, rel=1e-4)


def test_convert_none_passes_through():
    assert tx.convert(None, tx.linear(T), tx.log(T)) is None


def test_same():
    assert tx.same(tx.linear(T), tx.linear(T))
    assert not tx.same(tx.linear(T), tx.log(T))
    assert not tx.same(tx.biex(T, W=0.5), tx.biex(T, W=1.0))


@pytest.mark.parametrize("spec", SPECS, ids=IDS)
def test_ticks_are_on_scale(spec):
    major, minor = tx.ticks(spec)
    assert major, "every axis needs at least one labelled tick"
    for pos, label in major:
        assert -0.01 <= pos <= 1.01, (label, pos)
        assert isinstance(label, str) and label
    for pos in minor:
        assert -0.01 <= pos <= 1.01


def test_unknown_kind_raises():
    with pytest.raises(ValueError):
        tx.apply({"kind": "nope", "T": T}, 1.0)
    with pytest.raises(ValueError):
        tx.inverse({"kind": "nope", "T": T}, 0.5)


# --- a linear axis that does not start at zero ---------------------------------------
# FlowJo writes minRange on a linear axis and sets it negative whenever the sample has
# events below zero, which on compensated scatter is most of the time. Cytolux read only
# maxRange, so every gate on such an axis was out by the offset. On a real Stylus
# workspace FSC-A ran from -15799.7, which is 1.5% of the axis, and the scatter gate
# missed about 150 cells in 8,600 on every sample in the plate.

OFFSET_T, OFFSET_A = 1048576.0, -15799.7063955796


def test_an_offset_linear_axis_puts_its_ends_at_zero_and_one():
    spec = tx.linear(OFFSET_T, OFFSET_A)
    assert tx.apply(spec, OFFSET_A) == pytest.approx(0.0)
    assert tx.apply(spec, OFFSET_T) == pytest.approx(1.0)


def test_an_offset_linear_axis_round_trips():
    spec = tx.linear(OFFSET_T, OFFSET_A)
    raw = np.array([OFFSET_A, -1000.0, 0.0, 1e3, 1e5, OFFSET_T])
    assert np.allclose(tx.inverse(spec, tx.apply(spec, raw)), raw, rtol=1e-9, atol=1e-6)


def test_zero_offset_is_the_plain_linear_axis():
    """The offset is left out of the dict when it is zero, so saved workspaces written
    before the axis minimum existed load unchanged."""
    assert tx.linear(OFFSET_T) == {"kind": "linear", "T": OFFSET_T}
    assert "A" not in tx.linear(OFFSET_T, 0.0)
    assert tx.same(tx.linear(OFFSET_T), tx.linear(OFFSET_T, 0.0))


def test_an_offset_axis_is_not_the_same_as_one_without():
    """same() compared only the left-hand spec's keys, so an axis carrying a minimum
    looked identical to one that did not - and a gate would be drawn on the wrong one."""
    assert not tx.same(tx.linear(OFFSET_T), tx.linear(OFFSET_T, OFFSET_A))
    assert not tx.same(tx.linear(OFFSET_T, OFFSET_A), tx.linear(OFFSET_T))


def test_the_offset_shifts_a_coordinate_by_the_offset_fraction():
    """The size of the bug: where zero sits on the axis."""
    plain = tx.apply(tx.linear(OFFSET_T), 0.0)
    offset = tx.apply(tx.linear(OFFSET_T, OFFSET_A), 0.0)
    assert plain == pytest.approx(0.0)
    assert offset == pytest.approx(-OFFSET_A / (OFFSET_T - OFFSET_A), rel=1e-9)
    assert offset - plain == pytest.approx(0.0148, abs=0.0005)


def test_ticks_on_an_offset_axis_stay_on_round_numbers_and_in_range():
    major, _ = tx.ticks(tx.linear(OFFSET_T, OFFSET_A))
    assert major, "an offset axis must still be labelled"
    positions = [p for p, _ in major]
    assert all(-0.001 <= p <= 1.001 for p in positions), positions
    assert all(float(tx.inverse(tx.linear(OFFSET_T, OFFSET_A), p)) >= OFFSET_A - 1
               for p in positions)


# --- how many numbers end up down the side of a plot --------------------------------

@pytest.mark.parametrize("top", [330.0, 7.0, 66.0, 1234.0, 262144.0, 1048576.0,
                                 1.0, 0.5, 99999.0])
def test_a_linear_axis_is_never_crowded_with_labels(top):
    """Six labels is a readable axis; thirty-four is a column of numbers. The count
    axis of a histogram is whatever the tallest bin happens to be, so this has to hold
    for any number, not just for round ones."""
    major, _ = tx.ticks(tx.linear(top))
    assert 2 <= len(major) <= 7, "%g gave %d labels" % (top, len(major))


def test_the_labels_are_still_round_numbers():
    major, _ = tx.ticks(tx.linear(330.0))
    values = [float(lab.replace("K", "e3").replace("M", "e6")) for _, lab in major]
    step = values[1] - values[0]
    assert step in (50.0, 100.0), "the spacing is not a round number: %g" % step
    assert all(v % step == 0 for v in values)


def test_the_labels_span_the_axis():
    major, _ = tx.ticks(tx.linear(330.0))
    assert major[0][0] == pytest.approx(0.0, abs=0.001), "nothing is labelled at the bottom"
    assert major[-1][0] > 0.8, "the top of the axis is unlabelled"
