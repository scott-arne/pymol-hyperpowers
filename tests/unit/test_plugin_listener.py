import socket
import threading
import time
import uuid

import pytest

from pymol_hyperpowers import plugin

TOKEN = "test-token"
RECORD = {
    "session_id": "6f1c-session",
    "name": "Franklin",
    "started_at": "2026-11-20T10:42:07.512Z",
    "pymol_version": "3.1.9",
}


class RecordingGuard:
    def __init__(self):
        self.events = []

    def begin(self):
        self.events.append("begin")

    def end(self):
        self.events.append("end")

    def tick(self):
        pass

    def release(self):
        self.events.append("release")


def in_background(target):
    result = {}

    def runner():
        result["value"] = target()

    thread = threading.Thread(target=runner, daemon=True)
    thread.start()
    return thread, result


def wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def request(op, token=TOKEN, request_id=None, **fields):
    message = {"op": op, "token": token, **fields}
    if op != "hello":
        message["request_id"] = request_id or uuid.uuid4().hex
    return message


def exchange(sock, message):
    plugin.send_frame(sock, message)
    return plugin.recv_frame(sock)


def connect(listener):
    return socket.create_connection((plugin.LISTEN_HOST, listener.port), timeout=5)


def closed_or_cancelled(sock):
    try:
        response = plugin.recv_frame(sock)
    except (OSError, ValueError):
        return True
    return response["error"]["type"] == "Cancelled"


@pytest.fixture
def listener(fake_cmd):
    listener = plugin.Listener(RecordingGuard())
    listener.start(TOKEN, dict(RECORD))
    yield listener
    fake_cmd.release.set()
    listener.stop()


def run_long(tracker, fake_cmd, request_id="long"):
    thread, result = in_background(
        lambda: tracker.run(request_id, lambda: plugin.ok_response(fake_cmd.wait_for_release()))
    )
    assert fake_cmd.entered.wait(5)
    return thread, result


# ── ExecutionTracker ──


def test_requests_run_one_at_a_time(fake_cmd):
    tracker = plugin.ExecutionTracker()
    first, _ = run_long(tracker, fake_cmd)
    second, result = in_background(lambda: tracker.run("next", lambda: plugin.ok_response("next ran")))
    assert wait_until(lambda: tracker.is_waiting("next"))
    assert "value" not in result
    fake_cmd.release.set()
    second.join(5)
    first.join(5)
    assert result["value"]["value"] == "next ran"


def test_interrupting_the_running_request_interrupts_pymol_then_clears_its_flag(fake_cmd):
    tracker = plugin.ExecutionTracker()
    thread, result = run_long(tracker, fake_cmd)
    assert tracker.running == "long"
    assert tracker.interrupt("long") == {"interrupted": True, "cancelled": False}
    thread.join(5)
    assert result["value"]["value"] == "released"
    assert fake_cmd.interrupts == 1
    assert fake_cmd._cmd.interrupt_values == [0]
    assert tracker.running is None


def test_interrupting_a_waiting_request_cancels_it_without_running_it_or_interrupting_pymol(fake_cmd):
    tracker = plugin.ExecutionTracker()
    first, _ = run_long(tracker, fake_cmd)
    ran = []
    second, result = in_background(lambda: tracker.run("next", lambda: ran.append(1) or plugin.ok_response(None)))
    assert wait_until(lambda: tracker.is_waiting("next"))
    assert tracker.interrupt("next") == {"interrupted": False, "cancelled": True}
    second.join(5)
    assert result["value"]["error"]["type"] == "Cancelled"
    assert "nothing was run" in result["value"]["error"]["message"]
    assert ran == []
    assert fake_cmd.interrupts == 0
    fake_cmd.release.set()
    first.join(5)


def test_interrupting_a_finished_or_unknown_request_does_nothing(fake_cmd):
    tracker = plugin.ExecutionTracker()
    tracker.run("done", lambda: plugin.ok_response(1))
    assert tracker.interrupt("done") == {"interrupted": False, "cancelled": False}
    assert tracker.interrupt("never-sent") == {"interrupted": False, "cancelled": False}
    assert fake_cmd.interrupts == 0
    assert fake_cmd._cmd.interrupt_values == []


def test_an_uninterrupted_request_leaves_pymols_interrupt_flag_alone(fake_cmd):
    plugin.ExecutionTracker().run("plain", lambda: plugin.ok_response(1))
    assert fake_cmd._cmd.interrupt_values == []


def test_a_request_id_already_in_use_is_refused(fake_cmd):
    tracker = plugin.ExecutionTracker()
    first, _ = run_long(tracker, fake_cmd)
    assert tracker.run("long", lambda: plugin.ok_response(1))["error"]["type"] == "BadRequest"
    fake_cmd.release.set()
    first.join(5)


def test_close_cancels_waiting_requests_and_refuses_new_ones_while_the_running_one_finishes(fake_cmd):
    tracker = plugin.ExecutionTracker()
    first, first_result = run_long(tracker, fake_cmd)
    ran = []
    second, result = in_background(lambda: tracker.run("next", lambda: ran.append(1) or plugin.ok_response(None)))
    assert wait_until(lambda: tracker.is_waiting("next"))
    tracker.close()
    second.join(5)
    assert result["value"]["error"]["type"] == "Cancelled"
    assert tracker.run("late", lambda: ran.append(2) or plugin.ok_response(None))["error"]["type"] == "Cancelled"
    assert ran == []
    fake_cmd.release.set()
    first.join(5)
    assert first_result["value"]["value"] == "released"


# ── dispatch ──


def test_a_wrong_or_missing_token_is_refused_and_the_request_id_echoed(listener, fake_cmd):
    wrong = listener.dispatch(request("call", token="nope", request_id="r1", fn="get_extent", args=[], kwargs={}))
    assert wrong["error"]["type"] == "Unauthorized"
    assert wrong["request_id"] == "r1"
    missing = {"op": "call", "request_id": "r2", "fn": "get_extent", "args": [], "kwargs": {}}
    assert listener.dispatch(missing)["error"]["type"] == "Unauthorized"
    assert fake_cmd.called("get_extent") == []


def test_a_non_ascii_token_is_refused_rather_than_crashing(listener):
    assert listener.dispatch(request("hello", token="tökén"))["error"]["type"] == "Unauthorized"


def test_hello_reports_identity_and_objects(listener):
    response = listener.dispatch(request("hello"))
    assert response["ok"] is True
    assert response["request_id"] is None
    assert response["value"] == {
        "session_id": "6f1c-session",
        "name": "Franklin",
        "protocol": plugin.PROTOCOL_VERSION,
        "plugin_version": plugin.PLUGIN_VERSION,
        "pymol_version": "3.1.9",
        "started_at": "2026-11-20T10:42:07.512Z",
        "objects": ["1ubq"],
        "busy": False,
    }


def test_hello_reports_busy_when_pymol_holds_its_api_lock(listener, fake_cmd):
    holding = threading.Event()
    release = threading.Event()

    def hold():
        with fake_cmd.lock_api:
            holding.set()
            release.wait(5)

    holder = threading.Thread(target=hold)
    holder.start()
    holding.wait(5)
    try:
        started = time.monotonic()
        value = listener.dispatch(request("hello"))["value"]
        assert time.monotonic() - started < 2
    finally:
        release.set()
        holder.join(5)
    assert value["objects"] is None
    assert value["busy"] is True
    assert value["name"] == "Franklin"


def test_hello_answers_while_another_request_holds_the_execution_lock(listener, fake_cmd):
    thread, _ = in_background(
        lambda: listener.dispatch(request("call", request_id="long", fn="wait_for_release", args=[], kwargs={}))
    )
    assert fake_cmd.entered.wait(5)
    assert listener.dispatch(request("hello"))["ok"] is True
    fake_cmd.release.set()
    thread.join(5)


def test_a_request_without_a_request_id_is_refused(listener, fake_cmd):
    message = {"op": "call", "token": TOKEN, "fn": "get_extent", "args": [], "kwargs": {}}
    assert listener.dispatch(message)["error"]["type"] == "BadRequest"
    assert fake_cmd.called("get_extent") == []


def test_an_unknown_op_is_refused(listener):
    assert listener.dispatch(request("explode"))["error"]["type"] == "BadRequest"


def test_call_is_routed_and_its_request_id_echoed(listener):
    response = listener.dispatch(request("call", request_id="r9", fn="count_atoms", args=["chain A"], kwargs={}))
    assert response == {"ok": True, "value": 2, "stdout": "", "request_id": "r9"}


def test_do_and_exec_are_routed(listener):
    assert listener.dispatch(request("do", commands="fragment ala"))["value"]["output"] == "ran fragment ala\n"
    assert listener.dispatch(request("exec", code="x = 2", return_expr="x + 1"))["value"] == 3


def test_a_handler_exception_becomes_an_error_response(listener, monkeypatch):
    def broken(_request):
        raise RuntimeError("handler broke")

    monkeypatch.setattr(plugin, "handle_iterate", broken)
    response = listener.dispatch(request("iterate", selection="all", properties=["name"], state=-1))
    assert response["error"]["type"] == "RuntimeError"
    assert response["error"]["message"] == "handler broke"


def test_a_stopped_session_refuses_everything_even_with_the_right_token(listener, fake_cmd):
    listener.stop()
    response = listener.dispatch(request("call", request_id="r1", fn="get_extent", args=[], kwargs={}))
    assert response["error"]["type"] == "SessionStopped"
    assert listener.dispatch(request("hello"))["error"]["type"] == "SessionStopped"
    assert fake_cmd.called("get_extent") == []


def test_requests_count_as_activity_for_the_app_nap_guard_but_hello_does_not(listener):
    listener.dispatch(request("hello"))
    assert listener.guard.events == []
    listener.dispatch(request("call", fn="get_frame", args=[], kwargs={}))
    assert listener.guard.events == ["begin", "end"]


# ── over TCP ──


def test_one_connection_carries_requests_in_turn(listener):
    with connect(listener) as sock:
        first = exchange(sock, request("call", request_id="a", fn="get_extent", args=[], kwargs={}))
        second = exchange(sock, request("call", request_id="b", fn="get_chains", args=[], kwargs={}))
    assert first["request_id"] == "a"
    assert first["value"] == [[0.0, 0.0, 0.0], [1.0, 2.0, 3.0]]
    assert second["request_id"] == "b"
    assert second["value"] == ["A", "B"]


def test_an_oversized_request_is_answered_and_the_connection_closed(listener):
    with connect(listener) as sock:
        sock.sendall(plugin.LENGTH_HEADER.pack(plugin.MAX_FRAME_BYTES + 1))
        response = plugin.recv_frame(sock)
        assert response["error"]["type"] == "RequestTooLarge"
        assert sock.recv(1) == b""


def test_a_frame_that_is_not_a_json_object_is_refused_and_the_connection_kept(listener):
    with connect(listener) as sock:
        body = b"[1, 2]"
        sock.sendall(plugin.LENGTH_HEADER.pack(len(body)) + body)
        assert plugin.recv_frame(sock)["error"]["type"] == "BadRequest"
        assert exchange(sock, request("hello"))["ok"] is True


def test_an_oversized_response_becomes_a_response_too_large_error(listener, monkeypatch):
    monkeypatch.setattr(plugin, "MAX_FRAME_BYTES", 2000)
    with connect(listener) as sock:
        response = exchange(sock, request("exec", request_id="big", code="", return_expr="'x' * 5000"))
    assert response["error"]["type"] == "ResponseTooLarge"
    assert response["request_id"] == "big"


def test_interrupt_from_another_connection_reaches_only_the_request_it_names(listener, fake_cmd):
    with connect(listener) as busy, connect(listener) as other:
        plugin.send_frame(busy, request("call", request_id="long", fn="wait_for_release", args=[], kwargs={}))
        assert fake_cmd.entered.wait(5)
        unrelated = exchange(other, request("interrupt", target_request_id="someone-else"))
        assert unrelated["value"] == {"interrupted": False, "cancelled": False}
        assert fake_cmd.interrupts == 0
        targeted = exchange(other, request("interrupt", target_request_id="long"))
        assert targeted["value"] == {"interrupted": True, "cancelled": False}
        response = plugin.recv_frame(busy)
    assert response["request_id"] == "long"
    assert response["value"] == "released"
    assert fake_cmd._cmd.interrupt_values == [0]


def test_connections_are_counted(listener):
    first = connect(listener)
    second = connect(listener)
    try:
        assert wait_until(lambda: listener.connection_count() == 2)
        first.close()
        assert wait_until(lambda: listener.connection_count() == 1)
    finally:
        first.close()
        second.close()


def test_stop_closes_every_connection_and_the_listening_socket(listener):
    sock = connect(listener)
    assert wait_until(lambda: listener.connection_count() == 1)
    listener.stop()
    with sock:
        assert sock.recv(1) == b""

    def refused():
        try:
            socket.create_connection((plugin.LISTEN_HOST, listener.port), timeout=1).close()
        except OSError:
            return True
        return False

    assert wait_until(refused)


def test_stop_cancels_a_waiting_request_which_never_runs(listener, fake_cmd):
    with connect(listener) as busy, connect(listener) as waiting:
        plugin.send_frame(busy, request("call", request_id="long", fn="wait_for_release", args=[], kwargs={}))
        assert fake_cmd.entered.wait(5)
        plugin.send_frame(waiting, request("call", request_id="queued", fn="get_extent", args=[], kwargs={}))
        assert wait_until(lambda: listener.tracker.is_waiting("queued"))
        listener.stop()
        assert closed_or_cancelled(waiting)
        fake_cmd.release.set()
        assert wait_until(lambda: listener.tracker.running is None)
    assert fake_cmd.called("get_extent") == []
    assert listener.guard.events[-1] == "end"
    assert "release" in listener.guard.events


# ── unauthenticated connections ──


@pytest.fixture
def quick_listener(fake_cmd, monkeypatch):
    monkeypatch.setattr(plugin, "AUTH_DEADLINE_S", 0.4)
    monkeypatch.setattr(plugin, "ACCEPT_POLL_S", 0.02)
    monkeypatch.setattr(plugin, "MAX_UNAUTHENTICATED", 3)
    listener = plugin.Listener(RecordingGuard())
    listener.start(TOKEN, dict(RECORD))
    yield listener
    listener.stop()


def is_closed_by_listener(sock, within=3.0):
    sock.settimeout(within)
    try:
        return sock.recv(1) == b""
    except ConnectionResetError:
        return True
    except TimeoutError:
        return False


def test_a_silent_peer_is_closed_at_the_deadline_and_no_longer_counted(quick_listener):
    sock = connect(quick_listener)
    with sock:
        assert wait_until(lambda: quick_listener.connection_count() == 1)
        assert is_closed_by_listener(sock)
    assert wait_until(lambda: quick_listener.connection_count() == 0)


def test_a_peer_trickling_a_frame_a_byte_at_a_time_is_still_closed_at_the_deadline(quick_listener):
    body = b'{"op":"hello","token":"' + TOKEN.encode() + b'"}'
    frame = plugin.LENGTH_HEADER.pack(len(body)) + body
    with connect(quick_listener) as sock:
        started = time.monotonic()
        closed = False
        for byte in frame:
            try:
                sock.sendall(bytes([byte]))
            except OSError:
                closed = True
                break
            time.sleep(0.1)
        assert closed or is_closed_by_listener(sock)
        assert time.monotonic() - started < 2.5
    assert wait_until(lambda: quick_listener.connection_count() == 0)


def test_a_wrong_token_does_not_authenticate_the_connection(quick_listener):
    with connect(quick_listener) as sock:
        assert exchange(sock, request("hello", token="nope"))["error"]["type"] == "Unauthorized"
        assert is_closed_by_listener(sock)


def test_connections_beyond_the_cap_are_closed_and_a_valid_client_gets_in_once_they_clear(quick_listener):
    idlers = [connect(quick_listener) for _ in range(3)]
    try:
        assert wait_until(lambda: quick_listener.connection_count() == 3)
        excess = connect(quick_listener)
        with excess:
            assert is_closed_by_listener(excess, within=0.3)
        assert quick_listener.connection_count() <= 3
        assert all(is_closed_by_listener(sock) for sock in idlers)
        assert wait_until(lambda: quick_listener.connection_count() == 0)
        with connect(quick_listener) as sock:
            assert exchange(sock, request("hello"))["ok"] is True
    finally:
        for sock in idlers:
            sock.close()


def test_an_authenticated_connection_stays_open_and_served_past_the_deadline(quick_listener):
    with connect(quick_listener) as sock:
        assert exchange(sock, request("hello"))["ok"] is True
        time.sleep(plugin.AUTH_DEADLINE_S * 3)
        assert exchange(sock, request("call", fn="get_extent", args=[], kwargs={}))["ok"] is True
        assert quick_listener.connection_count() == 1


def test_authenticated_connections_do_not_count_toward_the_cap(quick_listener):
    socks = []
    try:
        for _ in range(5):
            socks.append(connect(quick_listener))
            assert exchange(socks[-1], request("hello"))["ok"] is True
        assert wait_until(lambda: quick_listener.connection_count() == 5)
    finally:
        for sock in socks:
            sock.close()
