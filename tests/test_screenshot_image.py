"""Tests for inline MCP ImageContent support in catia_screenshot."""

from __future__ import annotations

import asyncio
import base64

from mcp.types import ImageContent, TextContent

from catia_mcp.server import CATIAMCPServer

FAKE_JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"


class _FakeViewer:
    def __init__(self) -> None:
        self.captures: list[tuple[int, str]] = []

    def CaptureToFile(self, fmt: int, path: str) -> None:
        self.captures.append((fmt, path))
        with open(path, "wb") as fh:
            fh.write(FAKE_JPEG)


class _FakeWindow:
    def __init__(self) -> None:
        self.ActiveViewer = _FakeViewer()


class _FakeApp:
    def __init__(self) -> None:
        self.Caption = "CATIA V5"
        self.ActiveWindow = _FakeWindow()


def test_screenshot_inline_image_without_file_path():
    async def run():
        server = CATIAMCPServer()
        app = _FakeApp()
        server.connection.app = app
        try:
            res = await server.call_tool("catia_screenshot", {"inline_image": True})
            assert not res.isError
            assert len(res.content) == 2
            assert isinstance(res.content[0], TextContent)
            assert isinstance(res.content[1], ImageContent)
            assert res.content[1].mimeType == "image/jpeg"
            assert base64.b64decode(res.content[1].data) == FAKE_JPEG
            # Temporary file should have been cleaned up after returning.
            _, temp_path = app.ActiveWindow.ActiveViewer.captures[0]
            import os

            assert not os.path.exists(temp_path)
        finally:
            await server.close()

    asyncio.run(run())


def test_screenshot_inline_image_with_file_path(tmp_path):
    async def run():
        server = CATIAMCPServer()
        app = _FakeApp()
        server.connection.app = app
        out = tmp_path / "shot.jpg"
        try:
            res = await server.call_tool(
                "catia_screenshot", {"file_path": str(out), "inline_image": True}
            )
            assert not res.isError
            assert isinstance(res.content[1], ImageContent)
            assert res.content[1].mimeType == "image/jpeg"
            assert out.read_bytes() == FAKE_JPEG
        finally:
            await server.close()

    asyncio.run(run())


def test_screenshot_backwards_compatible_text_only(tmp_path):
    async def run():
        server = CATIAMCPServer()
        app = _FakeApp()
        server.connection.app = app
        out = tmp_path / "legacy.jpg"
        try:
            res = await server.call_tool("catia_screenshot", {"file_path": str(out)})
            assert not res.isError
            assert len(res.content) == 1
            assert isinstance(res.content[0], TextContent)
            assert "Screenshot saved to" in res.content[0].text
        finally:
            await server.close()

    asyncio.run(run())


def test_screenshot_rejects_missing_path_when_inline_false():
    async def run():
        server = CATIAMCPServer()
        server.connection.app = _FakeApp()
        try:
            res = await server.call_tool("catia_screenshot", {})
            assert res.isError
        finally:
            await server.close()

    asyncio.run(run())


def test_screenshot_rejects_non_jpeg_inline_path(tmp_path):
    async def run():
        server = CATIAMCPServer()
        server.connection.app = _FakeApp()
        try:
            res = await server.call_tool(
                "catia_screenshot",
                {"file_path": str(tmp_path / "shot.tif"), "inline_image": True},
            )
            assert res.isError
            assert "only supports JPEG" in res.content[0].text
        finally:
            await server.close()

    asyncio.run(run())


def test_screenshot_rejects_empty_capture(tmp_path):
    class _EmptyViewer(_FakeViewer):
        def CaptureToFile(self, fmt: int, path: str) -> None:
            self.captures.append((fmt, path))
            open(path, "wb").close()

    class _EmptyApp(_FakeApp):
        def __init__(self) -> None:
            self.Caption = "CATIA V5"
            self.ActiveWindow = _FakeWindow()
            self.ActiveWindow.ActiveViewer = _EmptyViewer()

    async def run():
        server = CATIAMCPServer()
        server.connection.app = _EmptyApp()
        try:
            res = await server.call_tool(
                "catia_screenshot", {"file_path": str(tmp_path / "empty.jpg")}
            )
            assert res.isError
            assert "non-empty screenshot" in res.content[0].text
        finally:
            await server.close()

    asyncio.run(run())


def test_screenshot_overwrites_existing_by_default_and_respects_overwrite_false(tmp_path):
    async def run():
        server = CATIAMCPServer()
        server.connection.app = _FakeApp()
        out = tmp_path / "shot.jpg"
        out.write_bytes(b"old-image")
        try:
            res_refused = await server.call_tool(
                "catia_screenshot", {"file_path": str(out), "overwrite": False}
            )
            assert res_refused.isError
            assert out.read_bytes() == b"old-image"

            res_ok = await server.call_tool("catia_screenshot", {"file_path": str(out)})
            assert not res_ok.isError
            assert out.read_bytes() == FAKE_JPEG
        finally:
            await server.close()

    asyncio.run(run())


def test_screenshot_existing_file_does_not_mask_missing_capture(tmp_path):
    class _NoopViewer(_FakeViewer):
        def CaptureToFile(self, fmt: int, path: str) -> None:
            self.captures.append((fmt, path))

    class _NoopApp(_FakeApp):
        def __init__(self) -> None:
            self.Caption = "CATIA V5"
            self.ActiveWindow = _FakeWindow()
            self.ActiveWindow.ActiveViewer = _NoopViewer()

    async def run():
        server = CATIAMCPServer()
        server.connection.app = _NoopApp()
        out = tmp_path / "existing.jpg"
        out.write_bytes(b"stale-image")
        try:
            res = await server.call_tool(
                "catia_screenshot", {"file_path": str(out), "inline_image": True}
            )
            assert res.isError
            assert "non-empty screenshot" in res.content[0].text
            assert out.read_bytes() == b"stale-image"
        finally:
            await server.close()

    asyncio.run(run())
