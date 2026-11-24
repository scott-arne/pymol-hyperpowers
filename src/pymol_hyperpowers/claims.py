"""Usage claims: which agent conversations have selected which PyMOL session.

Each MCP server records the session it has selected in ``claims/<session_id>.<server_id>.json``
beside the session registry, and holds an exclusive ``flock`` on that file for as long as the
selection stands. The owner removes its file before closing the descriptor, so a claim file whose
lock is free belongs to a server that ended without cleaning up, and any reader removes it. See
docs/hyperpowers/specs/2026-11-23-session-usage-claims-design.md.
"""

from __future__ import annotations

import atexit
import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import sys
import threading
import time
import uuid
import weakref
from collections.abc import Callable, Iterator, Sequence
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
        entries = sorted(entry.name for entry in where.iterdir())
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


# This process's server ID; regenerated in a forked child, so read it at call time.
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
        # The claim is advisory, so a closed pipe, a closed file (ValueError) or a missing stderr
        # (None under pythonw, hence AttributeError) must not fail the caller; the attempt is spent.
        try:
            sys.stderr.write(
                f'pymol-hyperpowers: could not record this conversation\'s use of PyMOL session "{label}" '
                f"({error}); other conversations may not see it\n"
            )
            sys.stderr.flush()
        except (OSError, ValueError, AttributeError):
            pass

    def _reset_in_child(self) -> None:
        """In a forked child: start a new one-line budget behind a lock no other thread holds."""
        # The child is a new process with its own budget. The inherited lock may be held by a thread
        # that does not exist in the child, which would block every later warning forever.
        self.printed = False
        self._lock = threading.Lock()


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
    global _fork_lock, SERVER_ID  # noqa: PLW0603 - the inherited lock is held by the parent's forking thread
    for fd in _tracked_fds:
        with contextlib.suppress(OSError):
            os.close(fd)
    _tracked_fds.clear()
    # The child is a separate server: sharing the parent's ID would make their claims one file, so
    # each could replace the other's and readers would hide it. Keepers with an explicit ID keep it.
    inherited_id = SERVER_ID
    SERVER_ID = str(uuid.uuid4())
    for keeper in list(_keepers):
        if keeper.server_id == inherited_id:
            keeper.server_id = SERVER_ID
        keeper._forget_in_child()  # noqa: SLF001 - module-private protocol between the handler and keepers
        keeper._diagnostics._reset_in_child()  # noqa: SLF001 - same protocol; a shared instance is reset twice
    DIAGNOSTICS._reset_in_child()  # noqa: SLF001 - same protocol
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
        self, directory: Path | None = None, server_id: str | None = None, diagnostics: Diagnostics | None = None
    ) -> None:
        self._directory = directory
        self.server_id = SERVER_ID if server_id is None else server_id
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
            with open(fd, "wb", closefd=False) as handle:  # writes through the held descriptor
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
