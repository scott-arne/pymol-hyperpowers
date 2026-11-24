import base64
from pathlib import Path

import pytest

from pymol_hyperpowers import app, plugin
from support.live import HeadlessPymol, pymol_executable, wait_for_sessions
from support.mcp_client import call_tool, error_text, list_tools, tool_error, tool_value

pytestmark = pytest.mark.live

PEPTIDE = Path(__file__).resolve().parents[1] / "data" / "peptide.pdb"  # 12 residues, ACDEFGHIKLMN, chain A, 94 atoms
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


@pytest.fixture(autouse=True)
def private_state_dir():
    """Override the conftest fixture: the module-scoped ``server`` fixture sets the state directory here."""


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """One headless PyMOL for the module, with the peptide loaded, behind an in-process MCP server."""
    executable = pymol_executable()
    root = tmp_path_factory.mktemp("live-tools")
    state = root / "state"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv(plugin.STATE_DIR_ENV, str(state))
        pymol = HeadlessPymol(executable, state, root / "pymol.log")
        context = app.ToolContext()
        try:
            wait_for_sessions(state, 1)
            server = app.build_server(context)
            assert tool_value(server, "load", {"filename": str(PEPTIDE)}) == "peptide"
            yield server
        finally:
            context.pool.close_all()
            pymol.quit()


def test_session_tools(server):
    [listed] = tool_value(server, "list_sessions")
    assert "peptide" in listed["objects"]
    assert tool_value(server, "use_session", {"name": listed["name"]})["selected"] is True
    status = tool_value(server, "status")
    assert status["session"] == listed["name"]
    assert "peptide" in status["objects"]


def test_status_leaves_out_pymols_internal_selections(server):
    tool_value(server, "do", {"command": "select mine, peptide and resi 1\nselect _internal, peptide and resi 2"})
    selections = tool_value(server, "status")["selections"]
    assert "mine" in selections
    assert "_internal" not in selections


def test_do_and_run(server):
    result = tool_value(server, "do", {"command": "hide everything\nshow cartoon, peptide\ncolor red, resi 1"})
    assert result["warnings"] == []
    assert "colr" in tool_error(server, "do", {"command": "colr red, peptide"})
    assert tool_value(server, "run", {"code": "n = cmd.count_atoms('peptide')", "return_expr": "n"})["value"] == 94


def test_query_tools(server):
    rows = tool_value(server, "iterate", {"selection": "peptide and name CA", "properties": ["resn", "resi"]})
    assert len(rows) == 12
    assert rows[0] == {"resn": "ALA", "resi": "1"}
    assert tool_value(server, "alter", {"selection": "peptide", "expression": "b=1.0"}) == 94
    model = tool_value(server, "get_model", {"selection": "peptide and resi 1"})
    assert model["n_atoms"] == len(model["atoms"]) == 5
    assert "ACDEFGHIKLMN" in tool_value(server, "get_fastastr", {"selection": "peptide"}).replace("\n", "")
    coords = tool_value(server, "get_coords", {"selection": "peptide and name CA"})
    assert len(coords) == 12
    assert all(len(xyz) == 3 for xyz in coords)
    assert tool_value(server, "get_chains", {"selection": "peptide"}) == ["A"]
    assert "peptide" in tool_value(server, "get_names")
    assert "peptide" in tool_value(server, "get_object_list")
    assert tool_value(server, "count_atoms", {"selection": "peptide"}) == 94
    assert tool_value(server, "count_states", {"selection": "peptide"}) == 1
    extent = tool_value(server, "get_extent", {"selection": "peptide"})
    assert len(extent["min"]) == len(extent["max"]) == 3
    assert tool_value(server, "select", {"name": "cas", "selection": "peptide and name CA"}) == 12


def test_get_names_offers_only_types_pymol_accepts(server):
    [tool] = [tool for tool in list_tools(server) if tool.name == "get_names"]
    offered = tool.input_schema["properties"]["type"]["enum"]
    rejected = [kind for kind in offered if call_tool(server, "get_names", {"type": kind}).is_error]
    assert rejected == []


def test_geometry_tools(server):
    n, ca, c = "peptide///1/N", "peptide///1/CA", "peptide///1/C"
    assert 1.3 < tool_value(server, "get_distance", {"atom1": n, "atom2": ca}) < 1.6
    assert 100 < tool_value(server, "get_angle", {"atom1": n, "atom2": ca, "atom3": c}) < 120
    dihedral = tool_value(server, "get_dihedral", {"atom1": n, "atom2": ca, "atom3": c, "atom4": "peptide///2/N"})
    assert -180 <= dihedral <= 180
    assert tool_value(server, "get_area", {"selection": "peptide"}) > 0


def test_alignment_tools(server):
    # CE refuses a chain as short as the 12-residue peptide, so this builds a 30-residue helix.
    build = "fab ACDEFGHIKLMNPQRSTVWYACDEFGHIKL, helix, ss=1\ncreate copy, helix\ntranslate [5, 0, 0], copy"
    tool_value(server, "do", {"command": build})
    aligned = tool_value(server, "align", {"mobile": "copy", "target": "helix"})
    assert aligned["rmsd_refined"] < 0.01
    assert aligned["n_atoms_refined"] > 0
    assert tool_value(server, "cealign", {"target": "helix", "mobile": "copy"})["RMSD"] < 0.01
    assert tool_value(server, "rms", {"mobile": "copy", "target": "helix"}) < 0.01


def test_rms_on_an_empty_selection_is_refused_and_pymol_survives(server):
    empty = "peptide and resn TRP"  # the peptide has no tryptophan
    assert "matches no atoms" in tool_error(server, "rms", {"mobile": empty, "target": "peptide"})
    assert tool_value(server, "count_atoms", {"selection": "peptide"}) == 94


def test_view_tools(server):
    view = tool_value(server, "get_view")
    assert len(view) == 18
    tool_value(server, "set_view", {"view": view})
    assert tool_value(server, "get_view") == pytest.approx(view)


def test_file_tools(server, tmp_path):
    saved = tool_value(server, "save", {"filename": str(tmp_path / "out.pdb"), "selection": "peptide"})
    assert "ATOM" in Path(saved).read_text()
    assert tool_value(server, "load", {"filename": saved, "object_name": "reloaded"}) == "reloaded"
    assert tool_value(server, "count_atoms", {"selection": "reloaded"}) == 94
    session = tool_value(server, "save", {"filename": str(tmp_path / "all.pse")})
    assert Path(session).stat().st_size > 0


def test_image_tools(server, tmp_path):
    written = tool_value(server, "render", {"filename": str(tmp_path / "view"), "width": 200, "height": 150})
    assert written.endswith("view.png")
    assert Path(written).read_bytes().startswith(PNG_MAGIC)
    result = call_tool(server, "screenshot", {"width": 200, "height": 150})
    assert not result.is_error, error_text(result)
    assert base64.b64decode(result.content[0].data).startswith(PNG_MAGIC)


@pytest.mark.network
def test_fetch_from_rcsb(server, tmp_path):
    assert tool_value(server, "fetch", {"code": "1ubq", "path": str(tmp_path)}) == "1ubq"
    assert tool_value(server, "count_atoms", {"selection": "1ubq"}) > 0
