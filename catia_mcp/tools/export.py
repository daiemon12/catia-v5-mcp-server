"""Export tools for CATIA V5.

Export to STEP, IGES, STL, 3DXML, and other formats.
Also includes screenshot capture.
"""

from __future__ import annotations

import base64
import os
import tempfile
from typing import Any

from mcp.types import CallToolResult, ImageContent, TextContent

from catia_mcp.connection import CATIAConnection

# CATIA export format identifiers
FORMAT_MAP = {
    "step": "stp",
    "stp": "stp",
    "iges": "igs",
    "igs": "igs",
    "stl": "stl",
    "3dxml": "3dxml",
    "wrl": "wrl",
    "vrml": "wrl",
    "pdf": "pdf",
    "cgr": "cgr",
}


class ExportTools:
    """Tools for exporting CATIA V5 data to external formats."""

    def __init__(self, connection: CATIAConnection) -> None:
        self.conn = connection

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "catia_export",
                "description": (
                    "Export the active document to a file. "
                    "Supported formats: STEP (.stp), IGES (.igs), STL (.stl), "
                    "3DXML (.3dxml), VRML (.wrl), PDF (2D drawings)."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": (
                                "Output file path. The format is determined by the extension. "
                                "Example: 'C:/export/my_part.stp'"
                            ),
                        },
                        "format": {
                            "type": "string",
                            "description": (
                                "Export format (optional if file extension is provided). "
                                "One of: step, iges, stl, 3dxml, vrml"
                            ),
                            "enum": ["step", "iges", "stl", "3dxml", "vrml"],
                        },
                        "overwrite": {
                            "type": "boolean",
                            "description": "Allow replacing an existing export target (default: false).",
                            "default": False,
                        },
                    },
                    "required": ["file_path"],
                },
            },
            {
                "name": "catia_screenshot",
                "description": (
                    "Capture a screenshot of the current 3D view. Supports JPG, BMP, TIFF "
                    "(CATIA V5 cannot capture PNG; a .png path is saved as .jpg instead). "
                    "Set inline_image=true to return the captured image directly as MCP "
                    "ImageContent for multimodal visual inspection. Inline output only "
                    "accepts JPEG paths (file_path is optional when inline_image=true)."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": (
                                "Output image path (e.g., 'C:/screenshots/part.jpg'). "
                                "Required unless inline_image=true."
                            ),
                        },
                        "inline_image": {
                            "type": "boolean",
                            "description": (
                                "If true, also return the image as base64 MCP ImageContent "
                                "so multimodal models can inspect the 3D view directly "
                                "(default: false)."
                            ),
                            "default": False,
                        },
                        "width": {
                            "type": "integer",
                            "description": "Requested image width in pixels (informational; CATIA captures at active viewport size)",
                            "default": 1920,
                        },
                        "height": {
                            "type": "integer",
                            "description": "Requested image height in pixels (informational; CATIA captures at active viewport size)",
                            "default": 1080,
                        },
                        "overwrite": {
                            "type": "boolean",
                            "description": "Allow replacing an existing screenshot path (default: true).",
                            "default": True,
                        },
                    },
                },
            },
            {
                "name": "catia_set_view",
                "description": (
                    "Set the 3D view orientation. "
                    "Standard views: front, back, top, bottom, left, right, isometric."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "view": {
                            "type": "string",
                            "description": "View orientation",
                            "enum": [
                                "front", "back", "top", "bottom",
                                "left", "right", "isometric",
                            ],
                        },
                    },
                    "required": ["view"],
                },
            },
            {
                "name": "catia_fit_all",
                "description": "Fit all geometry in the current 3D view (zoom to fit).",
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            },
        ]

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> str | CallToolResult:
        match tool_name:
            case "catia_export":
                return self._export(
                    arguments["file_path"],
                    arguments.get("format"),
                    overwrite=bool(arguments.get("overwrite", False)),
                )
            case "catia_screenshot":
                return self._screenshot(
                    arguments.get("file_path"),
                    arguments.get("width", 1920),
                    arguments.get("height", 1080),
                    inline_image=bool(arguments.get("inline_image", False)),
                    overwrite=bool(arguments.get("overwrite", True)),
                )
            case "catia_set_view":
                return self._set_view(arguments["view"])
            case "catia_fit_all":
                return self._fit_all()
            case _:
                raise ValueError(f"Unknown export tool: {tool_name}")

    def _export(
        self,
        file_path: str,
        fmt: str | None = None,
        *,
        overwrite: bool = False,
    ) -> str:
        self.conn.ensure_connected()
        doc = self.conn.active_document

        # Determine format from extension if not specified
        if fmt is None:
            ext = os.path.splitext(file_path)[1].lstrip(".").lower()
            fmt = ext

        fmt_key = fmt.lower()
        if fmt_key not in FORMAT_MAP:
            supported = ", ".join(sorted(set(FORMAT_MAP.keys())))
            raise ValueError(
                f"Unsupported export format: '{fmt}'. Supported: {supported}"
            )

        target = os.path.abspath(file_path)
        if os.path.exists(target) and not overwrite:
            raise FileExistsError(
                f"Refusing to replace existing export '{target}'. "
                "Pass overwrite=true to confirm replacement."
            )

        # Ensure output directory exists
        output_dir = os.path.dirname(target)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir, exist_ok=True)

        # CATIA V5 export via SaveAs with format specification
        doc.ExportData(target, FORMAT_MAP[fmt_key])

        size_info = ""
        if os.path.exists(target):
            size_bytes = os.path.getsize(target)
            if size_bytes > 1024 * 1024:
                size_info = f" ({size_bytes / (1024*1024):.1f} MB)"
            elif size_bytes > 1024:
                size_info = f" ({size_bytes / 1024:.1f} KB)"
            else:
                size_info = f" ({size_bytes} bytes)"

        return f"Exported to {target}{size_info} (format: {fmt_key.upper()})"

    def _screenshot(
        self,
        file_path: str | None = None,
        width: int = 1920,
        height: int = 1080,
        *,
        inline_image: bool = False,
        overwrite: bool = True,
    ) -> str | CallToolResult:
        self.conn.ensure_connected()
        if not file_path and not inline_image:
            raise ValueError("file_path is required when inline_image is false.")

        # CatCaptureFormat: 2 = TIFF, 4 = BMP, 5 = JPEG (no PNG in CATIA V5)
        capture_formats = {
            ".jpg": (5, "image/jpeg"),
            ".jpeg": (5, "image/jpeg"),
            ".bmp": (4, "image/bmp"),
            ".tif": (2, "image/tiff"),
            ".tiff": (2, "image/tiff"),
        }

        target_path: str | None = None
        temp_parent: str | None = None
        capture_ext = ".jpg"
        if file_path:
            output_dir = os.path.dirname(file_path)
            if output_dir and not os.path.exists(output_dir):
                os.makedirs(output_dir, exist_ok=True)
            ext = os.path.splitext(file_path)[1].lower()
            if inline_image and ext not in {".jpg", ".jpeg"}:
                raise ValueError(
                    "inline_image=true only supports JPEG output (.jpg or .jpeg). "
                    "BMP and TIFF are not accepted for inline MCP image content."
                )
            fmt_info = capture_formats.get(ext)
            if fmt_info is None:
                target_path = os.path.splitext(file_path)[0] + ".jpg"
                fmt_info = (5, "image/jpeg")
                capture_ext = ".jpg"
            else:
                target_path = file_path
                capture_ext = ext
            if os.path.exists(target_path) and not overwrite:
                raise FileExistsError(
                    f"Refusing to replace existing screenshot '{target_path}'. "
                    "Pass overwrite=true to confirm replacement."
                )
            capture_format, mime_type = fmt_info
            temp_parent = os.path.dirname(os.path.abspath(target_path))
        else:
            capture_format, mime_type = 5, "image/jpeg"

        temp_dir = tempfile.TemporaryDirectory(prefix="catia_mcp_shot_", dir=temp_parent)
        capture_path = os.path.join(temp_dir.name, f"capture{capture_ext}")
        try:
            viewer = self.conn.active_window.ActiveViewer
            viewer.CaptureToFile(capture_format, capture_path)

            if not os.path.isfile(capture_path) or os.path.getsize(capture_path) == 0:
                reported = target_path or capture_path
                raise RuntimeError(
                    f"CATIA did not produce a non-empty screenshot at '{reported}'."
                )

            raw_bytes: bytes | None = None
            if inline_image:
                with open(capture_path, "rb") as fh:
                    raw_bytes = fh.read()

            if target_path is not None:
                os.replace(capture_path, target_path)

            if not inline_image:
                return f"Screenshot saved to {target_path} ({width}x{height})"

            assert raw_bytes is not None
            encoded = base64.b64encode(raw_bytes).decode("ascii")
            summary = (
                f"Captured 3D viewport ({len(raw_bytes)} bytes, {mime_type})"
                if target_path is None
                else f"Screenshot saved to {target_path} ({len(raw_bytes)} bytes, {mime_type})"
            )
            return CallToolResult(
                content=[
                    TextContent(type="text", text=summary),
                    ImageContent(type="image", data=encoded, mimeType=mime_type),
                ]
            )
        finally:
            temp_dir.cleanup()

    def _set_view(self, view: str) -> str:
        self.conn.ensure_connected()
        viewer = self.conn.active_window.ActiveViewer
        viewpoint = viewer.Viewpoint3D

        # Standard view direction vectors and up vectors
        views = {
            "front":     {"sight": (0, 0, -1), "up": (0, 1, 0)},
            "back":      {"sight": (0, 0, 1),  "up": (0, 1, 0)},
            "top":       {"sight": (0, -1, 0), "up": (0, 0, -1)},
            "bottom":    {"sight": (0, 1, 0),  "up": (0, 0, 1)},
            "left":      {"sight": (1, 0, 0),  "up": (0, 1, 0)},
            "right":     {"sight": (-1, 0, 0), "up": (0, 1, 0)},
            "isometric": {"sight": (-1, -1, -1), "up": (0, 1, 0)},
        }

        if view not in views:
            raise ValueError(f"Unknown view: '{view}'")

        v = views[view]
        sight = v["sight"]
        up = v["up"]

        # Set viewpoint sight and up directions
        viewpoint.PutSightDirection(list(sight))
        viewpoint.PutUpDirection(list(up))

        # Fit all in view
        viewer.Reframe()

        return f"View set to: {view}"

    def _fit_all(self) -> str:
        self.conn.ensure_connected()
        viewer = self.conn.active_window.ActiveViewer
        viewer.Reframe()
        return "View fitted to all geometry"
