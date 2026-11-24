import os
import sys
import time
import uuid
from pathlib import Path

import anyio
import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters
from mcp_types import Implementation

from pymol_hyperpowers import app, claims, cli, plugin
from support.live import STARTUP_TIMEOUT_S, HeadlessPymol, pymol_executable, wait_for_sessions
from support.mcp_client import tool_error, tool_value

pytestmark = pytest.mark.live


@pytest.fixture
def two_pymols(state_dir, tmp_path):
    executable = pymol_executable()
    pymols = []
    try:
        pymols.append(HeadlessPymol(executable, state_dir, tmp_path / "first.log"))
        [first] = wait_for_sessions(state_dir, 1)
        pymols.append(HeadlessPymol(executable, state_dir, tmp_path / "second.log"))
        yield pymols, first.address.name
    finally:
        for pymol in pymols:
            pymol.quit()


@pytest.fixture
def server():
    context = app.ToolContext()
    yield app.build_server(context)
    context.pool.close_all()


def test_pymol_started_with_the_installed_rc_block_names_its_session(state_dir, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    cli.install_plugin(home / ".pymolrc.py", cli.plugin_path())
    log = tmp_path / "pymol.log"
    pymol = HeadlessPymol(pymol_executable(), state_dir, log, home=home)
    try:
        [session] = wait_for_sessions(state_dir, 1)
    finally:
        pymol.quit()
    assert f'pymol-hyperpowers: this session is "{session.address.name}"' in log.read_text()


def test_a_pymol_that_cannot_listen_says_why_while_it_runs(tmp_path):
    blocked = tmp_path / "state"
    blocked.write_text("")  # a file where the registry directory has to go
    log = tmp_path / "pymol.log"
    pymol = HeadlessPymol(pymol_executable(), blocked, log)
    try:
        # The reason must reach the log while PyMOL keeps running, not only when it exits.
        deadline = time.monotonic() + STARTUP_TIMEOUT_S
        while "not listening" not in log.read_text() and time.monotonic() < deadline:
            assert pymol.process.poll() is None, log.read_text()
            time.sleep(0.2)
        text = log.read_text()
    finally:
        pymol.quit()
    assert f"pymol-hyperpowers: not listening; the session registry {blocked / 'sessions'} cannot be written" in text


def test_two_sessions_get_distinct_names_and_list_newest_first(two_pymols, state_dir):
    _, first = two_pymols
    sessions = wait_for_sessions(state_dir, 2)
    names = [session.address.name for session in sessions]
    assert len(set(names)) == 2
    assert names[1] == first


def test_an_ambiguous_call_asks_and_use_session_selects(two_pymols, state_dir, server):
    _, first = two_pymols
    second = next(s.address.name for s in wait_for_sessions(state_dir, 2) if s.address.name != first)
    text = tool_error(server, "count_atoms", {})
    assert "2 PyMOL sessions are open" in text
    assert first in text
    assert second in text
    assert tool_value(server, "use_session", {"name": first.lower()})["name"] == first
    tool_value(server, "do", {"command": "fragment ala"})
    assert tool_value(server, "count_atoms", {}) == 10
    tool_value(server, "use_session", {"name": second})
    assert tool_value(server, "count_atoms", {}) == 0


def test_a_killed_session_is_pruned(two_pymols, state_dir):
    pymols, first = two_pymols
    wait_for_sessions(state_dir, 2)
    pymols[0].kill()
    names = [session.address.name for session in wait_for_sessions(state_dir, 1)]
    assert first not in names
    assert not (state_dir / "sessions" / f"{first}.json").exists()


def test_a_session_that_quit_is_pruned_at_the_next_listing(two_pymols, state_dir):
    # PyMOL's quit exits without running Python's atexit handlers, so the plugin cannot remove
    # its own file; the next listing finds the record's lock free and prunes it.
    pymols, first = two_pymols
    wait_for_sessions(state_dir, 2)
    pymols[0].quit()
    assert first not in [session.address.name for session in wait_for_sessions(state_dir, 1)]
    assert not (state_dir / "sessions" / f"{first}.json").exists()


def test_a_running_session_holds_its_records_lock_and_a_killed_one_does_not(state_dir, tmp_path):
    pymol = HeadlessPymol(pymol_executable(), state_dir, tmp_path / "pymol.log")
    try:
        [session] = wait_for_sessions(state_dir, 1)
        path = state_dir / "sessions" / f"{session.address.name}.json"
        assert not plugin.session_exited(plugin.read_entry(path))
    finally:
        pymol.kill()
    assert plugin.session_exited(plugin.read_entry(path))


def test_a_starting_session_removes_the_record_of_one_that_quit(state_dir, tmp_path):
    # Without any listing in between, records of quit sessions would pile up until an agent lists.
    executable = pymol_executable()
    first = HeadlessPymol(executable, state_dir, tmp_path / "first.log")
    try:
        [session] = wait_for_sessions(state_dir, 1)
    finally:
        first.quit()
    stale = state_dir / "sessions" / f"{session.address.name}.json"
    assert stale.exists()  # PyMOL's quit skipped the atexit handler
    log = tmp_path / "second.log"
    second = HeadlessPymol(executable, state_dir, log)
    try:
        deadline = time.monotonic() + STARTUP_TIMEOUT_S
        while "this session is" not in log.read_text() and time.monotonic() < deadline:
            assert second.process.poll() is None, log.read_text()
            time.sleep(0.2)
        assert "this session is" in log.read_text()
        assert not stale.exists()
    finally:
        second.quit()


SERVER_COMMAND = Path(sys.executable).with_name("pymol-hyperpowers")


def server_process(client_name):
    """An MCP client that starts its own ``pymol-hyperpowers serve`` process."""
    return Client(
        StdioServerParameters(command=str(SERVER_COMMAND), args=["serve"], env=dict(os.environ)),
        client_info=Implementation(name=client_name, version="1.0"),
    )


def result_text(result):
    return "\n".join(item.text for item in result.content if item.type == "text")


def result_value(result):
    assert not result.is_error, result_text(result)
    content = result.structured_content
    if isinstance(content, dict) and set(content) == {"result"}:
        return content["result"]
    return content


def test_a_second_server_process_asks_before_sharing_the_only_session(state_dir, tmp_path):
    pymol = HeadlessPymol(pymol_executable(), state_dir, tmp_path / "pymol.log")
    try:
        [session] = wait_for_sessions(state_dir, 1)
        name = session.address.name

        async def scenario():
            async with server_process("first-agent") as first, server_process("second-agent") as second:
                assert result_value(await first.call_tool("status", {}))["session"] == name
                refused = await second.call_tool("status", {})
                assert refused.is_error
                assert f'PyMOL session "{name}" is in use by first-agent in ' in result_text(refused)
                assert result_text(refused).endswith(f'Call use_session("{name}") to share it, or ask the user.')
                [info] = result_value(await second.call_tool("list_sessions", {}))
                assert [user["client"] for user in info["users"]] == ["first-agent"]
                result_value(await second.call_tool("use_session", {"name": name}))
                assert result_value(await second.call_tool("status", {}))["session"] == name
                [info] = result_value(await first.call_tool("list_sessions", {}))
                assert [user["client"] for user in info["users"]] == ["second-agent"]

        anyio.run(scenario)
        # Both servers have exited; whatever they left is ended, and the next read removes it.
        assert claims.read_users(str(uuid.uuid4()), state_dir / "claims") == {}
        assert list((state_dir / "claims").glob("*.json")) == []
    finally:
        pymol.quit()
