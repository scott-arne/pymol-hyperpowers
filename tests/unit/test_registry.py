import json
import os
import socket
import subprocess
import sys
import time

from pymol_hyperpowers import client, plugin, registry
from support.raw_server import RawServer


def write_record(directory, name, **fields):
    plugin.ensure_sessions_dir(directory)
    record = {
        "name": name,
        "session_id": f"{name}-sid",
        "token": "token",
        "host": "127.0.0.1",
        "port": 9,
        "pid": os.getpid(),
        "started_at": "2026-11-20T10:00:00.000Z",
        "protocol": plugin.PROTOCOL_VERSION,
        "plugin_version": "0.1.0",
        "pymol_version": "3.1.9",
        **fields,
    }
    path = directory / f"{name}.json"
    path.write_text(json.dumps(record))
    return path


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def dead_pid():
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    return process.pid


def hello_reply(session_id, protocol=plugin.PROTOCOL_VERSION, plugin_version="9.9.9"):
    def handler(request):
        value = {
            "session_id": session_id,
            "name": "Raw",
            "protocol": protocol,
            "plugin_version": plugin_version,
            "pymol_version": "3.1.9",
            "started_at": "2026-11-20T10:00:00.000Z",
            "objects": [],
            "busy": False,
        }
        return {"ok": True, "value": value, "stdout": "", "request_id": request.get("request_id")}

    return handler


def names(sessions):
    return [session.name for session in sessions]


def test_a_missing_directory_lists_nothing(tmp_path):
    assert registry.list_sessions(tmp_path / "missing") == []


def test_a_live_session_is_listed_with_its_objects(plugin_session):
    [live] = registry.list_sessions()
    assert live.name == plugin_session.name
    assert live.session_id == plugin_session.session_id
    assert live.address.port == plugin_session.port
    assert live.objects == ["1ubq"]
    assert live.busy is False
    assert live.reachable is True
    assert live.unreachable_reason is None
    assert live.compatible is True
    assert live.incompatible_reason is None
    assert live.pymol_version == "3.1.9"
    assert live.plugin_version == plugin.PLUGIN_VERSION
    assert live.started_at == plugin_session.record["started_at"]


def test_sessions_are_listed_newest_first(start_session):
    started = []
    for _ in range(3):
        started.append(start_session())
        time.sleep(0.02)
    assert names(registry.list_sessions()) == [session.name for session in reversed(started)]


def test_a_dead_pid_is_pruned_without_a_hello(state_dir):
    with RawServer(hello_reply("Ghost-sid")) as server:
        path = write_record(state_dir / "sessions", "Ghost", pid=dead_pid(), port=server.port)
        assert registry.list_sessions() == []
    assert server.requests == []
    assert not path.exists()


def test_a_free_lock_is_pruned_without_a_hello_even_while_its_pid_runs(state_dir):
    # The PID now belongs to another process and something answers on the port; the free lock still
    # shows that the session ended.
    with RawServer(hello_reply("Ghost-sid")) as server:
        path = write_record(state_dir / "sessions", "Ghost", port=server.port, holds_lock=True)
        assert registry.list_sessions() == []
    assert server.requests == []
    assert not path.exists()


def test_a_held_lock_is_confirmed_by_hello(state_dir):
    with RawServer(hello_reply("Held-sid")) as server:
        path = write_record(state_dir / "sessions", "Held", port=server.port, holds_lock=True)
        fd = os.open(path, os.O_RDONLY)
        try:
            plugin.fcntl.flock(fd, plugin.fcntl.LOCK_EX)
            assert names(registry.list_sessions()) == ["Held"]
        finally:
            os.close(fd)
    assert len(server.requests) == 1


def test_a_refused_connection_is_pruned(state_dir):
    path = write_record(state_dir / "sessions", "Pauling", port=free_port())
    assert registry.list_sessions() == []
    assert not path.exists()


def test_a_rejected_token_is_pruned_and_the_real_record_kept(plugin_session, state_dir):
    copy = write_record(
        state_dir / "sessions", "Copy", session_id=plugin_session.session_id, port=plugin_session.port, token="wrong"
    )
    assert names(registry.list_sessions()) == [plugin_session.name]
    assert not copy.exists()
    assert plugin_session.record_file.exists()


def test_a_session_id_that_differs_from_the_reply_is_pruned(plugin_session, state_dir):
    imposter = write_record(
        state_dir / "sessions", "Imposter", session_id="other", port=plugin_session.port, token=plugin_session.token
    )
    assert names(registry.list_sessions()) == [plugin_session.name]
    assert not imposter.exists()


def test_an_unparsable_file_is_pruned(state_dir):
    directory = state_dir / "sessions"
    plugin.ensure_sessions_dir(directory)
    junk = directory / "Perutz.json"
    junk.write_text("not json")
    assert registry.list_sessions() == []
    assert not junk.exists()


def test_a_record_replaced_between_reading_and_pruning_survives(state_dir):
    directory = state_dir / "sessions"
    path = write_record(directory, "Franklin", session_id="old", port=free_port())
    entries, _ = registry.read_entries(directory)
    write_record(directory, "Franklin", session_id="new")  # another session claimed the name meanwhile
    registry.prune(directory, entries, [])
    assert json.loads(path.read_text())["session_id"] == "new"


def test_an_unparsable_file_rewritten_before_pruning_survives(state_dir):
    directory = state_dir / "sessions"
    plugin.ensure_sessions_dir(directory)
    junk = directory / "Perutz.json"
    junk.write_text("junk")
    entries, _ = registry.read_entries(directory)
    junk.write_text("different junk")
    registry.prune(directory, entries, [])
    assert junk.exists()


def test_a_hello_timeout_on_a_running_pid_is_listed_busy_and_kept(state_dir):
    with socket.create_server(("127.0.0.1", 0)) as silent:  # connections wait in the backlog, unanswered
        path = write_record(state_dir / "sessions", "Hodgkin", port=silent.getsockname()[1])
        [live] = registry.list_sessions(timeout=0.3)
    assert live.name == "Hodgkin"
    assert live.busy is True
    assert live.reachable is True
    assert live.unreachable_reason is None
    assert live.objects is None
    assert live.compatible is True
    assert path.exists()


def test_a_hello_the_os_forbids_on_a_running_pid_is_listed_unreachable_and_kept(state_dir, monkeypatch):
    def forbidden(*args, **kwargs):
        raise PermissionError(1, "Operation not permitted")  # what a sandbox forbidding loopback raises

    monkeypatch.setattr(client.socket, "create_connection", forbidden)
    path = write_record(state_dir / "sessions", "Lonsdale")
    [live] = registry.list_sessions()
    assert live.name == "Lonsdale"
    assert live.busy is False
    assert live.reachable is False
    assert live.unreachable_reason == "[Errno 1] Operation not permitted"
    assert live.objects is None
    assert live.compatible is True
    assert path.exists()


def test_an_older_protocol_is_listed_with_a_reason_and_kept(state_dir):
    with RawServer(hello_reply("Yonath-sid", protocol=plugin.PROTOCOL_VERSION - 1)) as server:
        path = write_record(state_dir / "sessions", "Yonath", port=server.port)
        [live] = registry.list_sessions()
    assert live.compatible is False
    assert f"protocol {plugin.PROTOCOL_VERSION - 1}" in live.incompatible_reason
    assert "restart PyMOL" in live.incompatible_reason
    assert path.exists()


def test_a_newer_protocol_says_to_restart_the_agent_session(state_dir):
    # PyMOL started after an update this server predates; restarting PyMOL would not help.
    with RawServer(hello_reply("Yonath-sid", protocol=plugin.PROTOCOL_VERSION + 1)) as server:
        write_record(state_dir / "sessions", "Yonath", port=server.port)
        [live] = registry.list_sessions()
    assert live.compatible is False
    assert f"protocol {plugin.PROTOCOL_VERSION + 1}" in live.incompatible_reason
    assert "restart the agent session" in live.incompatible_reason
    assert "restart PyMOL" not in live.incompatible_reason


def test_a_session_on_the_servers_plugin_version_has_no_version_note(plugin_session):
    [live] = registry.list_sessions()
    assert live.version_note is None


def test_a_session_on_an_older_plugin_is_told_to_restart_pymol(state_dir):
    with RawServer(hello_reply("Old-sid", plugin_version="0.0.9")) as server:
        write_record(state_dir / "sessions", "Old", port=server.port)
        [live] = registry.list_sessions()
    assert live.compatible is True
    assert live.version_note == (
        f"runs plugin 0.0.9, older than this server's {plugin.PLUGIN_VERSION}; restart PyMOL to load the newer plugin"
    )


def test_a_session_on_a_newer_plugin_is_told_to_restart_the_agent_session(state_dir):
    with RawServer(hello_reply("New-sid", plugin_version="99.0.0")) as server:
        write_record(state_dir / "sessions", "New", port=server.port)
        [live] = registry.list_sessions()
    assert live.compatible is True
    assert live.version_note == (
        f"runs plugin 99.0.0, newer than this server's {plugin.PLUGIN_VERSION}; "
        "restart the agent session to load the newer server"
    )


def test_an_unreachable_session_gets_its_version_note_from_its_record(state_dir, monkeypatch):
    def forbidden(*args, **kwargs):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(client.socket, "create_connection", forbidden)
    write_record(state_dir / "sessions", "Lonsdale", plugin_version="0.0.9")
    [live] = registry.list_sessions()
    assert "restart PyMOL" in live.version_note


def test_version_notes_compare_versions_as_numbers():
    assert "newer" in registry.version_note("0.10.0", "0.9.0")
    assert "older" in registry.version_note("0.9.0", "0.10.0")
    assert registry.version_note("0.2.0", "0.2.0") is None


def test_an_unreadable_plugin_version_is_told_to_restart_pymol():
    assert "restart PyMOL" in registry.version_note("unknown", "0.2.0")


def test_old_claim_files_are_removed_and_young_ones_kept(state_dir):
    directory = state_dir / "sessions"
    plugin.ensure_sessions_dir(directory)
    old = directory / ".claim-old.tmp"
    young = directory / ".claim-young.tmp"
    old.write_text("")
    young.write_text("")
    long_ago = time.time() - 120
    os.utime(old, (long_ago, long_ago))
    registry.list_sessions()
    assert not old.exists()
    assert young.exists()


def test_hellos_run_concurrently(state_dir):
    with socket.create_server(("127.0.0.1", 0)) as first, socket.create_server(("127.0.0.1", 0)) as second:
        write_record(state_dir / "sessions", "Bragg", port=first.getsockname()[1])
        write_record(state_dir / "sessions", "Laue", port=second.getsockname()[1])
        started = time.monotonic()
        listed = registry.list_sessions(timeout=0.5)
        elapsed = time.monotonic() - started
    assert sorted(names(listed)) == ["Bragg", "Laue"]
    assert elapsed < 0.9


def test_pid_running():
    assert plugin.pid_running(os.getpid())
    assert not plugin.pid_running(dead_pid())
    assert not plugin.pid_running(0)


def test_started_key_orders_unreadable_times_last():
    assert registry.started_key("2026-11-20T10:00:00.000Z") > registry.started_key("not a time")


def test_an_out_of_range_pid_is_pruned_and_does_not_hide_a_live_session(plugin_session, state_dir):
    bogus = write_record(state_dir / "sessions", "Bogus", pid=10**100, port=plugin_session.port)
    assert names(registry.list_sessions()) == [plugin_session.name]
    assert not bogus.exists()
    assert plugin_session.record_file.exists()


def test_an_out_of_range_pid_is_not_running():
    assert not plugin.pid_running(10**100)
