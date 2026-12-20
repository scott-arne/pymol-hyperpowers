"""Tests for style_scene presets, style_chains palettes and style_ligand accents."""

import pytest

from support.styling import StubCmd, install_stub, load_script, setup


def _atom(model, index, chain, resn, color, ss, coord):  # noqa: PLR0917  # one parameter per atom field
    return {
        "model": model,
        "index": index,
        "ID": index,
        "elem": "C",
        "name": "CA",
        "resn": resn,
        "resi": str(index),
        "chain": chain,
        "segi": "",
        "color": color,
        "vdw": 1.7,
        "ss": ss,
        "reps": 33,
        "coord": coord,
    }


def protein_with_chains(monkeypatch, chains):
    """A molecule ``m`` with one carbon per chain, and ligand selections ``lig`` and ``lig2`` in ``lg``."""
    atoms = [_atom("m", i, c, "ALA", 3, "H", (float(i), 0.0, 0.0)) for i, c in enumerate(chains, 1)]
    atoms += [_atom("lg", i, "", "LIG", 5, "L", (0.0, float(i), 0.0)) for i in (1, 2)]
    stub = StubCmd(
        atoms=atoms,
        objects={"m": "object:molecule", "lg": "object:molecule"},
        bonds={("lg", 1, 2, 1)},
        selections={"lig": [("lg", 1)], "lig2": [("lg", 2)]},
    )
    install_stub(monkeypatch, stub)
    return load_script(), stub


def test_every_preset_writes_the_same_keys():
    m = load_script()
    keys = {frozenset(v) for v in m.PRESETS.values()}
    assert len(keys) == 1
    assert len(next(iter(keys))) == 23
    # Clip planes cut cartoons with grey faces instead of PyMOL's black.
    assert all(v["ray_interior_color"] == "hp_st_gray70" for v in m.PRESETS.values())
    assert set(m.PRESETS) == {"publication", "goodsell", "toon", "rubber", "xray"}


def test_spec_values():
    m = load_script()
    p = m.PRESETS
    assert (p["publication"]["ambient"], p["publication"]["direct"], p["publication"]["ray_trace_gain"]) == (
        0.45,
        0.5,
        0.06,
    )
    assert (p["goodsell"]["ambient"], p["goodsell"]["reflect"], p["goodsell"]["depth_cue"]) == (1.0, 0, 0)
    assert p["toon"]["ray_trace_mode"] == 3
    assert p["xray"]["light_count"] == 1
    assert p["rubber"]["direct"] == 0.2
    assert all(v["bg_color"] == "hp_st_white" and v["ray_trace_color"] == "hp_st_black" for v in p.values())


def test_preset_settings_adds_ortho_and_fov():
    m = load_script()
    values = m.preset_settings("toon", True, 70.0)
    assert len(values) == 25
    assert (values["orthoscopic"], values["field_of_view"]) == (1, 70.0)


def test_goodsell_then_publication_equals_publication(monkeypatch):
    m, stub = setup(monkeypatch)
    m.style_scene("publication", quiet="1")
    after_one = dict(stub.settings)
    m.style_reset(quiet="1")
    m.style_scene("goodsell", quiet="1")
    m.style_scene("publication", quiet="1")
    assert stub.settings == after_one


def test_reset_restores_the_interior_colour(monkeypatch):
    # PyMOL reports its default, colour index -1, as "default" through cmd.get.
    m, stub = setup(monkeypatch, settings={"ray_interior_color": "default"})
    m.style_scene("toon", quiet="1")
    assert stub.settings["ray_interior_color"] == "hp_st_gray70"
    m.style_reset(quiet="1")
    assert stub.settings["ray_interior_color"] == "default"


def test_scene_applies_space_background_and_preset_name(monkeypatch):
    m, stub = setup(monkeypatch)
    m.style_scene("xray", quiet="1")
    applied = {name: args for name, args, _ in stub.calls if name in ("space", "bg_color")}
    assert applied["space"] == ("rgb",)
    assert applied["bg_color"] == ("hp_st_white",)
    assert m.read_record(stub)["preset"] == "xray"


def test_ortho_and_fov_are_written_every_call(monkeypatch):
    m, stub = setup(monkeypatch)
    m.style_scene(ortho="1", fov="70", quiet="1")
    m.style_scene(quiet="1")
    assert (stub.settings["orthoscopic"], stub.settings["field_of_view"]) == (0, 20.0)


def test_bad_arguments_change_nothing(monkeypatch):
    m, stub = setup(monkeypatch)
    for kwargs, word in (({"preset": "sketch"}, "preset"), ({"ortho": "yes"}, "ortho"), ({"fov": "abc"}, "fov")):
        with pytest.raises(m.CmdException, match=word):
            m.style_scene(**kwargs)
    assert stub.settings == {}
    assert m.read_record(stub)["baseline"] == {}


def test_style_chains_and_ligand_accent(monkeypatch, capsys):
    m, _stub = protein_with_chains(monkeypatch, "ABCDEFGHI")
    colours = m.style_chains("m")
    assert colours["A"] == "hp_st_light_1"
    assert "repeats for chains I" in capsys.readouterr().out
    assert m.style_ligand("lig") == "hp_st_accent_2"  # Light is on screen
    assert m.style_ligand("lig2") != "hp_st_accent_2"
    with pytest.raises(m.CmdException, match="accent"):
        m.style_ligand("lig", accent="hp_st_light_1")


def test_style_chains_prints_the_colour_of_each_chain(monkeypatch, capsys):
    m, _stub = protein_with_chains(monkeypatch, "AB")
    m.style_chains("m")
    assert capsys.readouterr().out.splitlines() == [
        "style_chains: coloured 2 chains of m: A hp_st_light_1, B hp_st_light_2"
    ]


def test_ligand_only_chain_takes_a_palette_slot(monkeypatch):
    # A ligand-only chain counts as a chain, per the styling spec, so it takes the third Light colour.
    atoms = [
        _atom("m", 1, "A", "ALA", 3, "H", (1.0, 0.0, 0.0)),
        _atom("m", 2, "L", "LIG", 5, "L", (2.0, 0.0, 0.0)),
        _atom("m", 3, "B", "ALA", 3, "H", (3.0, 0.0, 0.0)),
    ]
    install_stub(monkeypatch, StubCmd(atoms=atoms, objects={"m": "object:molecule"}))
    m = load_script()
    colours = m.style_chains("m", quiet="1")
    assert colours == {"A": "hp_st_light_1", "B": "hp_st_light_2", "L": "hp_st_light_3"}
    stub = m._cmd()
    assert {a["chain"]: a["color"] for a in stub.atoms} == colours


def test_style_ligand_twice_keeps_its_accent(monkeypatch):
    m, _stub = protein_with_chains(monkeypatch, "ABCDEFGHI")
    m.style_chains("m")
    first = m.style_ligand("lig", quiet="1")
    assert m.style_ligand("lig", quiet="1") == first
    assert m.style_ligand("lig2", quiet="1") != first


def test_style_clear_drops_the_objects_on_screen_colours(monkeypatch):
    m, stub = protein_with_chains(monkeypatch, "ABCDEFGHI")
    m.style_chains("m", quiet="1")
    m.style_clear("m", quiet="1")
    assert m.read_record(stub)["accents"].get("on_screen", {}) == {}
    assert m.style_ligand("lig", quiet="1") == "hp_st_accent_1"


def test_style_clear_drops_the_ligands_in_the_object(monkeypatch):
    m, stub = protein_with_chains(monkeypatch, "A")
    first = m.style_ligand("lig", quiet="1")
    m.style_clear("lg", quiet="1")
    assert m.read_record(stub)["accents"].get("taken", {}) == {}
    assert m.style_ligand("lig2", quiet="1") == first


def test_style_ligand_colours_carbons_and_sets_bond_radius(monkeypatch):
    m, stub = protein_with_chains(monkeypatch, "A")
    accent = m.style_ligand("lg", accent="hp_st_accent_3", radius="0.3", quiet="1")
    assert accent == "hp_st_accent_3"
    assert [a["color"] for a in stub.atoms if a["model"] == "lg"] == ["hp_st_accent_3"] * 2
    assert stub.bond_settings[("lg", 1, 2)]["stick_radius"] == 0.3
    assert m.read_record(stub)["accents"]["taken"] == {
        "[('lg', 1), ('lg', 2)]": {"accent": "hp_st_accent_3", "objects": ["lg"]}
    }


def test_style_ligand_bad_arguments_change_nothing(monkeypatch):
    m, stub = protein_with_chains(monkeypatch, "A")
    for kwargs, word in (({"radius": "0"}, "radius"), ({"radius": "x"}, "radius"), ({"accent": "red"}, "accent")):
        with pytest.raises(m.CmdException, match=word):
            m.style_ligand("lig", **kwargs)
    with pytest.raises(m.CmdException, match="selection"):
        m.style_ligand("m and elem N")
    assert [c for c in stub.calls if c[0] in ("color", "set", "alter")] == []


def test_style_chains_reset_restores_chain_settings(monkeypatch):
    m, stub = protein_with_chains(monkeypatch, "AB")
    before = (dict(stub.atom_settings), [a["color"] for a in stub.atoms])
    m.style_chains("m")
    m.style_reset(quiet="1")
    assert (stub.atom_settings, [a["color"] for a in stub.atoms]) == before


def test_style_chains_refuses_a_map(monkeypatch):
    m, _stub = setup(monkeypatch, objects={"mp": "object:map"})
    with pytest.raises(m.CmdException, match="'mp' is not a molecule object"):
        m.style_chains("mp")


def test_style_chains_bad_palette_changes_nothing(monkeypatch):
    m, stub = protein_with_chains(monkeypatch, "AB")
    with pytest.raises(m.CmdException, match="palette"):
        m.style_chains("m", palette="Neon")
    assert not [c for c in stub.calls if c[0] == "color"]


def test_chains_repeat_warning_respects_quiet(monkeypatch, capsys):
    m, _stub = protein_with_chains(monkeypatch, "ABCDEFGHIJKL")
    m.style_chains("m", quiet="1")
    assert capsys.readouterr().out == ""
    m.style_chains("m")
    assert "style_chains: palette repeats for chains" in capsys.readouterr().out


def test_stub_combines_two_filters(monkeypatch):
    _m, stub = protein_with_chains(monkeypatch, "AB")
    carbon_b = _atom("m", 3, "A", "GLY", 3, "H", (3.0, 0.0, 0.0))
    nitrogen = {**_atom("m", 4, "A", "GLY", 3, "H", (4.0, 0.0, 0.0)), "elem": "N"}
    stub.atoms += [carbon_b, nitrogen]
    assert stub.count_atoms("m and chain A and elem C") == 2
    assert stub.count_atoms("m and chain A and elem N") == 1
    assert stub.count_atoms("m and elem C and chain B") == 1
