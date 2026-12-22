"""Tests for catia_checkpoint_save and catia_checkpoint_restore."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from catia_mcp.server import CATIAMCPServer


class _FakeCollection:
    def __init__(self, items: list) -> None:
        self._items = items

    @property
    def Count(self) -> int:
        return len(self._items)

    def Item(self, key: int | str):
        if isinstance(key, int):
            return self._items[key - 1]
        for item in self._items:
            if item.Name == key:
                return item
        raise KeyError(key)


class _FakeParam:
    def __init__(self, name: str, value: float) -> None:
        self.Name = name
        self.Value = value


class _FakeSelection:
    def __init__(self, shapes_list: list) -> None:
        self._shapes_list = shapes_list
        self._selected: list = []
        self.deleted_order: list[str] = []

    def Clear(self) -> None:
        self._selected.clear()

    def Add(self, obj) -> None:
        self._selected.append(obj)

    def Delete(self) -> None:
        for obj in list(self._selected):
            self.deleted_order.append(obj.Name)
            if obj in self._shapes_list:
                self._shapes_list.remove(obj)
        self._selected.clear()


def test_checkpoint_tree_snapshot_save_and_restore():
    pad = SimpleNamespace(Name="Pad.1")
    shapes_list = [pad]
    body = SimpleNamespace(Name="PartBody", Shapes=_FakeCollection(shapes_list))
    p_len = _FakeParam("Part1\\Pad.1\\FirstLimit\\Length", 20.0)
    params = _FakeCollection([p_len])
    sel = _FakeSelection(shapes_list)
    updated = 0

    def fake_update() -> None:
        nonlocal updated
        updated += 1

    part = SimpleNamespace(
        Name="Part1",
        Bodies=_FakeCollection([body]),
        Parameters=params,
        Update=fake_update,
    )
    doc = SimpleNamespace(Name="Bracket.CATPart", Part=part, Selection=sel)

    async def run():
        server = CATIAMCPServer()
        server.connection.app = SimpleNamespace(
            Caption="CATIA V5",
            ActiveDocument=doc,
            ActiveWindow=SimpleNamespace(ActiveViewer=SimpleNamespace(Reframe=lambda: None)),
        )
        try:
            res_save = await server.call_tool("catia_checkpoint_save", {"checkpoint_id": "before-fillet"})
            assert not res_save.isError
            saved = json.loads(res_save.content[0].text)
            assert saved["checkpoint_id"] == "before-fillet"
            assert saved["features_count"] == 1
            assert saved["parameters_count"] == 1

            # Simulate risky modeling steps after checkpoint
            shapes_list.append(SimpleNamespace(Name="Pocket.1"))
            shapes_list.append(SimpleNamespace(Name="EdgeFillet.1"))
            p_len.Value = 50.0

            res_restore = await server.call_tool("catia_checkpoint_restore", {})
            assert not res_restore.isError
            restored = json.loads(res_restore.content[0].text)
            assert restored["checkpoint_id"] == "before-fillet"
            assert restored["deleted_features"] == ["EdgeFillet.1", "Pocket.1"]
            assert restored["restored_parameters"] == ["Part1\\Pad.1\\FirstLimit\\Length"]
            assert [s.Name for s in shapes_list] == ["Pad.1"]
            assert p_len.Value == 20.0
            assert updated == 1
        finally:
            await server.close()

    asyncio.run(run())


def test_checkpoint_file_backup_and_document_mismatch_guard():
    events: list[str] = []

    class _FakeDoc:
        def __init__(self, name: str) -> None:
            self.Name = name

        def SaveAs(self, path: str) -> None:
            events.append(f"SaveAs:{path}")

        def Close(self) -> None:
            events.append(f"Close:{self.Name}")

    class _FakeDocs:
        def Open(self, path: str):
            events.append(f"Open:{path}")
            return _FakeDoc("Bracket.CATPart")

    async def run():
        server = CATIAMCPServer()
        doc = _FakeDoc("Bracket.CATPart")
        server.connection.app = SimpleNamespace(
            Caption="CATIA V5",
            ActiveDocument=doc,
            Documents=_FakeDocs(),
            ActiveWindow=SimpleNamespace(ActiveViewer=SimpleNamespace(Reframe=lambda: None)),
        )
        try:
            res = await server.call_tool(
                "catia_checkpoint_save",
                {"checkpoint_id": "disk-1", "backup_path": "/tmp/bracket_backup.CATPart"},
            )
            assert not res.isError
            res2 = await server.call_tool("catia_checkpoint_restore", {"checkpoint_id": "disk-1"})
            assert not res2.isError
            assert events == [
                "SaveAs:/tmp/bracket_backup.CATPart",
                "Close:Bracket.CATPart",
                "Open:/tmp/bracket_backup.CATPart",
            ]
        finally:
            await server.close()

    asyncio.run(run())
