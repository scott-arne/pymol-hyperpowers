"""Find a Python 3.10 interpreter, PyMOL's embedded version, for tests that run the plugin under it."""

import subprocess
from pathlib import Path

import pytest

PLUGIN_PATH = Path(__file__).resolve().parents[2] / "src" / "pymol_hyperpowers" / "plugin.py"


def python310() -> str:
    found = subprocess.run(
        ["uv", "python", "find", "--no-project", "3.10"], capture_output=True, text=True, check=False
    )
    path = found.stdout.strip()
    if found.returncode != 0 or not path:
        pytest.fail("No Python 3.10 interpreter found; run `uv python install 3.10`")
    return path
