"""Tests for explicit file replacement and unsaved-document safeguards."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from catia_mcp.server import CATIAMCPServer


def test_save_as_and_export_refuse_existing_targets_without_overwrite(tmp_path):
    target = tmp_path / "existing.stp"
    target.write_bytes(b"old")
    events: list[tuple[str, str]] = []

    class _Doc:
        Name = "Bracket.CATPart"
        Saved = True

        def SaveAs(self, path: str) -> None:
            events.append(("save", path))

        def ExportData(self, path: str, fmt: str) -> None:
            events.append(("export", f"{path}:{fmt}"))

    async def run():
        server = CATIAMCPServer()
        server.connection.app = SimpleNamespace(
            Caption="CATIA V5",
            ActiveDocument=_Doc(),
            ActiveWindow=SimpleNamespace(ActiveViewer=SimpleNamespace(Reframe=lambda: None)),
        )
        try:
            refused_save = await server.call_tool(
                "catia_save_document", {"file_path": str(target)}
            )
            assert refused_save.isError
            assert "overwrite=true" in refused_save.content[0].text

            refused_export = await server.call_tool(
                "catia_export", {"file_path": str(target), "format": "step"}
            )
            assert refused_export.isError
            assert "overwrite=true" in refused_export.content[0].text

            saved = await server.call_tool(
                "catia_save_document", {"file_path": str(target), "overwrite": True}
            )
            exported = await server.call_tool(
                "catia_export",
                {"file_path": str(target), "format": "step", "overwrite": True},
            )
            assert not saved.isError
            assert not exported.isError
            assert events == [("save", str(target)), ("export", f"{target}:stp")]
        finally:
            await server.close()

    asyncio.run(run())


def test_close_refuses_unsaved_changes_without_explicit_discard():
    class _Doc:
        Name = "Bracket.CATPart"
        Saved = False

        def Close(self) -> None:
            self.closed = True

    async def run():
        server = CATIAMCPServer()
        doc = _Doc()
        server.connection.app = SimpleNamespace(Caption="CATIA V5", ActiveDocument=doc)
        try:
            refused = await server.call_tool("catia_close_document", {})
            assert refused.isError
            assert "discard=true" in refused.content[0].text

            closed = await server.call_tool("catia_close_document", {"discard": True})
            assert not closed.isError
            assert "discarded unsaved changes" in closed.content[0].text
        finally:
            await server.close()

    asyncio.run(run())
