"""One TCP connection to one PyMOL session: framing, request IDs, timeouts and interrupt."""

from __future__ import annotations

import contextlib
import os
import select
import socket
import threading
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from pymol_hyperpowers.protocol import FrameTooLargeError, encode_frame, recv_frame, send_frame

DEFAULT_TIMEOUT_S = 60.0
DEFAULT_SLOW_TIMEOUT_S = 600.0
CONNECT_TIMEOUT_S = 5.0
HELLO_TIMEOUT_S = 2.0
INTERRUPT_TIMEOUT_S = 5.0
# Plugin error types that mean the session will not serve this client again.
GONE_ERROR_TYPES = frozenset({"Unauthorized", "SessionStopped"})


def _env_seconds(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    try:
        value = float(raw) if raw else default
    except ValueError:
        return default
    return value if value > 0 else default


def default_timeout() -> float:
    """``PYMOL_HP_TIMEOUT``, default 60 s: how long a call waits for its response."""
    return _env_seconds("PYMOL_HP_TIMEOUT", DEFAULT_TIMEOUT_S)


def slow_timeout() -> float:
    """``PYMOL_HP_SLOW_TIMEOUT``, default 600 s.

    The wait for ``do``, ``run``, ``render``, ``save``, ``fetch``, ``load`` and ray-traced screenshots.
    """
    return _env_seconds("PYMOL_HP_SLOW_TIMEOUT", DEFAULT_SLOW_TIMEOUT_S)


@dataclass(frozen=True)
class SessionAddress:
    """Where a session listens and the token it expects."""

    name: str
    session_id: str
    host: str
    port: int
    token: str = field(repr=False)

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> SessionAddress:
        """The address in a parsed session record."""
        return cls(
            name=str(record["name"]),
            session_id=str(record["session_id"]),
            host=str(record["host"]),
            port=int(record["port"]),
            token=str(record["token"]),
        )


@dataclass(frozen=True)
class Reply:
    """A successful response: the value and what PyMOL printed."""

    value: Any
    stdout: str


class PluginError(Exception):
    """The plugin answered with an error, or a frame was too large to send or receive."""

    def __init__(self, error_type: str, message: str, traceback_text: str = "", stdout: str = "") -> None:
        super().__init__(f"{error_type}: {message}")
        self.error_type = error_type
        self.message = message
        self.traceback_text = traceback_text
        self.stdout = stdout


class TransportError(Exception):
    """Talking to the session failed."""


class SessionGoneError(TransportError):
    """The session refused the connection, rejected the token, or was stopped."""

    def __init__(self, name: str, reason: str) -> None:
        super().__init__(f'PyMOL session "{name}" is gone ({reason}).')
        self.name = name
        self.reason = reason


class HelloTimeoutError(TransportError):
    """``hello`` got no reply in time: the session accepted the connection but did not answer."""


class ConnectionDroppedError(TransportError):
    """The connection broke after the request was sent; it may or may not have run."""


class ResponseMismatchError(TransportError):
    """A response carried another request's ID; the connection was closed."""


class RequestTimeoutError(TransportError):
    """No response in time.

    ``outcome`` is the interrupt's reply, or None if it could not be sent. ``sent`` is False when the
    time ran out before the whole request reached the session, so nothing ran and no interrupt was sent.
    """

    def __init__(self, what: str, timeout: float, outcome: dict[str, bool] | None, *, sent: bool = True) -> None:
        super().__init__(timeout_message(what, timeout, outcome, sent=sent))
        self.what = what
        self.timeout = timeout
        self.outcome = outcome
        self.sent = sent


def timeout_message(what: str, timeout: float, outcome: dict[str, bool] | None, *, sent: bool = True) -> str:
    """The error text for a timed-out request, from what the interrupt found."""
    hint = " PYMOL_HP_TIMEOUT and PYMOL_HP_SLOW_TIMEOUT set these waits."
    if not sent:
        return (
            f"{what} could not be sent within {timeout:g} s, waiting for an earlier request on the same "
            f"connection or for the connection itself; nothing was sent and nothing was run.{hint}"
        )
    head = f"{what} got no response within {timeout:g} s"
    if outcome is None:
        return (
            f"{head}, and the interrupt could not be delivered. It may still be running in PyMOL; "
            f"check before re-sending.{hint}"
        )
    if outcome["interrupted"]:
        return (
            f"{head}. It was still running, so PyMOL was interrupted: long C-level work such as ray tracing stops, "
            "but a Python loop may keep running. A command typed in the PyMOL window at the same time may have "
            f"been interrupted too.{hint}"
        )
    if outcome["cancelled"]:
        return f"{head} while waiting for another request to finish, so it was cancelled; nothing was run.{hint}"
    return (
        f"{head}, and had already finished when the interrupt arrived, so its result was lost. "
        f"Check PyMOL's state before re-sending.{hint}"
    )


def _error_fields(response: Mapping[str, Any]) -> tuple[str, str, str]:
    error = response.get("error")
    error = error if isinstance(error, dict) else {}
    return str(error.get("type") or "Error"), str(error.get("message") or ""), str(error.get("traceback") or "")


def _one_shot(address: SessionAddress, message: dict[str, Any], timeout: float) -> dict[str, Any]:
    """Send one request on a new connection and read its response."""
    with socket.create_connection((address.host, address.port), timeout=timeout) as sock:
        send_frame(sock, message)
        return recv_frame(sock)


def hello(address: SessionAddress, timeout: float = HELLO_TIMEOUT_S) -> dict[str, Any]:
    """Send ``hello`` on a short-lived connection.

    :returns: The plugin's hello value.
    :raises SessionGoneError: When the connection is refused, or the token rejected or the session stopped.
    :raises HelloTimeoutError: When no reply arrives within ``timeout``.
    :raises TransportError: For anything else, such as a sandbox that forbids the connection.
    """
    try:
        response = _one_shot(address, {"op": "hello", "token": address.token}, timeout)
    except ConnectionRefusedError as e:
        raise SessionGoneError(address.name, "connection refused") from e
    except TimeoutError as e:
        raise HelloTimeoutError(f'hello to PyMOL session "{address.name}" got no reply within {timeout:g} s') from e
    except (OSError, ValueError) as e:
        raise TransportError(f'hello to PyMOL session "{address.name}" failed: {e}') from e
    if response.get("ok") is not True:
        error_type, message, traceback_text = _error_fields(response)
        if error_type in GONE_ERROR_TYPES:
            raise SessionGoneError(address.name, f"{error_type}: {message}")
        raise PluginError(error_type, message, traceback_text)
    value = response.get("value")
    if not isinstance(value, dict):
        raise TransportError(f'hello from PyMOL session "{address.name}" did not return an object')
    return value


def send_interrupt(
    address: SessionAddress, target_request_id: str, timeout: float = INTERRUPT_TIMEOUT_S
) -> dict[str, bool] | None:
    """Ask the session to interrupt or cancel ``target_request_id``, on a short-lived connection; best effort.

    :returns: ``{"interrupted", "cancelled"}`` as the plugin answered, or None if it could not be asked.
    """
    message = {
        "op": "interrupt",
        "token": address.token,
        "request_id": str(uuid.uuid4()),
        "target_request_id": target_request_id,
    }
    try:
        response = _one_shot(address, message, timeout)
    except (OSError, ValueError):
        return None
    value = response.get("value")
    if response.get("request_id") != message["request_id"]:
        return None  # a stale or foreign reply says nothing about this interrupt
    if response.get("ok") is not True or not isinstance(value, dict):
        return None
    return {"interrupted": bool(value.get("interrupted")), "cancelled": bool(value.get("cancelled"))}


def _still_open(sock: socket.socket) -> bool:
    """False when the session closed an idle connection: an idle connection has nothing to read."""
    try:
        readable, _, _ = select.select([sock], [], [], 0)
    except (OSError, ValueError):
        return False
    return not readable


class SessionClient:
    """One kept connection to one session, opened lazily and reopened after a failure.

    A lock covers each whole send-and-receive, so the connection carries one request at a time
    even when tool calls arrive in parallel.
    """

    def __init__(self, address: SessionAddress) -> None:
        self.address = address
        self._lock = threading.Lock()
        self._sock: socket.socket | None = None

    def close(self) -> None:
        """Close the connection; the next request opens a new one."""
        with self._lock:
            self._close_locked()

    def _close_locked(self) -> None:
        if self._sock is not None:
            with contextlib.suppress(OSError):
                self._sock.close()
            self._sock = None

    def _connection_locked(self, budget: float) -> socket.socket:
        """The open connection, connecting within ``CONNECT_TIMEOUT_S`` or ``budget``, whichever is less.

        :raises TimeoutError: When ``budget`` ran out first, so the caller reports a timeout.
        """
        if self._sock is not None and not _still_open(self._sock):
            self._close_locked()  # nothing was sent on it yet, so reconnecting is not a retry
        if self._sock is None:
            if budget <= 0:
                raise TimeoutError
            connect_timeout = min(CONNECT_TIMEOUT_S, budget)
            try:
                self._sock = socket.create_connection((self.address.host, self.address.port), timeout=connect_timeout)
            except ConnectionRefusedError as e:
                raise SessionGoneError(self.address.name, "connection refused") from e
            except TimeoutError:
                if connect_timeout < CONNECT_TIMEOUT_S:
                    raise
                where = f"{self.address.host}:{self.address.port}"
                raise TransportError(
                    f'cannot connect to PyMOL session "{self.address.name}" at {where}: timed out'
                ) from None
            except OSError as e:
                where = f"{self.address.host}:{self.address.port}"
                raise TransportError(f'cannot connect to PyMOL session "{self.address.name}" at {where}: {e}') from e
        return self._sock

    def request(
        self, op: str, fields: Mapping[str, Any], timeout: float | None = None, label: str | None = None
    ) -> Reply:
        """Send one request and wait for its response.

        :param timeout: Seconds the call may take, from queueing to the response or the timeout; defaults to
            ``default_timeout()``. After a timeout on a fully sent request, a best-effort interrupt of at most
            ``INTERRUPT_TIMEOUT_S`` follows before the error is raised, as the spec requires the error to
            report its reply.
        :param label: What error messages call the request; defaults to ``op``.
        :raises PluginError: When the plugin answers with an error, or a frame is too large.
        :raises SessionGoneError: When the session refuses the connection, rejects the token, or was stopped.
        :raises RequestTimeoutError: When no response arrives in time; the request was interrupted or cancelled.
        :raises ConnectionDroppedError: When the connection breaks after sending.
        :raises ResponseMismatchError: When the response carries another request's ID.
        :raises TransportError: When the session cannot be reached for another reason.
        """
        wait = default_timeout() if timeout is None else timeout
        what = label or op
        request_id = str(uuid.uuid4())
        try:
            frame = encode_frame({**fields, "op": op, "token": self.address.token, "request_id": request_id})
        except FrameTooLargeError as e:
            raise PluginError(
                "RequestTooLarge", f"{e}. Send less in one request, for example fewer lines or a narrower selection."
            ) from e
        deadline = time.monotonic() + wait
        # The budget covers the lock wait, the connect and the send; a call that cannot start in time has not run.
        if not self._lock.acquire(timeout=max(wait, 0)):
            raise RequestTimeoutError(what, wait, None, sent=False)
        timed_out = False
        try:
            try:
                sock = self._connection_locked(deadline - time.monotonic())
            except TimeoutError:
                raise RequestTimeoutError(what, wait, None, sent=False) from None
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RequestTimeoutError(what, wait, None, sent=False)
            try:
                sock.settimeout(remaining)
                try:
                    sock.sendall(frame)
                except TimeoutError:
                    # sendall's timeout bounds the whole send, so only part of the frame went out. The plugin
                    # drops a partial frame at end-of-stream without running it, so no interrupt is needed.
                    self._close_locked()
                    raise RequestTimeoutError(what, wait, None, sent=False) from None
                sock.settimeout(max(deadline - time.monotonic(), 0.001))
                response = recv_frame(sock)
            except TimeoutError:
                self._close_locked()  # a late response would otherwise be read as the next request's
                timed_out = True
                response = {}
            except FrameTooLargeError as e:
                self._close_locked()
                raise PluginError(
                    "ResponseTooLarge", f"{e}. Ask for less, for example a narrower selection or fewer properties."
                ) from e
            except (OSError, ValueError) as e:
                self._close_locked()
                raise ConnectionDroppedError(
                    f'the connection to PyMOL session "{self.address.name}" dropped during {what} ({e}); '
                    "it may or may not have run."
                ) from e
            if not timed_out and response.get("request_id") != request_id:
                self._close_locked()
                raise ResponseMismatchError(
                    f'PyMOL session "{self.address.name}" answered a different request during {what}; '
                    "the connection was closed and the result is unknown."
                )
        finally:
            self._lock.release()
        if timed_out:
            # Sent after the lock is released: the connection is closed and the interrupt names this request
            # alone, so a queued call may reconnect and run meanwhile instead of waiting out a slow endpoint.
            raise RequestTimeoutError(what, wait, send_interrupt(self.address, request_id))
        if response.get("ok") is True:
            return Reply(response.get("value"), str(response.get("stdout") or ""))
        error_type, message, traceback_text = _error_fields(response)
        if error_type in GONE_ERROR_TYPES:
            self.close()
            raise SessionGoneError(self.address.name, f"{error_type}: {message}")
        raise PluginError(error_type, message, traceback_text, str(response.get("stdout") or ""))

    def call(
        self,
        fn: str,
        args: Sequence[Any] = (),
        kwargs: Mapping[str, Any] | None = None,
        timeout: float | None = None,
    ) -> Any:
        """Run one public ``cmd`` function in PyMOL.

        :returns: Its serialised return value.
        """
        return self.request("call", {"fn": fn, "args": list(args), "kwargs": dict(kwargs or {})}, timeout, fn).value

    def iterate(self, selection: str, properties: Sequence[str], state: int, timeout: float | None = None) -> Any:
        """Collect atom properties.

        :returns: One dict per atom.
        """
        fields = {"selection": selection, "properties": list(properties), "state": state}
        return self.request("iterate", fields, timeout).value

    def do(self, commands: str, timeout: float | None = None) -> Any:
        """Run PyMOL command-language text on the main thread.

        :returns: ``{"output", "warnings"}``.
        """
        return self.request("do", {"commands": commands}, slow_timeout() if timeout is None else timeout).value

    def run_code(self, code: str, return_expr: str | None, timeout: float | None = None) -> Reply:
        """Execute Python inside PyMOL on the main thread.

        :returns: The value of ``return_expr`` (None without one) and the captured output.
        """
        fields = {"code": code, "return_expr": return_expr or None}
        return self.request("exec", fields, slow_timeout() if timeout is None else timeout, "run")


class ClientPool:
    """One ``SessionClient`` per session, keyed by session ID."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._clients: dict[str, SessionClient] = {}

    def get(self, address: SessionAddress) -> SessionClient:
        """The client for ``address``, replacing one kept for an older address of the same session."""
        with self._lock:
            existing = self._clients.get(address.session_id)
            if existing is not None and existing.address == address:
                return existing
            if existing is not None:
                existing.close()
            created = SessionClient(address)
            self._clients[address.session_id] = created
            return created

    def discard(self, session_id: str) -> None:
        """Close and forget the client for a session that is gone."""
        with self._lock:
            existing = self._clients.pop(session_id, None)
        if existing is not None:
            existing.close()

    def close_all(self) -> None:
        """Close every client."""
        with self._lock:
            clients = list(self._clients.values())
            self._clients.clear()
        for each in clients:
            each.close()
