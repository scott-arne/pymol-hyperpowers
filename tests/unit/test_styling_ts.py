"""Tests for the Bondi radii, the element colours and style_ts."""

import pytest

from support.styling import StubCmd, install_stub, load_script

HYDROGENS = "(ts) and hydro"
# The outer parentheses matter: PyMOL's ``neighbor`` takes everything to its right.
CARBON_HYDROGENS = "(ts) and hydro and (neighbor ((ts) and elem C))"
KEEP = "ts and name H7"


def _atom(index, elem, name):
    return {
        "model": "ts",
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
        "coord": (float(index), 0.0, 0.0),
    }


def ts_stub(monkeypatch, *, settings=None):
    """A molecule ``ts`` of a carbon, two hydrogens on it (H6 and H7) and an oxygen, every vdw 1.0."""
    atoms = [_atom(1, "C", "C1"), _atom(2, "H", "H6"), _atom(3, "H", "H7"), _atom(4, "O", "O1")]
    selections = {
        HYDROGENS: [("ts", 2), ("ts", 3)],
        CARBON_HYDROGENS: [("ts", 2), ("ts", 3)],
        f"{CARBON_HYDROGENS} and not ({KEEP})": [("ts", 2)],
        f"(ts) and ({KEEP})": [("ts", 3)],
        "(ts) and (ts and name Q9)": [],
    }
    bonds = {("ts", 1, 2, 1), ("ts", 1, 3, 1), ("ts", 1, 4, 1)}
    stub = StubCmd(
        atoms=atoms, objects={"ts": "object:molecule"}, selections=selections, bonds=bonds, settings=settings
    )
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
    assert sorted(a["vdw"] for a in shell) == [1.2, 1.2, 1.52, 1.7]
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
