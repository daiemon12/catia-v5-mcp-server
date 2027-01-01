"""Effect check of material-removing features (#29).

The tool never deletes: it reports OK, FEATURE_NO_EFFECT or
WRONG_GEOMETRY_EFFECT with the volumes, and the feature stays in the tree.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from catia_mcp.effects import (
    FEATURE_NO_EFFECT,
    OK,
    WRONG_GEOMETRY_EFFECT,
    classify_removal,
    removal_result,
)
from catia_mcp.server import structured_result
from catia_mcp.tools.part_design import PartDesignTools

# --- classification ---------------------------------------------------------


@pytest.mark.parametrize(
    ("before", "after", "code"),
    [
        (1000.0, 900.0, OK),
        (1000.0, 1000.0, FEATURE_NO_EFFECT),
        (1000.0, 1000.0 + 1e-6, FEATURE_NO_EFFECT),  # floating-point noise
        (1000.0, 999.99, OK),  # a tiny cut still counts
        (1000.0, 1100.0, WRONG_GEOMETRY_EFFECT),
        (1000.0, 0.0, OK),  # removing everything is allowed by default
        (0.0, 0.0, FEATURE_NO_EFFECT),
    ],
)
def test_classify_removal(before, after, code):
    assert classify_removal(before, after) == code


def test_classify_removal_can_forbid_an_empty_body():
    assert classify_removal(1000.0, 0.0, allow_empty=False) == WRONG_GEOMETRY_EFFECT
    assert classify_removal(1000.0, 400.0, allow_empty=False) == OK


@pytest.mark.parametrize(("before", "after"), [(None, 900.0), (1000.0, None), (None, None)])
def test_classify_removal_unknown_volume(before, after):
    assert classify_removal(before, after) is None


def result(before, after, **kwargs):
    return removal_result(
        tool="catia_pocket",
        label="Pocket",
        feature_name="Pocket.1",
        body_name="PartBody",
        before=before,
        after=after,
        summary="Pocket 'Pocket.1' created.",
        hint="Check the profile.",
        **kwargs,
    )


def test_ok_result_carries_volumes():
    r = result(1000.0, 900.0)
    assert r["ok"] is True and r["code"] == OK
    assert r["effects"] == {
        "modified": True,
        "body": "PartBody",
        "volume_before_mm3": 1000.0,
        "volume_after_mm3": 900.0,
        "volume_delta_mm3": -100.0,
        "effect_check": "verified",
    }
    assert r["data"]["feature"] == "Pocket.1"
    assert "Removed 100.0 mm3" in r["message"]
    assert structured_result(r).isError is False


@pytest.mark.parametrize(
    ("after", "code", "phrase"),
    [
        (1000.0, FEATURE_NO_EFFECT, "removed no material"),
        (1100.0, WRONG_GEOMETRY_EFFECT, "added 100.0 mm3"),
    ],
)
def test_failed_effect_is_an_error_and_keeps_the_feature(after, code, phrase):
    r = result(1000.0, after)
    assert r["ok"] is False and r["code"] == code
    assert r["effects"]["modified"] is True
    assert r["effects"]["volume_after_mm3"] == after
    assert phrase in r["message"] and "Check the profile." in r["message"]
    assert "catia_delete_feature" in r["recovery"]["next_actions"][0]
    assert structured_result(r).isError is True


def test_empty_body_message_when_forbidden():
    r = result(1000.0, 0.0, allow_empty=False)
    assert r["code"] == WRONG_GEOMETRY_EFFECT
    assert "removed the whole solid" in r["message"]


def test_unverified_result_is_a_success_with_warning():
    r = result(None, 900.0)
    assert r["ok"] is True and r["code"] == OK
    assert r["effects"]["effect_check"] == "unverified"
    assert r["effects"]["volume_delta_mm3"] is None
    assert r["warnings"] and "unverified" in r["warnings"][0]
    assert structured_result(r).isError is False


# --- tool fixtures ----------------------------------------------------------


class Feature:
    def __init__(self, name: str) -> None:
        self.Name = name
        self.DirectionOrientation = 0
        self.IsSymmetric = False
        self.reverse_calls = 0
        self.Diameter = SimpleNamespace(Value=0)
        self.BottomLimit = SimpleNamespace(Dimension=SimpleNamespace(Value=10))
        self.BottomType = None
        self.FirstAngle = SimpleNamespace(Value=0)
        self.RevoluteAxis = None

    def Reverse(self):
        self.reverse_calls += 1


def make_tools(feature: Feature, volume):
    """``volume(feature)`` gives the body volume after the feature exists."""
    body = SimpleNamespace(Name="PartBody", Shapes=SimpleNamespace(Count=1))
    other = SimpleNamespace(Name="Body.2")
    state = {"created": False}

    def create(*_args):
        state["created"] = True
        return feature

    abs_axis = SimpleNamespace(GetItem=lambda name: "vdir")
    sketch = SimpleNamespace(
        Parent=SimpleNamespace(Name="Sketches", Parent=body),
        GeometricElements=SimpleNamespace(Item=lambda name: abs_axis),
    )
    part = SimpleNamespace(
        ShapeFactory=SimpleNamespace(
            AddNewPocket=create,
            AddNewHoleFromSketch=create,
            AddNewGroove=create,
            AddNewSplit=create,
        ),
        MainBody=body,
        InWorkObject=other,
        UpdateObject=lambda obj: None,
        Update=lambda: None,
        CreateReferenceFromObject=lambda obj: ("ref", obj),
        OriginElements=SimpleNamespace(PlaneXY="xy", PlaneYZ="yz", PlaneZX="zx"),
    )
    conn = SimpleNamespace(
        ensure_connected=lambda: None,
        get_active_part=lambda: part,
        # The body in work, as the real connection resolves it.
        get_active_part_body=lambda: part.InWorkObject,
        refresh_display=lambda: None,
    )
    tools = PartDesignTools(conn)
    tools._get_last_sketch = lambda name=None: sketch
    tools._find_splitting_element = lambda part, name: name
    measured = []

    def body_volume(_part, measured_body):
        measured.append(measured_body)
        return volume(feature) if state["created"] else 1000.0

    tools._body_volume_mm3 = body_volume
    return tools, body, measured


# --- catia_pocket -----------------------------------------------------------


def pocket_cuts_when(orientation):
    return lambda f: 900.0 if f.DirectionOrientation == orientation else 1000.0


def test_pocket_cut_is_ok_and_measures_the_body_in_work():
    pocket = Feature("Pocket.1")
    tools, body, measured = make_tools(pocket, pocket_cuts_when(0))
    r = tools.execute("catia_pocket", {"depth": 5})
    assert r["code"] == OK and r["data"]["flipped"] is False
    assert r["effects"]["volume_delta_mm3"] == -100.0
    # Measured after _force_solid_inwork made the sketch's body in work.
    assert measured and all(m is body for m in measured)


def test_pocket_flips_once_when_nothing_was_removed():
    pocket = Feature("Pocket.1")
    tools, *_ = make_tools(pocket, pocket_cuts_when(1))
    r = tools.execute("catia_pocket", {"depth": 5})
    assert r["code"] == OK and r["data"]["flipped"] is True
    assert pocket.DirectionOrientation == 1
    assert "auto-flipped" in r["message"]


def test_pocket_restores_direction_when_flip_does_not_help():
    pocket = Feature("Pocket.1")
    tools, *_ = make_tools(pocket, lambda f: 1000.0)
    r = tools.execute("catia_pocket", {"depth": 5})
    assert r["code"] == FEATURE_NO_EFFECT and r["ok"] is False
    assert pocket.DirectionOrientation == 0
    assert "either direction" in r["message"]


def test_pocket_honors_explicit_direction():
    pocket = Feature("Pocket.1")
    tools, *_ = make_tools(pocket, pocket_cuts_when(0))
    r = tools.execute("catia_pocket", {"depth": 5, "direction": "reverse"})
    assert r["code"] == FEATURE_NO_EFFECT
    assert pocket.DirectionOrientation == 1  # not flipped back to 0
    assert "other 'direction'" in r["message"]


def test_pocket_that_adds_material_is_a_wrong_effect():
    pocket = Feature("Pocket.1")
    tools, *_ = make_tools(pocket, lambda f: 1200.0)
    r = tools.execute("catia_pocket", {"depth": 5, "direction": "normal"})
    assert r["code"] == WRONG_GEOMETRY_EFFECT


def test_pocket_unverified_does_not_flip():
    pocket = Feature("Pocket.1")
    tools, *_ = make_tools(pocket, lambda f: None)
    r = tools.execute("catia_pocket", {"depth": 5})
    assert r["ok"] is True and r["effects"]["effect_check"] == "unverified"
    assert pocket.DirectionOrientation == 0


# --- catia_hole -------------------------------------------------------------


def hole_drills_when_reversed(times):
    return lambda f: 950.0 if f.reverse_calls % 2 == times else 1000.0


def test_hole_reverses_once_when_nothing_was_removed():
    hole = Feature("Hole.1")
    tools, *_ = make_tools(hole, hole_drills_when_reversed(1))
    r = tools.execute("catia_hole", {"diameter": 8, "depth": 20})
    assert r["code"] == OK and r["data"]["flipped"] is True
    assert hole.reverse_calls == 1
    assert "auto-reversed" in r["message"]


def test_hole_restores_direction_when_reversing_does_not_help():
    hole = Feature("Hole.1")
    tools, *_ = make_tools(hole, lambda f: 1000.0)
    r = tools.execute("catia_hole", {"diameter": 8, "depth": 20})
    assert r["code"] == FEATURE_NO_EFFECT
    assert hole.reverse_calls == 2  # reversed, then restored


@pytest.mark.parametrize(("reverse", "calls", "retry"), [(False, 0, "true"), (True, 1, "false")])
def test_hole_honors_explicit_reverse(reverse, calls, retry):
    hole = Feature("Hole.1")
    tools, *_ = make_tools(hole, lambda f: 1000.0)
    r = tools.execute("catia_hole", {"diameter": 8, "depth": 20, "reverse": reverse})
    assert r["code"] == FEATURE_NO_EFFECT
    assert hole.reverse_calls == calls
    assert f"reverse={retry}" in r["message"]


# --- catia_groove -----------------------------------------------------------


def test_groove_cut_is_ok():
    groove = Feature("Groove.1")
    tools, *_ = make_tools(groove, lambda f: 700.0)
    r = tools.execute("catia_groove", {})
    assert r["code"] == OK and r["effects"]["volume_delta_mm3"] == -300.0


def test_groove_without_effect_is_an_error():
    groove = Feature("Groove.1")
    tools, *_ = make_tools(groove, lambda f: 1000.0)
    r = tools.execute("catia_groove", {"angle": 90})
    assert r["code"] == FEATURE_NO_EFFECT and r["effects"]["modified"] is True


# --- catia_split_solid ------------------------------------------------------


@pytest.mark.parametrize(
    ("after", "code"),
    [(400.0, OK), (1000.0, FEATURE_NO_EFFECT), (0.0, WRONG_GEOMETRY_EFFECT)],
)
def test_split_effect(after, code):
    split = Feature("Split.1")
    tools, *_ = make_tools(split, lambda f: after)
    r = tools.execute("catia_split_solid", {"splitting_element": "yz"})
    assert r["code"] == code
    if code != OK:
        assert "keep_side='negative'" in r["message"]
