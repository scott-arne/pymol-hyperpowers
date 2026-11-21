"""A loopback server whose replies a test scripts, for client cases a real plugin never produces."""

from __future__ import annotations

import contextlib
import socket
import threading
from collections.abc import Callable
from typing import Any, Self

from pymol_hyperpowers.client import SessionAddress

from pymol_hyperpowers import protocol

type Reply = dict[str, Any] | bytes | None


def ok(request: dict[str, Any], value: Any = None) -> dict[str, Any]:
    """A success response to ``request``."""
    return {"ok": True, "value": value, "stdout": "", "request_id": request.get("request_id")}


class RawServer:
    """Hands each request to ``handler``: a dict goes back as a frame, bytes go back raw, None closes.

    ``requests`` and ``connections`` record what arrived.
    """

    def __init__(self, handler: Callable[[dict[str, Any]], Reply], *, close_after_reply: bool = False) -> None:
        self.handler = handler
        self.close_after_reply = close_after_reply
        self.requests: list[dict[str, Any]] = []
        self.connections = 0
        self._open: list[socket.socket] = []
        self._server = socket.create_server(("127.0.0.1", 0))
        self.port: int = self._server.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def address(self, token: str = "raw-token") -> SessionAddress:
        return SessionAddress(name="Raw", session_id="raw-session", host="127.0.0.1", port=self.port, token=token)

    def _accept(self) -> None:
        while True:
            try:
                conn, _ = self._server.accept()
            except OSError:
                return
            self.connections += 1
            self._open.append(conn)
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn: socket.socket) -> None:
        with conn:
            while True:
                try:
                    request = protocol.recv_frame(conn)
                except (OSError, ValueError):
                    return
                self.requests.append(request)
                reply = self.handler(request)
                if reply is None:
                    return
                try:
                    if isinstance(reply, bytes):
                        conn.sendall(reply)
                    else:
                        protocol.send_frame(conn, reply)
                except OSError:
                    return
                if self.close_after_reply:
                    return

    def close(self) -> None:
        self._server.close()
        for conn in self._open:
            with contextlib.suppress(OSError):
                conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
