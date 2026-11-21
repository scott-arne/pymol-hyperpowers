import base64
import tempfile
import time
from pathlib import Path

import pytest

from pymol_hyperpowers import app
from pymol_hyperpowers.tools import images
from pymol_hyperpowers.tools.io import holds_atoms
from support.mcp_client import call_tool, error_text, list_tools, tool_error, tool_value

ALL_TOOLS = {
    "list_sessions", "use_session", "status", "do", "run",
    "iterate", "alter", "get_model", "get_fastastr", "get_coords", "get_chains", "get_names",
    "get_object_list", "count_atoms", "count_states", "get_extent", "select",
    "get_distance", "get_angle", "get_dihedral", "get_area",
    "align", "cealign", "rms", "get_view", "set_view",
    "fetch", "load", "save", "render", "screenshot",
}  # fmt: skip


@pytest.fixture
def server(state_dir, plugin_session):
    context = app.ToolContext()
    yield app.build_server(context)
    context.pool.close_all()


def last_call(fake_cmd, name):
    return fake_cmd.called(name)[-1]


def test_build_server_registers_all_31_tools(server):
    assert len(ALL_TOOLS) == 31
    assert {tool.name for tool in list_tools(server)} == ALL_TOOLS


def test_fetch_waits_for_the_download_and_returns_the_object(server, fake_cmd):
    assert tool_value(server, "fetch", {"code": "1abc"}) == "1abc"
    assert last_call(fake_cmd, "fetch") == ("fetch", ("1abc",), {"name": "", "type": "cif", "async_": 0, "path": ""})
    assert last_call(fake_cmd, "count_atoms")[1] == ("1abc",)


def test_fetch_passes_the_name_and_expands_the_path(server, fake_cmd):
    assert tool_value(server, "fetch", {"code": "1abc", "name": "ub", "path": "~/pdb"}) == "ub"
    _, _, kwargs = last_call(fake_cmd, "fetch")
    assert kwargs["name"] == "ub"
    assert kwargs["path"] == str(Path("~/pdb").expanduser().resolve())


def test_fetch_resolves_a_relative_path_against_the_server_directory(server, fake_cmd, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert tool_value(server, "fetch", {"code": "1abc", "path": "pdb"}) == "1abc"
    assert last_call(fake_cmd, "fetch")[2]["path"] == str((tmp_path / "pdb").resolve())


def test_fetch_of_several_codes_returns_their_names(server):
    assert tool_value(server, "fetch", {"code": "1abc  2def"}) == "1abc 2def"


def test_a_failed_download_is_an_error_naming_the_code(server):
    assert "zzzz" in tool_error(server, "fetch", {"code": "zzzz"})


def test_a_failed_code_before_a_good_one_is_still_an_error(server):
    # cmd.fetch returns only the last code's result; the atom count finds the first code's failure.
    text = tool_error(server, "fetch", {"code": "zzzz 1abc"})
    assert "zzzz" in text
    assert "1abc" not in text


def test_a_failed_first_code_in_a_named_batch_is_an_error(server, fake_cmd):
    # The later code fills the shared object, so only the first code's own result shows the failure.
    text = tool_error(server, "fetch", {"code": "zzzz 1abc", "name": "bundle"})
    assert "zzzz" in text
    assert "1abc" not in text
    assert "stay loaded" in text
    calls = fake_cmd.called("fetch")
    assert [call[1] for call in calls] == [("zzzz",), ("1abc",)]
    assert all(call[2]["discrete"] == 1 for call in calls)


def test_a_failed_first_code_in_an_atomless_batch_is_an_error(server):
    text = tool_error(server, "fetch", {"code": "zzzz 1abc", "type": "2fofc"})
    assert "zzzz" in text


def test_a_named_batch_of_good_codes_returns_the_name(server):
    assert tool_value(server, "fetch", {"code": "1abc 2def", "name": "bundle"}) == "bundle"


def test_a_map_fetch_returns_pymols_object_name_without_counting_atoms(server, fake_cmd):
    assert tool_value(server, "fetch", {"code": "1abc", "type": "2fofc"}) == "1abc_2fofc"
    assert fake_cmd.called("count_atoms") == []


def test_a_failed_map_fetch_is_an_error(server):
    assert "zzzz" in tool_error(server, "fetch", {"code": "zzzz", "type": "2fofc"})


def test_an_empty_code_is_refused_before_pymol_sees_it(server, fake_cmd):
    assert "empty" in tool_error(server, "fetch", {"code": "  "})
    assert fake_cmd.called("fetch") == []


@pytest.mark.parametrize(
    ("code", "fetch_type", "expected"),
    [("1ubq", "cif", True), ("1ubq", "pdb", True), ("1ubq", "2fofc", False), ("1ubq", "fofc", False),
     ("3489", "emd", False), ("EMD-3489", "cif", False), ("emd_3489", "cif", False)],
)  # fmt: skip
def test_holds_atoms(code, fetch_type, expected):
    assert holds_atoms(code, fetch_type) is expected


def test_load_resolves_the_path_and_names_the_object_after_the_file(server, fake_cmd, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert tool_value(server, "load", {"filename": "pep.pdb"}) == "pep"
    expected = str((tmp_path / "pep.pdb").resolve())
    assert last_call(fake_cmd, "load") == ("load", (expected,), {"object": "pep", "state": 0, "format": ""})


def test_load_passes_the_object_name_state_and_format(server, fake_cmd, tmp_path):
    target = tmp_path / "model.txt"
    arguments = {"filename": str(target), "object_name": "m", "state": 2, "format": "pdb"}
    assert tool_value(server, "load", arguments) == "m"
    assert last_call(fake_cmd, "load") == (
        "load",
        (str(target.resolve()),),
        {"object": "m", "state": 2, "format": "pdb"},
    )


def test_save_returns_the_absolute_path(server, fake_cmd, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    expected = str((tmp_path / "out.cif").resolve())
    assert tool_value(server, "save", {"filename": "out.cif", "selection": "chain A", "state": 0}) == expected
    assert last_call(fake_cmd, "save") == ("save", (expected,), {"selection": "chain A", "state": 0, "format": ""})


def test_render_writes_the_requested_path(server, fake_cmd, tmp_path):
    target = (tmp_path / "view.png").resolve()
    assert tool_value(server, "render", {"filename": str(target)}) == str(target)
    expected_kwargs = {"width": 1024, "height": 768, "dpi": -1.0, "ray": 1}
    assert last_call(fake_cmd, "png") == ("png", (str(target),), expected_kwargs)
    assert target.read_bytes() == fake_cmd.png_bytes


def test_render_reports_the_png_suffix_pymol_adds(server, tmp_path):
    expected = (tmp_path / "view.png").resolve()
    assert tool_value(server, "render", {"filename": str(tmp_path / "view")}) == str(expected)
    assert expected.is_file()


@pytest.mark.parametrize(
    ("name", "written"), [("a.png", "a.png"), ("a.ppm", "a.ppm"), ("a", "a.png"), ("a.jpg", "a.jpg.png")]
)
def test_png_path_matches_the_name_pymol_writes(tmp_path, name, written):
    assert images.png_path(str(tmp_path / name)) == (tmp_path / written).resolve()


def test_a_render_that_writes_nothing_is_an_error(server, fake_cmd, tmp_path, monkeypatch):
    monkeypatch.setattr(fake_cmd, "png", lambda filename, **kwargs: -1)
    assert "wrote no image" in tool_error(server, "render", {"filename": str(tmp_path / "x.png")})


def test_a_failed_render_over_an_existing_file_is_an_error(server, fake_cmd, tmp_path, monkeypatch):
    target = tmp_path / "old.png"
    target.write_bytes(b"stale")
    monkeypatch.setattr(fake_cmd, "png", lambda filename, **kwargs: -1)
    assert "failed" in tool_error(server, "render", {"filename": str(target)})


def test_screenshot_returns_the_png_inline_and_deletes_its_temp_file(server, fake_cmd):
    result = call_tool(server, "screenshot")
    assert not result.is_error, error_text(result)
    [item] = result.content
    assert item.type == "image"
    assert item.mime_type == "image/png"
    assert base64.b64decode(item.data) == fake_cmd.png_bytes
    _, (filename,), kwargs = last_call(fake_cmd, "png")
    assert kwargs == {"width": 800, "height": 600, "dpi": -1.0, "ray": 0}
    assert not Path(filename).parent.exists()


def test_screenshot_publishes_no_output_schema(server):
    [tool] = [t for t in list_tools(server) if t.name == "screenshot"]
    assert tool.output_schema is None


def test_a_screenshot_above_the_limit_is_an_error_suggesting_smaller_dimensions(server, fake_cmd, monkeypatch):
    monkeypatch.setenv("PYMOL_HP_MAX_IMAGE_BYTES", "10")
    text = tool_error(server, "screenshot")
    assert "PYMOL_HP_MAX_IMAGE_BYTES" in text
    assert "smaller width and height" in text
    _, (filename,), _ = last_call(fake_cmd, "png")
    assert not Path(filename).parent.exists()


def test_an_empty_screenshot_is_an_error(server, fake_cmd):
    fake_cmd.png_bytes = b""
    assert "wrote no image" in tool_error(server, "screenshot")


def test_a_screenshot_png_that_writes_no_file_is_an_error(server, fake_cmd, monkeypatch):
    monkeypatch.setattr(fake_cmd, "png", lambda filename, **kwargs: -1)
    assert "wrote no image" in tool_error(server, "screenshot")


@pytest.mark.parametrize("value", ["", "abc", "0", "-5"])
def test_max_image_bytes_falls_back_to_the_default(monkeypatch, value):
    monkeypatch.setenv("PYMOL_HP_MAX_IMAGE_BYTES", value)
    assert images.max_image_bytes() == 3_500_000


def test_max_image_bytes_reads_the_environment(monkeypatch):
    monkeypatch.setenv("PYMOL_HP_MAX_IMAGE_BYTES", "1000")
    assert images.max_image_bytes() == 1000


def test_slow_operations_wait_longer_than_the_default_timeout(server, fake_cmd, tmp_path, monkeypatch):
    # Screenshot directories go under tmp_path, so the check at the end sees what a late png left.
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setenv("PYMOL_HP_TIMEOUT", "0.3")
    fake_cmd.delay = 0.6
    assert tool_value(server, "load", {"filename": str(tmp_path / "a.pdb")}) == "a"
    assert tool_value(server, "render", {"filename": str(tmp_path / "a.png")}) == str((tmp_path / "a.png").resolve())
    ray_traced = call_tool(server, "screenshot", {"ray": True})
    assert not ray_traced.is_error, error_text(ray_traced)
    assert "PYMOL_HP_TIMEOUT" in tool_error(server, "screenshot", {"ray": False})
    time.sleep(fake_cmd.delay)  # the timed-out png finishes now, after its directory was removed
    assert not list(tmp_path.glob("pymol-hp-*"))
