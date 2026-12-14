"""MCP transport with one shared CATIA connection and one serial STA worker."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from jsonschema import ValidationError, validate
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import CallToolResult, TextContent, Tool

from catia_mcp.connection import CATIAConnection, normalize_platform
from catia_mcp.errors import CATIAToolError
from catia_mcp.results import operation_result
from catia_mcp.tools.assembly import AssemblyTools
from catia_mcp.tools.diagnostics import DiagnosticsTools
from catia_mcp.tools.document import DocumentTools
from catia_mcp.tools.drawing import DraftingTools
from catia_mcp.tools.export import ExportTools
from catia_mcp.tools.gsd import GSDTools
from catia_mcp.tools.knowledge import KnowledgeTools
from catia_mcp.tools.kinematics import KinematicsTools
from catia_mcp.tools.measurement import MeasurementTools
from catia_mcp.tools.part_design import PartDesignTools
from catia_mcp.tools.sketcher import SketcherTools

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    handlers=[
        logging.FileHandler(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "catia_mcp.log"),
            encoding="utf-8",
        ),
        logging.StreamHandler(sys.stderr),
    ],
)
logger = logging.getLogger("catia_mcp")


def structured_result(data: dict[str, Any]) -> CallToolResult:
    return CallToolResult(
        content=[
            TextContent(
                type="text", text=json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2)
            )
        ],
        structuredContent=data,
        isError=data.get("ok") is not True,
    )


def failure(
    code: str, message: str, stage: str, modified: bool | None, tool: str
) -> CallToolResult:
    return structured_result(
        operation_result(
            tool=tool,
            ok=False,
            code=code,
            message=message,
            data={"failure_stage": stage},
            modified=modified,
        )
    )


# Tools exposed in read-only mode: they inspect and measure, and never create,
# modify, save or export anything. catia_open_document is included because
# reading a model requires opening it; closing and saving are not.
READ_ONLY_TOOLS = frozenset(
    {
        "catia_connect",
        "catia_disconnect",
        "catia_diagnose",
        "catia_open_document",
        "catia_list_documents",
        "catia_get_active_document_info",
        "catia_get_parameters",
        "catia_get_inertia",
        "catia_get_bounding_box",
        "catia_measure_distance",
        "catia_list_features",
        "catia_list_bodies",
        "catia_list_faces",
        "catia_list_edges",
        "catia_list_relations",
        "catia_list_components",
        "catia_list_constraints",
        "catia_gsd_list_elements",
        "catia_sketch_get_geometry",
        "catia_drawing_list_view_geometry",
        "catia_kin_get_mechanism_info",
    }
)


# Tools of otherwise V5-only modules that work on 3DEXPERIENCE: they only use
# the active Part, which the connection routes through the active editor.
READY_ON_3DX = frozenset(
    {
        "catia_get_parameters",
        "catia_set_parameter",
        "catia_update_part",
    }
)


class CATIAMCPServer:
    def __init__(self, read_only: bool = False, platform: str | None = None) -> None:
        self.read_only = read_only
        self.server = Server("catia-v5-mcp")
        self.connection = CATIAConnection(platform=platform)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="catia-sta")
        self.document_tools = DocumentTools(self.connection)
        self.sketcher_tools = SketcherTools(self.connection)
        self.part_design_tools = PartDesignTools(self.connection)
        self.gsd_tools = GSDTools(self.connection)
        self.diagnostics_tools = DiagnosticsTools(self.connection)
        self.drafting_tools = DraftingTools(self.connection)
        self.knowledge_tools = KnowledgeTools(self.connection)
        self.kinematics_tools = KinematicsTools(self.connection)
        self.assembly_tools = AssemblyTools(self.connection)
        self.measurement_tools = MeasurementTools(self.connection)
        self.export_tools = ExportTools(self.connection)
        self._tool_modules = [
            self.document_tools,
            self.sketcher_tools,
            self.part_design_tools,
            self.gsd_tools,
            self.diagnostics_tools,
            self.drafting_tools,
            self.knowledge_tools,
            self.kinematics_tools,
            self.assembly_tools,
            self.measurement_tools,
            self.export_tools,
        ]
        # Tool families that use the V5 document, SPAWorkbench or product
        # APIs: refused up front on 3DEXPERIENCE until each is ported and
        # validated there. Tools of those modules listed in
        # READY_ON_3DX only reach CATIA through conn.get_active_part().
        self._v5_only_modules = (
            self.document_tools,
            self.drafting_tools,
            self.export_tools,
            self.measurement_tools,
            self.assembly_tools,
            self.kinematics_tools,
        )
        self._tool_router: dict[str, Any] = {}
        self._schemas: dict[str, dict] = {}
        for module in self._tool_modules:
            for definition in module.get_tool_definitions():
                name = definition["name"]
                if name in self._tool_router:
                    raise ValueError(f"Duplicate tool: {name}")
                if read_only and name not in READ_ONLY_TOOLS:
                    continue
                self._tool_router[name] = module
                self._schemas[name] = definition["inputSchema"]
        self._setup_handlers()

    def _setup_handlers(self) -> None:
        @self.server.list_tools()
        async def handle_list_tools() -> list[Tool]:
            return [
                Tool(**definition)
                for module in self._tool_modules
                for definition in module.get_tool_definitions()
                if definition["name"] in self._tool_router
            ]

        @self.server.call_tool(validate_input=False)
        async def handle_call_tool(name: str, arguments: dict[str, Any] | None) -> CallToolResult:
            return await self.call_tool(name, arguments or {})

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        future = asyncio.get_running_loop().run_in_executor(
            self._executor, self._execute_tool, name, arguments
        )
        try:
            return await asyncio.shield(future)
        except asyncio.CancelledError:
            future.add_done_callback(
                lambda completed: completed.exception() if not completed.cancelled() else None
            )
            raise

    def _execute_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        module = self._tool_router.get(name)
        if module is None:
            if self.read_only:
                return failure(
                    "READ_ONLY_MODE",
                    f"Tool '{name}' is not available: the server runs in read-only mode "
                    "and only exposes inspection and measurement tools.",
                    "validate",
                    False,
                    name,
                )
            return failure("UNKNOWN_TOOL", f"Unknown tool: {name}", "validate", False, name)
        try:
            validate(arguments, self._schemas[name])
        except ValidationError as error:
            return failure("INVALID_ARGUMENT", error.message, "validate", False, name)
        logger.info("Tool call: %s(%s)", name, arguments)
        stage = "connect"
        try:
            if name not in {"catia_connect", "catia_disconnect"}:
                self.connection.ensure_connected()
            stage = "connect" if name == "catia_connect" else "execute"
            if (
                name not in {"catia_connect", "catia_disconnect"}
                and module in self._v5_only_modules
                and name not in READY_ON_3DX
                and self.connection.is_3dx
            ):
                return failure(
                    "UNSUPPORTED_CAPABILITY",
                    f"{name} is not supported on CATIA 3DEXPERIENCE yet by this server. "
                    "Sketcher, Part Design, GSD and Knowledgeware tools work on the "
                    "3D Part or 3D Shape open in the active editor; see "
                    "docs/3dexperience.md. Nothing was changed.",
                    "validate",
                    False,
                    name,
                )
            result = module.execute(name, arguments)
            if isinstance(result, dict):
                logger.info("Tool result: %s %s", name, result.get("code"))
                return structured_result(result)
            logger.info("Tool result: %s", result[:200])
            return CallToolResult(content=[TextContent(type="text", text=result)])
        except CATIAToolError as error:
            logger.warning("Tool failed: %s: %s %s", name, error.code, error)
            return failure(error.code, str(error), stage, error.modified, name)
        except Exception as error:
            logger.exception("Tool failed: %s: %s", name, error)  # noqa: TRY401 -- log preview includes the error message
            code = "UNSUPPORTED_CAPABILITY" if isinstance(error, AttributeError) else "COM_ERROR"
            message = str(error)
            if code == "UNSUPPORTED_CAPABILITY":
                message = (
                    f"UNSUPPORTED_CAPABILITY in {name}: the required CATIA automation API "
                    f"did not resolve ({error}). The API may be absent from this CATIA release, "
                    "or a stale pywin32 gen_py cache may be blocking resolution. Clearing caches "
                    "cannot add an absent API. For a stale cache, close CATIA and the server, "
                    "delete the %TEMP%\\gen_py folder, restart and retry once. A missing "
                    "workbench licence can also lock methods. Run catia_diagnose for details."
                )
            return failure(code, message, stage, False if stage == "connect" else None, name)

    async def close(self) -> None:
        try:
            await asyncio.get_running_loop().run_in_executor(
                self._executor, self.connection.disconnect
            )
        finally:
            self._executor.shutdown(wait=True)

    async def run(self) -> None:
        logger.info(
            "Starting CATIA V5 MCP Server: %d tools%s",
            len(self._tool_router),
            " (READ-ONLY mode)" if self.read_only else "",
        )
        try:
            async with stdio_server() as (read_stream, write_stream):
                await self.server.run(
                    read_stream, write_stream, self.server.create_initialization_options()
                )
        finally:
            await self.close()


    async def run_http(self, host: str, port: int, token: str | None) -> None:
        from catia_mcp.http_transport import serve

        logger.info("Starting CATIA V5 MCP Server (HTTP): %d tools", len(self._tool_router))
        try:
            await serve(self.server, host, port, token)
        finally:
            await self.close()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    from catia_mcp.http_transport import DEFAULT_HOST, DEFAULT_PORT

    parser = argparse.ArgumentParser(
        prog="catia-mcp",
        description="CATIA V5 MCP server. Uses stdio by default; --http serves remote agents.",
    )
    parser.add_argument(
        "--http",
        action="store_true",
        help="Serve over Streamable HTTP at /mcp instead of stdio (remote agents, Mac clients)",
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help="Bind address (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Port (default 8765)")
    parser.add_argument(
        "--token",
        default=os.environ.get("CATIA_MCP_TOKEN"),
        help="Bearer token required from clients (default: CATIA_MCP_TOKEN env var). "
        "Mandatory when --host is not a loopback address.",
    )
    parser.add_argument(
        "--new-token", action="store_true", help="Print a fresh random token and exit"
    )
    parser.add_argument(
        "--read-only",
        action="store_true",
        default=os.environ.get("CATIA_MCP_READ_ONLY", "").strip().lower() in {"1", "true", "yes", "on"},
        help="Expose only inspection and measurement tools; nothing can be created, "
        "modified, saved or exported (also: CATIA_MCP_READ_ONLY=1)",
    )
    parser.add_argument(
        "--platform",
        default=os.environ.get("CATIA_MCP_PLATFORM"),
        help="CATIA platform: auto (default) detects CATIA V5 or 3DEXPERIENCE on "
        "connect; v5 or 3dx forces it (also: CATIA_MCP_PLATFORM)",
    )
    args = parser.parse_args(argv)
    try:
        normalize_platform(args.platform)
    except ValueError as error:
        parser.error(str(error))
    return args


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if args.new_token:
        from catia_mcp.http_transport import new_token

        print(new_token())
        return
    if args.http:
        from catia_mcp.http_transport import check_bind

        check_bind(args.host, args.token)
        asyncio.run(
            CATIAMCPServer(args.read_only, platform=args.platform).run_http(
                args.host, args.port, args.token
            )
        )
        return
    asyncio.run(CATIAMCPServer(args.read_only, platform=args.platform).run())


if __name__ == "__main__":
    main()
