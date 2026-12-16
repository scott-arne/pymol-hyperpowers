"""Load the interaction-classifier script by path and build small synthetic structures for its tests."""

import importlib.util
import sys
import types
from pathlib import Path
from typing import Any

SCRIPT_PATH = (
    Path(__file__).resolve().parents[2] / "skills" / "highlighting-interactions" / "scripts" / "pymol_interactions.py"
)
_MODULE_NAME = "pymol_interactions"

# The script is loaded by path, so the real class is not importable statically; ``Any``
# keeps annotations readable without a TYPE_CHECKING import of the script.
Atom = Any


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


def atom(
    key: int,
    elem: str,
    coord: tuple[float, float, float],
    *,
    side: int,
    name: str = "",
    resn: str = "LIG",
    resi: str = "1",
    chain: str = "A",
    segi: str = "",
    charge: int = 0,
    water: bool = False,
    protein: bool = False,
    alt: str = "",
) -> Atom:
    """Build an Atom in object ``m`` with PyMOL index ``key``."""
    module = load_script()
    return module.Atom(
        key=("m", key),
        elem=elem,
        name=name or elem,
        resn=resn,
        resi=resi,
        chain=chain,
        segi=segi,
        coord=tuple(float(c) for c in coord),
        formal_charge=charge,
        side=side,
        is_water=water,
        is_protein=protein,
        alt=alt,
    )


def bond(structure_atoms: list[Atom], i: int, j: int, order: int = 1) -> None:
    """Bond ``structure_atoms[i]`` to ``structure_atoms[j]`` on both atoms."""
    a, b = structure_atoms[i], structure_atoms[j]
    a.neighbors.append((b.key, order))
    b.neighbors.append((a.key, order))
