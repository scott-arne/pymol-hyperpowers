# pyright: reportMissingImports=false
"""pymol-hyperpowers plugin: lets MCP servers drive this PyMOL session.

PyMOL runs this file at startup, from the block that ``pymol-hyperpowers install-plugin``
writes into ~/.pymolrc.py. The plugin claims a scientist's name in the session registry,
listens on an ephemeral loopback port, and serves length-prefixed JSON requests from the
pymol-hyperpowers MCP server.

It must stay one file that uses only the standard library and runs on Python 3.10, the
interpreter PyMOL embeds. The protocol constants and framing functions below copy
pymol_hyperpowers/protocol.py; tests/unit/test_plugin_parity.py keeps the two equal.

Importing it as ``pymol_hyperpowers.plugin`` (the tests, the server's registry code)
never starts a listener; see the autostart block at the end of the file.
"""

from __future__ import annotations

import contextlib
import fcntl
import itertools
import json
import math
import os
import random
import socket
import stat
import struct
import uuid
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, NamedTuple

# ── Versions and wire format ────────────────────────────────────────────────

PLUGIN_VERSION = "0.1.0"
PROTOCOL_VERSION = 1
MAX_FRAME_BYTES = 16 * 1024 * 1024
LENGTH_HEADER = struct.Struct(">I")

# The longest repr() returned for a value that has no JSON form.
REPR_LIMIT = 2000

ATOM_FIELDS = (
    "name",
    "resn",
    "resi",
    "chain",
    "segi",
    "elem",
    "ss",
    "b",
    "q",
    "vdw",
    "partial_charge",
    "formal_charge",
    "index",
    "id",
)

try:
    from pymol import cmd
except ImportError:  # imported by the MCP server or the tests, outside PyMOL
    cmd = None


def env_float(name: str, default: float) -> float:
    """Read a number from the environment.

    :param name: The variable name.
    :param default: Returned when the variable is unset, empty or not a number.
    :returns: The value as a float.
    """
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


# ── Serialisation ───────────────────────────────────────────────────────────


def serialize(value: Any) -> Any:
    """Convert a PyMOL return value into strict JSON types.

    Non-finite floats become ``None`` because strict JSON parsers reject ``NaN``.

    :param value: Anything a ``cmd`` function or agent code returned.
    :returns: ``None``, ``bool``, ``int``, ``float``, ``str``, lists and string-keyed dicts only.
    """
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (list, tuple)):
        return [serialize(item) for item in value]
    if isinstance(value, dict):
        return {str(key): serialize(item) for key, item in value.items()}
    numpy = _maybe_numpy()
    if numpy is not None and isinstance(value, numpy.ndarray):
        return {
            "_kind": "ndarray",
            "shape": list(value.shape),
            "dtype": str(value.dtype),
            "data": serialize(value.tolist()),
        }
    indexed = _maybe_chempy_indexed()
    if indexed is not None and isinstance(value, indexed):
        return {"_kind": "model", "atoms": [_serialize_atom(atom) for atom in value.atom], "n_atoms": len(value.atom)}
    return {"_kind": "repr", "value": repr(value)[:REPR_LIMIT]}


def _serialize_atom(atom: Any) -> dict[str, Any]:
    # Atoms from minimal sources lack some fields, so each is copied only if present.
    out = {field: serialize(getattr(atom, field)) for field in ATOM_FIELDS if hasattr(atom, field)}
    if hasattr(atom, "coord"):
        out["coord"] = serialize(list(atom.coord))
    return out


def _maybe_numpy() -> Any:
    try:
        import numpy as np
    except ImportError:
        return None
    return np


def _maybe_chempy_indexed() -> Any:
    try:
        from chempy.models import Indexed
    except ImportError:
        return None
    return Indexed


# ── Framing (copies pymol_hyperpowers/protocol.py) ──────────────────────────


class FrameTooLargeError(ValueError):
    """A frame's length exceeds ``MAX_FRAME_BYTES``."""

    def __init__(self, size: int) -> None:
        super().__init__(f"frame of {size} bytes exceeds the {MAX_FRAME_BYTES}-byte cap")
        self.size = size


class PeerClosedError(ConnectionError):
    """The other side closed the connection before a whole frame arrived."""


def encode_frame(payload: dict[str, Any]) -> bytes:
    """Encode one frame: the length header, then compact UTF-8 JSON.

    :raises FrameTooLargeError: When the body exceeds ``MAX_FRAME_BYTES``.
    """
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if len(body) > MAX_FRAME_BYTES:
        raise FrameTooLargeError(len(body))
    return LENGTH_HEADER.pack(len(body)) + body


def recv_exactly(sock: socket.socket, n: int) -> bytes:
    """Read exactly ``n`` bytes.

    :raises PeerClosedError: When the connection closes first.
    """
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise PeerClosedError("connection closed mid-frame" if buf else "connection closed")
        buf.extend(chunk)
    return bytes(buf)


def recv_frame(sock: socket.socket) -> dict[str, Any]:
    """Read one frame.

    :raises FrameTooLargeError: When the header announces more than ``MAX_FRAME_BYTES``.
    :raises PeerClosedError: When the connection closes mid-frame.
    :raises ValueError: When the body is not a UTF-8 JSON object.
    """
    (length,) = LENGTH_HEADER.unpack(recv_exactly(sock, LENGTH_HEADER.size))
    if length > MAX_FRAME_BYTES:
        raise FrameTooLargeError(length)
    payload = json.loads(recv_exactly(sock, length).decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("frame payload is not a JSON object")  # noqa: TRY004 - callers expect ValueError
    return payload


def send_frame(sock: socket.socket, payload: dict[str, Any]) -> None:
    """Encode ``payload`` and send it whole."""
    sock.sendall(encode_frame(payload))


# ── Responses ───────────────────────────────────────────────────────────────


def ok_response(value: Any, stdout: str = "") -> dict[str, Any]:
    """A success response; the dispatcher adds ``request_id``."""
    return {"ok": True, "value": value, "stdout": stdout}


def error_response(error_type: str, message: str, traceback_text: str = "", stdout: str = "") -> dict[str, Any]:
    """A failure response; the dispatcher adds ``request_id``."""
    return {
        "ok": False,
        "error": {"type": error_type, "message": message, "traceback": traceback_text},
        "stdout": stdout,
    }


# ── Session registry ────────────────────────────────────────────────────────
# Every change to the sessions directory holds an exclusive flock on sessions/.lock, and
# every removal re-reads its target under that lock: without it, a claim could land between
# a reader's check and its unlink. Reading takes no lock, because a record appears complete,
# created by hard link. The MCP server imports these functions too.

STATE_DIR_ENV = "PYMOL_HP_STATE_DIR"
LOCK_NAME = ".lock"
CLAIM_PREFIX = ".claim-"
CLAIM_SUFFIX = ".tmp"
TEMP_CLAIM_MAX_AGE_S = 60.0

# The fields a record must hold, with their JSON types; anything less is unparsable.
RECORD_FIELDS: dict[str, type] = {
    "name": str,
    "session_id": str,
    "token": str,
    "host": str,
    "port": int,
    "pid": int,
    "started_at": str,
    "protocol": int,
}

# Mostly crystallographers, structural biologists and chemists. Unique ignoring case,
# because use_session matches names case-insensitively.
SCIENTIST_NAMES: tuple[str, ...] = (
    "Franklin", "Pauling", "Perutz", "Hodgkin", "Lonsdale", "Yonath", "Ramachandran", "Kendrew",
    "Bragg", "Laue", "Crick", "Wilkins", "Klug", "Henderson", "Dubochet", "Kornberg",
    "Steitz", "Ramakrishnan", "Huber", "Deisenhofer", "Kabsch", "Rossmann", "Richardson", "Levitt",
    "Karplus", "Warshel", "Anfinsen", "Sanger", "Corey", "Branson", "Bernal", "Astbury",
    "Phillips", "Fersht", "Hendrickson", "Lipscomb", "Hauptman", "Karle", "Ewald", "Patterson",
    "Harker", "Sayre", "Debye", "Scherrer", "Bijvoet", "Hoppe", "Brunger", "Terwilliger",
    "Emsley", "Cowtan", "Sheldrick", "Wlodawer", "Moult", "Jumper", "Lehn", "Pedersen",
    "Sharpless", "Bertozzi", "Meldal", "Curie", "Woodward", "Fukui", "Mulliken", "Langmuir",
    "Hinshelwood", "Polanyi", "Eyring", "Onsager", "Kohn", "Pople", "Zewail", "Mullis",
    "Doudna", "Charpentier", "Ochoa", "Chargaff", "Avery", "Hershey", "Meselson", "Nirenberg",
    "Khorana", "Holley", "Brenner", "Monod", "Boyer", "Skou", "Agre", "MacKinnon",
    "Lefkowitz", "Kobilka", "Stoddart", "Feringa", "Sauvage", "Betzig", "Moerner", "Shechtman",
    "Shimomura", "Tsien", "Grubbs", "Wuthrich",
)  # fmt: skip


def state_dir() -> Path:
    """The parent of ``sessions/``.

    :returns: ``$PYMOL_HP_STATE_DIR``, else ``$XDG_STATE_HOME/pymol-hyperpowers``, else
        ``~/.local/state/pymol-hyperpowers``.
    """
    override = os.environ.get(STATE_DIR_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_STATE_HOME", "").strip()
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "state"
    return base / "pymol-hyperpowers"


def sessions_dir() -> Path:
    """The registry directory, ``state_dir() / "sessions"``."""
    return state_dir() / "sessions"


def ensure_sessions_dir(directory: Path) -> None:
    """Create ``directory`` and its parents, and make it private (mode 0700).

    :raises OSError: When it cannot be created.
    """
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.chmod(0o700)


@contextlib.contextmanager
def registry_lock(directory: Path) -> Iterator[None]:
    """Hold the exclusive registry lock. The operating system releases it if the holder dies.

    Separate ``open`` calls get separate locks, so this also excludes other threads.
    """
    fd = os.open(directory / LOCK_NAME, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)  # closing the descriptor releases the lock


class FileSnapshot(NamedTuple):
    """What identifies one version of a file that has no session ID to check."""

    dev: int
    ino: int
    size: int
    mtime_ns: int


class RegistryEntry(NamedTuple):
    """One ``*.json`` file in the registry as it was read."""

    path: Path
    snapshot: FileSnapshot
    record: dict[str, Any] | None  # None when the file is unreadable or unparsable


def _snapshot(st: os.stat_result) -> FileSnapshot:
    return FileSnapshot(st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)


def parse_record(data: bytes) -> dict[str, Any] | None:
    """Parse a session record.

    :returns: The record, or None when it is not UTF-8 JSON or lacks a field in ``RECORD_FIELDS``.
    """
    try:
        record = json.loads(data.decode("utf-8"))
    except ValueError:  # UnicodeDecodeError and JSONDecodeError are both ValueErrors
        return None
    if not isinstance(record, dict):
        return None
    for key, kind in RECORD_FIELDS.items():
        value = record.get(key)
        if not isinstance(value, kind) or isinstance(value, bool):
            return None
    return record


def read_entry(path: Path) -> RegistryEntry | None:
    """Read one registry file; its snapshot and contents come from the same open file.

    :returns: The entry, or None when the file does not exist.
    """
    try:
        # O_NONBLOCK prevents FIFOs from blocking on open; the S_ISREG check below rejects them as unparsable.
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError:
        # Unreadable: still an entry, judged stale and removed by its snapshot.
        try:
            return RegistryEntry(path, _snapshot(path.stat()), None)
        except OSError:
            return None
    try:
        st = os.fstat(fd)
    except OSError:
        # Cannot stat the open file: treat as nonexistent.
        os.close(fd)
        return None
    # Non-regular files are unreadable and therefore unparsable.
    if not stat.S_ISREG(st.st_mode):
        os.close(fd)
        return RegistryEntry(path, _snapshot(st), None)
    try:
        chunks = []
        while chunk := os.read(fd, 65536):
            chunks.append(chunk)
    except OSError:
        # Read errors make the entry unparsable but stale (by its snapshot).
        return RegistryEntry(path, _snapshot(st), None)
    finally:
        os.close(fd)
    return RegistryEntry(path, _snapshot(st), parse_record(b"".join(chunks)))


def record_path(directory: Path, name: str) -> Path:
    """The file that holds the session named ``name``."""
    return directory / f"{name}.json"


def remove_if_owned_locked(path: Path, *, session_id: str | None = None, snapshot: FileSnapshot | None = None) -> bool:
    """Remove ``path`` only if it is still the file the caller means. The caller holds the registry lock.

    :param session_id: For a parsable record: remove only if it holds this session ID.
    :param snapshot: For an unparsable file: remove only if it still has this snapshot.
    :returns: True if the file was removed, False if it could not be removed or was not owned.
    :raises ValueError: Unless exactly one of ``session_id`` and ``snapshot`` is given.
    """
    if (session_id is None) == (snapshot is None):
        raise ValueError("pass exactly one of session_id and snapshot")
    entry = read_entry(path)
    if entry is None:
        return False
    if session_id is not None:
        owned = entry.record is not None and entry.record["session_id"] == session_id
    else:
        owned = entry.snapshot == snapshot
    if not owned:
        return False
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    except OSError:
        return False
    return True


def try_claim_locked(directory: Path, name: str, record: dict[str, Any]) -> bool:
    """Claim ``name`` by hard-linking a complete record into place. The caller holds the registry lock.

    :param record: The session record; its ``name`` field is set to ``name``.
    :returns: True if the name was free and now holds this record; False if a file already holds it.
    :raises OSError: When the directory cannot be written or does not support hard links.
    """
    data = (json.dumps({**record, "name": name}, indent=2) + "\n").encode("utf-8")
    temp = directory / f"{CLAIM_PREFIX}{uuid.uuid4().hex}{CLAIM_SUFFIX}"
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        record_path(directory, name).hardlink_to(temp)
    except FileExistsError:
        return False
    finally:
        with contextlib.suppress(FileNotFoundError):
            temp.unlink()
    return True


def candidate_names(names: Sequence[str], rng: random.Random) -> Iterator[str]:
    """Yield ``names`` in random order, then ``Name-2``, ``Name-3`` and so on, without end."""
    order = list(names)
    rng.shuffle(order)
    yield from order
    for suffix in itertools.count(2):
        for name in order:
            yield f"{name}-{suffix}"


def claim_name(
    directory: Path,
    record: dict[str, Any],
    names: Sequence[str] = SCIENTIST_NAMES,
    rng: random.Random | None = None,
) -> str:
    """Claim the first free candidate name for ``record``.

    :param directory: The sessions directory; created if missing.
    :param record: The session record without its name.
    :param names: Base names to draw from.
    :param rng: Shuffles the names; defaults to ``random.SystemRandom()``.
    :returns: The claimed name.
    :raises ValueError: When ``names`` is empty.
    :raises OSError: When the directory cannot be created or written.
    """
    if not names:
        raise ValueError("names must not be empty")
    ensure_sessions_dir(directory)
    chooser = rng if rng is not None else random.SystemRandom()
    with registry_lock(directory):
        for name in candidate_names(names, chooser):
            if try_claim_locked(directory, name, record):
                return name
    raise RuntimeError("candidate_names ended")  # it yields without end


def remove_own_record(directory: Path, name: str, session_id: str) -> bool:
    """Remove this session's record, leaving a file another session now owns in place.

    :returns: True if a file was removed.
    """
    if not directory.is_dir():
        return False
    with registry_lock(directory):
        return remove_if_owned_locked(record_path(directory, name), session_id=session_id)


def check_own_record(directory: Path, name: str, session_id: str) -> str:
    """Report whether ``name``'s file still belongs to this session.

    :returns: ``"ok"``, ``"missing"`` (no file), or ``"taken"`` (another record, or unparsable).
    """
    entry = read_entry(record_path(directory, name))
    if entry is None:
        return "missing"
    if entry.record is not None and entry.record["session_id"] == session_id:
        return "ok"
    return "taken"


def is_claim_file(path: Path) -> bool:
    """True for a claim's temporary file, ``.claim-<hex>.tmp``."""
    return path.name.startswith(CLAIM_PREFIX) and path.name.endswith(CLAIM_SUFFIX)


def remove_old_claim_locked(path: Path, now: float, max_age: float = TEMP_CLAIM_MAX_AGE_S) -> bool:
    """Remove a claim's temporary file left behind by a crash. The caller holds the registry lock.

    :param now: The current time, as ``time.time()``.
    :returns: True if the file was older than ``max_age`` seconds and was removed.
    """
    try:
        age = now - path.stat().st_mtime
    except FileNotFoundError:
        return False
    if age <= max_age:
        return False
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True
