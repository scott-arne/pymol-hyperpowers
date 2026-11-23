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

import atexit
import contextlib
import datetime as dt
import fcntl
import hmac
import io
import itertools
import json
import keyword
import math
import os
import random
import re
import secrets
import socket
import stat
import struct
import sys
import tempfile
import threading
import time
import traceback
import uuid
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import IO, Any, ClassVar, NamedTuple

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
# Set in records whose session holds a lock on the record file for its lifetime; see session_exited.
LOCK_FIELD = "holds_lock"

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


def try_claim_locked(directory: Path, name: str, record: dict[str, Any]) -> int | None:
    """Claim ``name`` by hard-linking a complete, locked record into place. The caller holds the registry lock.

    The record carries ``holds_lock`` and is locked before it is linked, so no one ever sees it
    unlocked while its session lives; see ``session_exited``.

    :param record: The session record; its ``name`` field is set to ``name``.
    :returns: The descriptor that holds the record's lock, to keep open for the session's lifetime;
        or None when a file already holds ``name``.
    :raises OSError: When the directory cannot be written or does not support hard links.
    """
    data = (json.dumps({**record, "name": name, LOCK_FIELD: True}, indent=2) + "\n").encode("utf-8")
    temp = directory / f"{CLAIM_PREFIX}{uuid.uuid4().hex}{CLAIM_SUFFIX}"
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    _RECORD_LOCK_FDS.add(fd)
    try:
        with open(fd, "wb", closefd=False) as handle:
            handle.write(data)
        fcntl.flock(fd, fcntl.LOCK_EX)
        record_path(directory, name).hardlink_to(temp)
    except FileExistsError:
        release_record_lock(fd)
        return None
    except BaseException:
        release_record_lock(fd)
        raise
    finally:
        with contextlib.suppress(FileNotFoundError):
            temp.unlink()
    return fd


def release_record_lock(fd: int) -> None:
    """Close ``fd``, a descriptor ``try_claim_locked`` returned, releasing its record's lock."""
    _RECORD_LOCK_FDS.discard(fd)
    os.close(fd)


# Descriptors that hold or are about to hold a record's lock in this process. A child forked
# without exec shares their locks, and would keep a session that quit looking alive for as long
# as the child runs, so the child closes its copies; the parent's locks are unaffected. Exec'd
# children never see them: Python opens descriptors close-on-exec. C code that calls fork()
# directly skips this handler.
_RECORD_LOCK_FDS: set[int] = set()


def _close_record_locks_in_child() -> None:
    for fd in _RECORD_LOCK_FDS:
        with contextlib.suppress(OSError):
            os.close(fd)
    _RECORD_LOCK_FDS.clear()


os.register_at_fork(after_in_child=_close_record_locks_in_child)


class Claim(NamedTuple):
    """A claimed name and the descriptor that holds its record's lock."""

    name: str
    fd: int


def pid_running(pid: int) -> bool:
    """True if a process with ``pid`` exists."""
    if pid <= 0:
        return False  # os.kill(0, ...) would signal this process group
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # it exists, under another user
    except OverflowError:
        return False  # a PID beyond the platform's PID type cannot belong to a process
    return True


def lock_free(path: Path) -> bool:
    """True when no one holds a lock on ``path``; False when someone does or it cannot be opened."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return False
    try:
        # Shared, so two checkers probing at once do not mistake each other for the owner.
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except OSError:
        return False
    finally:
        os.close(fd)  # also releases the probe's lock
    return True


def session_exited(entry: RegistryEntry) -> bool:
    """True when the session that wrote this record has certainly ended; False for an unparsable entry.

    A record with ``holds_lock`` ended when its lock is free: the kernel releases the lock however
    the owner dies, and a process that reused the PID cannot hold it. A record without the field
    comes from a plugin that holds no lock, and ended when its PID is not running.
    """
    record = entry.record
    if record is None:
        return False
    if record.get(LOCK_FIELD) is True:
        return lock_free(entry.path)
    return not pid_running(record["pid"])


def remove_leftovers_locked(directory: Path, now: float | None = None) -> None:
    """Remove the records of ended sessions and old claim files. The caller holds the registry lock.

    PyMOL's ``quit`` exits from C without running ``atexit`` handlers, so a session that quit
    leaves its record behind, and one killed mid-claim leaves its claim file. Removing those here
    keeps them from piling up while no agent lists sessions (the server prunes when it lists).
    Unparsable files and unreachable sessions are left to the server's fuller check.
    """
    moment = time.time() if now is None else now
    for path in directory.iterdir():
        if is_claim_file(path):
            remove_old_claim_locked(path, moment)
        elif path.suffix == ".json":
            entry = read_entry(path)
            if entry is not None and entry.record is not None and session_exited(entry):
                remove_if_owned_locked(path, session_id=entry.record["session_id"])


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
) -> Claim:
    """Claim the first free candidate name for ``record``, first removing what ended sessions left.

    :param directory: The sessions directory; created if missing.
    :param record: The session record without its name.
    :param names: Base names to draw from.
    :param rng: Shuffles the names; defaults to ``random.SystemRandom()``.
    :returns: The claimed name and the descriptor holding its record's lock.
    :raises ValueError: When ``names`` is empty.
    :raises OSError: When the directory cannot be created or written.
    """
    if not names:
        raise ValueError("names must not be empty")
    ensure_sessions_dir(directory)
    chooser = rng if rng is not None else random.SystemRandom()
    with registry_lock(directory):
        remove_leftovers_locked(directory)
        for name in candidate_names(names, chooser):
            fd = try_claim_locked(directory, name, record)
            if fd is not None:
                return Claim(name, fd)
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


# ── Captured output ─────────────────────────────────────────────────────────
# Adapted from MCPymol's _truncate, _Tap and _OutputCapture (see the spec's References).

DEFAULT_MAX_OUTPUT_CHARS = 8000


def max_output_chars() -> int:
    """``PYMOL_HP_MAX_OUTPUT_CHARS``, default 8000: how much output one request keeps."""
    return int(env_float("PYMOL_HP_MAX_OUTPUT_CHARS", DEFAULT_MAX_OUTPUT_CHARS))


def truncate(text: str, limit: int | None = None) -> str:
    """Cut ``text`` to about ``limit`` characters, keeping its first and last halves.

    :param limit: Defaults to ``max_output_chars()``.
    :returns: ``text`` unchanged when short enough; otherwise its head, a count of what was
        omitted, and its tail.
    """
    limit = max_output_chars() if limit is None else limit
    if len(text) <= limit:
        return text
    keep = max(limit, 0) // 2
    middle = text[keep : len(text) - keep]
    lines = middle.count("\n")
    omitted = f"{lines} lines" if lines else f"{len(middle)} characters"
    return f"{text[:keep]}\n... [{omitted} omitted] ...\n{text[len(text) - keep :]}"


def _write_fd(fd: int, data: bytes) -> None:
    """Write all of ``data``; a short write is legal on a pipe."""
    view = memoryview(data)
    while view:
        try:
            written = os.write(fd, view)
        except OSError:
            return
        view = view[written:]


class _Tap(io.StringIO):
    """Stands in for sys.stdout or sys.stderr during a capture, recording which stream each write was for."""

    def __init__(self, record: list[tuple[str, str]], stream_name: str, original: IO[str]) -> None:
        super().__init__()
        self._record = record
        self._stream_name = stream_name
        self._original = original

    def write(self, s: str) -> int:
        self._record.append((self._stream_name, s))
        return len(s)

    # Code that asks for a file descriptor or an encoding (subprocess, faulthandler) gets the
    # real stream's; fd 1 points at the spool meanwhile, so what is written there is caught.
    def fileno(self) -> int:
        return self._original.fileno()

    @property
    def encoding(self) -> str:  # type: ignore[override]
        return getattr(self._original, "encoding", None) or "utf-8"

    def isatty(self) -> bool:
        return False


class OutputCapture:
    """Capture what PyMOL prints while a command runs, then replay it so the console still shows it.

    Python-level text is caught by swapping ``sys.stdout`` and ``sys.stderr``. PyMOL's C-level
    feedback bypasses Python, so file descriptor 1 points at a spool file meanwhile. One spool
    is reused, because creating a temporary file per capture cost about 1.5 ms; a capture
    nested inside another gets its own. Where fd 1 cannot be duplicated, only Python-level
    text is caught. The spool and its lock are reached through ``type(self)``, so a re-run of
    this file during a capture cannot hand the capture another class's lock.
    """

    _spool: ClassVar[IO[bytes] | None] = None
    _spool_lock: ClassVar[threading.Lock] = threading.Lock()

    def __init__(self) -> None:
        self.c_text = ""
        self.python_text = ""
        self._record: list[tuple[str, str]] = []
        self._streams: dict[str, IO[str]] = {}
        self._saved_fd: int | None = None
        self._spool_file: IO[bytes] | None = None
        self._owns_spool = False

    def __enter__(self) -> OutputCapture:  # noqa: PYI034 - typing.Self needs Python 3.11
        self._streams = {"stdout": sys.stdout, "stderr": sys.stderr}
        # Text already buffered (an echoed command line) belongs before the output it introduces.
        for stream in self._streams.values():
            with contextlib.suppress(Exception):
                stream.flush()
        self._start_fd_capture()
        sys.stdout = _Tap(self._record, "stdout", self._streams["stdout"])
        sys.stderr = _Tap(self._record, "stderr", self._streams["stderr"])
        return self

    def _start_fd_capture(self) -> None:
        cls = type(self)
        try:
            # Duplicate first: if fd 1 were closed, dup2 below would create it pointing at the spool.
            saved = os.dup(1)
        except OSError:
            return
        spool: IO[bytes] | None = None
        try:
            if cls._spool_lock.acquire(blocking=False):
                self._owns_spool = True
                if cls._spool is None:
                    cls._spool = tempfile.TemporaryFile()  # noqa: SIM115 - lives as long as PyMOL
                spool = cls._spool
            else:
                spool = tempfile.TemporaryFile()  # noqa: SIM115 - closed in _release_spool
            fd = spool.fileno()
            os.ftruncate(fd, 0)
            os.lseek(fd, 0, os.SEEK_SET)
            os.dup2(fd, 1)
        except OSError:
            os.close(saved)
            self._spool_file = spool
            self._release_spool()
            return
        self._saved_fd = saved
        self._spool_file = spool

    def _release_spool(self) -> None:
        if self._owns_spool:
            self._owns_spool = False
            type(self)._spool_lock.release()
        elif self._spool_file is not None:
            with contextlib.suppress(OSError):
                self._spool_file.close()
        self._spool_file = None

    def _read_spool(self) -> bytes:
        if self._spool_file is None:
            return b""
        fd = self._spool_file.fileno()
        chunks = []
        with contextlib.suppress(OSError):
            os.lseek(fd, 0, os.SEEK_SET)
            while chunk := os.read(fd, 65536):
                chunks.append(chunk)
        return b"".join(chunks)

    def __exit__(self, *exc_info: object) -> None:
        sys.stdout, sys.stderr = self._streams["stdout"], self._streams["stderr"]
        raw = b""
        if self._saved_fd is not None:
            try:
                os.dup2(self._saved_fd, 1)
            finally:
                os.close(self._saved_fd)
                self._saved_fd = None
            raw = self._read_spool()
            self._release_spool()
            if raw:
                _write_fd(1, raw)
        self.c_text = raw.decode("utf-8", "replace")
        self.python_text = "".join(text for _, text in self._record)
        self._replay()

    def _replay(self) -> None:
        """Write the captured Python-level text to the streams it was meant for."""
        merged: list[list[str]] = []
        for name, text in self._record:
            if merged and merged[-1][0] == name:
                merged[-1][1] += text
            else:
                merged.append([name, text])
        for name, text in merged:
            stream = self._streams[name]
            with contextlib.suppress(Exception):
                stream.write(text)
                # Per chunk: a block-buffered stdout would otherwise land after the stderr that followed it.
                stream.flush()

    @property
    def text(self) -> str:
        """Everything captured: C-level text, then Python-level text."""
        return self.c_text + self.python_text


def run_capturing(thunk: Callable[[], Any]) -> dict[str, Any]:
    """Run ``thunk`` with its output captured.

    :returns: An ok response with the serialised value, or an error response carrying the
        exception's type, message and traceback; both carry the captured output as ``stdout``.
    """
    failure: tuple[str, str, str] | None = None
    value: Any = None
    with OutputCapture() as captured:
        try:
            value = thunk()
        except Exception as e:
            failure = (type(e).__name__, str(e).strip() or repr(e), traceback.format_exc())
    stdout = truncate(captured.text)
    if failure is not None:
        return error_response(*failure, stdout=stdout)
    return ok_response(serialize(value), stdout)


# ── Typed operations: call and iterate ──────────────────────────────────────

ITERATE_ROW_LIMIT = 200_000
IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z_0-9]*$")

# PyMOL 3.1 takes its whole process down when these get a selection it cannot resolve
# (SIGABRT in ExecutiveRMS for rms, rms_cur and fit; SIGSEGV in CmdIntraFit for intra_rms and
# intra_rms_cur; found by MCPymol). The parameters named here are checked before the call.
CRASHES_ON_UNRESOLVED_SELECTION: dict[str, tuple[str, ...]] = {
    "rms": ("mobile", "target"),
    "rms_cur": ("mobile", "target"),
    "fit": ("mobile", "target"),
    "intra_rms": ("selection",),
    "intra_rms_cur": ("selection",),
}


def refuse_crashing_selection(fn: str, args: list[Any], kwargs: dict[str, Any]) -> dict[str, Any] | None:
    """Check the selections of a call that crashes PyMOL when one does not resolve.

    :returns: An ``InvalidSelection`` error response to send instead of running ``fn``, or None to run it.
    """
    params = CRASHES_ON_UNRESOLVED_SELECTION.get(fn)
    if params is None:
        return None
    for position, name in enumerate(params):
        selection = args[position] if position < len(args) else kwargs.get(name)
        if selection is None:
            continue  # PyMOL's own default, which resolves
        try:
            atoms = cmd.count_atoms(str(selection))
        except Exception as e:
            return error_response(
                "InvalidSelection",
                f"{fn} was not run: the {name} selection {selection!r} is not valid ({str(e).strip()}). "
                "It is checked first because PyMOL crashes on an invalid selection here.",
            )
        if atoms == 0:
            # Does not crash, but answers with a meaningless number, such as an RMSD of 1.4e-45.
            return error_response(
                "InvalidSelection", f"{fn} was not run: the {name} selection {selection!r} matches no atoms."
            )
    return None


def handle_call(request: dict[str, Any]) -> dict[str, Any]:
    """Run one public ``cmd`` function: ``{"fn", "args", "kwargs"}``.

    Only a single public attribute of ``cmd`` resolves (no leading underscore, no dotted
    path), which keeps ``call`` to the PyMOL API; arbitrary code goes through ``exec``.
    """
    fn = request.get("fn")
    args = request.get("args", [])
    kwargs = request.get("kwargs", {})
    if not isinstance(fn, str) or not IDENTIFIER_RE.match(fn) or fn.startswith("_"):
        return error_response("BadRequest", f"fn must name one public attribute of cmd, got {fn!r}")
    if not isinstance(args, list):
        return error_response("BadRequest", "args must be a list")
    if not isinstance(kwargs, dict) or not all(isinstance(key, str) for key in kwargs):
        return error_response("BadRequest", "kwargs must be an object with string keys")
    target = getattr(cmd, fn, None)
    if target is None or not callable(target):
        return error_response("AttributeError", f"cmd has no callable attribute {fn!r}")
    if fn in CRASHES_ON_UNRESOLVED_SELECTION:
        with cmd.lock_api:
            refusal = refuse_crashing_selection(fn, args, kwargs)
            if refusal is not None:
                return refusal
            return run_capturing(lambda: target(*args, **kwargs))
    refusal = refuse_crashing_selection(fn, args, kwargs)
    if refusal is not None:
        return refusal
    return run_capturing(lambda: target(*args, **kwargs))


def handle_iterate(request: dict[str, Any]) -> dict[str, Any]:
    """Collect atom properties: ``{"selection", "properties", "state"}``.

    :returns: An ok response whose value is one dict per atom, or ``IterateOverflow`` past
        ``ITERATE_ROW_LIMIT`` rows.
    """
    selection = request.get("selection")
    properties = request.get("properties")
    state = request.get("state")
    if not isinstance(selection, str):
        return error_response("BadRequest", "selection must be a string")
    if not isinstance(properties, list) or not properties:
        return error_response("BadRequest", "properties must be a non-empty list of names")
    for prop in properties:
        if not isinstance(prop, str) or not IDENTIFIER_RE.match(prop):
            return error_response("BadRequest", f"invalid property name: {prop!r}")
        if prop.startswith("_") or keyword.iskeyword(prop):
            return error_response("BadRequest", f"invalid property name: {prop!r}")
    if not isinstance(state, int) or isinstance(state, bool):
        return error_response("BadRequest", "state must be an integer")
    payload = "{" + ", ".join(f'"{prop}": {prop}' for prop in properties) + "}"
    # Rows past the cap leave one marker in a set, so memory stays bounded however many atoms follow.
    expression = f"(_acc.append({payload}) if _len(_acc) < {ITERATE_ROW_LIMIT} else _overflow.add(1))"
    space: dict[str, Any] = {
        "_acc": [],
        "_overflow": set(),
        "__builtins__": {},
        "_len": len,
    }
    result = run_capturing(lambda: cmd.iterate_state(state, selection, expression, space=space))
    if not result["ok"]:
        return result
    if space["_overflow"]:
        return error_response(
            "IterateOverflow",
            f"iterate produced more than {ITERATE_ROW_LIMIT} rows; narrow the selection",
            stdout=result["stdout"],
        )
    return ok_response([serialize(row) for row in space["_acc"]], result["stdout"])


# ── Running work on PyMOL's main thread ─────────────────────────────────────
# Adapted from MCPymol's _MainThreadJob, _queue_job and _on_main_thread. cmd.do from the
# connection thread only queues a line and returns before it runs, so its errors never reach
# the agent, and Qt-touching commands crash PyMOL off the main thread. Instead the job is
# stored on the cmd module and one line, cmd._pymol_hp_run_job('<token>'), goes through
# PyMOL's command queue. PyMOL neither echoes nor logs a "cmd._" line; it runs it on the
# main thread under the API lock, where the job sets the events this thread waits on.

JOBS_ATTR = "_pymol_hp_jobs"
RUNNER_ATTR = "_pymol_hp_run_job"
DEFAULT_MAIN_THREAD_START_TIMEOUT_S = 120.0
CALL_SOON_TIMEOUT_S = 5.0


class MainThreadTimeoutError(Exception):
    """The main thread did not start a job in time; the job will never run."""


def main_thread_start_timeout() -> float:
    """``PYMOL_HP_MAIN_THREAD_START_TIMEOUT``, default 120 s."""
    return env_float("PYMOL_HP_MAIN_THREAD_START_TIMEOUT", DEFAULT_MAIN_THREAD_START_TIMEOUT_S)


class _MainThreadJob:
    """One piece of work for PyMOL's main thread, as the waiting thread sees it."""

    def __init__(self, func: Callable[[], Any]) -> None:
        self._func = func
        self._lock = threading.Lock()
        self.started = threading.Event()
        self.done = threading.Event()
        self.cancelled = False
        self.value: Any = None
        self.error: BaseException | None = None

    def run(self) -> None:
        """Called on the main thread. A cancelled job does nothing: its caller already said nothing ran."""
        with self._lock:
            if self.cancelled:
                return
            self.started.set()
        try:
            self.value = self._func()
        except BaseException as e:  # handed to the waiting thread, which decides what to raise
            self.error = e
        finally:
            self.done.set()

    def cancel_unless_started(self) -> bool:
        """Cancel the job if the main thread has not picked it up.

        :returns: True if cancelled.
        """
        with self._lock:
            if self.started.is_set():
                return False
            self.cancelled = True
            return True


def _job_registry() -> dict[str, _MainThreadJob]:
    """Queued jobs by token, kept on the cmd module so a re-run of this file still finds them."""
    jobs = getattr(cmd, JOBS_ATTR, None)
    if not isinstance(jobs, dict):
        jobs = {}
        setattr(cmd, JOBS_ATTR, jobs)
    return jobs


def _run_queued_job(token: str) -> None:
    """The main-thread end of the line that ``_submit`` queues."""
    job = _job_registry().pop(token, None)
    if job is not None:
        job.run()


def on_pymol_main_thread() -> bool:
    """True on the thread that runs PyMOL's command queue."""
    gui_thread = getattr(getattr(cmd, "_pymol", None), "glutThread", None)
    if isinstance(gui_thread, int):
        return gui_thread == threading.get_ident()
    return threading.current_thread() is threading.main_thread()


def _modal_draw(api: Any) -> bool:
    """True while PyMOL renders frames in a modal draw loop and refuses queued commands."""
    try:
        value = api.get_modal_draw(cmd._COb)
    except Exception:
        return False
    return isinstance(value, int) and bool(value)


def _queue_line(line: str, deadline: float, timeout: float) -> None:
    """Put ``line`` on PyMOL's command queue before ``deadline``.

    This is what cmd.do does for one line, with its two open-ended waits bounded: PyMOL's API
    lock (the main thread holds it for as long as a command runs) and a modal draw (PyMOL
    refuses every line until it ends).

    :raises MainThreadTimeoutError: When the deadline passes first; nothing was queued.
    """
    api = cmd._cmd
    lock = cmd.lock_api
    while True:
        if not lock.acquire(timeout=max(0.0, deadline - time.monotonic())):
            raise MainThreadTimeoutError(
                f"PyMOL's main thread held PyMOL's API lock for {timeout:g} s (a long command, an open "
                "dialog, or a hang), so nothing was run. Check the PyMOL window before re-sending. "
                "PYMOL_HP_MAIN_THREAD_START_TIMEOUT sets this wait."
            )
        modal = False
        try:
            api.do(cmd._COb, line, 0, 0)
        except Exception:
            modal = _modal_draw(api)
            if not modal:
                raise
        finally:
            lock.release()
        if not modal:
            return
        if time.monotonic() >= deadline:
            raise MainThreadTimeoutError(
                f"PyMOL was still rendering a movie (a modal draw loop) after {timeout:g} s and takes no "
                "commands until it finishes, so nothing was run. Re-send once it is done; in the GUI it "
                "renders only while the window is visible. PYMOL_HP_MAIN_THREAD_START_TIMEOUT sets this wait."
            )
        time.sleep(0.1)


def _submit(func: Callable[[], Any], timeout: float) -> tuple[_MainThreadJob, str, float]:
    """Register a job and queue its line.

    :returns: The job, its token, and the deadline for it to start.
    """
    deadline = time.monotonic() + timeout
    job = _MainThreadJob(func)
    token = uuid.uuid4().hex
    jobs = _job_registry()
    jobs[token] = job
    # Set on every call, so a re-run of this file routes jobs to its own code.
    setattr(cmd, RUNNER_ATTR, _run_queued_job)
    try:
        _queue_line(f"cmd.{RUNNER_ATTR}('{token}')", deadline, timeout)
    except BaseException:
        jobs.pop(token, None)
        raise
    return job, token, deadline


def on_main_thread(func: Callable[[], Any], start_timeout: float | None = None) -> Any:
    """Run ``func`` on PyMOL's main thread and return what it returns.

    Waits up to ``start_timeout`` (default ``main_thread_start_timeout()``) for the main thread
    to start it, then as long as it takes to finish. Never holds the API lock while waiting.
    On the main thread already, it calls ``func`` directly.

    :raises MainThreadTimeoutError: When the main thread never started it; it never will.
    :raises RuntimeError: When ``func`` raised a non-``Exception`` such as ``SystemExit``.
    """
    if on_pymol_main_thread():
        return func()
    timeout = main_thread_start_timeout() if start_timeout is None else start_timeout
    job, token, deadline = _submit(func, timeout)
    remaining = max(0.0, deadline - time.monotonic())
    if not job.started.wait(remaining) and job.cancel_unless_started():
        _job_registry().pop(token, None)
        raise MainThreadTimeoutError(
            f"PyMOL's main thread did not start the command within {timeout:g} s, so nothing was run. "
            "It may be busy with a long command, held by an open dialog, or hung; check the PyMOL "
            "window before re-sending. PYMOL_HP_MAIN_THREAD_START_TIMEOUT sets this wait."
        )
    job.done.wait()
    if job.error is not None:
        if isinstance(job.error, Exception):
            raise job.error
        # SystemExit and its kind belong to the main thread, not to this one.
        raise RuntimeError(f"{type(job.error).__name__} on PyMOL's main thread: {job.error}") from job.error
    return job.value


def call_soon_on_main(func: Callable[[], Any]) -> bool:
    """Queue ``func`` for PyMOL's main thread without waiting for it; best effort.

    Unlike ``on_main_thread`` it queues even on the main thread itself, so work started from
    ~/.pymolrc.py runs after PyMOL finishes starting up.

    :returns: True if the job was queued.
    """
    if cmd is None:
        return False
    try:
        _submit(func, CALL_SOON_TIMEOUT_S)
    except Exception:
        return False
    return True


# ── do: PyMOL's command language on the main thread ─────────────────────────
# Adapted from MCPymol's _do_prefix, _literal_command, _failure_message, _new_parser and
# _run_lines, changed to stop at the first line PyMOL rejects: the agent cannot tell which
# later lines depended on the failed one.

# "<Module>-Error:", "<Module>-Warning:", " Error:", " Warning:"; not Python's "NameError:".
PROBLEM_LINE_RE = re.compile(r"^\s*(?:[A-Za-z][\w.]*-)?(?:Error|Warning)s?\b")
# A selector error is followed by the offending expression and a caret.
CARET_LINE_RE = re.compile(r"<--\s*$")
MAX_LISTED = 20
MAX_QUOTED_LINE = 300
# Position of the parsing type in a cmd.keyword entry; LITERAL and above take the line whole.
KEYWORD_PARSE_TYPE = 4


def problem_lines(text: str) -> list[str]:
    """The warning and error lines in ``text``, each with a following caret line folded in."""
    found = []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if PROBLEM_LINE_RE.match(line):
            message = line.strip()
            if i + 1 < len(lines) and CARET_LINE_RE.search(lines[i + 1]):
                message += " " + lines[i + 1].strip()
            found.append(message)
    return found


def listed(problems: list[str]) -> list[str]:
    """``problems`` without repeats: at most ``MAX_LISTED`` of them, plus a count of the rest."""
    unique = list(dict.fromkeys(problems))
    if len(unique) <= MAX_LISTED:
        return unique
    return [*unique[:MAX_LISTED], f"... and {len(unique) - MAX_LISTED} more"]


def quoted(line: str) -> str:
    """A command line as an error message quotes it: whole unless longer than ``MAX_QUOTED_LINE``."""
    if len(line) <= MAX_QUOTED_LINE:
        return line
    return f"{line[:MAX_QUOTED_LINE]}... [{len(line) - MAX_QUOTED_LINE} more characters]"


def do_prefix(raw: str) -> tuple[str, str | None, bool]:
    """Read a line as PyMOL's C ``CmdDo`` does.

    ``_ cmd`` runs unechoed but logged; ``_x`` and ``cmd._x`` are internal, neither echoed nor
    logged; a pasted ``PyMOL>`` prompt is stripped before parsing.

    :returns: The line to parse, the text to echo (None for no echo), and whether to log it.
    """
    if raw.startswith("_"):
        if raw[1:2] == " ":
            return raw[2:], None, True
        return raw, None, False
    if raw.startswith("cmd._"):
        return raw, None, False
    line = raw
    if line.startswith("PyMOL>"):
        line = line[7:] if line[6:7] == " " else line[6:]
    return line, raw, True


def literal_command(line: str) -> str | None:
    """The command name if ``line`` starts with one that takes the rest of the line literally
    (alter, iterate, label, ...), so a ``;`` does not split it; otherwise None."""
    word = line.strip().split(" ", 1)[0].split(",", 1)[0]
    try:
        from pymol import parsing

        name = word
        if name not in cmd.keyword:
            expanded = cmd.kwhash.interpret(name)
            if isinstance(expanded, str):
                name = expanded
        entry = cmd.keyword.get(name)
        literal = bool(entry) and len(entry) > KEYWORD_PARSE_TYPE and entry[KEYWORD_PARSE_TYPE] >= parsing.LITERAL
    except Exception:
        return None
    return name if literal else None


def original_error(exc: BaseException) -> str:
    """The error worth reporting when the parser itself raised: the root of the context chain.

    parse() catches what a command raises, so what escapes it is its own error printer failing;
    the error it was printing sits at the root of the chain.
    """
    seen = set()
    while exc.__context__ is not None and id(exc) not in seen:
        seen.add(id(exc))
        exc = exc.__context__
    return f"{type(exc).__name__}: {exception_text(exc)}"


def failure_message(text: str) -> str:
    """PyMOL's account of a rejected line: what it printed, minus echoes; for a traceback,
    only the last frame and the exception."""
    lines = [line for line in text.splitlines() if line.strip() and not line.startswith("PyMOL>")]
    if any(line.startswith("Traceback (most recent call last)") for line in lines):
        frames = [i for i, line in enumerate(lines) if line.startswith("  File ")]
        if frames:
            lines = lines[frames[-1] :]
            lines[0] = lines[0].strip()
    return truncate("\n".join(lines))


def new_parser() -> Any:
    """A private command parser for one request, never the console's ``cmd._parser``.

    The console parser's state (an open python block, a trailing-backslash continuation) is
    shared with whatever the user types, so a request that left one open would swallow the
    user's next command.
    """
    from pymol.parser import Parser

    pymol_module = cmd._pymol
    script = getattr(pymol_module, "__script__", None)
    parser = Parser(cmd)
    if script is not None:
        # Parser() resets this; a script the main thread is in the middle of still owns it.
        pymol_module.__script__ = script
    return parser


def run_lines(lines: list[str]) -> dict[str, Any]:
    """Parse ``lines`` one at a time on the main thread, stopping at the first rejected line.

    Does with each line what C ``CmdDo`` does (echo, log, parse) but keeps the parser's verdict
    (1 ran, 0 rejected) and what the line printed.

    :returns: ``{"output", "warnings", "failure"}``; ``failure`` is None when every line ran.
    """
    parser = new_parser()
    outputs: list[str] = []
    warnings: list[str] = []
    failure: dict[str, Any] | None = None
    block_start: int | None = None  # the line that opened a python/skip block still open
    continued_from: int | None = None  # the line a trailing-backslash continuation began on
    defer: int | None = None
    if len(lines) > 1:
        # As cmd.do does: no redraws between the lines of one request.
        defer = cmd.get_setting_int("defer_updates")
        cmd.set("defer_updates", 1)
    try:
        for number, raw in enumerate(lines, 1):
            line, echo, logged = do_prefix(raw)
            if echo is not None:
                print("PyMOL>" + echo)
            if logged and line.strip().split(" ", 1)[0].lower() != "quit":
                with contextlib.suppress(Exception):
                    cmd.log(line + "\n")
            raised: BaseException | None = None
            with OutputCapture() as captured:
                try:
                    status = parser.parse(line, 0)
                except BaseException as e:
                    status, raised = 0, e
                    print("Error: " + original_error(e))
            text = captured.text
            outputs.append(text)
            top = getattr(parser, "layer", {}).get(1)
            if getattr(top, "embed_sentinel", None) is None:
                block_start = None
            elif block_start is None:
                block_start = number
            if not getattr(top, "cont", ""):
                continued_from = None
            elif continued_from is None:
                continued_from = number
            if status == 0:
                message = original_error(raised) if raised is not None else failure_message(text)
                literal = literal_command(line)
                if literal and ";" in line:
                    message += (
                        f"\nNote: {literal} takes the rest of the line literally, so ';' does not start "
                        "a new command there. Put each command on its own line."
                    )
                failure = {
                    "kind": "rejected",
                    "line": number,
                    "command": raw,
                    "message": message or "PyMOL gave no reason.",
                }
                break
            warnings.extend(problem_lines(text))
    finally:
        if defer is not None:
            cmd.set("defer_updates", defer)
    if failure is None and block_start is not None:
        sentinel = getattr(getattr(parser, "layer", {}).get(1), "embed_sentinel", None)
        failure = {
            "kind": "unclosed",
            "line": block_start,
            "command": lines[block_start - 1],
            "message": f"This opens a block that is never closed (PyMOL is still waiting for '{sentinel}'), "
            "so nothing from this line on was run.",
        }
    elif failure is None and continued_from is not None:
        failure = {
            "kind": "unclosed",
            "line": continued_from,
            "command": lines[continued_from - 1],
            "message": "The text ends in a '\\' continuation with nothing after it, so this command was never run.",
        }
    return {"output": "".join(outputs), "warnings": warnings, "failure": failure}


def do_failure_text(failure: dict[str, Any], total: int) -> str:
    """The ``PyMOLCommandError`` message for a request of ``total`` lines."""
    where = f"line {failure['line']} of {total}" if total > 1 else "the command"
    verb = "rejected" if failure["kind"] == "rejected" else "never ran"
    text = f"PyMOL {verb} {where}: {quoted(failure['command'])}\n{failure['message']}"
    later = total - failure["line"]
    if failure["kind"] == "rejected" and later > 0:
        text += f"\nThe {later} line(s) after it were not run."
    return text


def handle_do(request: dict[str, Any]) -> dict[str, Any]:
    """Run PyMOL command-language text: ``{"commands"}``.

    :returns: An ok response with ``{"output", "warnings"}``, or ``PyMOLCommandError`` naming
        the first rejected line, with the output so far as ``stdout``.
    """
    commands = request.get("commands")
    if not isinstance(commands, str):
        return error_response("BadRequest", "commands must be a string")
    lines = [line for line in commands.splitlines() if line.strip()]
    if not lines:
        return ok_response({"output": "", "warnings": []})
    try:
        report = on_main_thread(lambda: run_lines(lines))
    except MainThreadTimeoutError as e:
        return error_response("MainThreadTimeout", str(e))
    output = truncate(report["output"])
    failure = report["failure"]
    if failure is None:
        return ok_response({"output": output, "warnings": listed(report["warnings"])})
    return error_response("PyMOLCommandError", do_failure_text(failure, len(lines)), stdout=output)


# ── exec: Python on the main thread ─────────────────────────────────────────


def exception_text(e: BaseException) -> str:
    """Format an exception message safely, handling exceptions whose __str__ raises.

    Agent code can define exceptions with a broken ``__str__`` method; use a fallback
    when ``str(e)`` raises to prevent losing the error response.
    """
    try:
        return str(e)
    except BaseException:
        return f"<{type(e).__name__} message unavailable: its __str__ raised>"


def run_exec(code: str, return_expr: str | None) -> dict[str, Any]:
    """Execute ``code`` with ``cmd``, ``pymol`` and (if importable) ``np`` in its globals.

    Runs on the main thread. Unsandboxed by design; the session token is the only guard.

    :returns: An ok response with the serialised value of ``return_expr`` (None without one),
        or an error response with the traceback; both carry the captured output.
    """
    namespace: dict[str, Any] = {"__name__": "__pymol_hp_run__", "cmd": cmd, "pymol": sys.modules.get("pymol")}
    numpy = _maybe_numpy()
    if numpy is not None:
        namespace["np"] = numpy
    with OutputCapture() as captured:
        try:
            exec(compile(code, "<run>", "exec"), namespace)
            value = eval(return_expr, namespace) if return_expr else None
            response = ok_response(serialize(value))
        except BaseException as e:
            response = error_response(type(e).__name__, exception_text(e), traceback.format_exc())
    response["stdout"] = truncate(captured.text)
    return response


def handle_exec(request: dict[str, Any]) -> dict[str, Any]:
    """Execute Python inside PyMOL: ``{"code", "return_expr"}``."""
    code = request.get("code")
    return_expr = request.get("return_expr")
    if not isinstance(code, str):
        return error_response("BadRequest", "code must be a string")
    if return_expr is not None and not isinstance(return_expr, str):
        return error_response("BadRequest", "return_expr must be a string or null")
    try:
        result: dict[str, Any] = on_main_thread(lambda: run_exec(code, return_expr or None))
    except MainThreadTimeoutError as e:
        return error_response("MainThreadTimeout", str(e))
    return result


# ── macOS App Nap guard ─────────────────────────────────────────────────────
# Adapted from MCPymol's _ObjCRuntime and _AppNapGuard. A GUI PyMOL whose window is in the
# background gets App-Napped: its threads drop to a low priority and the Qt idle timer that
# runs queued commands is throttled. MCPymol measured a 1-second ray trace taking 74 to 349 s.

# NSActivityUserInitiatedAllowingIdleSystemSleep: NSActivityUserInitiated (0x00FFFFFF) without
# NSActivityIdleSystemSleepDisabled (1 << 20), which would keep the Mac awake while PyMOL is open.
NS_ACTIVITY_NO_APP_NAP = 0x00EFFFFF
DEFAULT_APP_NAP_IDLE_S = 900.0
APP_NAP_REASON = "pymol-hyperpowers is serving an agent"


def app_nap_idle_s() -> float:
    """``PYMOL_HP_APP_NAP_IDLE_S``, default 900 s; 0 disables the guard."""
    return env_float("PYMOL_HP_APP_NAP_IDLE_S", DEFAULT_APP_NAP_IDLE_S)


class ObjCRuntime:
    """Just enough of the Objective-C runtime, through ctypes, to begin and end an NSProcessInfo activity."""

    def __init__(self) -> None:
        import ctypes
        import ctypes.util

        path = ctypes.util.find_library("objc")
        if not path:
            raise OSError("libobjc not found")
        objc = ctypes.CDLL(path)
        # NSProcessInfo lives in Foundation. A Qt GUI has loaded it already; loading it here
        # makes that certain.
        ctypes.CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        objc.objc_autoreleasePoolPush.restype = ctypes.c_void_p
        objc.objc_autoreleasePoolPush.argtypes = []
        objc.objc_autoreleasePoolPop.restype = None
        objc.objc_autoreleasePoolPop.argtypes = [ctypes.c_void_p]
        send = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
        if not send:
            raise OSError("objc_msgSend not found")

        def method(restype: Any, *argtypes: Any) -> Any:
            # objc_msgSend must be called through a prototype that matches the method exactly:
            # on arm64, variadic and fixed arguments are passed differently, and a mismatch is a
            # crash that no try/except catches.
            return ctypes.CFUNCTYPE(restype, ctypes.c_void_p, ctypes.c_void_p, *argtypes)(send)

        self._objc = objc
        self._id = method(ctypes.c_void_p)
        self._id_cstr = method(ctypes.c_void_p, ctypes.c_char_p)
        self._id_u64_id = method(ctypes.c_void_p, ctypes.c_uint64, ctypes.c_void_p)
        self._void_id = method(None, ctypes.c_void_p)
        self._void = method(None)

    def _process_info(self) -> Any:
        cls = self._objc.objc_getClass(b"NSProcessInfo")
        return self._id(cls, self._objc.sel_registerName(b"processInfo"))

    def begin_activity(self, options: int, reason: str) -> int:
        """Begin an activity.

        :returns: The token that ``end_activity`` takes.
        :raises OSError: When macOS returns no activity.
        """
        pool = self._objc.objc_autoreleasePoolPush()
        try:
            sel = self._objc.sel_registerName
            text = self._id_cstr(
                self._objc.objc_getClass(b"NSString"), sel(b"stringWithUTF8String:"), reason.encode("utf-8")
            )
            token: int | None = self._id_u64_id(
                self._process_info(), sel(b"beginActivityWithOptions:reason:"), options, text
            )
            if not token:
                raise OSError("beginActivityWithOptions:reason: returned nil")
            self._id(token, sel(b"retain"))  # it is autoreleased, and must outlive the pool
            return token
        finally:
            self._objc.objc_autoreleasePoolPop(pool)

    def end_activity(self, token: int) -> None:
        """End an activity that ``begin_activity`` began."""
        pool = self._objc.objc_autoreleasePoolPush()
        try:
            sel = self._objc.sel_registerName
            self._void_id(self._process_info(), sel(b"endActivity:"), token)
            self._void(token, sel(b"release"))
        finally:
            self._objc.objc_autoreleasePoolPop(pool)


def headless() -> bool:
    """True for ``pymol -c``: no window, so nothing for App Nap to throttle."""
    try:
        return bool(cmd._pymol.invocation.options.no_gui)
    except Exception:
        return True


def qt_window() -> Any:
    """PyMOL's Qt main window, or None.

    Looked up, never imported: importing pmg_qt in a PyMOL without it would load Qt for nothing.
    """
    return getattr(sys.modules.get("pmg_qt.pymol_qt_gui"), "window", None)


def gui_app_nap_state() -> bool | None:
    """Whether macOS can App-Nap this PyMOL.

    :returns: False when it never can (not macOS, or headless); None when it is not known yet
        (the Qt window is not up yet); True when it can.
    """
    if sys.platform != "darwin" or headless():
        return False
    return True if qt_window() is not None else None


class AppNapGuard:
    """Hold off macOS App Nap while an agent is using this PyMOL.

    The activity begins with the first request and ends once no request has run for
    ``idle_s`` seconds, so a PyMOL nobody is driving naps as usual. Taking it per request is
    not enough: MCPymol measured a napped thread taking 2 to 76 s just to reach the call that
    would have un-napped it. Anything going wrong turns the guard off with one printed line;
    it never affects request handling.
    """

    def __init__(
        self,
        idle_s: float | None = None,
        runtime: Any = None,
        clock: Callable[[], float] | None = None,
        gui_state: Callable[[], bool | None] | None = None,
    ) -> None:
        self.idle_s = app_nap_idle_s() if idle_s is None else idle_s
        self._runtime = runtime
        self._clock = clock or time.monotonic
        self._gui_state = gui_state or gui_app_nap_state
        self._lock = threading.Lock()
        self._token: int | None = None
        self._active = 0
        self._last = 0.0
        self.enabled: bool | None = None  # decided on the first request that can decide it

    @property
    def held(self) -> bool:
        """True while an activity is held."""
        return self._token is not None

    def begin(self) -> None:
        """A request started: hold the activity until it ends and the idle time has passed."""
        try:
            with self._lock:
                self._active += 1
                self._last = self._clock()
                self._acquire_locked()
        except Exception as e:  # the guard must never break a request
            self._disable("the guard", e)

    def end(self) -> None:
        """A request finished: the idle time starts now."""
        with self._lock:
            self._active = max(0, self._active - 1)
            self._last = self._clock()

    def tick(self) -> None:
        """Called on the listener's accept poll: release once idle long enough."""
        with self._lock:
            if self._token is not None and self._active == 0 and self._clock() - self._last > self.idle_s:
                self._release_locked()

    def release(self) -> None:
        """End the activity, if one is held."""
        with self._lock:
            self._release_locked()

    def _acquire_locked(self) -> None:
        if self._token is not None or self.enabled is False:
            return
        if self.enabled is None:
            if self.idle_s <= 0:
                self.enabled = False
                return
            state = self._gui_state()
            if state is None:
                return  # look again on the next request
            self.enabled = state
            if not state:
                return
        try:
            if self._runtime is None:
                self._runtime = ObjCRuntime()
            self._token = self._runtime.begin_activity(NS_ACTIVITY_NO_APP_NAP, APP_NAP_REASON)
        except Exception as e:
            self._disable("beginning the activity", e)

    def _release_locked(self) -> None:
        token, self._token = self._token, None
        if token is None or self._runtime is None:
            return
        try:
            self._runtime.end_activity(token)
        except Exception as e:
            self._disable("ending the activity", e)

    def _disable(self, what: str, exc: Exception) -> None:
        self.enabled = False
        self._token = None
        print(f"pymol-hyperpowers: App Nap guard off; {what} failed ({type(exc).__name__}: {exc}).")


# ── Execution lock and scoped interrupt ─────────────────────────────────────


class ExecutionTracker:
    """The plugin-wide execution lock, with the IDs of the request that holds it and those waiting.

    ``call``, ``iterate``, ``do`` and ``exec`` run one at a time through ``run``. Knowing which
    request runs and which wait lets ``interrupt`` stop only the request it names, so a timeout
    in one conversation cannot stop another conversation's work. PyMOL serialises ``cmd`` calls
    through its API lock anyway, so this lock adds no waiting PyMOL would not impose.
    """

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._running: str | None = None
        self._interrupted = False
        self._waiting: dict[str, bool] = {}  # request ID -> cancelled
        self._closed = False

    @property
    def running(self) -> str | None:
        """The ID of the request holding the lock, or None."""
        return self._running

    def is_waiting(self, request_id: str) -> bool:
        """True while ``request_id`` waits for the lock."""
        with self._cond:
            return request_id in self._waiting

    def run(self, request_id: str, func: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        """Run ``func`` once the lock is free.

        :returns: ``func``'s response; a ``Cancelled`` error response, without running ``func``,
            as soon as the request is cancelled while it waits (by ``interrupt`` or ``close``);
            or ``BadRequest`` when ``request_id`` is already running or waiting.
        """
        with self._cond:
            if request_id == self._running or request_id in self._waiting:
                return error_response("BadRequest", f"request_id {request_id!r} is already in use")
            self._waiting[request_id] = False
            while self._running is not None and not self._waiting[request_id] and not self._closed:
                self._cond.wait()
            cancelled = self._waiting.pop(request_id) or self._closed
            if cancelled:
                return error_response("Cancelled", "The request was cancelled before it started; nothing was run.")
            self._running = request_id
            self._interrupted = False
        try:
            return func()
        finally:
            with self._cond:
                if self._interrupted:
                    clear_pymol_interrupt()
                self._running = None
                self._interrupted = False
                self._cond.notify_all()

    def interrupt(self, target_request_id: str) -> dict[str, bool]:
        """Interrupt ``target_request_id`` if it runs, cancel it if it waits, otherwise do nothing.

        :returns: ``{"interrupted": bool, "cancelled": bool}``.
        """
        with self._cond:
            if target_request_id == self._running:
                self._interrupted = True
                cmd.interrupt()
                return {"interrupted": True, "cancelled": False}
            if target_request_id in self._waiting:
                self._waiting[target_request_id] = True
                self._cond.notify_all()
                return {"interrupted": False, "cancelled": True}
        return {"interrupted": False, "cancelled": False}

    def close(self) -> None:
        """Cancel every waiting request and refuse new ones. A running request finishes."""
        with self._cond:
            self._closed = True
            for request_id in self._waiting:
                self._waiting[request_id] = True
            self._cond.notify_all()


def clear_pymol_interrupt() -> None:
    """Clear PyMOL's interrupt flag.

    In PyMOL 3.1.9 the flag stays set after ``cmd.interrupt()``, and every later ray trace
    writes a blank image until it is cleared.
    """
    with contextlib.suppress(Exception):
        cmd._cmd.interrupt(cmd._COb, 0)


# ── Listener and dispatch ───────────────────────────────────────────────────
# Adapted from agentic-pymol's SocketServer and dispatch: one thread accepts, and each
# connection gets its own thread that reads a request, answers it, and reads the next.

LISTEN_HOST = "127.0.0.1"
ACCEPT_POLL_S = 0.5
HELLO_LOCK_TIMEOUT_S = 0.5
# A connection must present the valid token within this many seconds of being accepted, or it is
# closed. It is a total bound, so a peer that trickles bytes cannot hold a connection open. The
# client's hello arrives within milliseconds, so this leaves room only for a slow start.
AUTH_DEADLINE_S = 5.0
# Connections that have not yet authenticated are capped, so a peer without the token cannot use
# up file descriptors or threads. Real clients authenticate at once, so the cap is only ever
# reached by a flood.
MAX_UNAUTHENTICATED = 16


def op_handler(op: object) -> Callable[[dict[str, Any]], dict[str, Any]] | None:
    """The handler for an op that takes the execution lock, or None for any other op."""
    handlers: dict[object, Callable[[dict[str, Any]], dict[str, Any]]] = {
        "call": handle_call,
        "iterate": handle_iterate,
        "do": handle_do,
        "exec": handle_exec,
    }
    return handlers.get(op)


def run_handler(handler: Callable[[dict[str, Any]], dict[str, Any]], request: dict[str, Any]) -> dict[str, Any]:
    """Run ``handler``; an exception it lets escape becomes an error response, so the connection survives."""
    try:
        return handler(request)
    except Exception as e:
        return error_response(type(e).__name__, str(e), traceback.format_exc())


class Listener:
    """The session's loopback listener.

    It binds when created, so its port can go into the session record before it serves;
    ``start`` begins serving and ``stop`` revokes all access.
    """

    def __init__(self, guard: AppNapGuard | None = None) -> None:
        self.tracker = ExecutionTracker()
        self.guard = guard if guard is not None else AppNapGuard()
        self.record: dict[str, Any] = {}
        self.stopped = False
        self._token: str | None = None
        self._lock = threading.Lock()
        self._connections: set[socket.socket] = set()
        # Connections that have not authenticated yet, each with its monotonic deadline.
        self._unauthenticated: dict[socket.socket, float] = {}
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self._server.bind((LISTEN_HOST, 0))
            self._server.listen(16)
            self._server.settimeout(ACCEPT_POLL_S)
        except OSError:
            self._server.close()
            raise
        self.port: int = self._server.getsockname()[1]

    def start(self, token: str, record: dict[str, Any]) -> None:
        """Serve requests that carry ``token``.

        :param record: The session record; ``hello`` reads identity from it, and sees a new
            name when the session is renamed, because it is the same dict.
        """
        self._token = token
        self.record = record
        threading.Thread(target=self._accept_loop, daemon=True, name="pymol-hp-accept").start()

    def connection_count(self) -> int:
        """The number of connected clients."""
        with self._lock:
            return len(self._connections)

    def stop(self) -> None:
        """Revoke all access, in the spec's order.

        Every further request gets ``SessionStopped``; waiting requests are cancelled; the
        listening socket and every connection close; the token is discarded. A running request
        finishes, and its response is dropped with its connection.
        """
        with self._lock:
            self.stopped = True
            connections = list(self._connections)
        self.tracker.close()
        with contextlib.suppress(OSError):
            self._server.close()
        for conn in connections:
            # Shutdown wakes the connection's thread from recv; that thread closes the socket.
            with contextlib.suppress(OSError):
                conn.shutdown(socket.SHUT_RDWR)
        self._token = None
        self.guard.release()

    def _accept_loop(self) -> None:
        while not self.stopped:
            try:
                conn, _ = self._server.accept()
            except TimeoutError:
                self.guard.tick()
                with self._lock:
                    self._expire_unauthenticated()
                continue
            except OSError:
                if self.stopped:
                    return
                time.sleep(ACCEPT_POLL_S)  # out of file descriptors, say; do not spin
                continue
            with self._lock:
                if self.stopped:
                    conn.close()
                    return
                self._expire_unauthenticated()
                if len(self._unauthenticated) >= MAX_UNAUTHENTICATED:
                    conn.close()  # never entered _connections, so no thread owns it
                    continue
                self._connections.add(conn)
                self._unauthenticated[conn] = time.monotonic() + AUTH_DEADLINE_S
            conn.settimeout(None)
            threading.Thread(target=self._serve, args=(conn,), daemon=True, name="pymol-hp-connection").start()

    def _expire_unauthenticated(self) -> None:
        """Shut down connections past their authentication deadline. The caller holds ``_lock``.

        Shutdown wakes the connection's thread from ``recv``; that thread closes the socket and
        removes it from ``_connections``, as in ``stop``.
        """
        now = time.monotonic()
        for conn in [c for c, deadline in self._unauthenticated.items() if deadline <= now]:
            del self._unauthenticated[conn]
            with contextlib.suppress(OSError):
                conn.shutdown(socket.SHUT_RDWR)

    def _serve(self, conn: socket.socket) -> None:
        try:
            while not self.stopped:
                try:
                    request = recv_frame(conn)
                except FrameTooLargeError as e:
                    # Its body was not read, so nothing after it on this connection can be framed.
                    self._send(conn, error_response("RequestTooLarge", f"{e}; send less in one request."))
                    return
                except PeerClosedError:
                    return
                except ValueError as e:
                    self._send(conn, error_response("BadRequest", f"the request is not a JSON object: {e}"))
                    continue
                if self._has_valid_token(request):
                    with self._lock:
                        self._unauthenticated.pop(conn, None)
                self._send(conn, self.dispatch(request))
        except OSError:
            pass  # the client went away, or stop() shut the connection
        finally:
            with self._lock:
                self._connections.discard(conn)
                self._unauthenticated.pop(conn, None)
            with contextlib.suppress(OSError):
                conn.close()

    def _send(self, conn: socket.socket, response: dict[str, Any]) -> None:
        request_id = response.get("request_id")
        try:
            frame = encode_frame(response)
        except FrameTooLargeError as e:
            error = error_response("ResponseTooLarge", f"{e}; ask for less, such as a narrower selection.")
            frame = encode_frame({**error, "request_id": request_id})
        except (TypeError, ValueError) as e:
            error = error_response("InternalError", f"the response could not be encoded as JSON: {e}")
            frame = encode_frame({**error, "request_id": request_id})
        conn.sendall(frame)

    def dispatch(self, request: dict[str, Any]) -> dict[str, Any]:
        """Answer one request. The response echoes its ``request_id``, or carries None without one."""
        raw_id = request.get("request_id")
        request_id = raw_id if isinstance(raw_id, str) and raw_id else None
        try:
            response = self._answer(request, request_id)
        except Exception as e:
            response = error_response("InternalError", f"{type(e).__name__}: {e}", traceback.format_exc())
        response["request_id"] = request_id
        return response

    def _has_valid_token(self, request: dict[str, Any]) -> bool:
        token = self._token
        presented = request.get("token")
        return (
            token is not None
            and isinstance(presented, str)
            and hmac.compare_digest(presented.encode("utf-8"), token.encode("utf-8"))
        )

    def _answer(self, request: dict[str, Any], request_id: str | None) -> dict[str, Any]:
        if self.stopped:
            return error_response("SessionStopped", "This PyMOL session was stopped with mcp_stop; nothing was run.")
        if not self._has_valid_token(request):
            return error_response("Unauthorized", "missing or invalid session token")
        op = request.get("op")
        if op == "hello":
            return ok_response(self.hello())
        if request_id is None:
            return error_response("BadRequest", "request_id must be a non-empty string")
        if op == "interrupt":
            target = request.get("target_request_id")
            if not isinstance(target, str):
                return error_response("BadRequest", "target_request_id must be a string")
            return ok_response(self.tracker.interrupt(target))
        handler = op_handler(op)
        if handler is None:
            return error_response("BadRequest", f"unknown op: {op!r}")
        self.guard.begin()
        try:
            return self.tracker.run(request_id, lambda: run_handler(handler, request))
        finally:
            self.guard.end()

    def hello(self) -> dict[str, Any]:
        """Identity from the record without touching PyMOL, then the object names if PyMOL's
        API lock frees up within ``HELLO_LOCK_TIMEOUT_S``; otherwise ``busy``."""
        objects: list[str] | None = None
        lock = getattr(cmd, "lock_api", None)
        if lock is not None and lock.acquire(timeout=HELLO_LOCK_TIMEOUT_S):
            try:
                objects = [str(name) for name in cmd.get_names("objects") or []]
            except Exception:
                objects = None
            finally:
                lock.release()
        record = self.record
        return {
            "session_id": record.get("session_id"),
            "name": record.get("name"),
            "protocol": PROTOCOL_VERSION,
            "plugin_version": PLUGIN_VERSION,
            "pymol_version": record.get("pymol_version"),
            "started_at": record.get("started_at"),
            "objects": objects,
            "busy": objects is None,
        }


# ── Session lifecycle ───────────────────────────────────────────────────────

SESSION_ATTR = "_pymol_hp_session"
REPAIR_INTERVAL_S = 30.0
# PyMOL's session_file setting; PyMOL's own callback for it rewrites the window title.
TITLE_SETTING_INDEX = 440
TITLE_NAME_ATTR = "_pymol_hp_title_name"
TITLE_HOOK_ATTR = "_pymol_hp_title_hooked"


def utc_timestamp() -> str:
    """The current time in ISO 8601 UTC with milliseconds, such as ``2026-11-20T10:42:07.512Z``."""
    now = dt.datetime.now(dt.timezone.utc)
    return f"{now:%Y-%m-%dT%H:%M:%S}.{now.microsecond // 1000:03d}Z"


def pymol_version() -> str:
    """PyMOL's version, such as ``3.1.9``."""
    try:
        return str(cmd.get_version()[0])
    except Exception:
        return "unknown"


def _retitled(title: str, old: str | None, new: str | None) -> str:
    """``title`` with the ``old`` name prefix replaced by ``new``; None means no prefix."""
    if old and title.startswith(f"{old} - "):
        title = title[len(old) + 3 :]
    return f"{new} - {title}" if new else title


def _reapply_title(window: Any) -> None:
    name = getattr(window, TITLE_NAME_ATTR, None)
    if name:
        window.setWindowTitle(_retitled(window.windowTitle(), name, name))


def apply_window_title(name: str | None) -> None:
    """On the main thread: prefix the Qt window's title with ``name``, or remove the prefix for None."""
    window = qt_window()
    if window is None:
        return
    old = getattr(window, TITLE_NAME_ATTR, None)
    setattr(window, TITLE_NAME_ATTR, name)
    window.setWindowTitle(_retitled(window.windowTitle(), old, name))
    if not getattr(window, TITLE_HOOK_ATTR, False):
        # Runs after PyMOL's callback, which sets "PyMOL (<file>)", and puts the name back.
        window.setting_callbacks[TITLE_SETTING_INDEX].append(lambda _value: _reapply_title(window))
        setattr(window, TITLE_HOOK_ATTR, True)


def set_window_title(name: str | None) -> None:
    """Queue ``apply_window_title`` for the main thread, which owns the window; best effort.

    Queued even from the main thread, so a session started from ~/.pymolrc.py titles the
    window once PyMOL has created it.
    """
    call_soon_on_main(lambda: apply_window_title(name))


class PluginSession:
    """One listening session: its listener, its registry record, and the thread that repairs the record."""

    def __init__(
        self,
        directory: Path | None = None,
        names: Sequence[str] = SCIENTIST_NAMES,
        rng: random.Random | None = None,
        guard: AppNapGuard | None = None,
    ) -> None:
        self.directory = directory if directory is not None else sessions_dir()
        self._names = names
        self._rng = rng if rng is not None else random.SystemRandom()
        self._guard = guard
        self.listener: Listener | None = None
        self.record: dict[str, Any] = {}
        self.listening = False
        self._repair_wake = threading.Event()
        self._record_lock_fd: int | None = None  # holds the record's lock while listening

    @property
    def name(self) -> str:
        """The claimed name; it changes if another session takes it and this one is renamed."""
        return str(self.record.get("name", ""))

    @property
    def session_id(self) -> str:
        """The session ID (a UUID4 string)."""
        return str(self.record.get("session_id", ""))

    @property
    def token(self) -> str:
        """The token every request must carry."""
        return str(self.record.get("token", ""))

    @property
    def port(self) -> int:
        """The loopback port."""
        return int(self.record.get("port", 0))

    @property
    def record_file(self) -> Path:
        """The file that holds this session's record."""
        return record_path(self.directory, self.name)

    def start(self) -> bool:
        """Listen and claim a name: the spec's plugin startup steps 1 to 6, 8 and 9.

        Every message here is flushed: stdout sent to a file or pipe is block-buffered, and PyMOL's
        quit exits without flushing Python's buffer, so a scripted PyMOL's log would otherwise show
        them late or never.

        :returns: False, after printing why, when no loopback port can be opened or the
            registry cannot be written.
        """
        try:
            listener = Listener(self._guard)
        except OSError as e:
            print(f"pymol-hyperpowers: not listening; no loopback port could be opened ({e}).", flush=True)
            return False
        record: dict[str, Any] = {
            "name": "",
            "session_id": str(uuid.uuid4()),
            "token": secrets.token_urlsafe(32),
            "host": LISTEN_HOST,
            "port": listener.port,
            "pid": os.getpid(),
            "started_at": utc_timestamp(),
            "protocol": PROTOCOL_VERSION,
            "plugin_version": PLUGIN_VERSION,
            "pymol_version": pymol_version(),
        }
        try:
            record["name"], self._record_lock_fd = claim_name(self.directory, record, self._names, self._rng)
        except OSError as e:
            listener.stop()
            print(
                f"pymol-hyperpowers: not listening; the session registry {self.directory} cannot be written ({e}).",
                flush=True,
            )
            return False
        self.record = record
        self.listener = listener
        self.listening = True
        print(f'pymol-hyperpowers: this session is "{self.name}" ({LISTEN_HOST}:{self.port})', flush=True)
        set_window_title(self.name)
        listener.start(record["token"], record)
        atexit.register(self.remove_record)
        threading.Thread(target=self._repair_loop, daemon=True, name="pymol-hp-repair").start()
        return True

    def stop(self) -> None:
        """Revoke all agent access (``mcp_stop``), in the spec's order; then remove the record and print."""
        if not self.listening or self.listener is None:
            return
        self.listening = False  # the repair thread checks this under the registry lock
        self.listener.stop()
        self._repair_wake.set()
        self.remove_record()
        self._hold_record_lock(None)  # after the removal, so the record is never seen unlocked
        atexit.unregister(self.remove_record)
        set_window_title(None)
        print(f'pymol-hyperpowers: session "{self.name}" stopped')

    def remove_record(self) -> bool:
        """Remove this session's record if it still holds this session's ID. Also the ``atexit`` handler.

        PyMOL's ``quit`` exits from C without running ``atexit`` handlers, so as the handler this
        runs only when Python shuts down normally; ``remove_leftovers_locked`` and the server's
        pruning remove the records of sessions that quit.

        :returns: True if a file was removed.
        """
        if not self.record:
            return False
        try:
            if not self.directory.is_dir():
                return False
            with registry_lock(self.directory):
                return remove_if_owned_locked(record_path(self.directory, self.name), session_id=self.session_id)
        except OSError:
            return False

    def _hold_record_lock(self, fd: int | None) -> None:
        """Keep ``fd`` as the descriptor holding the record's lock, closing the one it replaces."""
        old, self._record_lock_fd = self._record_lock_fd, fd
        if old is not None:
            release_record_lock(old)

    def _repair_loop(self) -> None:
        while not self._repair_wake.wait(REPAIR_INTERVAL_S):
            self.repair_once()

    def repair_once(self) -> str:
        """Re-claim the record if it is missing, or claim a new name if another session owns it.

        Works only while listening, checked under the registry lock, so it never recreates a
        record after ``mcp_stop``; and it only ever creates files, so it never overwrites
        another session's record.

        :returns: ``"ok"``, ``"reclaimed"``, ``"renamed"``, ``"stopped"``, or ``"failed"``
            when the registry cannot be written.
        """
        if not self.listening:
            return "stopped"
        if check_own_record(self.directory, self.name, self.session_id) == "ok":
            return "ok"
        old = self.name
        try:
            ensure_sessions_dir(self.directory)
            with registry_lock(self.directory):
                if not self.listening:
                    return "stopped"
                status = check_own_record(self.directory, old, self.session_id)
                if status == "ok":
                    return "ok"
                if status == "missing":
                    fd = try_claim_locked(self.directory, old, self.record)
                    if fd is not None:
                        self._hold_record_lock(fd)
                        return "reclaimed"
                for name in candidate_names(self._names, self._rng):
                    fd = try_claim_locked(self.directory, name, self.record)
                    if fd is not None:
                        self._hold_record_lock(fd)
                        self.record["name"] = name  # hello sees it too: the listener shares this dict
                        break
        except OSError:
            return "failed"
        print(
            f'pymol-hyperpowers: this session is "{self.name}" ({LISTEN_HOST}:{self.port}); "{old}" was taken',
            flush=True,
        )
        set_window_title(self.name)
        return "renamed"

    def status_text(self) -> str:
        """What ``mcp_status`` prints."""
        if not self.listening or self.listener is None:
            return "pymol-hyperpowers: not listening; mcp_start starts it."
        return (
            f'pymol-hyperpowers: session "{self.name}" on {LISTEN_HOST}:{self.port}, state file {self.record_file}, '
            f"{self.listener.connection_count()} connected client(s)"
        )


# ── PyMOL commands ──────────────────────────────────────────────────────────


def current_session() -> Any:
    """The session kept on ``cmd``, or None.

    Kept on ``cmd`` so a re-run of this file finds it; typed loosely because a re-run defines
    a new ``PluginSession`` class.
    """
    return getattr(cmd, SESSION_ATTR, None)


def mcp_start() -> None:
    """PyMOL command ``mcp_start``: listen with a new session ID, token and name."""
    session = current_session()
    if session is not None and session.listening:
        print(f'pymol-hyperpowers: already listening as "{session.name}" ({LISTEN_HOST}:{session.port})')
        return
    session = PluginSession()
    if session.start():
        setattr(cmd, SESSION_ATTR, session)


def mcp_stop() -> None:
    """PyMOL command ``mcp_stop``: revoke all agent access to this PyMOL."""
    session = current_session()
    if session is None or not session.listening:
        print("pymol-hyperpowers: not listening.")
        return
    session.stop()


def mcp_status() -> None:
    """PyMOL command ``mcp_status``: print the name, port, state file and connected clients."""
    session = current_session()
    if session is None:
        print("pymol-hyperpowers: not listening; mcp_start starts it.")
        return
    print(session.status_text())


def register_commands() -> None:
    """Add ``mcp_status``, ``mcp_stop`` and ``mcp_start`` to PyMOL's command language."""
    cmd.extend("mcp_status", mcp_status)
    cmd.extend("mcp_stop", mcp_stop)
    cmd.extend("mcp_start", mcp_start)


# ── Autostart ───────────────────────────────────────────────────────────────
# Keep this section last in the file. It runs only when PyMOL executes the file as a script
# (pymol -r, run, or the ~/.pymolrc.py block); importing the module never starts a listener.


def main() -> None:
    """Register the PyMOL commands, then listen unless ``PYMOL_HP_AUTOSTART=0``."""
    if cmd is None:
        print("pymol-hyperpowers: not running inside PyMOL; nothing to do.")
        return
    if sys.version_info < (3, 10):  # noqa: UP036 - PyMOL may embed an older Python than ruff's target
        print(
            f"pymol-hyperpowers: not listening; it needs Python 3.10 or newer, and PyMOL runs {sys.version.split()[0]}."
        )
        return
    register_commands()
    if os.environ.get("PYMOL_HP_AUTOSTART", "1").strip() == "0":
        print("pymol-hyperpowers: loaded without listening (PYMOL_HP_AUTOSTART=0); mcp_start starts it.")
        return
    mcp_start()


if __name__ == "__main__":
    main()
