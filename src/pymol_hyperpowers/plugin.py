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

import json
import math
import os
import socket
import struct
from typing import Any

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
