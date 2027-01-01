"""Tests for MCP tool annotations and read-only exposure."""

from __future__ import annotations

import asyncio

from mcp.types import ListToolsRequest

from catia_mcp.server import CATIAMCPServer, DESTRUCTIVE_TOOLS, READ_ONLY_TOOLS


def test_list_tools_populates_mcp_tool_annotations():
    async def run():
        server = CATIAMCPServer()
        try:
            handler = server.server.request_handlers[ListToolsRequest]
            result = await handler(ListToolsRequest(method="tools/list"))
            tools = {tool.name: tool for tool in result.root.tools}

            assert "catia_drawing_list_dimensions" not in READ_ONLY_TOOLS
            for name in READ_ONLY_TOOLS:
                ann = tools[name].annotations
                assert ann is not None
                assert ann.readOnlyHint is True
                assert ann.destructiveHint is False
                assert ann.openWorldHint is False

            for name in DESTRUCTIVE_TOOLS:
                if name not in tools:
                    continue
                ann = tools[name].annotations
                assert ann is not None
                assert ann.readOnlyHint is False
                assert ann.destructiveHint is True
                assert ann.openWorldHint is False

            for name in (
                "catia_save_document",
                "catia_export",
                "catia_screenshot",
                "catia_set_parameter",
                "catia_set_formula",
            ):
                assert tools[name].annotations.destructiveHint is True
        finally:
            await server.close()

    asyncio.run(run())
