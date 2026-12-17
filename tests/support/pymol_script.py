"""Run a script in a fresh headless PyMOL process and read the JSON it prints, for live tests."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from support.live import pymol_executable

RESULT_MARK = "@@RESULT@@"


def run_pymol(script: str, tmp_path: Path, timeout: float = 120) -> str:
    """Run ``script`` with ``pymol -cqk`` and return everything PyMOL printed.

    :param script: Python source, run by PyMOL with its own interpreter.
    :param tmp_path: A directory for ``probe.py``, the output file and PyMOL's temporary files.
    :param timeout: Seconds to wait before the process is killed.
    :returns: The combined stdout and stderr text.
    :raises AssertionError: When PyMOL exits with a nonzero status, with its output in the message.
    """
    path = tmp_path / "probe.py"
    path.write_text(script)
    log = tmp_path / "probe.out"
    with log.open("wb") as out:
        # Output goes to a file: an unread pipe would block PyMOL once its buffer filled.
        status = subprocess.run(
            [str(pymol_executable()), "-cqk", str(path)],
            stdin=subprocess.DEVNULL,
            # A table longer than the output budget spills to the temporary directory; keep it here.
            env={**os.environ, "TMPDIR": str(tmp_path)},
            stdout=out,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
        ).returncode
    text = log.read_text(errors="replace")
    if status != 0:
        raise AssertionError(f"PyMOL exited with status {status}:\n{text}")
    return text


def result_json(output: str) -> Any:  # the shape is whatever the probe script printed
    """Parse the JSON printed after the last ``RESULT_MARK`` line of ``output``."""
    for line in reversed(output.splitlines()):
        if line.startswith(RESULT_MARK):
            return json.loads(line[len(RESULT_MARK) :])
    raise AssertionError(f"no {RESULT_MARK} line in the output:\n{output}")
