"""Live tests of the ``interactions`` command: the script runs inside a real headless PyMOL."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

# pytest and mypy find support/ through tests/ on their paths (pythonpath and mypy_path in pyproject.toml).
from support.pymol_script import RESULT_MARK, probe_script

pytestmark = pytest.mark.live

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "tests" / "data"
SCRIPT = ROOT / "skills" / "highlighting-interactions" / "scripts" / "pymol_interactions.py"
GOOD_OR_MEDIUM = ("good", "medium")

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


# --- 1HSG ---------------------------------------------------------------------------------------

HSG_BODY = f"""
cmd.load({str(DATA / "1hsg.cif")!r}, "hsg")
prep("MK1")
# The helper is off by default; using-pymol turns it on so that side chains meet the cartoon.
cmd.set("cartoon_side_chain_helper", 1)
cmd.select("lig", "resn MK1")
cmd.select("site", "byres (polymer.protein within 5 of resn MK1)")
rows = interactions("lig", "site", quiet=1)
helper = {{}}
for label, sel in {{
    "g27_c": "chain B and resi 27 and name C",
    "g27_o": "chain B and resi 27 and name O",
    "g27_ca": "chain B and resi 27 and name CA",
    "g27_n": "chain B and resi 27 and name N",
    "d29_n": "chain B and resi 29 and name N",
    "d29_ca": "chain B and resi 29 and name CA",
    "d29_h": "chain B and resi 29 and hydro and nbr. name N",
}}.items():
    values = []
    cmd.iterate(sel, "values.append(s.cartoon_side_chain_helper)", space={{"values": values}})
    helper[label] = values
objects = cmd.get_names("objects")
emit({{
    "rows": rows,
    "helper": helper,
    "objects": objects,
    "enabled": cmd.get_names("objects", enabled_only=1),
    "groups": {{n: group_of(n) for n in objects if n.startswith("interactions")}},
}})
"""


@pytest.fixture(scope="module")
def hsg(tmp_path_factory: pytest.TempPathFactory) -> Any:
    return probe(tmp_path_factory.mktemp("hsg"), HSG_BODY)


def _hbond(rows: list[dict[str, Any]], side1: str, side2: str) -> list[dict[str, Any]]:
    """The hbond rows whose side-1 labels contain ``side1`` and side-2 labels contain ``side2``."""
    return [
        r
        for r in rows
        if r["class"] == "hbond" and any(side1 in a for a in r["atoms1"]) and any(side2 in a for a in r["atoms2"])
    ]


def test_1hsg_hbonds(hsg: dict[str, Any]) -> None:
    rows = hsg["rows"]
    # With the prep from using-pymol, h_add orients the ligand's OH and the protein's NH hydrogens,
    # so some contacts fall in the Poor bands or fail H...A-X >= 90.
    [gly27] = _hbond(rows, "B/MK1 902/H03", "B/GLY 27/O")
    assert gly27["grade"] in GOOD_OR_MEDIUM
    [arg8] = _hbond(rows, "B/ARG 8/H06", "B/MK1 902/N5") or _hbond(rows, "B/MK1 902/N5", "B/ARG 8/H06")
    assert arg8["grade"] == "poor"
    [asp29] = _hbond(rows, "B/MK1 902/O4", "B/ASP 29/H01")
    # O4 is a hydroxyl O on an sp3 carbon (C-O bond order 1), so there is no out-of-plane check.
    assert asp29["grade"] == "medium"
    assert "oop" not in asp29["measures"]
    # The ligand OH is a rotatable donor, so it is graded from heavy atoms; see the Asp25 test below.


HSG_HYDROGEN_BODY = f"""
cmd.load({str(DATA / "1hsg.cif")!r}, "hsg")
prep("MK1")
cmd.select("lig", "resn MK1")
cmd.select("site", "byres (polymer.protein within 5 of resn MK1)")
cmd.do("interactions lig, site, hydrogens=heavy, quiet=1")
heavy_ends = []
for obj in cmd.get_names("objects"):
    if obj.startswith("interactions_") and obj != "interactions_centroids":
        heavy_ends += endpoints(obj)
cmd.delete("hsg")
cmd.load({str(DATA / "1hsg.cif")!r}, "bare")
cmd.remove("hydro")
cmd.alter("polymer.protein and ((resn ASP and name OD2) or (resn GLU and name OE2))", "formal_charge=-1")
cmd.alter("polymer.protein and ((resn LYS and name NZ) or (resn ARG and name NH2))", "formal_charge=1")
cmd.select("lig", "resn MK1")
cmd.select("site", "byres (polymer.protein within 5 of resn MK1)")
cmd.set("cartoon_side_chain_helper", 1)
bare_rows = interactions("lig", "site", quiet=1)
helper = []
cmd.iterate("chain B and resi 29 and name N", "helper.append(s.cartoon_side_chain_helper)", space={{"helper": helper}})
emit({{"heavy_ends": heavy_ends, "bare_rows": bare_rows, "helper": helper}})
"""


@pytest.fixture(scope="module")
def hsg_hydrogens(tmp_path_factory: pytest.TempPathFactory) -> Any:
    return probe(tmp_path_factory.mktemp("hsg_hydrogens"), HSG_HYDROGEN_BODY)


def test_1hsg_auto_finds_asp25_from_heavy_atoms(hsg: dict[str, Any]) -> None:
    rows = [
        r
        for r in hsg["rows"]
        if r["class"] == "hbond"
        and any("MK1" in a and a.endswith("/O2") for a in r["atoms1"])
        and any("ASP 25" in a and a.endswith(("/OD1", "/OD2")) for a in r["atoms2"])
    ]
    assert rows
    assert all(r["grade"] in GOOD_OR_MEDIUM for r in rows)
    assert all("graded from heavy atoms" in r["note"] for r in rows)


def test_1hsg_without_hydrogens(hsg_hydrogens: dict[str, Any]) -> None:
    rows = hsg_hydrogens["bare_rows"]
    pair = {"B/ASP 29/N", "B/MK1 902/O4"}
    [asp29] = [r for r in rows if r["class"] == "hbond" and set(r["atoms1"]) | set(r["atoms2"]) == pair]
    assert "virtual H" in asp29["note"]
    # A virtual row ends at the donor N, which must still switch the cartoon helper off.
    assert hsg_hydrogens["helper"] == [False]


def test_1hsg_heavy_mode_draws_no_hydrogen(hsg_hydrogens: dict[str, Any]) -> None:
    ends = hsg_hydrogens["heavy_ends"]
    assert ends
    assert "H" not in ends


def test_1hsg_backbone_overrides(hsg: dict[str, Any]) -> None:
    helper = hsg["helper"]
    for key in ("g27_c", "g27_o", "g27_ca"):
        assert helper[key] == [False], key
    # The Gly27 N is not an endpoint, so it keeps the global value (on).
    assert helper["g27_n"] == [True]
    # Spec (Decisions): Good and Medium drawn rows trigger the override; the Asp29 N-H contact is Medium.
    for key in ("d29_n", "d29_ca", "d29_h"):
        assert helper[key] == [False], key


HSG_SETUP = f"""
cmd.load({str(DATA / "1hsg.cif")!r}, "hsg")
prep("MK1")
cmd.set("cartoon_side_chain_helper", 1)
cmd.select("lig", "resn MK1")
cmd.select("site", "byres (polymer.protein within 5 of resn MK1)")
BACKBONE = "site and (name N+CA+C+O or (hydro and nbr. name N))"
"""


def _leftovers(names: list[str]) -> list[str]:
    """The object names a cleared run must not leave behind."""
    return [n for n in names if n.startswith(("interactions", "_hp_"))]


def test_1hsg_clear_restores_backbone_helper(tmp_path: Path) -> None:
    # The Gly27 O path (O, C, CA) and the Asp29 N path (N, CA, H) are the overrides test_1hsg_backbone_overrides
    # pins. Gly27 CA gets its own value before the run, so clearing must give it back rather than unset it.
    body = (
        HSG_SETUP
        + """
cmd.set("cartoon_side_chain_helper", 1, "hsg and chain B and resi 27 and name CA")
path = "chain B and ((resi 27 and name O+C+CA) or (resi 29 and (name N+CA or (hydro and nbr. name N))))"
before = own_helper(path)
cmd.do("interactions lig, site, quiet=1")
during = own_helper(path)
cmd.do("interactions_clear")
emit({"before": before, "during": during, "after": own_helper(path), "names": cmd.get_names("all")})
"""
    )
    out = probe(tmp_path, body)
    assert len(out["during"]) == 6
    assert out["during"] == dict.fromkeys(out["during"], 0)
    expected = {label: (1 if label == "B/27/CA" else None) for label in out["during"]}
    assert out["before"] == expected
    assert out["after"] == expected
    assert not _leftovers(out["names"])


def test_1hsg_clear_follows_atoms_after_indices_shift(tmp_path: Path) -> None:
    # Removing chain A residue 1 renumbers every atom after it, the override path included. The
    # atoms now at the path's old indices that the run did not touch get their own value 1, which
    # interactions_clear must leave alone while it restores the moved path atoms.
    body = (
        HSG_SETUP
        + """
cmd.set("cartoon_side_chain_helper", 1, "hsg and chain B and resi 27 and name CA")
path = "chain B and ((resi 27 and name O+C+CA) or (resi 29 and (name N+CA or (hydro and nbr. name N))))"
before = own_helper(path)
old = [index for _obj, index in cmd.index(f"hsg and ({path})")]
interactions("lig", "site", quiet=1)
cmd.remove("hsg and chain A and resi 1")
moved = {index for _obj, index in cmd.index(f"hsg and ({path})")}
others = [i for i in old if i not in moved and atom_setting(cmd, "cartoon_side_chain_helper", "hsg", i) is None]
for i in others:
    cmd.set("cartoon_side_chain_helper", 1, f"hsg and index {i}")
during = own_helper(path)
interactions_clear(quiet=1)
emit({
    "before": before,
    "during": during,
    "after": own_helper(path),
    "old": old,
    "others": [atom_setting(cmd, "cartoon_side_chain_helper", "hsg", i) for i in others],
})
"""
    )
    out = probe(tmp_path, body)
    assert len(out["old"]) == 6
    assert out["during"] == dict.fromkeys(out["during"], 0)
    assert out["after"] == out["before"]
    assert out["after"]["B/27/CA"] == 1
    assert out["others"]
    assert out["others"] == [1] * len(out["others"])


def test_1hsg_rerun_restores_atoms_no_longer_needed(tmp_path: Path) -> None:
    body = (
        HSG_SETUP
        + """
interactions("lig", "site", classes="all", quiet=1)
first = own_helper(BACKBONE)
interactions("lig", "site", classes="hbond", quiet=1)
emit({"first": first, "second": own_helper(BACKBONE), "names": cmd.get_names("all")})
"""
    )
    out = probe(tmp_path, body)
    first, second = out["first"], out["second"]
    dropped = [k for k in first if first[k] == 0 and second[k] is None]
    assert dropped
    kept = {k for k in second if second[k] == 0}
    assert kept
    assert kept <= {k for k in first if first[k] == 0}
    assert set(second.values()) == {0, None}
    assert not [n for n in out["names"] if n.startswith("_hp_")]
    assert sorted(n for n in out["names"] if n.startswith("interactions")) == [
        "interactions",
        "interactions_hbond",
        "interactions_hbond_poor",
    ]


def _owned(names: list[str], name: str) -> list[str]:
    """The objects of output ``name``: its group and every object named ``<name>_...``."""
    return [n for n in names if n == name or n.startswith(f"{name}_")]


def test_1hsg_two_names_share_an_atom(tmp_path: Path) -> None:
    body = (
        HSG_SETUP
        + """
shared = "chain B and resi 27 and name CA"
interactions("lig", "site", name="a", quiet=1)
interactions("lig", "site", name="c", quiet=1)
both = own_helper(shared)
names_run = cmd.get_names("all")
interactions_clear(name="a", quiet=1)
after_a = own_helper(shared)
names_a = cmd.get_names("all")
interactions_clear(name="c", quiet=1)
after_c = own_helper(shared)
emit({
    "both": both,
    "after_a": after_a,
    "after_c": after_c,
    "names_run": names_run,
    "names_a": names_a,
    "names_c": cmd.get_names("all"),
})
"""
    )
    out = probe(tmp_path, body)
    assert out["both"] == {"B/27/CA": 0}
    # Output c still needs the atom, so clearing a keeps the override.
    assert out["after_a"] == {"B/27/CA": 0}
    assert out["after_c"] == {"B/27/CA": None}
    assert {"a", "a_hbond", "c", "c_hbond"} <= set(out["names_run"])
    assert not _owned(out["names_a"], "a")
    assert _owned(out["names_a"], "c") == _owned(out["names_run"], "c")
    assert not _owned(out["names_c"], "c")
    assert not [n for n in out["names_c"] if n.startswith("_hp_")]


def test_1hsg_name_pymol_would_rename_is_rejected(tmp_path: Path) -> None:
    # PyMOL renames an object called "b", a selection keyword, to "b_"; such a name must draw nothing.
    body = (
        HSG_SETUP
        + """
before = own_helper(BACKBONE)
typed = io.StringIO()
with contextlib.redirect_stdout(typed):
    cmd.do("interactions lig, site, name=b")
try:
    interactions("lig", "site", name="b", quiet=1)
    raised = ""
except Exception as error:
    raised = f"{type(error).__name__}: {error}"
emit({
    "typed": typed.getvalue(),
    "raised": raised,
    "before": before,
    "after": own_helper(BACKBONE),
    "global": cmd.get("cartoon_side_chain_helper"),
    "names": cmd.get_names("all"),
})
"""
    )
    out = probe(tmp_path, body)
    message = "name 'b' would be renamed 'b_' by PyMOL; choose another name"
    assert message in out["typed"]
    # PyMOL's CmdException prints as " Error: <message>".
    assert out["raised"].startswith("CmdException:")
    assert out["raised"].endswith(message)
    assert not _owned(out["names"], "b")
    assert not [n for n in out["names"] if n.startswith("_hp_")]
    assert out["after"] == out["before"]
    assert out["global"] == "on"


def test_1hsg_interface_spills_to_file(tmp_path: Path) -> None:
    body = f"""
import os
cmd.load({str(DATA / "1hsg.cif")!r}, "hsg")
prep("MK1")
# The budget is read at call time, so lowering the limit inside PyMOL forces the spill.
os.environ["PYMOL_HP_MAX_OUTPUT_CHARS"] = "2000"
buffer = io.StringIO()
with contextlib.redirect_stdout(buffer):
    rows = interactions("chain A", "chain B", classes="all")
emit({{"text": buffer.getvalue(), "rows": len(rows)}})
"""
    out = probe(tmp_path, body)
    head = out["text"].splitlines()[0]
    prefix = f"Table: {out['rows']} rows, "
    marker = " characters, more than this output allows; full table written to "
    assert head.startswith(prefix)
    assert marker in head
    path = Path(head.split(marker, 1)[1])
    # run_pymol points TMPDIR at tmp_path, so the automatic file lands there.
    assert path.parent.resolve() == tmp_path.resolve()
    assert path.stat().st_mode & 0o777 == 0o600
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("class")
    # The rows run from the header to the blank line before the per-class counts.
    assert len(lines[1 : lines.index("")]) == out["rows"]
    assert int(head[len(prefix) :].split(" ", 1)[0]) == len(path.read_text(encoding="utf-8"))


def test_1hsg_poor_objects_disabled(hsg: dict[str, Any]) -> None:
    poor = [n for n in hsg["objects"] if n.endswith("_poor")]
    assert poor
    for name in poor:
        assert hsg["groups"][name] == "interactions"
        assert name not in hsg["enabled"]
    shown = [n for n in hsg["objects"] if n.startswith("interactions_") and n not in poor]
    assert shown
    for name in shown:
        assert name in hsg["enabled"]


def test_1hsg_chain_timing(tmp_path: Path) -> None:
    body = f"""
cmd.load({str(DATA / "1hsg.cif")!r}, "hsg")
prep("MK1")
start = time.perf_counter()
cmd.do("interactions chain A and polymer.protein, chain B and polymer.protein")
emit({{"seconds": time.perf_counter() - start}})
"""
    seconds = probe(tmp_path, body)["seconds"]
    print(f"chain A vs chain B: {seconds:.2f} s")
    assert seconds < 30


# --- the second entries -------------------------------------------------------------------------

SITE_BODY = """
cmd.load({path!r}, "site_entry")
prep({resn!r}, extra={extra!r})
cmd.select("lig", "resn {resn}")
cmd.select("site", "byres (polymer.protein within 5 of resn {resn})")
rows = interactions("lig", "site", quiet=1)
emit(rows)
"""


def _entry_rows(tmp_path_factory: pytest.TempPathFactory, name: str, resn: str, extra: Sequence[str] = ()) -> Any:
    body = SITE_BODY.format(path=str(DATA / f"{name}_site.cif"), resn=resn, extra=tuple(extra))
    return probe(tmp_path_factory.mktemp(name), body)


@pytest.fixture(scope="module")
def eqc(tmp_path_factory: pytest.TempPathFactory) -> Any:
    # The Mg count shows the site is close enough to the Mg that a missing metal row means something.
    near = 'emit({{"rows": rows, "mg_near_site": cmd.count_atoms("elem Mg within 6 of site")}})'
    body = SITE_BODY.replace("emit(rows)", near).format(path=str(DATA / "3eqc_site.cif"), resn="3BM", extra=())
    return probe(tmp_path_factory.mktemp("3eqc"), body)


@pytest.fixture(scope="module")
def eqc_rows(eqc: dict[str, Any]) -> Any:
    return eqc["rows"]


@pytest.fixture(scope="module")
def ptb_rows(tmp_path_factory: pytest.TempPathFactory) -> Any:
    # PDB gives benzamidine no formal charge; without one h_add makes an uncharged amidine.
    return _entry_rows(tmp_path_factory, "3ptb", "BEN", extra=["resn BEN and name N1"])


@pytest.mark.parametrize("kind", ["halogen", "pi_pi"])
def test_3eqc_classes(eqc_rows: list[dict[str, Any]], kind: str) -> None:
    assert [r for r in eqc_rows if r["class"] == kind and r["grade"] in GOOD_OR_MEDIUM]


def test_3eqc_ligand_site_has_no_metal_row(eqc: dict[str, Any]) -> None:
    # The Mg is held by Asn195 and Asp208 only, so the ligand does not coordinate it.
    assert eqc["mg_near_site"] == 1
    assert not [r for r in eqc["rows"] if r["class"] == "metal"]


def test_3eqc_halogen_bond_is_not_a_clash(tmp_path: Path) -> None:
    # The Good I23...Val127 O halogen bond sits inside 0.89 of the vdW sum, so it must not also be a clash.
    body = SITE_BODY.replace("quiet=1)", 'classes="halogen+clash", quiet=1)').format(
        path=str(DATA / "3eqc_site.cif"), resn="3BM", extra=()
    )
    rows = probe(tmp_path, body)
    assert [r for r in rows if r["class"] == "halogen" and any(a.endswith("/I23") for a in r["atoms1"] + r["atoms2"])]
    assert not [
        r
        for r in rows
        if r["class"] == "clash"
        and any(a.endswith("/I23") for a in r["atoms1"] + r["atoms2"])
        and any("VAL 127" in a and a.endswith("/O") for a in r["atoms1"] + r["atoms2"])
    ]


def test_3ptb_salt_bridge(ptb_rows: list[dict[str, Any]]) -> None:
    assert [r for r in ptb_rows if r["class"] == "salt_bridge" and r["grade"] in GOOD_OR_MEDIUM]


def test_3ptb_amidinium_without_hydrogens(tmp_path: Path) -> None:
    # PyMOL gives benzamidine C-N1 and C-N2 order 4. The per-atom count made N2 a rotatable donor and
    # acceptor, which drew an "either may donate" row to Ser190 and graded the Asp189 contact Poor.
    body = f"""
cmd.load({str(DATA / "3ptb_site.cif")!r}, "site_entry")
cmd.remove("hydro")
cmd.alter("polymer.protein and ((resn ASP and name OD2) or (resn GLU and name OE2))", "formal_charge=-1")
cmd.alter("polymer.protein and ((resn LYS and name NZ) or (resn ARG and name NH2))", "formal_charge=1")
cmd.alter("resn BEN and name N1", "formal_charge=1")
cmd.select("lig", "resn BEN")
cmd.select("site", "byres (polymer.protein within 5 of resn BEN)")
emit(interactions("lig", "site", quiet=1))
"""
    rows = probe(tmp_path, body)

    def on_n2(row: dict[str, Any]) -> bool:
        return any("BEN" in a and a.endswith("/N2") for a in row["atoms1"] + row["atoms2"])

    assert not [r for r in rows if on_n2(r) and "either may donate" in r["note"]]
    asp = [
        r
        for r in rows
        if r["class"] == "hbond"
        and on_n2(r)
        and any("ASP 189" in a and a.endswith("/OD2") for a in r["atoms1"] + r["atoms2"])
    ]
    assert asp
    assert all(r["grade"] in GOOD_OR_MEDIUM for r in asp)


# --- the hand-built adapter-contract structures -------------------------------------------------


def _load(name: str, obj: str = "m") -> str:
    return f"""
cmd.load({str(DATA / "interactions" / name)!r}, {obj!r})
cmd.select("lig", "chain L")
cmd.select("site", "chain A")
"""


ROW_KEYS = ["atoms1", "atoms2", "class", "drawn", "grade", "measures", "note", "object", "via"]


def test_typed_command_and_rerun(tmp_path: Path) -> None:
    body = (
        _load("hbond_pair.pdb")
        + """
cmd.do("interactions lig, site")
cmd.do("interactions lig, site")
buffer = io.StringIO()
with contextlib.redirect_stdout(buffer):
    rows = interactions("lig", "site", quiet=1)
quiet_output = buffer.getvalue()
buffer = io.StringIO()
with contextlib.redirect_stdout(buffer):
    interactions("lig", "site", quiet=0)
loud_output = buffer.getvalue()
names = cmd.get_names("all")
emit({"names": names, "rows": rows, "quiet": quiet_output, "loud": loud_output})
"""
    )
    out = probe(tmp_path, body)
    assert out["names"].count("interactions") == 1
    assert out["names"].count("interactions_hbond") == 1
    assert out["rows"]
    for row in out["rows"]:
        assert sorted(row) == ROW_KEYS
    assert "grade" not in out["quiet"]
    assert out["loud"].lstrip().startswith("class")


def test_heavy_flag_typed(tmp_path: Path) -> None:
    body = (
        _load("hbond_pair.pdb")
        + """
cmd.do("interactions lig, site, heavy=0")
hydrogen = endpoints("interactions_hbond")
cmd.do("interactions lig, site, heavy=1")
heavy = endpoints("interactions_hbond")
emit({"h": hydrogen, "n": heavy})
"""
    )
    out = probe(tmp_path, body)
    # Each dash has one donor-side end and one acceptor end (O here).
    assert out["h"].count("H") == 2
    assert out["n"].count("H") == 0
    assert out["n"].count("N") == 2


def test_labels_hidden_and_centroids_hidden(tmp_path: Path) -> None:
    body = (
        _load("stack.pdb")
        + """
cmd.do("interactions lig, site")
# The third field of the object header is the bitmask of shown representations; labels are bit 3.
mask = cmd.get_session("interactions_pi_pi", partial=1)["names"][0][5][0][3]
centroid_reps = []
cmd.iterate("interactions_centroids", "centroid_reps.append(reps)", space={"centroid_reps": centroid_reps})
emit({
    "centroid_reps": centroid_reps,
    "names": cmd.get_names("objects"),
    "enabled": cmd.get_names("objects", enabled_only=1),
    "labels_shown": bool(mask & 8),
})
"""
    )
    out = probe(tmp_path, body)
    assert "interactions_centroids" in out["names"]
    # The centroid object is disabled and its pseudoatoms show no representation at all.
    assert "interactions_centroids" not in out["enabled"]
    assert out["centroid_reps"]
    assert all(r == 0 for r in out["centroid_reps"])
    assert not out["labels_shown"]


def test_external_zinc_and_ungraded_magnesium(tmp_path: Path) -> None:
    body = (
        _load("zinc_site.pdb")
        + """
emit(interactions("lig", "site", quiet=1))
"""
    )
    rows = probe(tmp_path, body)
    zinc = [r for r in rows if r["class"] == "metal" and any("ZN" in v for v in r["via"])]
    labels = sorted(a for r in zinc for a in r["atoms1"] + r["atoms2"])
    assert labels == ["A/HIS 1/NE2", "L/LIG 1/O1"]
    assert all(r["grade"] == "good" for r in zinc)
    magnesium = [r for r in rows if r["class"] == "metal" and r["grade"] == "ungraded"]
    assert magnesium
    for row in magnesium:
        assert any("MG" in v for v in row["via"])
        assert row["drawn"] is False
        assert row["object"] is None


def test_current_state_used(tmp_path: Path) -> None:
    body = f"""
cmd.load({str(DATA / "interactions" / "hbond_pair.pdb")!r}, "m")
cmd.create("pair", "m", 1, 1)
cmd.create("pair", "m", 1, 2)
cmd.delete("m")
cmd.translate([10, 0, 0], "pair and chain L", state=2)
cmd.select("lig", "pair and chain L")
cmd.select("site", "pair and chain A")
counts = {{}}
for frame in (1, 2):
    cmd.frame(frame)
    rows = interactions("lig", "site", quiet=1)
    counts[frame] = len([r for r in rows if r["class"] == "hbond"])
emit(counts)
"""
    counts = probe(tmp_path, body)
    assert counts["1"] > 0
    assert counts["2"] == 0


def test_unknown_class_error_reported(tmp_path: Path) -> None:
    body = (
        _load("hbond_pair.pdb")
        + """
buffer = io.StringIO()
with contextlib.redirect_stdout(buffer):
    cmd.do("interactions lig, site, classes=hbnd")
emit({"output": buffer.getvalue(), "names": cmd.get_names("all")})
"""
    )
    out = probe(tmp_path, body)
    assert "hbond" in out["output"]
    assert "hbnd" in out["output"]
    assert "interactions" not in out["names"]


def test_hydrogens_typed_and_error(tmp_path: Path) -> None:
    body = (
        _load("hbond_pair.pdb")
        + """
good = {}
for mode in ("explicit", "heavy"):
    interactions_clear(quiet=1)
    run_output = io.StringIO()
    with contextlib.redirect_stdout(run_output):
        cmd.do(f"interactions lig, site, hydrogens={mode}")
    good[mode] = {"names": cmd.get_names("all"), "output": run_output.getvalue()}
interactions_clear(quiet=1)
buffer = io.StringIO()
with contextlib.redirect_stdout(buffer):
    cmd.do("interactions lig, site, hydrogens=none")
emit({"good": good, "output": buffer.getvalue(), "names": cmd.get_names("all")})
"""
    )
    out = probe(tmp_path, body)
    for mode in ("explicit", "heavy"):
        assert "interactions_hbond" in out["good"][mode]["names"], mode
        assert "must be one of" not in out["good"][mode]["output"], mode
        assert "error" not in out["good"][mode]["output"].lower(), mode
    for mode in ("auto", "explicit", "heavy"):
        assert mode in out["output"]
    assert not [n for n in out["names"] if n.startswith("interactions")]


def test_atom_limited_selection_same_row(tmp_path: Path) -> None:
    body = (
        _load("hbond_pair.pdb")
        + """
cmd.select("backbone_n", "chain A and name N+H")
result = {}
for mode in ("auto", "heavy"):
    for label, sel in (("residue", "site"), ("atoms", "backbone_n")):
        rows = interactions("lig", sel, hydrogens=mode, quiet=1)
        result[f"{mode}/{label}"] = [
            (r["grade"], r["note"])
            for r in rows
            if r["class"] == "hbond" and "A/GLY 1/N" in r["atoms1"] + r["atoms2"]
        ]
emit(result)
"""
    )
    out = probe(tmp_path, body)
    for mode in ("auto", "heavy"):
        assert out[f"{mode}/atoms"], mode
        assert out[f"{mode}/atoms"] == out[f"{mode}/residue"], mode


# --- the opt-in classes (water bridge, clash, CH-pi, n->pi*) ------------------------------------


def test_water_bridge_class_and_object(tmp_path: Path) -> None:
    body = (
        _load("water_bridge.pdb")
        + """
rows = interactions("lig", "site", classes="default+water_bridge", quiet=1)
with_objects = cmd.get_names("objects")
interactions_clear(quiet=1)
interactions("lig", "site", quiet=1)
emit({"rows": rows, "with": with_objects, "without": cmd.get_names("objects")})
"""
    )
    out = probe(tmp_path, body)
    [bridge] = [r for r in out["rows"] if r["class"] == "water_bridge"]
    assert len(bridge["via"]) == 1
    assert "HOH" in bridge["via"][0]
    assert bridge["object"] == "interactions_water_bridge"
    assert "interactions_water_bridge" in out["with"]
    assert "interactions_water_bridge" not in out["without"]


def test_clash_objects_and_colors(tmp_path: Path) -> None:
    body = (
        _load("clash.pdb")
        + """
rows = interactions("lig", "site", classes="clash", quiet=1)
objects = cmd.get_names("objects")
colors = {}
for obj in ("interactions_clash_bad", "interactions_clash_ugly"):
    color_name = cmd.get_setting_text("dash_color", obj)
    colors[obj] = [color_name, list(cmd.get_color_tuple(color_name))]
emit({
    "rows": rows,
    "objects": objects,
    "enabled": cmd.get_names("objects", enabled_only=1),
    "colors": colors,
})
"""
    )
    out = probe(tmp_path, body)
    assert sorted((r["grade"], r["measures"]["ratio"]) for r in out["rows"]) == [
        ("bad", pytest.approx(0.8, abs=1e-4)),
        ("ugly", pytest.approx(0.7, abs=1e-4)),
    ]
    for obj in ("interactions_clash_bad", "interactions_clash_ugly"):
        assert obj in out["objects"]
        assert obj in out["enabled"]
    assert out["colors"]["interactions_clash_bad"][0] == "hp_clash_bad"
    assert out["colors"]["interactions_clash_ugly"][0] == "hp_clash_ugly"
    assert out["colors"]["interactions_clash_bad"][1] == pytest.approx((1.0, 136 / 255, 0.0), abs=0.01)
    assert out["colors"]["interactions_clash_ugly"][1] == pytest.approx((1.0, 0.0, 0.0), abs=0.01)


def test_ch_pi_without_hydrogens(tmp_path: Path) -> None:
    body = (
        _load("ch_pi.pdb")
        + """
# The centroid pseudoatom lives in its own object, so count the loaded structure, not "all".
before = cmd.count_atoms("m")
rows = interactions("lig", "site", classes="ch_pi", quiet=1)
emit({"rows": rows, "before": before, "after": cmd.count_atoms("m"), "hydrogens": cmd.count_atoms("m and hydro")})
"""
    )
    out = probe(tmp_path, body)
    [row] = out["rows"]
    assert row["class"] == "ch_pi"
    assert "graded from heavy atoms" in row["note"]
    assert out["before"] == out["after"]
    assert out["hydrogens"] == 0


def test_all_classes_registered(tmp_path: Path) -> None:
    body = (
        _load("hbond_pair.pdb")
        + f"""
import importlib.util, sys
spec = importlib.util.spec_from_file_location("pymol_interactions_by_path", {str(SCRIPT)!r})
module = importlib.util.module_from_spec(spec)
# The dataclasses look their module up in sys.modules while the script runs.
sys.modules[spec.name] = module
spec.loader.exec_module(module)
"""
        + """
names = module.parse_classes("all")
rows = interactions("lig", "site", classes="all", quiet=1)
emit({"names": names, "order": list(module.CLASS_ORDER), "rows": len(rows)})
"""
    )
    out = probe(tmp_path, body)
    assert len(out["names"]) == 16
    assert out["names"] == out["order"]
    assert out["rows"] >= 1


def test_n_pi_star_backbone_c_override(tmp_path: Path) -> None:
    body = (
        _load("n_pi_star.pdb")
        + """
cmd.set("cartoon_side_chain_helper", 1)
rows = interactions("lig", "site", classes="n_pi_star", quiet=1)
helper = {}
for name in ("C", "CA", "N"):
    values = []
    cmd.iterate(f"chain A and name {name}", "values.append(s.cartoon_side_chain_helper)", space={"values": values})
    helper[name] = values
emit({"rows": rows, "helper": helper})
"""
    )
    out = probe(tmp_path, body)
    [row] = out["rows"]
    assert row["class"] == "n_pi_star"
    assert out["helper"] == {"C": [False], "CA": [False], "N": [True]}


HSG_PATH = 'path = "chain B and ((resi 27 and name O+C+CA) or (resi 29 and (name N+CA or (hydro and nbr. name N))))"\n'


def test_1hsg_clear_after_session_load_restores(tmp_path: Path) -> None:
    # The record lives on the atoms, so it survives a .pse round trip into a fresh session in which
    # the script is loaded again.
    session = tmp_path / "s.pse"
    body = (
        HSG_SETUP
        + HSG_PATH
        + f"""
cmd.set("cartoon_side_chain_helper", 1, "hsg and chain B and resi 27 and name CA")
before = own_helper(path)
cmd.do("interactions lig, site, quiet=1")
during = own_helper(path)
cmd.save({str(session)!r})
cmd.reinitialize()
cmd.load({str(session)!r})
cmd.run({str(SCRIPT)!r})
cmd.do("interactions_clear")
emit({{"before": before, "during": during, "after": own_helper(path), "names": cmd.get_names("all")}})
"""
    )
    out = probe(tmp_path, body)
    assert len(out["during"]) == 6
    assert out["during"] == dict.fromkeys(out["during"], 0)
    expected = {label: (1 if label == "B/27/CA" else None) for label in out["during"]}
    assert out["before"] == expected
    assert out["after"] == expected
    assert not _leftovers(out["names"])


def test_1hsg_recreated_hydrogen_is_left_alone(tmp_path: Path) -> None:
    # A hydrogen removed and re-created by h_add is a new atom: it carries no claim, so clearing must
    # not give it a prior. The atoms that kept their claim are restored.
    body = (
        HSG_SETUP
        + HSG_PATH
        + """
cmd.do("interactions lig, site, quiet=1")
cmd.remove("hsg and hydro")
cmd.h_add("hsg and chain B and resi 29")
hydrogen = "chain B and resi 29 and hydro and nbr. name N"
marks = []
cmd.iterate(hydrogen, "marks.append(p.hp_ix_mark)", space={"marks": marks})
before_clear = own_helper(hydrogen)
# Give the new atom an own value so a wrong restore has something visible to clobber or keep.
cmd.set("cartoon_side_chain_helper", 1, hydrogen)
cmd.do("interactions_clear")
hydrogen_after = own_helper(hydrogen)
after_marks = []
cmd.iterate(hydrogen, "after_marks.append(p.hp_ix_mark)", space={"after_marks": after_marks})
emit({
    "marks": marks,
    "before_clear": before_clear,
    "hydrogen_after": hydrogen_after,
    "after": own_helper(path),
    "after_marks": after_marks,
})
"""
    )
    out = probe(tmp_path, body)
    assert out["marks"] == [None]
    assert out["after_marks"] == [None]
    # The new hydrogen's name is whatever h_add chose, so match it by what it is.
    assert list(out["before_clear"].values()) == [None]
    assert list(out["hydrogen_after"].values()) == [1]
    assert len(out["after"]) == 6
    # The path selection includes the re-created hydrogen, which keeps the 1 set above; the rest inherit.
    assert sorted(out["after"].values(), key=lambda v: (v is not None, v)) == [None] * 5 + [1]


def test_1hsg_user_halogen_measurement_survives_clear(tmp_path: Path) -> None:
    # A measurement the user made under a reserved name and grouped into the output group is not on the
    # drawn-object list of the run, so clearing moves it out of the group instead of deleting it.
    session = tmp_path / "s.pse"
    body = (
        HSG_SETUP
        + f"""
cmd.do("interactions lig, site, quiet=1")
cmd.save({str(session)!r})
cmd.reinitialize()
cmd.load({str(session)!r})
cmd.run({str(SCRIPT)!r})
cmd.distance(
    "interactions_halogen",
    "hsg and chain B and resi 27 and name CA",
    "hsg and chain B and resi 29 and name CA",
)
cmd.group("interactions", "interactions_halogen")
cmd.do("interactions_clear")
names = cmd.get_names("all")
emit({{
    "names": names,
    "group": group_of("interactions_halogen") if "interactions_halogen" in names else None,
}})
"""
    )
    out = probe(tmp_path, body)
    assert "interactions_halogen" in out["names"]
    assert out["group"] == ""
    assert [n for n in out["names"] if n.startswith("interactions") and n != "interactions_halogen"] == []


def test_restore_on_a_large_object_is_fast(tmp_path: Path) -> None:
    # Restoring reads the claims with one iterate over the marked atoms, so its cost does not grow with the
    # atom count of the object.
    body = f"""
cmd.load({str(DATA / "1hsg.cif")!r}, "hsg")
names = []
for i in range(60):
    cmd.create(f"copy{{i}}", "hsg", 1, 1)
    cmd.alter(f"copy{{i}}", f"segi = 'S{{i:02d}}'")
cmd.create("big", " or ".join(f"copy{{i}}" for i in range(60)), 1, 1)
for i in range(60):
    cmd.delete(f"copy{{i}}")
g = interactions.__globals__
atoms = []
cmd.iterate(
    "big and chain A and resi 1-3 and name CA",
    "atoms.append((model, index, name, resn, resi, chain))",
    space={{"atoms": atoms}},
)
claim = [
    g["Atom"]((obj, idx), "C", name, resn, resi, chain, (0.0, 0.0, 0.0))
    for obj, idx, name, resn, resi, chain in atoms[:10]
]
total = cmd.count_atoms("big")
g["apply_overrides"](cmd, "big_run", claim)
touched = []
originals = {{name: getattr(cmd, name) for name in ("iterate", "alter", "set", "unset")}}
selection_position = {{"iterate": 0, "alter": 0, "unset": 1, "set": 2}}


def counting(name):
    original = originals[name]

    def wrapper(*args, **kwargs):
        if "selection" in kwargs:
            sel = kwargs["selection"]
        else:
            sel = args[selection_position[name]]
        touched.append(cmd.count_atoms(sel))
        return original(*args, **kwargs)

    return wrapper


for name in originals:
    setattr(cmd, name, counting(name))
start = time.perf_counter()
try:
    restored = g["restore_overrides"](cmd, "big_run")
finally:
    elapsed = time.perf_counter() - start
    for name, original in originals.items():
        setattr(cmd, name, original)
emit({{"total": total, "claimed": len(claim), "restored": restored, "elapsed": elapsed, "touched": sum(touched)}})
"""
    out = probe(tmp_path, body, timeout=300)
    assert out["total"] >= 100_000
    assert out["claimed"] == 10
    assert out["restored"] == 10
    assert out["touched"] <= 5 * out["claimed"]
    assert out["elapsed"] < 2.0


def test_atom_setting_names_a_missing_atom_live(tmp_path: Path) -> None:
    body = f"""
cmd.load({str(DATA / "1hsg.cif")!r}, "hsg")
g = interactions.__globals__
try:
    g["atom_setting"](cmd, "cartoon_side_chain_helper", "hsg", 999999)
    raised = ""
except Exception as error:
    raised = f"{{type(error).__name__}}: {{error}}"
emit({{"raised": raised, "left": [n for n in cmd.get_names("all") if n.startswith("_atom_setting")]}})
"""
    out = probe(tmp_path, body)
    # PyMOL's CmdException prints as " Error: <message>".
    assert out["raised"].startswith("CmdException:")
    assert out["raised"].endswith("no atom with index 999999 in hsg")
    assert out["left"] == []
