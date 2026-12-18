"""Tests for yrb_class and style_surface."""

import pytest

from support.styling import StubCmd, install_stub, load_script

POLYMER = "(m) and polymer and not hydro"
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


def surface_stub(monkeypatch):
    """A molecule ``m`` of five polymer atoms and two ligand atoms, ``lig`` and ``lig2``, with their selections.

    Polymer atoms 1 to 5 are Arg CB (yellow), Arg NH1 (blue), Ala O (white), Asp OD1 (red) and Ser CB,
    which is bonded to an oxygen (white).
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
    stub = StubCmd(
        atoms=atoms,
        objects={"m": "object:molecule"},
        selections={
            POLYMER: [("m", i) for i in range(1, 6)],
            POLAR_CARBONS: [("m_surf", 5)],
            "lig": [("m", 6)],
            "lig2": [("m", 7)],
        },
    )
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
