import os
import sys
import threading

import pytest

from pymol_hyperpowers import plugin


def call(fn, *args, **kwargs):
    return plugin.handle_call({"op": "call", "fn": fn, "args": list(args), "kwargs": kwargs})


def iterate(selection="all", properties=("name", "b"), state=-1):
    return plugin.handle_iterate(
        {"op": "iterate", "selection": selection, "properties": list(properties), "state": state}
    )


def test_call_runs_a_public_function_and_serialises_its_value(fake_cmd):
    response = call("get_extent", "1ubq")
    assert response == {"ok": True, "value": [[0.0, 0.0, 0.0], [1.0, 2.0, 3.0]], "stdout": ""}
    assert fake_cmd.called("get_extent") == [("get_extent", ("1ubq",), {})]


def test_call_passes_keyword_arguments(fake_cmd):
    assert call("count_atoms", "chain A", state=2)["value"] == 2
    assert fake_cmd.called("count_atoms")[-1] == ("count_atoms", ("chain A",), {"state": 2})


@pytest.mark.parametrize("fn", ["_cmd", "__class__", "get_extent.__call__", "", "a b", 3])
def test_call_refuses_anything_but_one_public_attribute(fake_cmd, fn):
    response = plugin.handle_call({"op": "call", "fn": fn, "args": [], "kwargs": {}})
    assert response["ok"] is False
    assert response["error"]["type"] == "BadRequest"


def test_call_refuses_missing_and_non_callable_attributes(fake_cmd):
    assert call("no_such_function")["error"]["type"] == "AttributeError"
    assert call("version_string")["error"]["type"] == "AttributeError"


def test_call_validates_args_and_kwargs(fake_cmd):
    bad_args = plugin.handle_call({"fn": "get_extent", "args": "all", "kwargs": {}})
    bad_kwargs = plugin.handle_call({"fn": "get_extent", "args": [], "kwargs": [1]})
    assert bad_args["error"]["type"] == "BadRequest"
    assert bad_kwargs["error"]["type"] == "BadRequest"


def test_call_reports_an_exception_with_its_traceback(fake_cmd):
    response = call("fail")
    assert response["ok"] is False
    assert response["error"]["type"] == "FakeCmdError"
    assert response["error"]["message"] == "Error: something went wrong"
    assert "Traceback" in response["error"]["traceback"]


def test_call_captures_python_and_c_level_output_and_still_shows_it(fake_cmd, capfd):
    response = call("print_both")
    assert "python text" in response["stdout"]
    assert "C-level text" in response["stdout"]
    shown = capfd.readouterr().out
    assert "python text" in shown
    assert "C-level text" in shown


def test_capture_restores_sys_stdout_and_fd_1():
    before_stream = sys.stdout
    before_fd = os.fstat(1)
    with plugin.OutputCapture() as captured:
        print("inside")
    assert sys.stdout is before_stream
    assert os.fstat(1).st_ino == before_fd.st_ino
    assert captured.text == "inside\n"


def test_nested_captures_each_see_their_own_text():
    with plugin.OutputCapture() as outer:
        print("outer")
        with plugin.OutputCapture() as inner:
            os.write(1, b"inner C\n")
    assert inner.text == "inner C\n"
    assert "inner C" in outer.text
    assert "outer" in outer.text


def test_crash_guard_refuses_an_invalid_selection_without_calling_pymol(fake_cmd):
    response = call("rms_cur", "nonsense", "1ubq")
    assert response["error"]["type"] == "InvalidSelection"
    assert "not valid" in response["error"]["message"]
    assert fake_cmd.called("rms_cur") == []


def test_crash_guard_refuses_an_empty_selection(fake_cmd):
    response = call("rms_cur", "1ubq", "none")
    assert response["error"]["type"] == "InvalidSelection"
    assert "matches no atoms" in response["error"]["message"]
    assert fake_cmd.called("rms_cur") == []


def test_crash_guard_checks_keyword_selections_and_lets_valid_ones_run(fake_cmd):
    assert call("rms_cur", mobile="1ubq", target="chain A")["value"] == 0.5
    assert call("rms", "1ubq", target="nonsense")["error"]["type"] == "InvalidSelection"
    assert fake_cmd.called("rms") == []


def test_iterate_returns_one_dict_per_atom(fake_cmd):
    assert iterate()["value"] == [{"name": "N", "b": 10.0}, {"name": "CA", "b": 20.0}, {"name": "C", "b": 30.0}]


@pytest.mark.parametrize(
    "fields",
    [
        {"selection": 1},
        {"properties": "name"},
        {"properties": []},
        {"properties": ["b; import os"]},
        {"state": True},
        {"state": "1"},
    ],
)
def test_iterate_validates_its_fields(fake_cmd, fields):
    request = {"op": "iterate", "selection": "all", "properties": ["name"], "state": -1, **fields}
    assert plugin.handle_iterate(request)["error"]["type"] == "BadRequest"


def test_iterate_caps_its_rows(fake_cmd, monkeypatch):
    monkeypatch.setattr(plugin, "ITERATE_ROW_LIMIT", 2)
    assert iterate()["error"]["type"] == "IterateOverflow"


def test_rows_past_the_cap_are_not_kept(fake_cmd, monkeypatch):
    monkeypatch.setattr(plugin, "ITERATE_ROW_LIMIT", 1)
    fake_cmd.atoms = fake_cmd.atoms * 100
    assert iterate()["error"]["type"] == "IterateOverflow"
    assert len(fake_cmd.iterate_space["_acc"]) == 1
    assert len(fake_cmd.iterate_space["_overflow"]) == 1


def test_iterate_reports_pymol_errors(fake_cmd):
    response = iterate(selection="nonsense")
    assert response["ok"] is False
    assert response["error"]["type"] == "FakeCmdError"


def test_truncate_keeps_head_and_tail():
    text = "".join(f"line {i}\n" for i in range(100))
    short = plugin.truncate(text, limit=40)
    assert short.startswith("line 0\nline 1\n")
    assert short.endswith("line 99\n")
    assert "lines omitted" in short
    assert plugin.truncate("short", limit=40) == "short"


# ── Regression tests for Finding 1: iterate property collision ──


@pytest.mark.parametrize("prop", ["_acc", "_overflow", "__builtins__"])
def test_iterate_rejects_underscore_properties(fake_cmd, prop):
    response = iterate(properties=[prop])
    assert response["ok"] is False
    assert response["error"]["type"] == "BadRequest"
    assert "invalid property name" in response["error"]["message"]


@pytest.mark.parametrize("prop", ["True", "None", "if", "for", "while"])
def test_iterate_rejects_keyword_properties(fake_cmd, prop):
    response = iterate(properties=[prop])
    assert response["ok"] is False
    assert response["error"]["type"] == "BadRequest"
    assert "invalid property name" in response["error"]["message"]


def test_iterate_builtin_names_give_error_response(fake_cmd):
    response = iterate(properties=["len"])
    assert response["ok"] is False
    assert response["error"]["type"] != "BadRequest"
    assert "error" in response or "NameError" in str(response).lower()


def test_iterate_space_has_internal_names_safe_from_underscore_prefix(fake_cmd):
    # Ensure existing tests with _acc and _overflow still pass
    response = iterate()
    assert response["ok"] is True
    # _acc and _overflow are in the space and work correctly
    assert len(fake_cmd.iterate_space["_acc"]) == 3
    assert len(fake_cmd.iterate_space["_overflow"]) == 0


# ── Regression tests for Finding 2: race condition in crash guard ──


def test_crash_guard_holds_lock_during_validation_and_call(fake_cmd, monkeypatch):
    """Verify that the lock is held across both count_atoms and the guarded call."""
    lock_acquisition_results = []

    original_count_atoms = fake_cmd.count_atoms

    def counting_count_atoms(*args, **kwargs):
        # Record if lock is held during validation from a different thread
        def check_lock():
            result = fake_cmd.lock_api.acquire(blocking=False)
            lock_acquisition_results.append(("count_atoms_check", result))
            if result:
                fake_cmd.lock_api.release()

        t = threading.Thread(target=check_lock)
        t.start()
        t.join()
        return original_count_atoms(*args, **kwargs)

    monkeypatch.setattr(fake_cmd, "count_atoms", counting_count_atoms)

    original_rms_cur = fake_cmd.rms_cur

    def checking_rms_cur(*args, **kwargs):
        # Record if lock is held during the guarded call from a different thread
        def check_lock():
            result = fake_cmd.lock_api.acquire(blocking=False)
            lock_acquisition_results.append(("rms_cur_check", result))
            if result:
                fake_cmd.lock_api.release()

        t = threading.Thread(target=check_lock)
        t.start()
        t.join()
        return original_rms_cur(*args, **kwargs)

    monkeypatch.setattr(fake_cmd, "rms_cur", checking_rms_cur)

    response = call("rms_cur", mobile="1ubq", target="chain A")
    assert response["ok"] is True

    # Verify lock was held during both the validation check and the call
    # (False means we couldn't acquire it because the handler held it)
    assert any(name == "count_atoms_check" and not held for name, held in lock_acquisition_results), (
        f"Lock should be held during validation check, got {lock_acquisition_results}"
    )
    assert any(name == "rms_cur_check" and not held for name, held in lock_acquisition_results), (
        f"Lock should be held during the rms_cur call, got {lock_acquisition_results}"
    )


def test_non_guarded_function_runs_without_outer_lock(fake_cmd, monkeypatch):
    """Verify that non-guarded functions like get_extent run without the handler holding the lock."""
    lock_acquisition_results = []

    original_get_extent = fake_cmd.get_extent

    def checking_get_extent(*args, **kwargs):
        # Probe the lock from a second thread to detect if the handler holds it
        def check_lock():
            result = fake_cmd.lock_api.acquire(blocking=False)
            lock_acquisition_results.append(result)
            if result:
                fake_cmd.lock_api.release()

        t = threading.Thread(target=check_lock)
        t.start()
        t.join()
        return original_get_extent(*args, **kwargs)

    monkeypatch.setattr(fake_cmd, "get_extent", checking_get_extent)

    response = call("get_extent", "1ubq")
    assert response["ok"] is True

    # For non-guarded functions, lock should be acquirable from a second thread
    # (True = we could acquire it, so the handler did not hold it)
    assert lock_acquisition_results == [True], (
        f"Lock should not be held for non-guarded functions, got {lock_acquisition_results}"
    )
