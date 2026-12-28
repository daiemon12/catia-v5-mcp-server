"""Part Design tools for CATIA V5.

3D feature creation: Pad, Pocket, Fillet, Chamfer, Shaft, Groove, Hole,
RectPattern, CircPattern, Mirror, Rib, Slot, Shell, Thickness, Draft,
Body management, and Boolean operations.
"""

from __future__ import annotations

import json
import re
from typing import Any

from catia_mcp.connection import CATIAConnection, resolve_in_work_body

_BOOLEAN_OPS: dict[str, tuple[str, str]] = {
    "catia_boolean_add": ("AddNewAdd", "Add"),
    "catia_boolean_remove": ("AddNewRemove", "Remove"),
    "catia_boolean_intersect": ("AddNewIntersect", "Intersect"),
    "catia_boolean_assemble": ("AddNewAssemble", "Assemble"),
    "catia_boolean_union_trim": ("AddNewTrim", "Union Trim"),
}


def _boolean_schema(body_desc: str) -> dict[str, Any]:
    """Build the shared JSON schema for Part Design Boolean tools."""
    return {
        "type": "object",
        "properties": {
            "body_name": {
                "type": "string",
                "description": body_desc,
            },
            "target_body": {
                "type": "string",
                "description": (
                    "Name of the target body to modify. Defaults to the active "
                    "Part Design body (via InWorkObject, falling back to PartBody)."
                ),
            },
        },
        "required": ["body_name"],
    }


def _set_prop(obj: Any, name: str, value: Any) -> bool:
    """Set a COM property with a parameter-object fallback.

    Direct property PUTs can fail under dynamic dispatch on objects returned
    by factory methods (field-verified on V5-6R2020); properties exposed as
    parameter objects are then set through their ``Value`` attribute.
    """
    try:
        setattr(obj, name, value)
        return True
    except Exception:
        try:
            getattr(obj, name).Value = value
            return True
        except Exception:
            return False


def _force_solid_inwork(part: Any, sketch: Any) -> None:
    """Make the body owning ``sketch`` the in-work object.

    Freshly created Part documents start with a Geometrical Set as the
    in-work object; Pad/Pocket/Hole/Shaft/Groove then fail with E_FAIL
    (field-verified on V5-6R2020). ``Sketch.Parent`` is the Sketches
    collection, so climb one more level to reach the owning Body.
    """
    try:
        target = part.MainBody
        try:
            parent = sketch.Parent
            if getattr(parent, "Name", "") in ("Sketches", "HybridSketches"):
                parent = parent.Parent
            if parent is not None:
                target = parent
        except Exception:
            pass
        part.InWorkObject = target
    except Exception:
        pass


class PartDesignTools:
    """Tools for 3D Part Design features in CATIA V5."""

    def __init__(self, connection: CATIAConnection) -> None:
        self.conn = connection

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "catia_pad",
                "description": (
                    "Create a Pad (extrusion) from the last sketch. "
                    "Extrudes a 2D profile into a 3D solid along the normal to the sketch plane."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "height": {
                            "type": "number",
                            "description": "Extrusion height/depth in mm",
                        },
                        "direction": {
                            "type": "string",
                            "description": "Extrusion direction: 'normal' (default), 'reverse', 'both'",
                            "enum": ["normal", "reverse", "both"],
                            "default": "normal",
                        },
                        "symmetric": {
                            "type": "boolean",
                            "description": "If true, extrude equally on both sides (total = height)",
                            "default": False,
                        },
                        "sketch_name": {
                            "type": "string",
                            "description": "Name of sketch to use. If not specified, uses the last created sketch.",
                        },
                    },
                    "required": ["height"],
                },
            },
            {
                "name": "catia_pocket",
                "description": (
                    "Create a Pocket (cut extrusion) from the last sketch. "
                    "Removes material by extruding a 2D profile inward."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "depth": {
                            "type": "number",
                            "description": "Cut depth in mm",
                        },
                        "direction": {
                            "type": "string",
                            "description": "Cut direction: 'normal' (default), 'reverse'",
                            "enum": ["normal", "reverse"],
                            "default": "normal",
                        },
                        "symmetric": {
                            "type": "boolean",
                            "description": "If true, mirrored extent: cuts equally on both sides (reliable on V5-6R2020, where DirectionOrientation may not flip the cut side)",
                            "default": False,
                        },
                        "sketch_name": {
                            "type": "string",
                            "description": "Name of sketch to use. If not specified, uses the last sketch.",
                        },
                    },
                    "required": ["depth"],
                },
            },
            {
                "name": "catia_shaft",
                "description": (
                    "Create a Shaft (revolution) from the last sketch. "
                    "Revolves a 2D profile around an axis to create a solid of revolution. "
                    "The revolution axis is the sketch's own V direction (AbsoluteAxis); "
                    "do not draw an axis line (rejected on V5-6R2020)."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "angle": {
                            "type": "number",
                            "description": "Revolution angle in degrees (default: 360 for full revolution)",
                            "default": 360,
                        },
                        "sketch_name": {
                            "type": "string",
                            "description": "Name of sketch to use.",
                        },
                    },
                },
            },
            {
                "name": "catia_groove",
                "description": (
                    "Create a Groove (revolution cut). "
                    "Removes material by revolving a 2D profile around an axis."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "angle": {
                            "type": "number",
                            "description": "Revolution angle in degrees (default: 360)",
                            "default": 360,
                        },
                        "sketch_name": {
                            "type": "string",
                            "description": "Name of sketch to use.",
                        },
                    },
                },
            },
            {
                "name": "catia_fillet",
                "description": (
                    "Add a fillet (rounded edge) to one or more edges of the current solid. "
                    "Specify the radius and the edge names or feature to fillet."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "radius": {
                            "type": "number",
                            "description": "Fillet radius in mm",
                        },
                        "edge_name": {
                            "type": "string",
                            "description": (
                                "Indexed edge to fillet ('Edge.N' from "
                                "catia_list_edges). Omit to fillet all edges "
                                "of the last feature (unless use_selection is true)."
                            ),
                        },
                        "use_selection": {
                            "type": "boolean",
                            "description": (
                                "If true, fillet the edge(s) currently selected by the user "
                                "in CATIA's interactive selection (HSO) instead of edge_name."
                            ),
                            "default": False,
                        },
                    },
                    "required": ["radius"],
                },
            },
            {
                "name": "catia_chamfer",
                "description": "Add a chamfer (beveled edge) to an edge of the current solid.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "length": {
                            "type": "number",
                            "description": "Chamfer length in mm",
                        },
                        "angle": {
                            "type": "number",
                            "description": "Chamfer angle in degrees (default: 45)",
                            "default": 45,
                        },
                        "edge_name": {
                            "type": "string",
                            "description": "Indexed edge to chamfer ('Edge.N' from catia_list_edges). Omit to chamfer all edges of the last feature (unless use_selection is true).",
                        },
                        "use_selection": {
                            "type": "boolean",
                            "description": (
                                "If true, chamfer the edge currently selected by the user "
                                "in CATIA's interactive selection (HSO) instead of edge_name."
                            ),
                            "default": False,
                        },
                    },
                    "required": ["length"],
                },
            },
            {
                "name": "catia_hole",
                "description": (
                    "Create a Hole feature at a point in the active sketch. "
                    "Supports simple, tapered, counterbored, and countersunk holes."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "diameter": {
                            "type": "number",
                            "description": "Hole diameter in mm",
                        },
                        "depth": {
                            "type": "number",
                            "description": "Hole depth in mm",
                        },
                        "type": {
                            "type": "string",
                            "description": "Hole type: 'simple', 'counterbored', 'countersunk', 'tapered'",
                            "enum": ["simple", "counterbored", "countersunk", "tapered"],
                            "default": "simple",
                        },
                        "threaded": {
                            "type": "boolean",
                            "description": "Whether to add threading (default: false)",
                            "default": False,
                        },
                        "reverse": {
                            "type": "boolean",
                            "description": (
                                "Drill in the opposite direction to CATIA's default "
                                "(use when the hole points away from the material; default: false)"
                            ),
                            "default": False,
                        },
                        "sketch_name": {
                            "type": "string",
                            "description": "Sketch containing the hole center point",
                        },
                    },
                    "required": ["diameter", "depth"],
                },
            },
            {
                "name": "catia_rect_pattern",
                "description": (
                    "Create a Rectangular Pattern of the last feature. "
                    "Duplicates a feature in a grid along two directions."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "dir1_edge": {
                            "type": "string",
                            "description": (
                                "Edge giving direction 1 ('Edge.N' from "
                                "catia_list_edges). Pass with dir2_edge, two "
                                "ADJACENT edges sharing a corner (CATIA "
                                "rejects parallel directions). Omit both to "
                                "let CATIA pick defaults."
                            ),
                        },
                        "dir2_edge": {
                            "type": "string",
                            "description": "Edge giving direction 2 ('Edge.N', adjacent to dir1_edge)",
                        },
                        "dir1_count": {
                            "type": "integer",
                            "description": "Number of instances in first direction",
                        },
                        "dir1_spacing": {
                            "type": "number",
                            "description": "Spacing in first direction (mm)",
                        },
                        "dir2_count": {
                            "type": "integer",
                            "description": "Number of instances in second direction (default: 1)",
                            "default": 1,
                        },
                        "dir2_spacing": {
                            "type": "number",
                            "description": "Spacing in second direction (mm)",
                            "default": 0,
                        },
                        "feature_name": {
                            "type": "string",
                            "description": "Name of the feature to pattern. Defaults to last feature.",
                        },
                    },
                    "required": ["dir1_count", "dir1_spacing"],
                },
            },
            {
                "name": "catia_circ_pattern",
                "description": (
                    "Create a Circular Pattern of the last feature. "
                    "Duplicates a feature around a central axis."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "axis": {
                            "type": "string",
                            "enum": ["x", "y", "z"],
                            "description": "Rotation axis direction (default z)",
                        },
                        "center": {
                            "type": "array",
                            "items": {"type": "number"},
                            "description": "Point [x, y, z] in mm the rotation axis passes through (default origin)",
                        },
                        "count": {
                            "type": "integer",
                            "description": "Number of instances around the circle",
                        },
                        "angular_spacing": {
                            "type": "number",
                            "description": "Angular spacing in degrees (default: equal spacing = 360/count)",
                        },
                        "feature_name": {
                            "type": "string",
                            "description": "Feature to pattern. Defaults to last feature.",
                        },
                    },
                    "required": ["count"],
                },
            },
            {
                "name": "catia_user_pattern",
                "description": (
                    "Create a User Pattern: copies of a feature placed on the "
                    "points of a sketch (the most flexible pattern, e.g. "
                    "arbitrary bolt layouts). Draw the points with "
                    "catia_sketch_point in a dedicated sketch and close it; "
                    "pass its name from catia_close_sketch. Points must not "
                    "coincide with the seed feature's position."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "count": {
                            "type": "integer",
                            "description": "Number of instances (number of locating points)",
                        },
                        "sketch_name": {
                            "type": "string",
                            "description": "REQUIRED: name of the points sketch as reported by catia_close_sketch (e.g. 'Sketch.3')",
                        },
                        "feature_name": {
                            "type": "string",
                            "description": "Feature to pattern. Defaults to last feature.",
                        },
                    },
                    "required": ["count", "sketch_name"],
                },
            },
            {
                "name": "catia_mirror",
                "description": (
                    "Mirror a feature or body about a plane. "
                    "Creates a symmetric copy of the geometry."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "plane": {
                            "type": "string",
                            "description": "Mirror plane: 'xy', 'yz', or 'zx'",
                            "enum": ["xy", "yz", "zx"],
                        },
                    },
                    "required": ["plane"],
                },
            },
            {
                "name": "catia_shell",
                "description": (
                    "Create a Shell feature: hollows out a solid leaving walls of specified thickness. "
                    "Optionally remove faces to create openings."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "thickness": {
                            "type": "number",
                            "description": "Wall thickness in mm",
                        },
                        "faces_to_remove": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": (
                                "Indexed faces to remove and open "
                                "('Face.N' from catia_list_faces); the first "
                                "one anchors the shell. Optional when use_selection=true."
                            ),
                        },
                        "use_selection": {
                            "type": "boolean",
                            "description": (
                                "If true, use the face(s) currently selected by the user "
                                "in CATIA's interactive selection (HSO) as faces_to_remove."
                            ),
                            "default": False,
                        },
                    },
                    "required": ["thickness"],
                },
            },
            {
                "name": "catia_draft",
                "description": (
                    "Add a Draft Angle to faces for mold-release purposes. "
                    "Tapers faces by a given angle relative to a pulling direction."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "angle": {
                            "type": "number",
                            "description": "Draft angle in degrees",
                        },
                        "face_name": {
                            "type": "string",
                            "description": "Indexed face to draft ('Face.N' from catia_list_faces). Optional when use_selection=true.",
                        },
                        "use_selection": {
                            "type": "boolean",
                            "description": (
                                "If true, draft the face currently selected by the user "
                                "in CATIA's interactive selection (HSO) instead of face_name."
                            ),
                            "default": False,
                        },
                        "pulling_direction": {
                            "type": "string",
                            "description": "Pulling direction plane: 'xy', 'yz', 'zx'",
                            "enum": ["xy", "yz", "zx"],
                            "default": "xy",
                        },
                    },
                    "required": ["angle"],
                },
            },
            {
                "name": "catia_thickness",
                "description": (
                    "Add or remove thickness from faces of a solid. "
                    "Offsets faces inward or outward."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "offset": {
                            "type": "number",
                            "description": "Thickness offset in mm (positive = outward, negative = inward)",
                        },
                        "face_name": {
                            "type": "string",
                            "description": "Indexed face to thicken ('Face.N' from catia_list_faces). Optional when use_selection=true.",
                        },
                        "use_selection": {
                            "type": "boolean",
                            "description": (
                                "If true, thicken the face currently selected by the user "
                                "in CATIA's interactive selection (HSO) instead of face_name."
                            ),
                            "default": False,
                        },
                    },
                    "required": ["offset"],
                },
            },
            {
                "name": "catia_split_solid",
                "description": (
                    "Split the active solid body with a plane or surface, keeping "
                    "material on one side ('positive' or 'negative') via AddNewSplit."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "splitting_element": {
                            "type": "string",
                            "description": (
                                "Plane or surface in a geometrical set (e.g. 'Plane.1'), "
                                "or an origin plane ('xy', 'yz', 'zx')."
                            ),
                        },
                        "keep_side": {
                            "type": "string",
                            "description": (
                                "Which side of the splitting element to KEEP relative to "
                                "its normal (+Z for xy, +X for yz, +Y for zx): "
                                "'positive' (default, catPositiveSide=0) or "
                                "'negative' (catNegativeSide=1)."
                            ),
                            "enum": ["positive", "negative"],
                            "default": "positive",
                        },
                    },
                    "required": ["splitting_element"],
                },
            },
            {
                "name": "catia_delete_feature",
                "description": (
                    "Delete a feature by name (e.g. 'Pocket.2') in any body "
                    "of the active part, then update the part. Features "
                    "depending on it end up in error and are reported."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "feature_name": {
                            "type": "string",
                            "description": "Feature to delete (see catia_list_features)",
                        },
                    },
                    "required": ["feature_name"],
                },
            },
            {
                "name": "catia_list_features",
                "description": "List all features in the active Part Body with their names and types.",
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            },
            {
                "name": "catia_list_edges",
                "description": (
                    "List the edges of the final solid shape as indexed names "
                    "(Edge.N). These indices feed catia_measure_distance; for "
                    "fillet/chamfer targeting see each tool's own contract."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            },
            {
                "name": "catia_list_faces",
                "description": (
                    "List the faces of a body's final solid shape as indexed "
                    "names (Face.N) for catia_measure_distance, shell, draft, "
                    "thickness and face-driven drawing views. Defaults to the "
                    "main body; pass body_name to enumerate another body "
                    "(use the same body_name in catia_drawing_add_view)."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "body_name": {
                            "type": "string",
                            "description": "Body to enumerate (default: the part's main body)",
                        },
                    },
                },
            },
            {
                "name": "catia_boolean_add",
                "description": (
                    "Boolean Add (Union): merge the reference body into the target body. "
                    "Requires two separate Part Design bodies. The target body becomes "
                    "the InWorkObject."
                ),
                "inputSchema": _boolean_schema(
                    "Name of the reference body to add into the target body (e.g. 'Body.2')."
                ),
            },
            {
                "name": "catia_boolean_remove",
                "description": (
                    "Boolean Remove (Cut): subtract the reference body's volume from the "
                    "target body. Requires two separate Part Design bodies. The target "
                    "body becomes the InWorkObject."
                ),
                "inputSchema": _boolean_schema(
                    "Name of the reference body to remove from the target body (e.g. 'Body.2')."
                ),
            },
            {
                "name": "catia_boolean_intersect",
                "description": (
                    "Boolean Intersect: keep only the volume common to the target body and "
                    "the reference body. Requires two separate Part Design bodies."
                ),
                "inputSchema": _boolean_schema(
                    "Name of the reference body to intersect with the target body (e.g. 'Body.2')."
                ),
            },
            {
                "name": "catia_boolean_assemble",
                "description": (
                    "Boolean Assemble: assemble the reference body into the target body. "
                    "Requires two separate Part Design bodies. The target body becomes "
                    "the InWorkObject."
                ),
                "inputSchema": _boolean_schema(
                    "Name of the reference body to assemble into the target body (e.g. 'Body.2')."
                ),
            },
            {
                "name": "catia_boolean_union_trim",
                "description": (
                    "Boolean Union Trim: union the reference body with the target body and "
                    "trim overlapping volume. Requires two separate Part Design bodies."
                ),
                "inputSchema": _boolean_schema(
                    "Name of the reference body to union-trim with the target body (e.g. 'Body.2')."
                ),
            },
            {
                "name": "catia_create_body",
                "description": (
                    "Create a new Part Design Body and set it as the active InWorkObject, "
                    "so subsequent sketches and Part Design features are created inside it."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": (
                                "Optional name for the new body (e.g. 'Body.2'). "
                                "If omitted, CATIA assigns a default name."
                            ),
                        },
                    },
                },
            },
            {
                "name": "catia_set_active_body",
                "description": (
                    "Set the active InWorkObject to an existing Part Design Body by name."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "body_name": {
                            "type": "string",
                            "description": (
                                "Name of the Part Design Body to make active "
                                "(e.g. 'PartBody', 'Body.2')."
                            ),
                        },
                    },
                    "required": ["body_name"],
                },
            },
            {
                "name": "catia_list_bodies",
                "description": (
                    "List all Part Design Bodies in the active part with their names, "
                    "feature counts, and which one is currently active. Read-only."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            },
        ]

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> str:
        if tool_name in _BOOLEAN_OPS:
            method_name, op_label = _BOOLEAN_OPS[tool_name]
            return self._boolean_op(arguments, method_name, op_label)
        match tool_name:
            case "catia_pad":
                return self._pad(arguments)
            case "catia_pocket":
                return self._pocket(arguments)
            case "catia_shaft":
                return self._shaft(arguments)
            case "catia_groove":
                return self._groove(arguments)
            case "catia_fillet":
                return self._fillet(arguments)
            case "catia_chamfer":
                return self._chamfer(arguments)
            case "catia_hole":
                return self._hole(arguments)
            case "catia_rect_pattern":
                return self._rect_pattern(arguments)
            case "catia_user_pattern":
                return self._user_pattern(arguments)
            case "catia_circ_pattern":
                return self._circ_pattern(arguments)
            case "catia_mirror":
                return self._mirror(arguments)
            case "catia_shell":
                return self._shell(arguments)
            case "catia_draft":
                return self._draft(arguments)
            case "catia_thickness":
                return self._thickness(arguments)
            case "catia_split_solid":
                return self._split_solid(arguments)
            case "catia_delete_feature":
                return self._delete_feature(arguments)
            case "catia_list_features":
                return self._list_features()
            case "catia_list_faces":
                return self._list_faces(arguments.get("body_name"))
            case "catia_list_edges":
                return self._list_edges()
            case "catia_create_body":
                return self._create_body(arguments)
            case "catia_set_active_body":
                return self._set_active_body(arguments)
            case "catia_list_bodies":
                return self._list_bodies()
            case _:
                raise ValueError(f"Unknown part design tool: {tool_name}")

    def _get_last_sketch(self, sketch_name: str | None = None) -> Any:
        """Get a sketch by name or the last sketch in the body."""
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        sketches = body.Sketches

        if sketch_name:
            try:
                return sketches.Item(sketch_name)
            except Exception:
                names = ", ".join(str(sketches.Item(i).Name) for i in range(1, sketches.Count + 1))
                raise RuntimeError(
                    f"No sketch named '{sketch_name}' in the active body. "
                    f"Available: {names or 'none'}."
                )

        # Get the last sketch
        if sketches.Count == 0:
            raise RuntimeError("No sketches found in the active body. Create a sketch first.")
        return sketches.Item(sketches.Count)

    def _get_last_shape(self, feature_name: str | None = None) -> Any:
        """Get a shape/feature by name or the last one in the body."""
        body = self.conn.get_active_part_body()
        shapes = body.Shapes

        if feature_name:
            try:
                return shapes.Item(feature_name)
            except Exception:
                names = ", ".join(str(shapes.Item(i).Name) for i in range(1, shapes.Count + 1))
                raise RuntimeError(
                    f"No feature named '{feature_name}' in the active body. "
                    f"Available: {names or 'none'}."
                )

        if shapes.Count == 0:
            raise RuntimeError("No features found in the active body.")
        return shapes.Item(shapes.Count)

    def _pad(self, args: dict[str, Any]) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        sf = part.ShapeFactory

        sketch = self._get_last_sketch(args.get("sketch_name"))
        # V5-6R2020: solid features fail with E_FAIL unless the sketch's
        # owning BODY is the in-work object (fresh documents start on a
        # Geometrical Set).
        _force_solid_inwork(part, sketch)
        height = args["height"]
        direction = args.get("direction", "normal")
        symmetric = args.get("symmetric", False)

        pad = sf.AddNewPad(sketch, height)

        if symmetric:
            pad.IsSymmetric = True
        elif direction == "reverse":
            pad.DirectionOrientation = 1  # catReverse
        elif direction == "both":
            pad.IsSymmetric = True

        part.UpdateObject(pad)
        self.conn.refresh_display()
        return f"Pad created: {height} mm ({direction}). Feature: '{pad.Name}'"

    def _body_volume_mm3(self, part: Any, body: Any) -> float | None:
        """Measure the body's solid volume in mm3, or None if unavailable."""
        try:
            doc = part.Parent
            try:
                spa = doc.GetWorkbench("SPAWorkbench")
            except AttributeError:
                spa = self.conn.app.GetWorkbench("SPAWorkbench")
            ref = part.CreateReferenceFromObject(body)
            measurable = spa.GetMeasurable(ref)
            try:
                # On V5-6R2020 (B30), late-bound Measurable scalars read 0;
                # re-dispatching binds the type info (see measurement.py).
                import win32com.client

                measurable = win32com.client.Dispatch(measurable)
            except Exception:
                pass
            return measurable.Volume * 1e9  # m3 -> mm3
        except Exception:
            return None

    def _pocket(self, args: dict[str, Any]) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        sf = part.ShapeFactory

        sketch = self._get_last_sketch(args.get("sketch_name"))
        # V5-6R2020: see _pad - the sketch's owning body must be in-work.
        _force_solid_inwork(part, sketch)
        depth = args["depth"]
        reverse = args.get("direction") == "reverse"
        symmetric = args.get("symmetric", False)

        before = self._body_volume_mm3(part, body)

        pocket = sf.AddNewPocket(sketch, depth)
        if symmetric:
            # Mirrored extent: cuts equally on both sides. Reliable on
            # V5-6R2020, where DirectionOrientation is accepted but may not
            # flip the cut side. Set through the parameter-object fallback:
            # direct PUTs can fail on factory-returned objects.
            if not _set_prop(pocket, "IsSymmetric", True):
                raise RuntimeError(
                    f"Pocket '{pocket.Name}' was created but CATIA rejected the symmetric "
                    "extent, so it is one-sided. Delete it with catia_delete_feature or "
                    "retry without 'symmetric'."
                )
        else:
            # A pocket cuts on one side of the profile's support plane only,
            # so the orientation is set explicitly in both cases
            # (field-verified: the wrong side produces a tree feature that
            # removes nothing).
            pocket.DirectionOrientation = 1 if reverse else 0
        part.UpdateObject(pocket)

        explicit_direction = "direction" in args
        flipped = False
        after = self._body_volume_mm3(part, body)
        if (
            before is not None
            and after is not None
            and after >= before
            and not explicit_direction
            and not symmetric
        ):
            # No material removed and the caller did not pin the side: flip
            # and re-verify instead of reporting a false success. An explicit
            # 'direction' is honored as-is and reported honestly below.
            pocket.DirectionOrientation = 0 if reverse else 1
            part.UpdateObject(pocket)
            new_after = self._body_volume_mm3(part, body)
            if new_after is not None and new_after < before:
                after = new_after
                flipped = True
            else:
                # The flip did not help either: restore the requested
                # orientation so the tree reflects the original intent.
                pocket.DirectionOrientation = 1 if reverse else 0
                part.UpdateObject(pocket)
                after = self._body_volume_mm3(part, body)

        self.conn.refresh_display()

        if before is not None and after is not None:
            removed = before - after
            if removed <= 0:
                return (
                    f"FEATURE_NO_EFFECT: pocket '{pocket.Name}' was created in "
                    f"the tree but removed no material"
                    + (" in the requested direction" if explicit_direction
                       else " in either direction")
                    + f" (volume stayed {before:.1f} mm3). Check that the "
                    "profile intersects the solid."
                )
            flip_note = " (direction auto-flipped to reach material)" if flipped else ""
            return (
                f"Pocket '{pocket.Name}' created: {depth} mm deep{flip_note}. "
                f"Removed {removed:.1f} mm3 ({before:.1f} -> {after:.1f})."
            )
        return (
            f"Pocket created: {depth} mm deep. Feature: '{pocket.Name}' "
            "(volume verification unavailable on this installation)."
        )

    def _shaft(self, args: dict[str, Any]) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        sf = part.ShapeFactory

        sketch = self._get_last_sketch(args.get("sketch_name"))
        angle = args.get("angle", 360)

        # V5-6R2020: see _pad - the sketch's owning body must be in-work.
        _force_solid_inwork(part, sketch)
        shaft = sf.AddNewShaft(sketch)
        # V5-6R2020: drive the revolution axis from the sketch's own reference
        # frame (AbsoluteAxis.VDirection); a drawn-line axis raises E_FAIL and
        # wrapping the sketch raises DISP_E_BADTYPE. FirstAngle goes through
        # the parameter-object fallback (direct PUTs fail on factory-returned
        # objects under dynamic dispatch).
        abs_axis = sketch.GeometricElements.Item("AbsoluteAxis")
        vdir = abs_axis.GetItem("VDirection")
        shaft.RevoluteAxis = part.CreateReferenceFromObject(vdir)
        if not _set_prop(shaft, "FirstAngle", angle):
            raise RuntimeError(
                f"Shaft '{shaft.Name}' was created but its angle could not be set to "
                f"{angle} degrees. Delete it with catia_delete_feature before retrying."
            )

        try:
            part.UpdateObject(shaft)
        except Exception:
            part.Update()
        self.conn.refresh_display()
        return f"Shaft (revolution) created: {angle}°. Feature: '{shaft.Name}'"

    def _groove(self, args: dict[str, Any]) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        sf = part.ShapeFactory

        sketch = self._get_last_sketch(args.get("sketch_name"))
        angle = args.get("angle", 360)

        # V5-6R2020: see _pad - the sketch's owning body must be in-work.
        _force_solid_inwork(part, sketch)
        groove = sf.AddNewGroove(sketch)
        # V5-6R2020: revolution axis from the sketch's AbsoluteAxis.VDirection
        # (see _shaft); FirstAngle through the parameter-object fallback.
        abs_axis = sketch.GeometricElements.Item("AbsoluteAxis")
        vdir = abs_axis.GetItem("VDirection")
        groove.RevoluteAxis = part.CreateReferenceFromObject(vdir)
        if not _set_prop(groove, "FirstAngle", angle):
            raise RuntimeError(
                f"Groove '{groove.Name}' was created but its angle could not be set to "
                f"{angle} degrees. Delete it with catia_delete_feature before retrying."
            )

        try:
            part.UpdateObject(groove)
        except Exception:
            part.Update()
        self.conn.refresh_display()
        return f"Groove (revolution cut) created: {angle}°. Feature: '{groove.Name}'"

    def _safe_update(self, part: Any, feature: Any) -> None:
        """Update a feature; if CATIA rejects it, remove the broken feature
        from the tree so a failed attempt does not poison later features."""
        try:
            part.UpdateObject(feature)
        except Exception as e:
            try:
                selection = self.conn.hso
                selection.Clear()
                selection.Add(feature)
                selection.Delete()
            except Exception:
                pass
            raise RuntimeError(
                f"CATIA rejected the feature (update failed) and it was "
                f"removed from the tree: {e}"
            ) from e

    def _topo_reference(self, kind: str, index: int) -> Any:
        """Resolve Face.N / Edge.N on the body's final shape to a Reference.

        References come from the selection's Reference property because
        CreateReferenceFromObject rejects HSO-resolved topology cells
        (field-verified E_INVALIDARG). Indices match catia_list_faces /
        catia_list_edges.
        """
        body = self.conn.get_active_part_body()
        if body.Shapes.Count == 0:
            raise RuntimeError("The active body has no solid shape yet.")
        last_shape = body.Shapes.Item(body.Shapes.Count)
        sel = self.conn.hso
        try:
            sel.Clear()
            sel.Add(last_shape)
            sel.Search(f"Topology.{kind},sel")
            count = sel.Count
            if index < 1 or index > count:
                raise RuntimeError(
                    f"{kind}.{index} is out of range: the final shape exposes "
                    f"{count} {kind.lower()}(s). Use catia_list_faces / "
                    "catia_list_edges to enumerate valid indices."
                )
            return sel.Item(index).Reference
        finally:
            try:
                sel.Clear()
            except Exception:
                pass

    @staticmethod
    def _topo_index(name: str, kind: str) -> int:
        m = re.match(rf"^{kind}\.(\d+)$", name or "")
        if not m:
            raise ValueError(
                f"Expected an indexed name like '{kind}.1' (from "
                f"catia_list_faces / catia_list_edges), got '{name}'."
            )
        return int(m.group(1))

    def _selection_references(
        self,
        kind_label: str,
        *,
        expected_kind: str,
        max_count: int | None = None,
    ) -> list[tuple[str, Any]]:
        """Extract validated (label, Reference) pairs from the HSO selection."""
        sel = self.conn.hso
        count = int(sel.Count)
        if count == 0:
            raise ValueError(
                f"No {kind_label} currently selected in CATIA. "
                "Select one or more elements in the viewport first, or pass an explicit name."
            )
        if max_count is not None and count > max_count:
            raise ValueError(
                f"{kind_label.capitalize()} selection accepts at most {max_count} element(s), "
                f"but {count} are selected. Select exactly one compatible {expected_kind}."
            )
        refs: list[tuple[str, Any]] = []
        for i in range(1, count + 1):
            item = sel.Item(i)
            selected_type = str(getattr(item, "Type", "Unknown"))
            normalized_type = selected_type.strip().lower()
            if "surface" in normalized_type or not normalized_type.endswith(expected_kind):
                raise ValueError(
                    f"Selection.{i} is type '{selected_type}', but {kind_label} require "
                    f"a {expected_kind}. Clear the selection or select a compatible element."
                )
            try:
                label = str(item.Value.Name)
            except Exception:
                label = f"Selection.{i}"
            refs.append((label, item.Reference))
        return refs

    def _fillet(self, args: dict[str, Any]) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        sf = part.ShapeFactory

        radius = args["radius"]
        edge_name = args.get("edge_name")
        extra_refs: list[tuple[str, Any]] = []
        if args.get("use_selection"):
            selected = self._selection_references("edge(s)", expected_kind="edge")
            target = selected[0][1]
            extra_refs = selected[1:]
            scope = ", ".join(label for label, _ in selected)
        elif edge_name:
            target = self._topo_reference("Edge", self._topo_index(edge_name, "Edge"))
            scope = edge_name
        else:
            # Whole-feature fallback: a Reference to the feature fillets its
            # edges with tangency propagation.
            target = part.CreateReferenceFromObject(self._get_last_shape())
            scope = "all edges of the last feature"

        fillet = sf.AddNewSolidEdgeFilletWithConstantRadius(
            target,
            1,       # catTangencyFilletEdgePropagation
            radius,
        )
        applied = [selected[0][0]] if args.get("use_selection") else []
        skipped: list[str] = []
        for label, extra_ref in extra_refs:
            try:
                fillet.AddObjectToFillet(extra_ref)
                applied.append(label)
            except Exception as exc:
                skipped.append(f"{label}: {exc}")

        part.UpdateObject(fillet)
        self.conn.refresh_display()
        if args.get("use_selection"):
            scope = ", ".join(applied)
        result = f"Fillet created: R{radius} mm on {scope}. Feature: '{fillet.Name}'"
        if args.get("use_selection"):
            result += f" Applied: {', '.join(applied)}."
            if skipped:
                result += f" Skipped: {'; '.join(skipped)}."
        return result

    def _chamfer(self, args: dict[str, Any]) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        sf = part.ShapeFactory

        length = args["length"]
        angle = args.get("angle", 45)
        edge_name = args.get("edge_name")
        if args.get("use_selection"):
            selected = self._selection_references("edge", expected_kind="edge", max_count=1)
            target = selected[0][1]
            scope = selected[0][0]
        elif edge_name:
            target = self._topo_reference("Edge", self._topo_index(edge_name, "Edge"))
            scope = edge_name
        else:
            target = part.CreateReferenceFromObject(self._get_last_shape())
            scope = "all edges of the last feature"

        # AddNewChamfer(iObjectToChamfer, iPropagation, iMode, iOrientation,
        #               iLength1, iLength2OrAngle) - 6 parameters.
        chamfer = sf.AddNewChamfer(
            target,
            1,       # catTangencyChamferPropagation
            0,       # catLengthAngleChamfer mode
            0,       # catNoReverseChamfer orientation
            length,
            angle,
        )

        part.UpdateObject(chamfer)
        self.conn.refresh_display()
        return f"Chamfer created: {length} mm at {angle} deg on {scope}. Feature: '{chamfer.Name}'"

    def _hole(self, args: dict[str, Any]) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        sf = part.ShapeFactory

        sketch = self._get_last_sketch(args.get("sketch_name"))
        diameter = args["diameter"]
        depth = args["depth"]

        # V5-6R2020: see _pad - the sketch's owning body must be in-work.
        _force_solid_inwork(part, sketch)
        # AddNewHole takes a support FACE reference; the sketch-positioned
        # form is AddNewHoleFromSketch. Diameter is a read-only Length
        # parameter object whose .Value is assigned.
        hole = sf.AddNewHoleFromSketch(sketch, depth)
        hole.Diameter.Value = diameter
        hole.BottomLimit.Dimension.Value = depth
        hole.BottomType = 0  # catFlatBottom

        reversed_note = ""
        if args.get("reverse", False):
            # Hole.Reverse() (no arguments, "Reverses the hole direction";
            # PartTypeLib / V5Automation help, V5R19) flips the drilling
            # direction. Fail loudly rather than drill the wrong way.
            try:
                hole.Reverse()
            except Exception as error:
                raise RuntimeError(
                    f"Hole '{hole.Name}' was created but CATIA rejected reversing its "
                    f"direction ({error}), so it drills in the default direction. Delete it "
                    "with catia_delete_feature or retry without 'reverse'."
                ) from error
            reversed_note = " Direction reversed."

        hole_type = args.get("type", "simple")
        type_map = {"simple": 0, "tapered": 1, "counterbored": 2, "countersunk": 3}
        type_note = ""
        if hole_type in type_map and hole_type != "simple":
            try:
                hole.Type = type_map[hole_type]
                type_note = (
                    f" Type: {hole_type} (head dimensions keep CATIA "
                    "defaults; adjust in the tree if needed)."
                )
            except Exception:
                type_note = f" Type '{hole_type}' not applied (API rejected it); simple hole created."

        try:
            part.UpdateObject(hole)
        except Exception:
            part.Update()

        if args.get("threaded", False):
            # V5-6R2020: threading a hole that has not materialized yet
            # breaks the rebuild, so apply it AFTER the first update. B30
            # type libraries: CatHoleThreadingMode threaded = 0 (1 = smooth).
            if not _set_prop(hole, "ThreadingMode", 0):
                raise RuntimeError(
                    f"Hole '{hole.Name}' was created but CATIA rejected the threading "
                    "mode, so it is smooth. Retry without 'threaded' or thread it in CATIA."
                )
            try:
                part.Update()
            except Exception as error:
                raise RuntimeError(
                    f"Hole '{hole.Name}' was threaded but the part update failed ({error}). "
                    "Inspect the hole in CATIA before continuing."
                ) from error
            type_note += " Threaded."
        self.conn.refresh_display()
        return (
            f"Hole created: D{diameter} mm, depth {depth} mm. "
            f"Feature: '{hole.Name}'.{reversed_note}{type_note}"
        )

    def _rect_pattern(self, args: dict[str, Any]) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        sf = part.ShapeFactory

        feature = self._get_last_shape(args.get("feature_name"))
        d1_count = args["dir1_count"]
        d1_spacing = args["dir1_spacing"]
        d2_count = args.get("dir2_count", 1)
        d2_spacing = args.get("dir2_spacing", 0)

        # AddNewRectPattern takes 12 parameters. Field-proven on V5R20:
        # topology edge references (Selection.Item(i).Reference) are accepted
        # as direction references, and CATIA rejects two PARALLEL directions,
        # so pass two ADJACENT edges (sharing a corner). Without explicit
        # edges, the origin planes give deterministic X/Y directions.
        dir1_edge = args.get("dir1_edge")
        dir2_edge = args.get("dir2_edge")
        if bool(dir1_edge) != bool(dir2_edge):
            raise ValueError(
                "Pass both 'dir1_edge' and 'dir2_edge' ('Edge.N' from "
                "catia_list_edges, two adjacent edges sharing a corner), "
                "or neither."
            )
        if dir1_edge:
            ref1 = self._topo_reference("Edge", self._topo_index(dir1_edge, "Edge"))
            ref2 = self._topo_reference("Edge", self._topo_index(dir2_edge, "Edge"))
            directions = f"{dir1_edge} -> dir1, {dir2_edge} -> dir2"
        else:
            # Field-proven default on V5R20 (measured 2x2 boss grid): the
            # origin planes give deterministic directions, PlaneYZ -> X
            # and PlaneZX -> Y, through CreateReferenceFromObject.
            planes = self.conn.get_origin_elements()
            ref1 = part.CreateReferenceFromObject(planes["yz"])
            ref2 = part.CreateReferenceFromObject(planes["zx"])
            directions = "origin PlaneYZ -> dir1 (X), PlaneZX -> dir2 (Y)"

        before = self._body_volume_mm3(part, body)
        part.InWorkObject = body
        pattern = sf.AddNewRectPattern(
            feature,
            d1_count, d2_count,
            d1_spacing, d2_spacing,
            1, 1,          # position of the original along dir1/dir2
            ref1, ref2,    # direction references
            False, False,  # reversed dir1/dir2
            0.0,           # rotation angle
        )

        self._safe_update(part, pattern)
        self.conn.refresh_display()
        after = self._body_volume_mm3(part, body)
        effect = ""
        if before is not None and after is not None:
            effect = f" Volume {before:.1f} -> {after:.1f} mm3."
        return (
            f"Rectangular pattern '{pattern.Name}' created: {d1_count}x{d2_count}, "
            f"spacing {d1_spacing}x{d2_spacing} mm, directions: {directions}."
            + effect
        )

    def _mint_axis_reference(self, axis: str, center: list[float]) -> Any:
        """Build a rotation-axis Reference from a GSD line in a throwaway
        donor document.

        Field-proven on V5R20: AddNewCircPattern fails with 0x80020009 when
        the patterned document itself contains GSD geometry, but a Reference
        minted from a line in a separate document is accepted and survives
        closing that document.
        """
        app = self.conn.app
        target_doc = app.ActiveDocument
        target_name = str(target_doc.Name)
        previous_alerts = None
        try:
            previous_alerts = app.DisplayFileAlerts
            app.DisplayFileAlerts = False
        except Exception:
            pass
        donor_doc = app.Documents.Add("Part")
        try:
            donor = donor_doc.Part
            hsf = donor.HybridShapeFactory
            geoset = donor.HybridBodies.Add()
            dx, dy, dz = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}[axis]
            cx, cy, cz = center
            p1 = hsf.AddNewPointCoord(cx - 50 * dx, cy - 50 * dy, cz - 50 * dz)
            geoset.AppendHybridShape(p1)
            p2 = hsf.AddNewPointCoord(cx + 50 * dx, cy + 50 * dy, cz + 50 * dz)
            geoset.AppendHybridShape(p2)
            line = hsf.AddNewLinePtPt(
                donor.CreateReferenceFromObject(p1),
                donor.CreateReferenceFromObject(p2),
            )
            geoset.AppendHybridShape(line)
            donor.Update()
            # Both references are minted from the donor, exactly as the
            # validated recipe does.
            axis_ref = donor.CreateReferenceFromObject(line)
            center_ref = donor.CreateReferenceFromName("")
            return axis_ref, center_ref
        finally:
            try:
                donor_doc.Close()
            except Exception:
                pass
            try:
                target_doc.Activate()
            except Exception:
                pass
            if previous_alerts is not None:
                try:
                    app.DisplayFileAlerts = previous_alerts
                except Exception:
                    pass
            try:
                if str(app.ActiveDocument.Name) != target_name:
                    raise RuntimeError(
                        f"Could not re-activate '{target_name}' after the "
                        "donor round trip; aborting before patterning the "
                        "wrong document."
                    )
            except RuntimeError:
                raise
            except Exception:
                pass

    def _circ_pattern(self, args: dict[str, Any]) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        sf = part.ShapeFactory

        count = int(args["count"])
        if count < 1:
            raise ValueError("count must be at least 1")
        angular_spacing = args.get("angular_spacing")
        if angular_spacing is None:
            angular_spacing = 360.0 / count
        axis = (args.get("axis") or "z").lower()
        if axis not in ("x", "y", "z"):
            raise ValueError("axis must be 'x', 'y' or 'z'")
        center = args.get("center") or [0.0, 0.0, 0.0]
        if len(center) != 3:
            raise ValueError("center must be [x, y, z] in mm")
        # Field-proven precondition: AddNewCircPattern fails with 0x80020009
        # when the patterned document itself contains GSD geometry.
        try:
            geosets = part.HybridBodies.Count
        except Exception:
            geosets = 0
        if geosets:
            raise RuntimeError(
                "catia_circ_pattern cannot run on a part that contains "
                "geometrical sets (GSD geometry): CATIA rejects the pattern "
                "with 0x80020009 in that case. Remove the geometrical sets "
                "or pattern a GSD-free part."
            )
        self._get_last_shape(args.get("feature_name"))  # validate early

        axis_ref, center_ref = self._mint_axis_reference(axis, center)
        # Re-resolve after the donor round trip: the active document changed
        # and came back.
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        sf = part.ShapeFactory
        feature = self._get_last_shape(args.get("feature_name"))

        before = self._body_volume_mm3(part, body)
        part.InWorkObject = body
        # AddNewCircPattern takes 12 parameters; instances around the axis
        # belong in the ANGULAR slot (3rd). Flags as field-validated
        # (4 bosses at radius 40, angles 0/90/180/270 on V5R20).
        pattern = sf.AddNewCircPattern(
            feature,
            1, count,              # radial copies, angular copies
            0.0, angular_spacing,  # radial step, angular step (deg)
            1, 1,                  # position of the original
            center_ref, axis_ref,  # rotation center (from axis line), axis
            False,                 # reversed rotation axis
            0.0,                   # rotation angle
            False,                 # radius aligned
        )

        self._safe_update(part, pattern)
        self.conn.refresh_display()
        after = self._body_volume_mm3(part, body)
        effect = ""
        if before is not None and after is not None:
            effect = f" Volume {before:.1f} -> {after:.1f} mm3."
        return (
            f"Circular pattern '{pattern.Name}' created: {count} instances, "
            f"{angular_spacing} deg spacing around the {axis.upper()} axis "
            f"through {center}." + effect
        )

    def _user_pattern(self, args: dict[str, Any]) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        sf = part.ShapeFactory

        feature = self._get_last_shape(args.get("feature_name"))
        count = int(args["count"])
        if count < 1:
            raise ValueError("count must be at least 1")
        sketch_name = args.get("sketch_name")
        if not sketch_name:
            # Field-proven trap: the last item of body.Sketches is stale right
            # after CloseEdition and resolves to the previous sketch, so the
            # points sketch must be addressed by name.
            raise ValueError(
                "catia_user_pattern requires 'sketch_name': the points sketch "
                "name reported by catia_close_sketch (e.g. 'Sketch.3')."
            )
        sketch = self._get_last_sketch(sketch_name)

        before = self._body_volume_mm3(part, body)
        part.InWorkObject = body
        # Field-proven on V5R20: AddNewUserPattern(shape, n) then
        # AddFeatureToLocatePositions(points sketch). A locating point that
        # coincides with the seed makes the update fail (0x80020009).
        pattern = sf.AddNewUserPattern(feature, count)
        pattern.AddFeatureToLocatePositions(sketch)
        self._safe_update(part, pattern)
        self.conn.refresh_display()
        after = self._body_volume_mm3(part, body)
        effect = ""
        if before is not None and after is not None:
            effect = f" Volume {before:.1f} -> {after:.1f} mm3."
        return (
            f"User pattern '{pattern.Name}' created: {count} instances placed "
            f"on the points of sketch '{sketch.Name}'." + effect
        )

    def _mirror(self, args: dict[str, Any]) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        sf = part.ShapeFactory

        plane_key = args["plane"].lower()
        planes = self.conn.get_origin_elements()
        if plane_key not in planes:
            raise ValueError(f"Unknown plane '{plane_key}'. Use 'xy', 'yz', or 'zx'.")

        mirror_plane = planes[plane_key]
        ref = part.CreateReferenceFromObject(mirror_plane)

        # AddNewMirror takes only the plane reference and mirrors the
        # body's existing shapes; per-feature mirroring is not expressible
        # through this API.
        mirror = sf.AddNewMirror(ref)

        part.UpdateObject(mirror)
        self.conn.refresh_display()
        return (
            f"Mirror created about {plane_key.upper()} plane (mirrors the "
            f"body's shapes). Feature: '{mirror.Name}'"
        )

    def _shell(self, args: dict[str, Any]) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        sf = part.ShapeFactory

        thickness = args["thickness"]
        if args.get("use_selection"):
            selected = self._selection_references("face(s)", expected_kind="face")
            faces = [label for label, _ in selected]
            refs = [ref for _, ref in selected]
        else:
            faces = args.get("faces_to_remove") or []
            if not faces:
                raise ValueError(
                    "catia_shell requires 'faces_to_remove' with at least one "
                    "indexed face name ('Face.N' from catia_list_faces), or "
                    "use_selection=true with faces selected in CATIA."
                )
            refs = [
                self._topo_reference("Face", self._topo_index(f, "Face"))
                for f in faces
            ]
        # AddNewShell(iFaceToRemove, iInternalThickness, iExternalThickness)
        shell = sf.AddNewShell(refs[0], thickness, 0)
        skipped = []
        for extra, ref in zip(faces[1:], refs[1:]):
            try:
                shell.AddFaceToRemove(ref)
            except Exception:
                skipped.append(extra)

        part.UpdateObject(shell)
        self.conn.refresh_display()
        note = f" (could not add: {', '.join(skipped)})" if skipped else ""
        return (
            f"Shell created: {thickness} mm wall, removed "
            f"{len(faces) - len(skipped)} face(s){note}. Feature: '{shell.Name}'"
        )

    def _draft(self, args: dict[str, Any]) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        sf = part.ShapeFactory

        angle = args["angle"]
        if args.get("use_selection"):
            selected = self._selection_references("face", expected_kind="face", max_count=1)
            face_name, face_ref = selected[0]
        else:
            face_name = args.get("face_name")
            if not face_name:
                raise ValueError(
                    "catia_draft requires 'face_name' ('Face.N' from "
                    "catia_list_faces), or use_selection=true with a face selected in CATIA."
                )
            face_ref = self._topo_reference("Face", self._topo_index(face_name, "Face"))

        plane_key = args.get("pulling_direction", "xy").lower()
        planes = self.conn.get_origin_elements()
        neutral = planes.get(plane_key)
        if not neutral:
            raise ValueError(f"Unknown pulling direction plane: {plane_key}")
        neutral_ref = part.CreateReferenceFromObject(neutral)

        # Pulling direction = the selected plane's normal.
        direction = {"xy": (0, 0, 1), "yz": (1, 0, 0), "zx": (0, 1, 0)}[plane_key]
        parting_ref = part.CreateReferenceFromName("")

        # AddNewDraft(iFaceToDraft, iNeutral, iNeutralMode, iParting,
        #             iDirX, iDirY, iDirZ, iMode, iAngle, iMultiselectionMode)
        draft = sf.AddNewDraft(
            face_ref, neutral_ref, 0, parting_ref,
            direction[0], direction[1], direction[2],
            0, angle, 0,
        )

        part.UpdateObject(draft)
        self.conn.refresh_display()
        return f"Draft created: {angle} deg on {face_name}. Feature: '{draft.Name}'"

    def _thickness(self, args: dict[str, Any]) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()
        sf = part.ShapeFactory

        offset = args["offset"]
        if args.get("use_selection"):
            selected = self._selection_references("face", expected_kind="face", max_count=1)
            face_name, face_ref = selected[0]
        else:
            face_name = args.get("face_name")
            if not face_name:
                raise ValueError(
                    "catia_thickness requires 'face_name' ('Face.N' from "
                    "catia_list_faces), or use_selection=true with a face selected in CATIA."
                )
            face_ref = self._topo_reference("Face", self._topo_index(face_name, "Face"))

        # AddNewThickness(iFaceToThicken, iOffset) - 2 parameters.
        thickness = sf.AddNewThickness(face_ref, offset)

        part.UpdateObject(thickness)
        self.conn.refresh_display()
        return f"Thickness added: {offset} mm on {face_name}. Feature: '{thickness.Name}'"

    def _split_solid(self, args: dict[str, Any]) -> str:
        """Split the active solid body with an origin plane or GSD surface."""
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        sf = part.ShapeFactory

        element_name = args["splitting_element"]
        keep_side = args.get("keep_side", "positive")
        # CatSplitSide enum: catPositiveSide = 0, catNegativeSide = 1 (side KEPT).
        side_map = {"positive": 0, "negative": 1}
        if keep_side not in side_map:
            raise ValueError(
                f"keep_side must be 'positive' or 'negative', got '{keep_side}'"
            )

        element = self._find_splitting_element(part, element_name)
        ref = part.CreateReferenceFromObject(element)

        # ShapeFactory targets InWorkObject; switch off Geometrical Set if needed.
        part.InWorkObject = self.conn.get_active_part_body()
        split = sf.AddNewSplit(ref, side_map[keep_side])
        part.UpdateObject(split)
        self.conn.refresh_display()
        return (
            f"Split created: solid split by '{element_name}', "
            f"kept {keep_side} side. Feature: '{split.Name}'"
        )

    def _find_splitting_element(self, part: Any, name: str) -> Any:
        """Find an origin plane alias ('xy'/'yz'/'zx') or hybrid shape by name."""
        key = name.strip().lower()
        plane_map = {"xy": "PlaneXY", "yz": "PlaneYZ", "zx": "PlaneZX"}
        if key in plane_map:
            return getattr(part.OriginElements, plane_map[key])

        def iter_geosets(hbs: Any):
            for i in range(1, hbs.Count + 1):
                hb = hbs.Item(i)
                yield hb
                try:
                    yield from iter_geosets(hb.HybridBodies)
                except Exception:
                    pass

        for hb in iter_geosets(part.HybridBodies):
            try:
                return hb.HybridShapes.Item(name)
            except Exception:
                pass

        raise RuntimeError(
            f"Element '{name}' not found. Use a plane/surface name from "
            "catia_gsd_list_elements, or an origin plane ('xy', 'yz', 'zx')."
        )

    def _delete_feature(self, args: dict[str, Any]) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        target = args["feature_name"]
        feature = None
        bodies = part.Bodies
        for b in range(1, bodies.Count + 1):
            shapes = bodies.Item(b).Shapes
            for i in range(1, shapes.Count + 1):
                shape = shapes.Item(i)
                if str(shape.Name) == target:
                    feature = shape
                    break
            if feature is not None:
                break
        if feature is None:
            raise RuntimeError(
                f"No feature named '{target}' in any body of the active part. "
                "Use catia_list_features to see names."
            )
        sel = self.conn.hso
        try:
            sel.Clear()
            sel.Add(feature)
            sel.Delete()
        finally:
            try:
                sel.Clear()
            except Exception:
                pass
        try:
            part.Update()
        except Exception as e:
            self.conn.refresh_display()
            return (
                f"Feature '{target}' deleted, but the part update failed "
                f"afterwards ({e}): features that depended on it are now "
                "in error. Fix or delete them too."
            )
        self.conn.refresh_display()
        return f"Feature '{target}' deleted."

    def _list_features(self) -> str:
        self.conn.ensure_connected()
        body = self.conn.get_active_part_body()
        shapes = body.Shapes

        features = []
        for i in range(1, shapes.Count + 1):
            shape = shapes.Item(i)
            features.append({
                "index": i,
                "name": shape.Name,
                "type": shape.Type if hasattr(shape, "Type") else "unknown",
            })

        if not features:
            return "No features in the active body"
        return json.dumps(features, indent=2)

    def _list_faces(self, body_name: str | None = None) -> str:
        self.conn.ensure_connected()
        if body_name:
            part = self.conn.get_active_part()
            bodies = part.Bodies
            try:
                body = bodies.Item(body_name)
            except Exception:
                names = ", ".join(str(bodies.Item(i).Name) for i in range(1, bodies.Count + 1))
                raise RuntimeError(
                    f"No body named '{body_name}'. Top-level bodies: {names or 'none'}."
                )
        else:
            body = self.conn.get_active_part_body()

        faces = []
        try:
            if body.Shapes.Count == 0:
                return "No solid shape in the active body yet"
            last_shape = body.Shapes.Item(body.Shapes.Count)
            sel = self.conn.hso
            try:
                sel.Clear()
                sel.Add(last_shape)
                sel.Search("Topology.Face,sel")
                for i in range(1, sel.Count + 1):
                    faces.append({"index": i, "name": f"Face.{i}"})
            finally:
                try:
                    sel.Clear()
                except Exception:
                    pass
        except Exception as e:
            return f"Could not enumerate faces: {e}"

        if not faces:
            return "No faces found on the final shape"
        return json.dumps(faces, indent=2)

    def _list_edges(self) -> str:
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        body = self.conn.get_active_part_body()

        # Get edges from the last shape
        last_shape = self._get_last_shape()
        edges = []
        try:
            # Access boundary representation
            sel = self.conn.hso
            try:
                sel.Clear()
                sel.Add(last_shape)
                sel.Search("Topology.Edge,sel")
                for i in range(1, sel.Count + 1):
                    # Canonical indexed name accepted by catia_measure_distance,
                    # catia_fillet and catia_chamfer. Raw HSO names are long
                    # and unusable in searches.
                    edges.append({"index": i, "name": f"Edge.{i}"})
            finally:
                try:
                    sel.Clear()
                except Exception:
                    pass
        except Exception as e:
            return f"Could not enumerate edges: {e}. Use CATIA selection to identify edge names."

        if not edges:
            return "No edges found on the last feature"
        return json.dumps(edges, indent=2)

    # ── Body management & Boolean operations ──────────────────────────

    def _find_body_by_name(self, part: Any, body_name: str, *, role: str = "Body") -> Any:
        """Resolve a Part Design Body by name from ``part.Bodies``."""
        bodies = part.Bodies
        for i in range(1, bodies.Count + 1):
            body = bodies.Item(i)
            if body.Name == body_name:
                return body
        available = ", ".join(str(bodies.Item(i).Name) for i in range(1, bodies.Count + 1))
        raise RuntimeError(
            f"{role} '{body_name}' not found. Available Part Design bodies: {available or 'none'}."
        )

    def _resolve_boolean_bodies(self, args: dict[str, Any]) -> tuple[Any, Any]:
        """Resolve (target_body, reference_body) for a Boolean operation."""
        part = self.conn.get_active_part()
        reference_body = self._find_body_by_name(
            part, args["body_name"], role="Reference body"
        )
        if args.get("target_body"):
            target_body = self._find_body_by_name(
                part, args["target_body"], role="Target body"
            )
        else:
            target_body = self.conn.get_active_part_body()

        if target_body.Name == reference_body.Name:
            raise RuntimeError(
                "Target body and reference body must be different. "
                "A Boolean operation requires two separate bodies."
            )
        return target_body, reference_body

    def _boolean_op(self, args: dict[str, Any], method_name: str, op_label: str) -> str:
        """Execute a ShapeFactory Boolean operation after setting target InWorkObject."""
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        sf = part.ShapeFactory

        target_body, reference_body = self._resolve_boolean_bodies(args)
        part.InWorkObject = target_body

        feature = getattr(sf, method_name)(reference_body)
        part.UpdateObject(feature)
        self.conn.refresh_display()
        return (
            f"Boolean {op_label} created: '{feature.Name}' "
            f"({reference_body.Name} {op_label.lower()} into {target_body.Name})."
        )

    def _create_body(self, args: dict[str, Any]) -> str:
        """Create a new Part Design Body and make it the active InWorkObject."""
        self.conn.ensure_connected()
        part = self.conn.get_active_part()

        new_body = part.Bodies.Add()
        if args.get("name"):
            new_body.Name = args["name"]

        part.InWorkObject = new_body
        part.UpdateObject(new_body)
        self.conn.refresh_display()
        return (
            f"Part Design Body created: '{new_body.Name}'. "
            f"Active InWorkObject set to '{new_body.Name}'."
        )

    def _set_active_body(self, args: dict[str, Any]) -> str:
        """Set the active InWorkObject to an existing Part Design Body by name."""
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        target = self._find_body_by_name(part, args["body_name"], role="Body")

        part.InWorkObject = target
        self.conn.refresh_display()
        return f"Active InWorkObject set to Part Design Body '{target.Name}'."

    def _list_bodies(self) -> str:
        """List all Part Design Bodies with feature counts and active status."""
        self.conn.ensure_connected()
        part = self.conn.get_active_part()
        bodies = part.Bodies

        active_body = resolve_in_work_body(part)
        active_name = getattr(active_body, "Name", None) if active_body is not None else None

        result = []
        for i in range(1, bodies.Count + 1):
            b = bodies.Item(i)
            result.append({
                "index": i,
                "name": b.Name,
                "feature_count": b.Shapes.Count,
                "active": active_name is not None and b.Name == active_name,
            })

        return json.dumps(result, indent=2)
