"""The headless PyMOL probe shared by the live interactions tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from support.pymol_script import RESULT_MARK, probe_script

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "tests" / "data"
SCRIPT = ROOT / "skills" / "highlighting-interactions" / "scripts" / "pymol_interactions.py"

# Shared setup for every probe script. The prep is skills/using-pymol/SKILL.md "Adding polar hydrogens"
# with the ligand residue name as a parameter. Rows are returned through RESULT_MARK as JSON.
PRELUDE = f"""
import contextlib, io, json, time
from pymol import cmd

DATA = {str(DATA)!r}
cmd.run({str(SCRIPT)!r})
interactions = cmd.keyword["interactions"][0]
interactions_clear = cmd.keyword["interactions_clear"][0]
atom_setting = interactions.__globals__["atom_setting"]


def prep(lig_resn, extra=()):
    cmd.remove("hydro")
    cmd.alter("polymer.protein and ((resn ASP and name OD2) or (resn GLU and name OE2))", "formal_charge=-1")
    cmd.alter("polymer.protein and ((resn LYS and name NZ) or (resn ARG and name NH2))", "formal_charge=1")
    for selection in extra:
        cmd.alter(selection, "formal_charge=1")
    cmd.h_add("polymer.protein and elem N+O+S")
    cmd.h_add(f"resn {{lig_resn}} and elem N+O+S")
    cmd.hide("everything", "hydro and nbr. elem C")


def group_of(name):
    # The one place the live tests read group membership. get_session(name, partial=1)["names"]
    # starts with the entry of name itself, a 7-item list as PyMOL 3 writes it: [name, 0 for an
    # object or 1 for a selection, enabled, None, object type code, object state, group name].
    # The group name is "" at the top level. Unlike cmd.get_names with a group, this also reports
    # distance objects.
    return cmd.get_session(name, partial=1)["names"][0][-1]


def endpoints(name):
    # Each dash is stored as two xyz points; map each back to the atom sitting there.
    atoms = []
    cmd.iterate_state(1, "all", "atoms.append((elem, x, y, z))", space={{"atoms": atoms}})
    flat = cmd.get_session(name, partial=1)["names"][0][5][2][0][1]
    found = []
    for k in range(0, len(flat), 3):
        point = flat[k : k + 3]
        elem = min(atoms, key=lambda a: sum((a[1 + i] - point[i]) ** 2 for i in range(3)))[0]
        found.append(elem)
    return found


def own_helper(selection):
    # Each atom, as chain/resi/name, mapped to its own cartoon_side_chain_helper value, or None when it inherits.
    atoms = []
    cmd.iterate(selection, "atoms.append((model, index, chain + '/' + resi + '/' + name))", space={{"atoms": atoms}})
    return {{label: atom_setting(cmd, "cartoon_side_chain_helper", obj, index) for obj, index, label in atoms}}


def emit(value):
    print({RESULT_MARK!r} + json.dumps(value))
"""


def probe(tmp_path: Path, body: str, timeout: float = 120) -> Any:
    """Run ``body`` after the prelude and return the JSON it passed to ``emit``."""
    return probe_script(PRELUDE + body, tmp_path, timeout)
