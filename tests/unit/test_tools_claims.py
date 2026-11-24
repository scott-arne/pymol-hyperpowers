import json
import os
import types
import uuid
from pathlib import Path

import pytest
from mcp_types import ClientCapabilities, Implementation, InitializeRequestParams

from pymol_hyperpowers import app, claims
from support.mcp_client import instructions, tool_error, tool_value


@pytest.fixture
def context(state_dir):
    made = app.ToolContext()
    yield made
    made.pool.close_all()
    made.selection.keeper.release()


@pytest.fixture
def server(context):
    return app.build_server(context)


@pytest.fixture
def other():
    keeper = claims.ClaimKeeper(server_id=str(uuid.uuid4()), diagnostics=claims.Diagnostics())
    keeper.client = "claude-code"
    yield keeper
    keeper.release()


def test_list_sessions_reports_other_conversations(server, plugin_session, other):
    other.claim(plugin_session.record["session_id"], plugin_session.name)
    [info] = tool_value(server, "list_sessions")
    [user] = info["users"]
    assert user["client"] == "claude-code"
    assert user["pid"] == os.getpid()
    assert user["directory"] == claims.home_relative(str(Path.cwd()))
    assert isinstance(user["last_active_at"], str)


def test_the_first_call_refuses_a_session_another_conversation_uses(server, plugin_session, other):
    other.claim(plugin_session.record["session_id"], plugin_session.name)
    error = tool_error(server, "status")
    assert f'PyMOL session "{plugin_session.name}" is in use by claude-code in ' in error
    chosen = tool_value(server, "use_session", {"name": plugin_session.name})
    assert [user["client"] for user in chosen["users"]] == ["claude-code"]
    assert tool_value(server, "status")["session"] == plugin_session.name


def test_the_claim_carries_the_mcp_clients_name(server, context, plugin_session):
    tool_value(server, "status")  # selects automatically and claims
    path = claims.claim_path(
        claims.claims_dir(), plugin_session.record["session_id"], context.selection.keeper.server_id
    )
    assert json.loads(path.read_text())["client"] == "mcp"  # the SDK's in-process client calls itself "mcp"


def test_each_call_refreshes_the_claim(server, context, plugin_session):
    tool_value(server, "status")
    path = claims.claim_path(
        claims.claims_dir(), plugin_session.record["session_id"], context.selection.keeper.server_id
    )
    os.utime(path, (1, 1))
    tool_value(server, "status")
    assert path.stat().st_mtime > 1


def test_the_claim_is_refreshed_before_the_action_runs(server, context, plugin_session):
    tool_value(server, "status")
    path = claims.claim_path(
        claims.claims_dir(), plugin_session.record["session_id"], context.selection.keeper.server_id
    )
    os.utime(path, (1, 1))
    seen = []
    context.run(lambda client: seen.append(path.stat().st_mtime))
    assert seen[0] > 1  # a hung call shows when it began only if the refresh precedes the action


def test_client_name_reads_the_sdks_initialize_params():
    params = InitializeRequestParams(
        protocol_version="2025-06-18",
        capabilities=ClientCapabilities(),
        client_info=Implementation(name="claude-code", version="1.0"),
    )
    context = types.SimpleNamespace(session=types.SimpleNamespace(client_params=params))
    assert app.client_name(context) == "claude-code"
    assert app.client_name(types.SimpleNamespace(session=types.SimpleNamespace(client_params=None))) is None
    assert app.client_name(None) is None
    assert app.client_name(object()) is None


def test_the_instructions_say_how_to_share_a_session(server):
    assert "another conversation" in instructions(server)
