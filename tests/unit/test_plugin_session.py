import collections
import json
import os
import re
import runpy
import socket
import stat
import subprocess
import sys
import time
import types
import uuid
from pathlib import Path

from pymol_hyperpowers import plugin
from support.py310 import PLUGIN_PATH, python310

COMMANDS = {"mcp_start", "mcp_stop", "mcp_status"}


def wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def hello(session):
    with socket.create_connection((plugin.LISTEN_HOST, session.port), timeout=5) as sock:
        plugin.send_frame(sock, {"op": "hello", "token": session.token})
        return plugin.recv_frame(sock)


def flush_main_thread():
    """Queued jobs run in order, so every job queued before this one has run when it returns."""
    plugin.on_main_thread(lambda: None)


def owned_by_someone_else(path):
    path.write_text(json.dumps({**json.loads(path.read_text()), "session_id": "someone-else"}))


class FakeWindow:
    """Plays PyMOL's Qt main window, with PyMOL's own title callback for the session_file setting."""

    def __init__(self):
        self.title = "PyMOL"
        self.setting_callbacks = collections.defaultdict(list)
        self.setting_callbacks[440].append(lambda v: self.setWindowTitle("PyMOL (" + Path(v).name + ")"))

    def windowTitle(self):  # noqa: N802 - Qt's method name
        return self.title

    def setWindowTitle(self, title):  # noqa: N802 - Qt's method name
        self.title = title


def test_start_claims_a_private_record_and_prints_the_name_but_never_the_token(start_session, state_dir, capsys):
    session = start_session()
    out = capsys.readouterr().out
    assert f'pymol-hyperpowers: this session is "{session.name}" (127.0.0.1:{session.port})' in out
    assert session.token not in out
    path = state_dir / "sessions" / f"{session.name}.json"
    assert path == session.record_file
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    record = json.loads(path.read_text())
    assert record == {
        "name": session.name,
        "session_id": session.session_id,
        "token": session.token,
        "host": "127.0.0.1",
        "port": session.port,
        "pid": os.getpid(),
        "started_at": record["started_at"],
        "protocol": plugin.PROTOCOL_VERSION,
        "plugin_version": plugin.PLUGIN_VERSION,
        "pymol_version": "3.1.9",
        "holds_lock": True,
    }
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", record["started_at"])
    assert session.name in plugin.SCIENTIST_NAMES
    uuid.UUID(session.session_id)


def test_the_recorded_port_answers_hello_with_the_recorded_token(plugin_session):
    value = hello(plugin_session)["value"]
    assert value["session_id"] == plugin_session.session_id
    assert value["name"] == plugin_session.name


def test_sessions_in_one_directory_get_distinct_names(start_session):
    assert len({start_session().name for _ in range(5)}) == 5


def test_stop_revokes_a_connected_client_and_nothing_more_runs(plugin_session, fake_cmd, capsys):
    with socket.create_connection((plugin.LISTEN_HOST, plugin_session.port), timeout=5) as sock:
        plugin.send_frame(sock, {"op": "hello", "token": plugin_session.token})
        plugin.recv_frame(sock)
        plugin_session.stop()
        call = {
            "op": "call",
            "token": plugin_session.token,
            "request_id": "r1",
            "fn": "get_extent",
            "args": [],
            "kwargs": {},
        }
        try:
            plugin.send_frame(sock, call)
            response = plugin.recv_frame(sock)
        except OSError:
            response = None
    assert response is None or response["error"]["type"] == "SessionStopped"
    assert fake_cmd.called("get_extent") == []
    assert f'pymol-hyperpowers: session "{plugin_session.name}" stopped' in capsys.readouterr().out
    assert plugin_session.listener.stopped


def test_stop_removes_its_own_record(plugin_session):
    path = plugin_session.record_file
    plugin_session.stop()
    assert not path.exists()


def record_exited(session):
    return plugin.session_exited(plugin.read_entry(session.record_file))


def test_a_listening_session_holds_its_records_lock(plugin_session):
    assert not record_exited(plugin_session)


def test_stop_releases_the_records_lock(plugin_session, tmp_path):
    # A second link to the record's file outlives the removal, so its lock can still be probed.
    witness = tmp_path / "witness.json"
    os.link(plugin_session.record_file, witness)
    plugin_session.stop()
    assert plugin.lock_free(witness)


def test_stop_and_the_exit_handler_leave_a_record_another_session_owns(plugin_session):
    path = plugin_session.record_file
    owned_by_someone_else(path)
    assert plugin_session.remove_record() is False
    plugin_session.stop()
    assert json.loads(path.read_text())["session_id"] == "someone-else"


def test_the_exit_handler_is_registered_only_while_listening(start_session, monkeypatch):
    registered = []
    monkeypatch.setattr(plugin.atexit, "register", registered.append)
    monkeypatch.setattr(plugin.atexit, "unregister", registered.remove)
    session = start_session()
    assert registered == [session.remove_record]
    session.stop()
    assert registered == []


def test_repair_leaves_a_record_that_is_still_its_own(plugin_session):
    assert plugin_session.repair_once() == "ok"


def test_repair_reclaims_a_deleted_record_while_listening(plugin_session):
    plugin_session.record_file.unlink()
    assert plugin_session.repair_once() == "reclaimed"
    assert json.loads(plugin_session.record_file.read_text())["session_id"] == plugin_session.session_id
    assert not record_exited(plugin_session)


def test_repair_releases_the_lock_on_the_record_it_replaced(plugin_session, tmp_path):
    witness = tmp_path / "witness.json"
    os.link(plugin_session.record_file, witness)
    plugin_session.record_file.unlink()
    assert plugin_session.repair_once() == "reclaimed"
    assert plugin.lock_free(witness)


def test_repair_claims_a_new_name_when_another_session_owns_the_old_one(plugin_session, capsys):
    old_path = plugin_session.record_file
    old_name = plugin_session.name
    owned_by_someone_else(old_path)
    capsys.readouterr()
    assert plugin_session.repair_once() == "renamed"
    assert plugin_session.name != old_name
    assert json.loads(old_path.read_text())["session_id"] == "someone-else"
    assert json.loads(plugin_session.record_file.read_text())["session_id"] == plugin_session.session_id
    assert not record_exited(plugin_session)
    assert f'this session is "{plugin_session.name}"' in capsys.readouterr().out
    assert hello(plugin_session)["value"]["name"] == plugin_session.name


def test_repair_does_nothing_after_stop(plugin_session):
    path = plugin_session.record_file
    plugin_session.stop()
    assert plugin_session.repair_once() == "stopped"
    assert not path.exists()


def test_the_repair_thread_runs_on_its_own(start_session, monkeypatch):
    monkeypatch.setattr(plugin, "REPAIR_INTERVAL_S", 0.05)
    session = start_session()
    session.record_file.unlink()
    assert wait_until(session.record_file.exists)


def test_an_unwritable_registry_means_no_listener(fake_cmd, tmp_path, capsys):
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("")
    session = plugin.PluginSession(directory=blocker / "sessions")
    assert session.start() is False
    assert "not listening" in capsys.readouterr().out
    assert not session.listening


def test_the_window_title_carries_the_name_and_survives_pymols_own_retitling(start_session, monkeypatch):
    window = FakeWindow()
    monkeypatch.setitem(sys.modules, "pmg_qt.pymol_qt_gui", types.SimpleNamespace(window=window))
    session = start_session()
    flush_main_thread()
    assert window.title == f"{session.name} - PyMOL"
    for callback in window.setting_callbacks[440]:
        callback("/data/1ubq.pse")
    assert window.title == f"{session.name} - PyMOL (1ubq.pse)"
    session.stop()
    flush_main_thread()
    assert window.title == "PyMOL (1ubq.pse)"


def test_the_commands_start_report_and_stop_a_session(fake_cmd, state_dir, capsys):
    plugin.register_commands()
    assert set(fake_cmd.extended) == COMMANDS
    fake_cmd.extended["mcp_status"]()
    assert "not listening" in capsys.readouterr().out
    fake_cmd.extended["mcp_start"]()
    session = fake_cmd._pymol_hp_session
    assert session.listening
    fake_cmd.extended["mcp_start"]()
    assert "already listening" in capsys.readouterr().out
    fake_cmd.extended["mcp_status"]()
    status = capsys.readouterr().out
    assert session.name in status
    assert str(session.port) in status
    assert str(session.record_file) in status
    assert "0 connected client(s)" in status
    fake_cmd.extended["mcp_stop"]()
    assert not session.listening
    fake_cmd.extended["mcp_start"]()
    restarted = fake_cmd._pymol_hp_session
    assert restarted.listening
    assert restarted.session_id != session.session_id
    assert restarted.token != session.token


def test_running_the_file_as_a_script_registers_the_commands_and_listens_once(fake_cmd, state_dir):
    runpy.run_path(str(PLUGIN_PATH), run_name="__main__")
    session = fake_cmd._pymol_hp_session
    assert session.listening
    assert set(fake_cmd.extended) == COMMANDS
    runpy.run_path(str(PLUGIN_PATH), run_name="__main__")
    assert fake_cmd._pymol_hp_session is session
    assert len(list((state_dir / "sessions").glob("*.json"))) == 1


def test_autostart_off_registers_the_commands_without_listening(fake_cmd, state_dir, monkeypatch, capsys):
    monkeypatch.setenv("PYMOL_HP_AUTOSTART", "0")
    runpy.run_path(str(PLUGIN_PATH), run_name="__main__")
    assert set(fake_cmd.extended) == COMMANDS
    assert getattr(fake_cmd, plugin.SESSION_ATTR, None) is None
    assert "PYMOL_HP_AUTOSTART=0" in capsys.readouterr().out


def test_importing_the_file_starts_nothing(fake_cmd, state_dir):
    runpy.run_path(str(PLUGIN_PATH))
    assert getattr(fake_cmd, plugin.SESSION_ATTR, None) is None
    assert fake_cmd.extended == {}
    assert not (state_dir / "sessions").exists()


def test_outside_pymol_the_script_says_so_and_writes_nothing(tmp_path):
    env = {**os.environ, plugin.STATE_DIR_ENV: str(tmp_path / "state")}
    result = subprocess.run(
        [python310(), "-I", str(PLUGIN_PATH)], env=env, capture_output=True, text=True, timeout=60, check=False
    )
    assert result.returncode == 0, result.stderr
    assert "not running inside PyMOL" in result.stdout
    assert not (tmp_path / "state").exists()
