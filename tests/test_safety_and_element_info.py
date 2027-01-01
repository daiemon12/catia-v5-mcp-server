"""Missing-file guard and the read-only element info tool. COM-free (fake
objects)."""

import json
from types import SimpleNamespace

import pytest

from catia_mcp.server import READ_ONLY_TOOLS
from catia_mcp.tools import measurement
from catia_mcp.tools.document import DocumentTools
from catia_mcp.tools.measurement import MeasurementTools

# --- 1. missing file is refused before CATIA ---------------------------------


def test_missing_file_is_refused_before_catia(tmp_path):
    conn = SimpleNamespace(ensure_connected=lambda: pytest.fail("CATIA touched"))
    out = DocumentTools(conn)._open_document(str(tmp_path / "missing.CATPart"))
    assert out["ok"] is False
    assert out["code"] == "INVALID_ARGUMENT"
    assert out["effects"]["modified"] is False


def test_relative_path_is_opened_as_the_file_that_was_checked(tmp_path, monkeypatch):
    (tmp_path / "Part.CATPart").write_bytes(b"")
    monkeypatch.chdir(tmp_path)
    opened = []

    def open_(path):
        opened.append(path)
        return SimpleNamespace(Name="Part.CATPart")

    conn = SimpleNamespace(
        ensure_connected=lambda: None, documents=SimpleNamespace(Open=open_)
    )
    DocumentTools(conn)._open_document("Part.CATPart")
    assert opened == [str(tmp_path / "Part.CATPart")]


# --- 2. element info ----------------------------------------------------------


def _info_tools(monkeypatch, measurable, arrays):
    conn = SimpleNamespace(ensure_connected=lambda: None, get_active_part=lambda: None)
    tools = MeasurementTools(conn)
    monkeypatch.setattr(tools, "_resolve_reference", lambda part, name: name)
    monkeypatch.setattr(
        tools, "_spa_workbench", lambda: SimpleNamespace(GetMeasurable=lambda r: measurable)
    )
    monkeypatch.setattr(measurement, "_bound_measurable", lambda m: m)

    def arr(meas, method, count):
        if method not in arrays:
            raise RuntimeError(f"{method} n/a")
        return arrays[method]

    monkeypatch.setattr(tools, "_read_measurable_array", arr)
    return tools


def test_element_info_planar_face(monkeypatch):
    tools = _info_tools(
        monkeypatch,
        SimpleNamespace(Area=1.5e-3),  # m2: 50 x 30 mm
        {"GetCOG": [25, 15, 10], "GetPlane": [0, 0, 10, 1, 0, 0, 0, 1, 0]},
    )
    out = json.loads(tools._get_element_info("Face.3"))
    assert out["area_mm2"] == pytest.approx(1500)
    assert out["surface"] == "planar"
    assert out["plane_normal"] == [0.0, 0.0, 1.0]


def test_element_info_circle_edge(monkeypatch):
    tools = _info_tools(
        monkeypatch,
        SimpleNamespace(Length=25.132741),  # mm on V5R20
        {
            "GetPointsOnCurve": [6, 10, 0, 10, 14, 0, 6, 10, 0],
            "GetCenter": [10, 10, 0],
            "GetDirection": [0, 0, 1],
        },
    )
    out = json.loads(tools._get_element_info("Edge.7"))
    assert out["curve"] == "circle" and out["full_circle"] is True
    assert out["radius_mm"] == pytest.approx(4)
    assert out["length_mm"] == pytest.approx(25.1327, abs=1e-3)


def test_element_info_line_length_in_metres_is_rescaled(monkeypatch):
    tools = _info_tools(
        monkeypatch,
        SimpleNamespace(Length=0.05),  # metres, as an MKS installation might report
        {"GetPointsOnCurve": [0, 0, 0, 25, 0, 0, 50, 0, 0]},
    )
    out = json.loads(tools._get_element_info("Edge.1"))
    assert out["curve"] == "line"
    assert out["length_mm"] == pytest.approx(50)
    assert out["direction"] == [1.0, 0.0, 0.0]


def test_straight_edge_skips_centre_and_direction(monkeypatch):
    tools = _info_tools(monkeypatch, SimpleNamespace(Length=50.0), {})
    calls = []

    def arr(meas, method, count):
        calls.append(method)
        return [0, 0, 0, 25, 0, 0, 50, 0, 0]

    monkeypatch.setattr(tools, "_read_measurable_array", arr)
    assert json.loads(tools._get_element_info("Edge.1"))["curve"] == "line"
    assert calls == ["GetPointsOnCurve"]


def test_s_curve_through_its_chord_midpoint_is_not_a_line(monkeypatch):
    tools = _info_tools(
        monkeypatch,
        SimpleNamespace(Length=53.0),  # longer than the 50 mm chord
        {"GetPointsOnCurve": [0, 0, 0, 25, 0, 0, 50, 0, 0]},
    )
    assert json.loads(tools._get_element_info("Edge.1"))["curve"] == "curve"


def test_element_info_rejects_tree_names(monkeypatch):
    tools = _info_tools(monkeypatch, SimpleNamespace(), {})
    with pytest.raises(ValueError):
        tools._get_element_info("Pad.1")


def test_element_info_is_read_only_tool():
    assert "catia_get_element_info" in READ_ONLY_TOOLS
