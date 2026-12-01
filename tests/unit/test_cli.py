import os
import stat
import sys
import uuid
from pathlib import Path

import anyio
import pytest
from mcp import Client, StdioServerParameters

from pymol_hyperpowers import claims, cli, plugin
from pymol_hyperpowers.selection import NO_SESSIONS

ORIGINAL = "import os\nprint('my settings')\n"


def install(rc, capsys):
    status = cli.main(["install-plugin", "--pymolrc", str(rc)])
    return status, capsys.readouterr()


def uninstall(rc, capsys):
    status = cli.main(["uninstall-plugin", "--pymolrc", str(rc)])
    return status, capsys.readouterr()


def run_block(block, namespace=None):
    """Execute rc-file text the way PyMOL does: in a namespace that is not the plugin's."""
    namespace = {"__name__": "pymol"} if namespace is None else namespace
    exec(compile(block, ".pymolrc.py", "exec"), namespace)  # noqa: S102 - the code under test is rc-file text
    return namespace


def test_plugin_path_is_the_plugin_in_this_installation():
    assert cli.plugin_path() == Path(plugin.__file__).resolve()
    assert cli.plugin_path().is_file()


def test_the_plugin_path_command_prints_it(capsys):
    assert cli.main(["plugin-path"]) == 0
    assert capsys.readouterr().out.strip() == str(cli.plugin_path())


def test_install_writes_the_block_into_a_new_file(tmp_path, capsys):
    rc = tmp_path / "dir" / ".pymolrc.py"
    status, captured = install(rc, capsys)
    assert status == 0
    assert rc.read_text() == cli.rc_block(cli.plugin_path())
    assert "Added" in captured.out
    assert str(cli.plugin_path()) in captured.out


def test_install_then_uninstall_gives_back_the_original_file(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    rc.write_text(ORIGINAL)
    install(rc, capsys)
    text = rc.read_text()
    assert text.startswith(ORIGINAL)
    assert text.count(cli.BLOCK_START) == 1
    status, captured = uninstall(rc, capsys)
    assert status == 0
    assert rc.read_text() == ORIGINAL
    assert "Removed" in captured.out


def test_reinstalling_rewrites_the_block_where_it_is(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    rc.write_text("a = 1\n" + cli.rc_block(Path("/old/install/plugin.py")) + "b = 2\n")
    status, captured = install(rc, capsys)
    assert status == 0
    assert rc.read_text() == "a = 1\n" + cli.rc_block(cli.plugin_path()) + "b = 2\n"
    assert "Rewrote" in captured.out


def test_uninstall_keeps_the_content_on_both_sides(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    rc.write_text("a = 1\n" + cli.rc_block(cli.plugin_path()) + "b = 2\n")
    uninstall(rc, capsys)
    assert rc.read_text() == "a = 1\nb = 2\n"


def test_uninstall_without_a_block_changes_nothing(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    rc.write_text(ORIGINAL)
    status, captured = uninstall(rc, capsys)
    assert status == 0
    assert "Nothing to remove" in captured.out
    assert rc.read_text() == ORIGINAL


def test_uninstall_without_a_file_creates_none(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    status, captured = uninstall(rc, capsys)
    assert status == 0
    assert "does not exist" in captured.out
    assert not rc.exists()


def test_a_block_without_its_end_marker_is_left_alone(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    broken = f"a = 1\n{cli.BLOCK_START}\nsomething\n"
    rc.write_text(broken)
    for command in (install, uninstall):
        status, captured = command(rc, capsys)
        assert status == 1
        assert "by hand" in captured.err
        assert rc.read_text() == broken


def test_install_through_a_symlink_keeps_the_link(tmp_path, capsys):
    target = tmp_path / "dotfiles" / "pymolrc.py"
    target.parent.mkdir()
    target.write_text(ORIGINAL)
    rc = tmp_path / ".pymolrc.py"
    rc.symlink_to(target)
    install(rc, capsys)
    assert rc.is_symlink()
    assert target.read_text() == ORIGINAL + "\n" + cli.rc_block(cli.plugin_path())


def test_install_keeps_the_files_permissions(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    rc.write_text(ORIGINAL)
    rc.chmod(0o600)
    install(rc, capsys)
    assert stat.S_IMODE(rc.stat().st_mode) == 0o600


def test_a_failed_write_leaves_the_original_file_and_no_temp_file(tmp_path, monkeypatch, capsys):
    rc = tmp_path / ".pymolrc.py"
    rc.write_text(ORIGINAL)

    def fail(self, target):
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", fail)
    status, captured = install(rc, capsys)
    assert status == 1
    assert "disk full" in captured.err
    assert rc.read_text() == ORIGINAL
    assert [path.name for path in tmp_path.iterdir()] == [".pymolrc.py"]


def test_an_end_marker_before_the_start_marker_is_refused():
    with pytest.raises(cli.InstallError, match="by hand"):
        cli.block_span(f"{cli.BLOCK_END}\n{cli.BLOCK_START}\n")


def test_the_block_writes_any_path_as_a_valid_string_literal():
    odd = Path('/srv/it\'s a "dir" with \\ and spaces/plugin.py')
    block = cli.rc_block(odd)
    compile(block, ".pymolrc.py", "exec")
    assert repr(str(odd)) in block


def test_the_block_loads_the_plugin_as_its_own_module_and_starts_it(fake_cmd, state_dir):
    try:
        namespace = run_block(cli.rc_block(cli.plugin_path()))
        module = sys.modules[cli.MODULE_NAME]
        assert module.__file__ == str(cli.plugin_path())
        assert getattr(fake_cmd, plugin.SESSION_ATTR).listening
        assert len(list((state_dir / "sessions").glob("*.json"))) == 1
        assert set(namespace) <= {"__name__", "__builtins__"}
    finally:
        sys.modules.pop(cli.MODULE_NAME, None)


def test_the_block_on_an_older_python_says_why_and_loads_nothing(monkeypatch, capsys):
    monkeypatch.setattr(sys, "version_info", (3, 9, 18))
    run_block(cli.rc_block(cli.plugin_path()))
    assert "needs Python 3.10" in capsys.readouterr().out
    assert cli.MODULE_NAME not in sys.modules


def test_a_plugin_that_fails_to_load_prints_why_and_lets_the_rc_file_go_on(tmp_path, capsys):
    namespace = run_block(cli.rc_block(tmp_path / "missing.py") + "after = True\n")
    captured = capsys.readouterr()
    assert "failed to load" in captured.out
    assert "Traceback" in captured.err
    assert namespace["after"] is True
    assert cli.MODULE_NAME not in sys.modules


def test_sessions_prints_each_live_session(plugin_session, capsys):
    assert cli.main(["sessions"]) == 0
    out = capsys.readouterr().out
    assert out.startswith(plugin_session.name + " (started ")


def test_sessions_prints_who_uses_each_session_with_their_pid(plugin_session, capsys):
    other = claims.ClaimKeeper(server_id=str(uuid.uuid4()), diagnostics=claims.Diagnostics())
    other.client = "claude-code"
    other.claim(plugin_session.record["session_id"], plugin_session.name)
    try:
        assert cli.main(["sessions"]) == 0
    finally:
        other.release()
    out = capsys.readouterr().out
    assert f", in use by claude-code in {claims.home_relative(str(Path.cwd()))} (pid {os.getpid()})" in out


def test_sessions_says_when_who_uses_them_cannot_be_read(plugin_session, monkeypatch, capsys):
    monkeypatch.setattr(claims, "read_users", lambda *args, **kwargs: None)
    assert cli.main(["sessions"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith(plugin_session.name + " (started ")
    assert lines[1:] == ["Could not read which conversations use these sessions."]


def test_sessions_with_none_running_says_how_to_start_one(state_dir, capsys):
    assert cli.main(["sessions"]) == 0
    assert capsys.readouterr().out.strip() == NO_SESSIONS


class FakeServer:
    runs = 0

    def run(self):
        FakeServer.runs += 1


@pytest.fixture
def fake_server(monkeypatch, tmp_path):
    """Serve without MCP, with ``~`` in ``tmp_path`` so startup never reads the real rc file."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(FakeServer, "runs", 0)
    monkeypatch.setattr(cli, "build_server", FakeServer)
    return FakeServer


def test_no_command_and_serve_both_run_the_server(fake_server):
    assert cli.main([]) == 0
    assert cli.main(["serve"]) == 0
    assert fake_server.runs == 2


def test_repair_points_a_block_whose_plugin_file_is_gone_at_this_plugin(tmp_path):
    rc = tmp_path / ".pymolrc.py"
    gone = tmp_path / "old-env" / "lib" / "python3.12" / "plugin.py"
    rc.write_text(ORIGINAL + "\n" + cli.rc_block(gone) + "after = 1\n")
    message = cli.repair_plugin_block(rc, cli.plugin_path())
    assert rc.read_text() == ORIGINAL + "\n" + cli.rc_block(cli.plugin_path()) + "after = 1\n"
    assert message is not None
    assert str(gone) in message
    assert str(cli.plugin_path()) in message


def test_repair_leaves_a_block_whose_plugin_file_exists(tmp_path):
    # A checkout the block points at on purpose (an editable install, say) must survive a server
    # from another installation starting.
    other = tmp_path / "checkout" / "plugin.py"
    other.parent.mkdir()
    other.write_text("")
    rc = tmp_path / ".pymolrc.py"
    rc.write_text(cli.rc_block(other))
    assert cli.repair_plugin_block(rc, cli.plugin_path()) is None
    assert rc.read_text() == cli.rc_block(other)


@pytest.mark.parametrize("content", [None, ORIGINAL, f"{cli.BLOCK_START}\nhand edited\n{cli.BLOCK_END}\n"])
def test_repair_changes_nothing_without_a_block_naming_a_plugin(tmp_path, content):
    rc = tmp_path / ".pymolrc.py"
    if content is not None:
        rc.write_text(content)
    assert cli.repair_plugin_block(rc, cli.plugin_path()) is None
    assert (rc.read_text() if rc.exists() else None) == content


def test_serving_repairs_a_stale_block_in_the_default_rc_file(fake_server, tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    rc.write_text(cli.rc_block(tmp_path / "gone" / "plugin.py"))
    assert cli.main(["serve"]) == 0
    assert rc.read_text() == cli.rc_block(cli.plugin_path())
    assert "Restart PyMOL" in capsys.readouterr().err
    assert fake_server.runs == 1


def test_serving_goes_on_when_the_rc_file_cannot_be_repaired(fake_server, tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    broken = f"{cli.BLOCK_START}\n{cli.BLOCK_START}\n{cli.BLOCK_END}\n"
    rc.write_text(broken)
    assert cli.main(["serve"]) == 0
    assert rc.read_text() == broken
    assert "by hand" in capsys.readouterr().err
    assert fake_server.runs == 1


def test_the_installed_command_serves_mcp_over_stdio(plugin_session, state_dir):
    command = Path(sys.executable).with_name("pymol-hyperpowers")
    assert command.is_file(), "the console script is missing; run uv sync"
    params = StdioServerParameters(command=str(command), env={plugin.STATE_DIR_ENV: str(state_dir)})

    async def talk():
        async with Client(params) as client:
            tools = (await client.list_tools()).tools
            return {tool.name for tool in tools}, await client.call_tool("list_sessions", {})

    names, result = anyio.run(talk)
    assert len(names) == 31
    assert not result.is_error
    [listed] = result.structured_content["result"]
    assert listed["name"] == plugin_session.name


@pytest.mark.parametrize(
    "original",
    [b"import os\r\nprint('x')\r\n", b"a = 1\r\nb = 2\nc = 3\r\n", b"a = 1\nb = 2\r\n"],
    ids=["crlf", "mixed-crlf-first", "mixed-lf-first"],
)
def test_install_then_uninstall_gives_back_the_original_bytes(tmp_path, capsys, original):
    rc = tmp_path / ".pymolrc.py"
    rc.write_bytes(original)
    assert install(rc, capsys)[0] == 0
    assert rc.read_bytes().startswith(original)
    assert uninstall(rc, capsys)[0] == 0
    assert rc.read_bytes() == original


def test_a_crlf_block_is_rewritten_and_removed_with_the_rest_untouched(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    before, after = b"a = 1\r\n", b"b = 2\r\n"
    rc.write_bytes(before + cli.BLOCK_START.encode() + b"\r\nstale\r\n" + cli.BLOCK_END.encode() + b"\r\n" + after)
    assert install(rc, capsys)[0] == 0
    data = rc.read_bytes()
    assert data.startswith(before)
    assert data.endswith(after)
    assert b"stale" not in data
    assert data.count(cli.BLOCK_START.encode()) == 1
    assert uninstall(rc, capsys)[0] == 0
    assert rc.read_bytes() == before + after


def test_a_file_that_is_not_utf8_is_refused_untouched(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    original = b"# -*- coding: latin-1 -*-\nname = '\xe9'\n"
    rc.write_bytes(original)
    for command in (install, uninstall):
        status, captured = command(rc, capsys)
        assert status == 1
        assert "not valid UTF-8" in captured.err
        assert str(rc) in captured.err
        assert len(captured.err.strip().splitlines()) == 1
        assert rc.read_bytes() == original
    assert [path.name for path in tmp_path.iterdir()] == [".pymolrc.py"]


def test_marker_text_inside_other_lines_is_not_a_block(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    original = (
        f"text = '''{cli.BLOCK_START}\nkeep me\n{cli.BLOCK_END}'''\n# see {cli.BLOCK_START} and {cli.BLOCK_END}\n"
    )
    rc.write_text(original)
    assert cli.block_span(original) is None
    assert uninstall(rc, capsys)[0] == 0
    assert rc.read_text() == original
    assert install(rc, capsys)[0] == 0
    assert rc.read_text().startswith(original)
    assert "keep me" in rc.read_text()
    assert uninstall(rc, capsys)[0] == 0
    assert rc.read_text() == original


@pytest.mark.parametrize(
    "layout",
    [
        "{s}\n{e}\n{s}\n{e}\n",
        "{s}\n{s}\n{e}\n",
        "{s}\n{e}\n{e}\n",
        "{s}\nx\n{e}\n{s}\ny\n",
    ],
    ids=["two-pairs", "two-starts", "two-ends", "pair-then-stray-start"],
)
def test_duplicate_marker_lines_are_refused_untouched(tmp_path, capsys, layout):
    rc = tmp_path / ".pymolrc.py"
    broken = "a = 1\n" + layout.format(s=cli.BLOCK_START, e=cli.BLOCK_END)
    rc.write_text(broken)
    for command in (install, uninstall):
        status, captured = command(rc, capsys)
        assert status == 1
        assert "by hand" in captured.err
        assert rc.read_text() == broken


def test_an_end_marker_without_a_newline_at_end_of_file_closes_the_block():
    text = f"a = 1\n{cli.BLOCK_START}\nx\n{cli.BLOCK_END}"
    assert cli.block_span(text) == (6, len(text))
