"""FlowJo's linear axes do not always start at zero, and the gates know it.

Found by running `tests.validate_flowjo` against a real FlowJo workspace for the first
time. The importer read `maxRange` off a `<linear>` transform and ignored `minRange`,
which FlowJo sets negative whenever the sample has events below zero - on compensated
scatter, most of the time. One workspace had FSC-A on [-15799.7, 1048576]: the offset is
1.5% of the axis, so every gate on that axis was shifted by 1.5%, and the first scatter
gate in the tree missed about 150 cells in 8,600 on all 74 samples of the plate.

The error compounds down the tree, because every child gate is counted inside a parent
that is already wrong.
"""
import xml.etree.ElementTree as ET

import pytest

from cytolux import transforms as tx
from cytolux import wsp

TNS = "http://www.isac-net.org/std/Gating-ML/v2.0/transformations"

WSP_FRAGMENT = """<?xml version="1.0" encoding="UTF-8"?>
<Sample xmlns:transforms="{tns}">
  <Transformations>
    <transforms:linear transforms:minRange="-15799.7063955796"
                       transforms:maxRange="1048576" transforms:gain="1">
      <data-type:parameter xmlns:data-type="http://www.isac-net.org/std/Gating-ML/v2.0/datatypes"
                           data-type:name="FSC-A"/>
    </transforms:linear>
    <transforms:linear transforms:minRange="0"
                       transforms:maxRange="1048576" transforms:gain="1">
      <data-type:parameter xmlns:data-type="http://www.isac-net.org/std/Gating-ML/v2.0/datatypes"
                           data-type:name="SSC-A"/>
    </transforms:linear>
    <transforms:linear transforms:maxRange="262144" transforms:gain="1">
      <data-type:parameter xmlns:data-type="http://www.isac-net.org/std/Gating-ML/v2.0/datatypes"
                           data-type:name="FSC-H"/>
    </transforms:linear>
  </Transformations>
</Sample>
""".format(tns=TNS)


@pytest.fixture
def axes():
    return wsp.parse_transforms(ET.fromstring(WSP_FRAGMENT))


def test_a_negative_axis_minimum_is_read(axes):
    assert axes["FSC-A"]["A"] == pytest.approx(-15799.7063955796)
    assert axes["FSC-A"]["T"] == pytest.approx(1048576.0)


def test_the_axis_minimum_lands_at_the_bottom_of_the_display(axes):
    assert tx.apply(axes["FSC-A"], -15799.7063955796) == pytest.approx(0.0)
    assert tx.apply(axes["FSC-A"], 1048576.0) == pytest.approx(1.0)


def test_an_axis_that_starts_at_zero_is_unchanged(axes):
    """Only the axes that carry an offset should gain one; everything else must keep
    serialising exactly as before."""
    assert axes["SSC-A"] == {"kind": "linear", "T": 1048576.0}
    assert axes["FSC-H"] == {"kind": "linear", "T": 262144.0}


def test_the_offset_moves_a_gate_coordinate_by_the_amount_that_was_lost(axes):
    """What the bug cost: the same raw value read 1.5% of the axis apart."""
    wrong = tx.apply(tx.linear(1048576.0), 50000.0)
    right = tx.apply(axes["FSC-A"], 50000.0)
    assert right - wrong == pytest.approx(0.0146, abs=0.001)
