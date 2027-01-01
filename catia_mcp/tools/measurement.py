"""Measurement and analysis tools for CATIA V5.

Distance, angle, inertia, bounding box, and part property queries.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

from catia_mcp.connection import CATIAConnection
from catia_mcp.tools.topology import (
    box_of,
    circle_extremes,
    is_circular,
    sig,
    topology_references,
)

# Units of CATIA V5's SPAWorkbench API are mixed. Area (m2), Volume (m3) and
# the Inertia object (kg, kg.m2) are MKS and are converted here. Distances and
# coordinates (GetMinimumDistance, GetCOG, GetPoint, GetPlane, GetCenter,
# GetPointsOnCurve) come back in the document's length unit (mm) and are not
# scaled. Measurable.Length was observed in mm on V5R20; its scale is checked
# against the curve's own points (see _length_mm).
_M2_TO_MM2 = 1e6
_M3_TO_MM3 = 1e9


def _bound_measurable(measurable: Any) -> Any:
    """Re-dispatch a late-bound SPA Measurable.

    On V5-6R2020 (B30), Measurable scalars obtained through pywin32
    late-bound dynamic dispatch (Volume, Area) read 0; re-wrapping the
    object with ``win32com.client.Dispatch`` binds its type information and
    yields real values (field-verified against exact primitive volumes,
    e.g. a sphere at 4/3*pi*R^3). The re-wrap is a no-op where the dispatch
    already carries type info (e.g. V5R20 environments).
    """
    try:
        import win32com.client

        return win32com.client.Dispatch(measurable)
    except Exception:
        return measurable


# CATIA V5 bug (field-verified on V5R19 SP2):
# calling SPAWorkbench.GetMeasurable on a body without a computed solid
# (empty, sketches or surfaces only, or only deactivated or failed features)
# leaves that body unmeasurable through Measurable for the rest of the
# session, even after solid features are added. Only saving and reopening
# the document clears it. SPAWorkbench.Inertias does not trigger the bug, so
# it serves as the gate. The Inertia object it creates is removed again so
# none accumulate in the document.
#
# Live on V5R19 SP2, Inertias.Add succeeds for any body; only Inertia.Mass
# tells the cases apart:
#   body with a solid                       -> the mass (> 0)
#   empty, sketch only, feature deactivated -> fails with E_FAIL (-2147467259)
#   not a body at all                       -> fails with E_NOINTERFACE
# So E_FAIL on Mass means "no solid" (0). Any other failure, including a
# failing Inertias.Add, means the check could not run (-1), which must not
# be mistaken for an empty body.
_VBS_SOLID_MASS = (
    "Public Function catia_mcp_solid_mass(oSPA, oBody)\n"
    "    Dim oInertia, dMass\n"
    "    dMass = -1\n"
    "    On Error Resume Next\n"
    "    Set oInertia = oSPA.Inertias.Add(oBody)\n"
    "    If Err.Number = 0 Then\n"
    "        dMass = oInertia.Mass\n"
    "        If Err.Number = -2147467259 Then\n"
    "            dMass = 0\n"
    "        ElseIf Err.Number <> 0 Then\n"
    "            dMass = -1\n"
    "        End If\n"
    "        Err.Clear\n"
    "        oSPA.Inertias.Remove oSPA.Inertias.Count\n"
    "    End If\n"
    "    Err.Clear\n"
    "    catia_mcp_solid_mass = dMass\n"
    "End Function\n"
)


def body_has_solid(app: Any, spa: Any, body: Any) -> bool:
    """Return True if *body* has a computed solid, without using Measurable.

    Raises if the check itself cannot run; callers must then not fall back
    to Measurable, which could lock the body.
    """
    mass = app.SystemService.Evaluate(
        _VBS_SOLID_MASS, 0, "catia_mcp_solid_mass", [spa, body]
    )
    if mass is None or float(mass) < 0:
        raise RuntimeError(
            "Could not check whether the body has a solid: "
            "SPAWorkbench.Inertias did not return a mass."
        )
    return float(mass) > 0


def body_measurable(app: Any, spa: Any, part: Any, body: Any) -> Any | None:
    """Return a bound Measurable for *body*, or None if it has no solid."""
    if not body_has_solid(app, spa, body):
        return None
    return _bound_measurable(spa.GetMeasurable(part.CreateReferenceFromObject(body)))


def read_measurable_array(app: Any, measurable: Any, method: str, count: int) -> list[float]:
    """Run `measurable.<method> a` inside CATIA via SystemService.Evaluate and
    return the filled array (field-proven on V5R20 for GetCOG/GetPlane).

    Coordinates returned this way (GetCOG, GetPoint, GetPlane) are observed in
    the document's length unit (mm), unlike Area/Volume which are MKS.
    """
    code = (
        "Public Function catia_mcp_out(measurable)\n"
        f"    Dim a({count - 1})\n"
        f"    measurable.{method} a\n"
        "    catia_mcp_out = a\n"
        "End Function\n"
    )
    result = app.SystemService.Evaluate(code, 0, "catia_mcp_out", [measurable])
    values = [float(v) for v in result]
    if len(values) != count:
        raise RuntimeError(
            f"{method} returned {len(values)} values, expected {count}"
        )
    return values


def _xyz(p: Any) -> dict[str, float]:
    return {"x": round(p[0], 4) + 0.0, "y": round(p[1], 4) + 0.0, "z": round(p[2], 4) + 0.0}


def _cross(a: Any, b: Any) -> list[float]:
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _unit(a: Any) -> list[float] | None:
    n = math.sqrt(sum(c * c for c in a))
    return None if n < 1e-12 else [c / n for c in a]


def _length_mm(measurable: Any, start: Any, mid: Any, end: Any) -> float:
    """Measurable.Length, with its unit decided against the curve's own
    points (mm): V5R20 was observed returning mm for Length while Area and
    Volume are MKS, so the scale (1 or 1000) closest to the start-mid-end
    polyline, which can only be shorter than the curve, is used."""
    raw = float(measurable.Length)
    poly = math.dist(start, mid) + math.dist(mid, end)
    if raw <= 0 or poly <= 0:
        return raw
    return raw * min((1.0, 1000.0), key=lambda f: abs(math.log(raw * f / poly)))


def _is_straight(measurable: Any, start: Any, mid: Any, end: Any) -> bool:
    """True when the edge is a line: its mid point halves the chord and its
    length does not exceed the chord (an S-shaped curve can pass the first
    test alone). Without a readable length the first test decides."""
    chord = math.dist(start, end)
    tol = 1e-6 * max(1.0, chord)
    if chord <= 1e-9 or abs(math.dist(start, mid) + math.dist(mid, end) - chord) > tol:
        return False
    if abs(math.dist(start, mid) - math.dist(mid, end)) > tol:
        return False
    try:
        length = _length_mm(measurable, start, mid, end)
    except Exception:
        return True
    return length <= 0 or length - chord <= tol


class MeasurementTools:
    """Tools for measurement and analysis in CATIA V5."""

    def __init__(self, connection: CATIAConnection) -> None:
        self.conn = connection

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "catia_measure_distance",
                "description": (
                    "Measure the minimum distance between two geometry elements. "
                    "Returns distance in mm. Elements resolve by tree name "
                    "(features, sketches, e.g. 'Pad.1', 'Sketch.2') or by "
                    "indexed topology ('Face.N' / 'Edge.N' as enumerated by "
                    "catia_list_faces / catia_list_edges on the active body, or "
                    "'Vertex.N')."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "element1": {
                            "type": "string",
                            "description": "Name of first element (feature, face, edge, point)",
                        },
                        "element2": {
                            "type": "string",
                            "description": "Name of second element",
                        },
                    },
                    "required": ["element1", "element2"],
                },
            },
            {
                "name": "catia_get_inertia",
                "description": (
                    "Get inertia properties of the active part: volume (mm3 and cm3), "
                    "surface area (mm2 and cm2), center of gravity (mm), mass in kg "
                    "(if a density is passed), inertia matrix (kg.m2, from the material "
                    "density defined in CATIA). All values are converted server-side "
                    "from CATIA's internal MKS measurement units. A body without a "
                    "computed solid reports volume 0 and is not measured further."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "density": {
                            "type": "number",
                            "description": "Material density in kg/m3 (optional, for mass calculation)",
                        },
                    },
                },
            },
            {
                "name": "catia_get_bounding_box",
                "description": (
                    "Get the bounding box of the active body in mm, read-only, "
                    "from its vertices and the exact extremes of its circular "
                    "edges. Exact for solids bounded by planes, cylinders and "
                    "cones; other curved edges are sampled, large bodies are "
                    "read up to a cell limit, and spherical or toroidal faces "
                    "may extend beyond the bounds (see 'exact' and 'method' in "
                    "the result)."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            },
            {
                "name": "catia_get_element_info",
                "description": (
                    "Read-only geometry of one element of the active part: a "
                    "face (Face.N: area mm2, centre, and for planar faces the "
                    "plane normal, whose sign is not oriented outward), an edge "
                    "(Edge.N: length mm, end points, line direction or circle "
                    "centre/radius/normal and whether it is a full circle) or a "
                    "vertex (Vertex.N: point). Face.N and Edge.N are the indices "
                    "of catia_list_faces / catia_list_edges. No tool lists "
                    "vertices: Vertex.N counts from 1 over the active body, and "
                    "an index out of range reports how many there are."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "element": {
                            "type": "string",
                            "description": "Face.N, Edge.N or Vertex.N",
                        },
                    },
                    "required": ["element"],
                },
            },
            {
                "name": "catia_get_parameters",
                "description": (
                    "List all user-defined and computed parameters of the active part. "
                    "Includes dimensions, formulas, and design tables."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "filter": {
                            "type": "string",
                            "description": "Optional name filter (partial match)",
                        },
                    },
                },
            },
            {
                "name": "catia_set_parameter",
                "description": (
                    "Set the value of a named parameter in the active part. "
                    "Useful for parametric design modifications."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Full parameter name (e.g., 'Part1\\\\Pad.1\\\\FirstLimit\\\\Length')",
                        },
                        "value": {
                            "type": "number",
                            "description": "New value for the parameter",
                        },
                    },
                    "required": ["name", "value"],
                },
            },
            {
                "name": "catia_update_part",
                "description": "Force update/rebuild of the active part. Recalculates all features.",
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            },
        ]

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> str:
        match tool_name:
            case "catia_measure_distance":
                return self._measure_distance(arguments["element1"], arguments["element2"])
            case "catia_get_inertia":
                return self._get_inertia(arguments.get("density"))
            case "catia_get_bounding_box":
                return self._get_bounding_box()
            case "catia_get_element_info":
                return self._get_element_info(arguments["element"])
            case "catia_get_parameters":
                return self._get_parameters(arguments.get("filter"))
            case "catia_set_parameter":
                return self._set_parameter(arguments["name"], arguments["value"])
            case "catia_update_part":
                return self._update_part()
            case _:
                raise ValueError(f"Unknown measurement tool: {tool_name}")

    def _evaluate_floats(self, script: str, func: str, params: list) -> list[float]:
        """Run a VBScript function inside CATIA and return its array as floats.

        In/out CATSafeArrayVariant parameters (GetCOG, GetPoint, GetPlane,
        GetInertiaMatrix) do not marshal through late-bound IDispatch: the
        Python list is passed by value and silently left untouched. The
        R20-documented route (also used by pycatia, field-proven on V5R20)
        is SystemService.Evaluate running a VBScript function that declares
        the array locally and returns it.
        """
        raw = self.conn.app.SystemService.Evaluate(script, 0, func, params)
        return [float(v) for v in raw]

    def _read_measurable_array(self, measurable: Any, method: str, count: int) -> list[float]:
        """Call an array-filling Measurable method inside CATIA and return it."""
        return read_measurable_array(self.conn.app, measurable, method, count)

    _VBS_INERTIA = (
        "Public Function catia_mcp_inertia(oBody)\n"
        "    Dim oSPA, oInertia, i\n"
        "    Dim m(8)\n"
        "    Dim a(10)\n"
        "    Set oSPA = CATIA.ActiveDocument.GetWorkbench(\"SPAWorkbench\")\n"
        "    Set oInertia = oSPA.Inertias.Add(oBody)\n"
        "    oInertia.GetInertiaMatrix m\n"
        "    a(0) = oInertia.Mass\n"
        "    For i = 0 To 8\n"
        "        a(i + 1) = m(i)\n"
        "    Next\n"
        "    ' Read-only: drop the measure object Inertias.Add appended. A\n"
        "    ' release that refuses this must not lose the values: a(10) = 1.\n"
        "    a(10) = 0\n"
        "    On Error Resume Next\n"
        "    oSPA.Inertias.Remove oSPA.Inertias.Count\n"
        "    If Err.Number <> 0 Then a(10) = 1\n"
        "    Err.Clear\n"
        "    On Error GoTo 0\n"
        "    catia_mcp_inertia = a\n"
        "End Function\n"
    )

    def _spa_workbench(self) -> Any:
        """Get the SPAWorkbench measurement workbench.

        GetWorkbench is documented on Document, not Application, so try the
        active document first and keep the application call as a fallback
        for environments where it happens to resolve there.
        """
        doc = self.conn.active_document
        try:
            return doc.GetWorkbench("SPAWorkbench")
        except AttributeError:
            return self.conn.app.GetWorkbench("SPAWorkbench")

    def _resolve_reference(self, part: Any, name: str) -> Any:
        """Resolve an element name to a CATIA Reference.

        Tree-named objects (Pad.1, Sketch.2) resolve through a Name= search.
        Topology uses the indexed form Face.N / Edge.N / Vertex.N over the
        active body's result, matching the indices listed by catia_list_faces and
        catia_list_edges. Topology references come from the selection's
        Reference property: CreateReferenceFromObject rejects HSO-resolved
        topology cells (field-verified E_INVALIDARG on V5R20).
        """
        sel = self.conn.hso
        topo = re.match(r"^(Face|Edge|Vertex)\.(\d+)$", name)
        try:
            if topo:
                kind, idx = topo.group(1), int(topo.group(2))
                body = self.conn.get_active_part_body()
                if body.Shapes.Count == 0:
                    raise RuntimeError(
                        f"Cannot resolve '{name}': the active body has no "
                        "solid shape to enumerate topology from."
                    )
                # Enumerate on the body (its final result), not on its last
                # feature, which only owns part of the topology after a
                # fillet or pocket.
                refs = topology_references(sel, body, kind, solid_only=True)
                if idx < 1 or idx > len(refs):
                    raise RuntimeError(
                        f"'{name}' is out of range: the active body exposes "
                        f"{len(refs)} {kind.lower()}(s). Use catia_list_faces / "
                        "catia_list_edges to enumerate valid indices."
                    )
                return refs[idx - 1]

            sel.Clear()
            sel.Search(f"Name={name},all")
            if sel.Count == 0:
                raise RuntimeError(
                    f"Element '{name}' not found by tree name. Use feature "
                    "or sketch names (e.g. 'Pad.1'), or the indexed topology "
                    "form Face.N / Edge.N from catia_list_faces / "
                    "catia_list_edges."
                )
            obj = sel.Item(1).Value
            # A Part Design body (it has Shapes) without a solid would be
            # locked by the GetMeasurable call that follows.
            if hasattr(obj, "Shapes") and not body_has_solid(
                self.conn.app, self._spa_workbench(), obj
            ):
                raise RuntimeError(
                    f"Body '{name}' has no computed solid (empty, only sketches "
                    "or surfaces, or only deactivated or failed features), so "
                    "there is nothing to measure a distance to."
                )
            return part.CreateReferenceFromObject(obj)
        finally:
            try:
                sel.Clear()
            except Exception:
                pass

    def _measure_distance(self, elem1_name: str, elem2_name: str) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        spa = self._spa_workbench()

        ref1 = self._resolve_reference(part, elem1_name)
        ref2 = self._resolve_reference(part, elem2_name)

        # Unlike Area/Volume (MKS), GetMinimumDistance returns the document's
        # length unit, like GetCOG: field-verified on V5-6R2020 (B30), where
        # faces 35 mm apart measured 35, not 0.035 (#22).
        try:
            measurable = _bound_measurable(spa.GetMeasurable(ref1))
            distance = measurable.GetMinimumDistance(ref2)
            return (
                f"Minimum distance between '{elem1_name}' and '{elem2_name}': "
                f"{distance:.4f} mm"
            )
        except Exception as direct_error:
            # SPA rejects some whole objects (sketches, bodies: "The method
            # GetMinimumDistance failed" on V5R20) while it accepts their
            # topology cells. Fall back to the minimum over the cells.
            cells1 = self._decompose(elem1_name)
            cells2 = self._decompose(elem2_name)
            if cells1 is None and cells2 is None:
                raise
            distance, pairs, failed = self._min_over_cells(
                spa, cells1 or [ref1], cells2 or [ref2], direct_error
            )
            via = []
            if cells1 is not None:
                via.append(f"{len(cells1)} cells of '{elem1_name}'")
            if cells2 is not None:
                via.append(f"{len(cells2)} cells of '{elem2_name}'")
            warning = (
                f" WARNING: {failed} of {pairs + failed} pairs could not be "
                "measured, so the true minimum may be smaller."
                if failed
                else ""
            )
            return (
                f"Minimum distance between '{elem1_name}' and '{elem2_name}': "
                f"{distance:.4f} mm (minimum over {pairs} topology pairs: "
                f"{', '.join(via)}; the whole object is not measurable directly)"
                f"{warning}"
            )

    # One GetMinimumDistance call per pair, all on the single COM worker.
    _MAX_DISTANCE_PAIRS = 500

    def _decompose(self, name: str) -> list[Any] | None:
        """Topology cells (faces, else edges, else vertices) of a tree-named
        object, or None for indexed topology names and unknown names."""
        if re.match(r"^(Face|Edge|Vertex)\.\d+$", name):
            return None
        sel = self.conn.hso
        try:
            sel.Clear()
            sel.Search(f"Name={name},all")
            if sel.Count == 0:
                return None
            obj = sel.Item(1).Value
        except Exception:
            return None
        finally:
            try:
                sel.Clear()
            except Exception:
                pass
        for kind in ("Face", "Edge", "Vertex"):
            try:
                refs = topology_references(sel, obj, kind)
            except Exception:
                refs = []
            if refs:
                return refs
        return None

    def _min_over_cells(
        self, spa: Any, cells1: list[Any], cells2: list[Any], direct_error: Exception
    ) -> tuple[float, int, int]:
        """Return (minimum, measured pairs, failed pairs)."""
        if len(cells1) * len(cells2) > self._MAX_DISTANCE_PAIRS:
            raise RuntimeError(
                f"{len(cells1)} x {len(cells2)} topology pairs exceed the "
                f"{self._MAX_DISTANCE_PAIRS}-pair limit; measure between "
                f"faces or edges instead (direct measure failed: {direct_error})"
            )
        best: float | None = None
        pairs = failed = 0
        for c1 in cells1:
            try:
                measurable = _bound_measurable(spa.GetMeasurable(c1))
            except Exception:
                failed += len(cells2)
                continue
            for c2 in cells2:
                try:
                    d = float(measurable.GetMinimumDistance(c2))
                except Exception:
                    failed += 1
                    continue
                pairs += 1
                if best is None or d < best:
                    best = d
        if best is None:
            raise RuntimeError(
                f"None of the {failed} topology pairs was measurable (direct "
                f"measure failed: {direct_error})"
            )
        return best, pairs, failed

    def _get_inertia(self, density: float | None = None) -> str:
        self.conn.ensure_connected()
        spa = self._spa_workbench()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        ref = part.CreateReferenceFromObject(body)

        result: dict[str, Any] = {}

        # Never hand a body without a solid to Measurable: that locks it
        # for the session (see body_has_solid).
        try:
            has_solid = body_has_solid(self.conn.app, spa, body)
        except Exception as e:
            result["volume_mm3"] = (
                f"unavailable: could not check whether the body has a solid ({e}); "
                "not measured, to avoid locking the body"
            )
            return json.dumps(result, indent=2)
        if not has_solid:
            result["volume_mm3"] = 0.0
            result["volume_cm3"] = 0.0
            result["note"] = (
                "The body has no computed solid (empty, only sketches or surfaces, "
                "or only deactivated or failed features). Area, centre of gravity "
                "and inertia do not apply."
            )
            if density:
                result["mass_kg"] = 0.0
                result["density_kg_m3"] = density
            return json.dumps(result, indent=2)

        measurable = _bound_measurable(spa.GetMeasurable(ref))
        volume_m3: float | None = None

        try:
            volume_m3 = measurable.Volume  # m3
            result["volume_mm3"] = round(volume_m3 * _M3_TO_MM3, 4)
            result["volume_cm3"] = round(volume_m3 * 1e6, 4)
        except Exception:
            pass

        try:
            area_m2 = measurable.Area  # m2
            result["area_mm2"] = round(area_m2 * _M2_TO_MM2, 4)
            result["area_cm2"] = round(area_m2 * 1e4, 4)
        except Exception:
            pass

        try:
            # GetCOG coordinates come back in the document's length unit
            # (mm), not MKS: field-observed on V5R20 for GetPlane/GetCOG.
            cog = self._read_measurable_array(measurable, "GetCOG", 3)
            result["center_of_gravity_mm"] = {
                "x": round(cog[0], 4),
                "y": round(cog[1], 4),
                "z": round(cog[2], 4),
            }
        except Exception as e:
            result["center_of_gravity_mm"] = f"unavailable: {e}"

        if density and volume_m3 is not None:
            mass_kg = density * volume_m3
            result["mass_kg"] = round(mass_kg, 6)
            result["mass_g"] = round(mass_kg * 1000, 3)
            result["density_kg_m3"] = density

        try:
            # Inertia data lives on the SPAWorkbench Inertia object, not on
            # Measurable (Measurable.GetInertia does not exist in V5).
            vals = self._evaluate_floats(self._VBS_INERTIA, "catia_mcp_inertia", [body])
            mass_material = vals[0]
            result["mass_from_material_kg"] = sig(mass_material)
            inertia = vals[1:10]
            # Products of inertia of a symmetric part come back as ~1e-16
            # numerical noise next to ~1e-6 diagonal terms: report them as 0.
            scale = max((abs(v) for v in inertia), default=0.0)
            inertia = [0.0 if abs(v) <= 1e-9 * scale else v for v in inertia]
            # Significant-digit rounding: terms of a hand-sized part are
            # ~1e-6 kg.m2 and a fixed 4-decimal round reported them as 0.
            result["inertia_matrix_kg_m2"] = [
                [sig(inertia[3 * r + c]) for c in range(3)] for r in range(3)
            ]
            result["inertia_matrix_kg_mm2"] = [
                [sig(inertia[3 * r + c] * 1e6) for c in range(3)] for r in range(3)
            ]
            result["inertia_note"] = (
                "about the center of gravity, from the material density in CATIA"
            )
            if vals[10]:
                result["inertia_cleanup"] = (
                    "CATIA refused to remove the temporary Inertia measure object; "
                    "it stays in the document's measures"
                )
            if density and mass_material > 0 and volume_m3:
                scale = density / (mass_material / volume_m3)
                result["inertia_matrix_kg_mm2_at_density"] = [
                    [sig(inertia[3 * r + c] * 1e6 * scale) for c in range(3)]
                    for r in range(3)
                ]
        except Exception as e:
            result["inertia_matrix_kg_m2"] = f"unavailable: {e}"

        return json.dumps(result, indent=2)

    # Sweep limits: one Evaluate call per vertex and straight edge, up to
    # three per curved edge.
    _BBOX_MAX_VERTICES = 200
    _BBOX_MAX_EDGES = 400

    def _edge_geometry(self, measurable: Any) -> dict[str, Any]:
        """Classify one edge for the bounding box: its three curve points
        (start, mid, end, in mm) and, for circles and arcs, the axis
        extremes. Nothing in the model is created or modified."""
        pts = self._read_measurable_array(measurable, "GetPointsOnCurve", 9)
        start, mid, end = pts[0:3], pts[3:6], pts[6:9]
        if _is_straight(measurable, start, mid, end):
            # A line has no centre: skip the GetCenter/GetDirection calls.
            return {
                "kind": "line",
                "points": [start, end],
                "curve_points": (start, mid, end),
            }
        try:
            center = self._read_measurable_array(measurable, "GetCenter", 3)
        except Exception:
            center = None
        if center is not None and is_circular(center, [start, mid, end]):
            try:
                normal = self._read_measurable_array(measurable, "GetDirection", 3)
            except Exception:
                normal = None
            extremes = circle_extremes(center, normal, start, mid, end)
            if extremes is not None:
                return {
                    "kind": "circle",
                    "points": extremes,
                    "center": center,
                    "normal": normal,
                    "curve_points": (start, mid, end),
                }
        return {
            "kind": "curve",
            "points": [start, mid, end],
            "curve_points": (start, mid, end),
        }

    def _get_bounding_box(self) -> str:
        # Measurable has no bounding-box method in any V5 release. The box
        # is built from the active body's topology, read-only: its vertices,
        # plus the exact axis extremes of every circular edge (an arc's
        # extreme lies between its vertices, and a full circle may have a
        # single seam vertex). Other curved edges are sampled at three
        # points and flagged as approximate. Doubly curved faces (spheres,
        # tori) can still bulge past their edges; the result says so.
        self.conn.ensure_connected()
        body = self.conn.get_active_part_body()
        if body.Shapes.Count == 0:
            raise RuntimeError("The active body has no solid shape yet.")

        sel = self.conn.hso
        vertex_refs = topology_references(sel, body, "Vertex", solid_only=True)
        edge_refs = topology_references(sel, body, "Edge", solid_only=True)
        if not vertex_refs and not edge_refs:
            raise RuntimeError(
                "UNSUPPORTED_CAPABILITY: the active body exposes no vertices "
                "and no edges (e.g. a closed doubly curved solid); a bounding "
                "box cannot be derived read-only through the V5 automation API."
            )
        totals = {"vertices": len(vertex_refs), "edges": len(edge_refs)}
        capped = (
            len(vertex_refs) > self._BBOX_MAX_VERTICES
            or len(edge_refs) > self._BBOX_MAX_EDGES
        )
        vertex_refs = vertex_refs[: self._BBOX_MAX_VERTICES]
        edge_refs = edge_refs[: self._BBOX_MAX_EDGES]

        spa = self._spa_workbench()
        points: list[Any] = []
        for ref in vertex_refs:
            # Vertex coordinates in the document's length unit (mm).
            points.append(self._read_measurable_array(spa.GetMeasurable(ref), "GetPoint", 3))

        counts = {"circle": 0, "line": 0, "curve": 0, "failed": 0}
        for ref in edge_refs:
            try:
                geo = self._edge_geometry(_bound_measurable(spa.GetMeasurable(ref)))
            except Exception:
                counts["failed"] += 1
                continue
            counts[geo["kind"]] += 1
            points.extend(geo["points"])

        if not points:
            raise RuntimeError(
                "UNSUPPORTED_CAPABILITY: no vertex or edge of the active body "
                "could be measured; a bounding box cannot be derived."
            )
        lo, hi = box_of(points)
        exact = counts["curve"] == 0 and counts["failed"] == 0 and not capped
        notes = [
            f"{len(vertex_refs)} vertices and {len(edge_refs)} edges of the active "
            f"body ({counts['line']} straight, {counts['circle']} circular, "
            f"{counts['curve']} other curves sampled at 3 points"
            + (f", {counts['failed']} unreadable" if counts["failed"] else "")
            + ")",
        ]
        if capped:
            notes.append(
                f"INCOMPLETE: the body has {totals['vertices']} vertices and "
                f"{totals['edges']} edges, and the sweep stops at "
                f"{self._BBOX_MAX_VERTICES} and {self._BBOX_MAX_EDGES}; the true "
                "box may be larger"
            )
        if counts["curve"] or counts["failed"]:
            notes.append("approximate: some curved edges were sampled or unreadable")
        if exact:
            notes.append("exact for solids bounded by planes, cylinders and cones")
        notes.append("spherical or toroidal faces may extend beyond these bounds")
        result = {
            "min": {"x": round(lo[0], 4), "y": round(lo[1], 4), "z": round(lo[2], 4)},
            "max": {"x": round(hi[0], 4), "y": round(hi[1], 4), "z": round(hi[2], 4)},
            "dimensions": {
                "length_x": round(hi[0] - lo[0], 4),
                "length_y": round(hi[1] - lo[1], 4),
                "length_z": round(hi[2] - lo[2], 4),
            },
            "exact": exact,
            "method": "; ".join(notes),
        }
        return json.dumps(result, indent=2)

    def _get_element_info(self, element: str) -> str:
        m = re.match(r"^(Face|Edge|Vertex)\.(\d+)$", element or "")
        if not m:
            raise ValueError(
                f"'{element}' is not Face.N, Edge.N or Vertex.N (see "
                "catia_list_faces / catia_list_edges)."
            )
        kind = m.group(1)
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        ref = self._resolve_reference(part, element)
        measurable = _bound_measurable(self._spa_workbench().GetMeasurable(ref))
        info: dict[str, Any] = {"element": element, "kind": kind.lower()}

        if kind == "Vertex":
            p = self._read_measurable_array(measurable, "GetPoint", 3)
            info["point_mm"] = _xyz(p)
            return json.dumps(info, indent=2)

        if kind == "Face":
            try:
                info["area_mm2"] = sig(measurable.Area * _M2_TO_MM2)
            except Exception as e:
                info["area_mm2"] = f"unavailable: {e}"
            try:
                info["center_mm"] = _xyz(self._read_measurable_array(measurable, "GetCOG", 3))
            except Exception:
                pass
            try:
                plane = self._read_measurable_array(measurable, "GetPlane", 9)
                normal = _unit(_cross(plane[3:6], plane[6:9]))
                if normal is not None:
                    info["surface"] = "planar"
                    info["plane_normal"] = [round(c, 6) + 0.0 for c in normal]
                    info["normal_note"] = "plane normal; its sign is not oriented outward"
            except Exception:
                info["surface"] = "curved (no plane)"
            return json.dumps(info, indent=2)

        # Edge: geometry from points (mm), length unit calibrated on them.
        geo = self._edge_geometry(measurable)
        start, mid, end = geo["curve_points"]
        info["start_mm"], info["end_mm"] = _xyz(start), _xyz(end)
        info["curve"] = geo["kind"]
        if geo["kind"] == "circle":
            c = geo["center"]
            r = math.dist(start, c)
            info["center_mm"] = _xyz(c)
            info["radius_mm"] = round(r, 4)
            if geo.get("normal") is not None:
                info["normal"] = [round(v, 6) + 0.0 for v in geo["normal"]]
            full = math.dist(start, end) <= 1e-6 * max(1.0, r)
            info["full_circle"] = full
        elif geo["kind"] == "line":
            d = _unit([e - s for s, e in zip(start, end)])
            if d is not None:
                info["direction"] = [round(v, 6) + 0.0 for v in d]
        try:
            info["length_mm"] = round(_length_mm(measurable, start, mid, end), 4)
        except Exception as e:
            info["length_mm"] = f"unavailable: {e}"
        return json.dumps(info, indent=2)

    def _get_parameters(self, name_filter: str | None = None) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        params = part.Parameters

        result = []
        for i in range(1, params.Count + 1):
            param = params.Item(i)
            name = param.Name

            if name_filter and name_filter.lower() not in name.lower():
                continue

            info: dict[str, Any] = {"name": name}
            try:
                info["value"] = param.Value
            except Exception:
                info["value"] = "N/A"
            try:
                info["comment"] = param.Comment
            except Exception:
                pass

            result.append(info)

        if not result:
            return "No parameters found" + (f" matching '{name_filter}'" if name_filter else "")
        return json.dumps(result, indent=2, ensure_ascii=False)

    def _set_parameter(self, name: str, value: float) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        params = part.Parameters

        param = params.Item(name)
        old_value = param.Value
        param.Value = value
        part.Update()

        self.conn.refresh_display()
        return f"Parameter '{name}' changed: {old_value} -> {value}"

    def _update_part(self) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        part.Update()
        self.conn.refresh_display()
        return "Part updated successfully"
