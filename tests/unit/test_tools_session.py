import threading

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from pymol_hyperpowers import app, plugin
from pymol_hyperpowers.client import ConnectionDroppedError, PluginError
from support.mcp_client import instructions, list_tools, tool_error, tool_value


@pytest.fixture
def context(state_dir):
    context = app.ToolContext()
    yield context
    context.pool.close_all()


@pytest.fixture
def server(context):
    return app.build_server(context)


def test_the_session_and_escape_tools_are_registered(server):
    assert {"list_sessions", "use_session", "status", "do", "run"} <= {tool.name for tool in list_tools(server)}


def test_the_instructions_give_the_session_and_tool_rules(server):
    text = instructions(server)
    for phrase in ("list_sessions", "use_session", "dedicated tool", " do ", " run", "warnings", "Ask the user"):
        assert phrase in text


def test_with_no_sessions_tools_say_how_to_start_one(server):
    assert "mcp_start" in tool_error(server, "status")
    assert tool_value(server, "list_sessions") == []


def test_list_sessions_reports_each_session_and_which_one_is_selected(server, plugin_session):
    [info] = tool_value(server, "list_sessions")
    assert info == {
        "name": plugin_session.name,
        "started_at": plugin_session.record["started_at"],
        "objects": ["1ubq"],
        "busy": False,
        "reachable": True,
        "unreachable_reason": None,
        "compatible": True,
        "incompatible_reason": None,
        "pymol_version": "3.1.9",
        "plugin_version": plugin.PLUGIN_VERSION,
        "version_note": None,
        "selected": False,
        "users": [],
    }
    chosen = tool_value(server, "use_session", {"name": plugin_session.name.upper()})
    assert chosen["selected"] is True
    assert tool_value(server, "list_sessions")[0]["selected"] is True


def test_use_session_with_an_unknown_name_is_an_error(server, plugin_session):
    assert 'No live PyMOL session is named "Nobody"' in tool_error(server, "use_session", {"name": "Nobody"})


def test_status_selects_the_only_session(server, plugin_session):
    assert tool_value(server, "status") == {
        "session": plugin_session.name,
        "objects": ["1ubq"],
        "selections": ["sele"],
        "frame": 1,
        "state": 1,
    }


def test_with_two_sessions_tools_ask_which_one(server, start_session):
    start_session()
    start_session()
    assert "2 PyMOL sessions are open and none is selected" in tool_error(server, "status")


def test_a_lost_session_clears_the_selection_and_is_named(server, context, start_session):
    first = start_session()
    second = start_session()
    tool_value(server, "use_session", {"name": first.name})
    first.stop()
    text = tool_error(server, "status")
    assert f'PyMOL session "{first.name}" is gone' in text
    assert f"{second.name} (started" in text
    assert context.selection.selected is None


def test_do_returns_output_and_warnings(server, plugin_session):
    value = tool_value(server, "do", {"command": "fragment ala\nwarn chain Z"})
    assert value["output"].startswith("ran fragment ala\n")
    assert value["warnings"] == ["Selector-Warning: nothing matched 'chain Z' ( chain Z )<--"]


def test_a_rejected_do_line_is_a_tool_error_with_pymols_output(server, plugin_session, fake_cmd):
    text = tool_error(server, "do", {"command": "fragment ala\nbad command\ncolor red"})
    assert "PyMOLCommandError: PyMOL rejected line 2 of 3: bad command" in text
    assert "--- PyMOL output ---" in text
    assert "ran fragment ala" in text
    assert fake_cmd.ran == ["fragment ala"]


def test_run_returns_output_and_value(server, plugin_session):
    assert tool_value(server, "run", {"code": "print('hi')\nx = 2", "return_expr": "x + 1"}) == {
        "stdout": "hi\n",
        "value": 3,
    }


def test_a_failing_run_is_a_tool_error_with_the_traceback(server, plugin_session):
    text = tool_error(server, "run", {"code": "raise ValueError('bad value')"})
    assert "ValueError: bad value" in text
    assert "--- traceback ---" in text


def test_surface_plugin_error_gives_type_and_message_then_output_then_traceback():
    error = PluginError("PyMOLCommandError", "rejected", "Traceback (most recent call last): ...", "printed\n")
    assert app.surface_plugin_error(error) == (
        "PyMOLCommandError: rejected\n\n--- PyMOL output ---\nprinted\n\n"
        "--- traceback ---\nTraceback (most recent call last): ..."
    )
    assert app.surface_plugin_error(PluginError("CmdException", "no")) == "CmdException: no"


def test_a_call_keeps_its_session_when_use_session_runs_meanwhile(context, start_session):
    first = start_session()
    second = start_session()
    context.selection.use(first.name)
    entered = threading.Event()
    release = threading.Event()
    seen = {}

    def action(session_client):
        entered.set()
        release.wait(5)
        seen["name"] = session_client.address.name

    thread = threading.Thread(target=context.run, args=(action,))
    thread.start()
    assert entered.wait(5)
    context.selection.use(second.name)
    release.set()
    thread.join(5)
    assert seen["name"] == first.name
    assert context.selection.selected.name == second.name


def test_transport_failures_become_tool_errors_with_the_clients_text(context, plugin_session):
    def action(_session_client):
        raise ConnectionDroppedError("the connection dropped during alter; it may or may not have run.")

    with pytest.raises(ToolError, match="may or may not have run"):
        context.run(action)
