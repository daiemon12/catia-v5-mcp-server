import pytest

from catia_mcp.caa.mesh import orient_shells


def test_solid_shell_with_a_reversed_face_and_split_vertices():
    mesh = {
        "vertices": [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [0, 0, 0]],
        "triangles": [[4, 1, 2], [0, 1, 3], [0, 3, 2], [1, 2, 3]],
    }
    orient_shells(mesh)
    assert mesh["triangles"] == [[2, 1, 4], [0, 1, 3], [0, 3, 2], [1, 2, 3]]


def test_open_solid_rejected():
    with pytest.raises(ValueError, match="open"):
        orient_shells({"vertices": [[0, 0, 0], [1, 0, 0], [0, 1, 0]], "triangles": [[0, 1, 2]]})
