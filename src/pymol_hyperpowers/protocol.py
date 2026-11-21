"""Wire format shared with the plugin: a 4-byte big-endian length, then UTF-8 JSON.

plugin.py keeps its own copies of these constants and functions, because PyMOL's
interpreter cannot import this package; tests/unit/test_plugin_parity.py keeps them equal.
"""

from __future__ import annotations

import json
import socket
import struct
from typing import Any

PROTOCOL_VERSION = 1
MAX_FRAME_BYTES = 16 * 1024 * 1024
LENGTH_HEADER = struct.Struct(">I")


class FrameTooLargeError(ValueError):
    """A frame's length exceeds ``MAX_FRAME_BYTES``."""

    def __init__(self, size: int) -> None:
        super().__init__(f"frame of {size} bytes exceeds the {MAX_FRAME_BYTES}-byte cap")
        self.size = size


class PeerClosedError(ConnectionError):
    """The other side closed the connection before a whole frame arrived."""


def encode_frame(payload: dict[str, Any]) -> bytes:
    """Encode one frame.

    :param payload: A JSON-serialisable object.
    :returns: The length header followed by the compact UTF-8 JSON body.
    :raises FrameTooLargeError: When the body exceeds ``MAX_FRAME_BYTES``.
    :raises ValueError: When the payload holds a non-finite float.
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

    :returns: The decoded JSON object.
    :raises FrameTooLargeError: When the header announces more than ``MAX_FRAME_BYTES``; the body is not read.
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
