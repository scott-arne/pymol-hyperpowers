import fcntl
import json
import os
import signal
import stat
import subprocess
import sys
import textwrap
import uuid
from pathlib import Path

import pytest

from pymol_hyperpowers import claims, plugin

SID = str(uuid.uuid4())
OTHER_SID = str(uuid.uuid4())


@pytest.fixture
def directory(tmp_path):
    return tmp_path / "state" / "claims"


@pytest.fixture
def diagnostics():
    return claims.Diagnostics()


@pytest.fixture
def keeper(directory, diagnostics):
    made = claims.ClaimKeeper(directory, server_id=str(uuid.uuid4()), diagnostics=diagnostics)
    yield made
    made.release()


def reader_view(directory):
    return claims.read_users(str(uuid.uuid4()), directory)


def test_a_claim_is_a_complete_private_locked_record_with_no_temp_left(keeper, directory):
    keeper.client = "claude-code"
    assert keeper.claim(SID, "Franklin")
    path = claims.claim_path(directory, SID, keeper.server_id)
    record = json.loads(path.read_text())
    assert record["session_id"] == SID
    assert record["server_id"] == keeper.server_id
    assert record["client"] == "claude-code"
    assert record["directory"] == str(Path.cwd())
    assert record["pid"] == os.getpid()
    assert isinstance(record["selected_at"], str)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    assert [p.name for p in directory.iterdir()] == [path.name]
    with claims.probe(path) as probed:
        assert probed.state == "held"


def test_other_readers_see_the_claim_and_the_owner_does_not(keeper, directory):
    keeper.claim(SID, "Franklin")
    assert list(reader_view(directory)) == [SID]
    assert keeper.users() == {}


def test_reclaiming_the_same_session_keeps_the_same_file(keeper, directory):
    keeper.claim(SID, "Franklin")
    path = claims.claim_path(directory, SID, keeper.server_id)
    before = path.stat().st_ino
    assert keeper.claim(SID, "Franklin")
    assert path.stat().st_ino == before


def test_switching_removes_the_old_claim_before_writing_the_new_one(keeper, directory, monkeypatch):
    keeper.claim(SID, "Franklin")
    old = claims.claim_path(directory, SID, keeper.server_id)
    seen = []
    monkeypatch.setattr(claims, "before_rename", lambda: seen.append(old.exists()))
    assert keeper.claim(OTHER_SID, "Pauling")
    assert seen == [False]
    assert [p.name for p in directory.iterdir()] == [claims.claim_path(directory, OTHER_SID, keeper.server_id).name]


def test_a_failed_switch_leaves_no_claim_for_either_session(keeper, directory, monkeypatch, diagnostics):
    keeper.claim(SID, "Franklin")

    def fail():
        raise OSError("disk full")

    monkeypatch.setattr(claims, "before_rename", fail)
    assert not keeper.claim(OTHER_SID, "Pauling")
    assert list(directory.iterdir()) == []
    assert not keeper.holds_claim
    assert keeper.session_id == OTHER_SID
    assert diagnostics.printed


def test_release_for_another_session_does_nothing_and_release_removes(keeper, directory):
    keeper.claim(SID, "Franklin")
    keeper.release(OTHER_SID)
    assert keeper.holds_claim
    keeper.release(SID)
    assert list(directory.iterdir()) == []
    assert keeper.session_id is None


def test_refresh_moves_the_modification_time_forward(keeper, directory):
    keeper.claim(SID, "Franklin")
    path = claims.claim_path(directory, SID, keeper.server_id)
    os.utime(path, (1, 1))
    keeper.refresh()
    assert path.stat().st_mtime > 1


def test_refresh_recreates_a_claim_someone_deleted(keeper, directory):
    keeper.claim(SID, "Franklin")
    path = claims.claim_path(directory, SID, keeper.server_id)
    path.unlink()
    keeper.refresh()
    assert path.exists()
    with claims.probe(path) as probed:
        assert probed.state == "held"


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write any directory")
def test_an_unwritable_directory_leaves_no_claim_and_warns_once(keeper, directory, capsys):
    directory.mkdir(parents=True)
    directory.chmod(0o500)
    try:
        assert not keeper.claim(SID, "Franklin")
        assert not keeper.claim(OTHER_SID, "Pauling")
        keeper.refresh()
    finally:
        directory.chmod(0o700)
    assert list(directory.iterdir()) == []
    err = capsys.readouterr().err
    assert err.count("pymol-hyperpowers: could not record this conversation's use of PyMOL session") == 1
    assert '"Franklin"' in err
    assert err.rstrip().endswith("other conversations may not see it")


class BrokenStream:
    def write(self, text):
        raise BrokenPipeError("stderr pipe closed")

    def flush(self):
        raise BrokenPipeError("stderr pipe closed")


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write any directory")
@pytest.mark.parametrize("stderr", [BrokenStream(), None], ids=["broken-pipe", "none"])
def test_a_broken_stderr_does_not_turn_a_claim_failure_into_an_error(
    keeper, directory, diagnostics, monkeypatch, stderr
):
    directory.mkdir(parents=True)
    directory.chmod(0o500)
    monkeypatch.setattr(sys, "stderr", stderr)
    try:
        assert not keeper.claim(SID, "Franklin")
        assert not keeper.claim(OTHER_SID, "Pauling")
        keeper.refresh()
    finally:
        directory.chmod(0o700)
    assert diagnostics.printed


def test_a_failed_claim_is_retried_at_the_next_refresh(keeper, directory, monkeypatch):
    calls = []

    def fail_once():
        calls.append(1)
        if len(calls) == 1:
            raise OSError("transient")

    monkeypatch.setattr(claims, "before_rename", fail_once)
    assert not keeper.claim(SID, "Franklin")
    keeper.refresh()
    assert keeper.holds_claim
    assert claims.claim_path(directory, SID, keeper.server_id).exists()


def test_a_refresh_failure_prints_the_diagnostic_once(keeper, monkeypatch, capsys):
    keeper.claim(SID, "Franklin")

    def fail(*args, **kwargs):
        raise OSError("read-only file system")

    monkeypatch.setattr(claims.os, "utime", fail)
    keeper.refresh()
    keeper.refresh()
    err = capsys.readouterr().err
    assert err.count('could not record this conversation\'s use of PyMOL session "Franklin"') == 1
    assert "read-only file system" in err


def test_exclusive_reports_a_registry_lock_it_cannot_take(keeper, monkeypatch, capsys):
    def fail(directory):
        raise PermissionError("no lock for you")

    monkeypatch.setattr(plugin, "registry_lock", fail)
    with keeper.exclusive("Franklin") as locked:
        assert locked is False
    assert '"Franklin"' in capsys.readouterr().err


def test_exclusive_holds_the_registry_lock(keeper, directory):
    lock = directory.parent / "sessions" / ".lock"
    with keeper.exclusive("Franklin") as locked:
        assert locked is True
        fd = os.open(lock, os.O_RDWR)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(fd)


def run_script(source, *args):
    return subprocess.Popen(
        [sys.executable, "-I", "-c", textwrap.dedent(source), *map(str, args)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


HOLD = """
    import sys, time
    from pathlib import Path
    from pymol_hyperpowers import claims
    keeper = claims.ClaimKeeper(Path(sys.argv[1]))
    assert keeper.claim(sys.argv[2], "Franklin")
    print("ready", flush=True)
    time.sleep(60)
"""


def test_a_killed_owner_leaves_a_claim_the_next_read_removes(directory):
    proc = run_script(HOLD, directory, SID)
    try:
        assert proc.stdout.readline().strip() == "ready"
        assert list(reader_view(directory)) == [SID]
    finally:
        proc.send_signal(signal.SIGKILL)
        proc.wait(timeout=10)
    assert reader_view(directory) == {}
    assert list(directory.iterdir()) == []


EXIT_NORMALLY = """
    import sys
    from pathlib import Path
    from pymol_hyperpowers import claims
    keeper = claims.ClaimKeeper(Path(sys.argv[1]))
    assert keeper.claim(sys.argv[2], "Franklin")
    print(keeper.holds_claim, flush=True)
"""


def test_a_normal_exit_removes_the_claim(directory):
    proc = run_script(EXIT_NORMALLY, directory, SID)
    out, err = proc.communicate(timeout=30)
    assert proc.returncode == 0, err
    assert out.strip() == "True"
    assert list(directory.iterdir()) == []  # the exit handler removed it; no reader ran


FORK_AFTER_CLAIM = """
    import os, sys, time
    from pathlib import Path
    from pymol_hyperpowers import claims
    keeper = claims.ClaimKeeper(Path(sys.argv[1]))
    assert keeper.claim(sys.argv[2], "Franklin")
    child = os.fork()
    if child == 0:
        time.sleep(60)
        os._exit(0)
    print(child, flush=True)
    os._exit(0)  # ends without the exit handler, as a killed server would
"""


def test_a_forked_child_does_not_keep_an_ended_servers_claim(directory):
    proc = run_script(FORK_AFTER_CLAIM, directory, SID)
    child = int(proc.stdout.readline())
    proc.wait(timeout=10)
    try:
        assert reader_view(directory) == {}
        assert list(directory.iterdir()) == []
    finally:
        os.kill(child, signal.SIGKILL)


FORK_DURING_CLAIM = """
    import os, sys, time
    from pathlib import Path
    from pymol_hyperpowers import claims
    directory = Path(sys.argv[1])
    keeper = claims.ClaimKeeper(directory)
    children = []

    def fork_once():
        if children:
            return
        child = os.fork()
        if child == 0:
            claims._release_all()  # what the exit handler does: must not touch the parent's claim
            time.sleep(60)
            os._exit(0)
        children.append(child)

    claims.before_rename = fork_once
    assert keeper.claim(sys.argv[2], "Franklin")
    path = claims.claim_path(directory, sys.argv[2], keeper.server_id)
    time.sleep(0.5)  # the child has run its exit handler by now
    print(children[0], path.exists(), flush=True)
    os._exit(0)
"""


def test_a_fork_during_claim_creation_neither_keeps_nor_removes_the_claim(directory):
    proc = run_script(FORK_DURING_CLAIM, directory, SID)
    child_text, exists = proc.stdout.readline().split()
    proc.wait(timeout=10)
    try:
        assert exists == "True"
        assert reader_view(directory) == {}  # the parent ended; the child holds no copy of the lock
    finally:
        os.kill(int(child_text), signal.SIGKILL)


FORK_THEN_BOTH_CLAIM = """
    import os, sys, time
    from pathlib import Path
    from pymol_hyperpowers import claims
    directory = Path(sys.argv[1])
    keeper = claims.ClaimKeeper(directory)
    parent_id = claims.SERVER_ID
    read_fd, write_fd = os.pipe()
    child = os.fork()
    if child == 0:
        fresh = claims.ClaimKeeper(directory)
        assert keeper.claim(sys.argv[2], "Franklin")  # the keeper made before the fork
        os.write(write_fd, f"{claims.SERVER_ID} {keeper.server_id} {fresh.server_id}".encode())
        time.sleep(60)
        os._exit(0)
    child_ids = os.read(read_fd, 200).decode()
    assert keeper.claim(sys.argv[2], "Franklin")
    print(child, parent_id, keeper.server_id, child_ids, flush=True)
    time.sleep(60)
"""


def test_a_forked_child_claims_under_its_own_server_id(directory):
    proc = run_script(FORK_THEN_BOTH_CLAIM, directory, SID)
    child_text, parent_id, parent_keeper_id, *child_ids = proc.stdout.readline().split()
    try:
        assert parent_keeper_id == parent_id
        assert len(set(child_ids)) == 1  # module ID, inherited keeper and a new keeper agree
        assert child_ids[0] != parent_id
        files = {path.name for path in directory.iterdir()}
        assert files == {f"{SID}.{parent_id}.json", f"{SID}.{child_ids[0]}.json"}
        assert len(claims.read_users(str(uuid.uuid4()), directory)) == 1  # one session, two users
    finally:
        os.kill(int(child_text), signal.SIGKILL)
        proc.kill()
        proc.wait(timeout=10)


FORK_HOLDING_CLAIM = """
    import os, sys
    from pathlib import Path
    from pymol_hyperpowers import claims
    directory = Path(sys.argv[1])
    keeper = claims.ClaimKeeper(directory)
    assert keeper.claim(sys.argv[2], "Franklin")
    child = os.fork()
    if child == 0:
        sys.exit(0)  # a normal exit, so the child's atexit handlers run
    os.waitpid(child, 0)
    path = claims.claim_path(directory, sys.argv[2], keeper.server_id)
    print(path.exists(), len(claims.read_users("another-server", directory)), flush=True)
"""


def test_a_child_of_a_process_holding_a_claim_exits_without_releasing_it(directory):
    proc = run_script(FORK_HOLDING_CLAIM, directory, SID)
    out, err = proc.communicate(timeout=60)
    assert proc.returncode == 0, err
    assert out.split() == ["True", "1"]


def test_the_next_claim_removes_every_dead_claim(directory, keeper):
    # All three start before any is killed: each new claim removes the dead claims it finds.
    procs = [run_script(HOLD, directory, SID) for _ in range(3)]
    for proc in procs:
        assert proc.stdout.readline().strip() == "ready"
    for proc in procs:
        proc.send_signal(signal.SIGKILL)
        proc.wait(timeout=10)
    assert len(list(directory.iterdir())) == 3
    keeper.claim(SID, "Franklin")
    assert [p.name for p in directory.iterdir()] == [claims.claim_path(directory, SID, keeper.server_id).name]


FORK_WITH_DIAGNOSTICS_STATE = """
    import io, os, signal, sys, threading, time
    from pymol_hyperpowers import claims
    mode = sys.argv[1]
    release = threading.Event()
    if mode == "held":
        held = threading.Event()

        def hold():
            with claims.DIAGNOSTICS._lock:
                held.set()
                release.wait()

        threading.Thread(target=hold, daemon=True).start()
        held.wait()
    else:
        sys.stderr = io.StringIO()
        claims.DIAGNOSTICS.warn("Parent", OSError("parent failure"))  # spends the parent's line
        sys.stderr = sys.__stderr__
    read_fd, write_fd = os.pipe()
    child = os.fork()
    if child == 0:
        signal.alarm(5)  # a deadlocked warn() ends the child by signal instead of hanging the suite
        captured = io.StringIO()
        sys.stderr = captured
        claims.DIAGNOSTICS.warn("Child", OSError("child failure"))
        os.write(write_fd, captured.getvalue().encode())
        os._exit(0)
    os.close(write_fd)
    deadline = time.monotonic() + 10
    status = None
    while status is None and time.monotonic() < deadline:
        pid, status = os.waitpid(child, os.WNOHANG)
        if pid == 0:
            status = None
            time.sleep(0.05)
    release.set()
    if status is None:
        os.kill(child, signal.SIGKILL)
        os.waitpid(child, 0)
        sys.exit("child did not finish")
    print(os.waitstatus_to_exitcode(status), os.read(read_fd, 1000).decode().strip(), flush=True)
"""


@pytest.mark.parametrize("mode", ["held", "printed"])
def test_a_forked_child_has_its_own_diagnostic_lock_and_line(mode):
    proc = run_script(FORK_WITH_DIAGNOSTICS_STATE, mode)
    out, err = proc.communicate(timeout=30)
    assert proc.returncode == 0, err
    exit_code, _, line = out.partition(" ")
    assert exit_code == "0"
    assert 'session "Child"' in line  # the child prints its own line, whatever the parent did
