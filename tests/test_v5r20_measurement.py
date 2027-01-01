"""V5R20 measurement fixes: body-level topology, exact arc extremes in the
bounding box, decomposed distances, and inertia terms that survive rounding.
All tests run without CATIA (fake COM objects)."""

import json
import math
from types import SimpleNamespace

import pytest

from catia_mcp.tools import measurement
from catia_mcp.tools.measurement import MeasurementTools
from catia_mcp.tools.part_design import PartDesignTools
from catia_mcp.tools.topology import (
    box_of,
    circle_extremes,
    is_circular,
    sig,
    topology_references,
)

# --- pure geometry ----------------------------------------------------------


def _approx(points, expected):
    lo, hi = box_of(points)
    assert lo == pytest.approx(expected[0], abs=1e-9)
    assert hi == pytest.approx(expected[1], abs=1e-9)


def test_full_circle_reaches_all_four_extremes():
    # Seam vertex at (6,10,0) only; the old vertex sweep saw a single point.
    pts = circle_extremes((10, 10, 0), (0, 0, 1), (6, 10, 0), (10, 14, 0), (6, 10, 0))
    _approx(pts, ((6, 6, 0), (14, 14, 0)))


def test_full_circle_normal_derived_when_missing():
    pts = circle_extremes((10, 10, 0), None, (6, 10, 0), (10, 14, 0), (6, 10, 0))
    _approx(pts, ((6, 6, 0), (14, 14, 0)))


def test_quarter_fillet_arc_stays_inside_its_corner():
    # Field values from V5R20: R2 fillet arc, center (2,30,13).
    pts = circle_extremes(
        (2, 30, 13), (0, 1, 0), (2, 30, 15), (0.5858, 30, 14.4142), (0, 30, 13)
    )
    _approx(pts, ((0, 30, 13), (2, 30, 15)))


def test_arc_orientation_independent_of_normal_sign():
    a = circle_extremes((0, 0, 0), (0, 0, 1), (1, 0, 0), (0, 1, 0), (-1, 0, 0))
    b = circle_extremes((0, 0, 0), (0, 0, -1), (1, 0, 0), (0, 1, 0), (-1, 0, 0))
    for pts in (a, b):  # upper half circle: y reaches 1, never -1
        _approx(pts, ((-1, 0, 0), (1, 1, 0)))


def test_three_quarter_arc_includes_far_extremes():
    s2 = math.sqrt(0.5)
    pts = circle_extremes((0, 0, 0), (0, 0, 1), (1, 0, 0), (-s2, s2, 0), (0, -1, 0))
    _approx(pts, ((-1, -1, 0), (1, 1, 0)))


def test_tilted_circle_extremes():
    # Circle of radius 1 in the plane x = z (normal (1,0,-1)/sqrt2).
    n = (1 / math.sqrt(2), 0, -1 / math.sqrt(2))
    s = (0, 1, 0)
    mid = (1 / math.sqrt(2), 0, 1 / math.sqrt(2))
    pts = circle_extremes((0, 0, 0), n, s, mid, s)
    lo, hi = box_of(pts)
    r = 1 / math.sqrt(2)
    assert hi == pytest.approx((r, 1, r))
    assert lo == pytest.approx((-r, -1, -r))


def test_is_circular_and_sig():
    assert is_circular((0, 0, 0), [(1, 0, 0), (0, 1, 0), (-1, 0, 0)])
    assert not is_circular((0, 0, 0), [(1, 0, 0), (0, 2, 0), (-1, 0, 0)])
    assert sig(1.25e-6) == 1.25e-6
    assert sig(2.0695003254104964e-06) == pytest.approx(2.0695e-06, rel=1e-5)
    assert sig(0.0) == 0.0


# --- fake CATIA selection ---------------------------------------------------


class FakeSelection:
    """Topology search keyed by the selected owner; records the owner."""

    SOLID = {
        "Face": "PlanarFace",
        "Edge": "RectilinearTriDimFeatEdge",
        "Vertex": "TriDimFeatVertexOrBiDimFeatVertex",
    }

    def __init__(self, topology, names=None, types=None):
        self.types = types or {}  # {ref: selection Type}
        self.kind = None
        self.topology = topology  # {(owner, kind): [refs]}
        self.names = names or {}  # {name: object}
        self.items = []
        self.searched_owner = []

    def Clear(self):
        self.items = []

    def Add(self, obj):
        self.items = [obj]

    def Search(self, query):
        if query.startswith("Topology."):
            kind = query.split(".")[1].split(",")[0]
            self.kind = kind
            owner = self.items[0]
            self.searched_owner.append(owner)
            self.items = list(self.topology.get((owner, kind), []))
        elif query.startswith("Name="):
            name = query[5:].split(",")[0]
            self.items = [self.names[name]] if name in self.names else []

    @property
    def Count(self):
        return len(self.items)

    def Item(self, i):
        obj = self.items[i - 1]
        if str(obj).startswith("w"):
            cell_type = "RectilinearMonoDimFeatEdge"
        else:
            cell_type = self.types.get(obj, self.SOLID.get(self.kind))
        return SimpleNamespace(Reference=obj, Value=obj, Type=cell_type)


class _Body:
    """Hashable fake Part Design body (used as a selection owner key)."""

    def __init__(self, shapes):
        self.Name = "PartBody"
        self.Shapes = SimpleNamespace(Count=len(shapes), Item=lambda i: shapes[i - 1])


def _body(*shapes):
    return _Body(list(shapes))


def test_list_faces_and_edges_enumerate_the_body_not_the_last_feature():
    body = _body("Pad.1", "EdgeFillet.1")
    topo = {
        (body, "Face"): [f"f{i}" for i in range(10)],
        ("EdgeFillet.1", "Face"): ["f9"],
        # Body search also returns the sketch's wire cells (w*): skipped.
        (body, "Edge"): [f"e{i}" for i in range(24)] + ["w1", "w2", "w3", "w4"],
        ("EdgeFillet.1", "Edge"): ["e1", "e2"],
    }
    sel = FakeSelection(topo)
    conn = SimpleNamespace(
        ensure_connected=lambda: None,
        get_active_part_body=lambda: body,
        get_active_part=lambda: SimpleNamespace(),
        hso=sel,
    )
    tools = PartDesignTools(conn)
    assert len(json.loads(tools._list_faces())) == 10
    assert len(json.loads(tools._list_edges())) == 24
    assert tools._topo_reference("Edge", 24) == "e23"
    assert set(sel.searched_owner) == {body}


@pytest.mark.parametrize(
    ("kind", "solid", "other"),
    [
        ("Face", ["Face", "PlanarFace", "CylindricalFace"], []),
        (
            "Edge",
            ["TriDimFeatEdge", "RectilinearTriDimFeatEdge"],
            ["MonoDimFeatEdge", "RectilinearMonoDimFeatEdge", "BiDimFeatEdge"],
        ),
        (
            "Vertex",
            ["TriDimFeatVertexOrBiDimFeatVertex"],
            [
                "NotWireBoundaryMonoDimFeatVertex",
                "ZeroDimFeatVertexOrWireBoundaryMonoDimFeatVertex",
            ],
        ),
    ],
)
def test_only_known_solid_cells_are_kept(kind, solid, other):
    cells = other + solid
    sel = FakeSelection({("Body", kind): cells}, types={c: c for c in cells})
    assert topology_references(sel, "Body", kind, solid_only=True) == solid
    assert topology_references(sel, "Body", kind) == cells


def test_unknown_or_unreadable_cell_type_is_an_error():
    sel = FakeSelection({("Body", "Edge"): ["e1", "e2"]}, types={"e2": "NewEdgeKind"})
    with pytest.raises(RuntimeError, match="cell 2 has the unknown type 'NewEdgeKind'"):
        topology_references(sel, "Body", "Edge", solid_only=True)
    assert sel.Count == 0  # selection cleared

    class NoType:
        Reference = "e1"

        @property
        def Type(self):
            raise RuntimeError("n/a")

    sel.Item = lambda i: NoType()
    with pytest.raises(RuntimeError, match="did not return the type"):
        topology_references(sel, "Body", "Edge", solid_only=True)


def test_listing_reports_an_unknown_cell_type_as_an_error():
    body = _body("Pad.1")
    sel = FakeSelection({(body, "Edge"): ["e1"]}, types={"e1": "NewEdgeKind"})
    conn = SimpleNamespace(
        ensure_connected=lambda: None, get_active_part_body=lambda: body, hso=sel
    )
    with pytest.raises(RuntimeError, match="NewEdgeKind"):
        PartDesignTools(conn)._list_edges()


def _measure_tools(sel, body, spa, monkeypatch):
    conn = SimpleNamespace(
        app=None,
        ensure_connected=lambda: None,
        get_active_part_body=lambda: body,
        get_active_part=lambda: SimpleNamespace(CreateReferenceFromObject=lambda o: o),
        hso=sel,
    )
    tools = MeasurementTools(conn)
    monkeypatch.setattr(tools, "_spa_workbench", lambda: spa)
    monkeypatch.setattr(measurement, "_bound_measurable", lambda m: m)
    return tools


def test_indexed_face_resolves_on_the_body(monkeypatch):
    body = _body("Pad.1", "Pocket.1")
    sel = FakeSelection({(body, "Face"): ["f1", "f2", "f3"], ("Pocket.1", "Face"): []})
    tools = _measure_tools(sel, body, SimpleNamespace(), monkeypatch)
    assert tools._resolve_reference(None, "Face.3") == "f3"
    with pytest.raises(RuntimeError, match="exposes 3 face"):
        tools._resolve_reference(None, "Face.4")


def test_sketch_distance_falls_back_to_its_edges(monkeypatch):
    # V5R20: GetMinimumDistance fails on a whole sketch; its edges measure.
    body = _body("Pad.1")
    dist = {("s1", "P1"): 42.4, ("s2", "P1"): 30.0, ("s3", "P1"): 58.3}

    class Meas:
        def __init__(self, ref):
            self.ref = ref

        def GetMinimumDistance(self, other):
            if self.ref == "Sketch.1" or other == "Sketch.1":
                raise RuntimeError("The method GetMinimumDistance failed")
            return dist[(self.ref, other)]

    spa = SimpleNamespace(GetMeasurable=Meas)
    sel = FakeSelection(
        {("Sketch.1", "Face"): [], ("Sketch.1", "Edge"): ["s1", "s2", "s3"],
         ("P1", "Face"): [], ("P1", "Edge"): [], ("P1", "Vertex"): []},
        names={"Sketch.1": "Sketch.1", "P1": "P1"},
    )
    tools = _measure_tools(sel, body, spa, monkeypatch)
    out = tools._measure_distance("Sketch.1", "P1")
    assert "30.0000 mm" in out
    assert "3 cells of 'Sketch.1'" in out


def _cell_distance_tools(monkeypatch, cells, dist):
    class Meas:
        def __init__(self, ref):
            if dist.get(ref) == "unmeasurable":
                raise RuntimeError("GetMeasurable failed")
            self.ref = ref

        def GetMinimumDistance(self, other):
            if self.ref not in dist or dist[self.ref] is None:
                raise RuntimeError("The method GetMinimumDistance failed")
            return dist[self.ref]

    sel = FakeSelection(
        {("Sketch.1", "Edge"): cells}, names={"Sketch.1": "Sketch.1", "P1": "P1"}
    )
    return _measure_tools(sel, _body("Pad.1"), SimpleNamespace(GetMeasurable=Meas), monkeypatch)


def test_failed_distance_pairs_are_reported(monkeypatch):
    tools = _cell_distance_tools(
        monkeypatch, ["s1", "s2", "s3"], {"s1": 42.0, "s2": None, "s3": "unmeasurable"}
    )
    out = tools._measure_distance("Sketch.1", "P1")
    assert "42.0000 mm" in out
    assert "2 of 3 pairs could not be measured" in out


def test_distance_fallback_is_capped(monkeypatch):
    cells = [f"s{i}" for i in range(MeasurementTools._MAX_DISTANCE_PAIRS + 1)]
    tools = _cell_distance_tools(monkeypatch, cells, dict.fromkeys(cells, 1.0))
    with pytest.raises(RuntimeError, match="500-pair limit"):
        tools._measure_distance("Sketch.1", "P1")


def test_direct_distance_failure_without_decomposition_is_reraised(monkeypatch):
    body = _body("Pad.1")

    class Meas:
        def __init__(self, ref):
            pass

        def GetMinimumDistance(self, other):
            raise RuntimeError("boom")

    sel = FakeSelection({(body, "Face"): ["f1", "f2"]})
    tools = _measure_tools(sel, body, SimpleNamespace(GetMeasurable=Meas), monkeypatch)
    with pytest.raises(RuntimeError, match="boom"):
        tools._measure_distance("Face.1", "Face.2")


def test_bounding_box_uses_circle_extremes_beyond_vertices(monkeypatch):
    # Box 0..50 x 0..30 x 0..10 with a boss circle centred (55,15) r10 that
    # crosses x=50: its vertices sit at x=50, the arc reaches x=65.
    body = _body("Pad.1", "Pad.2")
    verts = [(0, 0, 0), (50, 30, 10), (50, 6.3397, 0), (50, 23.6603, 0)]
    arc = {
        "GetPointsOnCurve": [50, 6.3397459621556, 0, 65, 15, 0, 50, 23.660254037844, 0],
        "GetCenter": [55, 15, 0],
        "GetDirection": [0, 0, 1],
    }
    line = {"GetPointsOnCurve": [0, 0, 0, 25, 0, 0, 50, 0, 0]}
    data = {f"v{i}": {"GetPoint": list(p)} for i, p in enumerate(verts)}
    data.update({"arc": arc, "line": line})

    sel = FakeSelection(
        {(body, "Vertex"): [f"v{i}" for i in range(len(verts))], (body, "Edge"): ["arc", "line"]}
    )
    spa = SimpleNamespace(GetMeasurable=lambda ref: ref)
    tools = _measure_tools(sel, body, spa, monkeypatch)

    def fake_array(meas, method, count):
        values = data[meas].get(method)
        if values is None:
            raise RuntimeError(f"{method} not available")
        return values

    monkeypatch.setattr(tools, "_read_measurable_array", fake_array)
    out = json.loads(tools._get_bounding_box())
    assert out["max"]["x"] == pytest.approx(65)
    assert out["min"]["y"] == pytest.approx(0)
    assert out["dimensions"]["length_z"] == pytest.approx(10)
    assert out["exact"] is True
    assert "1 circular" in out["method"]


def test_bounding_box_sweep_is_capped_and_says_so(monkeypatch):
    body = _body("Pad.1")
    nv, ne = MeasurementTools._BBOX_MAX_VERTICES, MeasurementTools._BBOX_MAX_EDGES
    sel = FakeSelection(
        {
            (body, "Vertex"): [f"v{i}" for i in range(nv + 5)],
            (body, "Edge"): [f"e{i}" for i in range(ne + 5)],
        }
    )
    spa = SimpleNamespace(GetMeasurable=lambda ref: ref)
    tools = _measure_tools(sel, body, spa, monkeypatch)
    calls = []

    def arr(meas, method, count):
        calls.append(method)
        return [1, 2, 3] if method == "GetPoint" else [0, 0, 0, 5, 5, 5, 10, 10, 10]

    monkeypatch.setattr(tools, "_read_measurable_array", arr)
    out = json.loads(tools._get_bounding_box())
    assert len(calls) == nv + ne
    assert out["exact"] is False
    assert f"{nv + 5} vertices and {ne + 5} edges" in out["method"]
    assert "true box may be larger" in out["method"]


@pytest.mark.parametrize("refused", [0, 1])
def test_inertia_survives_a_refused_cleanup(monkeypatch, refused):
    spa = SimpleNamespace(GetMeasurable=lambda ref: SimpleNamespace(Volume=1e-6, Area=1e-4))
    tools = _measure_tools(FakeSelection({}), _body("Pad.1"), spa, monkeypatch)
    monkeypatch.setattr(tools, "_read_measurable_array", lambda *a: [0, 0, 0])
    monkeypatch.setattr("catia_mcp.tools.measurement.body_has_solid", lambda *a: True)
    monkeypatch.setattr(
        tools, "_evaluate_floats", lambda *a: [1, 1e-6, 0, 0, 0, 1e-6, 0, 0, 0, 1e-6, refused]
    )
    out = json.loads(tools._get_inertia())
    assert out["inertia_matrix_kg_mm2"][0][0] == pytest.approx(1.0)
    assert ("inertia_cleanup" in out) is bool(refused)


def test_inertia_terms_are_not_rounded_to_zero(monkeypatch):
    # 50x30x10 mm box, 1000 kg/m3 -> m = 0.015 kg, Ixx = m(b2+c2)/12.
    m = 0.015
    ixx = m * (0.03**2 + 0.01**2) / 12
    iyy = m * (0.05**2 + 0.01**2) / 12
    izz = m * (0.05**2 + 0.03**2) / 12
    body = _body("Pad.1")
    meas = SimpleNamespace(Volume=15e-6, Area=4.6e-3)
    spa = SimpleNamespace(GetMeasurable=lambda ref: meas)
    tools = _measure_tools(FakeSelection({}), body, spa, monkeypatch)
    monkeypatch.setattr(tools, "_read_measurable_array", lambda *a: [25.0, 15.0, 5.0])
    monkeypatch.setattr("catia_mcp.tools.measurement.body_has_solid", lambda *a: True)
    monkeypatch.setattr(
        tools, "_evaluate_floats", lambda *a: [m, ixx, -1.7e-21, 0, -1.7e-21, iyy, 0, 0, 0, izz, 0]
    )
    out = json.loads(tools._get_inertia(7850))
    assert out["inertia_matrix_kg_m2"][0][0] == pytest.approx(1.25e-6)
    assert out["inertia_matrix_kg_mm2"][0][0] == pytest.approx(1.25)
    assert out["inertia_matrix_kg_mm2"][1][1] == pytest.approx(3.25)
    assert out["inertia_matrix_kg_mm2"][2][2] == pytest.approx(4.25)
    assert out["inertia_matrix_kg_mm2"][0][1] == 0.0  # numerical noise dropped
    assert out["inertia_matrix_kg_mm2_at_density"][0][0] == pytest.approx(1.25 * 7.85)


def test_inertia_script_removes_its_measure_object():
    script = MeasurementTools._VBS_INERTIA
    # Guarded: the error handler is on for the cleanup only.
    assert script.index("GetInertiaMatrix") < script.index("On Error Resume Next")
    assert script.index("On Error Resume Next") < script.index("Inertias.Remove")
    assert script.index("Inertias.Remove") < script.index("On Error GoTo 0")
