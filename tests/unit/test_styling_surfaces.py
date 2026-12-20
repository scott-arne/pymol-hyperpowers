"""Tests for yrb_class, style_surface and style_esp."""

import copy
import shutil
import signal
import subprocess
import types
from pathlib import Path
from typing import ClassVar

import pytest

from support.styling import StubCmd, install_stub, load_script, setup

POLYMER = "(m) and polymer and not hydro"
APBS_DATA = Path(__file__).resolve().parents[1] / "data" / "apbs"
POLAR_CARBONS = "(m_surf) and elem C and neighbor ((m_surf) and elem N+O)"


def _atom(model, index, elem, name, resn, chain="A"):  # noqa: PLR0917  # one parameter per atom field
    return {
        "model": model,
        "index": index,
        "ID": index,
        "elem": elem,
        "name": name,
        "resn": resn,
        "resi": str(index),
        "chain": chain,
        "segi": "",
        "color": 3,
        "vdw": 1.7,
        "ss": "L",
        "reps": 33,
        "coord": (float(index), 0.0, 0.0),
    }


def surface_stub(monkeypatch, *, maps=None, foreign_surf=False, second_molecule=""):
    """A molecule ``m`` of five polymer atoms and two ligand atoms, ``lig`` and ``lig2``, with their selections.

    Polymer atoms 1 to 5 are Arg CB (yellow), Arg NH1 (blue), Ala O (white), Asp OD1 (red) and Ser CB,
    which is bonded to an oxygen (white).

    ``maps`` adds objects (name to type, such as ``object:map``); ``foreign_surf`` adds a user molecule
    ``m_surf``; ``second_molecule`` adds a molecule of that name with two polymer atoms of its own.
    """
    atoms = [
        _atom("m", 1, "C", "CB", "ARG"),
        _atom("m", 2, "N", "NH1", "ARG"),
        _atom("m", 3, "O", "O", "ALA"),
        _atom("m", 4, "O", "OD1", "ASP"),
        _atom("m", 5, "C", "CB", "SER"),
        _atom("m", 6, "C", "C1", "MK1", "B"),
        _atom("m", 7, "C", "C1", "MK2", "B"),
    ]
    objects = {"m": "object:molecule", **(maps or {})}
    selections = {
        POLYMER: [("m", i) for i in range(1, 6)],
        POLAR_CARBONS: [("m_surf", 5)],
        "lig": [("m", 6)],
        "lig2": [("m", 7)],
    }
    if foreign_surf:
        objects["m_surf"] = "object:molecule"
        atoms.append(_atom("m_surf", 1, "C", "CB", "ALA"))
    if second_molecule:
        n = second_molecule
        objects[n] = "object:molecule"
        atoms += [_atom(n, 1, "C", "CB", "ALA"), _atom(n, 2, "N", "N", "GLY")]
        selections[f"({n}) and polymer and not hydro"] = [(n, 1), (n, 2)]
    stub = StubCmd(atoms=atoms, objects=objects, selections=selections)
    install_stub(monkeypatch, stub)
    return load_script(), stub


@pytest.mark.parametrize(
    ("resn", "name", "elem", "bonded", "expected"),
    [
        ("ARG", "CB", "C", ("C", "C"), "y"),
        ("ARG", "NH1", "N", ("C",), "b"),
        ("ALA", "O", "O", ("C",), "w"),
        ("HIS", "CB", "C", ("C", "C"), "y"),
        ("HIS", "ND1", "N", ("C", "C"), "w"),
        ("GLU", "OE2", "O", ("C",), "r"),
        ("SER", "CB", "C", ("C", "O"), "w"),
        ("LYS", "NZ", "N", ("C",), "b"),
        ("ASP", "OD2", "O", ("C",), "r"),
    ],
)
def test_yrb_class(resn, name, elem, bonded, expected):
    assert load_script().yrb_class(resn, name, elem, bonded) == expected


def test_surface_on_a_heavy_atom_copy_with_named_carve(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    assert m.style_surface("m", carve="lig") == "m_surf"
    assert stub.objects["m_carve"] == "selection"
    assert stub.object_settings["m_surf"]["surface_carve_selection"] == "m_carve"
    assert stub.object_settings["m_surf"]["surface_carve_cutoff"] == 7.0
    assert stub.object_settings["m_surf"]["two_sided_lighting"] == 1
    assert len([a for a in stub.atoms if a["model"] == "m_surf"]) == 5
    shown = [a for n, a, _ in stub.calls if n == "show"]
    assert [a[0] for a in shown] == ["surface"]
    assert [a[0] for n, a, _ in stub.calls if n == "hide"] == ["everything"]


def test_yrb_colours_the_copy_by_class(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    m.style_surface("m")
    colours = {a["index"]: a["color"] for a in stub.atoms if a["model"] == "m_surf"}
    assert colours == {1: "hp_st_yrb_y", 2: "hp_st_yrb_b", 3: "hp_st_yrb_w", 4: "hp_st_yrb_r", 5: "hp_st_yrb_w"}
    assert {a["color"] for a in stub.atoms if a["model"] == "m"} == {3}
    assert set(m.read_record(stub)["accents"]["on_screen"]["m_surf"]) == {
        "hp_st_yrb_y",
        "hp_st_yrb_r",
        "hp_st_yrb_b",
        "hp_st_yrb_w",
    }


def test_plain_and_chains_schemes(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    m.style_surface("m", scheme="plain")
    assert {a["color"] for a in stub.atoms if a["model"] == "m_surf"} == {"hp_st_surface"}
    m.style_surface("m", scheme="chains")
    assert {a["color"] for a in stub.atoms if a["model"] == "m_surf"} == {m.palette_names("Light")[0]}
    assert "hp_st_surface" not in m.read_record(stub)["accents"]["on_screen"]["m_surf"]


def test_surface_removes_inherited_surface_colour(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    stub.atom_settings[("m", 1)] = {"surface_color": "hp_st_accent_1"}
    m.style_surface("m", scheme="plain")
    assert ("m_surf", 1) not in stub.atom_settings


def test_ligand_is_recoloured_only_when_given(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    m.style_surface("m", carve="lig")
    assert not any(n == "color" and "lig" in str(a) for n, a, _ in stub.calls)
    m.style_surface("m", carve="lig", ligand="lig")
    assert any(n == "color" and "lig" in str(a) for n, a, _ in stub.calls)


def test_ligand_accent_avoids_yrb_yellow(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    m.style_ligand("lig", accent="hp_st_accent_1")  # bluish green already given to another ligand
    m.style_surface("m", carve="lig", ligand="lig2")
    taken = m.read_record(stub)["accents"]["taken"]
    key, _ = m.ligand_key(stub, "(lig2)")
    # Orange is 20.9 from YRB yellow, blue 9.7 from YRB blue.
    assert taken[key]["accent"] == "hp_st_accent_4"


def test_ao_and_bad_scheme(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    m.style_surface("m", ao="0")
    assert stub.settings["ambient_occlusion_mode"] == 0
    with pytest.raises(m.CmdException, match="scheme"):
        m.style_surface("m", scheme="rainbow")


def test_ao_scale_transparency_and_cavities(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    m.style_surface("m", ao="25", transparency="0.3", cavities="1")
    assert stub.settings["ambient_occlusion_mode"] == 1
    assert stub.settings["ambient_occlusion_scale"] == 25.0
    assert stub.object_settings["m_surf"]["transparency"] == 0.3
    assert stub.object_settings["m_surf"]["surface_cavity_mode"] == 1


@pytest.mark.parametrize(
    ("argument", "value"),
    [
        ("cutoff", "0"),
        ("ao", "-1"),
        ("transparency", "1.5"),
        ("cavities", "2"),
        ("carve", "nothing"),
        ("ligand", "none"),
    ],
)
def test_bad_arguments_change_nothing(monkeypatch, argument, value):
    m, stub = surface_stub(monkeypatch)
    stub.selections["nothing"] = []
    stub.selections["none"] = []
    with pytest.raises(m.CmdException, match=argument):
        m.style_surface("m", **{argument: value})
    assert not any(n in {"create", "set", "select", "set_name"} for n, _, _ in stub.calls)
    assert set(stub.objects) == {"m"}


def test_a_non_molecule_target_is_refused(monkeypatch):
    m, _ = surface_stub(monkeypatch)
    with pytest.raises(m.CmdException, match="not a molecule"):
        m.style_surface("nope")


def test_surface_is_replaced_on_a_second_call(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    m.style_surface("m", carve="lig")
    m.style_surface("m")
    assert "m_surf" in stub.objects
    assert "m_carve" not in stub.objects
    assert [n for n in stub.objects if n.startswith("_hp_st_")] == []


def test_name_argument_sets_the_base(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    assert m.style_surface("m", scheme="plain", carve="lig", name="m_pocket") == "m_pocket_surf"
    assert "m_pocket_carve" in stub.objects


def test_surface_reset_removes_copy_and_selection(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    m.style_surface("m", carve="lig")
    m.style_reset(quiet="1")
    assert "m_surf" not in stub.objects
    assert "m_carve" not in stub.objects


def _token(m, stub, name):
    return m.read_record(stub)["owned"][name]["marker"]["token"]


def test_spaced_name_builds_the_stripped_output(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    assert m.style_surface("m", scheme="plain", name=" pocket ") == "pocket_surf"
    assert m.read_record(stub)["owned"]["pocket_surf"]["command"] == "style_surface@pocket"


def test_two_names_keep_two_surfaces(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    m.style_surface("m")
    m.style_surface("m", scheme="plain", carve="lig", name="pocket")
    assert {"m_surf", "pocket_surf", "pocket_carve"} <= set(stub.objects)
    owned = m.read_record(stub)["owned"]
    assert owned["m_surf"]["command"] == "style_surface"
    assert owned["pocket_surf"]["command"] == "style_surface@pocket"
    assert owned["pocket_carve"]["command"] == "style_surface@pocket"
    pocket = _token(m, stub, "pocket_surf")
    first = _token(m, stub, "m_surf")
    m.style_surface("m", scheme="plain")
    assert {"pocket_surf", "pocket_carve"} <= set(stub.objects)
    assert _token(m, stub, "pocket_surf") == pocket
    assert _token(m, stub, "m_surf") != first
    assert [n for n in stub.objects if n.startswith("_hp_st_")] == []


def test_name_equal_to_the_object_uses_the_plain_key(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    m.style_surface("m", name="m")
    assert m.read_record(stub)["owned"]["m_surf"]["command"] == "style_surface"
    m.style_surface("m")
    assert m.read_record(stub)["owned"]["m_surf"]["command"] == "style_surface"
    assert [n for n in stub.objects if n.startswith("_hp_st_")] == []


def version_1_surfaces(monkeypatch):
    """A session holding ``m_surf`` and ``pocket_surf``, both filed under ``style_surface`` as 0.5.0 filed them."""
    m, stub = surface_stub(monkeypatch)
    m.style_surface("m")
    m.style_surface("m", scheme="plain", name="pocket")
    stored = stub._pymol.session.hp_styling
    stored["version"] = 1
    for entry in stored["owned"].values():
        entry["command"] = "style_surface"
    return m, stub


def test_upgraded_record_reruns_by_name(monkeypatch):
    m, stub = version_1_surfaces(monkeypatch)
    first, pocket = _token(m, stub, "m_surf"), _token(m, stub, "pocket_surf")
    m.style_surface("m", scheme="plain", name="pocket")
    assert {"m_surf", "pocket_surf"} <= set(stub.objects)
    assert _token(m, stub, "m_surf") == first
    assert _token(m, stub, "pocket_surf") != pocket
    pocket = _token(m, stub, "pocket_surf")
    m.style_surface("m")
    assert {"m_surf", "pocket_surf"} <= set(stub.objects)
    assert _token(m, stub, "m_surf") != first
    assert _token(m, stub, "pocket_surf") == pocket
    assert [n for n in stub.objects if n.startswith("_hp_st_")] == []


def test_upgraded_record_resets_cleanly(monkeypatch, capsys):
    m, stub = version_1_surfaces(monkeypatch)
    capsys.readouterr()
    m.style_reset()
    assert "m_surf" not in stub.objects
    assert "pocket_surf" not in stub.objects
    assert "changed since" not in capsys.readouterr().out


@pytest.mark.parametrize("command", ["style_clear", "style_reset"])
def test_reset_and_clear_delete_surfaces_under_every_key(monkeypatch, command):
    m, stub = surface_stub(monkeypatch)
    m.style_surface("m", carve="lig")
    m.style_surface("m", scheme="plain", carve="lig", name="pocket")
    if command == "style_clear":
        m.style_clear("m", quiet="1")
    else:
        m.style_reset(quiet="1")
    assert not {"m_surf", "m_carve", "pocket_surf", "pocket_carve"} & set(stub.objects)
    assert m.read_record(stub)["owned"] == {}


def test_ramps_are_float_lists_and_symmetric():
    m = load_script()
    levels, colours = m.esp_ramp("rwb", 5)
    assert levels == [-5.0, 0.0, 5.0]
    assert colours[1] == [1.0, 1.0, 1.0]
    levels, colours = m.esp_ramp("rainbow", 0.05)
    assert levels == pytest.approx([-0.05, -0.025, 0.0, 0.025, 0.05])
    assert colours[2] == [0.1, 0.75, 0.2]
    assert all(type(c) is float for rgb in colours for c in rgb)
    with pytest.raises(m.CmdException, match="range"):
        m.esp_ramp("rwb", 0)


def test_borrowed_maps_are_untouched_through_rerun_and_reset(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map", "dens": "object:map"})

    def assert_borrowed_intact():
        for borrowed in ("pot", "dens"):
            assert stub.objects[borrowed] == "object:map"
            assert stub.get_extent(borrowed) == extents[borrowed]
            assert borrowed not in m.read_record(stub)["owned"]

    stub.extents.update({"pot": [[0.0, 0.0, 0.0], [4.0, 4.0, 4.0]], "dens": [[1.0, 1.0, 1.0], [3.0, 3.0, 3.0]]})
    extents = {n: stub.get_extent(n) for n in ("pot", "dens")}
    m.style_esp("m", source="map", map="pot", density="dens", range="0.05")
    assert_borrowed_intact()
    m.style_esp("m", source="map", map="pot", density="dens", range="0.05")
    assert_borrowed_intact()
    m.style_reset(quiet="1")
    assert {"pot", "dens"} <= set(stub.objects)
    assert_borrowed_intact()
    assert not any(n in ("delete", "set_name") and a and a[0] in ("pot", "dens") for n, a, _ in stub.calls)


def test_map_source_prints_map_units(monkeypatch, capsys):
    m, _stub = surface_stub(monkeypatch, maps={"pot": "object:map"})
    m.style_esp("m", source="map", map="pot", range="2")
    out = capsys.readouterr().out
    assert "style_esp: range \u00b12 (map units)" in out
    assert " au" not in out


def test_apbs_source_prints_kt_per_e(monkeypatch, capsys, tmp_path):
    m, _stub = surface_stub(monkeypatch)
    tool = _fake_tools(tmp_path, _WRITES_ESP_MAP)
    monkeypatch.setattr(m, "find_tool", lambda n: tool)
    m.style_esp("m", range="2")
    out = capsys.readouterr().out
    assert "style_esp: range \u00b12 kT/e" in out
    assert "(map units)" not in out


def test_esp_creates_the_surface_when_missing_and_refuses_a_foreign_one(monkeypatch):
    m, _stub = surface_stub(monkeypatch, maps={"pot": "object:map"})
    assert m.style_esp("m", source="map", map="pot")["surface"] == "m_surf"
    m2, _stub2 = surface_stub(monkeypatch, maps={"pot": "object:map"}, foreign_surf=True)
    with pytest.raises(m2.CmdException, match="'m_surf' exists and was not created by styling"):
        m2.style_esp("m", source="map", map="pot")


def test_esp_refuses_another_targets_surface_under_the_same_base(monkeypatch):
    m, _stub = surface_stub(monkeypatch, maps={"pot": "object:map"}, second_molecule="n")
    m.style_surface("n", name="shared")
    with pytest.raises(m.CmdException, match="'shared_surf' belongs to styling of n"):
        m.style_esp("m", source="map", map="pot", name="shared")


def test_esp_leaves_the_ramp_disabled_on_every_run(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map"})
    # PyMOL's colour bar for an enabled ramp renders with garbled labels.
    m.style_esp("m", source="map", map="pot")
    assert stub.objects.get("m_esp_ramp") == "object:ramp"
    assert "m_esp_ramp" not in stub.enabled
    m.style_esp("m", source="map", map="pot")
    assert stub.objects.get("m_esp_ramp") == "object:ramp"
    assert "m_esp_ramp" not in stub.enabled
    m.style_clear("m", quiet="1")
    assert "m_esp_ramp" not in stub.objects
    m.style_esp("m", source="map", map="pot")
    m.style_reset(quiet="1")
    assert "m_esp_ramp" not in stub.objects


def _ramp_calls(stub):
    return [a for n, a, _ in stub.calls if n == "ramp_new"]


def test_esp_rerun_updates_the_ramp_in_place_and_never_renames_it(monkeypatch):
    # PyMOL 3.2 keeps a renamed ramp's colour under its old name, and crashes renaming a ramp once a
    # renamed one was deleted, so the ramp is only ever made or updated under its final name.
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map"})
    m.style_esp("m", source="map", map="pot", range="0.5")
    m.style_esp("m", source="map", map="pot", range="0.3")
    m.style_esp("m", source="map", map="pot", range="0.3", name="alt")
    assert [(a[0], a[2][-1]) for a in _ramp_calls(stub)] == [
        ("m_esp_ramp", 0.5),
        ("m_esp_ramp", 0.3),
        ("alt_esp_ramp", 0.3),
    ]
    assert not [a for n, a, _ in stub.calls if n == "set_name" and "ramp" in str(a)]
    assert stub.objects.get("m_esp_ramp") == "object:ramp"
    assert stub.objects.get("alt_esp_ramp") == "object:ramp"


def test_a_failed_esp_rerun_puts_the_previous_ramp_back(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map"})
    m.style_esp("m", source="map", map="pot", range="0.5")
    owned = m.read_record(stub)["owned"]
    real_set = stub.set

    def failing_set(name, *args, **kwargs):
        if name == "surface_ramp_above_mode":
            monkeypatch.setattr(stub, "set", real_set)
            raise m.CmdException("boom")
        return real_set(name, *args, **kwargs)

    monkeypatch.setattr(stub, "set", failing_set)
    with pytest.raises(m.CmdException, match="boom"):
        m.style_esp("m", source="map", map="pot", range="0.3")
    # Updated in place to 0.3 and then back to 0.5, under the final name and disabled.
    assert [(a[0], a[1], a[2][-1]) for a in _ramp_calls(stub)] == [
        ("m_esp_ramp", "pot", 0.5),
        ("m_esp_ramp", "pot", 0.3),
        ("m_esp_ramp", "pot", 0.5),
    ]
    assert "m_esp_ramp" not in stub.enabled
    assert m.read_record(stub)["owned"] == owned
    assert _esp_settings(stub, "m_surf") == {"surface_color": "m_esp_ramp", "surface_ramp_above_mode": 1}


def test_restore_keeps_an_enabled_ramp_enabled(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map"})
    m.style_esp("m", source="map", map="pot", range="0.5")
    stub.enabled.add("m_esp_ramp")
    _fail_last_step(monkeypatch, m, stub)
    with pytest.raises(m.CmdException, match="boom"):
        m.style_esp("m", source="map", map="pot", range="0.3")
    assert "m_esp_ramp" in stub.enabled


def _fail_last_step(monkeypatch, m, stub):
    """Make the next ``surface_ramp_above_mode`` set fail once: the last step of a ``style_esp`` run."""
    real_set = stub.set

    def failing_set(name, *args, **kwargs):
        if name == "surface_ramp_above_mode":
            monkeypatch.setattr(stub, "set", real_set)
            raise m.CmdException("boom")
        return real_set(name, *args, **kwargs)

    monkeypatch.setattr(stub, "set", failing_set)


def _snapshot(m, stub):
    return (
        copy.deepcopy(m.read_record(stub)),
        dict(stub.objects),
        set(stub.enabled),
        copy.deepcopy(stub.object_settings),
        len(_ramp_calls(stub)),
    )


def test_an_esp_rerun_is_refused_when_the_previous_map_is_gone(monkeypatch):
    # The ramp is updated in place, so only the previous map can rebuild it if the rerun fails later.
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map", "pot2": "object:map"})
    m.style_esp("m", source="map", map="pot")
    stub.delete("pot")
    before = _snapshot(m, stub)
    with monkeypatch.context() as patch:
        # Before the fix the rerun reached this failure and then failed to undo it.
        _fail_last_step(patch, m, stub)
        with pytest.raises(m.CmdException) as info:
            m.style_esp("m", source="map", map="pot2")
    assert str(info.value) == (
        "style_esp: the previous map 'pot' of m_esp_ramp is no longer loaded, so a failed rerun"
        " could not be undone; run style_clear m first"
    )
    assert _snapshot(m, stub) == before
    # The suggested remedy works.
    m.style_clear("m", quiet="1")
    m.style_esp("m", source="map", map="pot2")
    assert _ramp_calls(stub)[-1][:2] == ("m_esp_ramp", "pot2")


def test_an_esp_rerun_is_refused_when_the_previous_apbs_map_is_gone(monkeypatch, tmp_path):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map"})
    tool = _fake_tools(tmp_path, _WRITES_ESP_MAP)
    monkeypatch.setattr(m, "find_tool", lambda n: tool)
    m.style_esp("m")
    stub.delete("m_esp_map")
    before = _snapshot(m, stub)
    with pytest.raises(m.CmdException, match="the previous map 'm_esp_map' of m_esp_ramp is no longer loaded"):
        m.style_esp("m", source="map", map="pot")
    assert _snapshot(m, stub) == before


def test_an_esp_rerun_with_another_map_works_while_the_previous_map_is_loaded(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map", "pot2": "object:map"})
    m.style_esp("m", source="map", map="pot")
    m.style_esp("m", source="map", map="pot2")
    assert [a[:2] for a in _ramp_calls(stub)] == [("m_esp_ramp", "pot"), ("m_esp_ramp", "pot2")]
    assert m.read_record(stub)["owned"]["m_esp_ramp"]["ramp"]["map"] == "pot2"
    assert _esp_settings(stub, "m_surf") == {"surface_color": "m_esp_ramp", "surface_ramp_above_mode": 1}
    # A failed rerun rebuilds the ramp from the previous map, which is still loaded.
    _fail_last_step(monkeypatch, m, stub)
    with pytest.raises(m.CmdException, match=r"^boom$"):
        m.style_esp("m", source="map", map="pot")
    assert _ramp_calls(stub)[-1][:2] == ("m_esp_ramp", "pot2")
    assert m.read_record(stub)["owned"]["m_esp_ramp"]["ramp"]["map"] == "pot2"


def test_a_failed_first_esp_run_deletes_the_new_ramp(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map"})
    m.style_surface("m", scheme="plain")
    before = set(stub.objects)
    # The first disable after this point is the new ramp's, made just before.
    stub.fail["disable"] = stub.call_numbers.get("disable", 0) + 1
    with pytest.raises(m.CmdException, match="injected disable failure"):
        m.style_esp("m", source="map", map="pot")
    assert set(stub.objects) == before


_ESP_KEYS = ("surface_color", "surface_ramp_above_mode")


def _esp_settings(stub, obj):
    return {k: stub.object_settings.get(obj, {}).get(k) for k in _ESP_KEYS}


def test_switching_to_density_uncolours_the_molecular_surface(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map", "dens": "object:map"})
    m.style_surface("m", scheme="plain")
    before = _esp_settings(stub, "m_surf")
    m.style_esp("m", source="map", map="pot")
    assert _esp_settings(stub, "m_surf") == {"surface_color": "m_esp_ramp", "surface_ramp_above_mode": 1}
    m.style_esp("m", source="map", map="pot", density="dens")
    assert _esp_settings(stub, "m_surf") == before
    assert _esp_settings(stub, "m_esp_iso") == {"surface_color": "m_esp_ramp", "surface_ramp_above_mode": 1}
    m.style_reset(quiet="1")
    assert _esp_settings(stub, "m_surf") == before


def test_a_named_esp_run_leaves_the_unnamed_surface_coloured(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map"})
    m.style_esp("m", source="map", map="pot")
    m.style_esp("m", source="map", map="pot", name="alt")
    assert _esp_settings(stub, "m_surf") == {"surface_color": "m_esp_ramp", "surface_ramp_above_mode": 1}
    assert _esp_settings(stub, "alt_surf") == {"surface_color": "alt_esp_ramp", "surface_ramp_above_mode": 1}
    m.style_reset(quiet="1")
    assert _esp_settings(stub, "alt_surf") == {"surface_color": None, "surface_ramp_above_mode": None}


def _ramp_levels(stub, ramp):
    """The levels of the last ``ramp_new`` call that made or updated ``ramp``."""
    return [a[2] for a in _ramp_calls(stub) if a[0] == ramp][-1]


def _two_named_esp_runs(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map"})
    m.style_esp("m", source="map", map="pot", range="5")
    m.style_esp("m", source="map", map="pot", range="2", name="pocket")
    return m, stub


def test_esp_on_two_names_keeps_two_ramps(monkeypatch):
    _m, stub = _two_named_esp_runs(monkeypatch)
    assert {"m_esp_ramp", "pocket_esp_ramp"} <= set(stub.objects)
    assert _ramp_levels(stub, "m_esp_ramp") == [-5.0, 0.0, 5.0]
    assert _ramp_levels(stub, "pocket_esp_ramp") == [-2.0, 0.0, 2.0]


def test_esp_rerun_under_one_name_leaves_the_other(monkeypatch):
    m, stub = _two_named_esp_runs(monkeypatch)
    m.style_esp("m", source="map", map="pot", range="3", name="pocket")
    assert _ramp_levels(stub, "m_esp_ramp") == [-5.0, 0.0, 5.0]
    assert _ramp_levels(stub, "pocket_esp_ramp") == [-3.0, 0.0, 3.0]
    assert stub.objects.get("m_esp_ramp") == "object:ramp"
    assert _esp_settings(stub, "m_surf") == {"surface_color": "m_esp_ramp", "surface_ramp_above_mode": 1}


def test_esp_rerun_under_one_name_leaves_the_others_apbs_map(monkeypatch, tmp_path):
    m, stub = surface_stub(monkeypatch)
    tool = _fake_tools(tmp_path, _WRITES_ESP_MAP)
    monkeypatch.setattr(m, "find_tool", lambda n: tool)
    m.style_esp("m")
    m.style_esp("m", name="pocket")
    owned = m.read_record(stub)["owned"]
    assert owned["m_esp_map"]["command"] == "style_esp"
    assert owned["pocket_esp_map"]["command"] == "style_esp@pocket"
    assert owned["pocket_esp_ramp"]["command"] == "style_esp_ramp@pocket"
    m.style_esp("m", name="pocket")
    assert {"m_esp_map", "pocket_esp_map", "m_esp_ramp", "pocket_esp_ramp"} <= set(stub.objects)
    assert not [a for n, a, _ in stub.calls if n in {"set_name", "delete"} and a and a[0] == "m_esp_map"]
    assert [n for n in stub.objects if n.startswith("_hp_st_")] == []


def _apbs_map_borrowed_by_pocket(monkeypatch, tmp_path):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map"})
    tool = _fake_tools(tmp_path, _WRITES_ESP_MAP)
    monkeypatch.setattr(m, "find_tool", lambda n: tool)
    m.style_esp("m")
    m.style_esp("m", source="map", map="m_esp_map", name="pocket")
    return m, stub


def test_esp_refuses_to_drop_an_apbs_map_another_names_ramp_uses(monkeypatch, tmp_path):
    m, stub = _apbs_map_borrowed_by_pocket(monkeypatch, tmp_path)
    before = _snapshot(m, stub)
    # The unnamed run makes no map this time, so replacing its outputs would delete m_esp_map.
    with pytest.raises(m.CmdException) as info:
        m.style_esp("m", source="map", map="pot")
    assert str(info.value) == (
        "style_esp: m_esp_map is still used by pocket_esp_ramp; rerun that name with another map"
        " or run style_clear m first"
    )
    assert _snapshot(m, stub) == before
    assert {"m_esp_map", "pocket_esp_ramp"} <= set(stub.objects)
    assert m.read_record(stub)["owned"]["pocket_esp_ramp"]["ramp"]["map"] == "m_esp_map"


def test_esp_drops_its_apbs_map_once_no_other_name_uses_it(monkeypatch, tmp_path):
    m, stub = _apbs_map_borrowed_by_pocket(monkeypatch, tmp_path)
    m.style_esp("m", source="map", map="pot", name="pocket")
    m.style_esp("m", source="map", map="pot")
    owned = m.read_record(stub)["owned"]
    assert "m_esp_map" not in stub.objects
    assert "m_esp_map" not in owned
    assert owned["m_esp_ramp"]["ramp"]["map"] == "pot"
    assert owned["pocket_esp_ramp"]["ramp"]["map"] == "pot"
    assert [n for n in stub.objects if n.startswith("_hp_st_")] == []


def test_esp_colours_a_carved_surface_and_keeps_the_carve(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map"})
    m.style_surface("m", carve="lig")
    m.style_esp("m", source="map", map="pot")
    assert stub.object_settings["m_surf"]["surface_carve_selection"] == "m_carve"
    assert "m_carve" in stub.objects
    assert _esp_settings(stub, "m_surf") == {"surface_color": "m_esp_ramp", "surface_ramp_above_mode": 1}


def test_esp_on_a_named_surface(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map"})
    m.style_surface("m", name="pocket")
    m.style_esp("m", source="map", map="pot", name="pocket")
    assert "pocket_esp_ramp" in stub.objects
    assert m.read_record(stub)["owned"]["pocket_surf"]["command"] == "style_surface@pocket"


def test_esp_creates_a_named_surface_under_its_own_key(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map"})
    m.style_esp("m", source="map", map="pot", name="pocket")
    m.style_esp("m", source="map", map="pot", name="pocket")
    owned = m.read_record(stub)["owned"]
    assert owned["pocket_surf"]["command"] == "style_surface@pocket"
    assert owned["pocket_esp_ramp"]["command"] == "style_esp_ramp@pocket"


def test_esp_reruns_by_name_on_an_upgraded_record(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map"})
    m.style_esp("m", source="map", map="pot", name="pocket")
    stored = stub._pymol.session.hp_styling
    stored["version"] = 1
    for entry in stored["owned"].values():
        entry["command"] = entry["command"].split("@")[0]
    m.style_esp("m", source="map", map="pot", range="3", name="pocket")
    assert _ramp_levels(stub, "pocket_esp_ramp") == [-3.0, 0.0, 3.0]
    owned = m.read_record(stub)["owned"]
    assert owned["pocket_surf"]["command"] == "style_surface@pocket"
    assert owned["pocket_esp_ramp"]["command"] == "style_esp_ramp@pocket"


def test_clear_deletes_esp_outputs_under_every_key(monkeypatch):
    m, stub = _two_named_esp_runs(monkeypatch)
    m.style_clear("m", quiet="1")
    left = {"m_surf", "m_esp_ramp", "m_esp_map", "pocket_surf", "pocket_esp_ramp", "pocket_esp_map"}
    assert not left & set(stub.objects)
    assert [n for n in stub.objects if n.startswith("_hp_st_")] == []


def _replace_with_user_object(stub, name, settings):
    """Delete ``name`` and make the user's own object under it, with settings of the user's choosing."""
    stub.delete(name)
    stub.objects[name] = "object:map"
    stub.object_settings[name] = dict(settings)


_USER_SETTINGS = {"surface_color": "user_colour", "surface_ramp_above_mode": 7}


def test_switching_to_surface_leaves_a_user_object_that_replaced_the_isosurface(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map", "dens": "object:map"})
    m.style_esp("m", source="map", map="pot", density="dens")
    _replace_with_user_object(stub, "m_esp_iso", _USER_SETTINGS)
    m.style_esp("m", source="map", map="pot")
    assert stub.object_settings["m_esp_iso"] == _USER_SETTINGS
    m.style_reset(quiet="1")
    assert stub.object_settings["m_esp_iso"] == _USER_SETTINGS


def test_switching_to_density_leaves_a_user_object_that_replaced_the_surface(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map", "dens": "object:map"})
    m.style_esp("m", source="map", map="pot")
    _replace_with_user_object(stub, "m_surf", _USER_SETTINGS)
    m.style_esp("m", source="map", map="pot", density="dens")
    assert stub.object_settings["m_surf"] == _USER_SETTINGS
    m.style_reset(quiet="1")
    assert stub.object_settings["m_surf"] == _USER_SETTINGS


def test_a_failed_switch_keeps_the_previous_surface_coloured(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map", "dens": "object:map"})
    m.style_esp("m", source="map", map="pot")
    monkeypatch.setattr(stub, "isosurface", lambda *a, **k: (_ for _ in ()).throw(m.CmdException("boom")))
    with pytest.raises(m.CmdException, match="boom"):
        m.style_esp("m", source="map", map="pot", density="dens")
    assert _esp_settings(stub, "m_surf") == {"surface_color": "m_esp_ramp", "surface_ramp_above_mode": 1}


_WRITES_ESP_MAP = 'echo "write pot dx esp" > esp.in\ntouch esp.dx\n'


def _fake_tools(tmp_path, body):
    script = tmp_path / "tool.sh"
    script.write_text("#!/bin/sh\n" + body)
    script.chmod(0o755)
    return str(script)


_NOISY = "for i in $(seq 1 15); do echo out$i; echo err$i >&2; done\n"


def _capture_workdirs(monkeypatch, m):
    made = []
    real = m.tempfile.TemporaryDirectory

    class Spy(real):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            made.append(self.name)

    monkeypatch.setattr(m.tempfile, "TemporaryDirectory", Spy)
    return made


def test_apbs_nonzero_exit_reports_the_last_twenty_lines(monkeypatch, tmp_path):
    m, stub = surface_stub(monkeypatch)
    tool = _fake_tools(tmp_path, _NOISY + "exit 3\n")
    monkeypatch.setattr(m, "find_tool", lambda n: tool)
    made = _capture_workdirs(monkeypatch, m)
    before, owned = dict(stub.objects), dict(m.read_record(stub)["owned"])
    with pytest.raises(m.CmdException) as info:
        m.style_esp("m")
    header, _, tail = str(info.value).partition("\n")
    assert header == "style_esp: pdb2pqr30 failed with exit status 3"
    stdout = [f"out{i}" for i in range(1, 16)]
    stderr = [f"err{i}" for i in range(1, 16)]
    assert tail.splitlines() == (stdout + stderr)[-20:]
    assert dict(stub.objects) == before
    assert m.read_record(stub)["owned"] == owned
    assert len(made) == 1
    assert not Path(made[0]).exists()


class FakePipe:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class FakePopen:
    """A stand-in for ``subprocess.Popen`` that follows ``script``, one step per ``communicate`` call.

    A step is an exception to raise or an ``(stdout, stderr)`` pair to return.
    """

    script: ClassVar[list] = []
    made: ClassVar[list] = []

    def __init__(self, argv, **kwargs):
        self.argv, self.kwargs = argv, kwargs
        self.pid = 4242
        self.returncode = 0
        self.stdout, self.stderr = FakePipe(), FakePipe()
        self.communicate_timeouts = []
        self.wait_calls = []
        self.kills = 0
        self.wait_raises = False
        FakePopen.made.append(self)

    def communicate(self, timeout=None):
        self.communicate_timeouts.append(timeout)
        step = FakePopen.script.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step

    def kill(self):
        self.kills += 1

    def wait(self, timeout=None):
        self.wait_calls.append(timeout)
        if self.wait_raises:
            raise subprocess.TimeoutExpired("fake", timeout)
        return self.returncode


def _fake_popen(monkeypatch, m, script):
    FakePopen.script, FakePopen.made = list(script), []
    monkeypatch.setattr(m.subprocess, "Popen", FakePopen)
    killpgs = []
    monkeypatch.setattr(m.os, "killpg", lambda pid, sig: killpgs.append((pid, sig)))
    monkeypatch.setattr(m, "find_tool", lambda n: f"/fake/{n}")
    return killpgs


def _expired(out="", err=""):
    return subprocess.TimeoutExpired("fake", 1, output=out, stderr=err)


_PARTIAL = ("".join(f"out{i}\n" for i in range(1, 16)), "".join(f"err{i}\n" for i in range(1, 16)))


def test_apbs_timeout_reports_the_last_twenty_lines(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    _fake_popen(monkeypatch, m, [_expired(*_PARTIAL), _PARTIAL])
    made = _capture_workdirs(monkeypatch, m)
    before, owned = dict(stub.objects), dict(m.read_record(stub)["owned"])
    with pytest.raises(m.CmdException) as info:
        m.style_esp("m")
    header, _, tail = str(info.value).partition("\n")
    assert header == "style_esp: pdb2pqr30 timed out"
    assert tail.splitlines() == ([f"out{i}" for i in range(1, 16)] + [f"err{i}" for i in range(1, 16)])[-20:]
    assert dict(stub.objects) == before
    assert m.read_record(stub)["owned"] == owned
    assert len(made) == 1
    assert not Path(made[0]).exists()


def test_apbs_timeout_kills_the_tool_group(monkeypatch):
    m, _stub = surface_stub(monkeypatch)
    killpgs = _fake_popen(monkeypatch, m, [_expired(*_PARTIAL), _PARTIAL])
    with pytest.raises(m.CmdException, match="pdb2pqr30 timed out"):
        m.style_esp("m")
    (proc,) = FakePopen.made
    assert proc.kwargs["start_new_session"] is True
    assert killpgs == [(proc.pid, signal.SIGKILL)]


def _gone(*args, **kwargs):
    raise ProcessLookupError(3, "No such process")


@pytest.mark.parametrize("kills_find_it_gone", [False, True], ids=["real", "kills-raise"])
def test_apbs_drain_gives_up_on_held_pipes(monkeypatch, kills_find_it_gone):
    m, stub = surface_stub(monkeypatch)
    # The second communicate times out too: a process outside the group holds the pipes.
    killpgs = _fake_popen(monkeypatch, m, [_expired(*_PARTIAL), _expired(*_PARTIAL)])
    if kills_find_it_gone:
        # Neither kill may let an error replace the timeout message.
        monkeypatch.setattr(m.os, "killpg", _gone)
        monkeypatch.setattr(FakePopen, "kill", _gone)
    made = _capture_workdirs(monkeypatch, m)
    before, record = dict(stub.objects), copy.deepcopy(m.read_record(stub))
    with pytest.raises(m.CmdException) as info:
        m.style_esp("m")
    (proc,) = FakePopen.made
    assert proc.communicate_timeouts[1] == m._DRAIN_SECONDS
    assert proc.stdout.closed
    assert proc.stderr.closed
    assert proc.wait_calls == [m._DRAIN_SECONDS]
    assert killpgs == ([] if kills_find_it_gone else [(proc.pid, signal.SIGKILL)])
    header, _, tail = str(info.value).partition("\n")
    assert header == "style_esp: pdb2pqr30 timed out"
    assert tail.splitlines() == ([f"out{i}" for i in range(1, 16)] + [f"err{i}" for i in range(1, 16)])[-20:]
    assert dict(stub.objects) == before
    assert m.read_record(stub) == record
    assert len(made) == 1
    assert not Path(made[0]).exists()


@pytest.mark.parametrize(
    ("drained", "expected"),
    [("partial err\n", "partial err\n{note}"), ("partial err", "partial err\n{note}"), ("", "{note}")],
)
def test_unreapable_process_is_reported_not_waited_on(monkeypatch, drained, expected):
    m, _stub = surface_stub(monkeypatch)
    _fake_popen(monkeypatch, m, [_expired("partial out\n", drained)])
    proc = FakePopen(["tool"])
    proc.wait_raises = True
    stdout, stderr = m._stop_tool("pdb2pqr30", proc)
    assert stdout == "partial out\n"
    assert stderr == expected.format(note=f"pdb2pqr30: process {proc.pid} could not be reaped")
    assert proc.wait_calls == [m._DRAIN_SECONDS]


def test_apbs_map_path_reads_the_write_line(monkeypatch, tmp_path):
    m, _stub = surface_stub(monkeypatch)
    (tmp_path / "esp.in").write_text("elec\n  write pot dx esp_pot\nend\n")
    (tmp_path / "aaa.dx").write_text("")
    (tmp_path / "esp_pot.dx").write_text("")
    assert m.apbs_map_path(tmp_path / "esp.in") == tmp_path / "esp_pot.dx"


def test_apbs_map_path_reads_a_real_pdb2pqr_input(monkeypatch):
    m, _stub = surface_stub(monkeypatch)
    # pdb2pqr30 3.8.0 names the map after the PQR file; APBS appends .dx to that stem.
    assert m.apbs_map_path(APBS_DATA / "esp.in") == APBS_DATA / "esp.pqr.dx"


def test_apbs_map_path_without_a_write_line(monkeypatch, tmp_path):
    m, _stub = surface_stub(monkeypatch)
    (tmp_path / "esp.in").write_text("elec\nend\n")
    with pytest.raises(m.CmdException, match="no 'write pot dx' line"):
        m.apbs_map_path(tmp_path / "esp.in")


def _fake_apbs_run(monkeypatch, m, apbs_files):
    monkeypatch.setattr(m, "find_tool", lambda n: f"/fake/{n}")

    def run_tool(name, argv, workdir, deadline):
        if name == "pdb2pqr30":
            (workdir / "esp.in").write_text("elec\n  write pot dx esp_pot\nend\n")
        else:
            for file in apbs_files:
                (workdir / file).write_text("")

    monkeypatch.setattr(m, "_run_tool", run_tool)
    return types.SimpleNamespace(save=lambda *args: None)


def test_run_apbs_returns_the_named_map(monkeypatch, tmp_path):
    m, _stub = surface_stub(monkeypatch)
    stub = _fake_apbs_run(monkeypatch, m, ["aaa.dx", "esp_pot.dx"])
    assert m.run_apbs(stub, "m", tmp_path) == tmp_path / "esp_pot.dx"


def test_run_apbs_reports_a_missing_named_map(monkeypatch, tmp_path):
    m, _stub = surface_stub(monkeypatch)
    stub = _fake_apbs_run(monkeypatch, m, ["aaa.dx"])
    with pytest.raises(m.CmdException, match=r"apbs wrote no map at .*esp_pot\.dx"):
        m.run_apbs(stub, "m", tmp_path)


def test_apbs_failure_reports_tail_and_leaves_nothing(monkeypatch, tmp_path):
    m, stub = surface_stub(monkeypatch)
    monkeypatch.setattr(m, "find_tool", lambda n: shutil.which("false") if n == "apbs" else shutil.which("true"))
    before = set(stub.objects)
    with pytest.raises(m.CmdException, match="apbs"):
        m.style_esp("m")
    assert set(stub.objects) == before  # "m_surf" did not exist, so the surface made on the way is gone too
    assert m.read_record(stub)["owned"] == {}


def test_missing_tool(monkeypatch):
    m, _stub = surface_stub(monkeypatch)
    monkeypatch.setattr(m, "find_tool", lambda n: None)
    with pytest.raises(m.CmdException, match="pdb2pqr30 not found"):
        m.style_esp("m")


def test_a_user_object_made_after_the_switch_survives_reset(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map", "dens": "object:map"})
    m.style_esp("m", source="map", map="pot", density="dens")
    m.style_esp("m", source="map", map="pot")
    assert "m_esp_iso" not in stub.objects
    _replace_with_user_object(stub, "m_esp_iso", _USER_SETTINGS)
    m.style_reset(quiet="1")
    assert stub.object_settings["m_esp_iso"] == _USER_SETTINGS


def test_a_failed_switch_keeps_the_old_destination_baseline(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map", "dens": "object:map"})
    m.style_esp("m", source="map", map="pot", density="dens")
    baseline = m.read_record(stub)["objects"]["m_esp_iso"]
    with monkeypatch.context() as patch:
        patch.setattr(stub, "ramp_new", lambda *a, **k: (_ for _ in ()).throw(m.CmdException("boom")))
        with pytest.raises(m.CmdException, match="boom"):
            m.style_esp("m", source="map", map="pot")
    assert m.read_record(stub)["objects"]["m_esp_iso"] == baseline
    m.style_reset(quiet="1")
    assert "m_esp_iso" not in stub.objects


POLAR_S = "(s) and elem C and neighbor ((s) and elem N+O)"


def _polar_stub(monkeypatch):
    atoms = [
        _atom("s", 1, "C", "C1", "LIG"),
        _atom("s", 2, "O", "O2", "LIG"),
        _atom("s", 3, "C", "C3", "LIG"),
        _atom("s", 4, "N", "N4", "LIG"),
        _atom("s", 5, "C", "C5", "LIG"),
    ]
    bonds = {("s", 1, 2, 1), ("s", 3, 5, 1), ("s", 4, 5, 1)}
    return setup(monkeypatch, objects={"s": "object:molecule"}, atoms=atoms, bonds=bonds)


def test_stub_finds_polar_carbons_from_bonds(monkeypatch):
    _m, stub = _polar_stub(monkeypatch)
    assert stub.index(POLAR_S) == [("s", 1), ("s", 5)]


def test_stub_prefers_an_explicit_polar_selection(monkeypatch):
    _m, stub = _polar_stub(monkeypatch)
    stub.selections[POLAR_S] = [("s", 3)]
    assert stub.index(POLAR_S) == [("s", 3)]
