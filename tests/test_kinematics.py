"""Offline unit tests for DMU Kinematics tools (Revolute, Prismatic, Drive)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from catia_mcp.tools.kinematics import (
    ANGLE_CMD_TYPE,
    LENGTH_CMD_TYPE,
    PRISMATIC_TYPE,
    REVOLUTE_TYPE,
    KinematicsTools,
)


class FakeCollection:
    def __init__(self, items: list | None = None) -> None:
        self._items = list(items or [])

    @property
    def Count(self) -> int:
        return len(self._items)

    def Item(self, key: int | str):
        if isinstance(key, int):
            return self._items[key - 1]
        for item in self._items:
            if getattr(item, "Name", None) == key:
                return item
        raise KeyError(key)


class FakeMechanism:
    def __init__(self, name: str = "Mechanism.1") -> None:
        self.Name = name
        self.FixedPart = None
        self.joint_calls: list[tuple[str, list]] = []
        self.command_calls: list[tuple[str, object]] = []
        self.driven_values: list[tuple[float, ...]] = []
        self._joints: list = []
        self._commands: list = []
        self.Joints = FakeCollection(self._joints)
        self.Commands = FakeCollection(self._commands)

    @property
    def NbJoints(self) -> int:
        return len(self._joints)

    @property
    def NbDof(self) -> int:
        return len(self._joints)

    @property
    def NbProducts(self) -> int:
        return 2

    @property
    def NbCommands(self) -> int:
        return len(self._commands)

    def AddJoint(self, joint_type: str, refs: list):
        self.joint_calls.append((joint_type, refs))
        prefix = "Prismatic" if joint_type == PRISMATIC_TYPE else "Revolute"
        joint = SimpleNamespace(Name=f"{prefix}.{len(self._joints) + 1}", Type=joint_type)
        self._joints.append(joint)
        self.Joints = FakeCollection(self._joints)
        return (joint, tuple(refs))

    def AddCommand(self, cmd_type: str, joint):
        self.command_calls.append((cmd_type, joint))
        cmd = SimpleNamespace(
            Name=f"Command.{len(self._commands) + 1}",
            Type=cmd_type,
            CurrentValue=0.0,
        )
        self._commands.append(cmd)
        self.Commands = FakeCollection(self._commands)
        return (cmd,)

    def PutCommandValues(self, values: tuple[float, ...]) -> None:
        self.driven_values.append(values)
        for cmd, val in zip(self._commands, values):
            cmd.CurrentValue = float(val)


def make_assembly(existing_mech: FakeMechanism | None = None):
    mechs_list = [existing_mech] if existing_mech is not None else []
    created_mechs: list[FakeMechanism] = []

    def add_mech():
        m = FakeMechanism(f"Mechanism.{len(mechs_list) + 1}")
        mechs_list.append(m)
        created_mechs.append(m)
        return m

    class MechCollection(FakeCollection):
        def Add(self):
            return add_mech()

    comp_a = SimpleNamespace(Name="Part1.1", PartNumber="Part1")
    comp_b = SimpleNamespace(Name="Part2.1", PartNumber="Part2")

    ref_calls: list[str] = []

    def create_ref(path: str):
        ref_calls.append(path)
        return ("ref", path)

    rrp = SimpleNamespace(Name="Product1", CreateReferenceFromName=create_ref)
    root = SimpleNamespace(
        ReferenceProduct=rrp,
        Products=FakeCollection([comp_a, comp_b]),
        ApplyWorkMode=lambda mode: None,
        GetTechnologicalObject=lambda kind: MechCollection(mechs_list),
    )
    conn = SimpleNamespace(get_active_product=lambda: root, refresh_display=lambda: None)
    return KinematicsTools(conn), mechs_list, ref_calls


def test_prismatic_joint_exposed_and_uses_line_pair_then_plane_pair():
    tools, mechs_list, _ = make_assembly()
    names = [d["name"] for d in tools.get_tool_definitions()]
    assert "catia_kin_create_prismatic_joint" in names
    assert len(names) == 4

    out = json.loads(
        tools.execute(
            "catia_kin_create_prismatic_joint",
            {
                "component_a": "Part1.1",
                "component_b": "Part2.1",
                "plane_element": "xy plane",
                "command_length_mm": 20.0,
            },
        )
    )

    assert out["success"] is True
    assert out["already_existed"] is False
    assert out["joint"] == {"name": "Prismatic.1", "type": PRISMATIC_TYPE}
    assert out["command"]["type"] == LENGTH_CMD_TYPE
    assert out["command"]["commanded_mm"] == 20.0
    assert out["command"]["current_value_mm"] == 20.0

    mech = mechs_list[0]
    jtype, refs = mech.joint_calls[0]
    assert jtype == PRISMATIC_TYPE
    assert refs == [
        ("ref", "Product1/Part1.1/!KinGeo/Line.1"),
        ("ref", "Product1/Part2.1/!KinGeo/Line.1"),
        ("ref", "Product1/Part1.1/!xy plane"),
        ("ref", "Product1/Part2.1/!xy plane"),
    ]


def test_prismatic_joint_is_idempotent():
    mech = FakeMechanism()
    tools, _, _ = make_assembly(existing_mech=mech)
    tools.execute(
        "catia_kin_create_prismatic_joint",
        {"component_a": "Part1.1", "component_b": "Part2.1"},
    )
    second = json.loads(
        tools.execute(
            "catia_kin_create_prismatic_joint",
            {"component_a": "Part1.1", "component_b": "Part2.1"},
        )
    )
    assert second["already_existed"] is True
    assert len(mech.joint_calls) == 1


def test_drive_mechanism_supports_length_and_angle_commands():
    mech = FakeMechanism()
    tools, _, _ = make_assembly(existing_mech=mech)
    tools.execute(
        "catia_kin_create_prismatic_joint",
        {"component_a": "Part1.1", "component_b": "Part2.1", "command_length_mm": 0.0},
    )

    res_len = json.loads(tools.execute("catia_kin_drive_mechanism", {"length_mm": 35.0}))
    assert res_len["command_type"] == LENGTH_CMD_TYPE
    assert res_len["unit"] == "mm"
    assert res_len["commanded_value"] == 35.0
    assert res_len["current_value"] == 35.0
    assert res_len["commanded_mm"] == 35.0
    assert res_len["current_value_mm"] == 35.0

    res_zero = json.loads(tools.execute("catia_kin_drive_mechanism", {"value": 0.0}))
    assert res_zero["current_value_mm"] == 0.0

    rev_mech = FakeMechanism()
    rev_tools, _, _ = make_assembly(existing_mech=rev_mech)
    rev_tools.execute(
        "catia_kin_create_revolute_joint",
        {
            "component_a": "Part1.1",
            "component_b": "Part2.1",
            "plane_element": "yz plane",
            "command_angle_deg": 0.0,
        },
    )
    res_ang = json.loads(rev_tools.execute("catia_kin_drive_mechanism", {"angle_deg": 45.0}))
    assert rev_mech.joint_calls[0][0] == REVOLUTE_TYPE
    assert res_ang["command_type"] == ANGLE_CMD_TYPE
    assert res_ang["unit"] == "deg"
    assert res_ang["commanded_deg"] == 45.0
    assert res_ang["current_value_deg"] == 45.0


def test_drive_mechanism_requires_a_value():
    mech = FakeMechanism()
    tools, _, _ = make_assembly(existing_mech=mech)
    tools.execute(
        "catia_kin_create_prismatic_joint",
        {"component_a": "Part1.1", "component_b": "Part2.1", "command_length_mm": 0.0},
    )
    with pytest.raises(ValueError, match="value"):
        tools.execute("catia_kin_drive_mechanism", {})
