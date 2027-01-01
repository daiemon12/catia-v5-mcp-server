"""A body without a solid must never reach SPAWorkbench.GetMeasurable.

CATIA V5 bug (field-verified): GetMeasurable on a body without a computed
solid locks that body for Measurable until the document is reopened.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from catia_mcp.tools import measurement
from catia_mcp.tools.diagnostics import DiagnosticsTools
from catia_mcp.tools.measurement import MeasurementTools, body_has_solid
from catia_mcp.tools.part_design import PartDesignTools


class FakeSPA:
    def __init__(self, volume_m3: float = 2.0e-5) -> None:
        self.measured: list = []
        self._volume = volume_m3

    def GetMeasurable(self, ref):
        self.measured.append(ref)
        return SimpleNamespace(Volume=self._volume, Area=0.004)


def make_app(mass, inertia=None):
    """Fake CATIA app whose SystemService.Evaluate answers both VB scripts."""
    scripts: list[str] = []

    def evaluate(code, _lang, func, params):
        scripts.append(code)
        if func == "catia_mcp_solid_mass":
            return mass
        if func == "catia_mcp_inertia":
            return inertia or [mass] + [2.3e-6, 0, 0, 0, 2.3e-6, 0, 0, 0, 1.5e-6]
        if func == "catia_mcp_out":
            return [0.0, 0.0, 15.0]
        raise AssertionError(func)

    return SimpleNamespace(SystemService=SimpleNamespace(Evaluate=evaluate)), scripts


def make_measurement(mass, spa):
    app, scripts = make_app(mass)
    body = SimpleNamespace(Name="PartBody", Shapes=SimpleNamespace(Count=1))
    part = SimpleNamespace(CreateReferenceFromObject=lambda obj: ("ref", obj))
    conn = SimpleNamespace(
        app=app,
        ensure_connected=lambda: None,
        get_active_part=lambda: part,
        get_active_part_body=lambda: body,
    )
    tools = MeasurementTools(conn)
    tools._spa_workbench = lambda: spa
    return tools, scripts


@pytest.mark.parametrize("mass", [0, 0.0])
def test_body_has_solid_false_without_mass(mass):
    app, _ = make_app(mass)
    assert body_has_solid(app, FakeSPA(), object()) is False


def test_body_has_solid_true_with_mass():
    app, _ = make_app(0.0212)
    assert body_has_solid(app, FakeSPA(), object()) is True


@pytest.mark.parametrize("mass", [-1, -1.0, None])
def test_body_has_solid_raises_when_check_fails(mass):
    """A failed check must not be reported as an empty body."""
    app, _ = make_app(mass)
    with pytest.raises(RuntimeError, match="Could not check"):
        body_has_solid(app, FakeSPA(), object())


def test_solid_check_script_tells_no_solid_from_failure():
    script = measurement._VBS_SOLID_MASS
    assert "Inertias.Remove" in script
    assert "dMass = -1" in script  # default: the check failed
    assert "Err.Number = -2147467259" in script  # E_FAIL on Mass: no solid


def test_get_inertia_reports_unavailable_when_check_fails(monkeypatch):
    spa = FakeSPA()
    tools, _ = make_measurement(-1, spa)
    monkeypatch.setattr(measurement, "_bound_measurable", lambda m: m)
    result = json.loads(tools.execute("catia_get_inertia", {}))
    assert spa.measured == []
    assert result["volume_mm3"].startswith("unavailable")


def test_body_volume_is_unknown_when_check_fails():
    """None makes catia_pocket report 'unverified' instead of flipping."""
    spa = FakeSPA()
    tools, part = make_part_design(-1, spa)
    assert tools._body_volume_mm3(part, object()) is None
    assert spa.measured == []


def test_diagnose_reports_unavailable_when_check_fails():
    spa = FakeSPA()
    app, _ = make_app(-1)
    body = SimpleNamespace(Name="PartBody")
    part = SimpleNamespace(
        Bodies=SimpleNamespace(Item=lambda i: body),
        CreateReferenceFromObject=lambda obj: ("ref", obj),
    )
    doc = SimpleNamespace(GetWorkbench=lambda name: spa)
    tools = DiagnosticsTools(SimpleNamespace(app=app))
    probe = tools._measurable_probe(doc, part)
    assert spa.measured == []
    assert probe["measurable"].startswith("unavailable")


@pytest.mark.parametrize("mass", [0, 0.0])
def test_get_inertia_on_body_without_solid_never_calls_measurable(monkeypatch, mass):
    spa = FakeSPA()
    tools, _ = make_measurement(mass, spa)
    monkeypatch.setattr(measurement, "_bound_measurable", lambda m: m)
    result = json.loads(tools.execute("catia_get_inertia", {"density": 1000}))
    assert spa.measured == []
    assert result["volume_mm3"] == 0.0
    assert result["mass_kg"] == 0.0


def test_get_inertia_measures_body_with_solid(monkeypatch):
    spa = FakeSPA()
    tools, _ = make_measurement(0.0212, spa)
    monkeypatch.setattr(measurement, "_bound_measurable", lambda m: m)
    result = json.loads(tools.execute("catia_get_inertia", {}))
    assert result["volume_mm3"] == pytest.approx(20000.0)
    assert len(spa.measured) == 1


def make_part_design(mass, spa):
    app, _ = make_app(mass)
    doc = SimpleNamespace(GetWorkbench=lambda name: spa)
    part = SimpleNamespace(Parent=doc, CreateReferenceFromObject=lambda obj: ("ref", obj))
    conn = SimpleNamespace(app=app)
    return PartDesignTools(conn), part


def test_body_volume_of_body_without_solid_is_zero_without_measurable(monkeypatch):
    spa = FakeSPA()
    tools, part = make_part_design(0, spa)
    assert tools._body_volume_mm3(part, object()) == 0.0
    assert spa.measured == []


def test_body_volume_of_solid_body_is_measured(monkeypatch):
    spa = FakeSPA(volume_m3=2.0e-5)
    tools, part = make_part_design(0.02, spa)
    monkeypatch.setattr(measurement, "_bound_measurable", lambda m: m)
    assert tools._body_volume_mm3(part, object()) == pytest.approx(20000.0)
    assert len(spa.measured) == 1


def test_diagnose_does_not_probe_body_without_solid():
    spa = FakeSPA()
    app, _ = make_app(0)
    body = SimpleNamespace(Name="PartBody")
    part = SimpleNamespace(
        Bodies=SimpleNamespace(Item=lambda i: body),
        CreateReferenceFromObject=lambda obj: ("ref", obj),
    )
    doc = SimpleNamespace(GetWorkbench=lambda name: spa)
    tools = DiagnosticsTools(SimpleNamespace(app=app))
    probe = tools._measurable_probe(doc, part)
    assert spa.measured == []
    assert probe["measurable"].startswith("not probed")
