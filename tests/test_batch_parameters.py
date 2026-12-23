"""Tests for batch parameter updates and MCP ToolAnnotations metadata."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from catia_mcp.server import CATIAMCPServer


class _FakeParam:
    def __init__(self, name: str, value: float) -> None:
        self.Name = name
        self.Value = value


class _FakeParameters:
    def __init__(self, items: list[_FakeParam]) -> None:
        self._items = {p.Name: p for p in items}

    def Item(self, key: str) -> _FakeParam:
        if key not in self._items:
            raise KeyError(key)
        return self._items[key]


def test_batch_parameters_updates_once_and_optionally_returns_inertia():
    update_calls = 0

    def fake_update() -> None:
        nonlocal update_calls
        update_calls += 1

    p1 = _FakeParam("Part1\\Pad.1\\FirstLimit\\Length", 20.0)
    p2 = _FakeParam("Part1\\EdgeFillet.1\\Radius", 2.0)
    p3 = _FakeParam("Part1\\Hole.1\\Diameter", 6.0)
    params = _FakeParameters([p1, p2, p3])
    main_body = SimpleNamespace(Name="PartBody")
    part = SimpleNamespace(
        Parameters=params,
        MainBody=main_body,
        InWorkObject=main_body,
        Update=fake_update,
        CreateReferenceFromObject=lambda obj: obj,
    )

    class _FakeMeasurable:
        Volume = 2.5e-5  # 25000 mm3
        Area = 6.0e-3    # 6000 mm2

    spa = SimpleNamespace(GetMeasurable=lambda _ref: _FakeMeasurable())
    doc = SimpleNamespace(
        Name="Bracket.CATPart",
        Part=part,
        GetWorkbench=lambda _name: spa,
    )

    async def run():
        server = CATIAMCPServer()
        server.connection.app = SimpleNamespace(
            Caption="CATIA V5",
            ActiveDocument=doc,
            ActiveWindow=SimpleNamespace(ActiveViewer=SimpleNamespace(Reframe=lambda: None)),
            SystemService=SimpleNamespace(Evaluate=lambda *_a: [0.0, 0.0, 0.0]),
        )
        try:
            res = await server.call_tool(
                "catia_set_parameters_batch",
                {
                    "updates": {
                        "Part1\\Pad.1\\FirstLimit\\Length": 35.0,
                        "Part1\\EdgeFillet.1\\Radius": 4.0,
                        "Part1\\Hole.1\\Diameter": 8.0,
                    },
                    "update_after": True,
                    "return_inertia": True,
                    "density": 2700.0,
                },
            )
            assert not res.isError
            payload = json.loads(res.content[0].text)
            assert payload["count"] == 3
            assert payload["part_updated"] is True
            assert update_calls == 1
            assert p1.Value == 35.0
            assert p2.Value == 4.0
            assert p3.Value == 8.0
            assert payload["inertia"]["volume_mm3"] == 25000.0
            assert payload["inertia"]["density_kg_m3"] == 2700.0
        finally:
            await server.close()

    asyncio.run(run())


def test_batch_parameters_fails_cleanly_without_partial_writes():
    p1 = _FakeParam("Part1\\Pad.1\\FirstLimit\\Length", 20.0)
    params = _FakeParameters([p1])
    part = SimpleNamespace(Parameters=params, Update=lambda: None)
    doc = SimpleNamespace(Name="Bracket.CATPart", Part=part)

    async def run():
        server = CATIAMCPServer()
        server.connection.app = SimpleNamespace(Caption="CATIA V5", ActiveDocument=doc)
        try:
            res = await server.call_tool(
                "catia_set_parameters_batch",
                {
                    "updates": {
                        "Part1\\Pad.1\\FirstLimit\\Length": 99.0,
                        "Part1\\NonExistent": 1.0,
                    }
                },
            )
            assert res.isError
            assert p1.Value == 20.0
        finally:
            await server.close()

    asyncio.run(run())


def test_batch_parameters_restores_values_when_assignment_fails():
    class _RejectingParam(_FakeParam):
        @property
        def Value(self):
            return self._value

        @Value.setter
        def Value(self, value):
            if value == 123.0:
                raise ValueError("formula-driven parameter cannot be assigned")
            self._value = value

    p1 = _FakeParam("Part1\\Pad.1\\FirstLimit\\Length", 20.0)
    p2 = _RejectingParam("Part1\\Formula\\Driven", 4.0)
    p2._value = 4.0
    params = _FakeParameters([p1, p2])
    updates = 0

    def fake_update() -> None:
        nonlocal updates
        updates += 1

    part = SimpleNamespace(Parameters=params, Update=fake_update)
    doc = SimpleNamespace(Name="Bracket.CATPart", Part=part)

    async def run():
        server = CATIAMCPServer()
        server.connection.app = SimpleNamespace(Caption="CATIA V5", ActiveDocument=doc)
        try:
            res = await server.call_tool(
                "catia_set_parameters_batch",
                {
                    "updates": {
                        "Part1\\Pad.1\\FirstLimit\\Length": 99.0,
                        "Part1\\Formula\\Driven": 123.0,
                    }
                },
            )
            assert res.isError
            assert "all changed values were restored" in res.content[0].text
            assert p1.Value == 20.0
            assert p2.Value == 4.0
            assert updates == 1
        finally:
            await server.close()

    asyncio.run(run())


def test_batch_parameters_restores_values_when_update_fails():
    p1 = _FakeParam("Part1\\Pad.1\\FirstLimit\\Length", 20.0)
    p2 = _FakeParam("Part1\\Hole.1\\Diameter", 6.0)
    params = _FakeParameters([p1, p2])
    update_calls = 0

    def fake_update() -> None:
        nonlocal update_calls
        update_calls += 1
        if update_calls == 1:
            raise RuntimeError("CATIA update failed")

    part = SimpleNamespace(Parameters=params, Update=fake_update)
    doc = SimpleNamespace(Name="Bracket.CATPart", Part=part)

    async def run():
        server = CATIAMCPServer()
        server.connection.app = SimpleNamespace(Caption="CATIA V5", ActiveDocument=doc)
        try:
            res = await server.call_tool(
                "catia_set_parameters_batch",
                {
                    "updates": {
                        "Part1\\Pad.1\\FirstLimit\\Length": 99.0,
                        "Part1\\Hole.1\\Diameter": 8.0,
                    }
                },
            )
            assert res.isError
            assert "all changed values were restored" in res.content[0].text
            assert p1.Value == 20.0
            assert p2.Value == 6.0
            assert update_calls == 2
        finally:
            await server.close()

    asyncio.run(run())


