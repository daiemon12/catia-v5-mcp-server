"""#22: component positions are read through Evaluate, never written as zeros."""

from types import SimpleNamespace

import pytest

from catia_mcp.tools.assembly import AssemblyTools


class Position:
    def __init__(self, values):
        self.values = list(values)
        self.written = None

    def GetComponents(self, out):  # what late-bound pywin32 does: nothing
        pass

    def SetComponents(self, values):
        self.written = list(values)


def make(values):
    position = Position(values)
    comp = SimpleNamespace(Name="Arm.1", PartNumber="Arm", Position=position)
    evaluate_calls = []

    def evaluate(code, lang, func, params):
        evaluate_calls.append(code)
        return tuple(params[0].values)

    app = SimpleNamespace(SystemService=SimpleNamespace(Evaluate=evaluate))
    product = SimpleNamespace(Products=SimpleNamespace(Item=lambda n: comp, Count=1))
    conn = SimpleNamespace(app=app, get_active_product=lambda: product, refresh_display=lambda: None)
    return AssemblyTools(conn), position, evaluate_calls


IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1, 10, 20, 30]


def test_list_components_reads_real_position():
    tools, _, calls = make(IDENTITY)
    out = tools._list_components()
    assert '"x": 10' in out and '"z": 30' in out
    assert "GetComponents" in calls[0]


def test_translation_keeps_rotation():
    tools, position, _ = make(IDENTITY)
    tools._move_component({"component_name": "Arm.1", "tx": 5})
    assert position.written == [1, 0, 0, 0, 1, 0, 0, 0, 1, 15, 20, 30]


def test_rotation_about_x_matches_catia_layout():
    tools, position, _ = make(IDENTITY)
    tools._move_component({"component_name": "Arm.1", "rx": 30})
    w = position.written
    assert w[0:3] == pytest.approx([1, 0, 0])
    assert w[3:6] == pytest.approx([0, 0.8660254, 0.5])  # field value on B30
    assert w[6:9] == pytest.approx([0, -0.5, 0.8660254])
    assert w[9:] == [10, 20, 30]


def test_zero_rotation_read_back_is_refused():
    tools, position, _ = make([0] * 12)
    with pytest.raises(RuntimeError, match="zero"):
        tools._move_component({"component_name": "Arm.1", "tx": 5})
    assert position.written is None
