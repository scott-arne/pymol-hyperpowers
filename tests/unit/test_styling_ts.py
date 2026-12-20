"""Tests for the Bondi radii, the element colours, style_ts, ts_bond and ts_relabel."""

import ast
import sys
import types

import pytest

from support.interactions import SCRIPT_PATH as INTERACTIONS_PATH
from support.interactions import load_script as load_interactions
from support.styling import SCRIPT_PATH as STYLING_PATH
from support.styling import StubCmd, install_stub, load_script

HYDROGENS = "(ts) and hydro"
# The outer parentheses matter: PyMOL's ``neighbor`` takes everything to its right.
CARBON_HYDROGENS = "(ts) and hydro and (neighbor ((ts) and elem C))"
KEEP = "ts and name H7"


# The camera looks down -z with no rotation, so camera x and y are model x and y.
IDENTITY_VIEW = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, -50.0, 0.0, 0.0, 0.0, 40.0, 60.0, -20.0]
# Turned 180 degrees about y: camera x is model -x.
TURNED_VIEW = [-1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, -1.0, *IDENTITY_VIEW[9:]]


def _atom(index, elem, name, model="ts", coord=None):
    return {
        "model": model,
        "index": index,
        "ID": index,
        "elem": elem,
        "name": name,
        "resn": "UNK",
        "resi": "1",
        "chain": "",
        "segi": "",
        "color": 3,
        "vdw": 1.0,
        "ss": "",
        "reps": 1,
        "coord": coord or (float(index), 0.0, 0.0),
    }


def ts_stub(monkeypatch, *, settings=None, bonded=None, second_object=False):
    """A molecule ``ts`` of a carbon, two hydrogens on it (H6 and H7), an oxygen and a second carbon.

    Every vdw is 1.0. Atoms 1 to 4 lie on the x axis at x = index, atom 5 (C5) at (1, 2.2, 0), so
    the centroid is (2.2, 0.44, 0). ``bonded`` replaces the bonds C1-H6, C1-H7 and C1-O1;
    ``second_object`` adds a molecule ``other`` of one carbon. The view is ``IDENTITY_VIEW``.
    """
    atoms = [
        _atom(1, "C", "C1"),
        _atom(2, "H", "H6"),
        _atom(3, "H", "H7"),
        _atom(4, "O", "O1"),
        _atom(5, "C", "C5", coord=(1.0, 2.2, 0.0)),
    ]
    objects = {"ts": "object:molecule"}
    if second_object:
        atoms.append(_atom(1, "C", "C1", model="other"))
        objects["other"] = "object:molecule"
    selections = {
        HYDROGENS: [("ts", 2), ("ts", 3)],
        CARBON_HYDROGENS: [("ts", 2), ("ts", 3)],
        f"{CARBON_HYDROGENS} and not ({KEEP})": [("ts", 2)],
        f"(ts) and ({KEEP})": [("ts", 3)],
        "(ts) and (ts and name Q9)": [],
    }
    bonds = {("ts", 1, 2, 1), ("ts", 1, 3, 1), ("ts", 1, 4, 1)} if bonded is None else set(bonded)
    stub = StubCmd(atoms=atoms, objects=objects, selections=selections, bonds=bonds, settings=settings)
    stub.view = list(IDENTITY_VIEW)
    stub.get_view = lambda *args, **kwargs: tuple(stub.view)
    stub.get_state = lambda *args, **kwargs: 1
    stub.get_coords = lambda selection, *args, **kwargs: [a["coord"] for a in stub._selected_atoms(selection)] or None
    install_stub(monkeypatch, stub)
    return load_script(), stub


def test_bondi_table():
    m = load_script()
    assert (m.bondi_radius("C"), m.bondi_radius("H"), m.bondi_radius("Fe"), m.bondi_radius("Zn")) == (
        1.70,
        1.20,
        2.00,
        1.39,
    )
    assert m.bondi_radius("CL") == m.bondi_radius("Cl") == 1.75


def top_level_names(path):
    names = set()
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def test_scripts_share_no_top_level_name_but_identical_ones():
    # PyMOL ``run`` loads every script into one namespace, so a shared name is overwritten by the
    # script run last; these two hold identical values in both scripts.
    shared = top_level_names(STYLING_PATH) & top_level_names(INTERACTIONS_PATH)
    assert shared <= {"Vec", "_PROBE_VALUES"}
    styling, interactions = load_script(), load_interactions()
    assert styling.Vec == interactions.Vec
    assert styling._PROBE_VALUES == interactions._PROBE_VALUES


@pytest.mark.parametrize("paths", [(STYLING_PATH, INTERACTIONS_PATH), (INTERACTIONS_PATH, STYLING_PATH)])
def test_bondi_radius_survives_both_scripts_in_one_namespace(monkeypatch, paths):
    shared = types.ModuleType("pymol_shared_namespace")
    monkeypatch.setitem(sys.modules, shared.__name__, shared)
    for path in paths:
        exec(compile(path.read_text(), str(path), "exec"), shared.__dict__)  # noqa: S102
    assert shared.bondi_radius("C") == 1.70


def test_element_colours_are_reserved_and_fixed_ones_match_spec():
    m = load_script()
    assert m.COLOURS["hp_st_el_O"] == m.hex_rgb("#E0301E")
    assert m.COLOURS["hp_st_el_N"] == m.hex_rgb("#3050F8")
    fixed = {
        "S": "#FFD130",
        "P": "#FF8000",
        "F": "#90E050",
        "Cl": "#1FF01F",
        "Br": "#A62929",
        "I": "#940094",
    }
    assert all(m.ELEMENT_RGB[s] == m.hex_rgb(c) for s, c in fixed.items())
    assert len(m.ELEMENT_RGB) > 100
    assert all(m.COLOURS[f"hp_st_el_{s}"] == rgb for s, rgb in m.ELEMENT_RGB.items())
    assert m.ELEMENT_RGB["Fe"] == (0.878, 0.400, 0.200)


def test_define_colours_defines_every_element_colour():
    m = load_script()
    seen = {}

    class C:
        def set_color(self, name, rgb):
            seen[name] = rgb

    m.define_colours(C())
    assert {f"hp_st_el_{s}" for s in m.ELEMENT_RGB} <= set(seen)


def test_style_ts_sets_radii_and_reset_restores(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.style_ts("ts")
    assert sorted({a["vdw"] for a in stub.atoms}) == [1.2, 1.52, 1.7]
    assert ("rebuild", ("(ts)",), {}) in stub.calls
    m.style_reset(quiet="1")
    assert {a["vdw"] for a in stub.atoms} == {1.0}


def test_style_ts_look(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.style_ts("ts")
    assert {a["name"]: a["color"] for a in stub.atoms} == {
        "C1": "hp_st_gray70",
        "H6": "hp_st_white",
        "H7": "hp_st_white",
        "O1": "hp_st_el_O",
        "C5": "hp_st_gray70",
    }
    assert {r for n, (r, *_), _ in stub.calls if n == "show"} == {"sticks", "spheres"}
    assert stub.atom_settings[("ts", 1)]["sphere_scale"] == 0.17
    assert stub.atom_settings[("ts", 2)]["sphere_scale"] == 0.11
    assert stub.object_settings["ts"] == {"stick_radius": 0.10, "stick_color": "hp_st_gray55", "valence": 0}
    assert not [a for n, a, _ in stub.calls if n == "hide"]
    assert "ts_vdw" not in stub.objects


def test_style_reset_restores_the_look(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.style_ts("ts")
    m.style_reset(quiet="1")
    assert {a["color"] for a in stub.atoms} == {3}
    assert stub.atom_settings == {}
    assert stub.object_settings["ts"] == {}


def test_element_bonds_restore_a_users_stick_color(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    stub.object_settings["ts"] = {"stick_color": "hp_st_gray25"}  # the user's own value
    m.style_ts("ts", bonds="element")
    assert "stick_color" not in stub.object_settings["ts"]
    m.style_reset(quiet="1")
    assert stub.object_settings["ts"]["stick_color"] == "hp_st_gray25"


def test_key_hydrogens_keep_the_named_ones(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.style_ts("ts", hydrogens="key", keep=KEEP)
    hides = [a for n, a, _ in stub.calls if n == "hide"]
    assert any("not (ts and name H7)" in str(a) for a in hides)
    assert {a["name"]: a["reps"] for a in stub.atoms}["H6"] == 0
    assert {a["name"]: a["reps"] for a in stub.atoms}["H7"] != 0


def test_key_hydrogens_without_keep_hide_every_carbon_hydrogen(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.style_ts("ts", hydrogens="key")
    assert [a for n, a, _ in stub.calls if n == "hide"] == [("everything", CARBON_HYDROGENS)]


def test_vdw_shell_is_owned(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.style_ts("ts", vdw_shell="1")
    assert m.is_owned(stub, m.read_record(stub), "ts_vdw")
    shell = [a for a in stub.atoms if a["model"] == "ts_vdw"]
    assert sorted(a["vdw"] for a in shell) == [1.2, 1.2, 1.52, 1.7, 1.7]
    # The copy's atoms would keep the source's atom-level sphere_scale, which beats the object's.
    assert not any(k[0] == "ts_vdw" and "sphere_scale" in v for k, v in stub.atom_settings.items())
    assert stub.object_settings["ts_vdw"] == {"sphere_scale": 1.0, "sphere_transparency": 0.7}
    assert {a["color"] for a in shell} == {"hp_st_gray70", "hp_st_white", "hp_st_el_O"}


def test_rerun_without_the_shell_removes_it_and_reset_deletes_it(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.style_ts("ts", vdw_shell="1")
    m.style_ts("ts")
    assert "ts_vdw" not in stub.objects
    m.style_ts("ts", vdw_shell="1", name="other")
    assert "other_vdw" in stub.objects
    m.style_reset(quiet="1")
    assert set(stub.objects) == {"ts"}


def test_clear_restores_vdw_changed_by_style_ts(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    for a in stub.atoms:
        a["vdw"] = 0.5 + a["index"] / 10
    before = {a["index"]: a["vdw"] for a in stub.atoms}
    m.style_ts("ts")
    assert {a["index"]: a["vdw"] for a in stub.atoms} != before
    m.style_clear("ts", quiet="1")
    assert {a["index"]: a["vdw"] for a in stub.atoms} == before


def test_shell_keeps_every_hydrogen_with_key_hydrogens(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.style_ts("ts", hydrogens="key", keep=KEEP, vdw_shell="1")
    # H6 is hidden on the molecule, but the shell shows every hydrogen's sphere.
    assert {a["name"]: a["reps"] for a in stub.atoms if a["model"] == "ts"}["H6"] == 0
    hydrogens = {a["name"] for a in stub.atoms if a["model"] == "ts" and a["elem"] == "H"}
    shell = {a["name"]: a["reps"] for a in stub.atoms if a["model"] == "ts_vdw" and a["elem"] == "H"}
    assert set(shell) == hydrogens == {"H6", "H7"}
    spheres = 1 << 1
    assert all(reps & spheres for reps in shell.values())


def _shell_token(m, stub, name):
    return m.read_record(stub)["owned"][name]["marker"]["token"]


def test_style_ts_shells_under_two_names(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.style_ts("ts", vdw_shell="1")
    m.style_ts("ts", vdw_shell="1", name="alt")
    assert {"ts_vdw", "alt_vdw"} <= set(stub.objects)
    assert m.read_record(stub)["owned"]["alt_vdw"]["command"] == "style_ts@alt"
    first, alt = _shell_token(m, stub, "ts_vdw"), _shell_token(m, stub, "alt_vdw")
    m.style_ts("ts", vdw_shell="1", name="alt")
    assert _shell_token(m, stub, "ts_vdw") == first
    assert _shell_token(m, stub, "alt_vdw") != alt
    m.style_ts("ts", vdw_shell="0", name="alt")
    assert "ts_vdw" in stub.objects
    assert "alt_vdw" not in stub.objects
    assert _shell_token(m, stub, "ts_vdw") == first


def test_a_foreign_shell_name_is_refused_and_nothing_changes(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    stub.objects["ts_vdw"] = "object:molecule"
    with pytest.raises(m.CmdException, match="'ts_vdw' exists and was not created by styling"):
        m.style_ts("ts", vdw_shell="1")
    assert {a["vdw"] for a in stub.atoms} == {1.0}
    assert {a["color"] for a in stub.atoms} == {3}
    assert stub.atom_settings == {}


def test_orthoscopic_reminder(monkeypatch, capsys):
    m, _ = ts_stub(monkeypatch)
    m.style_ts("ts")
    assert "style_scene ortho=1" in capsys.readouterr().out
    m, _ = ts_stub(monkeypatch, settings={"orthoscopic": True})
    m.style_ts("ts")
    assert "style_scene ortho=1" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"obj": "nope"}, "'nope' is not a molecule object"),
        ({"hydrogens": "some"}, "hydrogens must be one of all, key"),
        ({"bonds": "thick"}, "bonds must be one of uniform, element"),
        ({"vdw_shell": "2"}, "vdw_shell must be 0 or 1"),
        ({"hydrogens": "key", "keep": "ts and name Q9"}, "keep matches no atoms of ts"),
        ({"keep": KEEP}, "keep applies only with hydrogens=key"),
    ],
)
def test_bad_arguments_change_nothing(monkeypatch, kwargs, message):
    m, stub = ts_stub(monkeypatch)
    args = {"obj": "ts", **kwargs}
    with pytest.raises(m.CmdException, match=message):
        m.style_ts(**args)
    assert {a["vdw"] for a in stub.atoms} == {1.0}
    assert not [c for c in stub.calls if c[0] in ("alter", "color", "set", "show", "hide")]


# ts_bond and ts_relabel

PAIR_1_5 = "ts_bond:1-5"


def test_label_offset_is_perpendicular_and_away():
    m = load_script()
    dx, dy = m.label_offset((0.0, 0.0), (2.0, 0.0), (1.0, -3.0))
    assert (dx, dy) == pytest.approx((0.0, 1.5))
    dx, dy = m.label_offset((0.0, 0.0), (0.0, 2.0), (5.0, 1.0))
    assert (dx, dy) == pytest.approx((-1.5, 0.0))


def test_label_offset_on_the_centre_takes_the_left_perpendicular():
    m = load_script()
    assert m.label_offset((0.0, 0.0), (2.0, 0.0), (1.0, 0.0)) == pytest.approx((0.0, 1.5))


def test_label_offset_of_a_bond_seen_end_on_points_away_from_the_centre():
    m = load_script()
    assert m.label_offset((1.0, 1.0), (1.0, 1.0), (1.0, 4.0), distance=2.0) == pytest.approx((0.0, -2.0))
    assert m.label_offset((1.0, 1.0), (1.0, 1.0), (1.0, 1.0)) == pytest.approx((0.0, 1.5))


def test_ts_bond_removes_a_bond_and_reset_restores_it(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 1)])
    assert m.ts_bond("ts and index 1", "ts and index 2", kind="breaking") == "ts_ts_1"
    assert ("ts", 1, 2, 1) not in stub.bonds
    m.style_reset(quiet="1")
    assert ("ts", 1, 2, 1) in stub.bonds
    assert "ts_ts_1" not in stub.objects


def test_style_clear_restores_the_bond_with_its_order_and_deletes_the_outputs(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 2), ("ts", 1, 4, 1)])
    m.ts_bond("ts and index 1", "ts and index 2")
    m.ts_bond("ts and index 4", "ts and index 1")
    assert stub.bonds == set()
    m.style_clear("ts", quiet="1")
    assert stub.bonds == {("ts", 1, 2, 2), ("ts", 1, 4, 1)}
    assert set(stub.objects) == {"ts"}
    record = m.read_record(stub)
    assert (record["objects"], record["owned"], record["accents"]["on_screen"]) == ({}, {}, {})


def test_ts_bond_records_the_removed_bond_and_the_pair(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 2)])
    m.ts_bond("ts and index 2", "ts and index 1")
    record = m.read_record(stub)
    assert record["objects"]["ts"]["bonds"] == [[1, 2, 2]]
    assert record["objects"]["ts"]["ts_pairs"] == {"ts_ts_1": [1, 2]}
    assert record["owned"]["ts_ts_1"]["command"] == "ts_bond:1-2"
    assert record["owned"]["ts_ts"]["command"] == "ts_group:ts_ts"
    assert stub.groups["ts_ts_1"] == "ts_ts"


def test_ts_bond_on_an_unbonded_pair_records_no_bond(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.ts_bond("ts and index 1", "ts and index 5")
    assert not [c for c in stub.calls if c[0] in ("unbond", "bond")]
    assert "bonds" not in m.read_record(stub)["objects"]["ts"]


def test_ts_bond_settings_and_colours(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.ts_bond("ts and index 1", "ts and index 5", colour="1")
    s = stub.object_settings["ts_ts_1"]
    assert (s["dash_radius"], s["dash_length"], s["dash_gap"], s["dash_color"]) == (
        0.06,
        0.18,
        0.16,
        "hp_st_ts_forming",
    )


@pytest.mark.parametrize(
    ("kind", "colour", "expected"),
    [("forming", "0", "hp_st_gray25"), ("breaking", "0", "hp_st_gray25"), ("breaking", "1", "hp_st_ts_breaking")],
)
def test_ts_bond_dash_colour(monkeypatch, kind, colour, expected):
    m, stub = ts_stub(monkeypatch)
    m.ts_bond("ts and index 1", "ts and index 5", kind=kind, colour=colour)
    assert stub.object_settings["ts_ts_1"]["dash_color"] == expected


def test_ts_bond_label_settings_and_position(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.ts_bond("ts and index 1", "ts and index 5")
    s = stub.object_settings["ts_ts_1"]
    assert {k: s[k] for k in ("label_distance_digits", "label_font_id", "label_size")} == {
        "label_distance_digits": 2,
        "label_font_id": 7,
        "label_size": 22,
    }
    assert (s["label_color"], s["label_outline_color"]) == ("hp_st_black", "hp_st_white")
    # C1 (1, 0) to C5 (1, 2.2): perpendicular along x, away from the centroid (2.2, 0.44).
    assert s["label_position"] == pytest.approx((-1.5, 0.0, 1.75))
    assert not [c for c in stub.calls if c[0] == "hide"]
    assert m.read_record(stub)["accents"]["on_screen"] == {"ts_ts_1": ["hp_st_gray25"]}


def test_ts_bond_without_a_label_hides_it(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.ts_bond("ts and index 1", "ts and index 5", label="0")
    # Hidden on the staged object, before it takes its final name.
    assert [a[0] for n, a, _ in stub.calls if n == "hide"] == ["labels"]
    assert not any(k.startswith("label_") for k in stub.object_settings["ts_ts_1"])


def test_ts_bond_argument_errors(monkeypatch):
    m, _stub = ts_stub(monkeypatch, second_object=True)
    with pytest.raises(m.CmdException, match="a1"):
        m.ts_bond("ts and elem C", "ts and index 5")
    with pytest.raises(m.CmdException, match="one object"):
        m.ts_bond("ts and index 1", "other and index 1")
    with pytest.raises(m.CmdException, match="kind"):
        m.ts_bond("ts and index 1", "ts and index 5", kind="partial")


@pytest.mark.parametrize(
    ("args", "kwargs", "message"),
    [
        (("ts and index 1", "ts and elem C"), {}, "a2 must select one atom, not 2"),
        (("ts and index 9", "ts and index 5"), {}, "a1 matches no atoms"),
        (("ts and index 1", "ts and index 9"), {}, "a2 matches no atoms"),
        (("ts and index 1", "ts and index 1"), {}, "a1 and a2 select the same atom"),
        (("ts and index 1", "ts and index 5"), {"colour": "2"}, "colour must be 0 or 1"),
        (("ts and index 1", "ts and index 5"), {"label": "yes"}, "label must be 0 or 1"),
    ],
)
def test_bad_ts_bond_arguments_change_nothing(monkeypatch, args, kwargs, message):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 5, 1)])
    with pytest.raises(m.CmdException, match=message):
        m.ts_bond(*args, **kwargs)
    assert stub.bonds == {("ts", 1, 5, 1)}
    assert set(stub.objects) == {"ts"}
    assert m.read_record(stub)["objects"] == {}


def test_an_atom_id_shared_by_two_atoms_is_refused(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 5, 1)])
    stub.atoms[2]["ID"] = 5  # H7 now shares C5's ID, so "id 5" would select both.
    with pytest.raises(m.CmdException, match="a2: atom ID 5 is not unique in ts"):
        m.ts_bond("ts and index 1", "ts and index 5")
    assert stub.bonds == {("ts", 1, 5, 1)}
    assert set(stub.objects) == {"ts"}


def test_illegal_target_name_changes_nothing(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 1)])
    stub.get_legal_name = lambda n: n + "_x"
    with pytest.raises(m.CmdException, match="not a legal PyMOL name"):
        m.ts_bond("ts and index 1", "ts and index 2")
    assert ("ts", 1, 2, 1) in stub.bonds
    assert m.read_record(stub)["objects"] == {}


def test_a_foreign_group_name_is_refused_and_nothing_changes(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 1)])
    stub.objects["ts_ts"] = "object:molecule"
    with pytest.raises(m.CmdException, match="'ts_ts' exists and was not created by styling"):
        m.ts_bond("ts and index 1", "ts and index 2")
    assert stub.bonds == {("ts", 1, 2, 1)}
    assert set(stub.objects) == {"ts", "ts_ts"}
    assert m.read_record(stub)["objects"] == {}
    # The refusal names a real option: another base succeeds where the default name is taken.
    assert m.ts_bond("ts and index 1", "ts and index 2", name="alt") == "alt_ts_1"
    assert stub.groups == {"alt_ts_1": "alt_ts"}
    assert "ts_ts" in stub.objects


def test_a_foreign_pair_name_is_skipped_not_refused(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 1)])
    stub.objects["ts_ts_1"] = "object:molecule"
    assert m.ts_bond("ts and index 1", "ts and index 2") == "ts_ts_2"


def test_name_replaces_the_object_in_both_derived_names(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    assert m.ts_bond("ts and index 1", "ts and index 5", "forming", "0", "1", "fig") == "fig_ts_1"
    assert m.ts_bond("ts and index 1", "ts and index 2", name="fig") == "fig_ts_2"
    assert set(stub.objects) == {"ts", "fig_ts", "fig_ts_1", "fig_ts_2"}
    assert stub.groups == {"fig_ts_1": "fig_ts", "fig_ts_2": "fig_ts"}
    record = m.read_record(stub)
    # The pairs stay under the target, so ts_relabel and style_clear find them whatever the base.
    assert record["objects"]["ts"]["ts_pairs"] == {"fig_ts_1": [1, 5], "fig_ts_2": [1, 2]}
    assert m.ts_relabel("ts") == 2


def test_a_bad_name_changes_nothing(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 1)])
    stub.get_legal_name = lambda n: n + "_x" if n.startswith("bad") else n
    with pytest.raises(m.CmdException, match="not a legal PyMOL name"):
        m.ts_bond("ts and index 1", "ts and index 2", name="bad")
    assert stub.bonds == {("ts", 1, 2, 1)}
    assert set(stub.objects) == {"ts"}


A1, A2 = "ts and index 1", "ts and index 2"


def _one_pair_under_two_names(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 2)])
    first = m.ts_bond(A1, A2)
    second = m.ts_bond(A1, A2, name="alt")
    return m, stub, first, second


def test_one_pair_under_two_names_keeps_two_objects(monkeypatch):
    m, stub, first, second = _one_pair_under_two_names(monkeypatch)
    assert (first, second) == ("ts_ts_1", "alt_ts_1")
    assert set(stub.objects) == {"ts", "ts_ts", "ts_ts_1", "alt_ts", "alt_ts_1"}
    assert stub.groups == {"ts_ts_1": "ts_ts", "alt_ts_1": "alt_ts"}
    record = m.read_record(stub)
    assert record["objects"]["ts"]["ts_pairs"] == {"ts_ts_1": [1, 2], "alt_ts_1": [1, 2]}
    assert {n: e["command"] for n, e in record["owned"].items()} == {
        "ts_ts": "ts_group:ts_ts",
        "ts_ts_1": "ts_bond:1-2",
        "alt_ts": "ts_group:alt_ts@alt",
        "alt_ts_1": "ts_bond:1-2@alt",
    }
    assert record["objects"]["ts"]["bonds"] == [[1, 2, 2]]


def test_name_equal_to_the_object_draws_the_unnamed_pair(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.ts_bond(A1, A2)
    assert m.ts_bond(A1, A2, name=" ts ") == "ts_ts_1"
    assert set(stub.objects) == {"ts", "ts_ts", "ts_ts_1"}


def test_rerun_under_one_name_replaces_only_its_pair(monkeypatch):
    m, stub, _first, _second = _one_pair_under_two_names(monkeypatch)
    alt_settings = dict(stub.object_settings["alt_ts_1"])
    assert m.ts_bond(A1, A2, kind="breaking", colour="1") == "ts_ts_1"
    assert stub.object_settings["ts_ts_1"]["dash_color"] == "hp_st_ts_breaking"
    assert stub.object_settings["alt_ts_1"] == alt_settings
    assert set(stub.objects) == {"ts", "ts_ts", "ts_ts_1", "alt_ts", "alt_ts_1"}
    assert m.read_record(stub)["objects"]["ts"]["ts_pairs"] == {"ts_ts_1": [1, 2], "alt_ts_1": [1, 2]}
    assert m.ts_bond(A1, A2, colour="1", name="alt") == "alt_ts_1"
    assert stub.object_settings["alt_ts_1"]["dash_color"] == "hp_st_ts_forming"
    assert stub.object_settings["ts_ts_1"]["dash_color"] == "hp_st_ts_breaking"
    assert m.read_record(stub)["objects"]["ts"]["ts_pairs"] == {"ts_ts_1": [1, 2], "alt_ts_1": [1, 2]}


def test_a_rerun_drops_only_the_pair_entry_of_the_object_it_replaced(monkeypatch):
    m, stub, _first, _second = _one_pair_under_two_names(monkeypatch)
    # The user replaces the named pair's object, so the rerun under that name draws a new one.
    stub.delete("alt_ts_1")
    stub.objects["alt_ts_1"] = "object:molecule"
    assert m.ts_bond(A1, A2, name="alt") == "alt_ts_2"
    assert m.read_record(stub)["objects"]["ts"]["ts_pairs"] == {"ts_ts_1": [1, 2], "alt_ts_2": [1, 2]}


def test_relabel_relabels_named_pairs(monkeypatch):
    m, stub, _first, _second = _one_pair_under_two_names(monkeypatch)
    stub.view = list(TURNED_VIEW)
    assert m.ts_relabel("ts") == 2
    assert m.read_record(stub)["objects"]["ts"]["ts_pairs"] == {"ts_ts_1": [1, 2], "alt_ts_1": [1, 2]}
    # C1 (1, 0) to H6 (2, 0) is unchanged by the turn, so both labels stay below the bond.
    assert stub.object_settings["alt_ts_1"]["label_position"] == pytest.approx((0.0, -1.5, 1.75))


def _version_1(stub):
    """Store the record as 0.5.0 filed it: version 1, every output under its plain command."""
    stored = stub._pymol.session.hp_styling
    stored["version"] = 1
    for entry in stored["owned"].values():
        entry["command"] = entry["command"].partition("@")[0]


def test_a_version_1_named_pair_is_rerun_under_its_name_and_relabelled(monkeypatch):
    m, stub, _first, _second = _one_pair_under_two_names(monkeypatch)
    _version_1(stub)
    assert stub._pymol.session.hp_styling["owned"]["alt_ts_1"]["command"] == "ts_bond:1-2"
    assert m.ts_bond(A1, A2, kind="breaking", colour="1", name="alt") == "alt_ts_1"
    assert stub.object_settings["alt_ts_1"]["dash_color"] == "hp_st_ts_breaking"
    assert stub.object_settings["ts_ts_1"]["dash_color"] == "hp_st_gray25"
    assert set(stub.objects) == {"ts", "ts_ts", "ts_ts_1", "alt_ts", "alt_ts_1"}
    record = m.read_record(stub)
    assert record["owned"]["alt_ts_1"]["command"] == "ts_bond:1-2@alt"
    assert record["owned"]["alt_ts"]["command"] == "ts_group:alt_ts@alt"
    assert record["objects"]["ts"]["ts_pairs"] == {"ts_ts_1": [1, 2], "alt_ts_1": [1, 2]}
    assert m.ts_relabel("ts") == 2


def test_a_version_1_named_shell_is_rerun_under_its_name(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.style_ts("ts", vdw_shell="1")
    m.style_ts("ts", vdw_shell="1", name="alt")
    _version_1(stub)
    first = stub._pymol.session.hp_styling["owned"]["ts_vdw"]["marker"]["token"]
    m.style_ts("ts", vdw_shell="0", name="alt")
    assert "alt_vdw" not in stub.objects
    assert m.read_record(stub)["owned"]["ts_vdw"]["marker"]["token"] == first


def _drawn_under_the_default_base(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 2)])
    m.ts_bond("ts and index 1", "ts and index 2")
    return m, stub, m.read_record(stub), set(stub.objects), dict(stub.groups)


def _fail_the_record_write(monkeypatch, m):
    def write(cmd, record):
        raise m.CmdException("injected record failure")

    monkeypatch.setattr(m, "write_record", write)


def test_a_failed_run_under_another_name_changes_nothing(monkeypatch):
    m, stub, before, objects, groups = _drawn_under_the_default_base(monkeypatch)
    _fail_the_record_write(monkeypatch, m)
    with pytest.raises(m.CmdException, match="injected record failure"):
        m.ts_bond("ts and index 1", "ts and index 2", name="fig")
    assert set(stub.objects) == objects
    assert stub.groups == groups == {"ts_ts_1": "ts_ts"}
    assert not any(n.startswith("fig") for n in stub.objects)
    assert stub.bonds == set()
    monkeypatch.undo()
    assert m.read_record(stub) == before


def test_a_run_under_another_name_in_a_failed_outer_transaction_is_undone(monkeypatch):
    m, stub, before, objects, groups = _drawn_under_the_default_base(monkeypatch)

    def outer():
        with m.Transaction(stub):
            assert m.ts_bond("ts and index 1", "ts and index 2", name="fig") == "fig_ts_1"
            raise RuntimeError("outer failure")

    with pytest.raises(RuntimeError, match="outer"):
        outer()
    assert set(stub.objects) == objects
    assert stub.groups == groups
    assert m.read_record(stub) == before


def test_a_group_left_without_pairs_goes_with_the_next_run(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.ts_bond("ts and index 1", "ts and index 5", name="fig")
    stub.delete("fig_ts_1")
    m.ts_bond("ts and index 1", "ts and index 2")
    assert set(stub.objects) == {"ts", "ts_ts", "ts_ts_1"}
    assert "fig_ts" not in m.read_record(stub)["owned"]


def test_style_clear_removes_outputs_under_both_bases_and_restores_the_bond(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 2), ("ts", 1, 4, 1)])
    m.ts_bond("ts and index 1", "ts and index 2")
    m.ts_bond("ts and index 1", "ts and index 4", name="fig")
    assert set(stub.objects) == {"ts", "ts_ts", "ts_ts_1", "fig_ts", "fig_ts_1"}
    m.style_clear("ts", quiet="1")
    assert set(stub.objects) == {"ts"}
    assert stub.bonds == {("ts", 1, 2, 2), ("ts", 1, 4, 1)}
    assert m.read_record(stub)["owned"] == {}


def test_rerun_on_the_same_pair_replaces(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.ts_bond("ts and index 1", "ts and index 5")
    m.ts_bond("ts and index 1", "ts and index 5", colour="1")
    assert [n for n in stub.objects if n.startswith("ts_ts_")] == ["ts_ts_1"]


def test_rerun_keeps_the_group_and_the_first_bond_record(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 5, 2)])
    m.ts_bond("ts and index 1", "ts and index 5")
    m.ts_bond("ts and index 5", "ts and index 1", colour="1")
    assert set(stub.objects) == {"ts", "ts_ts", "ts_ts_1"}
    assert stub.groups == {"ts_ts_1": "ts_ts"}
    assert stub.object_settings["ts_ts_1"]["dash_color"] == "hp_st_ts_forming"
    record = m.read_record(stub)
    assert record["objects"]["ts"]["bonds"] == [[1, 5, 2]]
    assert record["objects"]["ts"]["ts_pairs"] == {"ts_ts_1": [1, 5]}
    # The group was staged once, on the first run.
    assert len([a for n, a, _ in stub.calls if n == "group" and a[0].startswith("_hp_st_tmp_")]) == 1


def test_a_second_pair_gets_the_next_number_in_the_same_group(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 1)])
    assert m.ts_bond("ts and index 1", "ts and index 5") == "ts_ts_1"
    assert m.ts_bond("ts and index 1", "ts and index 2", kind="breaking") == "ts_ts_2"
    assert stub.groups == {"ts_ts_1": "ts_ts", "ts_ts_2": "ts_ts"}
    assert m.read_record(stub)["objects"]["ts"]["ts_pairs"] == {"ts_ts_1": [1, 5], "ts_ts_2": [1, 2]}
    m.style_reset(quiet="1")
    assert set(stub.objects) == {"ts"}
    assert stub.bonds == {("ts", 1, 2, 1)}


@pytest.mark.parametrize(
    "fail",
    [
        {"fail": {"distance": 1}},
        {"fail": {"group": 2}},
        {"fail": {"set_name": 2}},
        {"fail_after": {"unbond": 1}},
        {"fail": {"unbond": 1}},
    ],
)
def test_a_failure_partway_rolls_everything_back(monkeypatch, fail):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 2)])
    for table, entries in fail.items():
        getattr(stub, table).update(entries)
    with pytest.raises(m.CmdException, match="injected"):
        m.ts_bond("ts and index 1", "ts and index 2")
    assert stub.bonds == {("ts", 1, 2, 2)}
    assert set(stub.objects) == {"ts"}
    assert stub.groups == {}
    assert m.read_record(stub) == m._empty_record()


def test_a_failed_rerun_keeps_the_previous_object_and_record(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 2)])
    m.ts_bond("ts and index 1", "ts and index 2")
    before = m.read_record(stub)
    settings = dict(stub.object_settings["ts_ts_1"])
    stub.fail["distance"] = 2
    with pytest.raises(m.CmdException, match="injected distance failure"):
        m.ts_bond("ts and index 1", "ts and index 2", colour="1")
    assert set(stub.objects) == {"ts", "ts_ts", "ts_ts_1"}
    assert stub.groups == {"ts_ts_1": "ts_ts"}
    assert stub.object_settings["ts_ts_1"] == settings
    assert stub.bonds == set()
    assert m.read_record(stub) == before
    m.style_reset(quiet="1")
    assert stub.bonds == {("ts", 1, 2, 2)}


def test_a_rollback_does_not_bond_a_pair_that_is_still_bonded(monkeypatch):
    # PyMOL 3.2 adds a second bond when ``bond`` joins atoms already bonded.
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 2)])
    stub.fail["unbond"] = 1
    with pytest.raises(m.CmdException, match="injected unbond failure"):
        m.ts_bond("ts and index 1", "ts and index 2")
    assert not [c for c in stub.calls if c[0] == "bond"]


def test_reset_does_not_bond_a_pair_the_user_bonded_again(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 2)])
    m.ts_bond("ts and index 1", "ts and index 2")
    stub.bonds.add(("ts", 1, 2, 2))
    m.style_reset(quiet="1")
    assert not [c for c in stub.calls if c[0] == "bond"]
    assert stub.bonds == {("ts", 1, 2, 2)}


def test_reset_restores_the_recorded_order_of_a_pair_bonded_again_at_another_order(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 2)])
    m.ts_bond("ts and index 1", "ts and index 2")
    stub.bonds.add(("ts", 1, 2, 1))
    m.style_reset(quiet="1")
    assert stub.bonds == {("ts", 1, 2, 2)}


def test_a_pair_removed_twice_resets_to_its_original_order(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 2)])
    m.ts_bond("ts and index 1", "ts and index 2")
    stub.bonds.add(("ts", 1, 2, 1))
    m.ts_bond("ts and index 2", "ts and index 1")
    assert stub.bonds == set()
    assert m.read_record(stub)["objects"]["ts"]["bonds"] == [[1, 2, 2]]
    m.style_reset(quiet="1")
    assert stub.bonds == {("ts", 1, 2, 2)}


def test_a_failed_second_removal_rolls_back_to_the_bond_that_call_removed(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 2)])
    m.ts_bond("ts and index 1", "ts and index 2")
    stub.bonds.add(("ts", 1, 2, 1))
    stub.fail["distance"] = 2
    with pytest.raises(m.CmdException, match="injected distance failure"):
        m.ts_bond("ts and index 1", "ts and index 2", colour="1")
    assert stub.bonds == {("ts", 1, 2, 1)}
    assert m.read_record(stub)["objects"]["ts"]["bonds"] == [[1, 2, 2]]


def test_ts_relabel_follows_the_view(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 1)])
    m.ts_bond("ts and index 1", "ts and index 5")
    m.ts_bond("ts and index 1", "ts and index 2")
    # C1 (1, 0) to H6 (2, 0): perpendicular along y, away from the centroid's y of 0.44.
    assert stub.object_settings["ts_ts_2"]["label_position"] == pytest.approx((0.0, -1.5, 1.75))
    stub.view = list(TURNED_VIEW)
    assert m.ts_relabel("ts") == 2
    assert stub.object_settings["ts_ts_1"]["label_position"] == pytest.approx((1.5, 0.0, 1.75))
    assert stub.object_settings["ts_ts_2"]["label_position"] == pytest.approx((0.0, -1.5, 1.75))
    assert m.is_owned(stub, m.read_record(stub), "ts_ts_1")


def test_ts_relabel_skips_a_pair_object_the_user_replaced(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.ts_bond("ts and index 1", "ts and index 5")
    stub.delete("ts_ts_1")
    stub.objects["ts_ts_1"] = "object:molecule"
    assert m.ts_relabel("ts") == 0
    assert "ts_ts_1" not in m.read_record(stub)["objects"]["ts"]["ts_pairs"]


def test_ts_relabel_without_pairs(monkeypatch, capsys):
    m, _stub = ts_stub(monkeypatch)
    assert m.ts_relabel("ts") == 0
    assert "no ts_bond pairs" in capsys.readouterr().out


def _delete_atom(stub, index):
    stub.atoms = [a for a in stub.atoms if (a["model"], a["index"]) != ("ts", index)]


def test_relabel_skips_a_pair_with_a_deleted_atom(monkeypatch, capsys):
    m, stub = ts_stub(monkeypatch)
    m.ts_bond("ts and index 1", "ts and index 5")
    m.ts_bond("ts and index 2", "ts and index 3")
    _delete_atom(stub, 5)
    capsys.readouterr()
    assert m.ts_relabel("ts") == 1
    assert capsys.readouterr().out == "ts_relabel: ts_ts_1 skipped, atom 5 no longer exists\n"
    assert m.read_record(stub)["objects"]["ts"]["ts_pairs"] == {"ts_ts_2": [2, 3]}


def test_relabel_with_only_deleted_atoms_returns_zero(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.ts_bond("ts and index 1", "ts and index 5")
    _delete_atom(stub, 1)
    _delete_atom(stub, 5)
    assert m.ts_relabel("ts") == 0
    assert m.read_record(stub)["objects"]["ts"]["ts_pairs"] == {}


def test_relabel_rolls_back_when_a_later_pair_fails(monkeypatch, capsys):
    m, stub = ts_stub(monkeypatch)
    m.ts_bond("ts and index 1", "ts and index 5")
    m.ts_bond("ts and index 2", "ts and index 3")
    m.ts_bond("ts and index 1", "ts and index 4")
    # The second pair is skipped, so the third pair's set is the second one ts_relabel makes.
    _delete_atom(stub, 3)
    before = m.read_record(stub)
    first = stub.object_settings["ts_ts_1"]["label_position"]
    stub.view = list(TURNED_VIEW)
    stub.fail["set"] = stub.call_numbers["set"] + 2
    capsys.readouterr()
    with pytest.raises(m.CmdException, match="injected set failure"):
        m.ts_relabel("ts")
    assert stub.object_settings["ts_ts_1"]["label_position"] == first
    assert m.read_record(stub) == before
    assert "skipped" not in capsys.readouterr().out
