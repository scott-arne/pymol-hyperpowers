import pytest

from support.styling import StubCmd, install_stub, load_script


def setup(monkeypatch, **tables):
    stub = StubCmd(**tables)
    install_stub(monkeypatch, stub)
    return load_script(), stub


def two_atoms(obj):
    return [
        {
            "model": obj,
            "index": i,
            "ID": i,
            "elem": "C",
            "name": f"C{i}",
            "resn": "LIG",
            "resi": "1",
            "chain": "A",
            "segi": "",
            "color": 3,
            "vdw": 1.7,
            "ss": "L",
            "reps": 33,
            "coord": (float(i), 0.0, 0.0),
        }
        for i in (1, 2)
    ]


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
    stub._pymol.session.hp_styling = {"version": 2}
    with pytest.raises(m.CmdException, match=r"update pymol_styling\.py"):
        m.read_record(stub)
    stub._pymol.session.hp_styling = {"version": 0, "baseline": {"ambient": 0.1}}
    assert m.read_record(stub)["owned"] == {}
    assert m.read_record(stub)["baseline"] == {"ambient": 0.1}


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
    assert capsys.readouterr().out.strip() == "style_reset: restored 0 global settings and 1 objects"


def test_set_atoms_refuses_bond_settings(monkeypatch):
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=two_atoms("m"))
    with pytest.raises(m.CmdException, match="set_bonds"), m.Transaction(stub) as tx:
        tx.set_atoms("stick_radius", 0.15, "m")
    assert stub.atom_settings == {}


def test_reset_without_record(monkeypatch, capsys):
    m, _ = setup(monkeypatch)
    m.style_reset()
    assert capsys.readouterr().out.strip() == "style_reset: nothing recorded"
