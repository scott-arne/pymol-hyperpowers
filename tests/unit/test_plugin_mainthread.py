import threading

import pytest

from pymol_hyperpowers import plugin


def run_in_thread(target):
    result = {}

    def runner():
        result["value"] = target()

    thread = threading.Thread(target=runner)
    thread.start()
    thread.join(5)
    return result["value"]


def test_a_job_runs_on_the_main_thread_and_returns_its_value(fake_cmd):
    assert plugin.on_main_thread(threading.get_ident) == fake_cmd.main_thread_ident
    assert fake_cmd.main_thread_ident != threading.get_ident()


def test_a_job_exception_reaches_the_caller(fake_cmd):
    def boom():
        raise KeyError("missing")

    with pytest.raises(KeyError, match="missing"):
        plugin.on_main_thread(boom)


def test_a_main_thread_exit_becomes_a_runtime_error(fake_cmd):
    def leave():
        raise SystemExit(3)

    with pytest.raises(RuntimeError, match="SystemExit"):
        plugin.on_main_thread(leave)


def test_a_job_the_main_thread_never_starts_is_cancelled_and_never_runs(fake_cmd):
    fake_cmd.stop_main_thread()
    ran = []
    with pytest.raises(plugin.MainThreadTimeoutError, match="nothing was run"):
        plugin.on_main_thread(lambda: ran.append(1), start_timeout=0.2)
    fake_cmd.start_main_thread()  # the stale queued line runs now and must do nothing
    plugin.on_main_thread(lambda: None)
    assert ran == []
    assert plugin._job_registry() == {}


def test_an_api_lock_held_past_the_start_timeout_runs_nothing(fake_cmd):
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
        with pytest.raises(plugin.MainThreadTimeoutError, match="API lock"):
            plugin.on_main_thread(lambda: None, start_timeout=0.2)
    finally:
        release.set()
        holder.join(5)
    assert fake_cmd._cmd.lines.empty()
    assert plugin._job_registry() == {}


def test_a_modal_draw_is_waited_out(fake_cmd):
    fake_cmd._cmd.modal = True
    fake_cmd._cmd.refusals = 2
    assert plugin.on_main_thread(lambda: "done", start_timeout=5) == "done"
    assert fake_cmd._cmd.refusals == 0


def test_a_modal_draw_that_outlasts_the_start_timeout_runs_nothing(fake_cmd):
    fake_cmd._cmd.modal = True
    fake_cmd._cmd.refusals = 1000
    with pytest.raises(plugin.MainThreadTimeoutError, match="movie"):
        plugin.on_main_thread(lambda: None, start_timeout=0.3)


def test_a_refusal_outside_a_modal_draw_propagates(fake_cmd):
    fake_cmd._cmd.refusals = 1
    with pytest.raises(RuntimeError, match="APIEnterNotModal"):
        plugin.on_main_thread(lambda: None)
    assert plugin._job_registry() == {}


def test_on_the_main_thread_a_job_runs_directly(fake_cmd):
    # Queued instead of run directly, the inner call would wait for the thread it runs on.
    assert plugin.on_main_thread(lambda: plugin.on_main_thread(threading.get_ident)) == fake_cmd.main_thread_ident


def test_without_a_gui_thread_the_python_main_thread_counts(fake_cmd, monkeypatch):
    monkeypatch.setattr(fake_cmd._pymol, "glutThread", None)
    assert plugin.on_pymol_main_thread()  # pytest runs tests on Python's main thread
    assert not run_in_thread(plugin.on_pymol_main_thread)


def test_call_soon_queues_without_waiting(fake_cmd):
    done = threading.Event()
    assert plugin.call_soon_on_main(done.set)
    assert done.wait(5)


def test_call_soon_from_the_main_thread_runs_after_the_current_job(fake_cmd):
    done = threading.Event()

    def job():
        queued = plugin.call_soon_on_main(done.set)
        return queued, done.is_set()

    assert plugin.on_main_thread(job) == (True, False)
    assert done.wait(5)


def test_the_start_timeout_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("PYMOL_HP_MAIN_THREAD_START_TIMEOUT", "7")
    assert plugin.main_thread_start_timeout() == 7.0
