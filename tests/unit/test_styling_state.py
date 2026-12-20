import copy
import importlib.util
import sys
import types

import pytest

from support.styling import SCRIPT_PATH, AtomProperties, setup, two_atoms


def fail_inside_transaction(m, stub, body):
    """Run ``body(tx)`` in a transaction and then fail, as a command that breaks partway does."""
    with m.Transaction(stub) as tx:
        body(tx)
        raise RuntimeError("boom")


def test_baseline_records_first_value_only(monkeypatch):
    m, stub = setup(monkeypatch, settings={"ambient": 0.14})
    with m.Transaction(stub) as tx:
        tx.set_global("ambient", 0.45)
    with m.Transaction(stub) as tx:
        tx.set_global("ambient", 1.0)
    assert m.read_record(stub)["baseline"] == {"ambient": 0.14}
    m.style_reset(quiet="1")
    assert stub.settings["ambient"] == 0.14
    assert m.read_record(stub)["baseline"] == {}


def test_failure_rolls_back_every_category(monkeypatch):
    m, stub = setup(monkeypatch, settings={"ambient": 0.14}, objects={"m": "object:molecule"}, atoms=two_atoms("m"))
    stub.enabled = {"m"}

    def body(tx):
        tx.set_global("ambient", 0.45)
        tx.set_object("stick_radius", 0.15, "m")
        tx.save_atoms("m")
        stub.alter("m", "color = 7")
        tx.set_enabled("m", False)

    with pytest.raises(RuntimeError):
        fail_inside_transaction(m, stub, body)
    assert stub.settings["ambient"] == 0.14
    assert "stick_radius" not in stub.object_settings.get("m", {})
    assert [a["color"] for a in stub.atoms] == [3, 3]
    assert all(a["p"].hp_st_color is None for a in stub.atoms)
    assert stub.enabled == {"m"}
    assert m.read_record(stub)["baseline"] == {}


def test_clear_restores_one_object_and_keeps_others(monkeypatch):
    m, stub = setup(
        monkeypatch,
        objects={"a": "object:molecule", "b": "object:molecule"},
        atoms=two_atoms("a") + two_atoms("b"),
    )
    with m.Transaction(stub) as tx:
        tx.set_object("stick_radius", 0.15, "a")
        tx.set_object("stick_radius", 0.15, "b")
        tx.save_atoms("a or b")
        stub.alter("a or b", "reps = 0")
    m.style_clear("a", quiet="1")
    assert [x["reps"] for x in stub.atoms if x["model"] == "a"] == [33, 33]
    assert [x["reps"] for x in stub.atoms if x["model"] == "b"] == [0, 0]
    assert "b" in m.read_record(stub)["objects"]


def test_object_deleted_by_user_is_skipped(monkeypatch, capsys):
    m, stub = setup(monkeypatch, settings={"ambient": 0.14}, objects={"a": "object:molecule"}, atoms=two_atoms("a"))
    with m.Transaction(stub) as tx:
        tx.set_global("ambient", 0.45)
        tx.set_object("stick_radius", 0.15, "a")
    del stub.objects["a"]
    m.style_reset()
    assert "a: no longer exists, skipped" in capsys.readouterr().out
    assert stub.settings["ambient"] == 0.14


def test_removed_bond_and_cell_are_restored(monkeypatch):
    atoms = two_atoms("m")
    atoms[1]["ID"] = 5
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=atoms, bonds={("m", 1, 5, 1)})
    with m.Transaction(stub) as tx:
        tx.record_bond("m", 1, 5, 1)
        stub.bonds.discard(("m", 1, 5, 1))
        tx.show_cell("m")
    assert stub.bonds == set()
    assert "m" in stub.cell
    m.style_reset(quiet="1")
    assert stub.bonds == {("m", 1, 5, 1)}
    assert "m" not in stub.cell
    assert m.read_record(stub)["objects"] == {}


def test_record_version(monkeypatch):
    m, stub = setup(monkeypatch)
    stub._pymol.session.hp_styling = {"version": 3}
    with pytest.raises(m.CmdException, match=r"update pymol_styling\.py"):
        m.read_record(stub)
    stub._pymol.session.hp_styling = {"version": 0, "baseline": {"ambient": 0.1}}
    assert m.read_record(stub)["owned"] == {}
    assert m.read_record(stub)["baseline"] == {"ambient": 0.1}
    assert m.read_record(stub)["version"] == 2


def _legacy_entry(command, kind="object:molecule"):
    return {"target": "1m17", "command": command, "marker": {"type": kind}}


def test_version_1_record_upgrades_named_keys(monkeypatch):
    m, stub = setup(monkeypatch)
    stub._pymol.session.hp_styling = {
        "version": 1,
        "baseline": {},
        "objects": {},
        "owned": {
            "1m17_surf": _legacy_entry("style_surface"),
            "pocket_surf": _legacy_entry("style_surface"),
            "x_ts_1": _legacy_entry("ts_bond:1-2", "object:measurement"),
            "p_mates": _legacy_entry("style_lattice", "object:group"),
            "p_m0300-1-1": _legacy_entry("style_lattice"),
            "p_m02000000": _legacy_entry("style_lattice"),
        },
        "preset": None,
        "accents": {},
    }
    rec = m.read_record(stub)
    assert rec["version"] == 2
    assert rec["owned"]["1m17_surf"]["command"] == "style_surface"
    assert rec["owned"]["pocket_surf"]["command"] == "style_surface@pocket"
    assert rec["owned"]["x_ts_1"]["command"] == "ts_bond:1-2@x"
    assert rec["owned"]["p_mates"]["command"] == "style_lattice@p"
    assert rec["owned"]["p_m0300-1-1"]["command"] == "style_lattice@p"
    assert rec["owned"]["p_m02000000"]["command"] == "style_lattice@p"
    # Only the copy changes: the session keeps what it stored until write_record.
    assert stub._pymol.session.hp_styling["owned"]["pocket_surf"]["command"] == "style_surface"


def test_unmatched_legacy_name_keeps_its_key(monkeypatch):
    m, stub = setup(monkeypatch)
    stub._pymol.session.hp_styling = {"version": 1, "owned": {"odd_name": _legacy_entry("style_surface")}}
    assert m.read_record(stub)["owned"]["odd_name"]["command"] == "style_surface"


def test_a_version_2_record_is_not_upgraded_again(monkeypatch):
    m, stub = setup(monkeypatch)
    stub._pymol.session.hp_styling = {"version": 2, "owned": {"pocket_surf": _legacy_entry("style_surface")}}
    assert m.read_record(stub)["owned"]["pocket_surf"]["command"] == "style_surface"


def test_nested_transaction_rolls_back_with_its_caller(monkeypatch):
    m, stub = setup(monkeypatch, settings={"ambient": 0.14, "direct": 0.45})

    def body(outer):
        with m.Transaction(stub) as inner:
            inner.set_global("direct", 0.5)
        outer.set_global("ambient", 0.45)

    with pytest.raises(RuntimeError):
        fail_inside_transaction(m, stub, body)
    assert (stub.settings["ambient"], stub.settings["direct"]) == (0.14, 0.45)


def test_commit_callbacks_run_only_after_the_outermost_exit(monkeypatch):
    m, stub = setup(monkeypatch)
    ran = []
    with m.Transaction(stub):
        with m.Transaction(stub) as inner:
            inner.on_commit(lambda: ran.append(1))
        assert ran == []
    assert ran == [1]


def test_atom_level_settings_restore_own_and_inherited(monkeypatch):
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=two_atoms("m"))
    stub.atom_settings = {("m", 1): {"sphere_scale": 0.3}}  # atom 2 inherits
    with m.Transaction(stub) as tx:
        tx.set_atoms("sphere_scale", 0.15, "m")
    m.style_reset(quiet="1")
    assert stub.atom_settings == {("m", 1): {"sphere_scale": 0.3}}


def three_bonded_atoms(obj):
    """Three atoms in a chain, 1-2-3 by index, whose IDs (30, 10, 20) differ from their indices."""
    first, second = two_atoms(obj)
    atoms = [first, second, {**second, "index": 3, "name": "C3"}]
    for atom, atom_id in zip(atoms, (30, 10, 20), strict=True):
        atom["ID"] = atom_id
    return atoms, {(obj, 10, 30, 1), (obj, 10, 20, 1)}


def test_bond_level_settings_restore_own_and_inherited(monkeypatch):
    atoms, bonds = three_bonded_atoms("m")
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=atoms, bonds=bonds)
    stub.bond_settings = {("m", 10, 30): {"stick_radius": 0.3}}  # bond 10-20 inherits
    with m.Transaction(stub) as tx:
        tx.set_bonds("stick_radius", 0.15, "m")
    with m.Transaction(stub) as tx:
        tx.set_bonds("stick_radius", 0.25, "m")
    assert stub.bond_settings == {("m", 10, 30): {"stick_radius": 0.25}, ("m", 10, 20): {"stick_radius": 0.25}}
    assert m.read_record(stub)["objects"]["m"]["bond_settings"] == {"stick_radius": [[10, 20, None], [10, 30, 0.3]]}
    m.style_reset(quiet="1")
    assert stub.bond_settings == {("m", 10, 30): {"stick_radius": 0.3}}


def test_bond_level_settings_roll_back_per_object(monkeypatch):
    atoms_a, bonds_a = three_bonded_atoms("a")
    atoms_b, bonds_b = three_bonded_atoms("b")
    m, stub = setup(
        monkeypatch,
        objects={"a": "object:molecule", "b": "object:molecule"},
        atoms=atoms_a + atoms_b,
        bonds=bonds_a | bonds_b,
    )
    stub.bond_settings = {("b", 10, 20): {"stick_radius": 0.3}}
    with m.Transaction(stub) as tx:
        tx.set_bonds("stick_radius", 0.15, "a or b")
    record = m.read_record(stub)["objects"]
    assert record["a"]["bond_settings"] == {"stick_radius": [[10, 20, None], [10, 30, None]]}
    assert record["b"]["bond_settings"] == {"stick_radius": [[10, 20, 0.3], [10, 30, None]]}
    with pytest.raises(RuntimeError):
        fail_inside_transaction(m, stub, lambda tx: tx.set_bonds("stick_radius", 0.5, "a or b"))
    assert all(v == {"stick_radius": 0.15} for v in stub.bond_settings.values())
    assert len(stub.bond_settings) == 4
    m.style_clear("b", quiet="1")
    assert stub.bond_settings == {
        ("a", 10, 20): {"stick_radius": 0.15},
        ("a", 10, 30): {"stick_radius": 0.15},
        ("b", 10, 20): {"stick_radius": 0.3},
    }


def test_removed_bond_comes_back_with_its_original_setting(monkeypatch):
    atoms, bonds = three_bonded_atoms("m")
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=atoms, bonds=bonds)
    stub.bond_settings = {("m", 10, 30): {"stick_radius": 0.3}}
    with m.Transaction(stub) as tx:
        tx.set_bonds("stick_radius", 0.15, "m")
    with m.Transaction(stub) as tx:
        tx.record_bond("m", 10, 30, 1)
        stub.unbond("(m) and id 10", "(m) and id 30")
    assert ("m", 10, 30) not in stub.bond_settings
    m.style_reset(quiet="1")
    assert ("m", 10, 30, 1) in stub.bonds
    assert stub.bond_settings == {("m", 10, 30): {"stick_radius": 0.3}}


def bonded_chain(obj, n_bonds):
    """``n_bonds + 1`` atoms bonded in a chain, IDs (and indices) from 1, and the bonds between them."""
    template = two_atoms(obj)[0]
    atoms = [{**template, "index": i, "ID": i, "name": f"C{i}"} for i in range(1, n_bonds + 2)]
    return atoms, {(obj, i, i + 1, 1) for i in range(1, n_bonds + 1)}


def calls_named(stub, name, since=0):
    return [call for call in stub.calls[since:] if call[0] == name]


@pytest.mark.parametrize("original", [None, 0.2])
def test_uniform_set_bonds_uses_one_call(monkeypatch, original):
    atoms, bonds = bonded_chain("m", 50)
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=atoms, bonds=bonds)
    if original is not None:
        stub.bond_settings = {(b[0], b[1], b[2]): {"stick_radius": original} for b in bonds}
    before = copy.deepcopy(stub.bond_settings)
    applied = []

    def body(tx):
        start = len(stub.calls)
        tx.set_bonds("stick_radius", 0.15, "m")
        assert len(calls_named(stub, "set_bond", start)) == 1
        assert all(v == {"stick_radius": 0.15} for v in stub.bond_settings.values())
        assert len(stub.bond_settings) == 50
        applied.append(len(stub.calls))

    with pytest.raises(RuntimeError):
        fail_inside_transaction(m, stub, body)
    assert stub.bond_settings == before
    rollback = calls_named(stub, "set_bond", applied[0]) + calls_named(stub, "unset_bond", applied[0])
    assert len(rollback) == 1
    # Reset restores the recorded originals the same way.
    with m.Transaction(stub) as tx:
        tx.set_bonds("stick_radius", 0.15, "m")
    start = len(stub.calls)
    m.style_reset(quiet="1")
    assert stub.bond_settings == before
    assert len(calls_named(stub, "set_bond", start)) + len(calls_named(stub, "unset_bond", start)) == 1


def test_mixed_set_bonds_restores_each_bond(monkeypatch):
    atoms, bonds = bonded_chain("m", 10)
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=atoms, bonds=bonds)
    stub.bond_settings = {("m", i, i + 1): {"stick_radius": 0.2} for i in range(1, 11, 2)}
    before = copy.deepcopy(stub.bond_settings)
    with pytest.raises(RuntimeError):
        fail_inside_transaction(m, stub, lambda tx: tx.set_bonds("stick_radius", 0.15, "m"))
    assert stub.bond_settings == before
    with m.Transaction(stub) as tx:
        tx.set_bonds("stick_radius", 0.15, "m")
    assert len(stub.bond_settings) == 10
    m.style_reset(quiet="1")
    assert stub.bond_settings == before


def test_uniform_bond_restore_leaves_other_bonds_between_the_atoms(monkeypatch):
    # A per-bond record, as every version writes it, whose atoms have since gained a bond of their own.
    atoms, bonds = bonded_chain("m", 4)
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=atoms, bonds=bonds)
    with m.Transaction(stub) as tx:
        tx.set_bonds("stick_radius", 0.15, "m")
    assert m.read_record(stub)["objects"]["m"]["bond_settings"] == {
        "stick_radius": [[1, 2, None], [2, 3, None], [3, 4, None], [4, 5, None]]
    }
    stub.bonds.add(("m", 1, 5, 1))
    stub.bond_settings[("m", 1, 5)] = {"stick_radius": 0.4}
    m.style_reset(quiet="1")
    assert stub.bond_settings == {("m", 1, 5): {"stick_radius": 0.4}}


def test_uniform_bond_restore_with_a_missing_bond_restores_the_rest(monkeypatch):
    atoms, bonds = bonded_chain("m", 4)
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=atoms, bonds=bonds)
    with m.Transaction(stub) as tx:
        tx.set_bonds("stick_radius", 0.15, "m")
    stub.unbond("(m) and id 2", "(m) and id 3")
    start = len(stub.calls)
    m.style_reset(quiet="1")
    assert stub.bond_settings == {}
    # Bond by bond, as before, so that a bond PyMOL refuses is reported on its own.
    assert len(calls_named(stub, "unset_bond", start)) == 4


def styled_chain_with_own_bonds(monkeypatch, own_bonds):
    """A chain styled from a uniform 0.2, whose atoms then gained the user's ``own_bonds``, ``(ID1, ID2)`` to value.

    :returns: The module, the stub, and every bond's value of ``stick_radius`` a reset must give back.
    """
    atoms, bonds = bonded_chain("m", 4)
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=atoms, bonds=bonds)
    stub.bond_settings = {(obj, id1, id2): {"stick_radius": 0.2} for obj, id1, id2, _ in bonds}
    expected = copy.deepcopy(stub.bond_settings)
    with m.Transaction(stub) as tx:
        tx.set_bonds("stick_radius", 0.15, "m")
    for (id1, id2), value in own_bonds.items():
        stub.bonds.add(("m", id1, id2, 1))
        if value is not None:
            stub.bond_settings[("m", id1, id2)] = {"stick_radius": value}
            expected[("m", id1, id2)] = {"stick_radius": value}
    return m, stub, expected


@pytest.mark.parametrize("own", [None, 0.4])
def test_bulk_restore_failing_after_mutation_keeps_unrecorded_bonds(monkeypatch, capsys, own):
    m, stub, expected = styled_chain_with_own_bonds(monkeypatch, {(1, 5): own})
    # The reset's single set_bond reaches bond 1-5 too, and raises after acting.
    stub.fail_after = {"set_bond": stub.call_numbers["set_bond"] + 1}
    m.style_reset(quiet="1")
    assert stub.bond_settings == expected
    assert "not restored" not in capsys.readouterr().out


@pytest.mark.parametrize("own", [None, 0.4])
def test_failed_unrecorded_bond_repair_still_restores_the_rest(monkeypatch, capsys, own):
    # Bonds come back in ID order, so 1-3 is repaired before 1-5.
    m, stub, expected = styled_chain_with_own_bonds(monkeypatch, {(1, 3): 0.5, (1, 5): own})
    set_bond = stub.set_bond

    def refuse_bond_1_3(name, value, selection1, selection2=None, *args, **kwargs):
        # PyMOL refusing one bond every time: its repair and any later attempt raise alike.
        if (selection1, selection2) == ("(m) and id 1", "(m) and id 3"):
            raise m.CmdException("injected refusal")
        set_bond(name, value, selection1, selection2, *args, **kwargs)

    monkeypatch.setattr(stub, "set_bond", refuse_bond_1_3)
    m.style_reset(quiet="1")
    # 1-3 keeps the value the single call gave it, and the reset says so.
    expected[("m", 1, 3)] = {"stick_radius": 0.2}
    assert stub.bond_settings == expected
    assert "m: stick_radius on bond 1-3 not restored (injected refusal)" in capsys.readouterr().out


@pytest.mark.parametrize("extra", [None, 0.4])
def test_uniform_restore_gives_an_extra_bond_its_own_value_back(monkeypatch, extra):
    # Uniform recorded originals (0.2) restore with one call, which reaches bond 1-5 too.
    m, stub, expected = styled_chain_with_own_bonds(monkeypatch, {(1, 5): extra})
    m.style_reset(quiet="1")
    assert stub.bond_settings == expected


def test_copy_scan_skips_unstyled_objects(monkeypatch):
    plain = [f"p{i}" for i in range(10)]
    m, stub = setup(
        monkeypatch,
        objects=dict.fromkeys(["m", *plain], "object:molecule"),
        atoms=[a for name in ["m", *plain] for a in two_atoms(name)],
    )
    with m.Transaction(stub) as tx:
        tx.set_atoms("sphere_scale", 0.15, "m")
    stub.create("copy", "m")
    start = len(stub.calls)
    assert m.copied_atom_records(stub, m.read_record(stub)) == {"copy": ["sphere_scale"]}
    # One read of every atom, not one per object: each separate selection costs a pass over the session.
    assert len(calls_named(stub, "iterate", start)) == 1


def test_reset_restores_copies_of_styled_objects(monkeypatch):
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=two_atoms("m"))
    stub.atom_settings = {("m", 1): {"sphere_scale": 0.3}}
    with m.Transaction(stub) as tx:
        tx.save_atoms("m")
        stub.alter("m", "color = 7")
        tx.set_atoms("sphere_scale", 0.15, "m")
    stub.create("copy", "m")
    m.style_reset(quiet="1")
    copied = [a for a in stub.atoms if a["model"] == "copy"]
    assert [a["color"] for a in copied] == [3, 3]
    assert all(not a["p"].all for a in stub.atoms)
    assert stub.atom_settings == {("m", 1): {"sphere_scale": 0.3}, ("copy", 1): {"sphere_scale": 0.3}}
    # The copy's next styling takes its own state as the original, not the one it inherited.
    stub.alter("copy", "color = 4")
    with m.Transaction(stub) as tx:
        tx.save_atoms("copy")
        stub.alter("copy", "color = 9")
    m.style_reset(quiet="1")
    assert [a["color"] for a in copied] == [4, 4]


def test_reset_restores_a_copy_after_its_source_was_cleared(monkeypatch, capsys):
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=two_atoms("m"))
    with m.Transaction(stub) as tx:
        tx.save_atoms("m")
        stub.alter("m", "color = 7")
    stub.create("copy", "m")
    m.style_clear("m", quiet="1")
    assert m.read_record(stub)["objects"] == {}
    m.style_reset()
    assert [a["color"] for a in stub.atoms] == [3, 3, 3, 3]
    assert capsys.readouterr().out.splitlines() == [
        "style_reset: restored 0 global settings and 1 objects",
        "restored: copy",
    ]


def test_set_atoms_refuses_bond_settings(monkeypatch):
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=two_atoms("m"))
    with pytest.raises(m.CmdException, match="set_bonds"), m.Transaction(stub) as tx:
        tx.set_atoms("stick_radius", 0.15, "m")
    assert stub.atom_settings == {}


def test_reset_without_record(monkeypatch, capsys):
    m, _ = setup(monkeypatch)
    m.style_reset()
    assert capsys.readouterr().out.strip() == "style_reset: nothing recorded"


def test_reinitialize_starts_a_fresh_record(monkeypatch):
    m, stub = setup(monkeypatch, objects={"a": "object:molecule"}, atoms=two_atoms("a"), bonds={("a", 1, 2, 1)})
    assert m.style_ligand("a", quiet="1") == "hp_st_accent_1"
    stub.reinitialize()
    stub.objects["b"] = "object:molecule"
    stub.atoms.extend({**atom, "p": AtomProperties()} for atom in two_atoms("b"))
    stub.bonds.add(("b", 1, 2, 1))
    # The record from before the reinitialize would hold accent 1 for the deleted object's ligand.
    assert m.style_ligand("b", quiet="1") == "hp_st_accent_1"
    assert list(m.read_record(stub)["objects"]) == ["b"]
    assert set(m.COLOURS) <= set(stub.colors)


def test_present_colours_keep_the_record(monkeypatch):
    m, stub = setup(monkeypatch, settings={"ambient": 0.14})
    with m.Transaction(stub) as tx:
        tx.set_global("ambient", 0.45)
    before = m.read_record(stub)
    stub.calls.clear()
    assert m.ensure_session(stub) is False
    assert m.read_record(stub) == before
    assert not [c for c in stub.calls if c[0] == "set_color"]


def test_reinitialize_redefines_the_colours_and_empties_the_record(monkeypatch):
    m, stub = setup(monkeypatch, settings={"ambient": 0.14})
    with m.Transaction(stub) as tx:
        tx.set_global("ambient", 0.45)
    # reinitialize leaves no hp_st_ colour defined.
    stub.colors.clear()
    assert m.ensure_session(stub) is True
    assert set(m.COLOURS) <= set(stub.colors)
    assert stub._pymol.session.hp_styling == {
        "version": 2,
        "baseline": {},
        "objects": {},
        "owned": {},
        "preset": None,
        "accents": {},
    }


def test_a_colour_set_upgrade_keeps_the_record(monkeypatch):
    m, stub = setup(monkeypatch, settings={"ambient": 0.14})
    with m.Transaction(stub) as tx:
        tx.set_global("ambient", 0.45)
    before = m.read_record(stub)
    assert before["baseline"]
    # A .pse saved before the element colours existed has the record and only the older colours.
    for name in [n for n in m.COLOURS if n.startswith("hp_st_el_")]:
        del stub.colors[name]
    assert any(n.startswith("hp_st_el_") for n in m.COLOURS)
    assert m.ensure_session(stub) is False
    assert m.read_record(stub) == before
    assert set(m.COLOURS) <= set(stub.colors)
    defined = [c[1][0] for c in stub.calls if c[0] == "set_color"]
    assert defined
    assert all(n.startswith("hp_st_el_") for n in defined)


COMMANDS = {
    "style_reset": (),
    "style_clear": ("m",),
    "style_frame": ("m",),
    "style_fit": ("m",),
    "style_tidy_ss": ("m",),
    "style_render": ("out.png",),
    "style_blur": ("out.png",),
    "style_scene": (),
    "style_chains": ("m",),
    "style_ligand": ("m",),
    "style_complex": ("m",),
    "style_grid": ("m",),
    "style_lattice": ("m",),
    "style_surface": ("m",),
    "style_esp": ("m",),
    "style_ts": ("m",),
    "ts_bond": ("m", "m"),
    "ts_relabel": ("m",),
}


def test_the_session_check_covers_every_registered_command(monkeypatch):
    registered = {}
    fake_cmd = types.SimpleNamespace(
        set_color=lambda name, rgb: None,
        get_color_index=lambda name: -1,
        extend=registered.__setitem__,
        _pymol=types.SimpleNamespace(session=types.SimpleNamespace()),
    )
    monkeypatch.setitem(sys.modules, "pymol", types.SimpleNamespace(cmd=fake_cmd))
    spec = importlib.util.spec_from_file_location("pymol_styling_registered", SCRIPT_PATH)
    assert spec is not None
    assert spec.loader is not None
    spec.loader.exec_module(importlib.util.module_from_spec(spec))
    assert set(registered) == set(COMMANDS)


@pytest.mark.parametrize("command", sorted(COMMANDS))
def test_every_command_checks_the_session_first(monkeypatch, command):
    m, stub = setup(monkeypatch)

    class CheckedError(Exception):
        pass

    def check(cmd):
        assert cmd is stub
        assert not stub.calls, stub.calls
        raise CheckedError

    monkeypatch.setattr(m, "ensure_session", check)
    with pytest.raises(CheckedError):
        getattr(m, command)(*COMMANDS[command])


def surface_output_stub(monkeypatch):
    """A molecule ``m`` with a recorded setting, and an owned output ``m_surf`` made from it."""
    m, stub = setup(
        monkeypatch,
        objects={"m": "object:molecule", "m_surf": "object:molecule"},
        atoms=two_atoms("m") + two_atoms("m_surf"),
    )
    with m.Transaction(stub) as tx:
        tx.set_object("stick_radius", 0.15, "m")
    record = m.read_record(stub)
    record["owned"]["m_surf"] = {"target": "m", "command": "style_surface", "marker": m.owned_marker(stub, "m_surf")}
    m.write_record(stub, record)
    return m, stub


def test_clear_with_only_outputs_names_them_and_restores_nothing(monkeypatch, capsys):
    m, stub = surface_output_stub(monkeypatch)
    record = m.read_record(stub)
    record["objects"].pop("m")
    m.write_record(stub, record)
    m.style_clear("m")
    out = capsys.readouterr().out
    assert "style_clear: restored m" not in out
    assert "deleted: m_surf" in out.splitlines()


def test_clear_with_nothing_names_the_object(monkeypatch, capsys):
    m, _ = setup(monkeypatch)
    m.style_clear("zzz")
    assert capsys.readouterr().out == "style_clear: nothing recorded for zzz\n"


def test_clear_lists_restored_and_deleted(monkeypatch, capsys):
    m, _ = surface_output_stub(monkeypatch)
    m.style_clear("m")
    assert capsys.readouterr().out.splitlines() == ["style_clear: restored m", "deleted: m_surf"]


def test_reset_lists_restored_and_deleted(monkeypatch, capsys):
    m, _ = surface_output_stub(monkeypatch)
    m.style_reset()
    lines = capsys.readouterr().out.splitlines()
    assert "restored: m" in lines
    assert "deleted: m_surf" in lines
    assert lines.index("restored: m") < lines.index("deleted: m_surf")


def test_quiet_reset_and_clear_print_no_lists(monkeypatch, capsys):
    m, _ = surface_output_stub(monkeypatch)
    m.style_clear("m", quiet="1")
    assert capsys.readouterr().out == ""
    m, _ = surface_output_stub(monkeypatch)
    m.style_reset(quiet="1")
    assert capsys.readouterr().out == ""


REPLACED_NOTE = "m_surf: changed since styling created it, left in place"


def _replace_surface_with_user_object(stub):
    # The user replaces the output with an object of their own, which carries no token.
    for atom in stub.atoms:
        if atom["model"] == "m_surf":
            atom["p"] = AtomProperties()


def test_first_touch_drop_prints_its_note(monkeypatch, capsys):
    m, stub = surface_output_stub(monkeypatch)
    _replace_surface_with_user_object(stub)
    with m.Transaction(stub) as tx:
        tx.set_object("stick_radius", 0.3, "m_surf")
    assert REPLACED_NOTE in capsys.readouterr().out
    assert "m_surf" not in m.read_record(stub)["owned"]


@pytest.mark.parametrize(
    "run",
    [lambda m: m.style_reset(quiet="1"), lambda m: m.style_clear("m", quiet="1")],
    ids=["reset", "clear"],
)
def test_quiet_reset_and_clear_still_print_notes(monkeypatch, capsys, run):
    m, stub = surface_output_stub(monkeypatch)
    _replace_surface_with_user_object(stub)
    run(m)
    assert capsys.readouterr().out.splitlines() == [REPLACED_NOTE]


def test_quiet_reset_still_reports_a_missing_output(monkeypatch, capsys):
    m, stub = surface_output_stub(monkeypatch)
    stub.delete("m_surf")
    m.style_reset(quiet="1")
    assert capsys.readouterr().out.splitlines() == ["m_surf: no longer exists, dropped"]


def test_first_touch_drop_stays_silent_when_rolled_back(monkeypatch, capsys):
    m, stub = surface_output_stub(monkeypatch)
    _replace_surface_with_user_object(stub)
    with pytest.raises(RuntimeError, match="boom"):
        fail_inside_transaction(m, stub, lambda tx: tx.set_object("stick_radius", 0.3, "m_surf"))
    assert capsys.readouterr().out == ""
    assert "m_surf" in m.read_record(stub)["owned"]


def _remove_bond(tx, stub):
    tx.record_bond("m", 10, 20, 1)
    stub.unbond("(m) and id 10", "(m) and id 20")


RECORDING_METHODS = {
    "set_global": lambda tx, stub: tx.set_global("ambient", 0.45),
    "set_object": lambda tx, stub: tx.set_object("stick_radius", 0.15, "m"),
    "unset_object": lambda tx, stub: tx.unset_object("sphere_scale", "m"),
    "set_atoms": lambda tx, stub: tx.set_atoms("cartoon_color", "hp_st_gray85", "m"),
    "set_bonds": lambda tx, stub: tx.set_bonds("stick_radius", 0.15, "m"),
    "save_atoms": lambda tx, stub: tx.save_atoms("m"),
    "set_enabled": lambda tx, stub: tx.set_enabled("m", False),
    "save_cell": lambda tx, stub: tx.save_cell("m"),
    "show_cell": lambda tx, stub: tx.show_cell("m"),
    "record_bond": _remove_bond,
}


def _stub_state(stub):
    # A property restored to None reads as never set, so compare ``p.all`` and not the namespace.
    atoms = [{**{k: v for k, v in a.items() if k != "p"}, "p": a["p"].all} for a in stub.atoms]
    return copy.deepcopy(
        {
            "settings": stub.settings,
            "object_settings": stub.object_settings,
            "atom_settings": stub.atom_settings,
            "bond_settings": stub.bond_settings,
            "bonds": stub.bonds,
            "enabled": stub.enabled,
            "cell": stub.cell,
            "atoms": atoms,
        }
    )


@pytest.mark.parametrize("method", RECORDING_METHODS)
def test_every_recording_method_rolls_back(monkeypatch, method):
    atoms, bonds = three_bonded_atoms("m")
    m, stub = setup(
        monkeypatch,
        settings={"ambient": 0.14},
        object_settings={"m": {"sphere_scale": 0.5}},
        objects={"m": "object:molecule"},
        atoms=atoms,
        bonds=bonds,
    )
    stub.enabled = {"m"}
    before = _stub_state(stub)
    with pytest.raises(RuntimeError):
        fail_inside_transaction(m, stub, lambda tx: RECORDING_METHODS[method](tx, stub))
    assert _stub_state(stub) == before


def test_reset_restores_space_and_background(monkeypatch):
    m, stub = setup(monkeypatch, settings={"bg_rgb": "black"})
    # The stub does not model the colour space: show the probe as cmyk draws pure blue.
    stub.get_color_tuple = lambda name, *args, **kwargs: (0.076, 0.171, 0.618)
    m.style_scene(quiet="1")
    stub.calls.clear()
    m.style_reset(quiet="1")
    restored = {name: args[0] for name, args, _ in stub.calls if name in ("space", "bg_color")}
    assert restored == {"space": "cmyk", "bg_color": "black"}
