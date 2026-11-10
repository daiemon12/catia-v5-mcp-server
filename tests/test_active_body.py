"""Offline unit tests for active Part Body resolution via InWorkObject."""

from __future__ import annotations

from types import SimpleNamespace

from catia_mcp.connection import CATIAConnection
from catia_mcp.tools.part_design import PartDesignTools


class FakeCollection:
    def __init__(self, items: list | None = None, *, name: str = "", parent=None) -> None:
        self._items = list(items or [])
        self.Name = name
        self.Parent = parent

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


def make_body(
    name: str,
    *,
    shape_names: list[str] = (),
    sketch_names: list[str] = (),
    wire_parents: bool = False,
):
    body = SimpleNamespace(Name=name)
    shapes = FakeCollection(name="Shapes", parent=body if wire_parents else None)
    sketches = FakeCollection(name="Sketches", parent=body if wire_parents else None)
    shapes._items = [
        SimpleNamespace(Name=s, Parent=shapes if wire_parents else None) for s in shape_names
    ]
    sketches._items = [
        SimpleNamespace(Name=s, Parent=sketches if wire_parents else None) for s in sketch_names
    ]
    body.Shapes = shapes
    body.Sketches = sketches
    return body


def make_fake_part(*, wire_parents: bool = False):
    main_body = make_body(
        "PartBody", shape_names=["Pad.1"], sketch_names=["Sketch.1"], wire_parents=wire_parents
    )
    body2 = make_body(
        "Body.2", shape_names=["Pad.2"], sketch_names=["Sketch.2"], wire_parents=wire_parents
    )

    geoset = SimpleNamespace(Name="Geometrical Set.1")
    hybrid_shapes = FakeCollection(name="HybridShapes", parent=geoset if wire_parents else None)
    hybrid_sketches = FakeCollection(name="HybridSketches", parent=geoset if wire_parents else None)
    hybrid_shapes._items = [
        SimpleNamespace(Name="Line.1", Parent=hybrid_shapes if wire_parents else None)
    ]
    hybrid_sketches._items = [
        SimpleNamespace(Name="Sketch.3", Parent=hybrid_sketches if wire_parents else None)
    ]
    geoset.HybridShapes = hybrid_shapes
    geoset.HybridSketches = hybrid_sketches

    part = SimpleNamespace(
        MainBody=main_body,
        Bodies=FakeCollection([main_body, body2]),
        HybridBodies=FakeCollection([geoset]),
        InWorkObject=None,
    )
    if wire_parents:
        main_body.Parent = part.Bodies
        body2.Parent = part.Bodies
        geoset.Parent = part.HybridBodies
        part.Bodies.Parent = part
        part.HybridBodies.Parent = part

    conn = CATIAConnection()
    conn.get_active_part = lambda: part  # type: ignore[method-assign]
    return conn, part, main_body, body2, geoset


def test_in_work_second_body_returns_second_body():
    conn, part, _, body2, _ = make_fake_part()
    part.InWorkObject = body2
    assert conn.get_active_part_body() is body2


def test_in_work_feature_in_second_body_returns_second_body():
    for wire_parents in (False, True):
        conn, part, _, body2, _ = make_fake_part(wire_parents=wire_parents)
        part.InWorkObject = body2.Shapes.Item(1)
        assert conn.get_active_part_body() is body2


def test_in_work_sketch_in_second_body_returns_second_body():
    for wire_parents in (False, True):
        conn, part, _, body2, _ = make_fake_part(wire_parents=wire_parents)
        part.InWorkObject = body2.Sketches.Item(1)
        assert conn.get_active_part_body() is body2


def test_in_work_geometrical_set_or_unset_falls_back_to_main_body():
    for wire_parents in (False, True):
        conn, part, main_body, _, geoset = make_fake_part(wire_parents=wire_parents)

        part.InWorkObject = geoset
        assert conn.get_active_part_body() is main_body

        part.InWorkObject = geoset.HybridShapes.Item(1)
        assert conn.get_active_part_body() is main_body

        part.InWorkObject = geoset.HybridSketches.Item(1)
        assert conn.get_active_part_body() is main_body

        part.InWorkObject = None
        assert conn.get_active_part_body() is main_body


def test_pad_targets_second_body_when_its_sketch_is_in_work():
    conn, part, _, body2, _ = make_fake_part(wire_parents=True)
    part.InWorkObject = body2.Sketches.Item(1)

    pad_calls = []

    class FakeShapeFactory:
        def AddNewPad(self, sketch, height):
            pad_calls.append((sketch, height, part.InWorkObject))
            return SimpleNamespace(Name="Pad.3")

    part.ShapeFactory = FakeShapeFactory()
    part.UpdateObject = lambda obj: None
    conn.ensure_connected = lambda: None  # type: ignore[method-assign]
    conn.refresh_display = lambda: None  # type: ignore[method-assign]

    tools = PartDesignTools(conn)
    out = tools._pad({"height": 15.0})

    assert "Pad.3" in out
    assert pad_calls[0][0] is body2.Sketches.Item(1)
    assert pad_calls[0][1] == 15.0
    assert pad_calls[0][2] is body2
    assert part.InWorkObject is body2
