"""Tests for safe file-backed CATPart checkpoints."""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

from catia_mcp.server import CATIAMCPServer


class _FakeDocs:
    def __init__(self, docs: list) -> None:
        self.items = docs
        self.opened: list[str] = []
        for doc in self.items:
            doc._collection = self

    @property
    def Count(self) -> int:
        return len(self.items)

    def Item(self, index: int):
        return self.items[index - 1]

    def Open(self, path: str):
        self.opened.append(path)
        reopened = _FakeDoc(Path(path).name, path, saved=True)
        reopened._collection = self
        self.items.append(reopened)
        return reopened


class _FakeDoc:
    def __init__(
        self,
        name: str,
        full_name: str,
        *,
        saved: bool,
        stay_loaded_on_close: bool = False,
    ) -> None:
        self.Name = name
        self.FullName = full_name
        self.Saved = saved
        self.closed = False
        self.Part = SimpleNamespace()
        self._collection: _FakeDocs | None = None
        self._stay_loaded_on_close = stay_loaded_on_close

    def Close(self) -> None:
        self.closed = True
        if not self._stay_loaded_on_close and self._collection is not None:
            if self in self._collection.items:
                self._collection.items.remove(self)


def test_checkpoint_dir_is_created_lazily_on_first_save(tmp_path):
    source = tmp_path / "Bracket.CATPart"
    source.write_bytes(b"checkpoint-state")
    doc = _FakeDoc(source.name, str(source), saved=True)
    docs = _FakeDocs([doc])

    async def run():
        server = CATIAMCPServer()
        assert server.document_tools._checkpoint_dir is None
        server.connection.app = SimpleNamespace(
            Caption="CATIA V5",
            ActiveDocument=doc,
            Documents=docs,
        )
        try:
            saved = await server.call_tool("catia_checkpoint_save", {})
            assert not saved.isError
            assert server.document_tools._checkpoint_dir is not None
            assert server.document_tools._checkpoint_dir.is_dir()
        finally:
            await server.close()

    asyncio.run(run())


def test_checkpoint_copies_saved_part_preserves_case_and_keeps_pre_restore_backup(tmp_path):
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
            assert payload["source_path"] == str(source)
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
            assert result["source_path"] == str(source)
            assert source.read_bytes() == b"checkpoint-state"
            assert Path(result["pre_restore_backup_path"]).read_bytes() == b"modified-state"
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


def test_checkpoint_aborts_if_document_stays_loaded_after_close(tmp_path):
    source = tmp_path / "AssemblyPart.CATPart"
    source.write_bytes(b"v1")
    doc = _FakeDoc(source.name, str(source), saved=True, stay_loaded_on_close=True)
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
            saved = await server.call_tool("catia_checkpoint_save", {"checkpoint_id": "asm"})
            assert not saved.isError

            source.write_bytes(b"v2")
            restored = await server.call_tool("catia_checkpoint_restore", {"checkpoint_id": "asm"})
            assert restored.isError
            assert "remained loaded" in restored.content[0].text
            assert source.read_bytes() == b"v2"
            assert docs.opened == []
        finally:
            await server.close()

    asyncio.run(run())


def test_checkpoint_reopens_original_when_replace_fails(tmp_path, monkeypatch):
    source = tmp_path / "Bracket.CATPart"
    source.write_bytes(b"v1")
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
            saved = await server.call_tool("catia_checkpoint_save", {"checkpoint_id": "fail-test"})
            assert not saved.isError

            source.write_bytes(b"v2")
            real_copy2 = shutil.copy2

            def failing_copy2(src, dst, *args, **kwargs):
                if str(dst).endswith(".restore.tmp"):
                    raise OSError("disk full")
                return real_copy2(src, dst, *args, **kwargs)

            monkeypatch.setattr(shutil, "copy2", failing_copy2)
            restored = await server.call_tool(
                "catia_checkpoint_restore", {"checkpoint_id": "fail-test"}
            )
            assert restored.isError
            assert "disk full" in restored.content[0].text
            assert "Original document was reopened" in restored.content[0].text
            assert docs.opened == [str(source)]
            assert source.read_bytes() == b"v2"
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
