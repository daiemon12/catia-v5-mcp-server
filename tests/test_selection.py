"""Tests for catia_get_selection and use_selection targeting in PartDesignTools."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from catia_mcp.server import CATIAMCPServer, READ_ONLY_TOOLS


class _FakeSelectedElement:
    def __init__(self, elem_type: str, name: str, parent_name: str, ref: object) -> None:
        self.Type = elem_type
        self.Value = SimpleNamespace(Name=name, Parent=SimpleNamespace(Name=parent_name))
        self.Reference = ref


class _FakeSelection:
    def __init__(self, items: list[_FakeSelectedElement]) -> None:
        self._items = items
        self.cleared = False

    @property
    def Count(self) -> int:
        return len(self._items)

    def Item(self, idx: int) -> _FakeSelectedElement:
        return self._items[idx - 1]

    def Clear(self) -> None:
        self.cleared = True
        self._items = []


def test_get_selection_is_read_only_and_preserves_hso():
    assert "catia_get_selection" in READ_ONLY_TOOLS

    async def run():
        server = CATIAMCPServer(read_only=True)
        sel = _FakeSelection([
            _FakeSelectedElement("BiDimFeatEdge", "EdgeFillet.3", "PartBody", "ref-1"),
            _FakeSelectedElement("Face", "Face.2", "Pad.1", "ref-2"),
        ])
        doc = SimpleNamespace(Name="Bracket.CATPart", Selection=sel)
        server.connection.app = SimpleNamespace(Caption="CATIA V5", ActiveDocument=doc)
        try:
            res = await server.call_tool("catia_get_selection", {})
            assert not res.isError
            data = json.loads(res.content[0].text)
            assert data["document"] == "Bracket.CATPart"
            assert data["count"] == 2
            assert data["items"][0]["name"] == "EdgeFillet.3"
            assert data["items"][0]["parent"] == "PartBody"
            assert sel.cleared is False
        finally:
            await server.close()

    asyncio.run(run())


def test_fillet_and_shell_use_selection_targets_hso_references():
    added_fillet_refs: list[object] = []
    added_shell_refs: list[object] = []

    class _FakeFillet:
        Name = "EdgeFillet.1"

        def AddObjectToFillet(self, ref: object) -> None:
            added_fillet_refs.append(ref)

    class _FakeShell:
        Name = "Shell.1"

        def AddFaceToRemove(self, ref: object) -> None:
            added_shell_refs.append(ref)

    class _FakeShapeFactory:
        def __init__(self) -> None:
            self.fillet_calls: list[tuple[object, int, float]] = []
            self.shell_calls: list[tuple[object, float, float]] = []

        def AddNewSolidEdgeFilletWithConstantRadius(self, ref, prop, radius):
            self.fillet_calls.append((ref, prop, radius))
            return _FakeFillet()

        def AddNewShell(self, ref, inner, outer):
            self.shell_calls.append((ref, inner, outer))
            return _FakeShell()

    async def run():
        server = CATIAMCPServer()
        sf = _FakeShapeFactory()
        main_body = SimpleNamespace(Name="PartBody")
        part = SimpleNamespace(
            MainBody=main_body,
            InWorkObject=main_body,
            ShapeFactory=sf,
            UpdateObject=lambda _obj: None,
        )
        sel = _FakeSelection([
            _FakeSelectedElement("Edge", "Edge.A", "PartBody", "ref-A"),
            _FakeSelectedElement("Edge", "Edge.B", "PartBody", "ref-B"),
        ])
        doc = SimpleNamespace(Name="Bracket.CATPart", Part=part, Selection=sel)
        server.connection.app = SimpleNamespace(
            Caption="CATIA V5",
            ActiveDocument=doc,
            ActiveWindow=SimpleNamespace(ActiveViewer=SimpleNamespace(Reframe=lambda: None)),
        )
        try:
            res = await server.call_tool("catia_fillet", {"radius": 3.0, "use_selection": True})
            assert not res.isError
            assert sf.fillet_calls == [("ref-A", 1, 3.0)]
            assert added_fillet_refs == ["ref-B"]

            sel._items = [
                _FakeSelectedElement("Face", "Face.A", "PartBody", "face-A"),
                _FakeSelectedElement("Face", "Face.B", "PartBody", "face-B"),
            ]
            res2 = await server.call_tool("catia_shell", {"thickness": 2.0, "use_selection": True})
            assert not res2.isError
            assert sf.shell_calls == [("face-A", 2.0, 0)]
            assert added_shell_refs == ["face-B"]
        finally:
            await server.close()

    asyncio.run(run())


def test_selection_type_and_cardinality_are_validated_before_mutation():
    async def run():
        server = CATIAMCPServer()
        main_body = SimpleNamespace(Name="PartBody")
        part = SimpleNamespace(
            MainBody=main_body,
            InWorkObject=main_body,
            ShapeFactory=SimpleNamespace(),
            UpdateObject=lambda _obj: None,
        )
        sel = _FakeSelection([
            _FakeSelectedElement("Face", "Face.1", "PartBody", "face-1"),
        ])
        doc = SimpleNamespace(Name="Bracket.CATPart", Part=part, Selection=sel)
        server.connection.app = SimpleNamespace(
            Caption="CATIA V5",
            ActiveDocument=doc,
            ActiveWindow=SimpleNamespace(ActiveViewer=SimpleNamespace(Reframe=lambda: None)),
        )
        try:
            wrong_type = await server.call_tool(
                "catia_chamfer", {"length": 2.0, "use_selection": True}
            )
            assert wrong_type.isError
            assert "require a edge" in wrong_type.content[0].text

            sel._items = [
                _FakeSelectedElement("ConstRadEdgeFillet", "EdgeFillet.1", "PartBody", "fillet-1"),
            ]
            fillet_feature = await server.call_tool(
                "catia_chamfer", {"length": 2.0, "use_selection": True}
            )
            assert fillet_feature.isError
            assert "ConstRadEdgeFillet" in fillet_feature.content[0].text

            sel._items = [
                _FakeSelectedElement("HybridShapeExtrudeSurface", "Extrude.1", "Geometrical Set.1", "surf-1"),
            ]
            gsd_surface = await server.call_tool(
                "catia_shell", {"thickness": 2.0, "use_selection": True}
            )
            assert gsd_surface.isError
            assert "HybridShapeExtrudeSurface" in gsd_surface.content[0].text

            sel._items = [
                _FakeSelectedElement("TriDimFeatEdge", "Edge.1", "PartBody", "edge-1"),
                _FakeSelectedElement("TriDimFeatEdge", "Edge.2", "PartBody", "edge-2"),
            ]
            too_many = await server.call_tool(
                "catia_chamfer", {"length": 2.0, "use_selection": True}
            )
            assert too_many.isError
            assert "at most 1" in too_many.content[0].text
        finally:
            await server.close()

    asyncio.run(run())


def test_fillet_reports_rejected_selected_edges():
    class _Fillet:
        Name = "EdgeFillet.1"

        def AddObjectToFillet(self, ref: object) -> None:
            if ref == "bad-ref":
                raise RuntimeError("edge is not filletable")

    class _ShapeFactory:
        def AddNewSolidEdgeFilletWithConstantRadius(self, ref, _prop, _radius):
            assert ref == "good-ref"
            return _Fillet()

    async def run():
        server = CATIAMCPServer()
        body = SimpleNamespace(Name="PartBody")
        part = SimpleNamespace(
            MainBody=body,
            InWorkObject=body,
            ShapeFactory=_ShapeFactory(),
            UpdateObject=lambda _obj: None,
        )
        selection = _FakeSelection([
            _FakeSelectedElement("Edge", "Edge.good", "PartBody", "good-ref"),
            _FakeSelectedElement("Edge", "Edge.bad", "PartBody", "bad-ref"),
        ])
        server.connection.app = SimpleNamespace(
            Caption="CATIA V5",
            ActiveDocument=SimpleNamespace(
                Name="Bracket.CATPart", Part=part, Selection=selection
            ),
            ActiveWindow=SimpleNamespace(ActiveViewer=SimpleNamespace(Reframe=lambda: None)),
        )
        try:
            result = await server.call_tool(
                "catia_fillet", {"radius": 3.0, "use_selection": True}
            )
            assert not result.isError
            text = result.content[0].text
            first_sentence = text.split(". Feature:", 1)[0]
            assert "on Edge.good" in first_sentence
            assert "Edge.bad" not in first_sentence
            assert "Applied: Edge.good" in text
            assert "Skipped: Edge.bad: edge is not filletable" in text
        finally:
            await server.close()

    asyncio.run(run())
