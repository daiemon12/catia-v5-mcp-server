"""Offline unit tests for catia_split_solid."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from catia_mcp.connection import CATIAConnection
from catia_mcp.tools.part_design import PartDesignTools


class FakeCollection:
    def __init__(self, items: list | None = None) -> None:
        self._items = list(items or [])

    @property
    def Count(self) -> int:
        return len(self._items)

    def Item(self, key: int | str):
        if isinstance(key, int):
            return self._items[key - 1]
        for item in self._items:
            if getattr(item, "Name", None) == key:
                return item
        raise KeyError(key)


def make_tools():
    plane_xy = SimpleNamespace(Name="xy plane")
    plane_yz = SimpleNamespace(Name="yz plane")
    plane_zx = SimpleNamespace(Name="zx plane")
    gsd_plane = SimpleNamespace(Name="Plane.1")
    nested_surf = SimpleNamespace(Name="Extrude.1")

    nested_hb = SimpleNamespace(
        Name="Nested",
        HybridShapes=FakeCollection([nested_surf]),
        HybridBodies=FakeCollection([]),
    )
    geoset = SimpleNamespace(
        Name="Geometrical Set.1",
        HybridShapes=FakeCollection([gsd_plane]),
        HybridBodies=FakeCollection([nested_hb]),
    )
    body = SimpleNamespace(Name="PartBody", Shapes=FakeCollection([SimpleNamespace(Name="Pad.1")]))

    split_calls = []

    class FakeShapeFactory:
        def AddNewSplit(self, ref, side):
            split_calls.append((ref, side, part.InWorkObject))
            return SimpleNamespace(Name=f"Split.{len(split_calls)}")

    part = SimpleNamespace(
        MainBody=body,
        Bodies=FakeCollection([body]),
        HybridBodies=FakeCollection([geoset]),
        InWorkObject=geoset,
        OriginElements=SimpleNamespace(PlaneXY=plane_xy, PlaneYZ=plane_yz, PlaneZX=plane_zx),
        CreateReferenceFromObject=lambda obj: ("ref_obj", obj),
        UpdateObject=lambda obj: None,
        ShapeFactory=FakeShapeFactory(),
    )

    conn = CATIAConnection()
    conn.ensure_connected = lambda: None  # type: ignore[method-assign]
    conn.get_active_part = lambda: part  # type: ignore[method-assign]
    conn.refresh_display = lambda: None  # type: ignore[method-assign]

    return PartDesignTools(conn), part, body, gsd_plane, nested_surf, plane_yz, split_calls


def test_split_solid_resolves_geoset_nested_and_origin_planes():
    tools, part, body, gsd_plane, nested_surf, plane_yz, split_calls = make_tools()

    out1 = tools.execute("catia_split_solid", {"splitting_element": "Plane.1"})
    assert "Split.1" in out1["message"] and "kept positive side" in out1["message"]
    assert split_calls[0] == (("ref_obj", gsd_plane), 0, body)
    assert part.InWorkObject is body

    out2 = tools.execute(
        "catia_split_solid", {"splitting_element": "Extrude.1", "keep_side": "negative"}
    )
    assert "kept negative side" in out2["message"]
    assert split_calls[1] == (("ref_obj", nested_surf), 1, body)

    tools.execute("catia_split_solid", {"splitting_element": "yz"})
    assert split_calls[2] == (("ref_obj", plane_yz), 0, body)

    with pytest.raises(RuntimeError, match="not found"):
        tools.execute("catia_split_solid", {"splitting_element": "MissingPlane"})


def test_split_solid_rejects_invalid_keep_side():
    tools, *_ = make_tools()
    with pytest.raises(ValueError, match="positive"):
        tools.execute("catia_split_solid", {"splitting_element": "yz", "keep_side": "both"})
