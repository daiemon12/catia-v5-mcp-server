"""Document management tools for CATIA V5.

Create, open, save, close, and list documents (Part, Product, Drawing).
"""

from __future__ import annotations

import json
import os
from typing import Any

from catia_mcp.connection import CATIAConnection
from catia_mcp.results import operation_result


class DocumentTools:
    """Tools for managing CATIA V5 documents."""

    def __init__(self, connection: CATIAConnection) -> None:
        self.conn = connection

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "catia_connect",
                "description": (
                    "Connect to CATIA V5. Attaches to a running instance or launches a new one. "
                    "Must be called before any other CATIA tool."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            },
            {
                "name": "catia_disconnect",
                "description": "Disconnect from CATIA V5 (does not close CATIA).",
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            },
            {
                "name": "catia_new_part",
                "description": (
                    "Create a new empty Part document in CATIA V5. "
                    "A Part is used for single-body 3D modeling (sketches + features)."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Optional name for the part",
                        },
                    },
                },
            },
            {
                "name": "catia_new_product",
                "description": (
                    "Create a new empty Product (assembly) document in CATIA V5. "
                    "A Product is used to assemble multiple Parts together."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Optional name for the product/assembly",
                        },
                    },
                },
            },
            {
                "name": "catia_open_document",
                "description": "Open an existing CATIA document from a file path (.CATPart, .CATProduct, .CATDrawing).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": (
                                "Full path to the CATIA document to open. A relative "
                                "path is resolved against the server's working "
                                "directory, not CATIA's."
                            ),
                        },
                    },
                    "required": ["file_path"],
                },
            },
            {
                "name": "catia_save_document",
                "description": (
                    "Save the active CATIA document. Optionally save to a new path (Save As). "
                    "Existing target files require overwrite=true."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": "Optional new file path for Save As",
                        },
                        "overwrite": {
                            "type": "boolean",
                            "description": "Allow replacing an existing Save As target (default: false).",
                            "default": False,
                        },
                    },
                },
            },
            {
                "name": "catia_close_document",
                "description": (
                    "Close the active CATIA document. Unsaved changes are refused unless "
                    "save=true or discard=true is explicit."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "save": {
                            "type": "boolean",
                            "description": "Whether to save before closing (default: false)",
                            "default": False,
                        },
                        "discard": {
                            "type": "boolean",
                            "description": "Explicitly discard unsaved changes when save=false (default: false).",
                            "default": False,
                        },
                    },
                },
            },
            {
                "name": "catia_list_documents",
                "description": "List all open documents in CATIA V5 with their types and paths.",
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            },
            {
                "name": "catia_get_active_document_info",
                "description": (
                    "Get detailed info about the active CATIA document: "
                    "name, type, path, part bodies, features, etc."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            },
        ]

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> str | dict[str, Any]:
        match tool_name:
            case "catia_connect":
                return self.conn.connect()
            case "catia_disconnect":
                return self.conn.disconnect()
            case "catia_new_part":
                return self._new_part(arguments.get("name"))
            case "catia_new_product":
                return self._new_product(arguments.get("name"))
            case "catia_open_document":
                return self._open_document(arguments["file_path"])
            case "catia_save_document":
                return self._save_document(
                    arguments.get("file_path"),
                    overwrite=bool(arguments.get("overwrite", False)),
                )
            case "catia_close_document":
                return self._close_document(
                    save=bool(arguments.get("save", False)),
                    discard=bool(arguments.get("discard", False)),
                )
            case "catia_list_documents":
                return self._list_documents()
            case "catia_get_active_document_info":
                return self._get_active_document_info()
            case _:
                raise ValueError(f"Unknown document tool: {tool_name}")

    def _new_part(self, name: str | None = None) -> str:
        self.conn.ensure_connected()
        docs = self.conn.documents
        doc = docs.Add("Part")
        rename_note = ""
        open_names = [docs.Item(i).Name for i in range(1, docs.Count + 1)]
        if name and f"{name}.CATPart" in open_names:
            rename_note = f" (name '{name}' is already used by an open Part; kept default name)"
        elif name:
            try:
                doc.Product.PartNumber = name
            except Exception as e:
                rename_note = f" (rename to '{name}' not supported by this CATIA version: {e})"
        part_name = doc.Part.Name
        self.conn.refresh_display()
        return f"Created new Part document: '{part_name}'{rename_note}"

    def _new_product(self, name: str | None = None) -> str:
        self.conn.ensure_connected()
        docs = self.conn.documents
        doc = docs.Add("Product")
        rename_note = ""
        if name:
            try:
                doc.Product.Name = name
            except Exception as e:
                rename_note = f" (rename to '{name}' not supported by this CATIA version: {e})"
            else:
                if doc.Product.Name != name:
                    rename_note = (
                        f" (requested name '{name}' was not applied by CATIA; "
                        f"kept '{doc.Product.Name}')"
                    )
        product_name = doc.Product.Name
        self.conn.refresh_display()
        return f"Created new Product (assembly) document: '{product_name}'{rename_note}"

    def _open_document(self, file_path: str) -> str | dict[str, Any]:
        # A relative path is resolved here, against the server's working
        # directory, so that the file checked is the file CATIA opens.
        file_path = os.path.abspath(file_path)
        if not os.path.isfile(file_path):
            # Checked here: Documents.Open on a missing file stalled the STA
            # worker past the 120 s client timeout on V5R20.
            return operation_result(
                tool="catia_open_document",
                ok=False,
                code="INVALID_ARGUMENT",
                message=f"No such file: '{file_path}'",
                data={"failure_stage": "validate"},
                modified=False,
            )
        self.conn.ensure_connected()
        docs = self.conn.documents
        doc = docs.Open(file_path)
        return f"Opened document: '{doc.Name}' from {file_path}"

    def _save_document(self, file_path: str | None = None, *, overwrite: bool = False) -> str:
        doc = self.conn.active_document
        if file_path:
            target = os.path.abspath(file_path)
            if os.path.exists(target) and not overwrite:
                raise FileExistsError(
                    f"Refusing to replace existing file '{target}'. "
                    "Pass overwrite=true to confirm replacement."
                )
            parent = os.path.dirname(target)
            if parent:
                os.makedirs(parent, exist_ok=True)
            doc.SaveAs(target)
            return f"Document saved as: {target}"
        else:
            doc.Save()
            return f"Document '{doc.Name}' saved"

    def _close_document(self, *, save: bool = False, discard: bool = False) -> str:
        doc = self.conn.active_document
        name = doc.Name
        if save:
            doc.Save()
        elif not discard:
            saved = getattr(doc, "Saved", None)
            if saved is not True:
                if saved is False:
                    raise RuntimeError(
                        f"Refusing to close '{name}' because it has unsaved changes. "
                        "Pass save=true or discard=true explicitly."
                    )
                raise RuntimeError(
                    f"Refusing to close '{name}' because CATIA did not expose its saved state. "
                    "Pass save=true or discard=true explicitly."
                )
        doc.Close()
        suffix = " (saved)" if save else (" (discarded unsaved changes)" if discard else "")
        return f"Document '{name}' closed{suffix}"

    def _list_documents(self) -> str:
        self.conn.ensure_connected()
        docs = self.conn.documents
        result = []
        for i in range(1, docs.Count + 1):
            doc = docs.Item(i)
            doc_info = {
                "name": doc.Name,
                "path": doc.FullName if hasattr(doc, "FullName") else "unsaved",
            }
            # Detect document type
            try:
                _ = doc.Part
                doc_info["type"] = "CATPart"
            except Exception:
                try:
                    _ = doc.Product
                    doc_info["type"] = "CATProduct"
                except Exception:
                    doc_info["type"] = "Other"
            result.append(doc_info)

        if not result:
            return "No documents open in CATIA"
        return json.dumps(result, indent=2, ensure_ascii=False)

    def _get_active_document_info(self) -> str:
        doc = self.conn.active_document
        info: dict[str, Any] = {
            "name": doc.Name,
            "path": doc.FullName if hasattr(doc, "FullName") else "unsaved",
        }

        # Try Part document
        try:
            part = doc.Part
            info["type"] = "CATPart"
            info["part_name"] = part.Name

            # List bodies
            bodies = part.Bodies
            body_list = []
            for i in range(1, bodies.Count + 1):
                body = bodies.Item(i)
                shapes = []
                for j in range(1, body.Shapes.Count + 1):
                    shapes.append(body.Shapes.Item(j).Name)
                body_list.append({
                    "name": body.Name,
                    "features": shapes,
                })
            info["bodies"] = body_list

            # List geometrical sets (hybrid bodies)
            try:
                hbs = part.HybridBodies
                geo_sets = []
                for i in range(1, hbs.Count + 1):
                    geo_sets.append(hbs.Item(i).Name)
                info["geometrical_sets"] = geo_sets
            except Exception:
                pass

            # Parameters count
            try:
                info["parameters_count"] = part.Parameters.Count
            except Exception:
                pass

            return json.dumps(info, indent=2, ensure_ascii=False)
        except Exception:
            pass

        # Try Product document
        try:
            product = doc.Product
            info["type"] = "CATProduct"
            info["product_name"] = product.Name
            info["part_number"] = product.PartNumber

            # List sub-products
            prods = product.Products
            children = []
            for i in range(1, prods.Count + 1):
                child = prods.Item(i)
                children.append({
                    "name": child.Name,
                    "part_number": child.PartNumber,
                })
            info["components"] = children
            return json.dumps(info, indent=2, ensure_ascii=False)
        except Exception:
            pass

        info["type"] = "Unknown"
        return json.dumps(info, indent=2, ensure_ascii=False)
