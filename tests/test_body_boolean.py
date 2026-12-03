"""Offline unit tests for Part Design Body management and Boolean operations."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from catia_mcp.connection import CATIAConnection
from catia_mcp.tools.part_design import PartDesignTools


class FakeCollection:
    def __init__(self, items: list | None = None, *, parent=None) -> None:
        self._items = list(items or [])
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

    def Add(self):
        body = make_body(f"Body.{len(self._items) + 1}")
        self._items.append(body)
        return body


def make_body(name: str, *, shape_names: tuple[str, ...] = (), sketch_names: tuple[str, ...] = ()):
    body = SimpleNamespace(Name=name)
    body.Shapes = FakeCollection(
        [SimpleNamespace(Name=s) for s in shape_names], parent=body
    )
    body.Sketches = FakeCollection(
        [SimpleNamespace(Name=s) for s in sketch_names], parent=body
    )
    return body


class FakeShapeFactory:
    def __init__(self, part) -> None:
        self.part = part
        self.calls: list[tuple[str, object, object]] = []

    def _op(self, kind: str, ref_body):
        self.calls.append((kind, self.part.InWorkObject, ref_body))
        return SimpleNamespace(Name=f"{kind}.{len(self.calls)}")

    def AddNewAdd(self, ref_body):
        return self._op("Add", ref_body)

    def AddNewRemove(self, ref_body):
        return self._op("Remove", ref_body)

    def AddNewIntersect(self, ref_body):
        return self._op("Intersect", ref_body)

    def AddNewAssemble(self, ref_body):
        return self._op("Assemble", ref_body)

    def AddNewTrim(self, ref_body):
        return self._op("Trim", ref_body)


def make_tools():
    main_body = make_body("PartBody", shape_names=("Pad.1",), sketch_names=("Sketch.1",))
    body2 = make_body("Body.2", shape_names=("Pad.2",), sketch_names=("Sketch.2",))
    geoset = SimpleNamespace(Name="Geometrical Set.1")

    part = SimpleNamespace(
        MainBody=main_body,
        Bodies=FakeCollection([main_body, body2]),
        HybridBodies=FakeCollection([geoset]),
        InWorkObject=main_body,
        UpdateObject=lambda obj: None,
    )
    sf = FakeShapeFactory(part)
    part.ShapeFactory = sf

    conn = CATIAConnection()
    conn.ensure_connected = lambda: None  # type: ignore[method-assign]
    conn.get_active_part = lambda: part  # type: ignore[method-assign]
    conn.refresh_display = lambda: None  # type: ignore[method-assign]

    return PartDesignTools(conn), part, main_body, body2, geoset, sf


def test_create_body_sets_name_and_in_work_object():
    tools, part, _, _, _, _ = make_tools()
    msg = tools.execute("catia_create_body", {"name": "DOG_HOUSE_1"})
    assert "DOG_HOUSE_1" in msg
    assert part.Bodies.Count == 3
    assert part.InWorkObject is part.Bodies.Item(3)
    assert part.InWorkObject.Name == "DOG_HOUSE_1"


def test_set_active_body_and_missing_body_error():
    tools, part, _, body2, _, _ = make_tools()
    msg = tools.execute("catia_set_active_body", {"body_name": "Body.2"})
    assert "Body.2" in msg
    assert part.InWorkObject is body2

    with pytest.raises(RuntimeError, match="not found"):
        tools.execute("catia_set_active_body", {"body_name": "MissingBody"})


def test_list_bodies_tracks_body_feature_sketch_and_geoset():
    tools, part, main_body, body2, geoset, _ = make_tools()

    part.InWorkObject = body2.Sketches.Item(1)
    listed = json.loads(tools.execute("catia_list_bodies", {}))
    assert listed == [
        {"index": 1, "name": "PartBody", "feature_count": 1, "active": False},
        {"index": 2, "name": "Body.2", "feature_count": 1, "active": True},
    ]

    part.InWorkObject = geoset
    listed_gs = json.loads(tools.execute("catia_list_bodies", {}))
    assert all(entry["active"] is False for entry in listed_gs)

    part.InWorkObject = main_body
    listed_main = json.loads(tools.execute("catia_list_bodies", {}))
    assert listed_main[0]["active"] is True and listed_main[1]["active"] is False


@pytest.mark.parametrize(
    ("tool_name", "expected_kind"),
    [
        ("catia_boolean_add", "Add"),
        ("catia_boolean_remove", "Remove"),
        ("catia_boolean_intersect", "Intersect"),
        ("catia_boolean_assemble", "Assemble"),
        ("catia_boolean_union_trim", "Trim"),
    ],
)
def test_boolean_ops_dispatch_and_set_target_in_work(tool_name, expected_kind):
    tools, part, main_body, body2, _, sf = make_tools()
    part.InWorkObject = body2  # active body != target_body when explicitly passed

    out = tools.execute(
        tool_name,
        {"body_name": "Body.2", "target_body": "PartBody"},
    )
    assert expected_kind in out
    assert sf.calls == [(expected_kind, main_body, body2)]
    assert part.InWorkObject is main_body


def test_boolean_op_defaults_target_to_active_body_and_rejects_same_body():
    tools, part, main_body, body2, _, sf = make_tools()
    body3 = make_body("Body.3", shape_names=("Pad.3",))
    part.Bodies._items.append(body3)
    part.InWorkObject = body2

    tools.execute("catia_boolean_remove", {"body_name": "Body.3"})
    assert sf.calls == [("Remove", body2, body3)]

    with pytest.raises(RuntimeError, match="two separate bodies"):
        tools.execute("catia_boolean_add", {"body_name": "Body.2", "target_body": "Body.2"})

    part.InWorkObject = main_body
    with pytest.raises(RuntimeError, match="not found"):
        tools.execute("catia_boolean_add", {"body_name": "UnknownBody"})
