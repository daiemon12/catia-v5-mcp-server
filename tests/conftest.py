"""Shared pytest setup, including the opt-in live suite on a real CATIA V5.

The default run deselects the live tests (``addopts`` in pyproject.toml):

    pytest            offline tests only
    pytest -m live    live tests only
    pytest -m all     offline and live tests

Live tests skip when no CATIA connection can be made. Every live call goes
through ``CATIAMCPServer.call_tool``, the same path the MCP server takes:
schema validation, the single CATIA worker thread and the structured failure
envelope.

The live setup lives here and not in tests/live/conftest.py because pytest
prints the report header before it loads conftest files below the test
paths, and the header shows the CATIA release of the run.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import pytest

from catia_mcp.server import CATIAMCPServer


def pytest_configure(config: pytest.Config) -> None:
    # "-m all" is not a marker: clear the expression so nothing is deselected.
    if config.option.markexpr.strip() == "all":
        config.option.markexpr = ""


# ── Live suite ──


class ToolError(AssertionError):
    """A tool call returned isError=true."""


class LiveCATIA:
    """Calls the server's tools and returns their results."""

    def __init__(self) -> None:
        self.server = CATIAMCPServer()

    def call(self, name: str, **arguments: Any) -> Any:
        """Call a tool. Return its structured result, or its text.

        Raise ToolError when the tool reports a failure, so a broken step
        stops the test with the server's own message.
        """
        result = asyncio.run(self.server.call_tool(name, arguments))
        text = result.content[0].text if result.content else ""
        if result.isError:
            raise ToolError(f"{name}({arguments}) failed:\n{text}")
        if result.structuredContent is not None:
            return result.structuredContent
        return text

    def call_json(self, name: str, **arguments: Any) -> dict[str, Any]:
        """Call a tool whose text result is a JSON object."""
        return json.loads(self.call(name, **arguments))

    def close(self) -> None:
        asyncio.run(self.server.close())


_session: dict[str, Any] = {}


def _live_selected(config: pytest.Config) -> bool:
    """True when the -m expression selects live tests (empty: everything, as with -m all)."""
    markexpr = (config.getoption("markexpr", "") or "").strip()
    return not markexpr or re.search(r"(?<!not )\blive\b", markexpr) is not None


def _connect() -> tuple[LiveCATIA | None, str | None]:
    """Connect once per session. Return (catia, None) or (None, reason)."""
    if "catia" not in _session:
        catia = LiveCATIA()
        try:
            catia.call("catia_connect")
        except Exception as error:  # noqa: BLE001 -- any failure means: no CATIA here
            catia.close()
            _session["catia"] = None
            _session["reason"] = f"no CATIA connection: {error}"
        else:
            _session["catia"] = catia
            _session["reason"] = None
    return _session["catia"], _session["reason"]


def pytest_report_header(config: pytest.Config) -> list[str] | None:
    """Print the CATIA release in the header, so every result shows where it ran."""
    if not _live_selected(config):
        return None
    catia, reason = _connect()
    if catia is None:
        return [f"CATIA: {reason}"]
    try:
        info = catia.call_json("catia_diagnose").get("catia", {})
    except Exception as error:  # noqa: BLE001 -- the header must never break the run
        return [f"CATIA: connected, catia_diagnose failed: {error}"]
    return [
        "CATIA: {caption} (version {version}, release {release}, SP {sp})".format(
            caption=info.get("caption", "?"),
            version=info.get("version", "?"),
            release=info.get("release", "?"),
            sp=info.get("service_pack", "?"),
        )
    ]


@pytest.fixture(scope="session")
def catia() -> LiveCATIA:
    """One CATIA connection for the whole session."""
    catia, reason = _connect()
    if catia is None:
        pytest.skip(reason)
    yield catia
    catia.close()
    _session.clear()


@pytest.fixture
def part(catia: LiveCATIA) -> LiveCATIA:
    """A fresh, empty Part for one test, closed without saving afterwards."""
    catia.call("catia_new_part")
    yield catia
    catia.call("catia_close_document", save=False)
