"""Tests for safe file-backed CATPart checkpoints."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from catia_mcp.server import CATIAMCPServer


class _FakeDocs:
    def __init__(self, docs: list) -> None:
        self.items = docs
        self.opened: list[str] = []

    @property
    def Count(self) -> int:
        return len(self.items)

    def Item(self, index: int):
        return self.items[index - 1]

    def Open(self, path: str):
        self.opened.append(path)
        reopened = _FakeDoc(Path(path).name, path, saved=True)
        reopened.Part = SimpleNamespace()
        self.items.append(reopened)
        return reopened


class _FakeDoc:
    def __init__(self, name: str, full_name: str, *, saved: bool) -> None:
        self.Name = name
        self.FullName = full_name
        self.Saved = saved
        self.closed = False
        self.Part = SimpleNamespace()

    def Close(self) -> None:
        self.closed = True


def test_checkpoint_copies_saved_part_and_restores_by_full_path(tmp_path):
    source = tmp_path / "Bracket.CATPart"
    source.write_bytes(b"checkpoint-state")
    doc = _FakeDoc(source.name, str(source), saved=True)
    docs = _FakeDocs([doc])

    async def run():
        server = CATIAMCPServer()
        server.connection.app = SimpleNamespace(
            Caption="CATIA V5",
            ActiveDocument=doc,
            Documents=docs,
            ActiveWindow=SimpleNamespace(ActiveViewer=SimpleNamespace(Reframe=lambda: None)),
        )
        try:
            saved = await server.call_tool(
                "catia_checkpoint_save", {"checkpoint_id": "before-modeling"}
            )
            assert not saved.isError
            payload = json.loads(saved.content[0].text)
            assert payload["mode"] == "file_backup"
            assert Path(payload["backup_path"]).read_bytes() == b"checkpoint-state"

            source.write_bytes(b"modified-state")
            doc.Saved = False
            refused = await server.call_tool(
                "catia_checkpoint_restore", {"checkpoint_id": "before-modeling"}
            )
            assert refused.isError
            assert "discard_unsaved=true" in refused.content[0].text
            assert source.read_bytes() == b"modified-state"

            restored = await server.call_tool(
                "catia_checkpoint_restore",
                {"checkpoint_id": "before-modeling", "discard_unsaved": True},
            )
            assert not restored.isError
            result = json.loads(restored.content[0].text)
            assert result["discarded_unsaved"] is True
            assert source.read_bytes() == b"checkpoint-state"
            assert doc.closed is True
            assert docs.opened == [str(source)]
        finally:
            await server.close()

    asyncio.run(run())


def test_checkpoint_does_not_close_unrelated_active_document(tmp_path):
    source = tmp_path / "Bracket.CATPart"
    source.write_bytes(b"stable")
    target = _FakeDoc(source.name, str(source), saved=True)
    unrelated = _FakeDoc("Other.CATPart", str(tmp_path / "Other.CATPart"), saved=True)
    docs = _FakeDocs([target, unrelated])

    async def run():
        server = CATIAMCPServer()
        server.connection.app = SimpleNamespace(
            Caption="CATIA V5",
            ActiveDocument=target,
            Documents=docs,
            ActiveWindow=SimpleNamespace(ActiveViewer=SimpleNamespace(Reframe=lambda: None)),
        )
        try:
            saved = await server.call_tool(
                "catia_checkpoint_save", {"checkpoint_id": "safe-target"}
            )
            assert not saved.isError

            server.connection.app.ActiveDocument = unrelated
            source.write_bytes(b"changed")
            restored = await server.call_tool(
                "catia_checkpoint_restore", {"checkpoint_id": "safe-target"}
            )
            assert not restored.isError
            assert target.closed is True
            assert unrelated.closed is False
            assert source.read_bytes() == b"stable"
        finally:
            await server.close()

    asyncio.run(run())


def test_checkpoint_requires_saved_catpart_on_disk(tmp_path):
    unsaved = _FakeDoc("Unsaved.CATPart", str(tmp_path / "Unsaved.CATPart"), saved=False)

    async def run():
        server = CATIAMCPServer()
        server.connection.app = SimpleNamespace(Caption="CATIA V5", ActiveDocument=unsaved)
        try:
            result = await server.call_tool("catia_checkpoint_save", {})
            assert result.isError
            assert "Save it before creating a checkpoint" in result.content[0].text
        finally:
            await server.close()

    asyncio.run(run())
