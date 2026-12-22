"""Tests for global DisplayFileAlerts suppression during COM tool calls."""

from __future__ import annotations

import asyncio

from catia_mcp.connection import CATIAConnection
from catia_mcp.server import CATIAMCPServer


class _FakeApp:
    def __init__(self, initial_alerts: bool = True) -> None:
        self.Caption = "CATIA V5"
        self.DisplayFileAlerts = initial_alerts


def test_suppress_alerts_restores_flag_on_success_and_error():
    conn = CATIAConnection()
    app = _FakeApp(initial_alerts=True)
    conn.app = app

    with conn.suppress_alerts():
        assert app.DisplayFileAlerts is False
    assert app.DisplayFileAlerts is True

    try:
        with conn.suppress_alerts():
            assert app.DisplayFileAlerts is False
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert app.DisplayFileAlerts is True


def test_suppress_alerts_is_noop_when_disconnected():
    conn = CATIAConnection()
    assert conn.app is None
    with conn.suppress_alerts():
        pass


def test_server_wraps_tool_execution_with_suppress_alerts(monkeypatch):
    async def run():
        server = CATIAMCPServer()
        app = _FakeApp(initial_alerts=True)
        server.connection.app = app
        observed: list[bool] = []

        def fake_execute(name, args):
            observed.append(app.DisplayFileAlerts)
            return "ok"

        monkeypatch.setattr(server.document_tools, "execute", fake_execute)
        try:
            res = await server.call_tool("catia_list_documents", {})
            assert not res.isError
            assert observed == [False]
            assert app.DisplayFileAlerts is True
        finally:
            await server.close()

    asyncio.run(run())
