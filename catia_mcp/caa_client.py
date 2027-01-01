"""MCP preflight and results for the bundled CAA protocol."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any
from uuid import uuid4

from jsonschema import Draft202012Validator

from .caa.client import CatiaCaaBridgeClient
from .caa.mesh import orient_shells
from .caa.paths import BRIDGE_ROOT_ENV, BRIDGE_ROOT_NAME
from .caa.runonce import MESH_METHOD, METHOD
from .caa.runtime_manifest import DLL_NAMES, verify_files
from .results import operation_result

SCHEMA = json.loads(Path(__file__).with_name("caa_point.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)


class CaaPreflightError(RuntimeError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def validate_params(params: dict[str, Any]) -> None:
    VALIDATOR.validate(params)
    if any(not math.isfinite(params[key]) for key in ("x_mm", "y_mm", "z_mm")):
        raise ValueError("Coordinates must be finite")


def configured_runtime() -> Path:
    value = os.environ.get("CATIA_MCP_CAA_RUNTIME")
    if not value:
        raise CaaPreflightError(
            "CAA_BRIDGE_UNAVAILABLE",
            "Set CATIA_MCP_CAA_RUNTIME to the built Point runtime directory",
        )
    runtime = Path(value).expanduser()
    if not runtime.is_absolute() or not runtime.is_dir():
        raise CaaPreflightError(
            "CAA_BRIDGE_UNAVAILABLE", "CATIA_MCP_CAA_RUNTIME must be an existing absolute directory"
        )
    runtime = runtime.resolve()
    verify_files(runtime)
    return runtime


def verify_runtime(pid: int, runtime: Path, *, preview: bool = False) -> None:
    """Verify the actual loaded modules, not just files on disk."""
    import win32api
    import win32con
    import win32process

    verify_files(runtime)
    handle = win32api.OpenProcess(
        win32con.PROCESS_QUERY_INFORMATION | win32con.PROCESS_VM_READ, False, pid
    )
    try:
        loaded = {}
        for module in win32process.EnumProcessModules(handle):
            path = Path(win32process.GetModuleFileNameEx(handle, module))
            if path.name in DLL_NAMES:
                loaded[path.name] = path.resolve()
        for name in DLL_NAMES:
            expected_path = (runtime / "code/bin" / name).resolve()
            # CATCommandHeader loads the command DLL on first invocation. A
            # read-only preview may load it; writes require it already verified.
            if preview and name == "CatiaPyBridgeCmdModule.dll" and name not in loaded:
                continue
            if loaded.get(name) != expected_path:
                raise CaaPreflightError(
                    "CAA_BRIDGE_MISMATCH",
                    f"CATIA must load {name} from the configured Point runtime",
                )
    finally:
        win32api.CloseHandle(handle)


def create_point(connection, params: dict[str, Any]) -> dict[str, Any]:
    return _execute(connection, params, METHOD)


MESH_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["catia_process_id", "part_document_path", "body_name"],
    "properties": {
        **{k: SCHEMA["properties"][k] for k in ("catia_process_id", "part_document_path")},
        "body_name": {"type": "string", "minLength": 1, "maxLength": 128},
        "feature_name": {"type": "string", "minLength": 1, "maxLength": 128},
        "sag_mm": {"type": "number", "minimum": 0.01, "maximum": 100, "default": 0.5},
    },
}
MESH_VALIDATOR = Draft202012Validator(MESH_SCHEMA)


def read_mesh(connection, params):
    return _execute(connection, params, MESH_METHOD)


def _execute(connection, params, method):
    mesh = method == MESH_METHOD
    stage = "validate"
    operation_id = uuid4().hex
    modified = None
    try:
        if mesh:
            MESH_VALIDATOR.validate(params)
            if not math.isfinite(params.get("sag_mm", 0.5)):
                raise ValueError("sag_mm must be finite")
        else:
            validate_params(params)
        stage = "dependency"
        runtime = configured_runtime()
        stage = "attach"
        app = connection.attach_caa(params["catia_process_id"])
        stage = "runtime"
        verify_runtime(params["catia_process_id"], runtime, preview=params.get("dry_run", True))
        root = runtime / BRIDGE_ROOT_NAME
        actual_root = app.SystemService.Environ(BRIDGE_ROOT_ENV)
        if not actual_root or Path(actual_root) != root:
            raise CaaPreflightError(
                "CAA_BRIDGE_MISMATCH",
                f"CATIA must be started with {BRIDGE_ROOT_ENV}={root}",
            )
        stage = "transport"
        client = CatiaCaaBridgeClient(
            catia=app, root=root, operation_id=operation_id
        )
        data = client.call(method, params) if mesh else client.demo_create_point(**params)
        if mesh and "feature_name" not in params:
            orient_shells(data)
        modified = data.get("modified")
        stage = "postflight"
        verify_runtime(params["catia_process_id"], runtime)
        result = operation_result(
            tool=method,
            ok=True,
            code="OK",
            data=data,
            modified=modified,
            operation_id=operation_id,
            message="Mesh read completed" if mesh else "Point CAA operation completed",
            warnings=[] if mesh else [
                "Experimental B30 probe; object handles and automatic rollback are unsupported"
            ]
            + data.get("warnings", []),
        )
        result["effects"].update(
            {
                key: data[key]
                for key in ("created", "saved", "coordinates_mm", "coordinate_system")
                if key in data
            }
        )
        return result
    except Exception as error:  # noqa: BLE001 -- preserve native/COM boundary failure evidence
        detail = getattr(error, "detail", None)
        try:
            evidence = json.loads(detail) if detail else {}
            if not isinstance(evidence, dict):
                evidence = {"detail": detail}
        except (TypeError, ValueError):
            evidence = {"detail": detail}
        evidence.setdefault("failure_stage", stage)
        effect = getattr(
            error, "modified", modified if stage in {"transport", "postflight"} else False
        )
        if params.get("dry_run", True):
            effect = False
        evidence.setdefault("modified", effect)
        code = getattr(error, "code", None)
        if code is None:
            if stage == "validate":
                code = "INVALID_ARGUMENT"
            elif isinstance(error, TimeoutError):
                code = "COM_TIMEOUT"
            elif stage == "transport":
                code = "BRIDGE_PROTOCOL_ERROR"
            elif stage == "attach":
                code = "NOT_CONNECTED"
            elif stage == "runtime":
                code = "CAA_PROCESS_INSPECTION_FAILED"
            else:
                code = "CAA_BRIDGE_MISMATCH"
        return operation_result(
            tool=method,
            ok=False,
            code=code,
            message=str(error),
            data=evidence,
            modified=evidence["modified"],
            operation_id=operation_id,
            diagnostics=[{"code": code, "stage": evidence["failure_stage"], "detail": evidence}],
            warnings=[] if mesh else ["Automatic rollback is unsupported; preserve any partial native modification"]
            + evidence.get("warnings", []),
        )
