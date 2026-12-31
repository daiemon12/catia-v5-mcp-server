"""Measurement and analysis tools for CATIA V5.

Distance, angle, inertia, bounding box, and part property queries.
"""

from __future__ import annotations

import json
import re
from typing import Any

from catia_mcp.connection import CATIAConnection

# CATIA V5's SPAWorkbench Measurable API returns every value in MKS units
# (meters, m2, m3, kg.m2) regardless of the document's display units.
# Feature creation APIs, by contrast, take millimeters. All measurement
# results are therefore converted to mm-based units here, at the server
# boundary, so agents always see consistent mm/mm2/mm3 values.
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
                    "catia_list_faces / catia_list_edges on the final solid)."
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
                    "from CATIA's internal MKS measurement units."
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
                    "Get the bounding box of the active part from a vertex "
                    "sweep of the final shape, in mm. Exact for planar-faced "
                    "solids; curved faces may extend beyond the reported "
                    "bounds (stated in the result)."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {},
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
                "name": "catia_set_parameters_batch",
                "description": (
                    "Set multiple named parameters in the active part in a single call, "
                    "triggering part.Update() at most once after all values are applied. "
                    "Much faster and safer than calling catia_set_parameter repeatedly during "
                    "parametric sweeps or design-of-experiments loops. Optionally returns "
                    "updated inertia/mass metrics in the same round trip."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "updates": {
                            "type": "object",
                            "description": (
                                "Mapping of full parameter name to new numeric value "
                                "(e.g. {'Part1\\Pad.1\\FirstLimit\\Length': 50.0})."
                            ),
                            "additionalProperties": {"type": "number"},
                            "minProperties": 1,
                        },
                        "update_after": {
                            "type": "boolean",
                            "description": "Call part.Update() once after applying all parameters (default: true).",
                            "default": True,
                        },
                        "return_inertia": {
                            "type": "boolean",
                            "description": "If true, include updated inertia/mass measurements in the response (default: false).",
                            "default": False,
                        },
                        "density": {
                            "type": "number",
                            "description": "Optional material density in kg/m3 used when return_inertia=true.",
                        },
                    },
                    "required": ["updates"],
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
            case "catia_get_parameters":
                return self._get_parameters(arguments.get("filter"))
            case "catia_set_parameter":
                return self._set_parameter(arguments["name"], arguments["value"])
            case "catia_set_parameters_batch":
                return self._set_parameters_batch(
                    arguments["updates"],
                    update_after=bool(arguments.get("update_after", True)),
                    return_inertia=bool(arguments.get("return_inertia", False)),
                    density=arguments.get("density"),
                )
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
        "    Dim a(9)\n"
        "    Set oSPA = CATIA.ActiveDocument.GetWorkbench(\"SPAWorkbench\")\n"
        "    Set oInertia = oSPA.Inertias.Add(oBody)\n"
        "    oInertia.GetInertiaMatrix m\n"
        "    a(0) = oInertia.Mass\n"
        "    For i = 0 To 8\n"
        "        a(i + 1) = m(i)\n"
        "    Next\n"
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
        Topology uses the indexed form Face.N / Edge.N over the body's final
        shape, matching the indices listed by catia_list_faces and
        catia_list_edges. Topology references come from the selection's
        Reference property: CreateReferenceFromObject rejects HSO-resolved
        topology cells (field-verified E_INVALIDARG on V5R20).
        """
        sel = self.conn.hso
        topo = re.match(r"^(Face|Edge)\.(\d+)$", name)
        try:
            if topo:
                kind, idx = topo.group(1), int(topo.group(2))
                body = self.conn.get_active_part_body()
                if body.Shapes.Count == 0:
                    raise RuntimeError(
                        f"Cannot resolve '{name}': the active body has no "
                        "solid shape to enumerate topology from."
                    )
                last_shape = body.Shapes.Item(body.Shapes.Count)
                sel.Clear()
                sel.Add(last_shape)
                sel.Search(f"Topology.{kind},sel")
                count = sel.Count
                if idx < 1 or idx > count:
                    raise RuntimeError(
                        f"'{name}' is out of range: the final shape exposes "
                        f"{count} {kind.lower()}(s). Use catia_list_faces / "
                        "catia_list_edges to enumerate valid indices."
                    )
                return sel.Item(idx).Reference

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
        measurable = _bound_measurable(spa.GetMeasurable(ref1))
        distance = measurable.GetMinimumDistance(ref2)

        return f"Minimum distance between '{elem1_name}' and '{elem2_name}': {distance:.4f} mm"

    def _get_inertia(self, density: float | None = None) -> str:
        self.conn.ensure_connected()
        spa = self._spa_workbench()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        ref = part.CreateReferenceFromObject(body)

        measurable = _bound_measurable(spa.GetMeasurable(ref))

        result: dict[str, Any] = {}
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
            result["mass_from_material_kg"] = round(vals[0], 6)
            inertia = vals[1:10]
            result["inertia_matrix_kg_m2"] = [
                [round(inertia[0], 4), round(inertia[1], 4), round(inertia[2], 4)],
                [round(inertia[3], 4), round(inertia[4], 4), round(inertia[5], 4)],
                [round(inertia[6], 4), round(inertia[7], 4), round(inertia[8], 4)],
            ]
        except Exception as e:
            result["inertia_matrix_kg_m2"] = f"unavailable: {e}"

        return json.dumps(result, indent=2)

    def _get_bounding_box(self) -> str:
        # Measurable has no bounding-box method in any V5 release, so the
        # box is computed from the final shape's vertices (exact for
        # planar-faced solids; curved faces can extend past their vertices,
        # which the output states explicitly).
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        if body.Shapes.Count == 0:
            raise RuntimeError("The active body has no solid shape yet.")
        last_shape = body.Shapes.Item(body.Shapes.Count)

        sel = self.conn.hso
        refs = []
        try:
            sel.Clear()
            sel.Add(last_shape)
            sel.Search("Topology.Vertex,sel")
            count = sel.Count
            if count == 0:
                raise RuntimeError(
                    "UNSUPPORTED_CAPABILITY: the final shape exposes no "
                    "vertices (fully curved solid); a bounding box cannot be "
                    "derived through the V5 automation API."
                )
            truncated = count > 200
            if truncated:
                count = 200  # cap the sweep; stated in the output below
            for i in range(1, count + 1):
                refs.append(sel.Item(i).Reference)
        finally:
            try:
                sel.Clear()
            except Exception:
                pass

        spa = self._spa_workbench()
        xs, ys, zs = [], [], []
        for ref in refs:
            # Vertex coordinates in the document's length unit (mm).
            pt = self._read_measurable_array(spa.GetMeasurable(ref), "GetPoint", 3)
            xs.append(pt[0])
            ys.append(pt[1])
            zs.append(pt[2])

        result = {
            "min": {"x": round(min(xs), 4), "y": round(min(ys), 4), "z": round(min(zs), 4)},
            "max": {"x": round(max(xs), 4), "y": round(max(ys), 4), "z": round(max(zs), 4)},
            "dimensions": {
                "length_x": round(max(xs) - min(xs), 4),
                "length_y": round(max(ys) - min(ys), 4),
                "length_z": round(max(zs) - min(zs), 4),
            },
            "method": (
                f"vertex sweep over {len(refs)} vertices of the final shape; "
                "exact for planar-faced solids, curved faces may extend "
                "beyond these bounds"
                + (" (vertex count capped at 200)" if truncated else "")
            ),
        }
        return json.dumps(result, indent=2)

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

    def _set_parameters_batch(
        self,
        updates: dict[str, float],
        *,
        update_after: bool = True,
        return_inertia: bool = False,
        density: float | None = None,
    ) -> str:
        if not updates:
            raise ValueError("updates must contain at least one parameter name/value pair.")
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        params = part.Parameters

        # Resolve all parameters first so an invalid name fails cleanly without partial edits.
        resolved: list[tuple[str, Any, float]] = []
        for name, value in updates.items():
            try:
                param = params.Item(name)
            except Exception as exc:
                raise RuntimeError(f"Parameter '{name}' not found: {exc}") from exc
            resolved.append((name, param, value))

        changes: list[dict[str, Any]] = []
        try:
            for name, param, value in resolved:
                old_value = param.Value
                param.Value = value
                changes.append({"name": name, "old": old_value, "requested": value, "new": value})

            if update_after:
                part.Update()
                self.conn.refresh_display()
        except Exception as exc:
            restoration_errors: list[str] = []
            for change in reversed(changes):
                try:
                    params.Item(change["name"]).Value = change["old"]
                except Exception as restore_exc:
                    restoration_errors.append(f"{change['name']}: {restore_exc}")

            restoration_update_error: str | None = None
            if update_after:
                try:
                    part.Update()
                except Exception as restore_update_exc:
                    restoration_update_error = str(restore_update_exc)

            if restoration_errors or restoration_update_error:
                details = [
                    "parameter restoration was incomplete",
                    *[f"restore {item}" for item in restoration_errors],
                ]
                if restoration_update_error:
                    details.append(f"restore update failed: {restoration_update_error}")
                raise RuntimeError(
                    f"Batch parameter update failed: {exc}; " + "; ".join(details)
                ) from exc
            raise RuntimeError(
                f"Batch parameter update failed and all changed values were restored: {exc}"
            ) from exc

        warnings: list[str] = []
        for change, (_name, param, requested) in zip(changes, resolved):
            actual = param.Value
            change["actual"] = actual
            change["new"] = actual
            differs = False
            try:
                differs = abs(float(actual) - float(requested)) > 1e-9
            except (TypeError, ValueError):
                differs = actual != requested
            if differs:
                change["differed_from_request"] = True
                warnings.append(
                    f"Parameter '{change['name']}' read back as {actual} after update "
                    f"(requested {requested}; it may be driven by a formula or constraint)."
                )

        payload: dict[str, Any] = {
            "count": len(changes),
            "part_updated": update_after,
            "updated": changes,
        }
        if warnings:
            payload["warnings"] = warnings
        if return_inertia:
            try:
                payload["inertia"] = json.loads(self._get_inertia(density))
            except Exception as inertia_exc:
                payload["inertia_error"] = str(inertia_exc)
        return json.dumps(payload, indent=2, ensure_ascii=False)

    def _update_part(self) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        part.Update()
        self.conn.refresh_display()
        return "Part updated successfully"
