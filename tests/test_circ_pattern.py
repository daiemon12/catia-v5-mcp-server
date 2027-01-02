"""Offline unit tests for catia_circ_pattern axis resolution and radial_alignment."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from catia_mcp.tools.part_design import PartDesignTools


def _make_tools(geoset_count: int = 0) -> tuple[PartDesignTools, MagicMock, MagicMock, MagicMock]:
    conn = MagicMock()
    part = MagicMock()
    body = MagicMock()
    sf = MagicMock()
    part.ShapeFactory = sf
    part.HybridBodies.Count = geoset_count

    feature = MagicMock()
    feature.Name = "Pocket.1"
    body.Shapes.Count = 1
    body.Shapes.Item.return_value = feature

    planes = {
        "xy": MagicMock(Name="PlaneXY"),
        "yz": MagicMock(Name="PlaneYZ"),
        "zx": MagicMock(Name="PlaneZX"),
    }
    conn.get_active_part.return_value = part
    conn.get_active_part_body.return_value = body
    conn.get_origin_elements.return_value = planes

    axis_ref = MagicMock(name="axis_ref")
    center_ref = MagicMock(name="center_ref")
    part.CreateReferenceFromObject.return_value = axis_ref
    part.CreateReferenceFromName.return_value = center_ref

    pattern = MagicMock()
    pattern.Name = "CircPattern.1"
    sf.AddNewCircPattern.return_value = pattern

    tools = PartDesignTools(conn)
    return tools, conn, part, sf


def test_circ_pattern_origin_uses_origin_plane_and_defaults_radial_alignment_true():
    tools, conn, part, sf = _make_tools(geoset_count=2)
    result = tools.execute("catia_circ_pattern", {"count": 64, "axis": "z"})

    assert "CircPattern.1" in result
    # Origin axis uses PlaneXY normal directly without spawning a donor document,
    # even when geometrical sets are present.
    conn.app.Documents.Add.assert_not_called()
    part.CreateReferenceFromObject.assert_called_once_with(conn.get_origin_elements.return_value["xy"])
    call_args = sf.AddNewCircPattern.call_args.args
    assert call_args[2] == 64
    assert call_args[4] == pytest.approx(360.0 / 64)
    assert call_args[11] is True


def test_circ_pattern_respects_radial_alignment_false():
    tools, conn, part, sf = _make_tools()
    tools.execute("catia_circ_pattern", {"count": 8, "axis": "x", "radial_alignment": False})

    part.CreateReferenceFromObject.assert_called_once_with(conn.get_origin_elements.return_value["yz"])
    assert sf.AddNewCircPattern.call_args.args[11] is False


def test_circ_pattern_offset_center_keeps_donor_open_until_update_completes():
    tools, conn, part, sf = _make_tools(geoset_count=0)
    events: list[str] = []

    target_doc = MagicMock()
    target_doc.Name = "Shaft.CATPart"
    conn.app.ActiveDocument = target_doc

    donor_doc = MagicMock()
    donor_doc.Close.side_effect = lambda: events.append("donor_close")
    conn.app.Documents.Add.return_value = donor_doc
    part.UpdateObject.side_effect = lambda _feat: events.append("update_object")

    tools.execute("catia_circ_pattern", {"count": 6, "axis": "z", "center": [10.0, 0.0, 0.0]})

    assert events == ["update_object", "donor_close"]
