"""Orient each connected solid shell consistently without changing CGM face ranges."""

from collections import defaultdict


def orient_shells(mesh):
    # CGM returns independent vertex arrays for each face. Match coincident
    # seam endpoints for traversal only, keeping the original coordinates.
    vertices = mesh["vertices"]
    keys = [tuple(round(x, 8) for x in point) for point in vertices]
    triangles = mesh["triangles"]
    edges = defaultdict(list)
    neighbors = defaultdict(list)
    for index, triangle in enumerate(triangles):
        a, b, c = (keys[i] for i in triangle)
        for u, v in ((a, b), (b, c), (c, a)):
            if u != v:
                edges[min(u, v), max(u, v)].append((index, u < v))

    for pair in edges.values():
        if len(pair) != 2:
            raise ValueError("Solid mesh has an open or non-manifold edge")
        (i, first), (j, second) = pair
        neighbors[i].append((j, first == second))
        neighbors[j].append((i, first == second))

    flips = {}
    for seed in range(len(triangles)):
        if seed in flips:
            continue
        flips[seed] = False
        stack = [seed]
        shell = []
        while stack:
            i = stack.pop()
            shell.append(i)
            for j, reverse in neighbors[i]:
                expected = flips[i] ^ reverse
                if j not in flips:
                    flips[j] = expected
                    stack.append(j)
                elif flips[j] != expected:
                    raise ValueError("Conflicting triangle orientation")

        # Choose an outward winding for each shell independently
        # via the sign of the integrated oriented surface (translation invariant).
        origin = vertices[triangles[seed][0]]
        orientation = 0.0
        for i in shell:
            a, b, c = ([x - y for x, y in zip(vertices[k], origin)] for k in triangles[i])
            term = sum(a[k] * (b[k - 2] * c[k - 1] - b[k - 1] * c[k - 2]) for k in range(3))
            orientation += -term if flips[i] else term
        for i in shell:
            if flips[i] ^ (orientation < 0):
                triangles[i].reverse()
