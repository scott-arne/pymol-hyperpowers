"""Read, confirm, prune and sort the PyMOL sessions in the registry directory."""

from __future__ import annotations

import datetime as dt
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from pymol_hyperpowers import plugin
from pymol_hyperpowers.client import (
    HELLO_TIMEOUT_S,
    HelloTimeoutError,
    PluginError,
    SessionAddress,
    SessionGoneError,
    TransportError,
    hello,
)
from pymol_hyperpowers.protocol import PROTOCOL_VERSION

MAX_PARALLEL_HELLOS = 16


@dataclass(frozen=True)
class LiveSession:
    """A session that answered its ``hello``, or that has not exited though its ``hello`` failed.

    ``busy`` means PyMOL is occupied: the plugin said so, or ``hello`` timed out. ``reachable`` is
    False when ``hello`` failed for another reason, which ``unreachable_reason`` gives.
    ``version_note`` is set when the session's plugin version differs from this server's, and
    says which of the two to restart.
    """

    address: SessionAddress
    started_at: str
    objects: list[str] | None  # None when busy or unreachable
    busy: bool
    reachable: bool
    unreachable_reason: str | None
    compatible: bool
    incompatible_reason: str | None
    pymol_version: str
    plugin_version: str
    version_note: str | None = None

    @property
    def name(self) -> str:
        """The session's scientist name."""
        return self.address.name

    @property
    def session_id(self) -> str:
        """The session's ID."""
        return self.address.session_id


def incompatibility(protocol: object) -> str | None:
    """Why a plugin speaking ``protocol`` cannot be used, or None when it can."""
    if protocol == PROTOCOL_VERSION:
        return None
    mismatch = f"plugin speaks protocol {protocol}, this server speaks {PROTOCOL_VERSION}"
    if isinstance(protocol, int) and protocol > PROTOCOL_VERSION:
        # PyMOL started after an update that this server, started earlier, predates.
        return f"{mismatch}; restart the agent session so it loads the installed server"
    return f"{mismatch}; restart PyMOL so it loads the installed plugin"


def _version_key(version: str) -> tuple[int, ...] | None:
    try:
        return tuple(int(part) for part in version.split("."))
    except ValueError:
        return None


def version_note(plugin_version: str, server_version: str = plugin.PLUGIN_VERSION) -> str | None:
    """Which side to restart when a session's plugin version differs from this server's, or None.

    The server's version is the plugin module it loaded at startup, which an editable install reads
    from the checkout; the package metadata would keep the version from install time. A version
    that cannot be read counts as older.
    """
    if plugin_version == server_version:
        return None
    theirs, ours = _version_key(plugin_version), _version_key(server_version)
    if theirs is not None and ours is not None and theirs > ours:
        return (
            f"runs plugin {plugin_version}, newer than this server's {server_version}; "
            "restart the agent session to load the newer server"
        )
    return (
        f"runs plugin {plugin_version}, older than this server's {server_version}; "
        "restart PyMOL to load the newer plugin"
    )


def read_entries(directory: Path) -> tuple[list[plugin.RegistryEntry], list[Path]]:
    """Every ``*.json`` entry in ``directory``, and every claim's temporary file. No lock: records appear whole."""
    try:
        paths = sorted(directory.iterdir())
    except OSError:
        return [], []
    entries: list[plugin.RegistryEntry] = []
    claims: list[Path] = []
    for path in paths:
        if plugin.is_claim_file(path):
            claims.append(path)
        elif path.suffix == ".json":
            entry = plugin.read_entry(path)
            if entry is not None:
                entries.append(entry)
    return entries, claims


def confirm(entry: plugin.RegistryEntry, timeout: float) -> LiveSession | None:
    """Judge one entry.

    :returns: The live session, or None when the entry is stale: unparsable, its session ended
        (``plugin.session_exited``), its connection refused, its token rejected, or its reply
        naming another session ID.
    """
    record = entry.record
    if record is None or plugin.session_exited(entry):
        return None
    address = SessionAddress.from_record(record)
    started_at = str(record["started_at"])
    try:
        reply = hello(address, timeout)
    except SessionGoneError:
        return None
    except (TransportError, PluginError) as e:
        # The session has not exited (its lock is held, or for an older plugin its PID runs), so
        # the file is kept. A timeout means PyMOL is occupied (a long ray trace,
        # say); any other failure, such as a sandbox forbidding loopback connections, is reported
        # as it is, because calling the session busy would send the user to look at PyMOL.
        timed_out = isinstance(e, HelloTimeoutError)
        reason = incompatibility(record["protocol"])
        recorded_version = str(record.get("plugin_version") or "unknown")
        return LiveSession(
            address,
            started_at,
            objects=None,
            busy=timed_out,
            reachable=timed_out,
            unreachable_reason=None if timed_out else str(e.__cause__ or e),
            compatible=reason is None,
            incompatible_reason=reason,
            pymol_version=str(record.get("pymol_version") or "unknown"),
            plugin_version=recorded_version,
            version_note=version_note(recorded_version),
        )
    if reply.get("session_id") != record["session_id"]:
        return None
    reason = incompatibility(reply.get("protocol"))
    objects = reply.get("objects")
    names = [str(name) for name in objects] if isinstance(objects, list) else None
    reported_version = str(reply.get("plugin_version") or record.get("plugin_version") or "unknown")
    return LiveSession(
        address,
        started_at,
        objects=names,
        busy=names is None or bool(reply.get("busy")),
        reachable=True,
        unreachable_reason=None,
        compatible=reason is None,
        incompatible_reason=reason,
        pymol_version=str(reply.get("pymol_version") or record.get("pymol_version") or "unknown"),
        plugin_version=reported_version,
        version_note=version_note(reported_version),
    )


def prune(
    directory: Path, stale: Sequence[plugin.RegistryEntry], claims: Sequence[Path], now: float | None = None
) -> None:
    """Remove stale entries and old claim files, under one registry lock and the ownership rule.

    An entry is removed only if, under the lock, it still holds the session ID read earlier (or,
    unparsable, still has the same stat snapshot); a file replaced meanwhile survives.
    """
    if not stale and not claims:
        return
    moment = time.time() if now is None else now
    try:
        with plugin.registry_lock(directory):
            for entry in stale:
                if entry.record is not None:
                    plugin.remove_if_owned_locked(entry.path, session_id=entry.record["session_id"])
                else:
                    plugin.remove_if_owned_locked(entry.path, snapshot=entry.snapshot)
            for claim in claims:
                plugin.remove_old_claim_locked(claim, moment)
    except OSError:
        pass  # a registry this server cannot write still lists


def started_key(started_at: str) -> dt.datetime:
    """``started_at`` parsed for sorting; an unreadable time sorts as the oldest."""
    try:
        moment = dt.datetime.fromisoformat(started_at)
    except ValueError:
        return dt.datetime.min.replace(tzinfo=dt.UTC)
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=dt.UTC)


def list_sessions(directory: Path | None = None, timeout: float = HELLO_TIMEOUT_S) -> list[LiveSession]:
    """The live sessions, newest first, pruning stale entries on the way.

    :param directory: The sessions directory; defaults to ``plugin.sessions_dir()``.
    :param timeout: How long each ``hello`` waits. Hellos run concurrently.
    """
    where = plugin.sessions_dir() if directory is None else directory
    entries, claims = read_entries(where)
    verdicts: list[LiveSession | None] = []
    if entries:
        with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL_HELLOS, len(entries))) as pool:
            verdicts = list(pool.map(lambda entry: confirm(entry, timeout), entries))
    stale = [entry for entry, verdict in zip(entries, verdicts, strict=True) if verdict is None]
    prune(where, stale, claims)
    live = [verdict for verdict in verdicts if verdict is not None]
    return sorted(live, key=lambda session: started_key(session.started_at), reverse=True)
