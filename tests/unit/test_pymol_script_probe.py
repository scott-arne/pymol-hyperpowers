"""The re-raise branches of ``probe_script``, tested without PyMOL."""

from __future__ import annotations

import subprocess

import pytest

from support import pymol_script


def test_probe_script_timeout_carries_the_printed_output(monkeypatch, tmp_path):
    (tmp_path / "probe.out").write_text("partial output", encoding="utf-8")

    def time_out(script, path, timeout):
        raise subprocess.TimeoutExpired("pymol", timeout)

    monkeypatch.setattr(pymol_script, "run_pymol", time_out)
    with pytest.raises(AssertionError, match="timed out") as caught:
        pymol_script.probe_script("x", tmp_path, 5)
    assert "partial output" in str(caught.value)


def test_probe_script_bad_json_carries_the_output(monkeypatch, tmp_path):
    output = f"before\n{pymol_script.RESULT_MARK}{{not json\n"
    monkeypatch.setattr(pymol_script, "run_pymol", lambda script, path, timeout: output)
    with pytest.raises(AssertionError, match="is not valid JSON") as caught:
        pymol_script.probe_script("x", tmp_path, 5)
    assert output in str(caught.value)
