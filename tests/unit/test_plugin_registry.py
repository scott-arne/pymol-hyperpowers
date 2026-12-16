import json
import os
import random
import re
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

from pymol_hyperpowers import plugin
from support.py310 import PLUGIN_PATH, python310


def make_record(session_id="sid-1", **extra):
    record = {
        "session_id": session_id,
        "token": "secret",
        "host": "127.0.0.1",
        "port": 50000,
        "pid": os.getpid(),
        "started_at": "2026-11-20T10:42:07.512Z",
        "protocol": 1,
        "plugin_version": "0.1.0",
        "pymol_version": "3.1.9",
    }
    record.update(extra)
    return record


def test_state_dir_prefers_the_override_then_xdg_then_home(monkeypatch, tmp_path):
    monkeypatch.setenv("PYMOL_HP_STATE_DIR", str(tmp_path / "override"))
    assert plugin.state_dir() == tmp_path / "override"
    monkeypatch.delenv("PYMOL_HP_STATE_DIR")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    assert plugin.sessions_dir() == tmp_path / "xdg" / "pymol-hyperpowers" / "sessions"
    monkeypatch.delenv("XDG_STATE_HOME")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert plugin.state_dir() == tmp_path / "home" / ".local" / "state" / "pymol-hyperpowers"


def write_record(directory, name, **fields):
    """A record written without a claim, so no descriptor holds its lock."""
    plugin.ensure_sessions_dir(directory)
    path = directory / f"{name}.json"
    path.write_text(json.dumps({**make_record(f"{name}-sid"), "name": name, **fields}))
    return path


def exited_pid():
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    return process.pid


def test_claim_writes_a_complete_private_record_and_leaves_no_temp_file(tmp_path):
    directory = tmp_path / "sessions"
    assert plugin.claim_name(directory, make_record(), names=("Franklin",)).name == "Franklin"
    path = directory / "Franklin.json"
    assert json.loads(path.read_text()) == {**make_record(), "name": "Franklin", "holds_lock": True}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    assert sorted(p.name for p in directory.iterdir()) == [".lock", "Franklin.json"]


def test_a_claimed_record_is_locked_until_its_descriptor_closes(tmp_path):
    directory = tmp_path / "sessions"
    claim = plugin.claim_name(directory, make_record(), names=("Franklin",))
    assert not plugin.session_exited(plugin.read_entry(directory / "Franklin.json"))
    os.close(claim.fd)
    assert plugin.session_exited(plugin.read_entry(directory / "Franklin.json"))


def test_taken_names_fall_through_to_suffixes(tmp_path):
    directory = tmp_path / "sessions"
    names = ("Franklin", "Pauling")
    first = plugin.claim_name(directory, make_record("a"), names=names).name
    second = plugin.claim_name(directory, make_record("b"), names=names).name
    third = plugin.claim_name(directory, make_record("c"), names=names, rng=random.Random(0)).name
    assert {first, second} == {"Franklin", "Pauling"}
    assert third in {"Franklin-2", "Pauling-2"}


def test_claim_removes_records_without_the_lock_field_whose_process_has_exited(tmp_path):
    # Records from plugins that hold no lock fall back to the PID check.
    directory = tmp_path / "sessions"
    write_record(directory, "Franklin", pid=exited_pid())
    write_record(directory, "Pauling", pid=exited_pid())
    write_record(directory, "Hodgkin")
    assert plugin.claim_name(directory, make_record("new"), names=("Franklin",)).name == "Franklin"
    assert json.loads((directory / "Franklin.json").read_text())["session_id"] == "new"
    assert sorted(p.name for p in directory.glob("*.json")) == ["Franklin.json", "Hodgkin.json"]


def test_claim_removes_a_record_whose_lock_is_free_even_while_its_pid_runs(tmp_path):
    # A free lock means the owner died, whatever process now has its PID.
    directory = tmp_path / "sessions"
    write_record(directory, "Franklin", holds_lock=True)
    assert plugin.claim_name(directory, make_record("new"), names=("Franklin",)).name == "Franklin"
    assert json.loads((directory / "Franklin.json").read_text())["session_id"] == "new"


def test_claim_keeps_a_record_whose_lock_is_held_even_if_its_pid_is_gone(tmp_path):
    directory = tmp_path / "sessions"
    path = write_record(directory, "Franklin", holds_lock=True, pid=exited_pid())
    fd = os.open(path, os.O_RDONLY)
    try:
        plugin.fcntl.flock(fd, plugin.fcntl.LOCK_EX)
        assert plugin.claim_name(directory, make_record("new"), names=("Franklin",)).name == "Franklin-2"
    finally:
        os.close(fd)
    assert json.loads(path.read_text())["session_id"] == "Franklin-sid"


def test_claim_removes_old_claim_files_and_keeps_young_ones(tmp_path):
    # A PyMOL killed mid-claim leaves its temp file behind.
    directory = tmp_path / "sessions"
    plugin.ensure_sessions_dir(directory)
    old = directory / ".claim-old.tmp"
    young = directory / ".claim-young.tmp"
    old.write_text("{}")
    young.write_text("{}")
    long_ago = time.time() - 120
    os.utime(old, (long_ago, long_ago))
    plugin.claim_name(directory, make_record(), names=("Franklin",))
    assert not old.exists()
    assert young.exists()


def test_claim_refuses_an_empty_name_list(tmp_path):
    with pytest.raises(ValueError, match="names"):
        plugin.claim_name(tmp_path / "sessions", make_record(), names=())


def test_concurrent_claims_from_threads_get_distinct_names(tmp_path):
    directory = tmp_path / "sessions"
    names = []
    lock = threading.Lock()

    def claim(i):
        name = plugin.claim_name(directory, make_record(f"sid-{i}")).name
        with lock:
            names.append(name)

    threads = [threading.Thread(target=claim, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(set(names)) == 8
    for name in names:
        assert json.loads((directory / f"{name}.json").read_text())["name"] == name


CLAIM_IN_CHILD = (
    "import sys\n"
    "from pathlib import Path\n"
    "from pymol_hyperpowers import plugin\n"
    "record = {'session_id': sys.argv[2], 'token': 't', 'host': '127.0.0.1', 'port': 1, 'pid': 1,\n"
    "          'started_at': '2026-11-20T10:42:07.512Z', 'protocol': 1}\n"
    "print(plugin.claim_name(Path(sys.argv[1]), record, names=('Franklin', 'Pauling', 'Perutz')).name, flush=True)\n"
    "sys.stdin.read()  # hold the record's lock until the parent has every name\n"
)


def test_concurrent_claims_from_processes_get_distinct_names(tmp_path):
    directory = tmp_path / "sessions"
    children = [
        subprocess.Popen(
            [sys.executable, "-c", CLAIM_IN_CHILD, str(directory), f"sid-{i}"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        for i in range(6)
    ]
    names = [child.stdout.readline().strip() for child in children]
    for child in children:
        child.communicate(timeout=60)
    assert len(set(names)) == 6
    assert sum(name.endswith("-2") for name in names) == 3


def test_scientist_names_are_unique_single_ascii_words():
    names = plugin.SCIENTIST_NAMES
    assert len(names) >= 80
    assert len({name.lower() for name in names}) == len(names)
    assert all(re.fullmatch(r"[A-Z][A-Za-z]+", name) for name in names)


def test_removal_by_session_id_spares_another_sessions_file(tmp_path):
    directory = tmp_path / "sessions"
    plugin.claim_name(directory, make_record("mine"), names=("Franklin",))
    assert not plugin.remove_own_record(directory, "Franklin", "someone-else")
    assert (directory / "Franklin.json").exists()
    assert plugin.remove_own_record(directory, "Franklin", "mine")
    assert not (directory / "Franklin.json").exists()
    assert not plugin.remove_own_record(directory, "Franklin", "mine")


def test_remove_own_record_tolerates_a_missing_directory(tmp_path):
    assert not plugin.remove_own_record(tmp_path / "gone", "Franklin", "mine")


def test_unparsable_file_is_removed_only_while_its_snapshot_matches(tmp_path):
    directory = tmp_path / "sessions"
    plugin.ensure_sessions_dir(directory)
    path = directory / "Broken.json"
    path.write_text("{not json")
    entry = plugin.read_entry(path)
    assert entry is not None
    assert entry.record is None
    # Replaced between the read and the prune: a different file now, so it survives.
    path.unlink()
    path.write_text("{still not json, and longer}")
    with plugin.registry_lock(directory):
        assert not plugin.remove_if_owned_locked(path, snapshot=entry.snapshot)
    assert path.exists()
    fresh = plugin.read_entry(path)
    with plugin.registry_lock(directory):
        assert plugin.remove_if_owned_locked(path, snapshot=fresh.snapshot)
    assert not path.exists()


def test_parsable_record_replaced_by_another_session_survives_a_prune(tmp_path):
    directory = tmp_path / "sessions"
    plugin.claim_name(directory, make_record("old"), names=("Franklin",))
    plugin.remove_own_record(directory, "Franklin", "old")
    plugin.claim_name(directory, make_record("new"), names=("Franklin",))
    with plugin.registry_lock(directory):
        assert not plugin.remove_if_owned_locked(directory / "Franklin.json", session_id="old")
    assert json.loads((directory / "Franklin.json").read_text())["session_id"] == "new"


def test_remove_if_owned_needs_exactly_one_identity(tmp_path):
    with pytest.raises(ValueError, match="exactly one"):
        plugin.remove_if_owned_locked(tmp_path / "x.json")


def test_records_with_missing_or_mistyped_fields_are_unparsable():
    good = {**make_record(), "name": "Franklin"}
    assert plugin.parse_record(json.dumps(good).encode()) == good
    assert plugin.parse_record(json.dumps({**good, "port": "1"}).encode()) is None
    assert plugin.parse_record(json.dumps({**good, "pid": True}).encode()) is None
    missing = dict(good)
    del missing["token"]
    assert plugin.parse_record(json.dumps(missing).encode()) is None
    assert plugin.parse_record(b"\xff") is None
    assert plugin.parse_record(b"[1]") is None


def test_check_own_record_reports_ok_missing_and_taken(tmp_path):
    directory = tmp_path / "sessions"
    plugin.claim_name(directory, make_record("mine"), names=("Franklin",))
    assert plugin.check_own_record(directory, "Franklin", "mine") == "ok"
    assert plugin.check_own_record(directory, "Franklin", "other") == "taken"
    assert plugin.check_own_record(directory, "Pauling", "mine") == "missing"


def test_only_old_claim_files_are_removed(tmp_path):
    directory = tmp_path / "sessions"
    plugin.ensure_sessions_dir(directory)
    old = directory / ".claim-old.tmp"
    new = directory / ".claim-new.tmp"
    old.write_text("{}")
    new.write_text("{}")
    now = time.time()
    os.utime(old, (now - 120, now - 120))
    assert plugin.is_claim_file(old)
    assert not plugin.is_claim_file(directory / "Franklin.json")
    with plugin.registry_lock(directory):
        assert plugin.remove_old_claim_locked(old, now)
        assert not plugin.remove_old_claim_locked(new, now)
    assert not old.exists()
    assert new.exists()


REGISTRY_UNDER_310 = (
    "import importlib.util, sys\n"
    "from pathlib import Path\n"
    "spec = importlib.util.spec_from_file_location('pymol_hyperpowers.plugin', sys.argv[1])\n"
    "module = importlib.util.module_from_spec(spec)\n"
    "sys.modules[spec.name] = module\n"
    "spec.loader.exec_module(module)\n"
    "directory = Path(sys.argv[2])\n"
    "record = {'session_id': 'sid', 'token': 't', 'host': '127.0.0.1', 'port': 1, 'pid': 1,\n"
    "          'started_at': '2026-11-20T10:42:07.512Z', 'protocol': 1}\n"
    "name = module.claim_name(directory, record).name\n"
    "assert module.check_own_record(directory, name, 'sid') == 'ok'\n"
    "assert module.remove_own_record(directory, name, 'sid')\n"
    "print('ok')\n"
)


def test_a_directory_named_like_a_record_is_an_unparsable_entry_that_is_not_removed(tmp_path):
    directory = tmp_path / "sessions"
    plugin.ensure_sessions_dir(directory)
    path = directory / "Broken.json"
    path.mkdir()
    entry = plugin.read_entry(path)
    assert entry is not None
    assert entry.record is None
    assert entry.snapshot is not None
    with plugin.registry_lock(directory):
        assert not plugin.remove_if_owned_locked(path, snapshot=entry.snapshot)
    assert path.exists()


def test_a_read_error_makes_an_unparsable_entry(tmp_path, monkeypatch):
    directory = tmp_path / "sessions"
    plugin.ensure_sessions_dir(directory)
    path = directory / "Broken.json"
    path.write_text('{"valid": "json"}')

    # Monkeypatch os.read to raise OSError
    def raising_read(*args, **kwargs):
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(plugin.os, "read", raising_read)

    entry = plugin.read_entry(path)
    assert entry is not None
    assert entry.record is None
    assert entry.snapshot is not None


def test_a_fifo_named_like_a_record_is_an_unparsable_entry_and_does_not_block():
    with tempfile.TemporaryDirectory() as tmpdir:
        directory = Path(tmpdir)
        plugin.ensure_sessions_dir(directory)
        path = directory / "Blocked.json"
        os.mkfifo(path)

        result = {}

        def read_fifo():
            result["entry"] = plugin.read_entry(path)

        thread = threading.Thread(target=read_fifo, daemon=True)
        thread.start()
        thread.join(timeout=5)

        # Thread should not still be alive after 5 seconds
        assert not thread.is_alive(), "read_entry blocked on FIFO"
        # Should have returned an unparsable entry with a snapshot
        assert result["entry"] is not None
        assert result["entry"].record is None
        assert result["entry"].snapshot is not None


def test_registry_runs_under_python_310(tmp_path):
    result = subprocess.run(
        [python310(), "-I", "-c", REGISTRY_UNDER_310, str(PLUGIN_PATH), str(tmp_path / "sessions")],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


# A child forked without exec gets copies of the parent's descriptors, and with them a share of
# the record's lock. It runs under Python 3.10, as in PyMOL, in a process with no other threads.
FORK_UNDER_310 = (
    "import importlib.util, os, sys\n"
    "from pathlib import Path\n"
    "spec = importlib.util.spec_from_file_location('pymol_hyperpowers.plugin', sys.argv[1])\n"
    "module = importlib.util.module_from_spec(spec)\n"
    "sys.modules[spec.name] = module\n"
    "spec.loader.exec_module(module)\n"
    "directory = Path(sys.argv[2])\n"
    "record = {'session_id': 'sid', 'token': 't', 'host': '127.0.0.1', 'port': 1, 'pid': os.getpid(),\n"
    "          'started_at': '2026-11-20T10:42:07.512Z', 'protocol': 1}\n"
    "claim = module.claim_name(directory, record)\n"
    "path = module.record_path(directory, claim.name)\n"
    "release, hold = os.pipe()\n"
    "ready_r, ready_w = os.pipe()\n"
    "child = os.fork()\n"
    "if child == 0:\n"
    "    os.close(ready_r)\n"
    "    os.write(ready_w, b'x')  # the at-fork handler has run by now\n"
    "    os.close(ready_w)\n"
    "    os.close(hold)\n"
    "    os.read(release, 1)  # lives until the parent has probed\n"
    "    os._exit(0)\n"
    "os.close(release)\n"
    "os.close(ready_w)\n"
    "os.read(ready_r, 1)  # probing before this races the child's at-fork handler\n"
    "os.close(ready_r)\n"
    "held_with_child = not module.lock_free(path)\n"
    "module.release_record_lock(claim.fd)\n"
    "freed = module.lock_free(path)\n"
    "os.close(hold)\n"
    "os.waitpid(child, 0)\n"
    "print(held_with_child, freed)\n"
)


def test_a_forked_child_does_not_keep_the_records_lock_after_the_session_releases_it(tmp_path):
    result = subprocess.run(
        [python310(), "-I", "-c", FORK_UNDER_310, str(PLUGIN_PATH), str(tmp_path / "sessions")],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["True", "True"]
