"""MCP facade for the bundled Point and mesh CAA implementation."""

from copy import deepcopy

from catia_mcp.caa_client import MESH_METHOD, MESH_SCHEMA, METHOD, SCHEMA, create_point, read_mesh


class CaaTools:
    def __init__(self, connection):
        self.conn = connection

    def get_tool_definitions(self):
        return [
            {
                "name": MESH_METHOD,
                "description": (
                    "Read a saved active CATPart root solid body by body_name, or a direct "
                    "surface feature by Geometrical Set body_name and feature_name. "
                    "Absolute mm vertices, zero-based triangles, per-face triangle ranges. "
                    "Use a larger sag_mm for coarser output. Max 4096 triangles, no truncation."
                ),
                "inputSchema": deepcopy(MESH_SCHEMA),
            },
            {
                "name": METHOD,
                "description": (
                    "Create one parameterized coordinate point in an already saved CATPart's unique, "
                    "public ordinary root Geometrical Set. Millimeters, Part absolute coordinates. "
                    "Requires one existing CNEXT with the requested PID and a hash-matched B30 runtime. "
                    "Read-only preview defaults true; execution requires a two-step agent confirmation and the "
                    "matching five-minute, one-time plan/state token. Adds three length parameters and one "
                    "point; Update and native coordinate/name/membership readback. Never saves, deletes, "
                    "opens or closes documents. Never retry an uncertain write. Limits: 128 root bodies, "
                    "256 direct members, +/-1000000 mm. State fingerprint compares member names/types "
                    "and cannot detect same-name/same-type replacement."
                ),
                "inputSchema": deepcopy(SCHEMA),
            }
        ]

    def execute(self, name, arguments):
        if name == MESH_METHOD:
            return read_mesh(self.conn, arguments)
        if name != METHOD:
            raise ValueError("Unknown CAA tool")
        return create_point(self.conn, arguments)
