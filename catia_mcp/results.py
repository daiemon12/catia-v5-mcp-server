"""Structured failures without changing server-wide session availability."""

from __future__ import annotations

from typing import Any
from uuid import uuid4


def operation_result(
    *,
    tool: str,
    ok: bool,
    code: str,
    message: str,
    data: dict[str, Any],
    modified: bool | None,
    operation_id: str | None = None,
    diagnostics: list[dict[str, Any]] | None = None,
    warnings: list[str] | None = None,
    effects: dict[str, Any] | None = None,
    next_actions: list[str] | None = None,
) -> dict[str, Any]:
    if next_actions is not None:
        next_actions = list(next_actions)
    elif modified is None:
        next_actions = ["Inspect the CATIA model before retrying; model changes were not verified"]
    elif not ok and modified:
        next_actions = ["Inspect partial model changes; recovery is manual"]
    else:
        next_actions = []
    return {
        "ok": ok,
        "code": code,
        "operation_id": operation_id or uuid4().hex,
        "tool": tool,
        "message": message,
        "data": data,
        "effects": {"modified": modified, **(effects or {})},
        "diagnostics": diagnostics or [],
        "warnings": warnings or [],
        "recovery": {
            "rollback_supported": False,
            "automatic_retry_allowed": False,
            "next_actions": next_actions,
        },
    }
