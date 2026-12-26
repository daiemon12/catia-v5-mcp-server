"""Live Part Design checks against a real CATIA V5.

Each test builds its own starting geometry in a fresh part and checks the
result by measurement, not only by the tool's message: in #43 catia_hole
reported the requested depth while CATIA drilled only 10 mm, and only the
volume showed it.
"""

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.live

# Volume tolerance in mm3. CATIA measures exactly for these prismatic and
# cylindrical shapes; the margin only absorbs rounding.
VOLUME_TOL = 0.5


def make_block(part, width=50.0, length=50.0, height=20.0):
    """Pad a width x length rectangle on xy. 'reverse' puts the block below xy."""
    part.call("catia_create_sketch", plane="xy")
    part.call("catia_sketch_rectangle", x1=0, y1=0, x2=width, y2=length)
    part.call("catia_close_sketch")
    part.call("catia_pad", height=height, direction="reverse")
    return width * length * height


def volume_mm3(part) -> float:
    return float(part.call_json("catia_get_inertia")["volume_mm3"])


def test_pad_volume(part):
    expected = make_block(part)

    assert volume_mm3(part) == pytest.approx(expected, abs=VOLUME_TOL)


@pytest.mark.parametrize("depth", [5.0, 15.0])
def test_hole_drills_requested_depth(part, depth):
    """Regression for #43: the hole removes diameter and depth as requested."""
    block = make_block(part)
    diameter = 10.0

    # The hole sits on the top face of the block (the xy plane) and drills down.
    part.call("catia_create_sketch", plane="xy")
    part.call("catia_sketch_point", x=25, y=25)
    part.call("catia_close_sketch")
    part.call("catia_hole", diameter=diameter, depth=depth)

    removed = math.pi * (diameter / 2) ** 2 * depth
    assert volume_mm3(part) == pytest.approx(block - removed, abs=VOLUME_TOL)
