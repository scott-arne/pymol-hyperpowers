"""Tests for style_complex and style_grid."""

import inspect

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


@pytest.mark.parametrize(("covered", "expected"), [(0.30, 0.0), (0.31, 0.35), (0.0, 0.0), (1.0, 0.35)])
def test_auto_transparency(covered, expected):
    assert load_script().auto_transparency(covered) == expected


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
        stub.atoms[-1].update(resi=str(i), p=AtomProperties())
        stub.selections[SITE].append(("m", i))


def test_a_large_site_alone_keeps_the_cartoon_opaque(monkeypatch):
    m, stub = complex_stub(monkeypatch)
    _grow_site(stub)
    result = m.style_complex(LIG, frame="0", quiet="1")
    assert result["site_residues"] == 14
    assert result["transparency"] == 0.0


def test_auto_transparency_is_reported(monkeypatch, capsys):
    m, _ = complex_stub(monkeypatch)
    m.style_complex(LIG, frame="0")
    assert "transparency 0" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("covered", "chosen", "reason"),
    [
        (0.5, "0.35", "above the 30% coverage limit"),
        (0.1, "0", "within the 30% coverage limit"),
        (0.30, "0", "within the 30% coverage limit"),
    ],
)
def test_auto_transparency_reason_names_the_coverage_limit(monkeypatch, capsys, covered, chosen, reason):
    m, stub = complex_stub(monkeypatch)
    # A large site must not change the choice or the reason.
    _grow_site(stub)
    # The stub cannot frame, so the share ligand_coverage would measure is supplied directly, and
    # style_frame's own covered fraction, which must not decide, is set to the opposite side.
    monkeypatch.setattr(m, "style_frame", lambda *args, **kwargs: 1.0 - covered)
    monkeypatch.setattr(m, "ligand_coverage", lambda cmd, ligand: covered)
    result = m.style_complex(LIG)
    out = capsys.readouterr().out
    line = f"style_complex: cartoon transparency {chosen}, {covered * 100:.0f}% of the ligand covered ({reason})\n"
    assert line in out
    assert "14 site residues" in out
    assert result["covered"] == covered


# The protein backbone of the ligand's object, pocket included, as ligand_coverage selects it.
BACKBONE = f"(byobj ({LIG})) and polymer.protein and name N+CA+C+O"
VIEW = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, -50, 0, 0, 0, 40, 60, 0]


def coverage_stub(monkeypatch, backbone_coord):
    """``complex_stub`` with a camera, and a pocket backbone atom (index 10) at ``backbone_coord``.

    The view looks down -z from 50 A with clip planes at 40 and 60 A, so z = 3 lies inside the slab.
    """
    m, stub = complex_stub(monkeypatch)
    stub.atoms.append(_atom("m", 10, "C", "CA", "ALA", backbone_coord) | {"p": AtomProperties()})
    stub.selections[SITE].append(("m", 10))
    stub.selections[BACKBONE] = [("m", 1), ("m", 2), ("m", 10)]
    stub.settings["field_of_view"] = 20.0
    stub.view = list(VIEW)
    stub.get_view = lambda *args, **kwargs: tuple(stub.view)
    stub.get_state = lambda *args, **kwargs: 1
    stub.get_coords = lambda selection, *args, **kwargs: [a["coord"] for a in stub._selected_atoms(selection)] or None
    # The framing context leaves the pocket out, so style_frame alone would find nothing covered.
    monkeypatch.setattr(m, "style_frame", lambda *args, **kwargs: 0.0)
    return m, stub


def test_transparency_counts_pocket_backbone(monkeypatch):
    # In front of all three ligand atoms (3, 0, 0), (4, 0, 0) and (4, 1, 0), within 1.5 A on screen.
    m, _stub = coverage_stub(monkeypatch, (3.5, 0.3, 3.0))
    result = m.style_complex(LIG, quiet="1")
    assert result["covered"] == 1.0
    assert result["transparency"] == 0.35


def test_transparency_ignores_backbone_the_view_removes(monkeypatch):
    # Over the ligand on screen, but 35 A from the camera, in front of the front clip plane.
    m, _stub = coverage_stub(monkeypatch, (3.5, 0.3, 15.0))
    result = m.style_complex(LIG, quiet="1")
    assert result["covered"] == 0.0
    assert result["transparency"] == 0.0


# Camera 50 A from the origin with a 20 degree field of view and clip planes at 1 and 100 A, so every
# atom below lies inside the slab and inside the 900 x 640 image.
WIDE_SLAB_VIEW = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, -50, 0, 0, 0, 1, 100, 0]
OFF_AXIS_LIGAND = (4.0, 0.0, 0.0)
# 20 A nearer the camera than the ligand, with the ligand's camera-space x and y.
SAME_XY_BACKBONE = (4.0, 0.0, 20.0)
# 30 A from the camera against the ligand's 50 A, so x = 4 * 30 / 50 projects onto the ligand.
PROJECTED_BACKBONE = (2.4, 0.0, 20.0)


def projection_coverage(backbone_coord, orthoscopic):
    """Measure ``ligand_coverage`` for the off-axis ligand atom and one backbone atom."""
    stub = StubCmd(
        atoms=[
            _atom("m", 1, "C", "C1", "MK1", OFF_AXIS_LIGAND),
            _atom("m", 2, "C", "CA", "ALA", backbone_coord),
        ],
        objects={"m": "object:molecule"},
        selections={LIG: [("m", 1)], BACKBONE: [("m", 2)]},
        settings={"field_of_view": 20.0, "orthoscopic": orthoscopic},
        view=list(WIDE_SLAB_VIEW),
    )
    stub.get_view = lambda *args, **kwargs: tuple(stub.view)
    stub.get_state = lambda *args, **kwargs: 1
    stub.get_coords = lambda selection, *args, **kwargs: [a["coord"] for a in stub._selected_atoms(selection)] or None
    return load_script().ligand_coverage(stub, LIG)


def test_coverage_uses_projected_positions_off_axis():
    # Under perspective the nearer atom with equal x and y lands 2.7 A from the ligand on the focal
    # plane, and the atom at x = 2.4, 1.6 A away in raw x, lands on it.
    assert projection_coverage(SAME_XY_BACKBONE, "off") == 0.0
    assert projection_coverage(PROJECTED_BACKBONE, "off") == 1.0


def test_coverage_orthoscopic_compares_raw_positions():
    assert projection_coverage(SAME_XY_BACKBONE, "on") == 1.0
    assert projection_coverage(PROJECTED_BACKBONE, "on") == 0.0


@pytest.mark.parametrize(
    ("point", "perspective", "orthoscopic"),
    [
        # 30 A from the camera: perspective shows 5.3 A above the axis, orthoscopic 8.8 A at every depth.
        ((0.0, 7.0, 20.0), False, True),
        # 70 A from the camera: perspective shows 12.3 A above the axis.
        ((0.0, 10.0, -20.0), True, False),
    ],
)
def test_in_image_orthoscopic(point, perspective, orthoscopic):
    m = load_script()
    aspect = m.FRAME_WIDTH / m.FRAME_HEIGHT
    assert m.in_image(WIDE_SLAB_VIEW, point, 20.0, aspect) is perspective
    assert m.in_image(WIDE_SLAB_VIEW, point, 20.0, aspect, ortho=True) is orthoscopic


def test_ligand_coverage_projects_at_the_frame_size():
    m = load_script()
    params = inspect.signature(m.style_frame).parameters
    assert (str(m.FRAME_WIDTH), str(m.FRAME_HEIGHT)) == (params["width"].default, params["height"].default)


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


def test_note_on_screen_replaces_an_owner():
    m = load_script()
    record = {"accents": {}}
    m.note_on_screen(record, ["a"], "o")
    m.note_on_screen(record, ["b"], "o")
    assert record["accents"]["on_screen"] == {"o": ["b"]}


def test_grid_with_chains_colours_by_chain(monkeypatch):
    m, stub = complex_stub(monkeypatch, extra_objects=("n",))
    stub.selections["(m) and polymer.protein"] = [("m", 1)]
    stub.selections["(n) and polymer.protein"] = [("n", 1)]
    m.style_grid("m n", chains="1")
    for obj in ("m", "n"):
        carbons = [a for a in stub.atoms if a["model"] == obj and a["chain"] == "A" and a["elem"] == "C"]
        assert carbons
        assert all(a["color"] == "hp_st_light_1" for a in carbons)
