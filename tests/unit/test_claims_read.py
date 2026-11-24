import fcntl
import json
import os
import uuid
from pathlib import Path

import pytest

from pymol_hyperpowers import claims
from pymol_hyperpowers.types import SessionUser

OWN = str(uuid.uuid4())
OTHER = str(uuid.uuid4())
SID = str(uuid.uuid4())
WHEN = 1_795_000_000.0


def make_record(session_id=SID, server_id=OTHER, **changes):
    record = {
        "session_id": session_id,
        "server_id": server_id,
        "client": "claude-code",
        "directory": str(Path.home() / "Development" / "foo"),
        "pid": 4242,
        "selected_at": "2026-11-23T16:40:02.118Z",
    }
    record.update(changes)
    return record


def write_claim(directory, session_id=SID, server_id=OTHER, *, record=None, raw=None, lock=True):
    """Write a claim file; with ``lock``, hold an exclusive flock on it and return the descriptor."""
    directory.mkdir(parents=True, exist_ok=True)
    path = claims.claim_path(directory, session_id, server_id)
    data = raw if raw is not None else json.dumps(record or make_record(session_id, server_id)).encode()
    path.write_bytes(data)
    os.utime(path, (WHEN, WHEN))
    if not lock:
        return path, None
    fd = os.open(path, os.O_RDONLY)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return path, fd


@pytest.fixture
def directory(tmp_path):
    return tmp_path / "claims"


def test_a_missing_directory_has_no_users(directory):
    assert claims.read_users(OWN, directory) == {}


def test_another_servers_live_claim_is_reported_with_home_shortened(directory):
    _, fd = write_claim(directory)
    try:
        assert claims.read_users(OWN, directory) == {
            SID: [SessionUser("claude-code", "~/Development/foo", claims.iso_utc(WHEN), 4242)]
        }
    finally:
        os.close(fd)


def test_the_readers_own_claim_is_skipped_and_kept(directory):
    path, fd = write_claim(directory, server_id=OWN)
    try:
        assert claims.read_users(OWN, directory) == {}
        assert path.exists()
    finally:
        os.close(fd)


def test_the_readers_own_claim_is_removed_when_its_lock_is_free(directory):
    path, _ = write_claim(directory, server_id=OWN, lock=False)  # a release that closed but did not unlink
    assert claims.read_users(OWN, directory) == {}
    assert not path.exists()


def test_a_claim_whose_lock_is_free_is_removed(directory):
    path, _ = write_claim(directory, lock=False)
    assert claims.read_users(OWN, directory) == {}
    assert not path.exists()


@pytest.mark.parametrize(
    "raw",
    [
        b"{not json",
        json.dumps(make_record(session_id=str(uuid.uuid4()))).encode(),  # differs from the filename
        json.dumps(make_record(server_id=str(uuid.uuid4()))).encode(),
        json.dumps(make_record(pid="4242")).encode(),
        json.dumps(make_record(directory=None)).encode(),
        json.dumps(["a", "list"]).encode(),
    ],
)
def test_a_live_claim_with_an_unusable_record_is_reported_as_unreadable(directory, raw):
    _, fd = write_claim(directory, raw=raw)
    try:
        assert claims.read_users(OWN, directory) == {SID: [SessionUser(None, None, claims.iso_utc(WHEN), None)]}
    finally:
        os.close(fd)


def test_an_unusable_record_whose_lock_is_free_is_removed(directory):
    path, _ = write_claim(directory, raw=b"{not json", lock=False)
    assert claims.read_users(OWN, directory) == {}
    assert not path.exists()


def test_a_null_client_is_kept_as_none(directory):
    _, fd = write_claim(directory, record=make_record(client=None))
    try:
        [user] = claims.read_users(OWN, directory)[SID]
        assert user.client is None
        assert user.directory == "~/Development/foo"
    finally:
        os.close(fd)


def test_old_free_temp_files_are_removed_and_young_or_locked_ones_kept(directory):
    directory.mkdir()
    old = directory / f"{claims.TEMP_PREFIX}{uuid.uuid4()}{claims.TEMP_SUFFIX}"
    young = directory / f"{claims.TEMP_PREFIX}{uuid.uuid4()}{claims.TEMP_SUFFIX}"
    locked = directory / f"{claims.TEMP_PREFIX}{uuid.uuid4()}{claims.TEMP_SUFFIX}"
    for path in (old, young, locked):
        path.write_text("{}")
    os.utime(old, (WHEN, WHEN))
    os.utime(locked, (WHEN, WHEN))
    fd = os.open(locked, os.O_RDONLY)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        claims.read_users(OWN, directory, now=WHEN + claims.TEMP_MAX_AGE_S + 1)
        assert not old.exists()
        assert locked.exists()
        os.utime(young, (WHEN + 30, WHEN + 30))
        claims.read_users(OWN, directory, now=WHEN + claims.TEMP_MAX_AGE_S + 1)
        assert young.exists()
    finally:
        os.close(fd)


def test_names_that_are_not_two_uuid4s_are_never_touched(directory):
    directory.mkdir()
    keep = [
        directory / "notes.txt",
        directory / f"notes.{OTHER}.json",
        directory / f"{SID}.not-a-uuid.json",
        directory / f"{SID.upper()}.{OTHER}.json",
        directory / f"{uuid.uuid1()}.{OTHER}.json",  # a UUID, but not version 4
    ]
    for path in keep:
        path.write_text("{}")  # unlocked: a claim name would be removed
    assert claims.read_users(OWN, directory) == {}
    assert all(path.exists() for path in keep)


@pytest.mark.skipif(os.geteuid() == 0, reason="root can list any directory")
def test_a_directory_that_cannot_be_listed_reports_unknown(directory):
    directory.mkdir()
    directory.chmod(0o300)
    try:
        assert claims.read_users(OWN, directory) is None
    finally:
        directory.chmod(0o700)


def test_a_claim_recreated_between_probe_and_unlink_survives_and_is_reported(directory, monkeypatch):
    path, _ = write_claim(directory, lock=False)  # the owner's first file: its lock is free
    held = []
    real = claims.unlink_if_same

    def recreate_then_unlink(target, fd):
        if not held:  # the owner re-creates its claim at the same path after the probe opened the old file
            target.unlink()
            _, new_fd = write_claim(directory)
            held.append(new_fd)
        return real(target, fd)

    monkeypatch.setattr(claims, "unlink_if_same", recreate_then_unlink)
    try:
        assert claims.read_users(OWN, directory) == {
            SID: [SessionUser("claude-code", "~/Development/foo", claims.iso_utc(WHEN), 4242)]
        }
        assert path.exists()
    finally:
        os.close(held[0])


def test_the_probe_reports_free_held_and_holds_its_lock_until_the_block_ends(directory):
    path, fd = write_claim(directory)
    with claims.probe(path) as probed:
        assert probed.state == "held"
    os.close(fd)
    with claims.probe(path) as probed:
        assert probed.state == "free"
        # While the probe holds its shared lock, an exclusive lock elsewhere is refused.
        other = os.open(path, os.O_RDONLY)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(other)
    with pytest.raises(FileNotFoundError), claims.probe(directory / "missing.json"):
        pass


def test_user_text_covers_known_unknown_and_unreadable_users():
    assert claims.user_text(SessionUser("claude-code", "~/foo", None, 7)) == "claude-code in ~/foo"
    assert claims.user_text(SessionUser(None, "~/foo", None, 7)) == "another conversation in ~/foo"
    assert claims.user_text(SessionUser(None, None, None, None)) == "another conversation (details unreadable)"
    assert claims.user_text(SessionUser("codex", "~/foo", None, 7), pid=True) == "codex in ~/foo (pid 7)"


def test_relative_time_steps_from_just_now_to_days():
    stamp = claims.iso_utc(WHEN)
    assert claims.relative_time(stamp, WHEN + 59) == "just now"
    assert claims.relative_time(stamp, WHEN + 180) == "3 min ago"
    assert claims.relative_time(stamp, WHEN + 2 * 3600) == "2 h ago"
    assert claims.relative_time(stamp, WHEN + 86400) == "1 day ago"
    assert claims.relative_time(stamp, WHEN + 3 * 86400) == "3 days ago"
    assert claims.relative_time(None) is None
    assert claims.relative_time("garbage") is None


def test_the_in_use_message_names_each_user_and_what_to_do():
    stamp = claims.iso_utc(WHEN)
    users = [SessionUser("claude-code", "~/Development/foo", stamp, 1), SessionUser(None, None, None, None)]
    assert claims.in_use_message("Franklin", users, WHEN + 180) == (
        'PyMOL session "Franklin" is in use by claude-code in ~/Development/foo (last active 3 min ago) and '
        'another conversation (details unreadable). Call use_session("Franklin") to share it, or ask the user.'
    )
