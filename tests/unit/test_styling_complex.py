"""Tests for style_complex and style_grid."""

import pytest

from support.styling import AtomProperties, StubCmd, install_stub, load_script

LIG = "resn MK1"
SITE = f"byres (polymer.protein within 4 of ({LIG})) and not ({LIG})"


def _atom(model, index, elem, name, resn, coord):  # noqa: PLR0917  # one parameter per atom field
    return {
        "model": model,
        "index": index,
        "ID": index,
        "elem": elem,
        "name": name,
        "resn": resn,
        "resi": "1" if resn != "HOH" else str(index),
        "chain": "A",
        "segi": "",
        "color": 3,
        "vdw": 1.7,
        "ss": "L",
        "reps": 33,
        "coord": coord,
    }


def water_scope():
    """The waters of every object that holds a ligand or site atom, as style_complex words it."""
    return f"resn HOH and (byobj (({LIG}) or ({SITE})))"


def complex_stub(monkeypatch, *, second_ligand_object=False, extra_objects=()):
    """A molecule ``m``: three protein atoms and a hydrogen, ligand ``MK1`` (C, N, H), and two waters.

    The first water (index 8) bridges the ligand and the site; the second (index 9) does not. The
    selections the commands build are registered by their text, as the stub does not parse them.
    """
    m = load_script()
    atoms = [
        _atom("m", 1, "N", "N", "ALA", (0.0, 0.0, 0.0)),
        _atom("m", 2, "C", "CA", "ALA", (1.0, 0.0, 0.0)),
        _atom("m", 3, "C", "CB", "ALA", (2.0, 0.0, 0.0)),
        _atom("m", 4, "H", "H", "ALA", (0.0, 1.0, 0.0)),
        _atom("m", 5, "C", "C1", "MK1", (3.0, 0.0, 0.0)),
        _atom("m", 6, "N", "N1", "MK1", (4.0, 0.0, 0.0)),
        _atom("m", 7, "H", "H1", "MK1", (4.0, 1.0, 0.0)),
        _atom("m", 8, "O", "O", "HOH", (3.0, 2.0, 0.0)),
        _atom("m", 9, "O", "O", "HOH", (30.0, 2.0, 0.0)),
    ]
    objects = {"m": "object:molecule"}
    lig_atoms = [("m", 5), ("m", 6), ("m", 7)]
    if second_ligand_object:
        atoms.append(_atom("m2", 1, "C", "C1", "MK1", (9.0, 0.0, 0.0)))
        objects["m2"] = "object:molecule"
        lig_atoms.append(("m2", 1))
    for name in extra_objects:
        atoms.append(_atom(name, 1, "C", "CA", "ALA", (0.0, 0.0, 9.0)))
        objects[name] = "object:molecule"
    site_atoms = [("m", 1), ("m", 2), ("m", 3), ("m", 4)]
    waters = m.water_selection(LIG, SITE)
    selections = {
        LIG: lig_atoms,
        SITE: site_atoms,
        "(m) and polymer.protein": site_atoms,
        waters: [("m", 8)],
        water_scope(): [("m", 8), ("m", 9)],
        f"({water_scope()}) and not ({waters})": [("m", 9)],
    }
    stub = StubCmd(
        atoms=atoms,
        objects=objects,
        bonds={("m", 1, 2, 1), ("m", 2, 3, 1), ("m", 5, 6, 1)},
        selections=selections,
    )
    stub.zoom = lambda *args, **kwargs: stub.calls.append(("zoom", args, kwargs))
    install_stub(monkeypatch, stub)
    return load_script(), stub


def queries(stub):
    """Every selection text the commands passed to the stub, without outer parentheses."""
    found = []
    for _, args, _ in stub.calls:
        for arg in args:
            if not isinstance(arg, str):
                continue
            text = arg.strip()
            while text.startswith("(") and text.endswith(")") and stub._balanced(text[1:-1]):
                text = text[1:-1].strip()
            found.append(text)
    return found


@pytest.mark.parametrize(
    ("covered", "residues", "expected"), [(0.30, 12, 0.0), (0.31, 0, 0.35), (0.0, 13, 0.35), (0.0, 0, 0.0)]
)
def test_auto_transparency(covered, residues, expected):
    assert load_script().auto_transparency(covered, residues) == expected


def test_water_selection_text():
    assert load_script().water_selection("L", "S") == (
        "((resn HOH and name O) within 3.3 of ((L) and elem N+O))"
        " and ((resn HOH and name O) within 3.3 of ((S) and elem N+O))"
    )


def test_complex_defaults(monkeypatch):
    m, stub = complex_stub(monkeypatch)
    result = m.style_complex(LIG, frame="0", quiet="1")
    assert result["waters"] == 1
    assert result["transparency"] == 0.0
    assert result["covered"] == 0.0
    assert result["site_residues"] == 1
    assert str(result["accent"]).startswith("hp_st_accent_")
    assert SITE in queries(stub)
    assert not any(n == "hide" and "name N+C+O" in str(a) for n, a, _ in stub.calls)


def test_complex_colours_and_waters(monkeypatch):
    m, stub = complex_stub(monkeypatch)
    m.style_complex(LIG, frame="0", quiet="1")
    colours = {a["index"]: a["color"] for a in stub.atoms}
    assert colours[2] == "hp_st_gray70"
    assert colours[3] == "hp_st_gray70"
    assert colours[4] == "hp_st_white"
    assert colours[7] == "hp_st_white"
    assert colours[8] == "hp_st_water"
    assert colours[9] == 3
    assert stub.atom_settings[("m", 8)]["sphere_scale"] == 0.25
    shown = [(n, a) for n, a, _ in stub.calls if n == "show" and a[0] == "spheres"]
    hidden = [a for n, a, _ in stub.calls if n == "hide"]
    assert len(shown) == 1
    assert len(hidden) == 1
    assert hidden[0][0] == "everything"
    assert stub.bond_settings[("m", 2, 3)]["stick_radius"] == 0.15
    assert stub.bond_settings[("m", 5, 6)]["stick_radius"] == 0.22
    assert stub.atoms[4]["color"].startswith("hp_st_accent_")


def test_complex_never_changes_hydrogen_visibility(monkeypatch):
    m, stub = complex_stub(monkeypatch)
    m.style_complex(LIG, frame="0", quiet="1")
    assert not any(n in ("show", "hide") and "elem H" in str(a) for n, a, _ in stub.calls)


def test_transparency_argument(monkeypatch):
    m, stub = complex_stub(monkeypatch)
    with pytest.raises(m.CmdException, match="transparency must be auto or a number"):
        m.style_complex(LIG, transparency="abc")
    assert not any(n in ("color", "set") for n, _, _ in stub.calls)
    m.style_complex(LIG, frame="0", transparency="0.4", quiet="1")
    assert stub.object_settings["m"]["cartoon_transparency"] == 0.4


def test_transparency_out_of_range(monkeypatch):
    m, _ = complex_stub(monkeypatch)
    with pytest.raises(m.CmdException, match="transparency must be auto or a number"):
        m.style_complex(LIG, transparency="1.5")


def _grow_site(stub):
    """Add 13 one-atom residues to the site, for 14 in all."""
    for i in range(10, 23):
        stub.atoms.append(_atom("m", i, "C", "CA", "GLY", (0.0, 0.0, float(i))))
        stub.atoms[-1].update(resi=str(i), p=stub.atoms[0]["p"].__class__())
        stub.selections[SITE].append(("m", i))


def test_auto_transparency_from_site_size(monkeypatch):
    m, stub = complex_stub(monkeypatch)
    _grow_site(stub)
    result = m.style_complex(LIG, frame="0", quiet="1")
    assert result["site_residues"] == 14
    assert result["transparency"] == 0.35


def test_auto_transparency_is_reported(monkeypatch, capsys):
    m, _ = complex_stub(monkeypatch)
    m.style_complex(LIG, frame="0")
    assert "transparency 0" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("covered", "big_site", "chosen", "reason"),
    [
        (0.5, False, "0.35", "above the 30% coverage limit"),
        (0.1, True, "0.35", "above the 12 residue limit"),
        (0.5, True, "0.35", "above the 30% coverage and 12 residue limits"),
        (0.1, False, "0", "within the 30% and 12 residue limits"),
    ],
)
def test_auto_transparency_reason_names_the_limits_exceeded(  # noqa: PLR0917  # pytest fixtures and parameters
    monkeypatch, capsys, covered, big_site, chosen, reason
):
    m, stub = complex_stub(monkeypatch)
    if big_site:
        _grow_site(stub)
    # The stub cannot frame, so the covered share style_frame would report is supplied directly.
    monkeypatch.setattr(m, "style_frame", lambda *args, **kwargs: covered)
    m.style_complex(LIG)
    residues = 14 if big_site else 1
    line = (
        f"style_complex: cartoon transparency {chosen}, {covered * 100:.0f}% of the ligand covered"
        f" and {residues} site residues ({reason})\n"
    )
    assert line in capsys.readouterr().out


def test_ligand_spanning_objects_is_refused(monkeypatch):
    m, stub = complex_stub(monkeypatch, second_ligand_object=True)
    with pytest.raises(m.CmdException, match="lig"):
        m.style_complex(LIG)
    assert not any(n == "color" for n, _, _ in stub.calls)


def test_empty_ligand_and_site_are_refused(monkeypatch):
    m, stub = complex_stub(monkeypatch)
    stub.selections["resn NOPE"] = []
    with pytest.raises(m.CmdException, match="lig"):
        m.style_complex("resn NOPE", frame="0")
    with pytest.raises(m.CmdException, match="site"):
        m.style_complex(LIG, site="resn NOPE", frame="0")


def test_bad_arguments_change_nothing(monkeypatch):
    m, stub = complex_stub(monkeypatch)
    for kwargs in ({"chains": "x"}, {"palette": "Nope"}, {"frame": "2"}, {"quiet": "x"}):
        with pytest.raises(m.CmdException, match=next(iter(kwargs))):
            m.style_complex(LIG, **kwargs)
    assert not any(n in ("color", "set", "alter") for n, _, _ in stub.calls)


def test_chains_use_the_palette(monkeypatch):
    m, stub = complex_stub(monkeypatch)
    m.style_complex(LIG, chains="1", palette="Muted", frame="0", quiet="1")
    assert stub.atom_settings[("m", 1)]["cartoon_color"] == "hp_st_muted_1"
    assert stub.atoms[1]["color"] == "hp_st_gray70"


def test_complex_then_reset_restores_reps_and_colours(monkeypatch):
    m, stub = complex_stub(monkeypatch)
    before = [(a["color"], a["reps"]) for a in stub.atoms]
    m.style_complex(LIG, frame="0", quiet="1")
    m.style_reset(quiet="1")
    assert [(a["color"], a["reps"]) for a in stub.atoms] == before


def test_reset_restores_water_reps_that_the_command_hid(monkeypatch):
    m, stub = complex_stub(monkeypatch)
    waters = [a for a in stub.atoms if a["resn"] == "HOH"]
    m.style_complex(LIG, frame="0", quiet="1")
    assert [a["reps"] for a in waters] == [35, 0]
    m.style_reset(quiet="1")
    assert [a["reps"] for a in waters] == [33, 33]


def test_failure_rolls_back_water_reps(monkeypatch):
    m, stub = complex_stub(monkeypatch)
    stub.fail_after["hide"] = 1
    with pytest.raises(m.CmdException, match="injected hide failure after acting"):
        m.style_complex(LIG, frame="0", quiet="1")
    assert [a["reps"] for a in stub.atoms if a["resn"] == "HOH"] == [33, 33]


def test_waters_in_a_second_object_are_hidden_unless_bridging(monkeypatch):
    m, stub = complex_stub(monkeypatch, extra_objects=("n",))
    for index, x in ((2, 0.5), (3, 30.0)):
        stub.atoms.append(_atom("n", index, "O", "O", "HOH", (x, 0.0, 9.0)) | {"p": AtomProperties()})
    waters = m.water_selection(LIG, SITE)
    stub.selections[SITE] = [("m", 1), ("m", 2), ("m", 3), ("m", 4), ("n", 1)]
    stub.selections[waters] = [("m", 8), ("n", 2)]
    stub.selections[water_scope()] = [("m", 8), ("m", 9), ("n", 2), ("n", 3)]
    stub.selections[f"({water_scope()}) and not ({waters})"] = [("m", 9), ("n", 3)]
    result = m.style_complex(LIG, frame="0", quiet="1")
    reps = {(a["model"], a["index"]): a["reps"] for a in stub.atoms if a["resn"] == "HOH"}
    assert reps == {("m", 8): 35, ("m", 9): 0, ("n", 2): 35, ("n", 3): 0}
    assert result["waters"] == 2
    m.style_reset(quiet="1")
    assert [a["reps"] for a in stub.atoms if a["resn"] == "HOH"] == [33] * 4


def test_failure_rolls_back(monkeypatch):
    m, stub = complex_stub(monkeypatch)
    before = [(a["color"], a["reps"]) for a in stub.atoms]
    stub.fail["show"] = 1
    with pytest.raises(m.CmdException, match="injected show failure"):
        m.style_complex(LIG, frame="0", quiet="1")
    assert [(a["color"], a["reps"]) for a in stub.atoms] == before
    assert stub.bond_settings == {}


def test_grid_sets_globals_and_colours_each(monkeypatch):
    m, stub = complex_stub(monkeypatch, extra_objects=("n",))
    stub.selections["(m) and polymer.protein"] = [("m", 1)]
    stub.selections["(n) and polymer.protein"] = [("n", 1)]
    m.style_grid("m n")
    assert stub.settings["grid_mode"] == 1
    assert stub.settings["orthoscopic"] == 1
    assert stub.atom_settings[("m", 1)]["cartoon_color"] == "hp_st_gray85"
    assert stub.atom_settings[("n", 1)]["cartoon_color"] == "hp_st_gray85"
    assert next(a for a in stub.atoms if a["model"] == "n")["color"] == "hp_st_gray85"
    assert any(n == "zoom" for n, _, _ in stub.calls)


def test_grid_refuses_a_non_molecule_before_changing_anything(monkeypatch):
    m, stub = complex_stub(monkeypatch)
    stub.objects["map1"] = "object:map"
    with pytest.raises(m.CmdException, match="map1"):
        m.style_grid("m map1")
    assert "grid_mode" not in stub.settings
    assert not any(n == "color" for n, _, _ in stub.calls)
    with pytest.raises(m.CmdException, match="objs"):
        m.style_grid("  ")
