import pytest

from support.styling import AtomProperties, load_script, setup, two_atoms

PRIVATE = ("_hp_st_tmp_", "_hp_st_bak_")


def add_molecule(stub, name):
    """Add a two-atom molecule object ``name`` that no styling command created."""
    stub.objects[name] = "object:molecule"
    stub.atoms.extend({**atom, "p": AtomProperties()} for atom in two_atoms(name))


def make(stub, name):
    add_molecule(stub, name)
    return name


def first_atom(stub, obj):
    return next(a for a in stub.atoms if a["model"] == obj)


def private_names(stub):
    return [n for n in stub.objects if n.startswith(PRIVATE)]


def rerun_surface(m, stub):
    with m.Transaction(stub) as tx:
        m.replace_outputs(tx, "m", "style_surface", lambda temp: {make(stub, temp("surf")): "m_surf"})


def owned_surface(monkeypatch):
    """A session holding molecule ``m`` and its owned output ``m_surf``, made through ``replace_outputs``."""
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=two_atoms("m"))
    rerun_surface(m, stub)
    return m, stub, m.read_record(stub)


def test_illegal_derived_name_is_refused(monkeypatch):
    m, stub = setup(monkeypatch)
    stub.get_legal_name = lambda n: n.replace("+", "_")
    with pytest.raises(m.CmdException, match="'a\\+b_surf' is not a legal PyMOL name; pass name="):
        m.derived_name(stub, "a+b", "surf")
    assert m.derived_name(stub, "a+b", "surf", base="ab") == "ab_surf"


def test_derived_name_strips_the_base(monkeypatch):
    m, stub = setup(monkeypatch)
    assert m.derived_name(stub, "m", "surf", base=" pocket ") == "pocket_surf"
    assert m.derived_name(stub, "m", "surf", base="  ") == "m_surf"


def test_output_key():
    m = load_script()
    assert m.output_key("style_surface", "m", "") == "style_surface"
    assert m.output_key("style_surface", "m", "m") == "style_surface"
    assert m.output_key("style_surface", "m", "pocket") == "style_surface@pocket"


def test_key_strips_the_name():
    m = load_script()
    assert m.output_key("style_surface", "m", " pocket ") == "style_surface@pocket"
    assert m.output_key("style_surface", "m", " m ") == "style_surface"
    assert m.output_key("style_surface", "m", "   ") == "style_surface"


def test_non_molecule_target_is_refused(monkeypatch):
    m, stub = setup(monkeypatch, objects={"mp": "object:map"})
    with pytest.raises(m.CmdException, match="'mp' is not a molecule object"):
        m.require_molecule(stub, "mp")


def test_foreign_object_with_derived_name_is_refused(monkeypatch):
    m, stub = setup(monkeypatch, objects={"m_surf": "object:molecule"}, atoms=two_atoms("m_surf"))
    with pytest.raises(m.CmdException, match="'m_surf' exists and was not created by styling"):
        m.claim(stub, m.read_record(stub), "m_surf", "m", "style_surface")


def test_user_replacement_under_owned_name_is_foreign(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)
    stub.delete("m_surf")
    add_molecule(stub, "m_surf")  # the user's own object, no token
    assert not m.is_owned(stub, m.read_record(stub), "m_surf")
    m.style_reset(quiet="1")
    assert "m_surf" in stub.objects


def test_h_add_on_a_surface_copy_keeps_it_owned(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)
    stub.add_atoms("m_surf", 2)  # new atoms carry no p.hp_st_owner
    assert m.is_owned(stub, m.read_record(stub), "m_surf")
    m.style_reset(quiet="1")
    assert "m_surf" not in stub.objects


def test_stub_add_atoms_on_an_empty_object_says_so(monkeypatch):
    _m, stub = setup(monkeypatch, objects={"e": "object:molecule"})
    with pytest.raises(ValueError, match="add_atoms: e has no atoms to attach hydrogens to"):
        stub.add_atoms("e", 2)


def test_stub_add_atoms_copies_the_highest_index_atom(monkeypatch):
    first, second = two_atoms("m")
    # IDs apart from indices, so that numbering from the wrong maximum shows.
    first, second = {**first, "ID": 10}, {**second, "ID": 20, "resi": "2"}
    _m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=[second, first])  # out of index order
    stub.add_atoms("m", 2)
    added = [a for a in stub.atoms if a["model"] == "m" and a["elem"] == "H"]
    assert [(a["index"], a["ID"], a["name"]) for a in added] == [(3, 21, "H3"), (4, 22, "H4")]
    assert {a["resi"] for a in added} == {"2"}
    assert all(not a["p"].all for a in added)


def test_atoms_with_another_token_make_an_output_foreign(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)
    first_atom(stub, "m_surf")["p"].hp_st_owner = "another"
    assert not m.is_owned(stub, m.read_record(stub), "m_surf")
    m.style_reset(quiet="1")
    assert "m_surf" in stub.objects


def test_atoms_without_any_token_make_an_output_foreign(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)
    for a in stub.atoms:
        if a["model"] == "m_surf":
            a["p"].hp_st_owner = ""
    assert not m.is_owned(stub, m.read_record(stub), "m_surf")


# The rerun's renames: 1 moves the previous m_surf to its backup, 2 moves the temporary to m_surf.
@pytest.mark.parametrize("rename", [1, 2])
def test_set_name_that_renames_then_raises_is_undone(monkeypatch, rename):
    m, stub, _ = owned_surface(monkeypatch)
    token_before = first_atom(stub, "m_surf")["p"].hp_st_owner
    stub.fail_after = {"set_name": stub.call_numbers.get("set_name", 0) + rename}
    with pytest.raises(m.CmdException, match="injected set_name failure after acting"):
        rerun_surface(m, stub)
    assert "m_surf" in stub.objects
    assert first_atom(stub, "m_surf")["p"].hp_st_owner == token_before
    assert m.is_owned(stub, m.read_record(stub), "m_surf")
    assert private_names(stub) == []


def test_rerun_replaces_and_leaves_no_temporaries_or_backups(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)
    rerun_surface(m, stub)
    assert private_names(stub) == []
    assert m.is_owned(stub, m.read_record(stub), "m_surf")


def test_failure_during_rename_keeps_previous_output(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)
    token_before = first_atom(stub, "m_surf")["p"].hp_st_owner
    stub.fail = {"set_name": stub.call_numbers.get("set_name", 0) + 2}  # second rename of the rerun
    with pytest.raises(m.CmdException):
        rerun_surface(m, stub)
    assert first_atom(stub, "m_surf")["p"].hp_st_owner == token_before
    assert private_names(stub) == []


def test_clear_moves_foreign_group_members_out(monkeypatch):
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=two_atoms("m"))

    def build(temp):
        group, mate = temp("mates"), make(stub, temp("m01000000"))
        stub.group(group, mate)
        return {group: "m_mates", mate: "m_m01000000"}

    with m.Transaction(stub) as tx:
        m.replace_outputs(tx, "m", "style_lattice", build)
    assert stub.groups == {"m_m01000000": "m_mates"}
    add_molecule(stub, "mine")
    stub.group("m_mates", "mine")
    m.style_clear("m", quiet="1")
    assert "mine" in stub.objects
    assert stub.groups.get("mine", "") == ""
    assert not {"m_mates", "m_m01000000"} & set(stub.objects)
    assert m.read_record(stub)["owned"] == {}


def test_clear_raises_a_foreign_nested_group_with_its_members(monkeypatch):
    # PyMOL 3.2 ignores ``group <g>, <member>, action=remove``, and ``ungroup`` on a group acts on
    # its members, so a user's group inside an output group must be raised to survive.
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=two_atoms("m"))

    def build(temp):
        group = temp("mates")
        stub.group(group, make(stub, temp("m01000000")))
        return {group: "m_mates", temp("m01000000"): "m_m01000000"}

    with m.Transaction(stub) as tx:
        m.replace_outputs(tx, "m", "style_lattice", build)
    add_molecule(stub, "mine")
    stub.group("my_group", "mine")
    stub.group("m_mates", "my_group")
    m.style_clear("m", quiet="1")
    assert {"mine", "my_group"} <= set(stub.objects)
    assert stub.groups == {"mine": "my_group"}
    assert not {"m_mates", "m_m01000000"} & set(stub.objects)


def test_pre_existing_private_looking_names_are_never_touched(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)
    add_molecule(stub, "_hp_st_tmp_00000000_surf")
    add_molecule(stub, "_hp_st_bak_00000000_surf")
    tokens = iter(["00000000", "11111111", "a" * 16, "b" * 16])  # fresh_token draws twice, then the owner marker
    monkeypatch.setattr(m.secrets, "token_hex", lambda n: next(tokens))
    rerun_surface(m, stub)
    assert {"_hp_st_tmp_00000000_surf", "_hp_st_bak_00000000_surf"} <= set(stub.objects)


def test_same_base_from_another_target_is_refused(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)  # "m_surf" owned by target "m", command "style_surface"
    with pytest.raises(m.CmdException, match="'m_surf' belongs to styling of m"):
        m.claim(stub, m.read_record(stub), "m_surf", "other", "style_surface")
    with pytest.raises(m.CmdException, match="belongs to styling of m"):
        m.claim(stub, m.read_record(stub), "m_surf", "m", "style_esp")


def test_renamed_output_becomes_the_users(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)
    stub.set_name("m_surf", "kept")
    m.style_reset(quiet="1")
    assert "kept" in stub.objects
    assert "m_surf" not in m.read_record(stub)["owned"]


def test_renamed_owned_output_keeps_user_edits_through_reset(monkeypatch):
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=two_atoms("m"))
    with m.Transaction(stub) as tx:
        tx.save_atoms("m")
        stub.alter("m", "color = 7")

    def build(temp):
        stub.create(temp("surf"), "m")  # carries the source's p.hp_st_color
        return {temp("surf"): "m_surf"}

    with m.Transaction(stub) as tx:
        m.replace_outputs(tx, "m", "style_surface", build)
    assert first_atom(stub, "m_surf")["p"].hp_st_color == 3
    stub.set_name("m_surf", "kept")
    stub.alter("kept", "color = 9")
    m.style_reset(quiet="1")
    assert [a["color"] for a in stub.atoms if a["model"] == "kept"] == [9, 9]
    assert [a["color"] for a in stub.atoms if a["model"] == "m"] == [3, 3]


def test_empty_or_spanning_selection_names_the_argument(monkeypatch):
    m, stub = setup(
        monkeypatch,
        objects={"a": "object:molecule", "b": "object:molecule"},
        atoms=two_atoms("a") + two_atoms("b"),
    )
    stub.selections["none"] = []
    with pytest.raises(m.CmdException, match="lig"):
        m.single_object(stub, "none", "lig")
    with pytest.raises(m.CmdException, match=r"lig.*one object"):
        m.single_object(stub, "a or b", "lig")
    assert m.single_object(stub, "a", "lig") == "a"


def test_foreign_final_found_after_build_aborts_and_cleans_up(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)
    add_molecule(stub, "m_extra")  # the user's
    with pytest.raises(m.CmdException, match="'m_extra' exists"), m.Transaction(stub) as tx:
        m.replace_outputs(
            tx,
            "m",
            "style_surface",
            lambda temp: {make(stub, temp("surf")): "m_surf", make(stub, temp("extra")): "m_extra"},
        )
    assert m.is_owned(stub, m.read_record(stub), "m_surf")
    assert private_names(stub) == []


def build_mates(stub):
    """A build that, like ``symexp``, derives several temporaries from one ``temp()`` prefix."""

    def build(temp):
        prefix = temp("m")
        mates = [make(stub, prefix + suffix) for suffix in ("01000000", "02000000")]
        return {mate: "m_m" + mate.removeprefix(prefix) for mate in mates}

    return build


def test_foreign_final_aborts_and_deletes_temporaries_derived_from_one_prefix(monkeypatch):
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=two_atoms("m"))
    add_molecule(stub, "m_m01000000")  # the user's
    with pytest.raises(m.CmdException, match="'m_m01000000' exists"), m.Transaction(stub) as tx:
        m.replace_outputs(tx, "m", "style_lattice", build_mates(stub))
    assert private_names(stub) == []
    assert "m_m01000000" in stub.objects


def test_build_failure_deletes_temporaries_derived_from_one_prefix(monkeypatch):
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=two_atoms("m"))

    def build(temp):
        build_mates(stub)(temp)
        raise RuntimeError("symexp found no cell")

    with pytest.raises(RuntimeError), m.Transaction(stub) as tx:
        m.replace_outputs(tx, "m", "style_lattice", build)
    assert private_names(stub) == []


def test_failure_after_replacement_in_the_same_command_restores_previous_output(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)
    token_before = first_atom(stub, "m_surf")["p"].hp_st_owner

    def replace_then_fail():
        with m.Transaction(stub) as tx:
            m.replace_outputs(tx, "m", "style_surface", lambda temp: {make(stub, temp("surf")): "m_surf"})
            raise RuntimeError("colouring failed")

    with pytest.raises(RuntimeError):
        replace_then_fail()
    assert first_atom(stub, "m_surf")["p"].hp_st_owner == token_before
    assert private_names(stub) == []


def test_map_and_selection_markers_detect_changes(monkeypatch):
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=two_atoms("m"))

    def build(temp):
        stub.objects[temp("map")] = "object:map"
        stub.extents[temp("map")] = [[0.001, 0.0, 0.0], [10.0, 10.0, 10.0]]
        stub.select(temp("pocket"), "m")
        return {temp("map"): "m_map", temp("pocket"): "m_pocket"}

    with m.Transaction(stub) as tx:
        m.replace_outputs(tx, "m", "style_esp", build)
    record = m.read_record(stub)
    assert record["owned"]["m_map"]["marker"] == {"type": "object:map", "extent": [[0.0, 0.0, 0.0], [10.0, 10.0, 10.0]]}
    assert record["owned"]["m_pocket"]["marker"] == {"type": "selection", "count": 2}
    assert m.is_owned(stub, record, "m_map")
    assert m.is_owned(stub, record, "m_pocket")
    stub.extents["m_map"] = [[0.0, 0.0, 0.0], [12.0, 10.0, 10.0]]
    stub.selections["m_pocket"] = stub.selections["m_pocket"][:1]
    assert not m.is_owned(stub, record, "m_map")
    assert not m.is_owned(stub, record, "m_pocket")


def test_failure_deleting_a_backup_keeps_the_new_output_and_reports_it(monkeypatch, capsys):
    m, stub, _ = owned_surface(monkeypatch)
    stub.fail = {"delete": stub.call_numbers.get("delete", 0) + 1}  # the backup's deletion at commit
    rerun_surface(m, stub)
    assert m.is_owned(stub, m.read_record(stub), "m_surf")
    left = [n for n in stub.objects if n.startswith("_hp_st_bak_")]
    assert len(left) == 1
    assert capsys.readouterr().out.strip() == f"styling: left backup objects {left[0]}"


def styled_then_replaced_surface(monkeypatch):
    """An owned ``m_surf`` that a later command styled, then deleted and replaced by the user's own object."""
    m, stub, _ = owned_surface(monkeypatch)
    with m.Transaction(stub) as tx:
        tx.set_object("transparency", 0.5, "m_surf")
    stub.delete("m_surf")
    add_molecule(stub, "m_surf")  # the user's own object, no token
    stub.set("transparency", 0.9, "m_surf")
    return m, stub


def test_reset_leaves_a_replaced_styled_output_untouched(monkeypatch):
    m, stub = styled_then_replaced_surface(monkeypatch)
    m.style_reset(quiet="1")
    assert "m_surf" in stub.objects
    assert stub.object_settings["m_surf"]["transparency"] == 0.9


@pytest.mark.parametrize("target", ["m_surf", "m"])
def test_clear_leaves_a_replaced_styled_output_untouched(monkeypatch, target):
    m, stub = styled_then_replaced_surface(monkeypatch)
    m.style_clear(target, quiet="1")
    assert stub.object_settings["m_surf"]["transparency"] == 0.9
    assert "m_surf" not in m.read_record(stub)["objects"]
    m.style_reset(quiet="1")  # nothing stale is left for a later reset to apply
    assert stub.object_settings["m_surf"]["transparency"] == 0.9


def test_reset_restores_a_replacement_styled_after_it_replaced_an_output(monkeypatch):
    m, stub = styled_then_replaced_surface(monkeypatch)
    with m.Transaction(stub) as tx:
        tx.set_object("transparency", 0.5, "m_surf")
    m.style_reset(quiet="1")
    assert "m_surf" in stub.objects
    assert stub.object_settings["m_surf"]["transparency"] == 0.9


def test_clear_restores_a_replacement_styled_after_it_replaced_an_output(monkeypatch):
    m, stub = styled_then_replaced_surface(monkeypatch)
    with m.Transaction(stub) as tx:
        tx.set_object("transparency", 0.5, "m_surf")
    m.style_clear("m_surf", quiet="1")
    assert "m_surf" in stub.objects
    assert stub.object_settings["m_surf"]["transparency"] == 0.9
    assert "m_surf" not in m.read_record(stub)["objects"]


def test_reset_restores_a_replacement_setting_the_output_never_recorded(monkeypatch):
    m, stub = styled_then_replaced_surface(monkeypatch)
    with m.Transaction(stub) as tx:
        tx.set_object("sphere_transparency", 0.5, "m_surf")
    m.style_reset(quiet="1")
    assert "m_surf" in stub.objects
    assert "sphere_transparency" not in stub.object_settings["m_surf"]
    assert stub.object_settings["m_surf"]["transparency"] == 0.9


def test_rollback_moves_a_foreign_member_of_a_new_group_out(monkeypatch):
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=two_atoms("m"))

    def build(temp):
        group, mate = temp("mates"), make(stub, temp("m01000000"))
        stub.group(group, mate)
        return {group: "m_mates", mate: "m_m01000000"}

    def replace_then_fail():
        with m.Transaction(stub) as tx:
            m.replace_outputs(tx, "m", "style_lattice", build)
            add_molecule(stub, "mine")
            stub.group("m_mates", "mine")
            raise RuntimeError("a later step failed")

    with pytest.raises(RuntimeError):
        replace_then_fail()
    assert "mine" in stub.objects
    assert stub.groups.get("mine", "") == ""
    assert not {"m_mates", "m_m01000000"} & set(stub.objects)
    assert private_names(stub) == []


def test_replaced_output_baseline_is_dropped_on_commit_and_kept_on_failure(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)

    def replace(fail):
        with m.Transaction(stub) as tx:
            tx.set_object("surface_color", "red", "m_surf")
            m.replace_outputs(tx, "m", "style_surface", lambda temp: {make(stub, temp("surf")): "m_surf"})
            if fail:
                raise RuntimeError("later step failed")

    with pytest.raises(RuntimeError):
        replace(fail=True)
    assert "m_surf" not in m.read_record(stub)["objects"]  # the failed run's own record is never written
    with m.Transaction(stub) as tx:
        tx.set_object("surface_color", "red", "m_surf")
    assert "m_surf" in m.read_record(stub)["objects"]
    with pytest.raises(RuntimeError):
        replace(fail=True)
    assert "m_surf" in m.read_record(stub)["objects"]
    replace(fail=False)
    assert "m_surf" not in m.read_record(stub)["objects"]
