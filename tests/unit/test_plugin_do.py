import types

from pymol_hyperpowers import plugin


def do(commands):
    return plugin.handle_do({"op": "do", "commands": commands})


def run(code, return_expr=None):
    return plugin.handle_exec({"op": "exec", "code": code, "return_expr": return_expr})


def test_a_good_line_runs_and_reports_its_output(fake_cmd):
    response = do("fragment ala")
    assert response == {"ok": True, "value": {"output": "ran fragment ala\n", "warnings": []}, "stdout": ""}
    assert fake_cmd.ran == ["fragment ala"]


def test_the_first_rejected_line_stops_the_request_and_is_named(fake_cmd):
    response = do("fragment ala\nbad command\ncolor red")
    assert response["ok"] is False
    assert response["error"]["type"] == "PyMOLCommandError"
    message = response["error"]["message"]
    assert message.startswith("PyMOL rejected line 2 of 3: bad command\n")
    assert "unknown command 'bad'" in message
    assert "The 1 line(s) after it were not run." in message
    assert fake_cmd.ran == ["fragment ala"]
    assert "ran fragment ala" in response["stdout"]


def test_a_single_rejected_command_is_called_the_command(fake_cmd):
    message = do("bad")["error"]["message"]
    assert message.startswith("PyMOL rejected the command: bad\n")
    assert "after it" not in message


def test_warnings_are_collected_with_their_caret_lines(fake_cmd):
    warnings = do("warn chain Z\nfragment ala")["value"]["warnings"]
    assert warnings == ["Selector-Warning: nothing matched 'chain Z' ( chain Z )<--"]


def test_at_most_twenty_distinct_warnings_are_listed(fake_cmd):
    commands = "\n".join(f"warn sel{i}" for i in range(25)) + "\nwarn sel0"
    warnings = do(commands)["value"]["warnings"]
    assert len(warnings) == 21
    assert warnings[-1] == "... and 5 more"


def test_an_unclosed_python_block_is_reported_with_the_line_that_opened_it(fake_cmd):
    message = do("fragment ala\npython\nprint(1)")["error"]["message"]
    assert message.startswith("PyMOL never ran line 2 of 3: python\n")
    assert "python end" in message


def test_a_trailing_continuation_is_reported(fake_cmd):
    assert "continuation" in do("color red, \\")["error"]["message"]


def test_a_closed_python_block_runs(fake_cmd):
    assert do("python\nprint(1)\npython end")["ok"] is True


def test_a_parser_exception_counts_as_a_rejection(fake_cmd):
    assert "RuntimeError: parser blew up" in do("raise now")["error"]["message"]


def test_parser_system_exit_becomes_a_rejection(fake_cmd, monkeypatch):
    class StubParser:
        def __init__(self):
            self.layer = {}

        def parse(self, line, secure):
            raise SystemExit(3)

    def stub_parser():
        return StubParser()

    monkeypatch.setattr(plugin, "new_parser", stub_parser)
    response = do("boom")
    assert response["ok"] is False
    assert response["error"]["type"] == "PyMOLCommandError"
    assert "SystemExit: 3" in response["error"]["message"]
    assert "stdout" in response


def test_parser_keyboard_interrupt_becomes_a_rejection(fake_cmd, monkeypatch):
    class StubParser:
        def __init__(self):
            self.layer = {}

        def parse(self, line, secure):
            raise KeyboardInterrupt

    def stub_parser():
        return StubParser()

    monkeypatch.setattr(plugin, "new_parser", stub_parser)
    response = do("boom")
    assert response["ok"] is False
    assert response["error"]["type"] == "PyMOLCommandError"
    assert "KeyboardInterrupt" in response["error"]["message"]
    assert "stdout" in response


def test_a_semicolon_in_a_literal_command_gets_a_note(fake_cmd):
    assert "alter takes the rest of the line literally" in do("alter all, bogus; color red")["error"]["message"]


def test_a_multi_line_request_defers_updates_and_restores_them(fake_cmd):
    do("fragment ala\nfragment gly")
    assert fake_cmd.setting_history == [("defer_updates", 1), ("defer_updates", 0)]


def test_lines_are_echoed_and_logged_as_pymol_would(fake_cmd, capfd):
    do("fragment ala\n_ hidden\ncmd._internal")
    shown = capfd.readouterr().out
    assert "PyMOL>fragment ala" in shown
    assert "PyMOL>_ hidden" not in shown
    assert "PyMOL>cmd._internal" not in shown
    assert fake_cmd.logged == ["fragment ala\n", "hidden\n"]


def test_the_scripts_owner_survives_the_private_parser(fake_cmd):
    do("fragment ala")
    assert fake_cmd._pymol.__script__ == "outer-script"


def test_long_output_keeps_head_and_tail(fake_cmd, monkeypatch):
    monkeypatch.setenv("PYMOL_HP_MAX_OUTPUT_CHARS", "60")
    output = do("\n".join(f"fragment residue{i}" for i in range(30)))["value"]["output"]
    assert output.startswith("ran fragment residue0")
    assert output.endswith("ran fragment residue29\n")
    assert "omitted" in output


def test_c_level_output_is_captured(fake_cmd):
    assert do("cprint")["value"]["output"] == "C-level feedback\n"


def test_an_empty_request_runs_nothing(fake_cmd):
    assert do("\n  \n")["value"] == {"output": "", "warnings": []}
    assert fake_cmd.ran == []


def test_do_needs_a_string(fake_cmd):
    assert plugin.handle_do({"commands": ["a"]})["error"]["type"] == "BadRequest"


def test_do_reports_a_main_thread_that_never_starts_it(fake_cmd, monkeypatch):
    monkeypatch.setenv("PYMOL_HP_MAIN_THREAD_START_TIMEOUT", "0.2")
    fake_cmd.stop_main_thread()
    response = do("fragment ala")
    assert response["error"]["type"] == "MainThreadTimeout"
    assert "nothing was run" in response["error"]["message"]


def test_exec_returns_the_value_and_output(fake_cmd):
    response = run("x = cmd.count_atoms('all')\nprint('counted', x)", "x * 2")
    assert response == {"ok": True, "value": 6, "stdout": "counted 3\n"}


def test_exec_runs_on_the_main_thread_with_cmd_and_pymol(fake_cmd):
    response = run("import threading\nident = threading.get_ident()", "[ident, pymol.cmd is cmd]")
    assert response["value"] == [fake_cmd.main_thread_ident, True]


def test_exec_without_a_return_expression_returns_none(fake_cmd):
    assert run("y = 1", "")["value"] is None


def test_exec_reports_exceptions_with_tracebacks_and_output(fake_cmd):
    response = run("print('before')\nraise ValueError('bad value')")
    assert response["ok"] is False
    assert response["error"]["type"] == "ValueError"
    assert response["error"]["message"] == "bad value"
    assert "Traceback" in response["error"]["traceback"]
    assert response["stdout"] == "before\n"


def test_exec_reports_syntax_errors(fake_cmd):
    assert run("def (")["error"]["type"] == "SyntaxError"


def test_exec_validates_its_fields(fake_cmd):
    assert plugin.handle_exec({"code": 1})["error"]["type"] == "BadRequest"
    assert plugin.handle_exec({"code": "x = 1", "return_expr": 2})["error"]["type"] == "BadRequest"


def test_exec_offers_numpy_as_np_when_importable(fake_cmd, monkeypatch):
    monkeypatch.setattr(plugin, "_maybe_numpy", lambda: types.SimpleNamespace(ndarray=bytes, marker="numpy here"))
    assert run("", "np.marker")["value"] == "numpy here"


def test_exec_catches_system_exit_with_output(fake_cmd):
    response = run("print('before')\nraise SystemExit(7)")
    assert response["ok"] is False
    assert response["error"]["type"] == "SystemExit"
    assert "Traceback" in response["error"]["traceback"]
    assert response["stdout"] == "before\n"


def test_exec_catches_keyboard_interrupt(fake_cmd):
    response = run("raise KeyboardInterrupt")
    assert response["ok"] is False
    assert response["error"]["type"] == "KeyboardInterrupt"


def test_exec_catches_cyclic_return_value(fake_cmd):
    response = run("x = []\nx.append(x)", "x")
    assert response["ok"] is False
    assert response["error"]["type"] == "RecursionError"
    assert response["stdout"] == ""


def test_exec_catches_failing_repr_in_return_value(fake_cmd):
    code = """
class BadRepr:
    def __repr__(self):
        raise RuntimeError("repr failed")
x = BadRepr()
"""
    response = run(code, "x")
    assert response["ok"] is False
    assert response["error"]["type"] == "RuntimeError"
    assert response["stdout"] == ""


def test_exec_catches_exception_with_failing_str(fake_cmd):
    code = """
class BadStrException(Exception):
    def __str__(self):
        raise RuntimeError("str failed")
print('before')
raise BadStrException('original message')
"""
    response = run(code)
    assert response["ok"] is False
    assert response["error"]["type"] == "BadStrException"
    assert response["error"]["message"] == "<BadStrException message unavailable: its __str__ raised>"
    assert "Traceback" in response["error"]["traceback"]
    assert response["stdout"] == "before\n"
