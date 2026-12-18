"""Load the styling script by path for its tests."""

import importlib.util
import sys
import types
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "skills" / "styling-core" / "scripts" / "pymol_styling.py"
_MODULE_NAME = "pymol_styling"


def load_script() -> types.ModuleType:
    """Import the script by path once and return the cached module."""
    cached = sys.modules.get(_MODULE_NAME)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(_MODULE_NAME, SCRIPT_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module
