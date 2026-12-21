"""Assembly tools for CATIA V5.

Product/Assembly management: add components, constraints (Fix, Coincidence,
Contact, Offset, Angle), move components, and manage the product tree.
"""

from __future__ import annotations

import json
from typing import Any

from catia_mcp.connection import CATIAConnection


class AssemblyTools:
    """Tools for assembly (Product) operations in CATIA V5."""

    def __init__(self, connection: CATIAConnection) -> None:
        self.conn = connection

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "catia_add_component",
                "description": (
                    "Add an existing CATPart or CATProduct file as a component in the active assembly. "
                    "The component is inserted at the origin."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": "Full path to the .CATPart or .CATProduct file to add",
                        },
                    },
                    "required": ["file_path"],
                },
            },
            {
                "name": "catia_add_new_part",
                "description": (
                    "Create a new empty Part directly inside the active assembly. "
                    "Returns the name of the created component."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Name for the new part component",
                        },
                    },
                },
            },
            {
                "name": "catia_fix_constraint",
                "description": (
                    "Fix a component in place (remove all degrees of freedom). "
                    "Typically applied to the base/reference component."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "component_name": {
                            "type": "string",
                            "description": "Name of the component to fix",
                        },
                    },
                    "required": ["component_name"],
                },
            },
            {
                "name": "catia_coincidence_constraint",
                "description": (
                    "Create a Coincidence constraint between one geometry element of each "
                    "of two components (plane to plane, line to line, point to point). "
                    "Two coincident axis lines leave the rotation about that axis free, "
                    "which is how a hinge is assembled."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "component1": {
                            "type": "string",
                            "description": "Name of first component",
                        },
                        "component2": {
                            "type": "string",
                            "description": "Name of second component",
                        },
                        "element1": {
                            "type": "string",
                            "description": "Geometry element on component1, as named in its tree: an origin plane ('xy plane') or wireframe in a geometrical set ('KinGeo/Line.1')",
                        },
                        "element2": {
                            "type": "string",
                            "description": "Geometry element on component2, same naming",
                        },
                    },
                    "required": ["component1", "component2", "element1", "element2"],
                },
            },
            {
                "name": "catia_offset_constraint",
                "description": (
                    "Create an Offset constraint between one planar or linear element of each "
                    "of two components. Maintains a constant distance between them."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "component1": {
                            "type": "string",
                            "description": "Name of first component",
                        },
                        "component2": {
                            "type": "string",
                            "description": "Name of second component",
                        },
                        "element1": {
                            "type": "string",
                            "description": "Geometry element on component1, as named in its tree: an origin plane ('xy plane') or wireframe in a geometrical set ('KinGeo/Line.1')",
                        },
                        "element2": {
                            "type": "string",
                            "description": "Geometry element on component2, same naming",
                        },
                        "offset": {
                            "type": "number",
                            "description": "Offset distance in mm",
                        },
                    },
                    "required": ["component1", "component2", "element1", "element2", "offset"],
                },
            },
            {
                "name": "catia_angle_constraint",
                "description": "Create an Angle constraint between one geometry element (plane or line) of each of two components.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "component1": {
                            "type": "string",
                            "description": "Name of first component",
                        },
                        "component2": {
                            "type": "string",
                            "description": "Name of second component",
                        },
                        "element1": {
                            "type": "string",
                            "description": "Geometry element on component1, as named in its tree: an origin plane ('xy plane') or wireframe in a geometrical set ('KinGeo/Line.1')",
                        },
                        "element2": {
                            "type": "string",
                            "description": "Geometry element on component2, same naming",
                        },
                        "angle": {
                            "type": "number",
                            "description": "Angle in degrees",
                        },
                    },
                    "required": ["component1", "component2", "element1", "element2", "angle"],
                },
            },
            {
                "name": "catia_move_component",
                "description": (
                    "Move a component by translation and/or rotation. "
                    "Translation in mm, rotation in degrees."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "component_name": {
                            "type": "string",
                            "description": "Name of the component to move",
                        },
                        "tx": {"type": "number", "description": "Translation X (mm)", "default": 0},
                        "ty": {"type": "number", "description": "Translation Y (mm)", "default": 0},
                        "tz": {"type": "number", "description": "Translation Z (mm)", "default": 0},
                        "rx": {"type": "number", "description": "Rotation around X (degrees)", "default": 0},
                        "ry": {"type": "number", "description": "Rotation around Y (degrees)", "default": 0},
                        "rz": {"type": "number", "description": "Rotation around Z (degrees)", "default": 0},
                    },
                    "required": ["component_name"],
                },
            },
            {
                "name": "catia_list_components",
                "description": "List all components in the active assembly/product with their names and positions.",
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            },
            {
                "name": "catia_list_constraints",
                "description": "List all assembly constraints in the active product.",
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            },
        ]

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> str:
        match tool_name:
            case "catia_add_component":
                return self._add_component(arguments["file_path"])
            case "catia_add_new_part":
                return self._add_new_part(arguments.get("name"))
            case "catia_fix_constraint":
                return self._fix_constraint(arguments["component_name"])
            case "catia_coincidence_constraint":
                return self._coincidence_constraint(arguments)
            case "catia_offset_constraint":
                return self._offset_constraint(arguments)
            case "catia_angle_constraint":
                return self._angle_constraint(arguments)
            case "catia_move_component":
                return self._move_component(arguments)
            case "catia_list_components":
                return self._list_components()
            case "catia_list_constraints":
                return self._list_constraints()
            case _:
                raise ValueError(f"Unknown assembly tool: {tool_name}")

    def _add_component(self, file_path: str) -> str:
        product = self.conn.get_active_product()
        products = product.Products
        component = products.AddComponentsFromFiles(
            [file_path], "All"
        )
        self.conn.refresh_display()
        return f"Component added from: {file_path}"

    def _add_new_part(self, name: str | None = None) -> str:
        product = self.conn.get_active_product()
        products = product.Products
        new_product = products.AddNewProduct("Part")
        if name:
            new_product.Name = name
        self.conn.refresh_display()
        return f"New Part component created in assembly: '{new_product.Name}'"

    # CatConstraintType (same enum as the sketcher): Reference (fix) = 0,
    # Distance (offset) = 1, On (coincidence) = 2, Angle = 6.
    _CST_FIX = 0
    _CST_OFFSET = 1
    _CST_COINCIDENCE = 2
    _CST_ANGLE = 6

    @staticmethod
    def _element_reference(product: Any, component_name: str, element: str) -> Any:
        """Reference to a geometry element of a component instance.

        References are resolved from the root ReferenceProduct by name:
        "<Root part number>/<Instance>/!<element path>", e.g. "!xy plane" or
        "!KinGeo/Line.1", the route field-verified for DMU joints on B30.
        Resolving from the root product instance instead created references
        that AddBiEltCst rejected on B30 (#22).
        """
        component = product.Products.Item(component_name)
        element = element.strip().lstrip("/!")
        try:
            root = product.ReferenceProduct
        except Exception:
            root = product
        path = f"{root.Name}/{component.Name}/!{element}"
        try:
            return root.CreateReferenceFromName(path)
        except Exception as error:
            raise RuntimeError(
                f"Cannot resolve element '{element}' on component '{component_name}' "
                f"(reference path '{path}'): {error}. Use an origin plane ('xy plane', "
                "'yz plane', 'zx plane') or wireframe in a geometrical set "
                "('GeoSet/Line.1'), spelled exactly as in the specification tree."
            ) from error

    def _element_pair(self, product: Any, args: dict[str, Any], kind: str) -> tuple[Any, Any]:
        missing = [key for key in ("element1", "element2") if not args.get(key)]
        if missing:
            raise ValueError(
                f"{kind} constraint requires 'element1' and 'element2': the geometry "
                "elements to relate on each component (e.g. 'xy plane', 'KinGeo/Line.1'). "
                "To lock a whole component in place use catia_fix_constraint."
            )
        return (
            self._element_reference(product, args["component1"], args["element1"]),
            self._element_reference(product, args["component2"], args["element2"]),
        )

    def _fix_constraint(self, component_name: str) -> str:
        product = self.conn.get_active_product()
        constraints = product.Connections("CATIAConstraints")

        component = product.Products.Item(component_name)
        try:
            # Documented form: a Reference to the instance itself.
            path = f"{product.Name}/{component.Name}/!{product.Name}/{component.Name}/"
            target = product.CreateReferenceFromName(path)
            cst = constraints.AddMonoEltCst(self._CST_FIX, target)
        except Exception:
            cst = constraints.AddMonoEltCst(self._CST_FIX, component)
        try:
            cst.Name = f"Fix.{component_name}"
        except Exception:
            pass

        self.conn.refresh_display()
        return f"Fix constraint applied to '{component_name}'"

    def _update_product(self, product: Any, cst: Any) -> str:
        """Solve the assembly; report honestly when CATIA cannot."""
        try:
            product.Update()
            return ""
        except Exception as error:
            return (
                f" WARNING: constraint '{cst.Name}' was created but the assembly update "
                f"failed ({error}); it may be over-constrained or unsolvable as defined."
            )

    def _coincidence_constraint(self, args: dict[str, Any]) -> str:
        product = self.conn.get_active_product()
        constraints = product.Connections("CATIAConstraints")
        ref1, ref2 = self._element_pair(product, args, "Coincidence")

        cst = constraints.AddBiEltCst(self._CST_COINCIDENCE, ref1, ref2)
        note = self._update_product(product, cst)
        self.conn.refresh_display()
        return (
            f"Coincidence constraint '{cst.Name}' created between "
            f"'{args['component1']}' ({args['element1']}) and "
            f"'{args['component2']}' ({args['element2']}).{note}"
        )

    def _offset_constraint(self, args: dict[str, Any]) -> str:
        product = self.conn.get_active_product()
        constraints = product.Connections("CATIAConstraints")
        ref1, ref2 = self._element_pair(product, args, "Offset")

        cst = constraints.AddBiEltCst(self._CST_OFFSET, ref1, ref2)
        cst.Dimension.Value = args["offset"]
        note = self._update_product(product, cst)
        self.conn.refresh_display()
        return (
            f"Offset constraint '{cst.Name}': {args['offset']} mm between "
            f"'{args['component1']}' ({args['element1']}) and "
            f"'{args['component2']}' ({args['element2']}).{note}"
        )

    def _angle_constraint(self, args: dict[str, Any]) -> str:
        product = self.conn.get_active_product()
        constraints = product.Connections("CATIAConstraints")
        ref1, ref2 = self._element_pair(product, args, "Angle")

        cst = constraints.AddBiEltCst(self._CST_ANGLE, ref1, ref2)
        cst.Dimension.Value = args["angle"]
        note = self._update_product(product, cst)
        self.conn.refresh_display()
        return (
            f"Angle constraint '{cst.Name}': {args['angle']} deg between "
            f"'{args['component1']}' ({args['element1']}) and "
            f"'{args['component2']}' ({args['element2']}).{note}"
        )

    def _read_position(self, component: Any) -> list[float]:
        """Return the 12 Position components of an instance.

        GetComponents fills an in/out safearray, which late-bound pywin32
        leaves untouched (it returned zeros on V5-6R2020, #22), so it runs
        inside CATIA through SystemService.Evaluate. Layout: X axis, Y axis,
        Z axis (3 each, the columns of the rotation), then the origin.
        """
        from catia_mcp.tools.measurement import read_measurable_array

        return read_measurable_array(self.conn.app, component.Position, "GetComponents", 12)

    @staticmethod
    def _rotated(matrix: list[float], rx: float, ry: float, rz: float) -> list[float]:
        """Rotate the three axis vectors by Rz * Ry * Rx (degrees, assembly axes)."""
        import math

        ax, ay, az = (math.radians(v) for v in (rx, ry, rz))
        cx, sx = math.cos(ax), math.sin(ax)
        cy, sy = math.cos(ay), math.sin(ay)
        cz, sz = math.cos(az), math.sin(az)
        rot = [
            [cy * cz, cz * sx * sy - cx * sz, sx * sz + cx * cz * sy],
            [cy * sz, cx * cz + sx * sy * sz, cx * sy * sz - cz * sx],
            [-sy, cy * sx, cx * cy],
        ]
        out = list(matrix)
        for k in range(3):
            axis = matrix[3 * k : 3 * k + 3]
            for i in range(3):
                out[3 * k + i] = sum(rot[i][j] * axis[j] for j in range(3))
        return out

    def _move_component(self, args: dict[str, Any]) -> str:
        product = self.conn.get_active_product()
        component = product.Products.Item(args["component_name"])

        try:
            matrix = self._read_position(component)
        except Exception as error:
            raise RuntimeError(
                f"Cannot read the position of '{args['component_name']}' ({error}); "
                "the component was not moved."
            ) from error
        if all(abs(v) < 1e-12 for v in matrix[:9]):
            raise RuntimeError(
                f"The position of '{args['component_name']}' read back as a zero "
                "rotation; the component was not moved to avoid corrupting it."
            )

        rx, ry, rz = args.get("rx", 0), args.get("ry", 0), args.get("rz", 0)
        if rx or ry or rz:
            matrix = self._rotated(matrix, rx, ry, rz)
        matrix[9] += args.get("tx", 0)
        matrix[10] += args.get("ty", 0)
        matrix[11] += args.get("tz", 0)

        component.Position.SetComponents(matrix)
        self.conn.refresh_display()

        return (
            f"Component '{args['component_name']}' moved: "
            f"T=({args.get('tx', 0)}, {args.get('ty', 0)}, {args.get('tz', 0)}) mm, "
            f"R=({rx}, {ry}, {rz}) deg. New origin: "
            f"({matrix[9]:.3f}, {matrix[10]:.3f}, {matrix[11]:.3f}) mm."
        )

    def _list_components(self) -> str:
        product = self.conn.get_active_product()
        products = product.Products

        components = []
        for i in range(1, products.Count + 1):
            comp = products.Item(i)
            entry: dict[str, Any] = {
                "index": i,
                "name": comp.Name,
                "part_number": comp.PartNumber,
            }
            try:
                matrix = self._read_position(comp)
                entry["position"] = {
                    "x": round(matrix[9], 3),
                    "y": round(matrix[10], 3),
                    "z": round(matrix[11], 3),
                }
                entry["rotation"] = [round(v, 6) for v in matrix[:9]]
            except Exception as error:
                entry["position"] = f"unavailable: {error}"
            components.append(entry)

        if not components:
            return "No components in the active assembly"
        return json.dumps(components, indent=2, ensure_ascii=False)

    def _list_constraints(self) -> str:
        product = self.conn.get_active_product()
        constraints = product.Connections("CATIAConstraints")

        cst_list = []
        for i in range(1, constraints.Count + 1):
            cst = constraints.Item(i)
            info = {
                "index": i,
                "name": cst.Name,
                "type": cst.Type if hasattr(cst, "Type") else "unknown",
            }
            try:
                info["status"] = "resolved" if cst.Status == 0 else "broken"
            except Exception:
                pass
            cst_list.append(info)

        if not cst_list:
            return "No constraints in the active assembly"
        return json.dumps(cst_list, indent=2, ensure_ascii=False)
