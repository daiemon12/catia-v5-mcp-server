"""catia_hole: the 'reverse' input flips the drilling direction."""

from types import SimpleNamespace

import pytest

from catia_mcp.tools.part_design import PartDesignTools


class FakeHole:
    def __init__(self, reject_reverse=False):
        self.Name = "Hole.1"
        self.Diameter = SimpleNamespace(Value=0)
        self.BottomLimit = SimpleNamespace(Dimension=SimpleNamespace(Value=10))
        self.BottomType = None
        self.reverse_calls = 0
        self._reject = reject_reverse

    def Reverse(self):
        if self._reject:
            raise RuntimeError("E_FAIL")
        self.reverse_calls += 1


def make_tools(hole):
    sketch = SimpleNamespace(Parent=None)
    part = SimpleNamespace(
        ShapeFactory=SimpleNamespace(AddNewHoleFromSketch=lambda s, depth: hole),
        MainBody=object(),
        InWorkObject=None,
        UpdateObject=lambda obj: None,
        Update=lambda: None,
    )
    conn = SimpleNamespace(
        ensure_connected=lambda: None,
        get_active_part=lambda: part,
        get_active_part_body=lambda: part.MainBody,
        refresh_display=lambda: None,
    )
    tools = PartDesignTools(conn)
    tools._get_last_sketch = lambda name=None: sketch
    return tools


def test_schema_advertises_reverse():
    tools = PartDesignTools(SimpleNamespace())
    hole = next(t for t in tools.get_tool_definitions() if t["name"] == "catia_hole")
    prop = hole["inputSchema"]["properties"]["reverse"]
    assert prop["type"] == "boolean" and prop["default"] is False


def test_default_does_not_reverse():
    hole = FakeHole()
    result = make_tools(hole)._hole({"diameter": 8, "depth": 20})
    assert hole.reverse_calls == 0
    assert "reversed" not in result["message"]


def test_reverse_flips_direction_once():
    hole = FakeHole()
    result = make_tools(hole)._hole({"diameter": 8, "depth": 20, "reverse": True})
    assert hole.reverse_calls == 1
    assert "Direction reversed." in result["message"]


def test_rejected_reverse_is_a_clear_error():
    hole = FakeHole(reject_reverse=True)
    with pytest.raises(RuntimeError, match="rejected reversing"):
        make_tools(hole)._hole({"diameter": 8, "depth": 20, "reverse": True})


def test_hole_uses_requested_depth():
    hole = FakeHole()
    make_tools(hole)._hole({"diameter": 10, "depth": 40})
    assert hole.BottomLimit.Dimension.Value == 40
