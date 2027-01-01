"""Tests for optional ASCII-to-Binary STL conversion in catia_export."""

from __future__ import annotations

import asyncio
import struct
from types import SimpleNamespace

from catia_mcp.server import CATIAMCPServer

ASCII_STL = b"""solid CATIA STL
  facet normal 0.0 0.0 1.0
    outer loop
      vertex 0.0 0.0 0.0
      vertex 10.0 0.0 0.0
      vertex 0.0 10.0 0.0
    endloop
  endfacet
  facet normal 0.0 0.0 -1.0
    outer loop
      vertex 0.0 0.0 0.0
      vertex 0.0 10.0 0.0
      vertex 10.0 0.0 0.0
    endloop
  endfacet
endsolid CATIA STL
"""


class _FakeDoc:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def ExportData(self, path: str, _fmt: str) -> None:
        with open(path, "wb") as fh:
            fh.write(self._payload)


def test_export_binary_stl_converts_catia_ascii_stl(tmp_path):
    out = tmp_path / "part.stl"

    async def run():
        server = CATIAMCPServer()
        server.connection.app = SimpleNamespace(
            Caption="CATIA V5",
            ActiveDocument=_FakeDoc(ASCII_STL),
        )
        try:
            res = await server.call_tool(
                "catia_export", {"file_path": str(out), "binary_stl": True}
            )
            assert not res.isError
            assert "binary STL" in res.content[0].text
            raw = out.read_bytes()
            assert len(raw) == 84 + 50 * 2
            tri_count = struct.unpack_from("<I", raw, 80)[0]
            assert tri_count == 2
            vals = struct.unpack_from("<12fH", raw, 84)
            assert vals[0:3] == (0.0, 0.0, 1.0)
            assert vals[6:9] == (10.0, 0.0, 0.0)
            assert vals[12] == 0
        finally:
            await server.close()

    asyncio.run(run())


def test_export_defaults_to_raw_catia_stl(tmp_path):
    out = tmp_path / "raw.stl"

    async def run():
        server = CATIAMCPServer()
        server.connection.app = SimpleNamespace(
            Caption="CATIA V5",
            ActiveDocument=_FakeDoc(ASCII_STL),
        )
        try:
            res = await server.call_tool("catia_export", {"file_path": str(out)})
            assert not res.isError
            assert out.read_bytes() == ASCII_STL
        finally:
            await server.close()

    asyncio.run(run())
