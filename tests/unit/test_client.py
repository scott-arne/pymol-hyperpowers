import dataclasses
import socket
import threading
import time

import pytest

from pymol_hyperpowers import client, protocol
from support.raw_server import RawServer, ok


def wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def address_of(session):
    return client.SessionAddress.from_record(session.record)


def error_reply(request, error_type):
    return {
        "ok": False,
        "error": {"type": error_type, "message": "no", "traceback": ""},
        "stdout": "",
        "request_id": request.get("request_id"),
    }


@pytest.fixture
def session_client(plugin_session):
    session_client = client.SessionClient(address_of(plugin_session))
    yield session_client
    session_client.close()


# ── against an in-process plugin session ──


def test_call_returns_the_value(session_client):
    assert session_client.call("count_atoms", ["chain A"]) == 2


def test_keyword_arguments_reach_pymol(session_client, fake_cmd):
    session_client.call("count_atoms", ["1ubq"], {"state": 2})
    assert fake_cmd.called("count_atoms")[-1] == ("count_atoms", ("1ubq",), {"state": 2})


def test_a_plugin_error_carries_its_type_message_and_traceback(session_client):
    with pytest.raises(client.PluginError) as caught:
        session_client.call("fail")
    assert caught.value.error_type == "FakeCmdError"
    assert caught.value.message == "Error: something went wrong"
    assert "Traceback" in caught.value.traceback_text


def test_do_iterate_and_code_round_trip(session_client):
    assert session_client.do("fragment ala") == {"output": "ran fragment ala\n", "warnings": []}
    assert session_client.iterate("all", ["name"], -1) == [{"name": "N"}, {"name": "CA"}, {"name": "C"}]
    assert session_client.run_code("print('hi')\nx = 4", "x * 2") == client.Reply(value=8, stdout="hi\n")


def test_parallel_calls_on_one_client_each_get_their_own_response(session_client):
    results = {}

    def work(i):
        results[i] = session_client.run_code("", str(i)).value

    threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert results == {i: i for i in range(8)}


def test_hello_reports_the_session(plugin_session):
    value = client.hello(address_of(plugin_session))
    assert value["session_id"] == plugin_session.session_id
    assert value["objects"] == ["1ubq"]


def test_hello_with_a_rejected_token_means_the_session_is_gone(plugin_session):
    wrong = dataclasses.replace(address_of(plugin_session), token="wrong")
    with pytest.raises(client.SessionGoneError):
        client.hello(wrong)


def test_the_token_stays_out_of_the_address_repr(plugin_session):
    assert plugin_session.token not in repr(address_of(plugin_session))


def test_after_stop_requests_fail_and_then_report_the_session_gone(plugin_session, session_client):
    session_client.call("get_frame")  # opens the kept connection
    plugin_session.stop()
    with pytest.raises((client.SessionGoneError, client.ConnectionDroppedError)):
        session_client.call("get_frame")

    def gone():
        try:
            session_client.call("get_frame")
        except client.SessionGoneError:
            return True
        except client.TransportError:
            return False
        return False

    assert wait_until(gone)
    with pytest.raises(client.SessionGoneError):
        client.hello(address_of(plugin_session))


def test_a_timed_out_running_request_is_interrupted_and_the_next_call_reconnects(session_client, fake_cmd):
    with pytest.raises(client.RequestTimeoutError) as caught:
        session_client.call("wait_for_release", timeout=0.5)
    assert caught.value.outcome == {"interrupted": True, "cancelled": False}
    assert "interrupted" in str(caught.value)
    assert fake_cmd.interrupts == 1
    assert session_client.call("count_atoms", ["chain A"]) == 2


def test_a_timed_out_waiting_request_is_cancelled_and_another_connections_request_is_untouched(
    plugin_session, fake_cmd
):
    address = address_of(plugin_session)
    busy = client.SessionClient(address)
    waiting = client.SessionClient(address)
    thread = threading.Thread(target=lambda: busy.call("wait_for_release", timeout=10))
    thread.start()
    try:
        assert fake_cmd.entered.wait(5)
        with pytest.raises(client.RequestTimeoutError) as caught:
            waiting.call("get_extent", timeout=0.5)
        assert caught.value.outcome == {"interrupted": False, "cancelled": True}
        assert "nothing was run" in str(caught.value)
        assert fake_cmd.interrupts == 0
    finally:
        fake_cmd.release.set()
        thread.join(5)
        busy.close()
        waiting.close()
    assert fake_cmd.called("get_extent") == []


def test_a_request_too_large_to_send_is_refused_before_sending(session_client, fake_cmd, monkeypatch):
    monkeypatch.setattr(protocol, "MAX_FRAME_BYTES", 300)
    with pytest.raises(client.PluginError) as caught:
        session_client.do("fragment ala\n" * 50)
    assert caught.value.error_type == "RequestTooLarge"
    assert fake_cmd.ran == []


# ── against a scripted server ──


def test_a_response_for_another_request_closes_the_connection():
    with RawServer(lambda request: {**ok(request), "request_id": "someone-else"}) as server:
        raw_client = client.SessionClient(server.address())
        with pytest.raises(client.ResponseMismatchError):
            raw_client.call("get_frame")
        with pytest.raises(client.ResponseMismatchError):
            raw_client.call("get_frame")
        raw_client.close()
    assert server.connections == 2


def test_an_oversized_response_is_reported_and_the_connection_closed():
    header = protocol.LENGTH_HEADER.pack(protocol.MAX_FRAME_BYTES + 1)
    with RawServer(lambda request: header) as server:
        raw_client = client.SessionClient(server.address())
        for _ in range(2):
            with pytest.raises(client.PluginError) as caught:
                raw_client.call("get_frame")
            assert caught.value.error_type == "ResponseTooLarge"
        raw_client.close()
    assert server.connections == 2


def test_a_connection_dropped_mid_call_is_an_error_and_the_next_call_reconnects():
    replies = iter([None, 7])

    def handler(request):
        value = next(replies)
        return None if value is None else ok(request, value)

    with RawServer(handler) as server:
        raw_client = client.SessionClient(server.address())
        with pytest.raises(client.ConnectionDroppedError, match="may or may not have run"):
            raw_client.call("alter", ["all", "b=0"])
        assert raw_client.call("get_frame") == 7
        raw_client.close()
    assert server.connections == 2
    assert len(server.requests) == 2  # the dropped request was not sent again


@pytest.mark.parametrize("error_type", ["Unauthorized", "SessionStopped"])
def test_a_rejected_token_or_a_stopped_session_means_the_session_is_gone(error_type):
    with RawServer(lambda request: error_reply(request, error_type)) as server:
        raw_client = client.SessionClient(server.address())
        with pytest.raises(client.SessionGoneError, match="Raw"):
            raw_client.call("get_frame")
        raw_client.close()


def test_an_idle_connection_the_session_closed_is_replaced_before_sending():
    with RawServer(lambda request: ok(request, 1), close_after_reply=True) as server:
        raw_client = client.SessionClient(server.address())
        assert raw_client.call("get_frame") == 1
        time.sleep(0.2)  # let the close reach the client
        assert raw_client.call("get_frame") == 1
        raw_client.close()
    assert server.connections == 2


def test_a_refused_connection_means_the_session_is_gone():
    with RawServer(lambda request: None) as server:
        address = server.address()
    with pytest.raises(client.SessionGoneError, match="refused"):
        client.SessionClient(address).call("get_frame")


def test_hello_that_gets_no_reply_is_a_transport_error_not_a_lost_session():
    with RawServer(lambda request: time.sleep(1) or None) as server, pytest.raises(client.TransportError) as caught:
        client.hello(server.address(), timeout=0.2)
    assert not isinstance(caught.value, client.SessionGoneError)
    assert isinstance(caught.value, client.HelloTimeoutError)


def test_hello_that_cannot_connect_for_another_reason_is_not_a_timeout(monkeypatch):
    def forbidden(*args, **kwargs):
        raise PermissionError(1, "Operation not permitted")  # what a sandbox forbidding loopback raises

    monkeypatch.setattr(client.socket, "create_connection", forbidden)
    with pytest.raises(client.TransportError) as caught:
        client.hello(client.SessionAddress("Franklin", "sid", "127.0.0.1", 9, "token"))
    assert not isinstance(caught.value, client.HelloTimeoutError | client.SessionGoneError)
    assert "Operation not permitted" in str(caught.value)


def test_requests_carry_the_token_and_a_fresh_request_id():
    with RawServer(ok) as server:
        raw_client = client.SessionClient(server.address(token="secret"))
        raw_client.call("get_frame")
        raw_client.call("get_frame")
        raw_client.close()
    first, second = server.requests
    assert first["token"] == "secret"
    assert first["request_id"] != second["request_id"]
    assert first == {**first, "op": "call", "fn": "get_frame", "args": [], "kwargs": {}}


# ── helpers ──


def test_the_pool_keeps_one_client_per_session_and_replaces_it_when_the_address_changes():
    pool = client.ClientPool()
    address = client.SessionAddress("Franklin", "sid", "127.0.0.1", 1, "token")
    first = pool.get(address)
    assert pool.get(address) is first
    moved = dataclasses.replace(address, port=2)
    second = pool.get(moved)
    assert second is not first
    pool.discard("sid")
    assert pool.get(moved) is not second
    pool.close_all()


def test_timeouts_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("PYMOL_HP_TIMEOUT", "12")
    monkeypatch.setenv("PYMOL_HP_SLOW_TIMEOUT", "34")
    assert client.default_timeout() == 12.0
    assert client.slow_timeout() == 34.0
    monkeypatch.setenv("PYMOL_HP_TIMEOUT", "soon")
    assert client.default_timeout() == client.DEFAULT_TIMEOUT_S


def test_a_timeout_whose_interrupt_could_not_be_delivered_says_it_may_still_run():
    text = client.timeout_message("render", 600, None)
    assert "may still be running" in text
    assert "PYMOL_HP_SLOW_TIMEOUT" in text


def test_a_timeout_after_the_request_finished_says_the_result_was_lost():
    assert "already finished" in client.timeout_message("do", 60, {"interrupted": False, "cancelled": False})


# ── the per-call timeout bounds the whole call ──


def test_a_call_queued_behind_another_times_out_in_its_own_budget_and_sends_nothing():
    release = threading.Event()

    def handler(request):
        if request["op"] == "interrupt":
            return ok(request, {"interrupted": True, "cancelled": False})
        release.wait(5)
        return ok(request, "done")

    with RawServer(handler) as server:
        shared = client.SessionClient(server.address())
        first = threading.Thread(target=lambda: shared.call("slow", timeout=10))
        first.start()
        try:
            assert wait_until(lambda: len(server.requests) == 1)
            threading.Timer(1.5, release.set).start()  # frees the lock late, so a waiting call would then run
            started = time.monotonic()
            with pytest.raises(client.RequestTimeoutError) as caught:
                shared.call("queued", timeout=0.3)
            assert time.monotonic() - started < 1.0
            assert "nothing was sent" in str(caught.value)
            assert "already finished" not in str(caught.value)
        finally:
            release.set()
            first.join(5)
            shared.close()
    assert [request["op"] for request in server.requests] == ["call"]
    assert server.requests[0]["fn"] == "slow"


def test_a_stalled_interrupt_does_not_hold_up_a_call_queued_behind_the_timed_out_one(monkeypatch):
    stall = threading.Event()
    interrupt_bound = 0.6

    def handler(request):
        if request["op"] == "interrupt":
            stall.wait(5)  # the endpoint accepts the interrupt but answers late
            return ok(request, {"interrupted": True, "cancelled": False})
        if request["fn"] == "slow":
            time.sleep(5)
        return ok(request, "fast")

    real_send_interrupt = client.send_interrupt
    monkeypatch.setattr(
        client,
        "send_interrupt",
        lambda address, target, timeout=interrupt_bound: real_send_interrupt(address, target, timeout),
    )
    with RawServer(handler) as server:
        shared = client.SessionClient(server.address())
        timed_out = []

        def first_call():
            started = time.monotonic()
            with pytest.raises(client.RequestTimeoutError):
                shared.call("slow", timeout=0.2)
            timed_out.append(time.monotonic() - started)

        first = threading.Thread(target=first_call)
        first.start()
        try:
            assert wait_until(lambda: any(r["op"] == "interrupt" for r in server.requests))
            started = time.monotonic()
            assert shared.call("quick", timeout=0.4) == "fast"  # must not wait for the stalled interrupt
            assert time.monotonic() - started < 0.4
        finally:
            first.join(5)
            stall.set()
            shared.close()
    # The timed-out call itself is bounded by its timeout plus the interrupt's bound.
    assert timed_out[0] < 0.2 + interrupt_bound + 0.4


def test_an_interrupt_reply_for_another_request_is_not_trusted():
    reply = {"interrupted": True, "cancelled": False}
    with RawServer(lambda request: {**ok(request, reply), "request_id": "other"}) as server:
        assert client.send_interrupt(server.address(), "target") is None


def test_an_interrupt_reply_that_echoes_its_request_is_used():
    with RawServer(lambda request: ok(request, {"interrupted": True, "cancelled": False})) as server:
        assert client.send_interrupt(server.address(), "target") == {"interrupted": True, "cancelled": False}


def test_a_send_that_times_out_is_reported_as_not_sent_and_no_interrupt_is_sent():
    # A listener that never reads: a frame larger than the socket buffers cannot be sent whole.
    listener = socket.create_server(("127.0.0.1", 0))
    accepted = []
    threading.Thread(target=lambda: accepted.append(listener.accept()), daemon=True).start()
    address = client.SessionAddress("Mute", "mute", "127.0.0.1", listener.getsockname()[1], "t")
    mute = client.SessionClient(address)
    try:
        with pytest.raises(client.RequestTimeoutError) as caught:
            mute.request("exec", {"code": "x" * (12 * 1024 * 1024)}, timeout=0.5, label="run")
        assert "already finished" not in str(caught.value)
        assert "nothing was sent" in str(caught.value)
        assert len(accepted) == 1  # an interrupt would be a second connection; this listener never accepts it
    finally:
        mute.close()
        for conn, _ in accepted:
            conn.close()
        listener.close()
