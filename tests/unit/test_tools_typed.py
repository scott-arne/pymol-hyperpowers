import pytest

from pymol_hyperpowers import app
from support.mcp_client import list_tools, tool_error, tool_value

TYPED_TOOLS = {
    "iterate", "alter", "get_model", "get_fastastr", "get_coords", "get_chains", "get_names",
    "get_object_list", "count_atoms", "count_states", "get_extent", "select",
    "get_distance", "get_angle", "get_dihedral", "get_area",
    "align", "cealign", "rms",
    "get_view", "set_view",
}  # fmt: skip


@pytest.fixture
def server(state_dir, plugin_session):
    context = app.ToolContext()
    yield app.build_server(context)
    context.pool.close_all()


def last_call(fake_cmd, name):
    return fake_cmd.called(name)[-1]


def test_the_typed_tools_are_registered(server):
    missing = TYPED_TOOLS - {tool.name for tool in list_tools(server)}
    assert not missing


def test_iterate_returns_one_dict_per_atom(server):
    assert tool_value(server, "iterate", {"selection": "all", "properties": ["name", "b"]}) == [
        {"name": "N", "b": 10.0},
        {"name": "CA", "b": 20.0},
        {"name": "C", "b": 30.0},
    ]


def test_alter_returns_the_count_and_passes_the_expression(server, fake_cmd):
    assert tool_value(server, "alter", {"selection": "chain A", "expression": "b=0"}) == 3
    assert last_call(fake_cmd, "alter") == ("alter", ("chain A", "b=0"), {})


def test_get_model_returns_typed_atoms(server, fake_cmd):
    value = tool_value(server, "get_model", {"selection": "name CA"})
    assert value["n_atoms"] == 1
    [atom] = value["atoms"]
    assert atom["name"] == "CA"
    assert atom["b"] == 12.5
    assert atom["coord"] == [1.0, 2.0, 3.0]
    assert atom["segi"] is None
    assert type(atom["formal_charge"]) is int  # PyMOL sends 0.0; the schema says int
    assert last_call(fake_cmd, "get_model") == ("get_model", ("name CA",), {"state": 1})


def test_get_fastastr(server, fake_cmd):
    assert tool_value(server, "get_fastastr") == ">1ubq_A\nMQIF\n"
    assert last_call(fake_cmd, "get_fastastr") == ("get_fastastr", ("all",), {"state": -1})


def test_get_coords_and_an_empty_selection(server):
    assert tool_value(server, "get_coords") == [[1.0, 2.0, 3.0]]
    assert tool_value(server, "get_coords", {"selection": "none"}) == []


def test_get_chains_names_and_object_list(server, fake_cmd):
    assert tool_value(server, "get_chains") == ["A", "B"]
    assert tool_value(server, "get_names", {"type": "selections", "enabled_only": True}) == ["sele"]
    assert last_call(fake_cmd, "get_names") == ("get_names", ("selections",), {"enabled_only": 1})
    assert tool_value(server, "get_object_list") == ["1ubq"]
    assert last_call(fake_cmd, "get_object_list") == ("get_object_list", ("(all)",), {})


def test_get_names_refuses_a_type_outside_its_list(server):
    assert tool_error(server, "get_names", {"type": "everything"})


def test_get_names_offers_every_type_pymol_accepts(server):
    # The modes cmd.get_names accepts in PyMOL 3.1 (pymol/querying.py); the live tests check each one.
    pymol_types = {
        "objects", "selections", "all", "public", "public_objects", "public_selections",
        "public_nongroup_objects", "public_group_objects", "nongroup_objects", "group_objects",
    }  # fmt: skip
    [tool] = [tool for tool in list_tools(server) if tool.name == "get_names"]
    assert set(tool.input_schema["properties"]["type"]["enum"]) == pymol_types


def test_count_atoms_and_states(server, fake_cmd):
    assert tool_value(server, "count_atoms", {"selection": "chain A"}) == 2
    assert last_call(fake_cmd, "count_atoms") == ("count_atoms", ("chain A",), {"state": -1})
    assert tool_value(server, "count_states") == 1


def test_get_extent(server):
    assert tool_value(server, "get_extent") == {"min": [0.0, 0.0, 0.0], "max": [1.0, 2.0, 3.0]}


def test_select_returns_the_atom_count(server, fake_cmd):
    assert tool_value(server, "select", {"name": "site", "selection": "chain A"}) == 2
    assert last_call(fake_cmd, "select") == ("select", ("site", "chain A"), {"enable": 1})
    assert tool_value(server, "select", {"name": "nothing", "selection": "none", "enable": False}) == 0
    assert last_call(fake_cmd, "select")[2] == {"enable": 0}


def test_geometry_tools(server, fake_cmd):
    assert tool_value(server, "get_distance", {"atom1": "a", "atom2": "b"}) == 3.8
    assert last_call(fake_cmd, "get_distance") == ("get_distance", ("a", "b"), {"state": -1})
    assert tool_value(server, "get_angle", {"atom1": "a", "atom2": "b", "atom3": "c"}) == 109.5
    assert last_call(fake_cmd, "get_angle") == ("get_angle", ("a", "b", "c"), {"state": -1})
    dihedral = {"atom1": "a", "atom2": "b", "atom3": "c", "atom4": "d", "state": 2}
    assert tool_value(server, "get_dihedral", dihedral) == -60.0
    assert last_call(fake_cmd, "get_dihedral") == ("get_dihedral", ("a", "b", "c", "d"), {"state": 2})
    assert tool_value(server, "get_area", {"selection": "chain A"}) == 1234.5
    assert last_call(fake_cmd, "get_area") == ("get_area", ("chain A",), {"state": -1})


def test_get_area_says_pymols_settings_choose_the_surface(server):
    [tool] = [tool for tool in list_tools(server) if tool.name == "get_area"]
    assert "dot_solvent" in tool.description
    assert "dot_density" in tool.description


def test_align_names_the_seven_values_and_passes_its_options(server, fake_cmd):
    value = tool_value(server, "align", {"mobile": "m", "target": "t", "object_name": "aln", "transform": False})
    assert value == {
        "rmsd_refined": 0.5,
        "n_atoms_refined": 100,
        "n_cycles": 3,
        "rmsd_initial": 0.9,
        "n_atoms_initial": 120,
        "raw_score": 250.0,
        "n_residues_aligned": 60,
    }
    assert last_call(fake_cmd, "align") == (
        "align",
        ("m", "t"),
        {"cycles": 5, "cutoff": 2.0, "transform": 0, "object": "aln"},
    )


def test_align_with_super(server, fake_cmd):
    assert tool_value(server, "align", {"mobile": "m", "target": "t", "method": "super"})["rmsd_refined"] == 0.6
    assert last_call(fake_cmd, "super") == ("super", ("m", "t"), {"cycles": 5, "cutoff": 2.0, "transform": 1})


def test_cealign_passes_the_target_first(server, fake_cmd):
    assert tool_value(server, "cealign", {"mobile": "m", "target": "t"}) == {
        "RMSD": 1.2,
        "alignment_length": 64,
        "rotation_matrix": [1.0] * 16,
    }
    assert last_call(fake_cmd, "cealign") == ("cealign", ("t", "m"), {"transform": 1})


def test_rms_chooses_rms_cur_or_rms(server, fake_cmd):
    assert tool_value(server, "rms", {"mobile": "1ubq", "target": "chain A"}) == 0.5
    assert last_call(fake_cmd, "rms_cur") == ("rms_cur", ("1ubq", "chain A"), {"matchmaker": 0})
    assert tool_value(server, "rms", {"mobile": "1ubq", "target": "chain A", "fit": True, "matchmaker": 1}) == 0.7
    assert last_call(fake_cmd, "rms") == ("rms", ("1ubq", "chain A"), {"matchmaker": 1})


def test_rms_on_an_invalid_selection_is_refused_before_pymol_sees_it(server, fake_cmd):
    assert "InvalidSelection" in tool_error(server, "rms", {"mobile": "nonsense", "target": "1ubq"})
    assert fake_cmd.called("rms_cur") == []


def test_get_and_set_view(server, fake_cmd):
    view = tool_value(server, "get_view")
    assert view == [float(i) for i in range(18)]
    assert tool_value(server, "set_view", {"view": view, "animate": 1.5}) is None
    assert last_call(fake_cmd, "set_view") == ("set_view", (view,), {"animate": 1.5})


def test_set_view_refuses_a_list_that_is_not_18_values(server, fake_cmd):
    assert "18" in tool_error(server, "set_view", {"view": [1.0, 2.0]})
    assert fake_cmd.called("set_view") == []


def test_a_pymol_error_reaches_the_agent_with_its_type_and_message(server):
    text = tool_error(server, "count_atoms", {"selection": "nonsense"})
    assert "FakeCmdError" in text
    assert "Invalid selection name" in text
