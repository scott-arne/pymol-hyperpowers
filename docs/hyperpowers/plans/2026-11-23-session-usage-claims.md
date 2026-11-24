# Session Usage Claims Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use hyperpowers:subagent-driven-development (recommended) or hyperpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. A correction added during execution that alters one of the spec's decisions names it: `Correction (<date>), decision <N> (<title>):`.

**Spec:** docs/hyperpowers/specs/2026-11-23-session-usage-claims-design.md

**Goal:** Each MCP server records the PyMOL session it has selected in a locked claim file, so tools report which other conversations use each session and automatic selection asks before sharing.

**Architecture:** A new module `src/pymol_hyperpowers/claims.py` owns the claim files under `state_dir()/claims/`: a reader (`read_users`, which also removes ended claims) and a writer (`ClaimKeeper`, one per `Selection`). `Selection` changes its claim together with its selection under its lock; the tools, the `sessions` command and the ambiguity message render the users; an `MCPServer` subclass records the MCP client's name. `plugin.py` and the wire protocol do not change.

**Tech Stack:** Python 3.12+, `mcp` 2.3 (`MCPServer`), `fcntl.flock`, pytest, ruff, mypy (strict).

## Global Constraints

- Server package: Python >= 3.12, managed with uv. No new runtime dependencies (standard library plus the existing `mcp` pin `mcp>=2.3,<2.4`).
- `src/pymol_hyperpowers/plugin.py` is not modified. Server code may import and call its public helpers (`state_dir`, `ensure_sessions_dir`, `registry_lock`, `utc_timestamp`).
- The wire protocol and `PROTOCOL_VERSION` do not change.
- Lint and format: `uv run ruff format src tests && uv run ruff check src tests && uv run mypy` must pass (ruff `select = ["ALL"]` with the repository's ignore list; mypy strict on `src`).
- Docstrings in reStructuredText field-list style (`:param x:`, `:returns:`, `:raises E:`).
- Tests: pytest. The default run (`uv run pytest`) needs neither PyMOL nor network. Live tests are marked `live`.
- POSIX only (macOS and Linux); `fcntl` is used directly, as in the registry.
- Text the agent reads uses the exact strings in the spec: `in use by`, `(last active 3 min ago)`, `Call use_session("Franklin") to share it, or ask the user.`, `another conversation (details unreadable)`.
- **Merge-expected files:** none

## Grounding

- Naming, reST docstrings, fail-open on `OSError`: `src/pymol_hyperpowers/registry.py:175-196` (`prune`).
- Writing a locked file through a temp file, with fork tracking of the descriptor from the moment it is opened: `src/pymol_hyperpowers/plugin.py:427-480` (`try_claim_locked`, `_RECORD_LOCK_FDS`, `os.register_at_fork`).
- Lock probe with a shared non-blocking `flock`: `src/pymol_hyperpowers/plugin.py:505-518` (`lock_free`); the new probe differs by holding the lock until the caller is done.
- Registry lock and private directory creation: `src/pymol_hyperpowers/plugin.py:294-314` (`ensure_sessions_dir`, `registry_lock`).
- Timestamp format `2026-11-20T10:42:07.512Z`: `src/pymol_hyperpowers/plugin.py:2016-2019` (`utc_timestamp`).
- Selection tests with a fake lister and fake `LiveSession`s: `tests/unit/test_selection.py:17-49` (`live`, `Lister`); the same-process race test shape: `tests/unit/test_selection.py:177-191`.
- Tool tests through the SDK's in-process client: `tests/unit/test_tools_session.py:1-60`, `tests/support/mcp_client.py:1-50`.
- Subprocess-based lock and fork tests: `tests/unit/test_plugin_registry.py:397-406`.
- Lock-state assertions in unit tests: `tests/unit/test_plugin_registry.py:70-75`.
- CLI tests: `tests/unit/test_cli.py:182-190`.
- Live tests with headless PyMOL: `tests/live/test_live_sessions.py:1-35`, `tests/support/live.py:19-77`.
- Test state isolation: `tests/conftest.py:85-90` (`state_dir` fixture); there is no autouse isolation today (Task 3 adds one).

---

### Task 1: Claim reader: probe, read and remove, render users

**Risk tier:** high — removes files other processes may own, decided by a lock probe; a mistake erases live claims.

**Depends on:** none

**Files:**
- Modify: `src/pymol_hyperpowers/types.py` (add `SessionUser`)
- Create: `src/pymol_hyperpowers/claims.py`
- Test: `tests/unit/test_claims_read.py`

**Interfaces:**
- Consumes: `plugin.state_dir() -> Path`.
- Produces (used by Tasks 2-5):
  - `types.SessionUser(client: str | None, directory: str | None, last_active_at: str | None, pid: int | None)` (frozen dataclass).
  - `claims.CLAIMS_DIR_NAME = "claims"`, `claims.TEMP_PREFIX = ".claim-"`, `claims.TEMP_SUFFIX = ".tmp"`, `claims.TEMP_MAX_AGE_S = 60.0`, `claims.ID_RE` (a lowercase UUID4 string, the form both IDs in a claim name take).
  - `claims.claims_dir() -> Path`, `claims.claim_path(directory: Path, session_id: str, server_id: str) -> Path`.
  - `claims.iso_utc(timestamp: float) -> str`, `claims.home_relative(directory: str) -> str`.
  - `claims.probe(path: Path)` context manager yielding `claims.Probe(state: str, fd: int | None)` with `state` in `"free" | "held" | "error"`.
  - `claims.unlink_if_same(path: Path, fd: int) -> bool`.
  - `claims.read_users(own_server_id: str, directory: Path | None = None, now: float | None = None) -> dict[str, list[SessionUser]] | None`.
  - `claims.user_text(user: SessionUser, *, pid: bool = False) -> str`, `claims.users_text(users: Sequence[SessionUser], *, pid: bool = False) -> str`, `claims.relative_time(iso: str | None, now: float | None = None) -> str | None`, `claims.in_use_message(name: str, users: Sequence[SessionUser], now: float | None = None) -> str`.

**Mirror:** `src/pymol_hyperpowers/plugin.py:505-518` for the probe; `src/pymol_hyperpowers/registry.py:175-196` for fail-open style.

- [ ] **Step 1: Add `SessionUser` to `types.py`**

Insert after the imports in `src/pymol_hyperpowers/types.py`, before `class SessionInfo`:

```python
@dataclass(frozen=True)
class SessionUser:
    """Another agent conversation using a session, from its claim file.

    A claim whose record cannot be read has every field None except, when known, ``last_active_at``.
    """

    client: str | None  # MCP client_info.name, such as "claude-code"
    directory: str | None  # the server's working directory, with the home directory written as ~
    last_active_at: str | None  # ISO 8601 UTC, from the claim file's mtime
    pid: int | None  # the server's process ID
```

- [ ] **Step 2: Write the failing tests**

Create `tests/unit/test_claims_read.py`:

```python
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
    with pytest.raises(FileNotFoundError):
        with claims.probe(directory / "missing.json"):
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
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_claims_read.py -q`
Expected: FAIL at collection with `ImportError: cannot import name 'claims'`.

- [ ] **Step 4: Write `claims.py` (reader half)**

Create `src/pymol_hyperpowers/claims.py`:

```python
"""Usage claims: which agent conversations have selected which PyMOL session.

Each MCP server records the session it has selected in ``claims/<session_id>.<server_id>.json``
beside the session registry, and holds an exclusive ``flock`` on that file for as long as the
selection stands. The owner removes its file before closing the descriptor, so a claim file whose
lock is free belongs to a server that ended without cleaning up, and any reader removes it. See
docs/hyperpowers/specs/2026-11-23-session-usage-claims-design.md.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, NamedTuple

from pymol_hyperpowers import plugin
from pymol_hyperpowers.types import SessionUser

CLAIMS_DIR_NAME = "claims"
TEMP_PREFIX = ".claim-"
TEMP_SUFFIX = ".tmp"
TEMP_MAX_AGE_S = 60.0
MAX_RECORD_BYTES = 65536

# Session IDs (from the plugin) and server IDs are both str(uuid.uuid4()); any other name in the
# directory is not a claim and is never touched.
_UUID4 = r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
ID_RE = re.compile(rf"^{_UUID4}$")
CLAIM_NAME_RE = re.compile(rf"^({_UUID4})\.({_UUID4})\.json$")
TEMP_NAME_RE = re.compile(rf"^{re.escape(TEMP_PREFIX)}{_UUID4}{re.escape(TEMP_SUFFIX)}$")

UNREADABLE = "another conversation (details unreadable)"
MINUTE_S = 60
HOUR_MIN = 60
DAY_H = 24


class ClaimName(NamedTuple):
    """The two IDs a claim's filename carries; the filename is authoritative for both."""

    session_id: str
    server_id: str


class Probe(NamedTuple):
    """What a probe found: ``free`` (the owner ended), ``held`` (a live owner), or ``error``."""

    state: str
    fd: int | None


def claims_dir() -> Path:
    """The claims directory, ``state_dir() / "claims"``, a sibling of ``sessions/``."""
    return plugin.state_dir() / CLAIMS_DIR_NAME


def claim_path(directory: Path, session_id: str, server_id: str) -> Path:
    """The claim file for ``session_id`` owned by ``server_id``."""
    return directory / f"{session_id}.{server_id}.json"


def parse_claim_name(name: str) -> ClaimName | None:
    """The IDs in a claim filename, or None for any other name."""
    match = CLAIM_NAME_RE.match(name)
    return None if match is None else ClaimName(match[1], match[2])


def iso_utc(timestamp: float) -> str:
    """``timestamp`` in the registry's ISO 8601 UTC form, such as ``2026-11-20T10:42:07.512Z``."""
    moment = dt.datetime.fromtimestamp(timestamp, dt.UTC)
    return f"{moment:%Y-%m-%dT%H:%M:%S}.{moment.microsecond // 1000:03d}Z"


def home_relative(directory: str) -> str:
    """``directory`` with the home directory written as ``~``."""
    home = str(Path.home())
    if directory == home:
        return "~"
    if directory.startswith(home + os.sep):
        return "~" + directory[len(home) :]
    return directory


@contextlib.contextmanager
def probe(path: Path) -> Iterator[Probe]:
    """Open ``path`` and try a shared non-blocking lock, held until the block ends.

    Shared, so two readers probing at once do not mistake each other for the owner. Holding it
    lets the caller remove an ended claim while no one else can lock it.

    :raises FileNotFoundError: When ``path`` no longer exists.
    """
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError as e:
        if isinstance(e, FileNotFoundError):
            raise
        fd = None
    if fd is None:
        yield Probe("error", None)
        return
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            state = "held"
        except OSError:
            state = "error"
        else:
            state = "free"
        yield Probe(state, fd)
    finally:
        os.close(fd)  # also releases the probe's lock


def unlink_if_same(path: Path, fd: int) -> bool:
    """Unlink ``path`` if it still names the file open on ``fd``.

    :returns: False when ``path`` now names another file, as when its owner re-created its claim.
    :raises FileNotFoundError: When ``path`` no longer exists.
    """
    current = path.stat()
    opened = os.fstat(fd)
    if (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino):
        return False
    path.unlink()
    return True


def read_record(fd: int) -> dict[str, Any] | None:
    """The JSON object in the file open on ``fd``, or None when it is unreadable or not an object."""
    chunks: list[bytes] = []
    total = 0
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        while chunk := os.read(fd, 8192):
            total += len(chunk)
            if total > MAX_RECORD_BYTES:
                return None
            chunks.append(chunk)
        value = json.loads(b"".join(chunks).decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def record_valid(name: ClaimName, record: dict[str, Any]) -> bool:
    """Whether ``record`` carries the filename's IDs and the field types a claim record has."""
    client = record.get("client")
    pid = record.get("pid")
    return (
        record.get("session_id") == name.session_id
        and record.get("server_id") == name.server_id
        and (client is None or isinstance(client, str))
        and isinstance(record.get("directory"), str)
        and isinstance(pid, int)
        and not isinstance(pid, bool)
        and isinstance(record.get("selected_at"), str)
    )


def user_from(name: ClaimName, record: dict[str, Any] | None, mtime: float | None) -> SessionUser:
    """The user a live claim reports; an unusable record gives the unreadable user."""
    last = None if mtime is None else iso_utc(mtime)
    if record is None or not record_valid(name, record):
        return SessionUser(client=None, directory=None, last_active_at=last, pid=None)
    return SessionUser(
        client=record["client"],
        directory=home_relative(record["directory"]),
        last_active_at=last,
        pid=record["pid"],
    )


def _read_claim(path: Path, name: ClaimName, *, own: bool) -> SessionUser | None:
    """A live claim's user; None for an ended claim, which is removed, or a live claim of this server.

    Every claim is probed first, this server's own included, so an own claim whose release
    failed to unlink it (its lock is free) is removed like any other ended claim.
    """
    for _attempt in range(2):
        try:
            with probe(path) as probed:
                if probed.state == "free" and probed.fd is not None:
                    if unlink_if_same(path, probed.fd):
                        return None
                    continue  # its owner re-created it after the probe opened the old file
                if own:
                    return None
                if probed.fd is None:
                    return user_from(name, None, None)
                record = read_record(probed.fd) if probed.state == "held" else None
                return user_from(name, record, os.fstat(probed.fd).st_mtime)
        except FileNotFoundError:
            return None
        except OSError:
            return None if own else user_from(name, None, None)
    # Re-created again during the second probe: its owner is alive.
    return None if own else user_from(name, None, None)


def _remove_old_temp(path: Path, now: float) -> None:
    """Remove a temp file a server killed mid-claim left, once it is old and unlocked."""
    try:
        if now - path.stat().st_mtime <= TEMP_MAX_AGE_S:
            return
        with probe(path) as probed:
            if probed.state == "free" and probed.fd is not None:
                unlink_if_same(path, probed.fd)
    except OSError:
        pass  # gone already, or not ours to remove


def read_users(
    own_server_id: str, directory: Path | None = None, now: float | None = None
) -> dict[str, list[SessionUser]] | None:
    """The other servers' live claims, by session ID, removing ended claims and old temp files.

    :param own_server_id: This server's ID; its own live claims are not reported.
    :param directory: The claims directory; defaults to ``claims_dir()``.
    :param now: The time to judge temp-file age by; defaults to the current time.
    :returns: An empty dict when the directory does not exist; None when it cannot be listed.
    """
    where = claims_dir() if directory is None else directory
    try:
        entries = sorted(os.listdir(where))
    except FileNotFoundError:
        return {}
    except OSError:
        return None
    moment = time.time() if now is None else now
    users: dict[str, list[SessionUser]] = {}
    for entry in entries:
        name = parse_claim_name(entry)
        if name is not None:
            user = _read_claim(where / entry, name, own=name.server_id == own_server_id)
            if user is not None:
                users.setdefault(name.session_id, []).append(user)
        elif TEMP_NAME_RE.match(entry):
            _remove_old_temp(where / entry, moment)
    return users


def user_text(user: SessionUser, *, pid: bool = False) -> str:
    """One user as text, such as ``claude-code in ~/Development/foo``."""
    if user.directory is None and user.pid is None:
        text = UNREADABLE
    else:
        text = user.client or "another conversation"
        if user.directory:
            text += f" in {user.directory}"
    if pid and user.pid is not None:
        text += f" (pid {user.pid})"
    return text


def users_text(users: Sequence[SessionUser], *, pid: bool = False) -> str:
    """Several users joined with "and"."""
    return " and ".join(user_text(user, pid=pid) for user in users)


def relative_time(iso: str | None, now: float | None = None) -> str | None:
    """How long ago ``iso`` was: "just now" under a minute, then minutes, hours, days."""
    if iso is None:
        return None
    try:
        then = dt.datetime.fromisoformat(iso).timestamp()
    except ValueError:
        return None
    seconds = max(0.0, (time.time() if now is None else now) - then)
    if seconds < MINUTE_S:
        return "just now"
    minutes = int(seconds // MINUTE_S)
    if minutes < HOUR_MIN:
        return f"{minutes} min ago"
    hours = minutes // HOUR_MIN
    if hours < DAY_H:
        return f"{hours} h ago"
    days = hours // DAY_H
    return "1 day ago" if days == 1 else f"{days} days ago"


def in_use_message(name: str, users: Sequence[SessionUser], now: float | None = None) -> str:
    """The error automatic selection raises when other conversations use the only session."""
    parts = []
    for user in users:
        when = relative_time(user.last_active_at, now)
        parts.append(user_text(user) if when is None else f"{user_text(user)} (last active {when})")
    return (
        f'PyMOL session "{name}" is in use by '
        + " and ".join(parts)
        + f'. Call use_session("{name}") to share it, or ask the user.'
    )
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_claims_read.py -q`
Expected: PASS (all tests).

- [ ] **Step 6: Lint, type-check and run the whole default suite**

Run: `uv run ruff format src tests && uv run ruff check src tests && uv run mypy && uv run pytest -q`
Expected: no ruff findings, `Success: no issues found`, all tests pass.

- [ ] **Step 7: Commit**

```bash
git add src/pymol_hyperpowers/types.py src/pymol_hyperpowers/claims.py tests/unit/test_claims_read.py
git commit -m "Add the claim reader: probe, remove ended claims, report other conversations"
```

---

### Task 2: Claim writer: `ClaimKeeper`, fork and exit handling, diagnostics

**Risk tier:** high — holds and moves file locks, registers fork and exit handlers, and decides when a file this process owns is removed.

**Depends on:** Task 1

**Files:**
- Modify: `src/pymol_hyperpowers/claims.py` (append the writer half)
- Test: `tests/unit/test_claims_keeper.py`

**Interfaces:**
- Consumes: everything Task 1 produces; `plugin.ensure_sessions_dir(directory: Path) -> None`, `plugin.registry_lock(directory: Path)` (context manager), `plugin.utc_timestamp() -> str`.
- Produces (used by Tasks 3-5):
  - `claims.SERVER_ID: str` (one UUID4 per process).
  - `claims.Diagnostics` with `.printed: bool` and `.warn(label: str, error: BaseException) -> None`; `claims.DIAGNOSTICS` (the process-wide instance).
  - `claims.ClaimKeeper(directory: Path | None = None, server_id: str = SERVER_ID, diagnostics: Diagnostics | None = None)` with:
    - attributes `server_id: str`, `client: str | None` (set by Task 4);
    - property `directory -> Path`, property `session_id -> str | None` (the session the claim is for, held or pending retry), property `holds_claim -> bool`;
    - `users() -> dict[str, list[SessionUser]] | None`;
    - `exclusive(name: str)` context manager yielding `bool`: True while it holds the registry lock; False (after the shared diagnostic for session `name`) when the lock cannot be taken;
    - `claim(session_id: str, name: str) -> bool`;
    - `refresh() -> None`;
    - `release(session_id: str | None = None) -> None`.
  - `claims.before_rename: Callable[[], None] | None` (test seam, None in production).

**Mirror:** `src/pymol_hyperpowers/plugin.py:427-480` (temp file locked before it is moved into place; descriptors tracked for the fork handler from the moment they are opened).

Implementation note: the spec says a failed claim write is retried "at the next selection". This plan also retries it at each refresh (the keeper remembers the session it should claim), which only adds attempts; the diagnostic budget still prints once per process.

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_claims_keeper.py`:

```python
import fcntl
import json
import os
import signal
import stat
import subprocess
import sys
import textwrap
import uuid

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
    assert record["directory"] == os.getcwd()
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


def test_the_next_claim_removes_every_dead_claim(directory, keeper):
    for _ in range(3):
        proc = run_script(HOLD, directory, SID)
        assert proc.stdout.readline().strip() == "ready"
        proc.send_signal(signal.SIGKILL)
        proc.wait(timeout=10)
    assert len(list(directory.iterdir())) == 3
    keeper.claim(SID, "Franklin")
    assert [p.name for p in directory.iterdir()] == [claims.claim_path(directory, SID, keeper.server_id).name]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_claims_keeper.py -q`
Expected: FAIL with `AttributeError: module 'pymol_hyperpowers.claims' has no attribute 'Diagnostics'` (or `ClaimKeeper`).

- [ ] **Step 3: Append the writer half to `claims.py`**

Add these imports to the import block of `src/pymol_hyperpowers/claims.py` (keep it sorted; ruff will check): `import atexit`, `import sys`, `import threading`, `import uuid`, `import weakref`, and add `Callable` to the `collections.abc` import. Then append:

```python
SERVER_ID = str(uuid.uuid4())

# Test seam: called after the temp claim is written and locked, just before it is renamed into place.
before_rename: Callable[[], None] | None = None


class Diagnostics:
    """One stderr line per process for all claim failures; later failures print nothing."""

    def __init__(self) -> None:
        self.printed = False
        self._lock = threading.Lock()

    def warn(self, label: str, error: BaseException) -> None:
        """Print the claim-failure line for session ``label`` unless one was printed already."""
        with self._lock:
            if self.printed:
                return
            self.printed = True
        sys.stderr.write(
            f'pymol-hyperpowers: could not record this conversation\'s use of PyMOL session "{label}" '
            f"({error}); other conversations may not see it\n"
        )
        sys.stderr.flush()


DIAGNOSTICS = Diagnostics()

# Claim descriptors in this process (held, or being claimed). A child forked without exec would
# share their locks and keep an ended server's claim looking alive, so the child closes its copies.
# _fork_lock is held from just before a temp file is opened until its descriptor is in the set, and
# while one is removed and closed, so no claim descriptor exists outside the set while a fork runs.
_fork_lock = threading.Lock()
_tracked_fds: set[int] = set()
_keepers: weakref.WeakSet[ClaimKeeper] = weakref.WeakSet()


def _close_tracked(fd: int) -> None:
    with _fork_lock:
        _tracked_fds.discard(fd)
        os.close(fd)


def _before_fork() -> None:
    _fork_lock.acquire()


def _after_fork_in_parent() -> None:
    _fork_lock.release()


def _after_fork_in_child() -> None:
    global _fork_lock  # noqa: PLW0603 - the inherited lock is held by the parent's forking thread
    for fd in _tracked_fds:
        with contextlib.suppress(OSError):
            os.close(fd)
    _tracked_fds.clear()
    for keeper in list(_keepers):
        keeper._forget_in_child()  # noqa: SLF001 - module-private protocol between the handler and keepers
    _fork_lock = threading.Lock()


os.register_at_fork(before=_before_fork, after_in_parent=_after_fork_in_parent, after_in_child=_after_fork_in_child)


def _release_all() -> None:
    """Remove every claim this process holds; run at normal exit."""
    for keeper in list(_keepers):
        keeper.release()


atexit.register(_release_all)


class ClaimKeeper:
    """This server's claim: at most one, for the session it has selected.

    ``Selection`` calls it under its own lock, so selection and claim change together; the
    keeper's lock guards its state against the exit handler.
    """

    def __init__(
        self, directory: Path | None = None, server_id: str = SERVER_ID, diagnostics: Diagnostics | None = None
    ) -> None:
        self._directory = directory
        self.server_id = server_id
        self.client: str | None = None
        self._diagnostics = DIAGNOSTICS if diagnostics is None else diagnostics
        self._lock = threading.Lock()
        self._fd: int | None = None
        self._path: Path | None = None
        self._session_id: str | None = None  # the session to claim; kept after a failure for retries
        self._session_name = ""
        _keepers.add(self)

    @property
    def directory(self) -> Path:
        """The claims directory, resolved when used so a changed state directory is followed."""
        return claims_dir() if self._directory is None else self._directory

    @property
    def session_id(self) -> str | None:
        """The session this keeper claims, held or waiting for a retry."""
        return self._session_id

    @property
    def holds_claim(self) -> bool:
        """Whether a claim file is held now."""
        return self._fd is not None

    def users(self) -> dict[str, list[SessionUser]] | None:
        """The other servers' live claims, by session ID; see ``read_users``."""
        return read_users(self.server_id, self.directory)

    @contextlib.contextmanager
    def exclusive(self, name: str) -> Iterator[bool]:
        """Hold the registry lock (``sessions/.lock``), which serialises automatic selection.

        :param name: The session being selected, for the diagnostic line.
        :returns: (yields) Whether the lock is held. When it is not, the caller must not write a
            claim: another server could be checking at the same moment.
        """
        sessions = self.directory.parent / "sessions"
        with contextlib.ExitStack() as stack:
            try:
                plugin.ensure_sessions_dir(sessions)
                stack.enter_context(plugin.registry_lock(sessions))
            except OSError as e:
                self._diagnostics.warn(name, e)
                locked = False
            else:
                locked = True
            yield locked

    def claim(self, session_id: str, name: str) -> bool:
        """Claim ``session_id``, releasing a claim for another session first.

        :param name: The session's name, for the diagnostic line.
        :returns: Whether a claim is held afterwards.
        """
        with self._lock:
            if self._session_id == session_id and self._fd is not None:
                return True
            self._release_locked()
            self._session_id, self._session_name = session_id, name
            return self._create_or_warn_locked()

    def refresh(self) -> None:
        """Mark the claim active now; re-create it if its file was deleted or a claim is pending."""
        with self._lock:
            if self._session_id is None:
                return
            fd = self._fd
            if fd is None:
                self._create_or_warn_locked()
                return
            try:
                if os.fstat(fd).st_nlink == 0:  # someone deleted the file
                    self._fd = self._path = None
                    try:
                        self._create_or_warn_locked()
                    finally:
                        _close_tracked(fd)
                else:
                    os.utime(fd)
            except OSError as e:
                self._diagnostics.warn(self._session_name, e)

    def release(self, session_id: str | None = None) -> None:
        """Remove the claim, only if it is for ``session_id`` when one is given, then close it."""
        with self._lock:
            if session_id is not None and self._session_id != session_id:
                return
            self._release_locked()
            self._session_id, self._session_name = None, ""

    def _create_or_warn_locked(self) -> bool:
        session_id = self._session_id
        if session_id is None:
            return False
        try:
            self._create_locked(session_id)
        except (OSError, ValueError) as e:
            self._diagnostics.warn(self._session_name, e)
            return False
        return True

    def _create_locked(self, session_id: str) -> None:
        if not (ID_RE.match(session_id) and ID_RE.match(self.server_id)):
            raise ValueError(f"session ID {session_id!r} or server ID {self.server_id!r} is not a UUID4")
        directory = self.directory
        if not directory.is_dir():
            # Only a new directory is made private: ensure_sessions_dir also chmods, and an
            # existing directory's mode is its owner's choice (and a test's setup).
            plugin.ensure_sessions_dir(directory)
        read_users(self.server_id, directory)  # removes ended claims first, which bounds the directory
        record = {
            "session_id": session_id,
            "server_id": self.server_id,
            "client": self.client,
            "directory": str(Path.cwd()),
            "pid": os.getpid(),
            "selected_at": plugin.utc_timestamp(),
        }
        data = (json.dumps(record, indent=2) + "\n").encode("utf-8")
        temp = directory / f"{TEMP_PREFIX}{uuid.uuid4()}{TEMP_SUFFIX}"
        final = claim_path(directory, session_id, self.server_id)
        with _fork_lock:
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            _tracked_fds.add(fd)
        try:
            with open(fd, "wb", closefd=False) as handle:  # noqa: PTH123 - writes through the held descriptor
                handle.write(data)
            fcntl.flock(fd, fcntl.LOCK_EX)
            if before_rename is not None:
                before_rename()
            temp.rename(final)
        except BaseException:
            with contextlib.suppress(OSError):
                temp.unlink()
            _close_tracked(fd)
            raise
        self._fd, self._path = fd, final

    def _release_locked(self) -> None:
        fd, path = self._fd, self._path
        self._fd = self._path = None
        if fd is None or path is None:
            return
        try:
            unlink_if_same(path, fd)  # never removes a file at our path that is not ours
        except FileNotFoundError:
            pass
        except OSError as e:
            self._diagnostics.warn(self._session_name, e)
        finally:
            _close_tracked(fd)

    def _forget_in_child(self) -> None:
        """In a forked child: drop the inherited claim without touching the parent's file."""
        self._fd = self._path = None
        self._session_id, self._session_name = None, ""
        self._lock = threading.Lock()
```

If ruff reports a rule the `noqa` comments above do not name (for example `PLW0603` is not raised because the code changed), remove that `noqa`; ruff's `RUF100` flags unused ones.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_claims_keeper.py tests/unit/test_claims_read.py -q`
Expected: PASS.

- [ ] **Step 5: Lint, type-check and run the whole default suite**

Run: `uv run ruff format src tests && uv run ruff check src tests && uv run mypy && uv run pytest -q`
Expected: clean, all pass.

- [ ] **Step 6: Commit**

```bash
git add src/pymol_hyperpowers/claims.py tests/unit/test_claims_keeper.py
git commit -m "Add the claim writer, with fork and exit handling and one diagnostic line per process"
```

---

### Task 3: Selection owns its claim; automatic selection asks before sharing

**Risk tier:** high — concurrency between threads and processes (registry lock, selection lock) and the rule that decides which window an agent acts on.

**Depends on:** Task 2

**Files:**
- Modify: `src/pymol_hyperpowers/selection.py`
- Modify: `tests/conftest.py` (autouse private state directory)
- Modify: `tests/unit/test_selection.py` (UUID4 session IDs for the fakes)
- Test: `tests/unit/test_selection_claims.py`

**Interfaces:**
- Consumes: `claims.ClaimKeeper` (`claim`, `release`, `refresh`, `users`, `exclusive(name) -> bool`, `client`, `session_id`, `holds_claim`, `server_id`), `claims.in_use_message`, `claims.users_text`, `types.SessionUser`.
- Produces (used by Tasks 4-5):
  - `Selection(lister: Callable[[], list[LiveSession]] = list_sessions, keeper: ClaimKeeper | None = None)` with public attribute `keeper: ClaimKeeper`.
  - `Selection.usage() -> dict[str, list[SessionUser]] | None`.
  - `Selection.touch(address: SessionAddress) -> None` (refreshes the claim if `address` is the stored selection).
  - `Selection.set_client(name: str | None) -> None` (records the first non-None client name on the keeper).
  - `describe(session: LiveSession, users: Sequence[SessionUser] = (), *, pid: bool = False) -> str`.
  - `live_list(sessions, usage: dict[str, list[SessionUser]] | None = None) -> str`, `ambiguity_message(sessions, usage: dict[str, list[SessionUser]] | None = None) -> str`.

**Mirror:** `tests/unit/test_selection.py:177-191` for the race test shape.

Behaviour beyond the spec: the spec does not say what automatic selection does when the registry lock cannot be taken. Here it still refuses a session in use, and otherwise stores the selection without writing a claim (an unserialised claim could race another server's check), after the shared diagnostic line.

- [ ] **Step 1: Isolate every test's state directory**

Without this, `Selection()` in existing tests would write claims under the real `~/.local/state`. Add to `tests/conftest.py`, right after the `state_dir` fixture (it sets the same path, so tests that also request `state_dir` see one directory):

```python
@pytest.fixture(autouse=True)
def private_state_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every test's registry and claims out of the real state directory."""
    monkeypatch.setenv(plugin.STATE_DIR_ENV, str(tmp_path / "state"))
```

- [ ] **Step 2: Give the fake sessions UUID4 IDs**

Claim names accept only UUID4 IDs (the form the plugin gives), so the fakes in `tests/unit/test_selection.py` must use them. Add `import uuid` to its imports, and add above `def live(`:

```python
SESSION_IDS: dict[str, str] = {}


def sid(name):
    """A stable UUID4 session ID for ``name`` within the test run, the form the plugin gives."""
    return SESSION_IDS.setdefault(name, str(uuid.uuid4()))
```

In `live`, replace `session_id or f"{name}-sid"` with `session_id or sid(name)`. In the test that uses `live("Franklin", "old-sid")` and `live("Franklin", "new-sid")` (around line 159), define `old, new = str(uuid.uuid4()), str(uuid.uuid4())` at its top and use `old` and `new` in place of the two literals, including in its two `session_id ==` assertions.

Run: `uv run pytest tests/unit/test_selection.py -q`
Expected: PASS (behaviour is unchanged; only the IDs' form changed).

- [ ] **Step 3: Write the failing tests**

Create `tests/unit/test_selection_claims.py`:

```python
import os
import subprocess
import sys
import textwrap
import time
import uuid

import pytest

from pymol_hyperpowers import claims, plugin
from pymol_hyperpowers.selection import Selection, SelectionError, ambiguity_message
from test_selection import Lister, live, sid


def other_keeper(client="claude-code"):
    keeper = claims.ClaimKeeper(server_id=str(uuid.uuid4()), diagnostics=claims.Diagnostics())
    keeper.client = client
    return keeper


def own_selection(lister):
    return Selection(lister, keeper=claims.ClaimKeeper(server_id=str(uuid.uuid4()), diagnostics=claims.Diagnostics()))


def claim_files():
    return sorted(path.name for path in claims.claims_dir().glob("*.json"))


@pytest.fixture
def keepers():
    made = []
    yield made
    for each in made:
        each.release()


def test_automatic_selection_claims_a_free_session(keepers):
    selection = own_selection(Lister(live("Franklin")))
    keepers.append(selection.keeper)
    assert selection.resolve().name == "Franklin"
    assert selection.keeper.session_id == sid("Franklin")
    assert selection.keeper.holds_claim
    watcher = other_keeper()
    keepers.append(watcher)
    assert list(watcher.users()) == [sid("Franklin")]


def test_automatic_selection_refuses_a_session_another_conversation_uses(keepers):
    other = other_keeper()
    keepers.append(other)
    other.claim(sid("Franklin"), "Franklin")
    selection = own_selection(Lister(live("Franklin")))
    keepers.append(selection.keeper)
    with pytest.raises(SelectionError) as caught:
        selection.resolve()
    text = str(caught.value)
    assert text.startswith('PyMOL session "Franklin" is in use by claude-code in ')
    assert "(last active just now)" in text
    assert text.endswith('Call use_session("Franklin") to share it, or ask the user.')
    assert selection.selected is None
    assert not selection.keeper.holds_claim


def test_explicit_selection_shares_and_reports_the_other_user(keepers):
    other = other_keeper()
    keepers.append(other)
    other.claim(sid("Franklin"), "Franklin")
    selection = own_selection(Lister(live("Franklin")))
    keepers.append(selection.keeper)
    assert selection.use("Franklin").name == "Franklin"
    assert selection.keeper.session_id == sid("Franklin")
    [user] = selection.usage()[sid("Franklin")]
    assert user.client == "claude-code"


def test_switching_sessions_moves_the_claim(keepers):
    selection = own_selection(Lister(live("Franklin"), live("Pauling")))
    keepers.append(selection.keeper)
    selection.use("Franklin")
    selection.use("Pauling")
    watcher = other_keeper()
    keepers.append(watcher)
    assert list(watcher.users()) == [sid("Pauling")]


def test_a_failed_claim_during_a_switch_stores_the_new_selection_with_no_claim(keepers, monkeypatch):
    franklin, pauling = live("Franklin"), live("Pauling")
    selection = own_selection(Lister(franklin, pauling))
    keepers.append(selection.keeper)
    selection.use("Franklin")

    def fail():
        raise OSError("disk full")

    monkeypatch.setattr(claims, "before_rename", fail)
    assert selection.use("Pauling").name == "Pauling"
    assert selection.selected == pauling.address
    assert not selection.keeper.holds_claim
    assert claim_files() == []


def test_a_lost_session_releases_the_claim(keepers):
    lister = Lister(live("Franklin"))
    selection = own_selection(lister)
    keepers.append(selection.keeper)
    address = selection.resolve()
    lister.sessions = []
    selection.lost(address, "gone")
    assert selection.keeper.session_id is None
    assert not selection.keeper.holds_claim


@pytest.mark.skipif(os.geteuid() == 0, reason="root can list any directory")
def test_unreadable_claims_do_not_stop_automatic_selection(keepers):
    directory = claims.claims_dir()
    directory.mkdir(parents=True)
    directory.chmod(0o300)
    try:
        selection = own_selection(Lister(live("Franklin")))
        keepers.append(selection.keeper)
        assert selection.resolve().name == "Franklin"
    finally:
        directory.chmod(0o700)


def test_without_the_registry_lock_automatic_selection_selects_but_writes_no_claim(keepers, monkeypatch, capsys):
    def fail(directory):
        raise PermissionError("no lock")

    monkeypatch.setattr(plugin, "registry_lock", fail)
    franklin = live("Franklin")
    selection = own_selection(Lister(franklin))
    keepers.append(selection.keeper)
    assert selection.resolve() == franklin.address
    assert selection.selected == franklin.address
    assert not selection.keeper.holds_claim
    assert claim_files() == []
    assert '"Franklin"' in capsys.readouterr().err


def test_without_the_registry_lock_a_session_in_use_is_still_refused(keepers, monkeypatch):
    other = other_keeper()
    keepers.append(other)
    other.claim(sid("Franklin"), "Franklin")

    def fail(directory):
        raise PermissionError("no lock")

    monkeypatch.setattr(plugin, "registry_lock", fail)
    selection = own_selection(Lister(live("Franklin")))
    keepers.append(selection.keeper)
    with pytest.raises(SelectionError, match="is in use by claude-code"):
        selection.resolve()


def test_a_live_claim_for_a_session_not_listed_is_neither_reported_nor_removed(keepers):
    other = other_keeper()
    keepers.append(other)
    unlisted = str(uuid.uuid4())
    other.claim(unlisted, "Ghost")
    path = claims.claim_path(claims.claims_dir(), unlisted, other.server_id)
    franklin = live("Franklin")
    selection = own_selection(Lister(franklin))
    keepers.append(selection.keeper)
    assert selection.resolve() == franklin.address
    assert "Ghost" not in ambiguity_message([franklin, live("Pauling")], selection.usage())
    assert path.exists()


def test_the_ambiguity_message_shows_who_uses_each_session(keepers):
    other = other_keeper()
    keepers.append(other)
    other.claim(sid("Franklin"), "Franklin")
    franklin, pauling = live("Franklin"), live("Pauling")
    watcher = other_keeper()
    keepers.append(watcher)
    message = ambiguity_message([franklin, pauling], watcher.users())
    assert "Franklin (started " in message
    assert "objects: 1ubq, in use by claude-code in " in message
    assert "Pauling (started " in message
    with pytest.raises(SelectionError, match="in use by claude-code"):
        own_selection(Lister(franklin, pauling)).resolve()


def test_use_while_a_call_lists_keeps_the_claim_on_the_stored_selection(keepers):
    franklin, pauling = live("Franklin"), live("Pauling")
    listings = []

    def lister():
        listings.append(1)
        if len(listings) == 1:
            selection.use("Pauling")
            return [franklin]
        return [pauling, franklin]

    selection = own_selection(lister)
    keepers.append(selection.keeper)
    assert selection.resolve() == franklin.address
    assert selection.selected == pauling.address
    assert selection.keeper.session_id == sid("Pauling")
    watcher = other_keeper()
    keepers.append(watcher)
    assert list(watcher.users()) == [sid("Pauling")]


def test_touch_refreshes_only_the_selected_session(keepers):
    selection = own_selection(Lister(live("Franklin"), live("Pauling")))
    keepers.append(selection.keeper)
    selection.use("Franklin")
    path = claims.claim_path(claims.claims_dir(), sid("Franklin"), selection.keeper.server_id)
    os.utime(path, (1, 1))
    selection.touch(live("Pauling").address)
    assert path.stat().st_mtime == 1
    selection.touch(live("Franklin").address)
    assert path.stat().st_mtime > 1


def test_set_client_keeps_the_first_name(keepers):
    selection = own_selection(Lister())
    keepers.append(selection.keeper)
    selection.set_client(None)
    selection.set_client("claude-code")
    selection.set_client("codex")
    assert selection.keeper.client == "claude-code"


RACE = """
    import sys, time
    from pathlib import Path
    from pymol_hyperpowers.client import SessionAddress
    from pymol_hyperpowers.registry import LiveSession
    from pymol_hyperpowers.selection import Selection, SelectionError
    go = Path(sys.argv[1])
    address = SessionAddress("Franklin", sys.argv[2], "127.0.0.1", 1000, "token")
    session = LiveSession(address, "2026-11-20T10:42:07.512Z", ["1ubq"], False, True, None, True, None, "3.1.9", "0.1.0")
    selection = Selection(lambda: [session])
    print("ready", flush=True)
    while not go.exists():
        time.sleep(0.001)
    try:
        selection.resolve()
    except SelectionError:
        print("refused", flush=True)
    else:
        print("claimed", flush=True)
    time.sleep(30)
"""


def test_two_processes_racing_for_the_only_session_get_one_claim(tmp_path):
    go = tmp_path / "go"
    session_id = str(uuid.uuid4())
    procs = [
        subprocess.Popen(
            [sys.executable, "-I", "-c", textwrap.dedent(RACE), str(go), session_id],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(2)
    ]
    try:
        for proc in procs:
            assert proc.stdout.readline().strip() == "ready"
        go.touch()
        outcomes = sorted(proc.stdout.readline().strip() for proc in procs)
        assert outcomes == ["claimed", "refused"]
        assert len(claim_files()) == 1
    finally:
        for proc in procs:
            proc.kill()
            proc.wait(timeout=10)
```

The subprocesses inherit `PYMOL_HP_STATE_DIR` from the autouse fixture through `os.environ`. The winner prints "claimed" only after its claim is renamed into place, so the claim file exists once both lines are read.

- [ ] **Step 4: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_selection_claims.py -q`
Expected: FAIL with `TypeError: Selection.__init__() got an unexpected keyword argument 'keeper'`.

- [ ] **Step 5: Change `selection.py`**

In `src/pymol_hyperpowers/selection.py`:

Replace the imports block with:

```python
from __future__ import annotations

import datetime as dt
import threading
from collections.abc import Callable, Sequence

from pymol_hyperpowers.claims import ClaimKeeper, in_use_message, users_text
from pymol_hyperpowers.client import SessionAddress
from pymol_hyperpowers.registry import LiveSession, list_sessions
from pymol_hyperpowers.types import SessionUser
```

Replace `describe`, `live_list` and `ambiguity_message` with:

```python
def describe(session: LiveSession, users: Sequence[SessionUser] = (), *, pid: bool = False) -> str:
    """One session as error messages list it, such as ``Franklin (started 10:42, objects: 1ubq)``.

    :param users: Other conversations using the session, added as ``in use by ...``.
    :param pid: Add each user's process ID, for the ``sessions`` command.
    """
    if not session.reachable:
        contents = f"unreachable: {session.unreachable_reason}"
    elif session.busy:
        contents = "busy"
    elif session.objects:
        contents = "objects: " + ", ".join(session.objects)
    else:
        contents = "no objects"
    if users:
        contents += f", in use by {users_text(users, pid=pid)}"
    if not session.compatible:
        extra = f"; incompatible: {session.incompatible_reason}"
    elif session.version_note:
        extra = f"; {session.version_note}"
    else:
        extra = ""
    return f"{session.name} (started {started_clock(session.started_at)}, {contents}{extra})"


def users_of(session: LiveSession, usage: dict[str, list[SessionUser]] | None) -> list[SessionUser]:
    """The other conversations using ``session``; none when usage is unknown."""
    return [] if usage is None else usage.get(session.session_id, [])


def live_list(sessions: Sequence[LiveSession], usage: dict[str, list[SessionUser]] | None = None) -> str:
    """A sentence listing ``sessions``."""
    if not sessions:
        return "No PyMOL session is running the plugin now."
    return "Live sessions: " + ", ".join(describe(s, users_of(s, usage)) for s in sessions) + "."


def ambiguity_message(sessions: Sequence[LiveSession], usage: dict[str, list[SessionUser]] | None = None) -> str:
    """The error for several open sessions and no selection."""
    return (
        f"{len(sessions)} PyMOL sessions are open and none is selected. Call use_session with one of: "
        + ", ".join(describe(s, users_of(s, usage)) for s in sessions)
        + ". Ask the user if it is unclear which one they mean."
    )
```

Replace the whole `Selection` class with:

```python
class Selection:
    """At most one selected session per server process, kept by address (and so by session ID).

    The selection and the server's claim change together under ``_lock``, so the claim always
    names the stored selection. Lock order where both are held: the registry lock, then ``_lock``.
    """

    def __init__(
        self, lister: Callable[[], list[LiveSession]] = list_sessions, keeper: ClaimKeeper | None = None
    ) -> None:
        self._lister = lister
        self._lock = threading.Lock()
        self._selected: SessionAddress | None = None
        self.keeper = keeper if keeper is not None else ClaimKeeper()

    @property
    def selected(self) -> SessionAddress | None:
        """The selected session's address, or None."""
        with self._lock:
            return self._selected

    def sessions(self) -> list[LiveSession]:
        """The live sessions, newest first."""
        return self._lister()

    def usage(self) -> dict[str, list[SessionUser]] | None:
        """Other conversations' live claims, by session ID; None when the claims cannot be listed."""
        return self.keeper.users()

    def use(self, name: str) -> LiveSession:
        """Select the live session named ``name``, ignoring case, and claim it even if others use it.

        :raises SelectionError: When no live session has that name, or it speaks another
            protocol; the selection is left unchanged.
        """
        sessions = self._lister()
        wanted = name.strip().casefold()
        matches = [session for session in sessions if session.name.casefold() == wanted]
        if not matches:
            raise SelectionError(f'No live PyMOL session is named "{name}". {live_list(sessions, self.usage())}')
        session = matches[0]
        if not session.compatible:
            raise SelectionError(f'PyMOL session "{session.name}" cannot be used: {session.incompatible_reason}.')
        with self._lock:
            self.keeper.claim(session.session_id, session.name)
            self._selected = session.address
        return session

    def resolve(self) -> SessionAddress:
        """The session a tool call works with: the selection, else the only live session.

        The only live session becomes the selection unless another conversation's server claims
        it, or another call selected one while this call was listing; in that last case this call
        still uses the session it listed, without claiming it.

        :raises SelectionError: With no live session, one incompatible session, one session another
            conversation uses, or several and none selected.
        """
        with self._lock:
            if self._selected is not None:
                return self._selected
        sessions = self._lister()
        if not sessions:
            raise SelectionError(NO_SESSIONS)
        if len(sessions) > 1:
            raise SelectionError(ambiguity_message(sessions, self.usage()))
        only = sessions[0]
        if not only.compatible:
            raise SelectionError(f'The only PyMOL session, "{only.name}", cannot be used: {only.incompatible_reason}.')
        with self.keeper.exclusive(only.name) as locked, self._lock:
            if self._selected is not None:
                return only.address
            others = users_of(only, self.keeper.users())
            if others:
                raise SelectionError(in_use_message(only.name, others))
            # Without the registry lock a claim could race another server's check, so the session
            # is selected without one (exclusive() printed the diagnostic).
            if locked:
                self.keeper.claim(only.session_id, only.name)
            self._selected = only.address
        return only.address

    def touch(self, address: SessionAddress) -> None:
        """Refresh the claim's last activity when ``address`` is the stored selection."""
        with self._lock:
            if self._selected is not None and self._selected.session_id == address.session_id:
                self.keeper.refresh()

    def set_client(self, name: str | None) -> None:
        """Record the MCP client's name for claims written from now on; the first name stays."""
        if name is None:
            return
        with self._lock:
            if self.keeper.client is None:
                self.keeper.client = name

    def lost(self, address: SessionAddress, detail: str) -> str:
        """Clear the selection and release the claim if they still point at ``address``.

        :param detail: What happened, such as the ``SessionGoneError`` message.
        :returns: The error text: ``detail``, the live sessions, and what to do next.
        """
        with self._lock:
            if self._selected is not None and self._selected.session_id == address.session_id:
                self._selected = None
            self.keeper.release(address.session_id)
        sessions = self._lister()
        return f"{detail} {live_list(sessions, self.usage())} Call use_session to pick another, or ask the user."
```

- [ ] **Step 6: Run the selection tests**

Run: `uv run pytest tests/unit/test_selection.py tests/unit/test_selection_claims.py -q`
Expected: PASS. Sessions with no users render exactly as before, so no existing assertion in `test_selection.py` should need a change; if one fails, fix the code, not the old assertion.

- [ ] **Step 7: Lint, type-check and run the whole default suite**

Run: `uv run ruff format src tests && uv run ruff check src tests && uv run mypy && uv run pytest -q`
Expected: clean, all pass.

- [ ] **Step 8: Commit**

```bash
git add src/pymol_hyperpowers/selection.py tests/conftest.py tests/unit/test_selection.py tests/unit/test_selection_claims.py
git commit -m "Claim the selected session and ask before sharing one another conversation uses"
```

---

### Task 4: Report users in the tools and the `sessions` command; record the client name

**Risk tier:** high — puts the locked claim lifecycle (refresh on every tool call, client name in the durable claim record) into request dispatch, across the tools, the server class and the CLI.

**Depends on:** Task 3

**Files:**
- Modify: `src/pymol_hyperpowers/types.py` (`SessionInfo.users`)
- Modify: `src/pymol_hyperpowers/tools/session.py`
- Modify: `src/pymol_hyperpowers/app.py`
- Modify: `src/pymol_hyperpowers/cli.py`
- Modify: `README.md` (lines 11 and 40)
- Modify: `tests/unit/test_tools_session.py`, `tests/unit/test_cli.py`
- Test: `tests/unit/test_tools_claims.py`

**Interfaces:**
- Consumes: `Selection.usage()`, `Selection.touch()`, `Selection.set_client()`, `Selection.keeper`, `describe(session, users, pid=...)`, `claims.read_users`, `claims.SERVER_ID`, `claims.claim_path`, `claims.claims_dir`, `claims.ClaimKeeper`, `types.SessionUser`.
- Produces:
  - `SessionInfo.users: list[SessionUser] | None` (last field).
  - `tools.session.session_info(session: LiveSession, selected: SessionAddress | None, usage: dict[str, list[SessionUser]] | None) -> SessionInfo`.
  - `app.client_name(context: object) -> str | None`, `app.PymolServer(MCPServer[Any])` with `PymolServer(ctx: ToolContext, *args, **kwargs)`, `app.ToolContext.record_client(name: str | None) -> None`.

**Mirror:** `tests/unit/test_tools_session.py:1-60` (in-process client, `tool_value`/`tool_error`).

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_tools_claims.py`:

```python
import json
import os
import types
import uuid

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
    assert user["directory"] == claims.home_relative(os.getcwd())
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
    path = claims.claim_path(claims.claims_dir(), plugin_session.record["session_id"], context.selection.keeper.server_id)
    assert json.loads(path.read_text())["client"] == "mcp"  # the SDK's in-process client calls itself "mcp"


def test_each_call_refreshes_the_claim(server, context, plugin_session):
    tool_value(server, "status")
    path = claims.claim_path(claims.claims_dir(), plugin_session.record["session_id"], context.selection.keeper.server_id)
    os.utime(path, (1, 1))
    tool_value(server, "status")
    assert path.stat().st_mtime > 1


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
```

In `tests/unit/test_tools_session.py`, in `test_list_sessions_reports_each_session_and_which_one_is_selected`, add `"users": [],` after `"selected": False,` in the expected dict.

In `tests/unit/test_cli.py`, add after `test_sessions_prints_each_live_session`:

```python
def test_sessions_prints_who_uses_each_session_with_their_pid(plugin_session, capsys):
    other = claims.ClaimKeeper(server_id=str(uuid.uuid4()), diagnostics=claims.Diagnostics())
    other.client = "claude-code"
    other.claim(plugin_session.record["session_id"], plugin_session.name)
    try:
        assert cli.main(["sessions"]) == 0
    finally:
        other.release()
    out = capsys.readouterr().out
    assert f", in use by claude-code in {claims.home_relative(os.getcwd())} (pid {os.getpid()})" in out
```

and add `import os`, `import uuid` and `from pymol_hyperpowers import claims` to its imports if they are not already there (keep the existing import of `cli`).

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_tools_claims.py tests/unit/test_tools_session.py tests/unit/test_cli.py -q`
Expected: FAIL (`KeyError: 'users'`, missing `app.client_name`, and the CLI assertion).

- [ ] **Step 3: Add `users` to `SessionInfo`**

In `src/pymol_hyperpowers/types.py`, add as the last field of `SessionInfo`, after `selected: bool`:

```python
    users: list[SessionUser] | None  # other conversations using the session; None when unknown
```

- [ ] **Step 4: Attach users in the session tools**

In `src/pymol_hyperpowers/tools/session.py`, import `SessionUser` (`from pymol_hyperpowers.types import SessionInfo, SessionUser, Status`), and replace `session_info`, `list_sessions` and `use_session` with:

```python
def session_info(
    session: LiveSession, selected: SessionAddress | None, usage: dict[str, list[SessionUser]] | None
) -> SessionInfo:
    """A live session as the session tools report it, with the other conversations using it."""
    return SessionInfo(
        name=session.name,
        started_at=session.started_at,
        objects=session.objects,
        busy=session.busy,
        reachable=session.reachable,
        unreachable_reason=session.unreachable_reason,
        compatible=session.compatible,
        incompatible_reason=session.incompatible_reason,
        pymol_version=session.pymol_version,
        plugin_version=session.plugin_version,
        version_note=session.version_note,
        selected=selected is not None and selected.session_id == session.session_id,
        users=None if usage is None else usage.get(session.session_id, []),
    )
```

```python
    @server.tool()
    def list_sessions() -> list[SessionInfo]:
        """List the PyMOL sessions running the plugin, newest first, with each session's loaded objects.

        Call it when it is unclear which PyMOL the user means, then select one with use_session.
        users lists the other agent conversations using each session (None when unknown); a
        session another conversation uses is not selected automatically. A session marked
        incompatible speaks another protocol and cannot be selected until the side its reason
        names is restarted. A version_note means the session's plugin version differs from this
        server's; the session still works, and the note says whether PyMOL or the agent session
        needs a restart to pick up the update. A session marked unreachable is running, but this
        server could not connect to it; "Operation not permitted" usually means a sandbox forbids
        the connection.
        """
        selected = ctx.selection.selected
        sessions = ctx.selection.sessions()
        usage = ctx.selection.usage()
        return [session_info(each, selected, usage) for each in sessions]

    @server.tool()
    def use_session(name: str) -> SessionInfo:
        """Select the PyMOL session that later tool calls in this conversation use.

        Works even when other conversations use the session; its users field lists them.

        :param name: The session's name from list_sessions; case does not matter.
        """
        try:
            chosen = ctx.selection.use(name)
        except SelectionError as e:
            raise ToolError(str(e)) from e
        return session_info(chosen, chosen.address, ctx.selection.usage())
```

- [ ] **Step 5: Record the client name, refresh around calls, extend the instructions**

In `src/pymol_hyperpowers/app.py`:

Add imports: `from mcp.server.mcpserver import Context, MCPServer` (replacing the existing `MCPServer` import) and `from mcp_types import CallToolResult, InputRequiredResult`. Confirm those two names import from `mcp_types` with `uv run python -c "from mcp_types import CallToolResult, InputRequiredResult"`; if that fails, import them from the module `mcp/server/mcpserver/server.py` imports them from (see its import block) instead.

In `INSTRUCTIONS`, replace the "Choosing a session" paragraph with:

```python
Choosing a session: with one session open, tools use it. With several open, tools ask you to \
choose: call list_sessions (newest first, with each session's objects and the other conversations \
using it) and select one with use_session. A session another conversation is using is not \
selected automatically: call use_session to share it once the user agrees, or pick another \
session. Ask the user when it is unclear which PyMOL they mean.
```

Add after `surface_plugin_error`:

```python
def client_name(context: object) -> str | None:
    """The MCP client's name (``client_info.name``) from a tool call's context, or None.

    The SDK passes request context to tools only through a Context parameter, which no tool takes,
    so the server reads it here; any missing piece means unknown.
    """
    try:
        name = context.session.client_params.client_info.name  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001 - no request context, no client params, or another SDK shape
        return None
    return name if isinstance(name, str) and name else None
```

In `ToolContext`, add a method and wrap `run`'s action with refreshes:

```python
    def record_client(self, name: str | None) -> None:
        """Record the MCP client's name for this server's claims; the first name stays."""
        self.selection.set_client(name)

    def run[T](self, action: Callable[[SessionClient], T]) -> T:
        """Run ``action`` against the session this call works with, read once when the call starts.

        The claim's last activity is refreshed before and after, so a call that hangs shows when it began.

        :raises ToolError: For every failure, with text the agent can act on.
        """
        try:
            address = self.selection.resolve()
        except SelectionError as e:
            raise ToolError(str(e)) from e
        client = self.pool.get(address)
        self.selection.touch(address)
        try:
            return action(client)
        except SessionGoneError as e:
            self.pool.discard(address.session_id)
            raise ToolError(self.selection.lost(address, str(e))) from e
        except PluginError as e:
            raise ToolError(surface_plugin_error(e)) from e
        except TransportError as e:
            raise ToolError(str(e)) from e
        finally:
            self.selection.touch(address)
```

Add the server subclass before `build_server`, and use it there:

```python
class PymolServer(MCPServer[Any]):
    """The MCP server, recording the client's name from each tool call before running the tool."""

    def __init__(self, ctx: ToolContext, *args: Any, **kwargs: Any) -> None:  # noqa: ANN401 - MCPServer's own signature
        super().__init__(*args, **kwargs)
        self._ctx = ctx

    async def call_tool(
        self, name: str, arguments: dict[str, Any], context: Context[Any, Any] | None = None
    ) -> CallToolResult | InputRequiredResult:
        """Record the client's name, then call the tool as ``MCPServer`` does."""
        self._ctx.record_client(client_name(context))
        return await super().call_tool(name, arguments, context)
```

and in `build_server` replace the `MCPServer(...)` construction with:

```python
    server = PymolServer(ctx, "pymol", instructions=INSTRUCTIONS, version=__version__)
```

keeping the annotation `server: MCPServer[Any]`. If mypy reports that `call_tool`'s signature is incompatible with the supertype, copy the parameter and return annotations exactly from `MCPServer.call_tool` in `.venv/lib/python3.*/site-packages/mcp/server/mcpserver/server.py`.

- [ ] **Step 6: Show users in the `sessions` command**

In `src/pymol_hyperpowers/cli.py`, add `claims` to the `from pymol_hyperpowers import ...` line (or add `from pymol_hyperpowers import claims`), and replace `print_sessions` with:

```python
def print_sessions() -> int:
    """Print the live sessions, newest first, one per line, with who uses each and their PIDs."""
    sessions = registry.list_sessions()
    if not sessions:
        print(NO_SESSIONS)
    usage = claims.read_users(claims.SERVER_ID)
    for session in sessions:
        users = [] if usage is None else usage.get(session.session_id, [])
        print(describe(session, users, pid=True))
    return 0
```

- [ ] **Step 7: Update the README**

In `README.md`, replace the second and third sentences of line 11 (from "An agent lists the open sessions" to the end of the line) with:

```markdown
An agent lists the open sessions (newest first) with `list_sessions` and picks one with `use_session`; the listing also shows which other agent conversations are using each session. With one session open, tools use it without asking, unless another conversation is already using it, in which case the call asks the agent to call `use_session` to share it or to ask you. With several open and none chosen, a tool call fails with the list and asks the agent to choose or to ask you.
```

Replace line 40 with:

```markdown
`pymol-hyperpowers sessions` prints the sessions the server can see, newest first, with the conversations using each and their process IDs, for checking from a terminal.
```

- [ ] **Step 8: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_tools_claims.py tests/unit/test_tools_session.py tests/unit/test_cli.py -q`
Expected: PASS.

- [ ] **Step 9: Lint, type-check and run the whole default suite**

Run: `uv run ruff format src tests && uv run ruff check src tests && uv run mypy && uv run pytest -q`
Expected: clean, all pass.

- [ ] **Step 10: Commit**

```bash
git add src/pymol_hyperpowers/types.py src/pymol_hyperpowers/tools/session.py src/pymol_hyperpowers/app.py src/pymol_hyperpowers/cli.py README.md tests/unit/test_tools_claims.py tests/unit/test_tools_session.py tests/unit/test_cli.py
git commit -m "Report the conversations using each session and record the MCP client's name"
```

---

### Task 5: Live test: a second server process asks before sharing

**Risk tier:** low — one test-only file whose complete content is in this step; no production code.

**Depends on:** Task 4

**Files:**
- Modify: `tests/live/test_live_sessions.py`

**Interfaces:**
- Consumes: the `pymol-hyperpowers serve` entry point (`.venv/bin/pymol-hyperpowers`), `mcp.Client` with `mcp.client.stdio.StdioServerParameters` (the SDK launches the command and talks MCP over its stdio), `mcp_types.Implementation` (the client's `client_info`), `claims.read_users`, `support.live.HeadlessPymol`, `support.live.wait_for_sessions`, `support.live.pymol_executable`.
- Produces: nothing used by other tasks.

**Mirror:** `tests/live/test_live_sessions.py:1-35`.

Assumption: Claude Code, Codex and Antigravity send `client_info` in their initialize request, validate via `list_sessions` from two real Claude Code conversations on one PyMOL once this branch is installed and the MCP server restarted (the controller does this after the final review; it is not part of this task). This test uses the SDK's client with set names, so it proves the server side only.

Two real MCP server processes, each started by its own SDK client with its own client name, share one headless PyMOL. `StdioServerParameters(env=None)` would pass only a minimal environment, so the test passes `os.environ` (which carries `PYMOL_HP_STATE_DIR` from the `state_dir` fixture).

- [ ] **Step 1: Write the live test**

Add to `tests/live/test_live_sessions.py`, merging these into its imports: `import os`, `import sys`, `import uuid`, `from pathlib import Path`, `import anyio`, `from mcp import Client`, `from mcp.client.stdio import StdioServerParameters`, `from mcp_types import Implementation`, and `claims` in the `from pymol_hyperpowers import ...` line.

```python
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
```

- [ ] **Step 2: Run it against real PyMOL**

Run: `uv run pytest -m live tests/live/test_live_sessions.py -k asks_before_sharing -v`
Expected: PASS. Starting PyMOL may need the Bash sandbox disabled (the base spec's live-test assumption); if no PyMOL is found, set `PYMOL_HP_PYMOL` to the PyMOL executable (on this machine `~/Applications/PyMOL.app/Contents/MacOS/PyMOL`, or check `tests/support/live.py:19` for how it is found). Report a skip or failure with its output; do not mark the task done on a skip.

- [ ] **Step 3: Run the whole live suite and the default suite**

Run: `uv run pytest -m live -q` then `uv run pytest -q`
Expected: both pass.

- [ ] **Step 4: Lint and commit**

Run: `uv run ruff format src tests && uv run ruff check src tests`
Expected: clean.

```bash
git add tests/live/test_live_sessions.py
git commit -m "Add a live test that a second server process asks before sharing the only session"
```
