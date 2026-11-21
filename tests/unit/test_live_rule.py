"""The live-run rule follows pytest's final selection, not the text of the -m expression."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def run_pytest(markexpr: str, target: str) -> int:
    """Run a nested pytest with PyMOL made unavailable, so every live test skips, and return its exit status."""
    env = {**os.environ, "PYMOL_HP_PYMOL": "/nonexistent"}
    result = subprocess.run(
        [sys.executable, "-m", "pytest", target, "-m", markexpr, "-q", "-p", "no:cacheprovider"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    return result.returncode


@pytest.mark.parametrize("markexpr", ["not (not live)", "not not live", "not live or network"])
def test_live_selected_without_passing_live_test_fails(markexpr: str) -> None:
    assert run_pytest(markexpr, "tests/live") == pytest.ExitCode.TESTS_FAILED


def test_live_excluded_by_parenthesised_expression_is_not_failed() -> None:
    assert run_pytest("not (live)", "tests/unit/test_protocol.py") == pytest.ExitCode.OK
