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
