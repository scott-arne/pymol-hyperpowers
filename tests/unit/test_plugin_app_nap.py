import sys
import types

import pytest

from pymol_hyperpowers import plugin


class FakeRuntime:
    def __init__(self, fail_begin=False, fail_end=False):
        self.begun = []
        self.ended = []
        self.fail_begin = fail_begin
        self.fail_end = fail_end

    def begin_activity(self, options, reason):
        if self.fail_begin:
            raise OSError("no activity")
        self.begun.append((options, reason))
        return 1000 + len(self.begun)

    def end_activity(self, token):
        if self.fail_end:
            raise OSError("cannot end")
        self.ended.append(token)


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def make_guard(runtime=None, idle_s=10.0, gui_state=lambda: True):
    clock = Clock()
    guard = plugin.AppNapGuard(idle_s=idle_s, runtime=runtime or FakeRuntime(), clock=clock, gui_state=gui_state)
    return guard, clock


def test_the_first_request_begins_one_activity_that_still_allows_idle_sleep():
    runtime = FakeRuntime()
    guard, _ = make_guard(runtime)
    guard.begin()
    guard.end()
    guard.begin()
    assert guard.held
    assert len(runtime.begun) == 1
    options, reason = runtime.begun[0]
    assert options == plugin.NS_ACTIVITY_NO_APP_NAP
    assert not options & (1 << 20)  # NSActivityIdleSystemSleepDisabled would keep the Mac awake
    assert "pymol-hyperpowers" in reason


def test_the_activity_ends_once_no_request_has_run_for_the_idle_time():
    runtime = FakeRuntime()
    guard, clock = make_guard(runtime)
    guard.begin()
    guard.end()
    clock.now = 9.0
    guard.tick()
    assert guard.held
    clock.now = 10.5
    guard.tick()
    assert not guard.held
    assert runtime.ended == [1001]


def test_a_request_longer_than_the_idle_time_keeps_the_activity():
    guard, clock = make_guard()
    guard.begin()
    clock.now = 1000.0
    guard.tick()
    assert guard.held


def test_a_request_after_a_release_begins_a_new_activity():
    runtime = FakeRuntime()
    guard, clock = make_guard(runtime)
    guard.begin()
    guard.end()
    clock.now = 20.0
    guard.tick()
    guard.begin()
    assert guard.held
    assert len(runtime.begun) == 2


def test_a_session_that_cannot_nap_is_never_asked_again():
    asked = []

    def gui_state():
        asked.append(1)
        return False

    runtime = FakeRuntime()
    guard, _ = make_guard(runtime, gui_state=gui_state)
    guard.begin()
    guard.begin()
    assert asked == [1]
    assert runtime.begun == []
    assert guard.enabled is False


def test_a_window_that_is_not_up_yet_is_looked_for_again_on_the_next_request():
    answers = iter([None, True])
    guard, _ = make_guard(gui_state=lambda: next(answers))
    guard.begin()
    assert not guard.held
    guard.begin()
    assert guard.held


def test_an_idle_time_of_zero_disables_the_guard():
    runtime = FakeRuntime()
    guard, _ = make_guard(runtime, idle_s=0)
    guard.begin()
    assert runtime.begun == []
    assert guard.enabled is False


def test_a_failure_to_begin_prints_one_line_and_turns_the_guard_off(capsys):
    guard, _ = make_guard(FakeRuntime(fail_begin=True))
    guard.begin()
    guard.begin()
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1
    assert "App Nap guard off" in lines[0]
    assert guard.enabled is False


def test_a_failure_to_end_prints_and_turns_the_guard_off(capsys):
    guard, _ = make_guard(FakeRuntime(fail_end=True))
    guard.begin()
    guard.release()
    assert "App Nap guard off" in capsys.readouterr().out
    assert not guard.held
    assert guard.enabled is False


def test_release_without_an_activity_does_nothing():
    runtime = FakeRuntime()
    guard, _ = make_guard(runtime)
    guard.release()
    assert runtime.ended == []


def test_the_idle_time_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("PYMOL_HP_APP_NAP_IDLE_S", "5")
    assert plugin.AppNapGuard().idle_s == 5.0


def test_only_a_macos_gui_session_can_nap(fake_cmd, monkeypatch):
    monkeypatch.setattr(plugin.sys, "platform", "darwin")
    monkeypatch.delitem(sys.modules, "pmg_qt.pymol_qt_gui", raising=False)
    assert plugin.gui_app_nap_state() is False  # the fake has no invocation options, so it reads as headless
    fake_cmd._pymol.invocation = types.SimpleNamespace(options=types.SimpleNamespace(no_gui=0))
    assert plugin.gui_app_nap_state() is None  # a GUI whose window is not up yet
    monkeypatch.setitem(sys.modules, "pmg_qt.pymol_qt_gui", types.SimpleNamespace(window=object()))
    assert plugin.gui_app_nap_state() is True
    monkeypatch.setattr(plugin.sys, "platform", "linux")
    assert plugin.gui_app_nap_state() is False


@pytest.mark.skipif(sys.platform != "darwin", reason="NSProcessInfo exists only on macOS")
def test_the_objective_c_runtime_begins_and_ends_a_real_activity():
    runtime = plugin.ObjCRuntime()
    token = runtime.begin_activity(plugin.NS_ACTIVITY_NO_APP_NAP, "pymol-hyperpowers test")
    assert token
    runtime.end_activity(token)
