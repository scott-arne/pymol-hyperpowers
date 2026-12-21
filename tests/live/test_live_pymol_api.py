"""Live probes of the PyMOL behaviours the interactions adapter relies on, each in a headless PyMOL."""

from __future__ import annotations

import pytest

from support.live_interactions import DATA, probe

pytestmark = pytest.mark.live

# The adapter helpers are module-level functions of the script, which the prelude ran with
# ``cmd.run``; they are reached through the command function's globals.
HELPERS = """
helpers = interactions.__globals__
cmd.load({data!r}, "hsg")
"""


def _body(code: str) -> str:
    return HELPERS.format(data=str(DATA / "1hsg.cif")) + code


def test_distance_keeps_geometry_after_pseudoatom_rename(tmp_path):
    # The renamed name is not "q": PyMOL reserves single letters such as q as selection keywords.
    out = probe(
        tmp_path,
        _body(
            """
cmd.pseudoatom("p", pos=[10.0, 10.0, 10.0])
cmd.distance("d", "p", "hsg and chain B and resi 27 and name N")
before = cmd.get_extent("d")
cmd.set_name("p", "pq")
emit({"before": before, "after": cmd.get_extent("d"), "objects": cmd.get_names("objects")})
"""
        ),
    )
    assert out["after"] == out["before"]
    assert "d" in out["objects"]
    assert "pq" in out["objects"]
    assert "p" not in out["objects"]


def test_get_legal_name_rules(tmp_path):
    out = probe(
        tmp_path,
        """
emit({"single": cmd.get_legal_name("b"), "long": len(cmd.get_legal_name("a" * 256))})
""",
    )
    assert out["single"] == "b_"
    assert out["long"] == 255


def test_atom_setting_tells_own_from_inherited(tmp_path):
    out = probe(
        tmp_path,
        _body(
            """
cmd.set("cartoon_side_chain_helper", 1)
cmd.set("cartoon_side_chain_helper", 0, "hsg and chain B and resi 27 and name N")
cmd.set("cartoon_side_chain_helper", 1, "hsg and chain B and resi 27 and name CA")
atom_setting = helpers["atom_setting"]
result = {}
for name in ("N", "CA", "C"):
    index = cmd.index(f"hsg and chain B and resi 27 and name {name}")[0][1]
    result[name] = atom_setting(cmd, "cartoon_side_chain_helper", "hsg", index)
# The probe must leave no object behind and the global value untouched.
emit({"values": result, "objects": cmd.get_names("objects"), "global": cmd.get("cartoon_side_chain_helper")})
"""
        ),
    )
    assert out["values"] == {"N": 0, "CA": 1, "C": None}
    assert out["objects"] == ["hsg"]
    assert out["global"] in (1, "1", "on")


def test_group_members_lists_direct_members(tmp_path):
    out = probe(
        tmp_path,
        _body(
            """
cmd.pseudoatom("ps", pos=[0.0, 0.0, 0.0])
cmd.pseudoatom("inner_m", pos=[1.0, 1.0, 1.0])
cmd.distance("dd", "ps", "hsg and chain B and resi 27 and name CA")
cmd.group("ng", "inner_m")
cmd.group("g", "dd ps ng")
emit({"members": helpers["group_members"](cmd, "g"), "nested": helpers["group_members"](cmd, "ng")})
"""
        ),
    )
    assert sorted(out["members"]) == ["dd", "ng", "ps"]
    assert out["nested"] == ["inner_m"]
