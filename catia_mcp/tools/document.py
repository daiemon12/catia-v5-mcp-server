"""Document management tools for CATIA V5.

Create, open, save, close, and list documents (Part, Product, Drawing).
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from catia_mcp.connection import CATIAConnection


class DocumentTools:
    """Tools for managing CATIA V5 documents."""

    _MAX_CHECKPOINTS = 20

    def __init__(self, connection: CATIAConnection) -> None:
        self.conn = connection
        self._checkpoints: dict[str, dict[str, Any]] = {}
        self._checkpoint_seq: int = 0
        self._checkpoint_dir: Path | None = None
        self._owned_checkpoint_paths: set[Path] = set()

    def _ensure_checkpoint_dir(self) -> Path:
        if self._checkpoint_dir is None:
            self._checkpoint_dir = Path(tempfile.mkdtemp(prefix="catia_mcp_checkpoints_"))
        return self._checkpoint_dir

    def cleanup(self) -> None:
        """Remove session-owned checkpoint files when the server shuts down."""
        for path in self._owned_checkpoint_paths:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        self._owned_checkpoint_paths.clear()
        if self._checkpoint_dir is not None:
            try:
                self._checkpoint_dir.rmdir()
            except OSError:
                pass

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
                    "Save a file-backed rollback checkpoint for a saved CATPart before risky "
                    "modeling or parametric exploration. The source document remains open and "
                    "unchanged because the checkpoint is made by copying its file. Automatic "
                    "checkpoints stored in the temporary directory are deleted when the server stops."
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
                            "description": "Optional destination for the checkpoint copy. A session-owned path is generated when omitted.",
                        },
                        "overwrite": {
                            "type": "boolean",
                            "description": "Allow replacing an existing checkpoint file (default: false).",
                            "default": False,
                        },
                    },
                },
            },
            {
                "name": "catia_checkpoint_restore",
                "description": (
                    "Restore a previously saved file-backed CATPart checkpoint. The document is "
                    "located by its full path, closed only after saved-state checks, replaced by "
                    "the checkpoint copy, and reopened."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "checkpoint_id": {
                            "type": "string",
                            "description": "Checkpoint ID to restore. Defaults to the most recently saved checkpoint.",
                        },
                        "discard_unsaved": {
                            "type": "boolean",
                            "description": "Explicitly discard unsaved changes in the target document before restore (default: false).",
                            "default": False,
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
                    overwrite=bool(arguments.get("overwrite", False)),
                )
            case "catia_checkpoint_restore":
                return self._checkpoint_restore(
                    checkpoint_id=arguments.get("checkpoint_id"),
                    discard_unsaved=bool(arguments.get("discard_unsaved", False)),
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
    @staticmethod
    def _document_path(doc: Any) -> str:
        try:
            raw_path = str(doc.FullName)
        except Exception as exc:
            raise RuntimeError(
                "Checkpointing requires a CATPart that has already been saved to disk."
            ) from exc
        if not raw_path or raw_path.lower() in {"unsaved", "unknown"}:
            raise RuntimeError(
                "Checkpointing requires a CATPart that has already been saved to disk."
            )
        return os.path.abspath(raw_path)

    @staticmethod
    def _path_key(path: str) -> str:
        return os.path.normcase(os.path.abspath(path))

    @staticmethod
    def _require_saved_part(doc: Any) -> str:
        try:
            _ = doc.Part
        except Exception as exc:
            raise RuntimeError(
                "Checkpointing currently supports saved CATPart documents only."
            ) from exc
        if getattr(doc, "Saved", None) is not True:
            raise RuntimeError(
                f"Document '{getattr(doc, 'Name', '<unknown>')}' has unsaved changes. "
                "Save it before creating a checkpoint."
            )
        path = DocumentTools._document_path(doc)
        if not os.path.isfile(path):
            raise RuntimeError(f"Checkpoint source file does not exist: '{path}'")
        return path

    def _find_document_by_path(self, path: str) -> Any | None:
        target = self._path_key(path)
        docs = self.conn.documents
        for index in range(1, int(docs.Count) + 1):
            candidate = docs.Item(index)
            try:
                candidate_path = self._document_path(candidate)
            except RuntimeError:
                continue
            if self._path_key(candidate_path) == target:
                return candidate
        return None

    def _checkpoint_save(
        self,
        checkpoint_id: str | None = None,
        backup_path: str | None = None,
        *,
        overwrite: bool = False,
    ) -> str:
        self.conn.ensure_connected()
        doc = self.conn.active_document
        source_path = self._require_saved_part(doc)

        self._checkpoint_seq += 1
        checkpoint_id = checkpoint_id or f"ckpt-{self._checkpoint_seq}"
        if checkpoint_id in self._checkpoints and not overwrite:
            raise FileExistsError(
                f"Checkpoint '{checkpoint_id}' already exists. "
                "Pass overwrite=true to replace it."
            )

        owned_backup = backup_path is None
        target = (
            Path(os.path.abspath(backup_path))
            if backup_path
            else self._ensure_checkpoint_dir() / f"checkpoint-{self._checkpoint_seq}.CATPart"
        )
        if target.exists() and not overwrite:
            raise FileExistsError(
                f"Checkpoint file already exists: '{target}'. "
                "Pass overwrite=true to replace it."
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, target)

        previous = self._checkpoints.get(checkpoint_id)
        if previous and previous.get("owned_backup"):
            self._owned_checkpoint_paths.discard(Path(previous["backup_path"]))
            try:
                Path(previous["backup_path"]).unlink(missing_ok=True)
            except OSError:
                pass

        if owned_backup:
            self._owned_checkpoint_paths.add(target)
        entry: dict[str, Any] = {
            "checkpoint_id": checkpoint_id,
            "document": str(doc.Name),
            "document_type": "CATPart",
            "source_path": source_path,
            "backup_path": str(target),
            "owned_backup": owned_backup,
        }

        if checkpoint_id in self._checkpoints:
            del self._checkpoints[checkpoint_id]
        elif len(self._checkpoints) >= self._MAX_CHECKPOINTS:
            oldest_key = next(iter(self._checkpoints))
            oldest = self._checkpoints.pop(oldest_key)
            if oldest.get("owned_backup"):
                old_path = Path(oldest["backup_path"])
                self._owned_checkpoint_paths.discard(old_path)
                try:
                    old_path.unlink(missing_ok=True)
                except OSError:
                    pass
        self._checkpoints[checkpoint_id] = entry

        return json.dumps(
            {
                "checkpoint_id": checkpoint_id,
                "document": str(doc.Name),
                "source_path": source_path,
                "backup_path": str(target),
                "mode": "file_backup",
            },
            indent=2,
            ensure_ascii=False,
        )

    def _checkpoint_restore(
        self,
        checkpoint_id: str | None = None,
        *,
        discard_unsaved: bool = False,
    ) -> str:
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
        backup_path = entry["backup_path"]
        source_path = entry["source_path"]
        if not os.path.isfile(backup_path):
            raise RuntimeError(f"Checkpoint file does not exist: '{backup_path}'")

        self.conn.ensure_connected()
        target_doc = self._find_document_by_path(source_path)
        if target_doc is None:
            raise RuntimeError(
                f"The checkpoint target '{source_path}' is not open in CATIA. "
                "Open the original CATPart before restoring it."
            )

        saved = getattr(target_doc, "Saved", None)
        if saved is not True and not discard_unsaved:
            raise RuntimeError(
                f"Refusing to restore '{source_path}' because it has unsaved changes. "
                "Pass discard_unsaved=true explicitly to lose them."
            )

        target_doc.Close()
        if self._find_document_by_path(source_path) is not None:
            raise RuntimeError(
                f"Document '{source_path}' remained loaded in CATIA after Close() "
                "(for example, referenced by an open assembly). "
                "Restore was aborted before modifying the file on disk."
            )

        self._checkpoint_seq += 1
        pre_restore_backup = (
            self._ensure_checkpoint_dir()
            / f"pre-restore-{self._checkpoint_seq}-{Path(source_path).name}"
        )
        restore_temp = Path(f"{source_path}.restore.tmp")
        try:
            if os.path.isfile(source_path):
                shutil.copy2(source_path, pre_restore_backup)
            shutil.copy2(backup_path, restore_temp)
            os.replace(restore_temp, source_path)
        except Exception as exc:
            reopen_note = ""
            try:
                self.conn.documents.Open(source_path)
                self.conn.refresh_display()
                reopen_note = " Original document was reopened."
            except Exception as reopen_exc:
                reopen_note = f" Failed to reopen original document: {reopen_exc}."
            raise RuntimeError(
                f"Failed to replace '{source_path}' with checkpoint '{checkpoint_id}': "
                f"{exc}.{reopen_note}"
            ) from exc
        finally:
            try:
                restore_temp.unlink(missing_ok=True)
            except OSError:
                pass
        reopened = self.conn.documents.Open(source_path)
        self.conn.refresh_display()
        return json.dumps(
            {
                "checkpoint_id": checkpoint_id,
                "mode": "file_backup",
                "document": str(reopened.Name),
                "source_path": source_path,
                "restored_from": backup_path,
                "pre_restore_backup_path": str(pre_restore_backup),
                "discarded_unsaved": bool(saved is not True),
            },
            indent=2,
            ensure_ascii=False,
        )
