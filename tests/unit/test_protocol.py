import json
import socket
import struct

import pytest

from pymol_hyperpowers import protocol


def test_frame_round_trip_keeps_non_ascii_text():
    left, right = socket.socketpair()
    with left, right:
        protocol.send_frame(left, {"op": "call", "args": ["Ångström"]})
        assert protocol.recv_frame(right) == {"op": "call", "args": ["Ångström"]}


def test_frame_is_big_endian_length_then_compact_utf8_json():
    frame = protocol.encode_frame({"a": "é"})
    body = json.dumps({"a": "é"}, ensure_ascii=False, separators=(",", ":")).encode()
    assert frame == struct.pack(">I", len(body)) + body


def test_encode_refuses_an_oversized_payload(monkeypatch):
    monkeypatch.setattr(protocol, "MAX_FRAME_BYTES", 10)
    with pytest.raises(protocol.FrameTooLargeError) as raised:
        protocol.encode_frame({"data": "x" * 20})
    assert raised.value.size > 10


def test_recv_refuses_an_oversized_header_without_reading_the_body():
    left, right = socket.socketpair()
    with left, right:
        left.sendall(struct.pack(">I", protocol.MAX_FRAME_BYTES + 1))
        with pytest.raises(protocol.FrameTooLargeError):
            protocol.recv_frame(right)


def test_recv_reports_the_peer_closing_mid_frame():
    left, right = socket.socketpair()
    with right:
        left.sendall(struct.pack(">I", 50) + b'{"a":')
        left.close()
        with pytest.raises(protocol.PeerClosedError):
            protocol.recv_frame(right)


def test_recv_rejects_a_payload_that_is_not_an_object():
    left, right = socket.socketpair()
    with left, right:
        body = b"[1,2]"
        left.sendall(struct.pack(">I", len(body)) + body)
        with pytest.raises(ValueError, match="not a JSON object"):
            protocol.recv_frame(right)


def test_encode_rejects_non_finite_floats():
    with pytest.raises(ValueError, match="not JSON compliant"):
        protocol.encode_frame({"x": float("nan")})
