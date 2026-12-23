"""Volume-based effect check for features that remove material (#29).

A tool never deletes the feature it created. It measures the body before and
after, reports one of three outcomes, and leaves the feature in the tree so
the agent can fix it or remove it with catia_delete_feature:

- ``OK``: the body lost material as intended;
- ``FEATURE_NO_EFFECT``: the volume did not change;
- ``WRONG_GEOMETRY_EFFECT``: the body gained material, or (where the tool
  forbids it) lost all of it.

If a volume cannot be measured, the result stays a success and carries an
"unverified" warning: a missing measurement is no evidence of a wrong result.
"""

from __future__ import annotations

from typing import Any

from catia_mcp.results import operation_result

OK = "OK"
FEATURE_NO_EFFECT = "FEATURE_NO_EFFECT"
WRONG_GEOMETRY_EFFECT = "WRONG_GEOMETRY_EFFECT"

# Measurable volumes are exact to far below these values; the tolerance only
# absorbs floating-point noise, so a tiny hole in a large part still counts.
ABS_TOLERANCE_MM3 = 1e-3
REL_TOLERANCE = 1e-9

UNVERIFIED_WARNING = (
    "Volume effect unverified: the body volume could not be measured on this "
    "installation, so the feature's effect was not checked."
)


def volume_tolerance(before: float, after: float) -> float:
    return max(ABS_TOLERANCE_MM3, REL_TOLERANCE * max(abs(before), abs(after)))


def classify_removal(
    before: float | None, after: float | None, *, allow_empty: bool = True
) -> str | None:
    """Classify a material-removing feature by its volume change.

    Returns None when either volume is unknown. With ``allow_empty=False`` a
    feature that leaves no material at all is a wrong effect (a split that
    kept the empty side).
    """
    if before is None or after is None:
        return None
    tolerance = volume_tolerance(before, after)
    delta = after - before
    if abs(delta) <= tolerance:
        return FEATURE_NO_EFFECT
    if delta > 0:
        return WRONG_GEOMETRY_EFFECT
    if not allow_empty and after <= tolerance:
        return WRONG_GEOMETRY_EFFECT
    return OK


def removal_result(
    *,
    tool: str,
    label: str,
    feature_name: str,
    body_name: str | None,
    before: float | None,
    after: float | None,
    summary: str,
    hint: str,
    allow_empty: bool = True,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the structured result of a material-removing feature.

    ``summary`` describes the created feature; ``hint`` tells the agent what
    to check when the feature did not remove material as intended.
    """
    code = classify_removal(before, after, allow_empty=allow_empty)
    result_data = {"feature": feature_name, **(data or {})}
    effects: dict[str, Any] = {
        "body": body_name,
        "volume_before_mm3": None if before is None else round(before, 3),
        "volume_after_mm3": None if after is None else round(after, 3),
        "volume_delta_mm3": None,
        "effect_check": "unverified" if code is None else "verified",
    }
    if code is None:
        return operation_result(
            tool=tool,
            ok=True,
            code=OK,
            message=f"{summary} Volume effect unverified.",
            data=result_data,
            modified=True,
            warnings=[UNVERIFIED_WARNING],
            effects=effects,
        )

    assert before is not None and after is not None
    delta = after - before
    effects["volume_delta_mm3"] = round(delta, 3)
    volumes = f"{before:.1f} -> {after:.1f} mm3"
    if code == OK:
        return operation_result(
            tool=tool,
            ok=True,
            code=OK,
            message=f"{summary} Removed {-delta:.1f} mm3 ({volumes}).",
            data=result_data,
            modified=True,
            effects=effects,
        )

    if code == FEATURE_NO_EFFECT:
        what = f"removed no material (volume stayed {before:.1f} mm3)"
    elif delta > 0:
        what = f"added {delta:.1f} mm3 instead of removing material ({volumes})"
    else:
        what = f"removed the whole solid ({volumes}): no material is left"
    return operation_result(
        tool=tool,
        ok=False,
        code=code,
        message=(
            f"{code}: {label} '{feature_name}' was created in the tree but {what}. "
            f"{hint}"
        ),
        data=result_data,
        modified=True,
        effects=effects,
        next_actions=[
            (
                f"Fix the inputs of '{feature_name}' and update the part, or remove it "
                "with catia_delete_feature"
            )
        ],
    )
