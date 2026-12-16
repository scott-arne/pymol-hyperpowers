"""Classify and highlight non-covalent interactions between two selections in PyMOL.

Load it into a PyMOL session with ``run <path>/pymol_interactions.py``. PyMOL embeds
Python 3.10, so the script uses only the standard library and the PyMOL API, and it
imports with no PyMOL present so that the classifier can be tested on its own.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

try:
    from pymol import CmdException
except ImportError:

    class CmdException(Exception):  # type: ignore[no-redef]  # noqa: N818  # PyMOL names its own class this way
        """Stand-in for ``pymol.CmdException`` when PyMOL is not importable."""


Vec = tuple[float, float, float]
AtomKey = tuple[str, int]
Bands = tuple[tuple[str, float, float], ...]

GRADE_ORDER: tuple[str, ...] = ("good", "medium", "poor", "ugly", "bad", "ungraded")
_INTERACTION_GRADES: tuple[str, ...] = ("good", "medium", "poor")


def sub(a: Vec, b: Vec) -> Vec:
    """Return ``a - b``."""
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def add(a: Vec, b: Vec) -> Vec:
    """Return ``a + b``."""
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def scale(a: Vec, k: float) -> Vec:
    """Return ``a`` multiplied by the scalar ``k``."""
    return (a[0] * k, a[1] * k, a[2] * k)


def dot(a: Vec, b: Vec) -> float:
    """Return the dot product of ``a`` and ``b``."""
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a: Vec, b: Vec) -> Vec:
    """Return the cross product ``a x b``."""
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def norm(a: Vec) -> float:
    """Return the length of ``a``."""
    return math.sqrt(dot(a, a))


def dist(a: Vec, b: Vec) -> float:
    """Return the distance between points ``a`` and ``b``."""
    return norm(sub(a, b))


def angle(a: Vec, b: Vec, c: Vec) -> float:
    """Return the angle at ``b`` between ``a`` and ``c``, in degrees."""
    return vector_angle(sub(a, b), sub(c, b))


def vector_angle(u: Vec, v: Vec) -> float:
    """Return the angle between vectors ``u`` and ``v``, in degrees from 0 to 180."""
    denominator = norm(u) * norm(v)
    if denominator == 0.0:
        return 0.0
    # Rounding can push the cosine just outside [-1, 1], which acos rejects.
    cosine = max(-1.0, min(1.0, dot(u, v) / denominator))
    return math.degrees(math.acos(cosine))


def centroid(points: Sequence[Vec]) -> Vec:
    """Return the mean of ``points``."""
    n = len(points)
    return (
        sum(p[0] for p in points) / n,
        sum(p[1] for p in points) / n,
        sum(p[2] for p in points) / n,
    )


def newell_normal(points: Sequence[Vec]) -> Vec:
    """Return the unit normal of the best-fit plane through a polygon, by Newell's method.

    A degenerate polygon (fewer than three points, or collinear) has no plane and gives
    the zero vector.
    """
    nx = ny = nz = 0.0
    count = len(points)
    for i in range(count):
        cur = points[i]
        nxt = points[(i + 1) % count]
        nx += (cur[1] - nxt[1]) * (cur[2] + nxt[2])
        ny += (cur[2] - nxt[2]) * (cur[0] + nxt[0])
        nz += (cur[0] - nxt[0]) * (cur[1] + nxt[1])
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    if length == 0.0:
        return (0.0, 0.0, 0.0)
    return (nx / length, ny / length, nz / length)


def plane_deviation(points: Sequence[Vec]) -> float:
    """Return the largest distance of any point from the Newell plane through the centroid."""
    center = centroid(points)
    normal = newell_normal(points)
    return max(abs(dot(sub(p, center), normal)) for p in points)


@dataclass
class Atom:
    """One atom as the classifier sees it, independent of PyMOL.

    ``side`` is 0 for atoms reached only through the one-bond extension (geometry
    partners, never participants), 1 or 2 for the two selections, and 3 for external
    waters and metals outside both selections (participants only for ``water_bridge``
    and ``metal``).
    """

    key: AtomKey
    elem: str
    name: str
    resn: str
    resi: str
    chain: str
    coord: Vec
    formal_charge: int = 0
    vdw: float = 1.7
    side: int = 0
    is_water: bool = False
    is_protein: bool = False
    neighbors: list[tuple[AtomKey, int]] = field(default_factory=list)

    def label(self) -> str:
        """Return ``chain/resn resi/name``, for example ``B/ASP 29/N``."""
        return f"{self.chain}/{self.resn} {self.resi}/{self.name}"


class Structure:
    """A set of atoms with bond-graph lookups."""

    def __init__(self, atoms: Iterable[Atom]) -> None:
        self.atoms: list[Atom] = list(atoms)
        self._by_key: dict[AtomKey, Atom] = {a.key: a for a in self.atoms}

    def get(self, key: AtomKey) -> Atom:
        """Return the atom with ``key``."""
        return self._by_key[key]

    def bonded(self, atom: Atom) -> list[Atom]:
        """Return the atoms bonded to ``atom`` that are present in the structure."""
        return [self._by_key[k] for k, _order in atom.neighbors if k in self._by_key]

    def heavy_neighbors(self, atom: Atom) -> list[Atom]:
        """Return the bonded atoms that are not hydrogen."""
        return [a for a in self.bonded(atom) if a.elem != "H"]

    def hydrogens(self, atom: Atom) -> list[Atom]:
        """Return the bonded hydrogen atoms."""
        return [a for a in self.bonded(atom) if a.elem == "H"]

    def side(self, n: int) -> list[Atom]:
        """Return the atoms whose ``side`` is exactly ``n``."""
        return [a for a in self.atoms if a.side == n]


def grade_value(bands: Bands, value: float) -> str | None:
    """Return the grade of the band containing ``value``, or ``None`` when no band does.

    A band is the half-open interval ``[low, high)``, except that a band ending at
    exactly 180 degrees includes 180.
    """
    for grade, low, high in bands:
        if low <= value < high or (value == high == 180.0 and low <= value):  # noqa: PLR2004
            return grade
    return None


def worst(grades: Iterable[str | None]) -> str | None:
    """Return the worst of several criterion grades.

    Returns ``None`` when any criterion has no grade or there are none, because an
    interaction must pass every criterion to be reported.
    """
    ranks: list[int] = []
    for grade in grades:
        if grade is None:
            return None
        ranks.append(_INTERACTION_GRADES.index(grade))
    if not ranks:
        return None
    return _INTERACTION_GRADES[max(ranks)]
