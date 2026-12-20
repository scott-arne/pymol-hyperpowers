import importlib.util
import subprocess
import sys
import types

import pytest

from support.py310 import python310
from support.styling import SCRIPT_PATH, load_script

IMPORT_BY_PATH = (
    "import importlib.util, sys\n"
    "spec = importlib.util.spec_from_file_location('pymol_styling', sys.argv[1])\n"
    "module = importlib.util.module_from_spec(spec)\n"
    "sys.modules[spec.name] = module\n"
    "spec.loader.exec_module(module)\n"
    "print('ok')\n"
)


def test_tint_values_are_the_okabe_ito_blend():
    m = load_script()
    okabe = ["#56B4E9", "#E69F00", "#CC79A7", "#009E73", "#0072B2", "#D55E00", "#F0E442"]
    tint = ["#ABDAF4", "#F3CF80", "#E6BCD3", "#80CFB9", "#80B9D9", "#EAAF80", "#F8F2A1"]
    assert [m.blend_white(c) for c in okabe] == tint
    assert [m.COLOURS[n] for n in m.PALETTES["tint"]] == [m.hex_rgb(c) for c in tint]


def test_palette_orders_and_lengths():
    m = load_script()
    assert m.COLOURS[m.PALETTES["light"][0]] == m.hex_rgb("#77AADD")
    assert m.COLOURS[m.PALETTES["muted"][8]] == m.hex_rgb("#882255")
    assert m.COLOURS[m.PALETTES["bright"][7]] == m.hex_rgb("#00CCCC")
    assert [len(m.PALETTES[k]) for k in ("light", "muted", "tint", "bright")] == [8, 9, 7, 8]
    assert m.palette_names("Light") == m.PALETTES["light"]
    with pytest.raises(m.CmdException, match="Light, Muted, Tint, Bright"):
        m.palette_names("pastel")


def test_assign_palette_cycles_and_reports_repeats():
    m = load_script()
    chains = [chr(ord("A") + i) for i in range(9)]
    colours, repeated = m.assign_palette(chains, "light")
    assert colours["A"] == "hp_st_light_1"
    assert colours["I"] == "hp_st_light_1"
    assert repeated == ["I"]


def test_every_colour_name_is_reserved_and_greys_are_exact():
    m = load_script()
    assert all(n.startswith("hp_st_") for n in m.COLOURS)
    assert m.COLOURS["hp_st_gray70"] == (0.70, 0.70, 0.70)
    assert m.COLOURS["hp_st_white"] == (1.0, 1.0, 1.0)
    assert m.COLOURS["hp_st_black"] == (0.0, 0.0, 0.0)
    assert m.COLOURS["hp_st_water"] == m.hex_rgb("#E0301E")
    assert m.COLOURS["hp_st_op_1"] == (0.733, 0.800, 0.933)


def test_delta_e76_reference_values():
    m = load_script()
    assert m.delta_e76((1.0, 1.0, 1.0), (0.0, 0.0, 0.0)) == pytest.approx(100.0, abs=0.01)
    assert m.delta_e76(m.hex_rgb("#E69F00"), (0.95, 0.78, 0.0)) == pytest.approx(20.9, abs=0.1)


def test_accent_choice():
    m = load_script()
    greys = [(0.85, 0.85, 0.85), (0.70, 0.70, 0.70)]
    assert m.choose_accent(greys, ()) == "hp_st_accent_1"
    light = [m.COLOURS[n] for n in m.PALETTES["light"]]
    assert m.choose_accent(light, ()) == "hp_st_accent_2"  # bluish green is 13.0 from Light #44BB99
    yrb_yellow = (0.95, 0.78, 0.0)
    assert m.choose_accent([yrb_yellow, m.hex_rgb("#009E73")], ()) == "hp_st_accent_3"  # orange is 20.9 from YRB yellow
    assert m.choose_accent(greys, {"hp_st_accent_1"}) == "hp_st_accent_2"


def test_define_colours_passes_float_lists():
    m = load_script()
    seen = []

    class C:
        def set_color(self, name, rgb):
            seen.append((name, rgb))

    m.define_colours(C())
    assert {n for n, _ in seen} == set(m.COLOURS)
    assert all(isinstance(v, float) for _, rgb in seen for v in rgb)


@pytest.mark.parametrize(("value", "expected"), [("0", False), ("1", True), (1, True)])
def test_parse_switch(value, expected):
    assert load_script().parse_switch(value, "ortho") is expected


def test_parse_switch_accepts_bools():
    m = load_script()
    assert m.parse_switch(True, "x") is True
    assert m.parse_switch(False, "x") is False


def test_parse_number_inside_range():
    m = load_script()
    assert m.parse_number("0.5", "x", 0, 1) == 0.5
    assert m.parse_number("0", "x", 0, 1) == 0
    assert m.parse_number("1", "x", 0, 1) == 1


def test_parse_choice_ignores_case():
    assert load_script().parse_choice("YRB", "scheme", ("yrb", "plain")) == "yrb"


def test_parse_errors_name_the_argument():
    m = load_script()
    with pytest.raises(m.CmdException, match="ortho"):
        m.parse_switch("yes", "ortho")
    with pytest.raises(m.CmdException, match="samples"):
        m.parse_number("1", "samples", low=2)
    with pytest.raises(m.CmdException, match=r"mode.*site, overview"):
        m.parse_choice("closeup", "mode", ("site", "overview"))


def test_script_compiles_under_python_310():
    interpreter = python310()
    result = subprocess.run(
        [interpreter, "-I", "-m", "py_compile", str(SCRIPT_PATH)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


def test_script_imports_under_python_310_without_pymol():
    interpreter = python310()
    result = subprocess.run(
        [interpreter, "-I", "-c", IMPORT_BY_PATH, str(SCRIPT_PATH)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


def test_colours_are_defined_when_the_script_loads_inside_pymol(monkeypatch):
    calls = []
    registered = {}
    # A fresh session: no hp_st_ colour is defined yet.
    fake_cmd = types.SimpleNamespace(
        set_color=lambda name, rgb: calls.append((name, rgb)),
        get_color_index=lambda name: -1,
        extend=registered.__setitem__,
        _pymol=types.SimpleNamespace(session=types.SimpleNamespace()),
    )
    fake_pymol = types.SimpleNamespace(cmd=fake_cmd, CmdException=type("CmdException", (Exception,), {}))
    monkeypatch.setitem(sys.modules, "pymol", fake_pymol)
    spec = importlib.util.spec_from_file_location("pymol_styling_fresh_load", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert {name for name, _ in calls} == set(module.COLOURS)
    assert all(isinstance(c, float) for _, rgb in calls for c in rgb)
    # Later tasks register more commands, so check the ones this test is about.
    expected = {"style_reset": module.style_reset, "style_clear": module.style_clear}
    assert registered.items() >= expected.items()
