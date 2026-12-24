"""Topology enumeration and bounding-box geometry helpers.

Topology cells (Face.N / Edge.N / Vertex.N) are enumerated on the Part Design
body itself, not on its last feature. Searching ``Topology.Face,sel`` with the
last shape selected only returns the cells that feature owns: on a pad alone
that is the whole solid, but after a fillet or a pocket it is just the fillet
face or the pocket walls (field-observed on V5R20: a filleted, pocketed box
reported 1 face and 0 vertices, while the body itself reports 8 faces,
23 edges and 14 vertices).

A body-level search also returns the wire cells of the sketches the body
owns (selection Type ``...MonoDimFeatEdge`` / ``...MonoDimFeatVertex``,
next to ``...TriDimFeat...`` for the solid): a plain 50x30x10 pad reported
16 edges and 12 vertices. ``solid_only`` keeps the solid's cells only, by a
positive match on the selection Type, and raises on a Type it does not know:
a wrongly kept or dropped cell would shift every later index.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

Vec = tuple[float, float, float]


# Selection types of the solid's own cells and of the wire and surface cells
# next to them, as listed in the V5R20 automation help (MecModInterfaces).
# Faces carry no dimension in their type name.
_SOLID_CELL_TYPES = {
    "Face": {"Face", "PlanarFace", "CylindricalFace"},
    "Edge": {"TriDimFeatEdge", "RectilinearTriDimFeatEdge"},
    "Vertex": {"TriDimFeatVertexOrBiDimFeatVertex"},
}
_OTHER_CELL_TYPES = {
    "Face": set(),
    "Edge": {
        "BiDimFeatEdge",
        "RectilinearBiDimFeatEdge",
        "MonoDimFeatEdge",
        "RectilinearMonoDimFeatEdge",
    },
    "Vertex": {
        "NotWireBoundaryMonoDimFeatVertex",
        "ZeroDimFeatVertexOrWireBoundaryMonoDimFeatVertex",
    },
}


def _is_solid_cell(item: Any, kind: str, index: int) -> bool:
    """True for a cell of the solid, False for a known wire or surface cell.
    Raises when the type cannot be read or is unknown."""
    try:
        cell_type = str(item.Type)
    except Exception as e:
        raise RuntimeError(
            f"Cannot enumerate {kind.lower()}s: CATIA did not return the type of "
            f"selected cell {index} ({e}), so {kind}.N indices would be unreliable."
        ) from e
    if cell_type in _SOLID_CELL_TYPES[kind]:
        return True
    if cell_type in _OTHER_CELL_TYPES[kind]:
        return False
    raise RuntimeError(
        f"Cannot enumerate {kind.lower()}s: selected cell {index} has the unknown "
        f"type '{cell_type}', so {kind}.N indices would be unreliable. Please "
        "report this type together with your CATIA release."
    )


def topology_references(
    sel: Any, owner: Any, kind: str, solid_only: bool = False
) -> list[Any]:
    """Return the References of every ``kind`` cell (Face, Edge, Vertex) of
    ``owner`` (a body, sketch or feature), in selection order. With
    ``solid_only``, wire and surface cells (sketch edges and points) are
    skipped and an unknown cell type raises. The selection is cleared before
    and after."""
    try:
        sel.Clear()
        sel.Add(owner)
        sel.Search(f"Topology.{kind},sel")
        refs = []
        for i in range(1, sel.Count + 1):
            item = sel.Item(i)
            if solid_only and not _is_solid_cell(item, kind, i):
                continue
            refs.append(item.Reference)
        return refs
    finally:
        try:
            sel.Clear()
        except Exception:
            pass


# --- vector helpers ---------------------------------------------------------

def _sub(a: Sequence[float], b: Sequence[float]) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Sequence[float], b: Sequence[float]) -> Vec:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(a: Sequence[float]) -> float:
    return math.sqrt(_dot(a, a))


def _unit(a: Sequence[float]) -> Vec | None:
    n = _norm(a)
    if n < 1e-12:
        return None
    return (a[0] / n, a[1] / n, a[2] / n)


def is_circular(center: Sequence[float], points: Sequence[Sequence[float]], tol: float = 1e-4) -> bool:
    """True when every point sits at the same distance from ``center``."""
    radii = [_norm(_sub(p, center)) for p in points]
    r = radii[0]
    if r < 1e-9:
        return False
    return all(abs(x - r) <= tol * max(1.0, r) for x in radii)


def circle_extremes(
    center: Sequence[float],
    normal: Sequence[float] | None,
    start: Sequence[float],
    mid: Sequence[float],
    end: Sequence[float],
) -> list[Vec] | None:
    """Axis-aligned extreme points of a circle or circular arc.

    The arc runs from ``start`` through ``mid`` to ``end`` (as returned by
    Measurable.GetPointsOnCurve); ``start == end`` means a full circle.
    ``normal`` is the circle's plane normal (Measurable.GetDirection); when
    missing it is derived from start/mid. Returns the candidate points
    (the axis extremes of the full circle that lie on the arc, plus the
    arc ends), or None when the circle plane cannot be determined.
    """
    u_raw = _sub(start, center)
    r = _norm(u_raw)
    if r < 1e-9:
        return None
    u = _unit(u_raw)
    assert u is not None
    n = _unit(normal) if normal is not None else None
    if n is not None and abs(_dot(n, u)) > 1e-3:
        n = None  # not perpendicular to the radius: unusable
    if n is None:
        n = _unit(_cross(u_raw, _sub(mid, center)))
        if n is None:
            return None
    v = _cross(n, u)

    def angle(p: Sequence[float]) -> float:
        d = _sub(p, center)
        return math.atan2(_dot(d, v), _dot(d, u)) % (2 * math.pi)

    full = _norm(_sub(end, start)) <= 1e-6 * max(1.0, r)
    if full:
        sweep = 2 * math.pi
    else:
        a_mid, a_end = angle(mid), angle(end)
        if a_mid < a_end:
            sweep = a_end
        else:  # the arc runs the other way round the normal
            v = (-v[0], -v[1], -v[2])
            sweep = 2 * math.pi - a_end

    points: list[Vec] = [
        (float(start[0]), float(start[1]), float(start[2])),
        (float(end[0]), float(end[1]), float(end[2])),
    ]
    for axis in range(3):
        cu, cv = u[axis], v[axis]  # components of the axis unit vector
        if math.hypot(cu, cv) < 1e-12:
            continue  # axis along the normal: the circle is flat in it
        t0 = math.atan2(cv, cu) % (2 * math.pi)
        for t in (t0, (t0 + math.pi) % (2 * math.pi)):
            if t <= sweep + 1e-9:
                c, s = math.cos(t), math.sin(t)
                points.append(
                    (
                        center[0] + r * (c * u[0] + s * v[0]),
                        center[1] + r * (c * u[1] + s * v[1]),
                        center[2] + r * (c * u[2] + s * v[2]),
                    )
                )
    return points


def box_of(points: Sequence[Sequence[float]]) -> tuple[Vec, Vec]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    zs = [p[2] for p in points]
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def sig(x: float, digits: int = 6) -> float:
    """Round to ``digits`` significant digits, so small inertia terms
    (1e-6 kg.m2 on a hand-sized part) are not rounded away to 0."""
    if x == 0 or not math.isfinite(x):
        return x
    return round(x, -int(math.floor(math.log10(abs(x)))) + digits - 1)
