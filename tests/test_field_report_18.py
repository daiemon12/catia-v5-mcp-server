"""Issue #18 (V5R21 field report): sketch end points and assembly element references."""

from types import SimpleNamespace

import pytest

from catia_mcp.tools.assembly import AssemblyTools
from catia_mcp.tools.sketcher import SketcherTools


class Recorder:
    def __init__(self):
        self.calls = []

    def AddBiEltCst(self, code, a, b):
        self.calls.append((code, a, b))
        return SimpleNamespace(Name="Cst.1", Dimension=SimpleNamespace(Value=0), Mode=1)

    def AddMonoEltCst(self, code, a):
        self.calls.append((code, a))
        return SimpleNamespace(Name="Cst.1", Dimension=SimpleNamespace(Value=0), Mode=1)


def make_sketcher():
    lines = {
        1: SimpleNamespace(Name="Line.1", StartPoint="L1.start", EndPoint="L1.end"),
        2: SimpleNamespace(Name="Line.2", StartPoint="L2.start", EndPoint="L2.end"),
        3: SimpleNamespace(Name="Point.1"),
    }
    constraints = Recorder()
    part = SimpleNamespace(CreateReferenceFromObject=lambda obj: ("ref", obj))
    tools = SketcherTools(SimpleNamespace(get_active_part=lambda: part))
    tools._active_sketch = SimpleNamespace(
        Constraints=constraints, GeometricElements=SimpleNamespace(Item=lambda i: lines[i])
    )
    tools._active_factory = object()
    tools._ensure_sketch_open = lambda: None
    return tools, constraints, lines


def test_endpoint_coincidence_uses_line_end_points():
    tools, constraints, _ = make_sketcher()
    tools._add_constraint(
        {"type": "coincidence", "geometry_index_1": 1, "endpoint_1": "end",
         "geometry_index_2": 2, "endpoint_2": "start"}
    )
    code, a, b = constraints.calls[0]
    assert code == tools._CST_ON
    assert a == ("ref", "L1.end") and b == ("ref", "L2.start")


def test_without_endpoint_the_element_itself_is_used():
    tools, constraints, lines = make_sketcher()
    tools._add_constraint({"type": "parallel", "geometry_index_1": 1, "geometry_index_2": 2})
    _, a, b = constraints.calls[0]
    assert a == ("ref", lines[1]) and b == ("ref", lines[2])


def test_endpoint_on_a_point_is_a_clear_error():
    tools, _, _ = make_sketcher()
    with pytest.raises(ValueError, match="no start point"):
        tools._add_constraint(
            {"type": "coincidence", "geometry_index_1": 3, "endpoint_1": "start", "geometry_index_2": 1}
        )


def make_assembly(update=lambda: None):
    constraints = Recorder()
    names = []

    def create_reference(path):
        names.append(path)
        return ("ref", path)

    components = {"Arm.1": SimpleNamespace(Name="Arm.1"), "Base.1": SimpleNamespace(Name="Base.1")}
    def instance_reference(path):
        raise AssertionError("references must come from the root ReferenceProduct")

    reference_product = SimpleNamespace(Name="Product1", CreateReferenceFromName=create_reference)
    product = SimpleNamespace(
        Name="Product1.1",
        ReferenceProduct=reference_product,
        Products=SimpleNamespace(Item=lambda n: components[n]),
        Connections=lambda kind: constraints,
        CreateReferenceFromName=instance_reference,
        Update=update,
    )
    conn = SimpleNamespace(get_active_product=lambda: product, refresh_display=lambda: None)
    return AssemblyTools(conn), constraints, names


def test_coincidence_relates_the_named_elements_with_the_on_code():
    tools, constraints, names = make_assembly()
    out = tools._coincidence_constraint(
        {"component1": "Base.1", "component2": "Arm.1", "element1": "KinGeo/Line.1", "element2": "!KinGeo/Line.1"}
    )
    assert names == ["Product1/Base.1/!KinGeo/Line.1", "Product1/Arm.1/!KinGeo/Line.1"]
    assert constraints.calls[0][0] == 2  # catCstTypeOn
    assert "KinGeo/Line.1" in out and "WARNING" not in out


def test_offset_and_angle_codes():
    tools, constraints, _ = make_assembly()
    base = {"component1": "Base.1", "component2": "Arm.1", "element1": "xy plane", "element2": "xy plane"}
    tools._offset_constraint({**base, "offset": 12})
    tools._angle_constraint({**base, "angle": 30})
    assert [c[0] for c in constraints.calls] == [1, 6]


def test_missing_elements_are_refused_instead_of_locking_the_components():
    tools, constraints, _ = make_assembly()
    with pytest.raises(ValueError, match="element1"):
        tools._coincidence_constraint({"component1": "Base.1", "component2": "Arm.1"})
    assert constraints.calls == []


def test_failed_assembly_update_is_reported():
    def boom():
        raise RuntimeError("over-constrained")

    tools, _, _ = make_assembly(update=boom)
    out = tools._coincidence_constraint(
        {"component1": "Base.1", "component2": "Arm.1", "element1": "xy plane", "element2": "xy plane"}
    )
    assert "WARNING" in out and "over-constrained" in out
