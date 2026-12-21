"""#22: GetMinimumDistance returns the document unit (mm), not metres."""

from types import SimpleNamespace

from catia_mcp.tools import measurement
from catia_mcp.tools.measurement import MeasurementTools


def test_minimum_distance_is_reported_without_scaling(monkeypatch):
    measurable = SimpleNamespace(GetMinimumDistance=lambda ref: 35.0)
    spa = SimpleNamespace(GetMeasurable=lambda ref: measurable)
    conn = SimpleNamespace(ensure_connected=lambda: None, get_active_part=lambda: object())
    tools = MeasurementTools(conn)
    monkeypatch.setattr(tools, "_spa_workbench", lambda: spa)
    monkeypatch.setattr(tools, "_resolve_reference", lambda part, name: name)
    monkeypatch.setattr(measurement, "_bound_measurable", lambda m: m)
    out = tools._measure_distance("Face.1", "Face.2")
    assert "35.0000 mm" in out
