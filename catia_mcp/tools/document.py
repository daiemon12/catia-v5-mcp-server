"""Document management tools for CATIA V5.

Create, open, save, close, and list documents (Part, Product, Drawing).
"""

from __future__ import annotations

import json
from typing import Any

from catia_mcp.connection import CATIAConnection


class DocumentTools:
    """Tools for managing CATIA V5 documents."""

    _MAX_CHECKPOINTS = 20

    def __init__(self, connection: CATIAConnection) -> None:
        self.conn = connection
        self._checkpoints: dict[str, dict[str, Any]] = {}
        self._checkpoint_seq: int = 0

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
                            "description": "Full path to the CATIA document to open",
                        },
                    },
                    "required": ["file_path"],
                },
            },
            {
                "name": "catia_save_document",
                "description": "Save the active CATIA document. Optionally save to a new path (Save As).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": "Optional new file path for Save As",
                        },
                    },
                },
            },
            {
                "name": "catia_close_document",
                "description": "Close the active CATIA document.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "save": {
                            "type": "boolean",
                            "description": "Whether to save before closing (default: false)",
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
            {
                "name": "catia_checkpoint_save",
                "description": (
                    "Save a rollback checkpoint for the active CATIA document before risky "
                    "modeling or parametric exploration. By default captures an in-memory "
                    "snapshot of Part body features and parameter values; pass backup_path "
                    "to save a full disk-backed copy via SaveAs."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "checkpoint_id": {
                            "type": "string",
                            "description": "Optional custom identifier for this checkpoint (auto-generated if omitted).",
                        },
                        "backup_path": {
                            "type": "string",
                            "description": "Optional file path for a full SaveAs backup copy (enables full file-level restore).",
                        },
                    },
                },
            },
            {
                "name": "catia_checkpoint_restore",
                "description": (
                    "Restore a previously saved checkpoint. For in-memory snapshots, removes "
                    "features added after the checkpoint (in reverse order), restores modified "
                    "parameter values, and updates the part. For file-backed checkpoints, closes "
                    "the active document and reopens the backup file."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "checkpoint_id": {
                            "type": "string",
                            "description": "Checkpoint ID to restore. Defaults to the most recently saved checkpoint.",
                        },
                    },
                },
            },
        ]

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> str:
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
                return self._save_document(arguments.get("file_path"))
            case "catia_close_document":
                return self._close_document(arguments.get("save", False))
            case "catia_list_documents":
                return self._list_documents()
            case "catia_get_active_document_info":
                return self._get_active_document_info()
            case "catia_checkpoint_save":
                return self._checkpoint_save(
                    checkpoint_id=arguments.get("checkpoint_id"),
                    backup_path=arguments.get("backup_path"),
                )
            case "catia_checkpoint_restore":
                return self._checkpoint_restore(
                    checkpoint_id=arguments.get("checkpoint_id"),
                )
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

    def _open_document(self, file_path: str) -> str:
        self.conn.ensure_connected()
        docs = self.conn.documents
        doc = docs.Open(file_path)
        return f"Opened document: '{doc.Name}' from {file_path}"

    def _save_document(self, file_path: str | None = None) -> str:
        doc = self.conn.active_document
        if file_path:
            doc.SaveAs(file_path)
            return f"Document saved as: {file_path}"
        else:
            doc.Save()
            return f"Document '{doc.Name}' saved"

    def _close_document(self, save: bool = False) -> str:
        doc = self.conn.active_document
        name = doc.Name
        if save:
            doc.Save()
        doc.Close()
        return f"Document '{name}' closed" + (" (saved)" if save else "")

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
    def _checkpoint_save(
        self,
        checkpoint_id: str | None = None,
        backup_path: str | None = None,
    ) -> str:
        self.conn.ensure_connected()
        doc = self.conn.active_document
        doc_name = str(doc.Name)

        if not checkpoint_id:
            self._checkpoint_seq += 1
            checkpoint_id = f"ckpt-{self._checkpoint_seq}"

        entry: dict[str, Any] = {
            "checkpoint_id": checkpoint_id,
            "document": doc_name,
            "mode": "file_backup" if backup_path else "tree_snapshot",
        }

        if backup_path:
            doc.SaveAs(backup_path)
            entry["backup_path"] = backup_path
        else:
            part = self.conn.get_active_part()
            bodies_snapshot: dict[str, list[str]] = {}
            bodies = part.Bodies
            total_features = 0
            for i in range(1, bodies.Count + 1):
                body = bodies.Item(i)
                shapes = body.Shapes
                names = [str(shapes.Item(j).Name) for j in range(1, shapes.Count + 1)]
                bodies_snapshot[str(body.Name)] = names
                total_features += len(names)

            params_snapshot: dict[str, Any] = {}
            try:
                params = part.Parameters
                for i in range(1, params.Count + 1):
                    param = params.Item(i)
                    try:
                        val = param.Value
                        if isinstance(val, (int, float, str, bool)):
                            params_snapshot[str(param.Name)] = val
                    except Exception:
                        pass
            except Exception:
                pass

            entry["bodies"] = bodies_snapshot
            entry["parameters"] = params_snapshot
            entry["features_count"] = total_features
            entry["parameters_count"] = len(params_snapshot)

        # Keep checkpoint store bounded (FIFO eviction).
        if checkpoint_id in self._checkpoints:
            del self._checkpoints[checkpoint_id]
        elif len(self._checkpoints) >= self._MAX_CHECKPOINTS:
            oldest_key = next(iter(self._checkpoints))
            del self._checkpoints[oldest_key]
        self._checkpoints[checkpoint_id] = entry

        summary = {
            "checkpoint_id": checkpoint_id,
            "document": doc_name,
            "mode": entry["mode"],
        }
        if backup_path:
            summary["backup_path"] = backup_path
        else:
            summary["bodies_captured"] = len(entry["bodies"])
            summary["features_count"] = entry["features_count"]
            summary["parameters_count"] = entry["parameters_count"]
        return json.dumps(summary, indent=2, ensure_ascii=False)

    def _checkpoint_restore(self, checkpoint_id: str | None = None) -> str:
        if not self._checkpoints:
            raise RuntimeError("No checkpoints have been saved in this session.")
        if checkpoint_id is None:
            checkpoint_id = next(reversed(self._checkpoints))
        if checkpoint_id not in self._checkpoints:
            available = ", ".join(self._checkpoints.keys())
            raise RuntimeError(
                f"Checkpoint '{checkpoint_id}' not found. Available: {available}."
            )

        entry = self._checkpoints[checkpoint_id]
        self.conn.ensure_connected()

        if entry["mode"] == "file_backup":
            backup_path = entry["backup_path"]
            try:
                self.conn.active_document.Close()
            except Exception:
                pass
            reopened = self.conn.documents.Open(backup_path)
            self.conn.refresh_display()
            return json.dumps(
                {
                    "checkpoint_id": checkpoint_id,
                    "mode": "file_backup",
                    "document": str(reopened.Name),
                    "restored_from": backup_path,
                },
                indent=2,
                ensure_ascii=False,
            )

        doc = self.conn.active_document
        if str(doc.Name) != entry["document"]:
            raise RuntimeError(
                f"Active document '{doc.Name}' does not match checkpoint '{checkpoint_id}' "
                f"(saved for '{entry['document']}'). Switch to '{entry['document']}' first."
            )

        part = self.conn.get_active_part()
        saved_bodies: dict[str, list[str]] = entry["bodies"]
        saved_params: dict[str, Any] = entry["parameters"]

        # Delete features added after the checkpoint in reverse order so child features go first.
        deleted_features: list[str] = []
        warnings: list[str] = []
        sel = self.conn.hso
        bodies = part.Bodies
        for i in range(1, bodies.Count + 1):
            body = bodies.Item(i)
            body_name = str(body.Name)
            known_names = set(saved_bodies.get(body_name, []))
            shapes = body.Shapes
            to_delete: list[tuple[str, Any]] = []
            for j in range(shapes.Count, 0, -1):
                shape = shapes.Item(j)
                sname = str(shape.Name)
                if sname not in known_names:
                    to_delete.append((sname, shape))
            for sname, shape in to_delete:
                try:
                    sel.Clear()
                    sel.Add(shape)
                    sel.Delete()
                    deleted_features.append(sname)
                except Exception as exc:
                    warnings.append(f"Could not delete feature '{sname}': {exc}")
                finally:
                    try:
                        sel.Clear()
                    except Exception:
                        pass

        # Restore parameters whose values changed since the checkpoint.
        restored_params: list[str] = []
        try:
            params = part.Parameters
            for pname, saved_val in saved_params.items():
                try:
                    param = params.Item(pname)
                    if param.Value != saved_val:
                        param.Value = saved_val
                        restored_params.append(pname)
                except Exception as exc:
                    warnings.append(f"Could not restore parameter '{pname}': {exc}")
        except Exception as exc:
            warnings.append(f"Parameter restore skipped: {exc}")

        part.Update()
        self.conn.refresh_display()

        payload: dict[str, Any] = {
            "checkpoint_id": checkpoint_id,
            "mode": "tree_snapshot",
            "document": str(doc.Name),
            "deleted_features": deleted_features,
            "restored_parameters": restored_params,
        }
        if warnings:
            payload["warnings"] = warnings
        return json.dumps(payload, indent=2, ensure_ascii=False)
