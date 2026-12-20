"""Classify and highlight non-covalent interactions between two selections in PyMOL.

Load it into a PyMOL session with ``run <path>/pymol_interactions.py``. PyMOL embeds
Python 3.10, so the script uses only the standard library and the PyMOL API, and it
imports with no PyMOL present so that the classifier can be tested on its own.
"""

from __future__ import annotations

import errno
import math
import os
import re
import secrets
import stat
import tempfile
import time
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar, Union

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
    from typing import TextIO

try:
    from pymol import CmdException
except ImportError:

    class CmdException(Exception):  # type: ignore[no-redef]  # noqa: N818  # PyMOL names its own class this way
        """Stand-in for ``pymol.CmdException`` when PyMOL is not importable."""


Vec = tuple[float, float, float]
AtomKey = tuple[str, int]
ResidueKey = tuple[str, str, str, str, str]
Bands = tuple[tuple[str, float, float], ...]
T = TypeVar("T")

HYDROGEN_MODES: tuple[str, ...] = ("auto", "explicit", "heavy")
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


def _object_prefix(a: Atom) -> str:
    """Return ``<object>:`` for a label when the selections cover more than one object, else an empty string."""
    return f"{a.label_prefix}:" if a.label_prefix else ""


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
    segi: str = ""
    alt: str = ""
    label_prefix: str = ""

    def label(self) -> str:
        """Return ``chain/resn resi/name``, for example ``B/ASP 29/N``, with `` (alt A)`` for an alternate location.

        The label starts with ``<object>:`` when ``label_prefix`` is set, which is how rows between
        separate objects with identical chain, residue and atom names stay distinguishable.
        """
        suffix = f" (alt {self.alt})" if self.alt else ""
        return f"{_object_prefix(self)}{self.chain}/{self.resn} {self.resi}/{self.name}{suffix}"


class Structure:
    """A set of atoms with bond-graph lookups."""

    def __init__(self, atoms: Iterable[Atom], hydrogen_mode: str = "auto") -> None:
        self.atoms: list[Atom] = list(atoms)
        self._by_key: dict[AtomKey, Atom] = {a.key: a for a in self.atoms}
        # The ``hydrogens`` argument of the command. It is not called ``hydrogens`` because
        # the method of that name returns the hydrogens bonded to one atom.
        self.hydrogen_mode: str = hydrogen_mode
        # The pi detectors ask for each side's rings repeatedly, so they are cached per side.
        self.ring_cache: dict[int, list[Ring]] = {}
        # Rings over every atom whatever its side, filled on first use.
        self.perception_ring_cache: list[Ring] | None = None
        # Per residue: heavy atom count, any bond above order 1, any hydrogen. ``None`` until
        # first use, so a structure with no atoms is not mistaken for one never built.
        self.residue_stats: dict[ResidueKey, tuple[int, bool, bool]] | None = None
        # Hydrogen count and tautomer flag of each N, O, S and C asked about, plus the ring
        # overrides they share.
        self.count_cache: dict[AtomKey, tuple[int, bool]] = {}
        self.ring_h_overrides: dict[AtomKey, tuple[int, bool]] | None = None

    def get(self, key: AtomKey) -> Atom:
        """Return the atom with ``key``."""
        return self._by_key[key]

    def find(self, key: AtomKey) -> Atom | None:
        """Return the atom with ``key``, or ``None`` when it is not in the structure."""
        return self._by_key.get(key)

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
        if grade not in _INTERACTION_GRADES:
            msg = f"unknown interaction grade {grade!r}; expected one of {', '.join(_INTERACTION_GRADES)}"
            raise ValueError(msg)
        ranks.append(_INTERACTION_GRADES.index(grade))
    if not ranks:
        return None
    return _INTERACTION_GRADES[max(ranks)]


class Grid:
    """A spatial hash that finds the atoms near a point without scanning all atoms."""

    def __init__(self, atoms: Iterable[Atom], cell: float = 6.0) -> None:
        self.cell = cell
        self._cells: dict[tuple[int, int, int], list[Atom]] = {}
        for a in atoms:
            self._cells.setdefault(self._index(a.coord), []).append(a)

    def _index(self, point: Vec) -> tuple[int, int, int]:
        return (
            math.floor(point[0] / self.cell),
            math.floor(point[1] / self.cell),
            math.floor(point[2] / self.cell),
        )

    def near(self, point: Vec, radius: float) -> list[Atom]:
        """Return the atoms within ``radius`` of ``point``; ``radius`` must not exceed the cell size."""
        if radius > self.cell:
            raise ValueError(f"radius {radius} exceeds the grid cell {self.cell}")
        cx, cy, cz = self._index(point)
        found: list[Atom] = []
        for ix in (cx - 1, cx, cx + 1):
            for iy in (cy - 1, cy, cy + 1):
                for iz in (cz - 1, cz, cz + 1):
                    found.extend(a for a in self._cells.get((ix, iy, iz), ()) if dist(a.coord, point) <= radius)
        return found


METALS: frozenset[str] = frozenset({"NA", "K", "MG", "CA", "MN", "FE", "CO", "NI", "CU", "ZN"})

_RING_SIZES = (5, 6)
_RING_ELEMENTS = frozenset({"C", "N", "O", "S"})
_RING_PLANARITY = 0.15
# Below this summed triangle area (in square angstrom) a polygon has no usable plane.
_MIN_RING_AREA = 0.1
_AROMATIC_ORDERS = (2, 4)  # PyMOL reports aromatic bonds as order 4.
_MAX_ACCEPTOR_N_BONDS = 2
_MAX_ACCEPTOR_S_HEAVY = 2
_SP2_NEIGHBOR_COUNT = 3
_MIN_RESIDUE_HEAVY = 2
_VALENCE = {"N": 3, "O": 2, "S": 2, "C": 4}
_AROMATIC_BOND = 4
_AROMATIC_BOND_VALENCE = 1.5
_FIVE_RING = 5
_RING_DEGREE = 2
# A resonance group needs at least two terminals; this is not the ring degree.
_MIN_GROUP_TERMINALS = 2
# Bond-order sum at which an N is quaternary or oxidised, so its terminal O carries no H.
_SATURATED_N_BOND_SUM = 4
# Covalent heavy neighbours of a nitro or nitrate N, which reads as saturated without bond orders.
_NITRO_N_HEAVY = 3


def is_polar_h(s: Structure, a: Atom) -> bool:
    """Return whether ``a`` is a hydrogen bonded to N, O or S."""
    return a.elem.upper() == "H" and any(n.elem.upper() in ("N", "O", "S") for n in s.bonded(a))


def _residue_key(a: Atom) -> ResidueKey:
    return (a.key[0], a.segi, a.chain, a.resi, a.resn)


def _residue_info(s: Structure, a: Atom) -> tuple[int, bool, bool]:
    """Return the heavy atom count, any bond above order 1 and any hydrogen in the residue of ``a``."""
    stats = s.residue_stats
    if stats is None:
        stats = s.residue_stats = {}
        for x in s.atoms:
            key = _residue_key(x)
            heavy, orders, hydrogen = stats.get(key, (0, False, False))
            is_h = x.elem.upper() == "H"
            stats[key] = (
                heavy + (0 if is_h else 1),
                orders or any(order > 1 for _k, order in x.neighbors),
                hydrogen or is_h,
            )
    return stats.get(_residue_key(a), (0, False, False))


def _residue_has_bond_orders(s: Structure, a: Atom) -> bool:
    """Return whether any bond of ``a``'s residue has an order above 1."""
    return _residue_info(s, a)[1]


def lacks_bond_orders(s: Structure, a: Atom) -> bool:
    """Return whether ``a``'s residue has two or more heavy atoms, is not water and has no bond above order 1."""
    heavy, orders, _hydrogen = _residue_info(s, a)
    return heavy >= _MIN_RESIDUE_HEAVY and not a.is_water and not orders


def _uses_placed_hydrogens(s: Structure, a: Atom) -> bool:
    """Return whether the count of ``a`` comes from placed hydrogens: the mode trusts them and the residue has some."""
    return s.hydrogen_mode != "heavy" and _residue_info(s, a)[2]


def _bond_order_sum(s: Structure, a: Atom) -> float:
    """Return the sum of the bond orders of ``a`` to covalent heavy neighbours, an aromatic bond counting 1.5."""
    covalent = {n.key for n in _covalent_heavy(s, a)}
    return sum(_AROMATIC_BOND_VALENCE if o == _AROMATIC_BOND else o for k, o in a.neighbors if k in covalent)


def _on_saturated_n(s: Structure, a: Atom) -> bool:
    """Return whether ``a`` is a terminal O whose only covalent heavy neighbour is a saturated N.

    The N is saturated when its bond-order sum is 4 or more, which covers nitro, nitrate,
    N-oxides, nitrones and amine oxides whatever formal charges the file carries. It is also
    saturated when it has exactly three covalent heavy neighbours and at least two are terminal
    O: a nitro or nitrate group in a residue without bond orders, whose sum reads as 3. A
    hydroxylamine N (sum 3, one terminal O) is not saturated, so its O keeps the O-H; neither
    is a nitrite or nitroso N, which has two heavy neighbours.
    """
    if a.elem.upper() != "O":
        return False
    heavy = _covalent_heavy(s, a)
    if len(heavy) != 1 or heavy[0].elem.upper() != "N":
        return False
    n = heavy[0]
    if _bond_order_sum(s, n) >= _SATURATED_N_BOND_SUM:
        return True
    around = _covalent_heavy(s, n)
    terminal_o = [x for x in around if x.elem.upper() == "O" and len(_covalent_heavy(s, x)) == 1]
    return len(around) == _NITRO_N_HEAVY and len(terminal_o) >= _MIN_GROUP_TERMINALS


def _resonance_group_count(s: Structure, a: Atom) -> int | None:
    """Return the group-level hydrogen count of a terminal N or O in a charged resonance group, else ``None``.

    The per-atom count reads a formal charge from one atom only, so it depends on which atom
    of a carboxylate or amidinium carries the charge and on whether the file gives Kekule or
    aromatic (order 4) bonds. The group shares its hydrogens evenly instead. A neutral group
    with only orders 1 and 2 returns ``None`` and keeps the per-atom count, so an acid O-H stays.
    So does a group whose remaining hydrogens do not divide evenly among its terminals (a
    phosphate monoanion or HPO4 dianion), so each terminal keeps its per-atom count.
    """
    elem = a.elem.upper()
    if elem not in ("N", "O"):
        return None
    heavy = _covalent_heavy(s, a)
    if len(heavy) != 1:
        return None
    central = heavy[0]
    terminals = [t for t in _covalent_heavy(s, central) if t.elem.upper() == elem and len(_covalent_heavy(s, t)) == 1]
    if len(terminals) < _MIN_GROUP_TERMINALS:
        return None
    charge = central.formal_charge + sum(t.formal_charge for t in terminals)
    # Only the bond to the central atom triggers: an order-4 bond elsewhere on a terminal is a malformed file.
    aromatic = any(o == _AROMATIC_BOND for t in terminals for k, o in t.neighbors if k == central.key)
    if charge == 0 and not aromatic:
        return None
    valence = len(terminals) * _VALENCE[elem] + charge
    bonds = sum(_bond_order_sum(s, t) for t in terminals)
    if not _residue_has_bond_orders(s, a):
        # The double bond is missing, so the sum B is too low and rarely divides evenly; floor instead.
        return max(0, math.floor((valence - bonds) / len(terminals)))
    # Bond sums are multiples of 0.5 (an aromatic bond counts 1.5), so doubling makes the test exact.
    share, remainder = divmod(round(2 * (valence - bonds)), 2 * len(terminals))
    if remainder:
        return None
    return max(0, share)


_SP_BOND_MAX = 1.25
_TRIPLE_BOND = 3


def _is_sp_terminal_carbon(s: Structure, a: Atom) -> bool:
    """Return whether ``a`` is a terminal alkyne carbon: one covalent heavy neighbour, a C, by a triple bond.

    In a residue with bond orders the bond must have order 3. Without orders every bond reads as
    single, so the length decides: a C#C bond is about 1.20 A and a C-C single bond about
    1.53 A, so the cutoff cannot catch a real methyl.
    """
    if a.elem.upper() != "C":
        return False
    heavy = _covalent_heavy(s, a)
    if len(heavy) != 1 or heavy[0].elem.upper() != "C":
        return False
    if _residue_has_bond_orders(s, a):
        return any(k == heavy[0].key and o == _TRIPLE_BOND for k, o in a.neighbors)
    return dist(a.coord, heavy[0].coord) <= _SP_BOND_MAX


def _implicit_count(s: Structure, a: Atom) -> int:
    """Return the hydrogens that fill the valence of ``a`` after its heavy bonds, adjusted by its charge."""
    if _on_saturated_n(s, a):
        return 0
    if _is_sp_terminal_carbon(s, a):
        return 1
    group = _resonance_group_count(s, a)
    if group is not None:
        return group
    elem = a.elem.upper()
    target = _VALENCE[elem] + (0 if elem == "C" else a.formal_charge)
    return max(0, math.floor(target - _bond_order_sum(s, a)))


def _ring_only(s: Structure, a: Atom, members: set[AtomKey]) -> bool:
    """Return whether ``a`` has two covalent heavy neighbours and both are in the ring."""
    heavy = _covalent_heavy(s, a)
    return len(heavy) == _RING_DEGREE and all(n.key in members for n in heavy)


def _ring_h_overrides(s: Structure) -> dict[AtomKey, tuple[int, bool]]:
    """Return ``(count, tautomer unknown)`` for each ring N or C that the ring rules decide.

    PyMOL's Kekule orders pick a histidine tautomer arbitrarily and aromatic flags give none,
    so the bond-order count is unreliable for these N and the ring decides instead. In a ring
    found without bond orders, single-bond counting would also give each ring C a spare H, so
    a ring C counts the one aromatic H that 3 minus its heavy neighbours leaves.
    """
    if s.ring_h_overrides is not None:
        return s.ring_h_overrides
    found: dict[AtomKey, tuple[int, bool]] = {}
    for ring in perception_rings(s):
        members = {m.key for m in ring.atoms}
        if all(o == 1 for m in ring.atoms for k, o in m.neighbors if k in members):
            for m in ring.atoms:
                if m.elem.upper() == "C":
                    found.setdefault(m.key, (max(0, _RING_DEGREE + 1 - len(_covalent_heavy(s, m))), False))
        ring_n = [m for m in ring.atoms if m.elem.upper() == "N" and _ring_only(s, m, members)]
        if len(ring.atoms) == _FIVE_RING:
            chalcogen = any(m.elem.upper() in ("O", "S") and _ring_only(s, m, members) for m in ring.atoms)
            positive = sum(m.formal_charge for m in ring.atoms) > 0
            # A ring N with a third heavy neighbour (1-methylimidazole N1) already supplies the
            # ring's lone pair, so the free ring N is pyridine-like unless the ring is cationic.
            substituted = any(
                m.elem.upper() == "N" and len(_covalent_heavy(s, m)) == _RING_DEGREE + 1 for m in ring.atoms
            )
            if substituted:
                result = (1 if positive else 0, False)
            elif chalcogen:
                # An N-protonated thiazolium or oxazolium N carries the ring's charge and its H.
                result = (1 if positive else 0, False)
            elif len(ring_n) == 1:
                result = (1, False)
            else:
                result = (1, not positive)
            for n in ring_n:
                found.setdefault(n.key, result)
        elif all(o == 1 for m in ring.atoms for k, o in m.neighbors if k in members):
            for n in ring_n:
                found.setdefault(n.key, (1 if n.formal_charge == 1 else 0, False))
    s.ring_h_overrides = found
    return found


def _count_and_flag(s: Structure, a: Atom) -> tuple[int, bool]:
    """Return the hydrogen count of ``a`` and whether its tautomer is unknown, cached."""
    cached = s.count_cache.get(a.key)
    if cached is not None:
        return cached
    elem = a.elem.upper()
    if elem == "C":
        placed = len(s.hydrogens(a)) if s.hydrogen_mode != "heavy" else 0
        override = None if placed else _ring_h_overrides(s).get(a.key)
        result = (placed, False) if placed else override or (_implicit_count(s, a), False)
    elif elem in ("N", "O", "S"):
        if _uses_placed_hydrogens(s, a):
            result = (len(s.hydrogens(a)), False)
        else:
            override = _ring_h_overrides(s).get(a.key) if elem == "N" else None
            result = override if override is not None else (_implicit_count(s, a), False)
    else:
        result = (0, False)
    s.count_cache[a.key] = result
    return result


def hydrogen_count(s: Structure, a: Atom) -> int:
    """Return the number of hydrogens on an N, O, S or C.

    A polar atom in a residue with placed hydrogens (and a mode that trusts them) has its
    placed count. Otherwise the count comes from the valence, the formal charge and the
    bond orders, with the ring rules for the N of five- and six-membered aromatic rings.
    A carbon uses its own placed hydrogens when it has any.
    """
    return _count_and_flag(s, a)[0]


def is_tautomer_unknown(s: Structure, a: Atom) -> bool:
    """Return whether ``a`` is a ring N of a neutral azole whose N-H position the structure does not give."""
    return a.elem.upper() == "N" and _count_and_flag(s, a)[1]


def is_donor(s: Structure, a: Atom) -> bool:
    """Return whether ``a`` is an N, O or S with a hydrogen count of at least 1."""
    return a.elem.upper() in ("N", "O", "S") and hydrogen_count(s, a) >= 1


def is_acceptor(s: Structure, a: Atom) -> bool:
    """Return whether ``a`` can accept a hydrogen bond (or, for S, a halogen bond).

    Every O qualifies. An N qualifies with formal charge 0 or below and at most two
    bonded atoms counting its hydrogens, which excludes amide and ammonium nitrogens; a
    tautomer-unknown ring N qualifies as well. An S qualifies with at most two heavy
    neighbours and no hydrogen.
    """
    elem = a.elem.upper()
    if elem == "O":
        return True
    if elem == "N":
        if is_tautomer_unknown(s, a):
            return True
        return a.formal_charge <= 0 and len(s.heavy_neighbors(a)) + hydrogen_count(s, a) <= _MAX_ACCEPTOR_N_BONDS
    if elem == "S":
        return len(s.heavy_neighbors(a)) <= _MAX_ACCEPTOR_S_HEAVY and hydrogen_count(s, a) == 0
    return False


def _has_implicit_count(s: Structure, a: Atom) -> bool:
    return a.elem.upper() in ("N", "O", "S") and not _uses_placed_hydrogens(s, a)


_NOTE_ORDER = ("virtual H", "graded from heavy atoms", "either may donate", "tautomer unknown", "bond orders missing")


def compose_note(parts: Iterable[str]) -> str:
    """Join row notes in the spec's order, dropping empty and repeated ones.

    The grading basis comes first, then ``either may donate``, ``tautomer unknown`` and
    ``bond orders missing``; the class's own notes follow in the order given.
    """
    seen: list[str] = []
    # A part may already be a joined note (a merged row's note), so split it back into notes;
    # a class note containing "; " survives because its pieces stay adjacent and in order.
    for part in (p for joined in parts for p in joined.split("; ")):
        if part and part not in seen:
            seen.append(part)
    ordered = [n for n in _NOTE_ORDER if n in seen]
    return "; ".join(ordered + [p for p in seen if p not in _NOTE_ORDER])


def perception_notes(s: Structure, atoms: Iterable[Atom]) -> list[str]:
    """Return the notes that the perception of a row's N, O and S atoms calls for.

    :param atoms: The donor and acceptor atoms of one row; other elements are ignored.
    :returns: ``tautomer unknown`` when any is a tautomer-unknown N, and ``bond orders missing``
        when any has an implicit count in a residue that lacks bond orders.
    """
    polar = [a for a in atoms if a.elem.upper() in ("N", "O", "S")]
    notes = []
    if any(is_tautomer_unknown(s, a) for a in polar):
        notes.append("tautomer unknown")
    if any(_has_implicit_count(s, a) and lacks_bond_orders(s, a) for a in polar):
        notes.append("bond orders missing")
    return notes


def is_hbond_acceptor(s: Structure, a: Atom) -> bool:
    """Return whether ``a`` can accept a hydrogen bond: an O or N that passes :func:`is_acceptor`.

    Sulfur acceptors belong to the halogen-bond class only, so they are excluded here.
    """
    return a.elem.upper() in ("O", "N") and is_acceptor(s, a)


def _is_terminal(s: Structure, a: Atom) -> bool:
    return a.elem.upper() in ("O", "N") and len(s.heavy_neighbors(a)) == 1


def is_sp2_acceptor(s: Structure, a: Atom) -> bool:
    """Return whether ``a`` has a lone-pair plane to check.

    A ring N in an aromatic ring is sp2. An O with exactly one heavy neighbour is sp2 when
    its bond to that neighbour has order 2; when it is a resonance oxygen that carries no
    hydrogen, meaning its neighbour has an order-2 bond to another terminal O or N (a
    carboxylate or carboxylic acid); or, when the structure gives no bond orders for its
    residue, when it carries no hydrogen and its neighbour has three neighbours. A hydroxyl
    O whose C-O bond has order 1 is not sp2.
    """
    elem = a.elem.upper()
    if elem == "O":
        heavy = s.heavy_neighbors(a)
        if len(heavy) != 1:
            return False
        centre = heavy[0]
        order = next((o for k, o in a.neighbors if k == centre.key), 1)
        if order == 2:  # noqa: PLR2004
            return True
        if hydrogen_count(s, a) > 0:
            return False
        # Hydrogens are often absent on carbon, so a carbon with three heavy neighbours is
        # not necessarily sp2; bond orders decide whenever the structure provides them.
        for key, o in centre.neighbors:
            other = s.find(key)
            if o == 2 and other is not None and other.key != a.key and _is_terminal(s, other):  # noqa: PLR2004
                return True
        return not _residue_has_bond_orders(s, a) and len(s.bonded(centre)) == _SP2_NEIGHBOR_COUNT
    if elem == "N":
        return any(a.key == m.key for ring in perception_rings(s) for m in ring.atoms)
    return False


def _alt_suffix(atoms: Sequence[Atom]) -> str:
    """Return `` (alt X)`` when every atom with an alternate location shares the letter X, else ``""``.

    A group label names one conformer only when its atoms agree on which; a group mixing letters
    (or with no letter at all) is not a single conformer, so it gets no suffix.
    """
    letters = {a.alt for a in atoms if a.alt}
    return f" (alt {next(iter(letters))})" if len(letters) == 1 else ""


@dataclass
class Ring:
    """An aromatic ring with its centroid and unit plane normal."""

    atoms: tuple[Atom, ...]
    center: Vec
    normal: Vec

    def label(self) -> str:
        """Return ``chain/resn resi/ringN``, for example ``B/PHE 82/ring6``, with `` (alt A)`` for one conformer."""
        first = self.atoms[0]
        residue = f"{first.chain}/{first.resn} {first.resi}"
        return f"{_object_prefix(first)}{residue}/ring{len(self.atoms)}{_alt_suffix(self.atoms)}"


def _cached_rings(s: Structure, side: int) -> list[Ring]:
    if side not in s.ring_cache:
        s.ring_cache[side] = aromatic_rings(s, side)
    return s.ring_cache[side]


def perception_rings(s: Structure) -> list[Ring]:
    """Return the aromatic rings over every atom of ``s``, whatever its side, cached on ``s``.

    Perception (hydrogen counts, ring-N acceptors, acceptor planes) must see a ring whose
    atoms are only partly selected, so it ignores ``side``. Whether a ring needs bond orders
    is decided per residue, so a ligand without orders keeps its rings beside a protein with them.
    """
    if s.perception_ring_cache is None:
        s.perception_ring_cache = _find_rings(s.atoms, lambda a: _residue_has_bond_orders(s, a))
    return s.perception_ring_cache


def _polygon_area(points: Sequence[Vec]) -> float:
    """Return the area of the polygon, as half the norm of the summed fan cross products."""
    center = centroid(points)
    total: Vec = (0.0, 0.0, 0.0)
    for i, p in enumerate(points):
        total = add(total, cross(sub(p, center), sub(points[(i + 1) % len(points)], center)))
    return 0.5 * norm(total)


def _find_cycles(members: dict[AtomKey, list[AtomKey]]) -> list[list[AtomKey]]:
    """Return the shortest cycle through each bond, up to ring size 6, without duplicates."""
    seen: set[frozenset[AtomKey]] = set()
    cycles: list[list[AtomKey]] = []
    max_path = max(_RING_SIZES) - 1
    for u, neighbors in members.items():
        for v in neighbors:
            if u >= v:
                continue
            # Breadth-first search for the shortest u-to-v path that avoids the u-v bond itself.
            parents: dict[AtomKey, AtomKey | None] = {u: None}
            frontier = [u]
            depth = 0
            found = False
            while frontier and depth < max_path and not found:
                depth += 1
                following: list[AtomKey] = []
                for node in frontier:
                    for nxt in members[node]:
                        if (node == u and nxt == v) or nxt in parents:
                            continue
                        parents[nxt] = node
                        if nxt == v:
                            found = True
                            break
                        following.append(nxt)
                    if found:
                        break
                frontier = following
            if not found:
                continue
            path: list[AtomKey] = []
            step: AtomKey | None = v
            while step is not None:
                path.append(step)
                step = parents[step]
            path.reverse()
            key_set = frozenset(path)
            if len(path) in _RING_SIZES and key_set not in seen:
                seen.add(key_set)
                start = path.index(min(path))
                cycles.append(path[start:] + path[:start])
    return cycles


def aromatic_rings(s: Structure, side: int) -> list[Ring]:
    """Return the planar aromatic 5- and 6-membered rings made of atoms on ``side``.

    Only rings of five and six atoms are searched, so a fused system such as indole
    gives its two rings and no envelope. Ring atoms must be C, N, O or S within 0.15 A
    of their Newell plane. Every ring carbon needs a bond of order 2 or 4, unless no
    atom on this side has a bond above order 1 (ligands loaded without bond orders).
    A polygon with no defined plane is rejected, so degenerate coordinates never pass as planar.
    """
    members = s.side(side)
    has_orders = any(order > 1 for a in members for _k, order in a.neighbors)
    return _find_rings(members, lambda _a: has_orders)


def _find_rings(members: Iterable[Atom], has_orders: Callable[[Atom], bool]) -> list[Ring]:
    """Return the aromatic rings among ``members``; ``has_orders(a)`` says whether ``a`` has bond orders to test."""
    candidates = {a.key: a for a in members if a.elem.upper() in _RING_ELEMENTS}
    graph = {key: [k for k, _order in a.neighbors if k in candidates and k != key] for key, a in candidates.items()}
    rings: list[Ring] = []
    for cycle in _find_cycles(graph):
        atoms = tuple(candidates[k] for k in cycle)
        if any(
            a.elem.upper() == "C" and has_orders(a) and not any(order in _AROMATIC_ORDERS for _k, order in a.neighbors)
            for a in atoms
        ):
            continue
        points = [a.coord for a in atoms]
        if _polygon_area(points) < _MIN_RING_AREA:
            continue
        if plane_deviation(points) > _RING_PLANARITY:
            continue
        rings.append(Ring(atoms=atoms, center=centroid(points), normal=newell_normal(points)))
    return rings


@dataclass
class ChargedGroup:
    """A charged functional group: the charged atoms with their resonance partners."""

    atoms: tuple[Atom, ...]
    charge: int
    center: Vec
    heteroatoms: tuple[Atom, ...]

    def label(self) -> str:
        """Return ``chain/resn resi/+`` or ``/-`` by the net charge, with `` (alt A)`` for one conformer."""
        first = self.atoms[0]
        sign = "+" if self.charge > 0 else "-"
        return f"{_object_prefix(first)}{first.chain}/{first.resn} {first.resi}/{sign}{_alt_suffix(self.atoms)}"


_CENTRAL_ELEMENTS = frozenset({"C", "P", "S"})


def charged_groups(s: Structure, side: int) -> list[ChargedGroup]:
    """Return the charged groups of the atoms on ``side``.

    A charged atom joins the other same-element atoms bonded to the same central C, P
    or S, together with that central atom (carboxylate, guanidinium, phosphate). Two
    charged atoms sharing a central atom form one group. A charged atom with no such
    partner (Lys NZ) is a group on its own. Every atom of a group is on ``side``: a
    central atom on another side contributes neither itself nor its partners.
    """
    members = {a.key: a for a in s.side(side)}
    groups: list[set[AtomKey]] = []
    for a in members.values():
        if a.formal_charge == 0:
            continue
        group = {a.key}
        for central in s.bonded(a):
            # An extension-only central atom (side 0) or one on the other side must not join the group.
            if central.key not in members or central.elem.upper() not in _CENTRAL_ELEMENTS:
                continue
            partners = [
                p for p in s.bonded(central) if p.key in members and p.elem.upper() == a.elem.upper() and p is not a
            ]
            if partners:
                group |= {central.key, *(p.key for p in partners)}
        # Merge with any existing group that shares an atom, so a shared central atom gives one group.
        overlapping = [g for g in groups if g & group]
        for g in overlapping:
            group |= g
            groups.remove(g)
        groups.append(group)
    result: list[ChargedGroup] = []
    for keys in groups:
        atoms = tuple(s.get(k) for k in sorted(keys))
        charge = sum(a.formal_charge for a in atoms)
        if charge == 0:
            continue
        result.append(
            ChargedGroup(
                atoms=atoms,
                charge=charge,
                center=centroid([a.coord for a in atoms]),
                heteroatoms=tuple(a for a in atoms if a.elem.upper() in ("N", "O")),
            )
        )
    return result


@dataclass
class Centroid:
    """A computed point, such as a ring centroid, used as one end of a drawn interaction."""

    label: str
    coord: Vec


# ``Union`` rather than ``|``: a runtime alias of a subscripted tuple and a class needs 3.10 to be safe.
Endpoint = Union[AtomKey, Centroid]  # noqa: UP007


@dataclass
class Interaction:
    """One classified interaction between the two selections.

    ``atoms1`` and ``atoms2`` label the side-1 and side-2 participants (a donor side
    lists ``(donor, H)``). ``end1`` and ``end2`` are the side-1 and side-2 endpoints that
    are drawn. ``side3`` holds the keys of external participants (a water or metal), as
    keys so that the adapter can draw to them. ``donor`` is the donor heavy atom of an
    ``hbond`` row, whichever end is drawn, and ``None`` for every other kind.
    """

    kind: str
    grade: str
    atoms1: tuple[str, ...]
    atoms2: tuple[str, ...]
    measures: dict[str, float]
    note: str
    end1: Endpoint
    end2: Endpoint
    side3: tuple[AtomKey, ...] = ()
    donor: AtomKey | None = None


_INF = math.inf

# Every band is a half-open interval [low, high); a band made of several intervals is
# several tuples of the same grade. The salt bridge is graded by rule, not by bands.
CRITERIA: dict[str, dict[str, Bands]] = {
    "hbond": {
        "h_a": (
            ("poor", 0.0, 1.6),
            ("medium", 1.6, 1.7),
            ("good", 1.7, 2.1),
            ("medium", 2.1, 2.5),
            ("poor", 2.5, 2.8),
        ),
        "d_a": (
            ("poor", 0.0, 2.5),
            ("medium", 2.5, 2.6),
            ("good", 2.6, 3.0),
            ("medium", 3.0, 3.3),
            ("poor", 3.3, 3.6),
        ),
        "dha": (("poor", 120.0, 130.0), ("medium", 130.0, 150.0), ("good", 150.0, 180.0)),
        "hax": (("medium", 90.0, 110.0), ("good", 110.0, 150.0), ("medium", 150.0, 180.0)),
        "oop": (("good", 0.0, 25.0), ("medium", 25.0, 40.0), ("poor", 40.0, 90.0)),
    },
    # Used for rotatable donors, which have no H to measure from. The bands are in the spec.
    "hbond_heavy": {
        "d_a": (
            ("poor", 0.0, 2.5),
            ("medium", 2.5, 2.6),
            ("good", 2.6, 3.0),
            ("medium", 3.0, 3.3),
            ("poor", 3.3, 3.6),
        ),
        "xda": (
            ("poor", 68.5, 75.5),
            ("medium", 75.5, 89.5),
            ("good", 89.5, 129.5),
            ("medium", 129.5, 143.5),
            ("poor", 143.5, 150.5),
        ),
        "dax": (("medium", 90.0, 110.0), ("good", 110.0, 150.0), ("medium", 150.0, 180.0)),
        "oop": (("good", 0.0, 25.0), ("medium", 25.0, 40.0), ("poor", 40.0, 90.0)),
    },
    "salt_bridge": {},
    "halogen": {
        # R_XB above 1.0 is Poor only while X...A is within _HALOGEN_MAX_D.
        "r_xb": (("poor", 0.0, 0.8), ("good", 0.8, 0.95), ("medium", 0.95, 1.0), ("poor", 1.0, _INF)),
        "theta1": (("poor", 140.0, 145.0), ("medium", 145.0, 160.0), ("good", 160.0, 180.0)),
        "theta2": (
            ("poor", 0.0, 90.0),
            ("medium", 90.0, 100.0),
            ("good", 100.0, 140.0),
            ("medium", 140.0, 155.0),
            ("poor", 155.0, 180.0),
        ),
    },
    "pi_pi": {
        "parallel_dcc": (("poor", 0.0, 3.6), ("good", 3.6, 4.0), ("medium", 4.0, 4.4), ("poor", 4.4, 5.5)),
        "parallel_offset": (("medium", 0.0, 1.2), ("good", 1.2, 2.0), ("medium", 2.0, 2.5), ("poor", 2.5, 3.5)),
        "parallel_angle": (("good", 0.0, 20.0), ("medium", 20.0, 30.0)),
        "t_dcc": (("poor", 0.0, 4.6), ("good", 4.6, 5.2), ("medium", 5.2, 5.5), ("poor", 5.5, 6.0)),
        "t_angle": (("poor", 50.0, 60.0), ("medium", 60.0, 70.0), ("good", 70.0, 90.0)),
        # The spec gives "<=2.0" for every grade, so the T-shaped offset only gates the row.
        "t_offset": (("good", 0.0, 2.0),),
    },
    "cation_pi": {
        "d": (("poor", 0.0, 3.4), ("good", 3.4, 4.2), ("medium", 4.2, 5.0), ("poor", 5.0, 6.0)),
        "angle": (("good", 0.0, 25.0), ("medium", 25.0, 40.0), ("poor", 40.0, 60.0)),
    },
    # Every band of C...A (aromatic_hbond), the projection (ch_pi) and the heavy-atom projection is
    # the same grade in the spec, so each only gates the row.
    "aromatic_hbond": {
        "h_a": (("good", 0.0, 2.5), ("medium", 2.5, 2.7), ("poor", 2.7, 2.8)),
        "cha": (("poor", 90.0, 120.0), ("medium", 120.0, 140.0), ("good", 140.0, 180.0)),
        "c_a": (("good", 0.0, 3.7),),
    },
    "ch_pi": {
        "c_cen": (("good", 0.0, 4.0), ("medium", 4.0, 4.3), ("poor", 4.3, 4.5)),
        "ch_cen": (("poor", 120.0, 135.0), ("medium", 135.0, 150.0), ("good", 150.0, 180.0)),
        "proj": (("good", 0.0, 1.2),),
    },
    # A methyl without a trusted H is graded from its C alone.
    "ch_pi_heavy": {
        "c_cen": (("good", 0.0, 4.0), ("medium", 4.0, 4.3), ("poor", 4.3, 4.5)),
        "c_proj": (("good", 0.0, 2.1),),
    },
    "cf_carbonyl": {
        "f_c": (("good", 2.8, 3.2), ("medium", 3.2, 3.5), ("poor", 3.5, 3.7)),
        "f_c_o": (
            ("poor", 60.0, 70.0),
            ("medium", 70.0, 80.0),
            ("good", 80.0, 100.0),
            ("medium", 100.0, 110.0),
            ("poor", 110.0, 120.0),
        ),
    },
    "n_pi_star": {
        "o_c": (("good", 0.0, 3.2), ("medium", 3.2, 3.4), ("poor", 3.4, 3.5)),
        "o_c_o": (
            ("poor", 79.0, 89.0),
            ("medium", 89.0, 99.0),
            ("good", 99.0, 119.0),
            ("medium", 119.0, 129.0),
            ("poor", 129.0, 139.0),
        ),
    },
    "chalcogen": {
        "s_a": (("good", 0.0, 3.2), ("medium", 3.2, 3.32), ("poor", 3.32, 3.6)),
        "csa": (("poor", 120.0, 135.0), ("medium", 135.0, 150.0), ("good", 150.0, 180.0)),
    },
    "amide_pi": {
        "perp": (("good", 3.2, 3.7), ("medium", 3.7, 4.0), ("poor", 4.0, 4.5)),
        "plane_angle": (("good", 0.0, 20.0), ("medium", 20.0, 30.0)),
        "offset": (("good", 0.0, 1.5), ("medium", 1.5, 2.0), ("poor", 2.0, 3.0)),
    },
    "sulfur_pi": {
        "s_cen": (("good", 3.5, 4.0), ("medium", 4.0, 5.0), ("poor", 5.0, 6.0)),
        "angle": (("good", 0.0, 20.0), ("medium", 20.0, 40.0), ("poor", 40.0, 90.0)),
    },
    # The spec grades every anion-pi angle band "<=30", so the angle only gates the row.
    "anion_pi": {
        "d": (("good", 0.0, 4.0), ("medium", 4.0, 4.5), ("poor", 4.5, 5.0)),
        "angle": (("good", 0.0, 30.0),),
    },
    # Delta is the metal-donor distance minus the Harding target. Na and K have wider bands
    # because their targets are less well determined.
    "metal": {
        "delta": (
            ("poor", -_INF, -0.25),
            ("medium", -0.25, -0.15),
            ("good", -0.15, 0.15),
            ("medium", 0.15, 0.40),
            ("poor", 0.40, 0.75),
        ),
        "delta_alkali": (
            ("poor", -_INF, -0.35),
            ("medium", -0.35, -0.25),
            ("good", -0.25, 0.25),
            ("medium", 0.25, 0.50),
            ("poor", 0.50, 0.75),
        ),
    },
    # The spec grades each water-bridge leg by distance and gates a donor leg on PLIP's
    # D-H...Ow >= 100, so the angle only gates the row.
    "water_bridge": {
        "leg": (("medium", 2.5, 2.6), ("good", 2.6, 3.0), ("medium", 3.0, 3.3), ("poor", 3.3, 4.1)),
        "theta": (("good", 100.0, 180.0),),
    },
    # The ratio is the distance over the sum of the PyMOL vdW radii.
    "clash": {"ratio": (("ugly", 0.0, 0.75), ("bad", 0.75, 0.89))},
}

# Scalar limits (angstrom) kept apart from CRITERIA, whose sections hold bands only.
THRESHOLDS: dict[str, float] = {
    # A metal-donor pair with no target is listed, but not graded, below this distance.
    "metal_ungraded_max": 3.0,
    # An n->pi* O...C below this is noted as in Bartlett's outlier range.
    "n_pi_short": 2.6,
}

# Salt-bridge rule edges (angstrom): Good below MIN_GOOD and CEN_GOOD; Medium between
# MIN_GOOD and MIN_MEDIUM; Poor from MIN_MEDIUM while the centroids are within CEN_POOR.
_SALT_MIN_GOOD = 3.2
_SALT_MIN_MEDIUM = 4.0
_SALT_CEN_GOOD = 4.0
_SALT_CEN_POOR = 5.5
# The grid search must reach the largest distance that still gives a row.
_SALT_SEARCH_RADIUS = 6.0
_HBOND_SEARCH_RADIUS = max(high for _g, _low, high in CRITERIA["hbond"]["h_a"])
_HBOND_HEAVY_SEARCH_RADIUS = max(high for _g, _low, high in CRITERIA["hbond_heavy"]["d_a"])
# A donor-centred search for placed and virtual H must cover H...A plus the longest N-H or O-H.
_HBOND_DONOR_SEARCH_RADIUS = _HBOND_SEARCH_RADIUS + 1.2
_NH_LENGTH = 1.01
_CH_LENGTH = 1.08
_SP_CH_LENGTH = 1.06
_TRIGONAL = 120.0
_TETRAHEDRAL_HALF = 54.75
_STEINER_SHORT = 2.5
_SHORT_H_A = 1.6
_PLANE_ANGLE = 90.0

BONDI: dict[str, float] = {"CL": 1.75, "BR": 1.85, "I": 1.98, "N": 1.55, "O": 1.52, "S": 1.80}
_HALOGEN_DONORS = frozenset({"CL", "BR", "I"})
# Maximum X...A distance of a halogen bond (PLIP's cap); it also bounds the grid search.
_HALOGEN_MAX_D = 4.0
_PI_MAX_DCC = 6.0
_PI_SHORT_PARALLEL = 3.6
_PI_SHORT_T = 4.6
_PI_SANDWICH_OFFSET = 1.2
_CATION_PI_SHORT = 3.4


def grade_hbond(
    h_a: float,
    d_a: float,
    dha: float,
    hax: Sequence[float],
    *,
    oop: float | None,
    charge_assisted: bool = False,
) -> str | None:
    """Return the grade of a hydrogen bond from its criteria, or ``None`` when it fails one.

    :param h_a: The H...A distance.
    :param d_a: The D...A distance.
    :param dha: The D-H...A angle.
    :param hax: The H...A-X angle for each heavy neighbour X of the acceptor.
    :param oop: The out-of-plane angle of an sp2 acceptor, or ``None`` for any other acceptor.
    :param charge_assisted: Whether the donor is cationic and the acceptor anionic.
    :returns: The worst criterion grade. A charge-assisted pair with D...A below 2.5 grades
        Medium on that criterion rather than Poor.
    """
    bands = CRITERIA["hbond"]
    d_a_grade = grade_value(bands["d_a"], d_a)
    if charge_assisted and d_a < _STEINER_SHORT:
        d_a_grade = "medium"
    grades = [grade_value(bands["h_a"], h_a), d_a_grade, grade_value(bands["dha"], dha)]
    grades.extend(grade_value(bands["hax"], angle_x) for angle_x in hax)
    if oop is not None:
        grades.append(grade_value(bands["oop"], oop))
    return worst(grades)


def _group_charges(s: Structure) -> dict[AtomKey, int]:
    """Return the net charge of the charged group each atom of sides 1 and 2 belongs to."""
    charges: dict[AtomKey, int] = {}
    for side in (1, 2):
        for group in charged_groups(s, side):
            for a in group.atoms:
                charges[a.key] = group.charge
    return charges


def _plane_normal(s: Structure, acceptor: Atom) -> Vec | None:
    """Return the unit normal of the lone-pair plane of an sp2 acceptor, or ``None`` when it has none."""
    if acceptor.elem.upper() == "O":
        (anchor,) = s.heavy_neighbors(acceptor)
        others = [n for n in s.bonded(anchor) if n.key != acceptor.key]
        if len(others) < 2:  # noqa: PLR2004
            return None
        normal = cross(sub(others[0].coord, anchor.coord), sub(others[1].coord, anchor.coord))
        length = norm(normal)
        return scale(normal, 1.0 / length) if length > 0.0 else None
    # A ring N has at most two bonded atoms, so exactly one 5- or 6-ring holds it; take the
    # smallest if malformed input ever gives two.
    rings = [r for r in perception_rings(s) if any(m.key == acceptor.key for m in r.atoms)]
    return min(rings, key=lambda r: len(r.atoms)).normal if rings else None


def _badness(bands: Bands, value: float) -> int:
    """Return the rank of the grade of ``value`` (higher is worse); a value outside every band ranks worst."""
    grade = grade_value(bands, value)
    return _INTERACTION_GRADES.index(grade) if grade else len(_INTERACTION_GRADES)


def _hbond_note(*, charge_assisted: bool, d_a: float, h_a: float | None) -> str:
    if charge_assisted:
        return "short charge-assisted (Steiner strong)" if d_a < _STEINER_SHORT else "charge-assisted"
    return "shorter than typical; check for a clash" if h_a is not None and h_a < _SHORT_H_A else ""


def _unit(v: Vec) -> Vec | None:
    length = norm(v)
    return scale(v, 1.0 / length) if length > 0.0 else None


def _is_sp2_atom(s: Structure, a: Atom) -> bool:
    """Return whether ``a`` has a bond of order 2 or 4 or is in an aromatic ring."""
    if any(o in _AROMATIC_ORDERS for _k, o in a.neighbors):
        return True
    return any(a.key == m.key for ring in perception_rings(s) for m in ring.atoms)


def is_planar_n(s: Structure, a: Atom) -> bool:
    """Return whether ``a`` is a planar N: aromatic, double-bonded, or bonded to an atom with a double bond.

    That covers amide, guanidinium, amidine and aniline N, whose hydrogens lie in the plane of
    the heavy atoms.
    """
    if a.elem.upper() != "N":
        return False
    return _is_sp2_atom(s, a) or any(any(o in _AROMATIC_ORDERS for _k, o in n.neighbors) for n in _covalent_heavy(s, a))


def _planar_pair(s: Structure, a: Atom, bond_length: float) -> list[Vec]:
    """Return the two H positions of a planar X with one heavy neighbour Y, or ``[]`` without a plane partner.

    Both lie in the plane of X, Y and another neighbour Z of Y, at 120 degrees to X-Y.
    """
    (y,) = _covalent_heavy(s, a)
    z = next((n for n in _covalent_heavy(s, y) if n.key != a.key), None)
    along = _unit(sub(y.coord, a.coord))
    if z is None or along is None:
        return []
    across = sub(z.coord, y.coord)
    side = _unit(sub(across, scale(along, dot(across, along))))
    if side is None:
        return []
    back = scale(along, math.cos(math.radians(_TRIGONAL)))
    sine = math.sin(math.radians(_TRIGONAL))
    return [add(a.coord, scale(add(back, scale(side, sign * sine)), bond_length)) for sign in (1.0, -1.0)]


def _external_bisector(s: Structure, a: Atom, bond_length: float) -> list[Vec]:
    """Return the H position on the external bisector of ``a``'s two heavy neighbours, or ``[]`` when linear."""
    u1, u2 = (_unit(sub(n.coord, a.coord)) for n in _covalent_heavy(s, a))
    if u1 is None or u2 is None:
        return []
    direction = _unit(scale(add(u1, u2), -1.0))
    return [] if direction is None else [add(a.coord, scale(direction, bond_length))]


def _sp3_carbon_hydrogens(s: Structure, a: Atom) -> list[Vec]:
    units = [_unit(sub(n.coord, a.coord)) for n in _covalent_heavy(s, a)]
    vectors = [u for u in units if u is not None]
    if len(vectors) != len(units):
        return []
    if len(vectors) == _RING_DEGREE + 1:
        direction = _unit(scale(add(add(vectors[0], vectors[1]), vectors[2]), -1.0))
        return [] if direction is None else [add(a.coord, scale(direction, _CH_LENGTH))]
    back = _unit(scale(add(vectors[0], vectors[1]), -1.0))
    normal = _unit(cross(vectors[0], vectors[1]))
    if back is None or normal is None:
        return []
    cos_half = math.cos(math.radians(_TETRAHEDRAL_HALF))
    sin_half = math.sin(math.radians(_TETRAHEDRAL_HALF))
    return [
        add(a.coord, scale(add(scale(back, cos_half), scale(normal, sign * sin_half)), _CH_LENGTH))
        for sign in (1.0, -1.0)
    ]


def virtual_hydrogens(s: Structure, a: Atom) -> list[Vec]:
    """Return the H positions that the heavy atoms of ``a`` fix, or ``[]`` when they do not.

    A planar N with two heavy neighbours and one H, or one heavy neighbour and two H, has fixed
    positions (N-H 1.01 A). So has a carbon whose count and neighbours fix them (C-H 1.08 A):
    sp2 with one or two heavy neighbours, sp3 with two or three. A terminal alkyne carbon with
    one H has its H on the line from its neighbour through it (C-H 1.06 A). A methyl carbon,
    every O and S, and any pattern whose count differs from the hydrogen count gives ``[]``.
    """
    elem = a.elem.upper()
    if elem not in ("N", "C") or (elem == "N" and not is_planar_n(s, a)):
        return []
    heavy = len(_covalent_heavy(s, a))
    count = hydrogen_count(s, a)
    if elem == "C" and count == 1 and _is_sp_terminal_carbon(s, a):
        (neighbour,) = _covalent_heavy(s, a)
        along = _unit(sub(a.coord, neighbour.coord))
        return [] if along is None else [add(a.coord, scale(along, _SP_CH_LENGTH))]
    length = _NH_LENGTH if elem == "N" else _CH_LENGTH
    planar = elem == "N" or _is_sp2_atom(s, a)
    if planar and heavy == _RING_DEGREE and count == 1:
        return _external_bisector(s, a, length)
    if planar and heavy == 1 and count == _RING_DEGREE:
        return _planar_pair(s, a, length)
    if not planar and ((heavy == _RING_DEGREE + 1 and count == 1) or (heavy == _RING_DEGREE and count == _RING_DEGREE)):
        return _sp3_carbon_hydrogens(s, a)
    return []


def _is_methyl(s: Structure, a: Atom) -> bool:
    """Return whether ``a`` is a carbon with one heavy neighbour whose valence takes three hydrogens.

    The valence count, not the placed hydrogens, decides: a nitrile, alkyne or carbonyl carbon
    fills its valence with fewer than three and so is not a rotatable methyl.
    """
    return a.elem.upper() == "C" and len(_covalent_heavy(s, a)) == 1 and _implicit_count(s, a) == _RING_DEGREE + 1


def trusted_hydrogens(s: Structure, a: Atom) -> list[Atom]:
    """Return the placed hydrogens of ``a`` that the mode trusts.

    ``explicit`` trusts every one and ``heavy`` none. ``auto`` trusts them on a planar N and on
    a carbon other than a methyl, because the position of any other H is wherever ``h_add`` put it.
    """
    if s.hydrogen_mode == "heavy":
        return []
    placed = s.hydrogens(a)
    if s.hydrogen_mode == "explicit":
        return placed
    elem = a.elem.upper()
    if (elem == "N" and is_planar_n(s, a)) or (elem == "C" and not _is_methyl(s, a)):
        return placed
    return []


def donor_kind(s: Structure, a: Atom) -> str:
    """Return how the donor ``a`` is graded: ``placed``, ``virtual`` or ``rotatable``."""
    if trusted_hydrogens(s, a):
        return "placed"
    if virtual_hydrogens(s, a):
        return "virtual"
    return "rotatable"


def grade_hbond_heavy(
    d_a: float,
    xda: Sequence[float],
    dax: Sequence[float],
    *,
    oop: float | None,
    charge_assisted: bool = False,
) -> str | None:
    """Return the grade of a hydrogen bond measured from the donor heavy atom, or ``None`` when it fails one.

    :param d_a: The D...A distance.
    :param xda: The X-D...A angle for each heavy neighbour X of the donor; empty for water.
    :param dax: The D...A-X angle for each heavy neighbour X of the acceptor.
    :param oop: The out-of-plane angle of an sp2 acceptor, or ``None`` for any other acceptor.
    :param charge_assisted: Whether the donor is cationic and the acceptor anionic.
    :returns: The worst criterion grade, with the charge-assisted rule of :func:`grade_hbond`.
    """
    bands = CRITERIA["hbond_heavy"]
    d_a_grade = grade_value(bands["d_a"], d_a)
    if charge_assisted and d_a < _STEINER_SHORT:
        d_a_grade = "medium"
    grades = [d_a_grade]
    grades.extend(grade_value(bands["xda"], x) for x in xda)
    grades.extend(grade_value(bands["dax"], x) for x in dax)
    if oop is not None:
        grades.append(grade_value(bands["oop"], oop))
    return worst(grades)


def _out_of_plane(s: Structure, acc: Atom, point: Vec) -> float | None:
    """Return the angle between the A->``point`` vector and the lone-pair plane of an sp2 acceptor."""
    if not is_sp2_acceptor(s, acc):
        return None
    normal = _plane_normal(s, acc)
    if normal is None:
        return None
    return abs(_PLANE_ANGLE - vector_angle(sub(point, acc.coord), normal))


Graded = tuple[str, dict[str, float], str]


def _hbond_from_point(s: Structure, donor: Atom, h_coord: Vec, acc: Atom, *, charge_assisted: bool) -> Graded | None:
    """Grade the pair from a hydrogen at ``h_coord``; return ``(grade, measures, note)``."""
    h_a = dist(h_coord, acc.coord)
    d_a = dist(donor.coord, acc.coord)
    dha = angle(donor.coord, h_coord, acc.coord)
    hax = [angle(h_coord, acc.coord, x.coord) for x in s.heavy_neighbors(acc)]
    oop = _out_of_plane(s, acc, h_coord)
    grade = grade_hbond(h_a, d_a, dha, hax, oop=oop, charge_assisted=charge_assisted)
    if grade is None:
        return None
    measures = {"h_a": h_a, "d_a": d_a, "dha": dha}
    if hax:
        # The worst angle is the one that grades worst, so report that one.
        measures["hax"] = max(hax, key=lambda v: _badness(CRITERIA["hbond"]["hax"], v))
    if oop is not None:
        measures["oop"] = oop
    return grade, measures, _hbond_note(charge_assisted=charge_assisted, d_a=d_a, h_a=h_a)


def _worst_heavy_angle(angles: Sequence[float], key: str) -> float:
    return max(angles, key=lambda v: _badness(CRITERIA["hbond_heavy"][key], v))


def _hbond_from_heavy(s: Structure, donor: Atom, acc: Atom, *, charge_assisted: bool) -> Graded | None:
    """Grade the pair from the heavy atoms alone; return ``(grade, measures, note)``."""
    d_a = dist(donor.coord, acc.coord)
    xda = [angle(x.coord, donor.coord, acc.coord) for x in _covalent_heavy(s, donor)]
    dax = [angle(donor.coord, acc.coord, x.coord) for x in s.heavy_neighbors(acc)]
    oop = _out_of_plane(s, acc, donor.coord)
    grade = grade_hbond_heavy(d_a, xda, dax, oop=oop, charge_assisted=charge_assisted)
    if grade is None:
        return None
    measures = {"d_a": d_a}
    if xda:
        measures["xda"] = _worst_heavy_angle(xda, "xda")
    if dax:
        measures["dax"] = _worst_heavy_angle(dax, "dax")
    if oop is not None:
        measures["oop"] = oop
    return grade, measures, _hbond_note(charge_assisted=charge_assisted, d_a=d_a, h_a=None)


def _hbond_row(  # noqa: PLR0917  # one row from its already computed parts
    donor: Atom,
    acc: Atom,
    donor_labels: tuple[str, ...],
    donor_end: AtomKey,
    graded: Graded,
    notes: Iterable[str],
) -> Interaction:
    grade, measures, note = graded
    acceptor_labels: tuple[str, ...] = (acc.label(),)
    row_note = compose_note([*notes, note])
    if donor.side == 1:
        return Interaction(
            "hbond", grade, donor_labels, acceptor_labels, measures, row_note, donor_end, acc.key, donor=donor.key
        )
    return Interaction(
        "hbond", grade, acceptor_labels, donor_labels, measures, row_note, acc.key, donor_end, donor=donor.key
    )


def _merge_directions(candidates: list[tuple[Interaction, AtomKey, AtomKey]]) -> Interaction:
    """Keep the best row of one heavy-atom-drawn pair; ``either may donate`` only when the donors differ.

    Candidates are ``(row, donor key, hydrogen key)``, the hydrogen key being the donor's own for a row
    not tied to a placed H. The best grade wins; on a tie the lower donor key, then the lower hydrogen key. Neither
    depends on which selection is side 1, so swapping the selections keeps the same row.
    """
    best, _donor_key, _h_key = min(candidates, key=lambda c: (_INTERACTION_GRADES.index(c[0].grade), c[1], c[2]))
    if len({donor_key for _row, donor_key, _h in candidates}) > 1:
        best.note = compose_note([best.note, "either may donate"])
    return best


def detect_hbond(s: Structure, grid: Grid, heavy: bool = False) -> list[Interaction]:
    """Return one row per donor and acceptor pair across sides 1 and 2.

    A donor is graded from each placed H the mode trusts, from the virtual H of a planar N, or,
    when it is rotatable, from the heavy atoms alone (one row per pair, both directions tried
    when each end is also a rotatable donor). A donor with two acceptors in range gives two rows.
    ``grid`` indexes the participant atoms. With ``heavy``, or under ``hydrogens=heavy``, the drawn
    end on the donor side is the donor heavy atom, not the H; virtual and rotatable rows always are.
    """
    charges = _group_charges(s)
    draw_heavy = heavy or s.hydrogen_mode == "heavy"
    donors = sorted((a for a in s.atoms if a.side in (1, 2) and is_donor(s, a)), key=lambda a: (a.side, a.key))
    rows: list[Interaction] = []
    # Virtual and rotatable donors are drawn from the heavy atom, so both directions of a pair
    # would be the same dash; they are merged into one row per pair.
    heavy_drawn: dict[frozenset[AtomKey], list[tuple[Interaction, AtomKey, AtomKey]]] = {}
    for donor in donors:
        kind = donor_kind(s, donor)
        radius = _HBOND_HEAVY_SEARCH_RADIUS if kind == "rotatable" else _HBOND_DONOR_SEARCH_RADIUS
        for acc in sorted(grid.near(donor.coord, radius), key=lambda a: a.key):
            if acc.side != 3 - donor.side or not is_hbond_acceptor(s, acc):
                continue
            assisted = charges.get(donor.key, 0) > 0 and charges.get(acc.key, 0) < 0
            perception = perception_notes(s, [donor, acc])
            if kind == "placed":
                for h in sorted(trusted_hydrogens(s, donor), key=lambda a: a.key):
                    graded = _hbond_from_point(s, donor, h.coord, acc, charge_assisted=assisted)
                    if graded is not None:
                        end = donor.key if draw_heavy else h.key
                        row = _hbond_row(donor, acc, (donor.label(), h.label()), end, graded, perception)
                        if draw_heavy:
                            # Drawn from the heavy atom, two H of one donor would give the same dash.
                            heavy_drawn.setdefault(frozenset((donor.key, acc.key)), []).append((row, donor.key, h.key))
                        else:
                            rows.append(row)
            elif kind == "virtual":
                options = (
                    _hbond_from_point(s, donor, p, acc, charge_assisted=assisted) for p in virtual_hydrogens(s, donor)
                )
                # Both H of an NH2 are drawn from the same N, so the pair gives one row, the better one.
                best = min(
                    (g for g in options if g is not None), key=lambda g: _INTERACTION_GRADES.index(g[0]), default=None
                )
                if best is not None:
                    row = _hbond_row(donor, acc, (donor.label(),), donor.key, best, ["virtual H", *perception])
                    heavy_drawn.setdefault(frozenset((donor.key, acc.key)), []).append((row, donor.key, donor.key))
            else:
                graded = _hbond_from_heavy(s, donor, acc, charge_assisted=assisted)
                if graded is not None:
                    notes = ["graded from heavy atoms", *perception]
                    row = _hbond_row(donor, acc, (donor.label(),), donor.key, graded, notes)
                    heavy_drawn.setdefault(frozenset((donor.key, acc.key)), []).append((row, donor.key, donor.key))
    rows.extend(_merge_directions(found) for found in heavy_drawn.values())
    return rows


def grade_salt_bridge(min_dist: float, cen_dist: float) -> str | None:
    """Return the grade of a salt bridge from its closest heteroatom distance and centroid distance.

    Good needs *min* below 3.2 and *cen* below 4.0. Medium is *min* in [3.2, 4.0), or
    *min* below 3.2 with *cen* of 4.0 or more (an N-O bridge). Poor is *min* of 4.0 or more
    with *cen* below 5.5. Anything else is not a salt bridge.
    """
    if min_dist < _SALT_MIN_GOOD:
        return "good" if cen_dist < _SALT_CEN_GOOD else "medium"
    if min_dist < _SALT_MIN_MEDIUM:
        return "medium"
    return "poor" if cen_dist < _SALT_CEN_POOR else None


def detect_salt_bridge(s: Structure, grid: Grid) -> list[Interaction]:
    """Return one row per cationic and anionic charged-group pair across sides 1 and 2.

    The drawn ends are the closest heteroatom pair of the two groups. The measures are
    ``min`` (that distance) and ``cen`` (the distance between the group centroids).
    """
    groups1 = [g for g in charged_groups(s, 1) if g.heteroatoms]
    groups2 = [g for g in charged_groups(s, 2) if g.heteroatoms]
    owner2 = {a.key: j for j, g in enumerate(groups2) for a in g.heteroatoms}
    rows: list[Interaction] = []
    for g1 in groups1:
        # Collect candidate partners from the grid so that distant groups are never compared.
        partners = {
            owner2[a.key] for h1 in g1.heteroatoms for a in grid.near(h1.coord, _SALT_SEARCH_RADIUS) if a.key in owner2
        }
        for j in sorted(partners):
            g2 = groups2[j]
            if g1.charge * g2.charge >= 0:
                continue
            min_dist, a1, a2 = min(
                ((dist(x.coord, y.coord), x, y) for x in g1.heteroatoms for y in g2.heteroatoms),
                key=lambda item: item[0],
            )
            cen_dist = dist(g1.center, g2.center)
            grade = grade_salt_bridge(min_dist, cen_dist)
            if grade is None:
                continue
            rows.append(
                Interaction(
                    "salt_bridge",
                    grade,
                    tuple(a.label() for a in g1.atoms),
                    tuple(a.label() for a in g2.atoms),
                    {"min": min_dist, "cen": cen_dist},
                    "",
                    a1.key,
                    a2.key,
                )
            )
    return rows


def detect_halogen(s: Structure, grid: Grid) -> list[Interaction]:
    """Return one row per Cl, Br or I donor and N, O or S acceptor pair across sides 1 and 2.

    theta1 is measured at the halogen from its carbon and theta2 at the acceptor from each
    of its heavy neighbours; the worst angle of each counts. Neighbours on side 0 supply
    geometry only. The drawn ends are the halogen and the acceptor.
    """
    bands = CRITERIA["halogen"]
    rows: list[Interaction] = []
    for x in sorted(
        (a for a in s.atoms if a.side in (1, 2) and a.elem.upper() in _HALOGEN_DONORS), key=lambda a: a.key
    ):
        # theta1 is defined as C-X...A, so a halogen bonded to anything else has no valid geometry.
        carbons = [c for c in s.heavy_neighbors(x) if c.elem.upper() == "C"]
        if not carbons:
            continue
        for acc in sorted(grid.near(x.coord, _HALOGEN_MAX_D), key=lambda a: a.key):
            if acc.side != 3 - x.side or acc.elem.upper() not in ("N", "O", "S") or not is_acceptor(s, acc):
                continue
            d = dist(x.coord, acc.coord)
            r_xb = d / (BONDI[x.elem.upper()] + BONDI[acc.elem.upper()])
            acc_neighbors = s.heavy_neighbors(acc)
            if not acc_neighbors:
                # Without a neighbour theta2 is undefined, so the pair cannot be graded.
                continue
            theta1 = max(
                (angle(c.coord, x.coord, acc.coord) for c in carbons), key=lambda v: _badness(bands["theta1"], v)
            )
            theta2s = [angle(x.coord, acc.coord, b.coord) for b in acc_neighbors]
            grades = [grade_value(bands["r_xb"], r_xb), grade_value(bands["theta1"], theta1)]
            grades.extend(grade_value(bands["theta2"], t) for t in theta2s)
            grade = worst(grades)
            if grade is None:
                continue
            measures = {
                "d": d,
                "r_xb": r_xb,
                "theta1": theta1,
                "theta2": max(theta2s, key=lambda v: _badness(bands["theta2"], v)),
            }
            labels1, labels2 = ((x.label(),), (acc.label(),)) if x.side == 1 else ((acc.label(),), (x.label(),))
            end1, end2 = (x.key, acc.key) if x.side == 1 else (acc.key, x.key)
            note = compose_note(perception_notes(s, [acc]))
            rows.append(Interaction("halogen", grade, labels1, labels2, measures, note, end1, end2))
    return rows


def _ring_pair_row(r1: Ring, r2: Ring) -> Interaction | None:
    bands = CRITERIA["pi_pi"]
    v = sub(r2.center, r1.center)
    dcc = norm(v)
    if dcc >= _PI_MAX_DCC:
        return None
    plane = vector_angle(r1.normal, r2.normal)
    plane = min(plane, 180.0 - plane)
    offset = min(norm(sub(v, scale(n, dot(v, n)))) for n in (r1.normal, r2.normal))
    notes: list[str] = []
    angle_grade = grade_value(bands["parallel_angle"], plane)
    if angle_grade is not None:
        grades = [
            angle_grade,
            grade_value(bands["parallel_dcc"], dcc),
            grade_value(bands["parallel_offset"], offset),
        ]
        if dcc < _PI_SHORT_PARALLEL:
            notes.append("short")
        if offset < _PI_SANDWICH_OFFSET:
            notes.append("sandwich")
    else:
        # The folded angle ends at 90, which the generic 180-degree rule does not cover.
        grades = [
            grade_value(bands["t_angle"], min(plane, math.nextafter(_PLANE_ANGLE, 0.0))),
            grade_value(bands["t_dcc"], dcc),
            grade_value(bands["t_offset"], offset),
        ]
        if dcc < _PI_SHORT_T:
            notes.append("short")
    grade = worst(grades)
    if grade is None:
        return None
    measures = {"dcc": dcc, "offset": offset, "plane_angle": plane}
    return Interaction(
        "pi_pi",
        grade,
        (r1.label(),),
        (r2.label(),),
        measures,
        "; ".join(notes),
        Centroid(r1.label(), r1.center),
        Centroid(r2.label(), r2.center),
    )


def detect_pi_pi(s: Structure, grid: Grid) -> list[Interaction]:  # noqa: ARG001  # ring pairs are few, so no grid
    """Return one row per ring pair across sides 1 and 2 that stacks or forms a T.

    A fused system gives one row per ring that passes. The drawn ends are the ring centroids.
    """
    rows: list[Interaction] = []
    for r1 in _cached_rings(s, 1):
        for r2 in _cached_rings(s, 2):
            row = _ring_pair_row(r1, r2)
            if row is not None:
                rows.append(row)
    return rows


def detect_cation_pi(s: Structure, grid: Grid) -> list[Interaction]:  # noqa: ARG001  # groups and rings are few, so no grid
    """Return one row per cationic group and aromatic ring pair on opposite sides.

    The group is located at its centroid. The drawn cation end is the group atom nearest
    that centroid; the ring end is the ring centroid.
    """
    bands = CRITERIA["cation_pi"]
    rows: list[Interaction] = []
    for cation_side in (1, 2):
        for group in (g for g in charged_groups(s, cation_side) if g.charge > 0):
            nearest = min(group.atoms, key=lambda a: dist(a.coord, group.center))
            group_labels = tuple(a.label() for a in group.atoms)
            for ring in _cached_rings(s, 3 - cation_side):
                v = sub(group.center, ring.center)
                d = norm(v)
                ring_angle = vector_angle(ring.normal, v)
                ring_angle = min(ring_angle, 180.0 - ring_angle)
                grade = worst([grade_value(bands["d"], d), grade_value(bands["angle"], ring_angle)])
                if grade is None:
                    continue
                note = "short" if d < _CATION_PI_SHORT else ""
                ring_end = Centroid(ring.label(), ring.center)
                measures = {"d": d, "angle": ring_angle}
                ring_labels = (ring.label(),)
                if cation_side == 1:
                    row = Interaction(
                        "cation_pi", grade, group_labels, ring_labels, measures, note, nearest.key, ring_end
                    )
                else:
                    row = Interaction(
                        "cation_pi", grade, ring_labels, group_labels, measures, note, ring_end, nearest.key
                    )
                rows.append(row)
    return rows


# Harding 2006 Table 4 targets (angstrom) by metal and donor type. A missing entry has no target.
METAL_TARGETS: dict[str, dict[str, float]] = {
    "NA": {"OH2": 2.41, "ASPGLU_O": 2.41, "CO": 2.38},
    "MG": {"OH2": 2.07, "ASPGLU_O": 2.07, "CO": 2.26},
    "K": {"OH2": 2.81, "ASPGLU_O": 2.82, "CO": 2.74},
    "CA": {"OH2": 2.39, "ASPGLU_O": 2.36, "CO": 2.36},
    "MN": {"OH2": 2.19, "ASPGLU_O": 2.15, "CO": 2.19, "HIS_N": 2.21, "CYS_S": 2.35},
    "FE": {"OH2": 2.09, "ASPGLU_O": 2.04, "CO": 2.04, "HIS_N": 2.16, "CYS_S": 2.30},
    "CO": {"OH2": 2.09, "ASPGLU_O": 2.05, "CO": 2.08, "HIS_N": 2.14, "CYS_S": 2.25},
    "CU": {"OH2": 2.13, "ASPGLU_O": 1.99, "CO": 2.04, "HIS_N": 2.02, "CYS_S": 2.15},
    "ZN": {"OH2": 2.09, "ASPGLU_O": 1.99, "CO": 2.07, "HIS_N": 2.03, "CYS_S": 2.31},
    # Bazayeva 2024 (Ni-His Nepsilon2), not Harding; low confidence.
    "NI": {"HIS_N": 2.10},
}
_ALKALI = frozenset({"NA", "K"})
# The grid search must reach the largest distance that can still be graded.
_METAL_SEARCH_RADIUS = max(max(targets.values()) for targets in METAL_TARGETS.values()) + max(
    high for bands in CRITERIA["metal"].values() for _g, _low, high in bands
)
_EXTERNAL_SIDE = 3
_METAL_DONORS = frozenset({"O", "N", "S"})
_ANIONIC_CENTRALS = frozenset({"C", "P", "S"})


def _covalent_heavy(s: Structure, a: Atom) -> list[Atom]:
    """Return the heavy neighbours of ``a`` that are not metals.

    Structures from PyMOL carry explicit metal-donor bonds (LINK and CONECT records), so a
    coordinated donor has a metal among its neighbours. Donor typing must see only the
    covalent skeleton, or a carboxylate O bonded to the metal reads as having two neighbours.
    """
    return [n for n in s.heavy_neighbors(a) if n.elem.upper() not in METALS]


def _placed_hydrogens(s: Structure, a: Atom) -> list[Atom]:
    """Return the hydrogens bonded to ``a`` that the mode trusts (none under ``heavy``)."""
    return [] if s.hydrogen_mode == "heavy" else s.hydrogens(a)


def _terminal_oxygens(s: Structure, central: Atom) -> list[Atom]:
    """Return the O atoms bonded to ``central`` that have no other covalent heavy neighbour."""
    return [o for o in s.bonded(central) if o.elem.upper() == "O" and len(_covalent_heavy(s, o)) == 1]


def donor_type(s: Structure, a: Atom) -> tuple[str, str]:
    """Return the Harding donor type of ``a`` and a note.

    The type is one of ``OH2``, ``ASPGLU_O``, ``CO``, ``HIS_N`` and ``CYS_S``. An O that is
    neither water, anionic, carboxylate nor carbonyl uses the water target, and an N outside
    an aromatic ring uses the histidine target; the note says so in both cases.
    """
    elem = a.elem.upper()
    if elem == "S":
        return "CYS_S", ""
    if elem == "N":
        in_ring = any(a.key == m.key for ring in perception_rings(s) for m in ring.atoms)
        return ("HIS_N", "") if in_ring else ("HIS_N", "His N target used")
    if a.is_water:
        return "OH2", ""
    heavy = _covalent_heavy(s, a)
    # An acid O reads as a hydroxyl only when its H is placed. An implicit count cannot tell
    # an Asp or Glu carboxylate, whose O usually carries no formal charge, from an acid.
    if len(heavy) == 1 and not _placed_hydrogens(s, a):
        central = heavy[0]
        if central.elem.upper() in _ANIONIC_CENTRALS:
            # The charge may sit on a resonance partner, so check every terminal O of the central atom.
            terminals = _terminal_oxygens(s, central)
            if a.formal_charge < 0 or any(o.formal_charge < 0 for o in terminals):
                return "ASPGLU_O", ""
            # Asp and Glu usually carry no formal charge, so a C with two hydrogen-free O is a carboxylate.
            oxygens = [o for o in _covalent_heavy(s, central) if o.elem.upper() == "O"]
            if (
                central.elem.upper() == "C"
                and len(oxygens) == len(terminals) == 2  # noqa: PLR2004
                and not any(_placed_hydrogens(s, o) for o in oxygens)
            ):
                return "ASPGLU_O", ""
        double_c = central.elem.upper() == "C" and any(k == central.key and order == 2 for k, order in a.neighbors)  # noqa: PLR2004
        if double_c or (a.is_protein and a.name == "O"):
            return "CO", ""
    # A phenolate, alkoxide, N-oxide O or lone hydroxide is as anionic as a carboxylate O, but its
    # centre is not one of the usual ones, so the note flags that the Asp/Glu target is borrowed.
    anionic = a.formal_charge == -1 or _on_saturated_n(s, a)
    other_centre = not heavy or heavy[0].elem.upper() not in _ANIONIC_CENTRALS
    if len(heavy) <= 1 and anionic and other_centre and not _placed_hydrogens(s, a):
        return "ASPGLU_O", "anionic O target used"
    return "OH2", "OH2 target used"


def _metal_grade(metal: Atom, donor: Atom, dtype: str) -> tuple[str, dict[str, float]] | None:
    """Return the grade and measures of a metal-donor pair, or ``None`` when it gives no row."""
    d = dist(metal.coord, donor.coord)
    target = METAL_TARGETS[metal.elem.upper()].get(dtype)
    if target is None:
        return ("ungraded", {"d": d}) if d < THRESHOLDS["metal_ungraded_max"] else None
    delta = d - target
    bands = CRITERIA["metal"]["delta_alkali" if metal.elem.upper() in _ALKALI else "delta"]
    grade = grade_value(bands, delta)
    if grade is None:
        return None
    return grade, {"d": d, "target": target, "delta": delta}


def _is_bidentate(s: Structure, metal: Atom, donor: Atom, dtype: str) -> bool:
    """Return whether another carboxylate O of the donor's group also coordinates ``metal``."""
    if dtype != "ASPGLU_O":
        return False
    for central in _covalent_heavy(s, donor):
        for other in _terminal_oxygens(s, central):
            if (
                other.key != donor.key
                and other.side == donor.side
                and donor_type(s, other)[0] == "ASPGLU_O"
                and _metal_grade(metal, other, "ASPGLU_O") is not None
            ):
                return True
    return False


def detect_metal(s: Structure, grid: Grid) -> list[Interaction]:
    """Return one row per metal and donor atom pair, graded by distance from the Harding target.

    A pair is a metal and a donor on sides 1 and 2, or a side-3 metal and a donor on side 1
    or 2. A pair with no target is ``ungraded`` and carries only its distance. The drawn ends
    are the metal and the donor; an external metal goes in ``side3`` and its row lists only
    the donor.
    """
    rows: list[Interaction] = []
    metals = sorted((a for a in s.atoms if a.side in (1, 2, 3) and a.elem.upper() in METALS), key=lambda a: a.key)
    for metal in metals:
        for donor in sorted(grid.near(metal.coord, _METAL_SEARCH_RADIUS), key=lambda a: a.key):
            if donor.side not in (1, 2) or donor.side == metal.side or donor.elem.upper() not in _METAL_DONORS:
                continue
            dtype, note = donor_type(s, donor)
            graded = _metal_grade(metal, donor, dtype)
            if graded is None:
                continue
            grade, measures = graded
            notes = [*perception_notes(s, [donor]), note]
            if grade != "ungraded" and _is_bidentate(s, metal, donor, dtype):
                notes.append("bidentate")
            # An external metal is not a participant on either side, so only the donor is labelled.
            external = (metal.key,) if metal.side == _EXTERNAL_SIDE else ()
            metal_label: tuple[str, ...] = () if external else (metal.label(),)
            donor_label: tuple[str, ...] = (donor.label(),)
            if donor.side == 1:
                labels1, labels2, end1, end2 = donor_label, metal_label, donor.key, metal.key
            else:
                labels1, labels2, end1, end2 = metal_label, donor_label, metal.key, donor.key
            rows.append(
                Interaction("metal", grade, labels1, labels2, measures, compose_note(notes), end1, end2, external)
            )
    return rows


def _outer_edge(bands: Bands) -> float:
    return max(high for _grade, _low, high in bands)


_AROMATIC_HBOND_RADIUS = _outer_edge(CRITERIA["aromatic_hbond"]["c_a"])
_CH_PI_RADIUS = _outer_edge(CRITERIA["ch_pi"]["c_cen"])
_CF_RADIUS = _outer_edge(CRITERIA["cf_carbonyl"]["f_c"])
_N_PI_RADIUS = _outer_edge(CRITERIA["n_pi_star"]["o_c"])
_DOUBLE_BOND = 2


def _best(options: Iterable[tuple[str, T]]) -> tuple[str, T] | None:
    """Return the option with the best grade (the first on a tie), or ``None`` without options."""
    return min(options, key=lambda o: _INTERACTION_GRADES.index(o[0]), default=None)


def _ordered_row(  # noqa: PLR0917  # one row from its already computed parts
    kind: str,
    grade: str,
    first_side: int,
    parts_a: tuple[tuple[str, ...], Endpoint],
    parts_b: tuple[tuple[str, ...], Endpoint],
    measures: dict[str, float],
    note: str,
) -> Interaction:
    """Build a row in which participant ``a`` is on ``first_side`` and ``b`` on the other side."""
    labels_a, end_a = parts_a
    labels_b, end_b = parts_b
    if first_side == 1:
        return Interaction(kind, grade, labels_a, labels_b, measures, note, end_a, end_b)
    return Interaction(kind, grade, labels_b, labels_a, measures, note, end_b, end_a)


def _plane_distance(ring: Ring, point: Vec) -> float:
    """Return the distance from the ring centroid of ``point`` projected onto the ring plane."""
    v = sub(point, ring.center)
    return norm(sub(v, scale(ring.normal, dot(v, ring.normal))))


def _carbonyl_oxygens(s: Structure, c: Atom) -> list[Atom]:
    """Return the oxygens double-bonded to ``c``."""
    return [
        o
        for o in s.bonded(c)
        if o.elem.upper() == "O" and any(k == c.key and n == _DOUBLE_BOND for k, n in o.neighbors)
    ]


def _carbonyl_carbons(s: Structure, o: Atom) -> list[Atom]:
    """Return the carbons double-bonded to the oxygen ``o``."""
    return [
        c
        for c in s.bonded(o)
        if c.elem.upper() == "C" and any(k == c.key and n == _DOUBLE_BOND for k, n in o.neighbors)
    ]


def detect_aromatic_hbond(s: Structure, grid: Grid) -> list[Interaction]:
    """Return one row per aromatic C-H and acceptor pair across sides 1 and 2.

    The H is a trusted placed one or, failing that, the virtual H the ring fixes (drawn from the C,
    with the note ``virtual H``). The acceptor is as for H-bonds.
    """
    bands = CRITERIA["aromatic_hbond"]
    in_ring = {m.key for ring in perception_rings(s) for m in ring.atoms if m.elem.upper() == "C"}
    rows: list[Interaction] = []
    for c in sorted((a for a in s.atoms if a.side in (1, 2) and a.key in in_ring), key=lambda a: a.key):
        placed = trusted_hydrogens(s, c)
        points: list[tuple[Vec, Atom | None]] = [(h.coord, h) for h in placed]
        if not placed:
            points = [(p, None) for p in virtual_hydrogens(s, c)]
        if not points:
            continue
        for acc in sorted(grid.near(c.coord, _AROMATIC_HBOND_RADIUS), key=lambda a: a.key):
            if acc.side != 3 - c.side or not is_hbond_acceptor(s, acc):
                continue
            c_a = dist(c.coord, acc.coord)
            for coord, h in points:
                h_a = dist(coord, acc.coord)
                cha = angle(c.coord, coord, acc.coord)
                grade = worst(
                    [grade_value(bands["h_a"], h_a), grade_value(bands["cha"], cha), grade_value(bands["c_a"], c_a)]
                )
                if grade is None:
                    continue
                note = compose_note(["" if h is not None else "virtual H", *perception_notes(s, [acc])])
                labels = (c.label(),) if h is None else (c.label(), h.label())
                measures = {"h_a": h_a, "cha": cha, "c_a": c_a}
                end = c.key if h is None else h.key
                rows.append(
                    _ordered_row(
                        "aromatic_hbond", grade, c.side, (labels, end), ((acc.label(),), acc.key), measures, note
                    )
                )
    return rows


def _ch_pi_row(s: Structure, c: Atom, ring: Ring) -> Interaction | None:
    """Grade the C of side ``c.side`` against ``ring``: from its trusted or virtual H, else (a methyl) from the C."""
    c_cen = dist(c.coord, ring.center)
    if grade_value(CRITERIA["ch_pi"]["c_cen"], c_cen) is None:
        return None
    ring_labels = (ring.label(),)
    ring_end = Centroid(ring.label(), ring.center)
    placed = trusted_hydrogens(s, c)
    points: list[tuple[Vec, Atom | None]] = [(h.coord, h) for h in placed]
    if not placed:
        points = [(p, None) for p in virtual_hydrogens(s, c)]
    if not points:
        if not _is_methyl(s, c):
            return None
        heavy = CRITERIA["ch_pi_heavy"]
        c_proj = _plane_distance(ring, c.coord)
        grade = worst([grade_value(heavy["c_cen"], c_cen), grade_value(heavy["c_proj"], c_proj)])
        if grade is None:
            return None
        measures = {"c_cen": c_cen, "c_proj": c_proj}
        return _ordered_row(
            "ch_pi", grade, c.side, ((c.label(),), c.key), (ring_labels, ring_end), measures, "graded from heavy atoms"
        )
    bands = CRITERIA["ch_pi"]
    options: list[tuple[str, tuple[Vec, Atom | None, dict[str, float]]]] = []
    for coord, h in points:
        ch_cen = angle(c.coord, coord, ring.center)
        proj = _plane_distance(ring, coord)
        grade = worst(
            [grade_value(bands["c_cen"], c_cen), grade_value(bands["ch_cen"], ch_cen), grade_value(bands["proj"], proj)]
        )
        if grade is not None:
            options.append((grade, (coord, h, {"c_cen": c_cen, "ch_cen": ch_cen, "proj": proj})))
    # One row per C and ring, from the best H: the H of a CH2 are drawn to the same centroid.
    found = _best(options)
    if found is None:
        return None
    grade, (_coord, h, measures) = found
    labels = (c.label(),) if h is None else (c.label(), h.label())
    end = c.key if h is None else h.key
    note = "virtual H" if h is None else ""
    return _ordered_row("ch_pi", grade, c.side, (labels, end), (ring_labels, ring_end), measures, note)


def detect_ch_pi(s: Structure, grid: Grid) -> list[Interaction]:
    """Return one row per carbon and aromatic ring pair on opposite sides.

    The C-H is a trusted placed one or a virtual one; a methyl without a trusted H is graded from
    heavy atoms. Rows without a placed H are drawn from the C; the ring end is its centroid.
    """
    rows: list[Interaction] = []
    for ring_side in (1, 2):
        for ring in _cached_rings(s, ring_side):
            near = grid.near(ring.center, _CH_PI_RADIUS)
            for c in sorted(
                (a for a in near if a.side == 3 - ring_side and a.elem.upper() == "C"), key=lambda a: a.key
            ):
                row = _ch_pi_row(s, c, ring)
                if row is not None:
                    rows.append(row)
    return rows


def _best_over_carbonyl_o(
    s: Structure, probe: Atom, c: Atom, bands: dict[str, Bands], names: tuple[str, str]
) -> tuple[str, dict[str, float]] | None:
    """Grade ``probe`` against carbonyl carbon ``c`` through each of its carbonyl O; return the best.

    ``names`` holds the CRITERIA keys of the probe...C distance and the probe...C=O angle, which
    are also the measure names.
    """
    dist_name, angle_name = names
    d = dist(probe.coord, c.coord)
    options: list[tuple[str, dict[str, float]]] = []
    for o in _carbonyl_oxygens(s, c):
        theta = angle(probe.coord, c.coord, o.coord)
        grade = worst([grade_value(bands[dist_name], d), grade_value(bands[angle_name], theta)])
        if grade is not None:
            options.append((grade, {dist_name: d, angle_name: theta}))
    return _best(options)


def detect_cf_carbonyl(s: Structure, grid: Grid) -> list[Interaction]:
    """Return one row per C-bound fluorine and carbonyl carbon pair across sides 1 and 2."""
    bands = CRITERIA["cf_carbonyl"]
    rows: list[Interaction] = []
    fluorines = (a for a in s.atoms if a.side in (1, 2) and a.elem.upper() == "F")
    for f in sorted(fluorines, key=lambda a: a.key):
        if not any(n.elem.upper() == "C" for n in s.heavy_neighbors(f)):
            continue
        for c in sorted(grid.near(f.coord, _CF_RADIUS), key=lambda a: a.key):
            if c.side != 3 - f.side or c.elem.upper() != "C":
                continue
            found = _best_over_carbonyl_o(s, f, c, bands, ("f_c", "f_c_o"))
            if found is not None:
                grade, measures = found
                rows.append(
                    _ordered_row(
                        "cf_carbonyl", grade, f.side, ((f.label(),), f.key), ((c.label(),), c.key), measures, ""
                    )
                )
    return rows


def detect_n_pi_star(s: Structure, grid: Grid) -> list[Interaction]:
    """Return one row per carbonyl O and carbonyl C pair, the C on the other side from the O."""
    bands = CRITERIA["n_pi_star"]
    rows: list[Interaction] = []
    for o in sorted((a for a in s.atoms if a.side in (1, 2) and a.elem.upper() == "O"), key=lambda a: a.key):
        if not _carbonyl_carbons(s, o):
            continue
        for c in sorted(grid.near(o.coord, _N_PI_RADIUS), key=lambda a: a.key):
            if c.side != 3 - o.side or c.elem.upper() != "C":
                continue
            found = _best_over_carbonyl_o(s, o, c, bands, ("o_c", "o_c_o"))
            if found is not None:
                grade, measures = found
                note = "short (Bartlett outlier range)" if measures["o_c"] < THRESHOLDS["n_pi_short"] else ""
                rows.append(
                    _ordered_row(
                        "n_pi_star", grade, o.side, ((o.label(),), o.key), ((c.label(),), c.key), measures, note
                    )
                )
    return rows


_CHALCOGEN_RADIUS = _outer_edge(CRITERIA["chalcogen"]["s_a"])
_AMIDE_PI_RADIUS = math.hypot(_outer_edge(CRITERIA["amide_pi"]["perp"]), _outer_edge(CRITERIA["amide_pi"]["offset"]))
_SULFUR_PI_RADIUS = _outer_edge(CRITERIA["sulfur_pi"]["s_cen"])
_ANION_PI_RADIUS = _outer_edge(CRITERIA["anion_pi"]["d"])
_NORMAL_MAX_ANGLE = 90.0
_RING_F_MIN = 2


def is_electron_poor(s: Structure, ring: Ring) -> bool:
    """Return whether ``ring`` has a pyridine-type N or at least two F substituents.

    A pyridine-type N is a ring N with two heavy neighbours, both in the ring, and a hydrogen count
    of 0. The count is the one perception gives, so Kekule, aromatic-order and order-less rings agree.
    """
    members = {a.key for a in ring.atoms}
    for a in ring.atoms:
        if a.elem.upper() != "N" or hydrogen_count(s, a) != 0:
            continue
        heavy = s.heavy_neighbors(a)
        if len(heavy) == _RING_DEGREE and all(n.key in members for n in heavy):
            return True
    fluorines = {n.key for a in ring.atoms for n in s.heavy_neighbors(a) if n.elem.upper() == "F"}
    return len(fluorines) >= _RING_F_MIN


def _is_pyridine_type_n(s: Structure, a: Atom) -> bool:
    """Return whether ``a`` is a ring N with two heavy neighbours, both in one of its rings, and no hydrogen.

    Metals bonded to the N (explicit coordination) are not neighbours here.
    The count is the one perception gives, so Kekule, aromatic-order and order-less rings agree. A
    pyrrole-type N carries an H or a third heavy neighbour and fails. A positively charged N is
    pyridinium-type, with an implicit H the ring hydrogen count can miss, so it fails too.
    """
    if a.elem.upper() != "N" or a.formal_charge > 0 or hydrogen_count(s, a) != 0:
        return False
    heavy = _covalent_heavy(s, a)
    if len(heavy) != _RING_DEGREE:
        return False
    wanted = {n.key for n in heavy}
    return any(
        a.key in members and wanted <= members for members in ({m.key for m in r.atoms} for r in perception_rings(s))
    )


def detect_chalcogen(s: Structure, grid: Grid) -> list[Interaction]:
    """Return one row per ring S and O or N acceptor pair across sides 1 and 2.

    The S must lie in an aromatic ring that also holds a pyridine-type N (thiazole, thiadiazole), the
    only S with a sigma-hole worth grading; a pyrrole-type N donates electron density into the ring instead.
    The C-S...A angle is the larger of the two made with the S's C neighbours.
    """
    bands = CRITERIA["chalcogen"]
    azole_s = {
        a.key
        for ring in perception_rings(s)
        if any(_is_pyridine_type_n(s, m) for m in ring.atoms)
        for a in ring.atoms
        if a.elem.upper() == "S"
    }
    rows: list[Interaction] = []
    for donor in sorted((a for a in s.atoms if a.side in (1, 2) and a.key in azole_s), key=lambda a: a.key):
        carbons = [n for n in s.heavy_neighbors(donor) if n.elem.upper() == "C"]
        for acc in sorted(grid.near(donor.coord, _CHALCOGEN_RADIUS), key=lambda a: a.key):
            if acc.side != 3 - donor.side or not is_hbond_acceptor(s, acc):
                continue
            s_a = dist(donor.coord, acc.coord)
            csa = max((angle(c.coord, donor.coord, acc.coord) for c in carbons), default=0.0)
            grade = worst([grade_value(bands["s_a"], s_a), grade_value(bands["csa"], csa)])
            if grade is None:
                continue
            note = compose_note(perception_notes(s, [acc]))
            rows.append(
                _ordered_row(
                    "chalcogen",
                    grade,
                    donor.side,
                    ((donor.label(),), donor.key),
                    ((acc.label(),), acc.key),
                    {"s_a": s_a, "csa": csa},
                    note,
                )
            )
    return rows


def _folded_angle(u: Vec, v: Vec) -> float:
    """Return the angle between the lines along ``u`` and ``v``, in 0 to 90 degrees."""
    a = vector_angle(u, v)
    return min(a, 180.0 - a)


def _amide_groups(s: Structure) -> list[tuple[Atom, Atom, Atom, Atom | None]]:
    """Return ``(C, O, N, other)`` for every C(=O)-N on sides 1 and 2, with the C's other neighbour if any.

    The group takes the side of its carbonyl C. The O and N are normally on that side too, but a
    backbone amide at the edge of a selection has its N in the next residue, which only completes the plane.
    """
    groups: list[tuple[Atom, Atom, Atom, Atom | None]] = []
    for c in sorted((a for a in s.atoms if a.side in (1, 2) and a.elem.upper() == "C"), key=lambda a: a.key):
        heavy = s.heavy_neighbors(c)
        for o in _carbonyl_oxygens(s, c):
            for n in (a for a in heavy if a.elem.upper() == "N"):
                other = next((a for a in heavy if a.key not in (o.key, n.key)), None)
                groups.append((c, o, n, other))
    return groups


def detect_amide_pi(s: Structure, grid: Grid) -> list[Interaction]:  # noqa: ARG001  # amides and rings are few, so no grid
    """Return one row per C(=O)-N amide and aromatic ring pair on opposite sides.

    The amide is located at the centroid of its O, C and N; its plane holds those atoms and the
    carbon's other neighbour. The drawn ends are the amide centroid and the ring centroid.
    """
    bands = CRITERIA["amide_pi"]
    rows: list[Interaction] = []
    for c, o, n, other in _amide_groups(s):
        points = [o.coord, c.coord, n.coord]
        center = centroid(points)
        normal = newell_normal([*points, other.coord] if other is not None else points)
        label = f"{_object_prefix(c)}{c.chain}/{c.resn} {c.resi}/amide"
        for ring in _cached_rings(s, 3 - c.side):
            v = sub(center, ring.center)
            if norm(v) >= _AMIDE_PI_RADIUS:
                continue
            perp = abs(dot(v, ring.normal))
            offset = _plane_distance(ring, center)
            plane = _folded_angle(normal, ring.normal)
            grade = worst(
                [
                    grade_value(bands["perp"], perp),
                    grade_value(bands["plane_angle"], plane),
                    grade_value(bands["offset"], offset),
                ]
            )
            if grade is None:
                continue
            rows.append(
                _ordered_row(
                    "amide_pi",
                    grade,
                    c.side,
                    ((o.label(), c.label(), n.label()), Centroid(label, center)),
                    ((ring.label(),), Centroid(ring.label(), ring.center)),
                    {"perp": perp, "plane_angle": plane, "offset": offset},
                    "",
                )
            )
    return rows


def detect_sulfur_pi(s: Structure, grid: Grid) -> list[Interaction]:  # noqa: ARG001  # S atoms and rings are few, so no grid
    """Return one row per thiol or thiolate S and aromatic ring pair on opposite sides.

    The S is any S with one heavy neighbour (Cys SG); a thioether S belongs to CH-pi. The angle is
    the S position measured from the ring normal, up to 90 degrees.
    """
    bands = CRITERIA["sulfur_pi"]
    rows: list[Interaction] = []
    sulfurs = (a for a in s.atoms if a.side in (1, 2) and a.elem.upper() == "S" and len(s.heavy_neighbors(a)) == 1)
    for donor in sorted(sulfurs, key=lambda a: a.key):
        for ring in _cached_rings(s, 3 - donor.side):
            v = sub(donor.coord, ring.center)
            s_cen = norm(v)
            if s_cen >= _SULFUR_PI_RADIUS:
                continue
            ring_angle = _folded_angle(ring.normal, v)
            # Poor runs "up to 90" and the folded angle can equal it, which a half-open band would exclude.
            grade = worst(
                [
                    grade_value(bands["s_cen"], s_cen),
                    grade_value(bands["angle"], min(ring_angle, math.nextafter(_NORMAL_MAX_ANGLE, 0.0))),
                ]
            )
            if grade is None:
                continue
            rows.append(
                _ordered_row(
                    "sulfur_pi",
                    grade,
                    donor.side,
                    ((donor.label(),), donor.key),
                    ((ring.label(),), Centroid(ring.label(), ring.center)),
                    {"s_cen": s_cen, "angle": ring_angle},
                    "",
                )
            )
    return rows


def detect_anion_pi(s: Structure, grid: Grid) -> list[Interaction]:  # noqa: ARG001  # groups and rings are few, so no grid
    """Return one row per anionic group and electron-poor ring pair on opposite sides.

    The group is located at its centroid. The drawn anion end is the group atom nearest that
    centroid; the ring end is the ring centroid. A group exists only where formal charges are set.
    """
    bands = CRITERIA["anion_pi"]
    rows: list[Interaction] = []
    for anion_side in (1, 2):
        rings = [r for r in _cached_rings(s, 3 - anion_side) if is_electron_poor(s, r)]
        for group in (g for g in charged_groups(s, anion_side) if g.charge < 0):
            nearest = min(group.atoms, key=lambda a: dist(a.coord, group.center))
            for ring in rings:
                v = sub(group.center, ring.center)
                d = norm(v)
                if d >= _ANION_PI_RADIUS:
                    continue
                ring_angle = _folded_angle(ring.normal, v)
                grade = worst([grade_value(bands["d"], d), grade_value(bands["angle"], ring_angle)])
                if grade is None:
                    continue
                rows.append(
                    _ordered_row(
                        "anion_pi",
                        grade,
                        anion_side,
                        (tuple(a.label() for a in group.atoms), nearest.key),
                        ((ring.label(),), Centroid(ring.label(), ring.center)),
                        {"d": d, "angle": ring_angle},
                        "",
                    )
                )
    return rows


_WATER_LEG_RADIUS = _outer_edge(CRITERIA["water_bridge"]["leg"])
_CLASH_RATIO_MAX = _outer_edge(CRITERIA["clash"]["ratio"])
_CLASH_BOND_DEPTH = 3
_POLAR_ELEMENTS = ("N", "O")


@dataclass
class _BridgeLeg:
    """One leg of a water bridge: the atom on side 1 or 2, graded against the water O."""

    atom: Atom
    grade: str
    distance: float
    theta: float | None
    end: AtomKey
    labels: tuple[str, ...]
    virtual: bool


def _bridge_leg(s: Structure, a: Atom, water: Atom, *, draw_heavy: bool) -> _BridgeLeg | None:
    """Grade the leg from ``a`` to the water O, or return ``None`` when it fails a criterion.

    A donor whose hydrogens the mode trusts, or whose virtual H the heavy atoms fix, must have
    D-H...Ow of at least 100 degrees from its best H. Any other atom is graded by distance alone.
    """
    d = dist(a.coord, water.coord)
    grade = grade_value(CRITERIA["water_bridge"]["leg"], d)
    if grade is None:
        return None
    kind = donor_kind(s, a) if is_donor(s, a) else "rotatable"
    labels: tuple[str, ...]
    if kind == "rotatable":
        return _BridgeLeg(a, grade, d, None, a.key, (a.label(),), False)
    if kind == "placed":
        hydrogens = trusted_hydrogens(s, a)
        best = max(hydrogens, key=lambda h: (angle(a.coord, h.coord, water.coord), h.key))
        theta = angle(a.coord, best.coord, water.coord)
        end, labels, virtual = (a.key if draw_heavy else best.key), (a.label(), best.label()), False
    else:
        theta = max(angle(a.coord, p, water.coord) for p in virtual_hydrogens(s, a))
        end, labels, virtual = a.key, (a.label(),), True
    theta_grade = grade_value(CRITERIA["water_bridge"]["theta"], theta)
    graded = worst([grade, theta_grade])
    if graded is None:
        return None
    return _BridgeLeg(a, graded, d, theta, end, labels, virtual)


def detect_water_bridge(s: Structure, grid: Grid, heavy: bool = False) -> list[Interaction]:
    """Return one row per side-1 atom, side-3 water O and side-2 atom.

    Each leg is an N or O donor or acceptor within the outer leg distance of the water. The
    row takes the grade of its worse leg. The measures are ``leg1`` and ``leg2`` and, for a leg
    from a donor with an H, ``theta1`` and ``theta2``. The water goes in ``side3``, and the legs
    are drawn from the H (or from the donor heavy atom with ``heavy`` or under ``hydrogens=heavy``)
    to the water O.
    """
    draw_heavy = heavy or s.hydrogen_mode == "heavy"
    rows: list[Interaction] = []
    waters = sorted((a for a in s.side(_EXTERNAL_SIDE) if a.elem.upper() == "O"), key=lambda a: a.key)
    for water in waters:
        legs: dict[int, list[_BridgeLeg]] = {1: [], 2: []}
        for a in sorted(grid.near(water.coord, _WATER_LEG_RADIUS), key=lambda a: a.key):
            if a.side not in legs or a.elem.upper() not in _POLAR_ELEMENTS:
                continue
            if not (is_donor(s, a) or is_hbond_acceptor(s, a)):
                continue
            leg = _bridge_leg(s, a, water, draw_heavy=draw_heavy)
            if leg is not None:
                legs[a.side].append(leg)
        for leg1 in legs[1]:
            for leg2 in legs[2]:
                grade = worst([leg1.grade, leg2.grade])
                if grade is None:
                    continue
                measures = {"leg1": leg1.distance, "leg2": leg2.distance}
                if leg1.theta is not None:
                    measures["theta1"] = leg1.theta
                if leg2.theta is not None:
                    measures["theta2"] = leg2.theta
                notes = ["virtual H"] if leg1.virtual or leg2.virtual else []
                notes.extend(perception_notes(s, [leg1.atom, leg2.atom]))
                rows.append(
                    Interaction(
                        "water_bridge",
                        grade,
                        leg1.labels,
                        leg2.labels,
                        measures,
                        compose_note(notes),
                        leg1.end,
                        leg2.end,
                        (water.key,),
                    )
                )
    return rows


def _heavy_parent(s: Structure, a: Atom) -> Atom:
    """Return the heavy atom a hydrogen is bonded to, or ``a`` itself when it is not a hydrogen."""
    if a.elem.upper() != "H":
        return a
    return next((n for n in s.bonded(a) if n.elem.upper() != "H"), a)


def _hbond_donors(s: Structure, row: Interaction, a1: Atom, a2: Atom) -> list[Atom]:
    """Return the donor heavy atoms of an H-bond row; the acceptor side is never a donor of the row.

    The row records its donor. A row merged from two directions (``either may donate``) excludes both
    ends, since either may have donated. A row built without a donor falls back to both ends, a
    conservative choice that excludes slightly more rather than showing a valid contact as a clash.
    """
    p1, p2 = _heavy_parent(s, a1), _heavy_parent(s, a2)
    if row.donor is None or "either may donate" in row.note:
        return [p1, p2]
    return [p for p in (p1, p2) if p.key == row.donor]


def _contact_pairs(s: Structure, grid: Grid) -> set[frozenset[AtomKey]]:
    """Return the atom pairs of the contact classes a clash must not repeat, whichever classes were asked for.

    These are the H-bond and salt-bridge rows and the atom-to-atom rows of the halogen, metal,
    chalcogen, aromatic H-bond, C-F...C=O and n->pi* classes, which sit inside the clash cutoff by
    design. Every row excludes its own two atoms. A row with a donor (H-bond, aromatic H-bond)
    also excludes the donor's heavy atom and hydrogens against the acceptor's heavy atom, so the
    H of an H-bond and the donor's other hydrogens are covered; the acceptor's hydrogens never are,
    because they are not part of the contact. A salt-bridge row names only its closest heteroatom
    pair, which is excluded alone: a hydrogen of a charged group that truly bonds the other group is
    already an H-bond row. A row with a centroid end is not an atom pair. An external metal is on
    side 3, so its pair never meets a side-1 to side-2 clash pair and excludes nothing.
    """
    pairs: set[frozenset[AtomKey]] = set()
    detectors = (
        detect_hbond,
        detect_salt_bridge,
        detect_halogen,
        detect_metal,
        detect_chalcogen,
        detect_aromatic_hbond,
        detect_cf_carbonyl,
        detect_n_pi_star,
    )
    for row in (r for detect in detectors for r in detect(s, grid)):
        if isinstance(row.end1, Centroid) or isinstance(row.end2, Centroid):
            continue
        a1, a2 = s.get(row.end1), s.get(row.end2)
        pairs.add(frozenset((a1.key, a2.key)))
        if row.kind == "hbond":
            donors = _hbond_donors(s, row, a1, a2)
        elif row.kind == "aromatic_hbond":
            donors = [_heavy_parent(s, a) for a in (a1, a2) if a.elem.upper() in ("C", "H")]
        else:
            continue
        for donor in donors:
            acceptor = _heavy_parent(s, a2 if _heavy_parent(s, a1).key == donor.key else a1)
            for x in (donor, *s.hydrogens(donor)):
                pairs.add(frozenset((x.key, acceptor.key)))
    return pairs


def _within_bonds(s: Structure, a: Atom, depth: int) -> set[AtomKey]:
    """Return the keys of the atoms at most ``depth`` bonds from ``a``, over every atom read."""
    reached = {a.key}
    frontier = [a]
    for _ in range(depth):
        frontier = [n for x in frontier for n in s.bonded(x) if n.key not in reached]
        reached.update(n.key for n in frontier)
    return reached


def _is_untrusted_h(s: Structure, a: Atom) -> bool:
    """Return whether ``a`` is a placed H on a donor whose hydrogens the mode does not trust."""
    if not is_polar_h(s, a):
        return False
    parent = _heavy_parent(s, a)
    return a.key not in {h.key for h in trusted_hydrogens(s, parent)}


def detect_clash(s: Structure, grid: Grid) -> list[Interaction]:
    """Return one row per atom pair across sides 1 and 2 that is closer than the vdW ratios allow.

    The ratio is the distance over the sum of the two PyMOL vdW radii, graded ``ugly`` or ``bad``.
    Pairs within three bonds (over every atom read), pairs of an H-bond, salt-bridge, halogen, metal,
    chalcogen, aromatic H-bond, C-F...C=O or n->pi* row (see ``_contact_pairs``), and
    placed hydrogens that the mode does not trust (those on rotatable donors under ``auto``) are
    left out. The measures are ``d`` and ``ratio``.
    """
    side2 = [a for a in s.side(2) if not (a.elem.upper() == "H" and _is_untrusted_h(s, a))]
    if not side2:
        return []
    allowed = {a.key for a in side2}
    widest = max(a.vdw for a in side2)
    contacts: set[frozenset[AtomKey]] | None = None
    rows: list[Interaction] = []
    for a in sorted(s.side(1), key=lambda x: x.key):
        if a.elem.upper() == "H" and _is_untrusted_h(s, a):
            continue
        near = [b for b in grid.near(a.coord, _CLASH_RATIO_MAX * (a.vdw + widest)) if b.key in allowed]
        if not near:
            continue
        nearby = _within_bonds(s, a, _CLASH_BOND_DEPTH)
        for b in sorted(near, key=lambda x: x.key):
            d = dist(a.coord, b.coord)
            ratio = d / (a.vdw + b.vdw)
            grade = grade_value(CRITERIA["clash"]["ratio"], ratio)
            if grade is None or b.key in nearby:
                continue
            # Conformers with different alternate locations do not coexist, so they cannot clash.
            if a.alt and b.alt and a.alt != b.alt:
                continue
            if contacts is None:
                contacts = _contact_pairs(s, grid)
            if frozenset((a.key, b.key)) in contacts:
                continue
            rows.append(
                Interaction("clash", grade, (a.label(),), (b.label(),), {"d": d, "ratio": ratio}, "", a.key, b.key)
            )
    return rows


# Each detector is called as ``fn(structure, grid)``; ``detect_hbond`` also takes the
# keyword ``heavy``, which the adapter passes only to the detectors that accept it.
DETECTORS: dict[str, Callable[..., list[Interaction]]] = {
    "hbond": detect_hbond,
    "salt_bridge": detect_salt_bridge,
    "halogen": detect_halogen,
    "pi_pi": detect_pi_pi,
    "cation_pi": detect_cation_pi,
    "metal": detect_metal,
    "aromatic_hbond": detect_aromatic_hbond,
    "ch_pi": detect_ch_pi,
    "cf_carbonyl": detect_cf_carbonyl,
    "chalcogen": detect_chalcogen,
    "amide_pi": detect_amide_pi,
    "sulfur_pi": detect_sulfur_pi,
    "anion_pi": detect_anion_pi,
    "n_pi_star": detect_n_pi_star,
    "water_bridge": detect_water_bridge,
    "clash": detect_clash,
}


# --- PyMOL adapter ---------------------------------------------------------------------------

CLASS_ORDER: tuple[str, ...] = (
    "hbond",
    "salt_bridge",
    "halogen",
    "pi_pi",
    "cation_pi",
    "metal",
    "aromatic_hbond",
    "ch_pi",
    "cf_carbonyl",
    "chalcogen",
    "amide_pi",
    "sulfur_pi",
    "anion_pi",
    "n_pi_star",
    "water_bridge",
    "clash",
)
DEFAULT_CLASSES: tuple[str, ...] = CLASS_ORDER[:6]
# Detectors that draw from the donor heavy atom when ``heavy`` is set.
_HEAVY_CLASSES = frozenset({"hbond", "water_bridge"})

# RGB on a 0-255 scale, from the spec's class table. A clash has one colour per grade.
COLORS: dict[str, Vec] = {
    "hbond": (255, 255, 0),
    "salt_bridge": (249, 86, 239),
    "halogen": (170, 0, 255),
    "pi_pi": (6, 197, 255),
    "cation_pi": (70, 140, 0),
    "metal": (128, 128, 128),
    "aromatic_hbond": (152, 254, 255),
    "ch_pi": (0, 160, 160),
    "cf_carbonyl": (160, 220, 0),
    "chalcogen": (160, 160, 0),
    "amide_pi": (90, 110, 200),
    "sulfur_pi": (200, 160, 0),
    "anion_pi": (150, 75, 0),
    "n_pi_star": (255, 170, 200),
    "water_bridge": (0, 0, 255),
    "clash_bad": (255, 136, 0),
    "clash_ugly": (255, 0, 0),
}

_WATER_RADIUS = 4.1
_METAL_RADIUS = 3.5
_BACKBONE_NAMES = frozenset({"N", "C", "O", "CA"})
_OVERRIDE_GRADES = ("good", "medium", "bad", "ugly")
_ANGLE_KEYS = frozenset(
    {
        "dha",
        "hax",
        "xda",
        "dax",
        "oop",
        "theta1",
        "theta2",
        "plane_angle",
        "angle",
        "cha",
        "ch_cen",
        "f_c_o",
        "o_c_o",
        "csa",
    }
)
_MEASURE_LABELS = {
    "h_a": "H..A",
    "d_a": "D..A",
    "dha": "D-H..A",
    "hax": "H..A-X",
    "xda": "X-D..A",
    "dax": "D..A-X",
    "plane_angle": "plane",
    "cha": "C-H..A",
    "c_a": "C..A",
    "c_cen": "C..cen",
    "ch_cen": "C-H..cen",
    "proj": "H proj",
    "c_proj": "C proj",
    "f_c": "F..C",
    "f_c_o": "F..C=O",
    "o_c": "O..C",
    "o_c_o": "O..C=O",
    "s_a": "S..A",
    "csa": "C-S..A",
    "s_cen": "S..cen",
}


def valid_classes() -> list[str]:
    """Return the class names that have a registered detector, in table order."""
    return [name for name in CLASS_ORDER if name in DETECTORS]


def parse_classes(text: str) -> list[str]:
    """Expand a ``+``-separated class list (``default`` and ``all`` allowed) into class names.

    :param text: The ``classes`` argument, for example ``default+water_bridge``.
    :returns: The distinct names in table order.
    :raises CmdException: When a name is not a class with a registered detector.
    """
    valid = valid_classes()
    chosen: set[str] = set()
    for part in text.split("+"):
        word = part.strip()
        if word == "default":
            chosen.update(DEFAULT_CLASSES)
        elif word == "all":
            chosen.update(valid)
        elif word in valid:
            chosen.add(word)
        else:
            raise CmdException(f"unknown class {word!r}; valid classes: {', '.join(valid)}")
    return [name for name in CLASS_ORDER if name in chosen]


def parse_flag(value: object, name: str) -> bool:
    """Convert a 0/1 argument, which arrives as a string when typed in PyMOL, to a bool.

    :raises CmdException: When the value is not 0 or 1.
    """
    if str(value).strip() in ("0", "1"):
        return str(value).strip() == "1"
    raise CmdException(f"{name} must be 0 or 1")


def parse_hydrogens(value: object) -> str:
    """Normalise the ``hydrogens`` argument to one of :data:`HYDROGEN_MODES`.

    :raises CmdException: When the value is not one of the three modes.
    """
    mode = str(value).strip().lower()
    if mode in HYDROGEN_MODES:
        return mode
    raise CmdException(f"hydrogens must be one of {', '.join(HYDROGEN_MODES)}")


def validate(cmd: Any, sel1: str, sel2: str) -> None:  # noqa: ANN401  # PyMOL's cmd module has no stubs
    """Check that both selections have atoms and do not overlap.

    :raises CmdException: With a one-line message for the first failed check.
    """
    p1, p2 = f"({sel1})", f"({sel2})"
    if cmd.count_atoms(p1) == 0:
        raise CmdException("sel1 matched no atoms")
    if cmd.count_atoms(p2) == 0:
        raise CmdException("sel2 matched no atoms")
    if cmd.count_atoms(f"({p1} and {p2})") > 0:
        raise CmdException("sel1 and sel2 overlap")


_NAME_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# Names PyMOL itself gives meaning to, compared lowercased. ``cmd.get_legal_name`` renames most of
# them, but not ``sele``, the selection PyMOL replaces on every click; a fixed list keeps the refusal
# from depending on that function's keyword table.
_RESERVED_WORDS = frozenset({"all", "none", "sele", "enabled", "visible", "center", "origin"})


def _reserved_names(name: str) -> list[str]:
    """Every object name a run with ``name`` can create besides the group itself."""
    names = [f"{name}_{cls}{suffix}" for cls in CLASS_ORDER if cls != "clash" for suffix in ("", "_poor")]
    return [*names, f"{name}_clash_bad", f"{name}_clash_ugly", f"{name}_centroids"]


def _group_of(cmd: Any, names: Sequence[str]) -> dict[str, str]:  # noqa: ANN401
    """Map each existing object in ``names`` to its group name (``""`` when ungrouped).

    ``get_session(..., partial=1)`` is used because it reports the group of any object type,
    distance and pseudoatom objects included, and PyMOL has no lighter membership query.
    The group is the last field of each entry. Selections have no string there and map to ``""``.
    """
    present = set(cmd.get_names("all"))
    found = [n for n in names if n in present]
    if not found:
        return {}
    entries = cmd.get_session(" ".join(found), partial=1)["names"]
    return {e[0]: e[-1] if isinstance(e[-1], str) else "" for e in entries if e}


def group_members(cmd: Any, group: str) -> list[str]:  # noqa: ANN401
    """List the direct members of ``group``, nested groups included, without their contents.

    ``get_session(group, partial=1)`` returns the group and everything below it, so only the
    group's subtree is serialised, never the other objects of the session. The group is the last
    field of each entry; keeping the entries whose group is ``group`` drops the group itself and
    the members of nested groups. ``cmd.get_names`` and ``cmd.get_object_list`` with the group as
    selection were rejected: they expand nested groups and leave out distance objects.
    """
    if group not in cmd.get_names("all"):
        return []
    entries = cmd.get_session(group, partial=1)["names"]
    return [e[0] for e in entries if e and e[-1] == group]


# PyMOL reads an atom's value with ``s.<setting>`` as the atom's own value when it has one and
# the object's or the global value otherwise, and no query says which. Two distinct values set on
# a scratch copy's object level move only the inherited reading, so equal readings are the atom's own.
_PROBE_VALUES = (0, 1)


def atom_setting(cmd: Any, setting: str, obj: str, index: int) -> int | None:  # noqa: ANN401
    """Return the atom's own value of ``setting``, or ``None`` when the atom inherits it.

    The atom is copied into a scratch object, which keeps the atom's own settings but has no
    object-level value, and the scratch object is given each of two different values. Reading on
    the copy leaves the user's object-level and global settings untouched.

    :param cmd: The PyMOL command module.
    :param setting: A boolean or integer setting name.
    :param obj: The object holding the atom.
    :param index: The atom's index, as ``cmd.index`` reports it.
    :returns: The atom's own value, or ``None`` when it has none of its own.
    :raises CmdException: When the object has no atom with that index.
    """
    probe = cmd.get_unused_name("_atom_setting")
    cmd.create(probe, f"({obj}) and index {index}", zoom=0, quiet=1)
    try:
        readings = []
        for value in _PROBE_VALUES:
            cmd.set(setting, value, probe, quiet=1)
            seen: list[int] = []
            cmd.iterate(probe, f"seen.append(int(s.{setting}))", space={"seen": seen})
            if not seen:
                raise CmdException(f"no atom with index {index} in {obj}")
            readings.append(seen[0])
    finally:
        cmd.delete(probe)
    return readings[0] if readings[0] == readings[1] else None


# ``cmd.pseudoatom`` gives every atom resn PSD and elem PS, and ``draw`` names them c1, c2, ...
_CENTROID_ATOMS = "resn PSD and elem PS and name c*"


def _is_own_output(cmd: Any, name: str, obj: str) -> bool:  # noqa: ANN401
    """Whether the reserved object ``obj`` has the type ``draw`` would have created it with.

    A molecule's type alone cannot prove it is the centroids object, so its atoms must also all
    be pseudoatoms as ``draw`` makes them.
    """
    if obj != f"{name}_centroids":
        return bool(cmd.get_type(obj) == "object:measurement")
    if cmd.get_type(obj) != "object:molecule":
        return False
    return bool(cmd.count_atoms(f"({obj}) and not ({_CENTROID_ATOMS})") == 0)


# The attribute of ``cmd._pymol.session`` mapping each output name to the objects its last run drew.
# PyMOL pickles the session storage into a .pse, so it holds plain data only.
_LIST_ATTR = "hp_interactions"


def _drawn_lists(cmd: Any) -> dict[str, list[str]]:  # noqa: ANN401
    """Return the drawn-object list of each output name, as the session storage holds it.

    A missing or malformed value reads as no list and malformed entries are dropped, since a
    session loaded from a file can hold anything there. Reading never raises.
    """
    try:
        value = getattr(cmd._pymol.session, _LIST_ATTR, None)  # noqa: SLF001  # PyMOL's session storage
        if not isinstance(value, dict):
            return {}
        return {
            key: list(objects)
            for key, objects in value.items()
            if isinstance(key, str) and isinstance(objects, list) and all(isinstance(o, str) for o in objects)
        }
    except Exception:  # noqa: BLE001  # a broken record reads as none rather than failing the command
        return {}


def _set_drawn_list(cmd: Any, name: str, objects: Sequence[str] | None) -> None:  # noqa: ANN401
    """Record ``objects`` as what the run ``name`` drew, or remove its entry when ``objects`` is ``None``.

    The new value is built first and assigned in one statement, so a failure leaves the previous
    value in place. Removing an entry that does not exist writes nothing.
    """
    lists = _drawn_lists(cmd)
    if objects is not None:
        lists[name] = list(objects)
    elif name in lists:
        del lists[name]
    else:
        return
    setattr(cmd._pymol.session, _LIST_ATTR, lists)  # noqa: SLF001


def _prune_drawn_lists(cmd: Any) -> None:  # noqa: ANN401
    """Drop the entries whose group no longer exists, writing only when one is dropped.

    An entry is kept only while its name is a group: a name reused for a molecule, or later for a
    user's own group, must not inherit the stale list.
    """
    lists = _drawn_lists(cmd)
    present = set(cmd.get_names("all"))
    kept = {
        name: objects for name, objects in lists.items() if name in present and cmd.get_type(name) == "object:group"
    }
    if kept != lists:
        setattr(cmd._pymol.session, _LIST_ATTR, kept)  # noqa: SLF001


def owned_members(cmd: Any, name: str) -> list[str]:  # noqa: ANN401
    """List the members of the group ``name`` that this command drew, which a re-run or clear deletes.

    With a list entry for ``name``, a member is owned when it is on the list and has the type
    ``draw`` gives it. Without one (a group drawn by an earlier build, or whose list a merge load
    replaced), a member is owned when it has a reserved name and that type.
    """
    lists = _drawn_lists(cmd)
    allowed = set(lists[name]) if name in lists else set(_reserved_names(name))
    return [obj for obj in group_members(cmd, name) if obj in allowed and _is_own_output(cmd, name, obj)]


def _check_names_kept(cmd: Any, name: str) -> None:  # noqa: ANN401
    """Refuse ``name`` when PyMOL would give the group or an object built from it another name.

    PyMOL appends ``_`` to a selection keyword (``b`` becomes ``b_``) and cuts a name at 255
    characters. A renamed object escapes every later lookup by its intended name, so a rerun
    and ``interactions_clear`` would leave it behind. ``cmd.get_legal_name`` is the rule PyMOL
    applies when it names an object, so asking it covers every keyword without a list here.

    :raises CmdException: Naming the first object PyMOL would rename and the name it would get.
    """
    legal = cmd.get_legal_name(name)
    if legal != name:
        raise CmdException(f"name {name!r} would be renamed {legal!r} by PyMOL; choose another name")
    for obj in _reserved_names(name):
        legal = cmd.get_legal_name(obj)
        if legal != obj:
            raise CmdException(
                f"object {obj!r} for name {name!r} would be renamed {legal!r} by PyMOL; choose another name"
            )


def _foreign_member_message(obj: str, name: str) -> str:
    return f"object {obj!r} in group {name!r} was not created by this command; choose another name"


def _check_identifier(name: str) -> None:
    """Refuse a ``name`` that is not letters, digits and underscores, not starting with a digit.

    :raises CmdException: When ``name`` is not a string or does not match that pattern.
    """
    if not isinstance(name, str) or _NAME_PATTERN.fullmatch(name) is None:
        raise CmdException("name must be letters, digits and underscores, not starting with a digit")


def _check_is_group_or_free(cmd: Any, name: str) -> None:  # noqa: ANN401
    """Refuse a ``name`` that names an existing object that is not a group.

    :raises CmdException: When such an object exists.
    """
    if name in cmd.get_names("all") and cmd.get_type(name) != "object:group":
        raise CmdException(f"name {name!r} is an existing object that is not a group")


def _check_name(cmd: Any, name: str) -> None:  # noqa: ANN401
    """Refuse a ``name`` that is not a plain identifier or that names an object that is not a group.

    ``interactions_clear`` uses this and never checks reserved words, unlike :func:`validate_name`.

    :raises CmdException: As :func:`validate_name` does for these two cases.
    """
    _check_identifier(name)
    _check_is_group_or_free(cmd, name)


def validate_name(cmd: Any, name: str) -> list[str]:  # noqa: ANN401  # PyMOL's cmd module has no stubs
    """Check that ``name`` is safe and that a run would only replace objects it owns.

    The name is the root of everything a rerun deletes, so wildcards and selection operators
    must never reach ``cmd.delete``. An object is owned only when it is a member of the existing
    ``name`` group, has the type ``draw`` gives it and, when the session lists what the last run
    drew, is on that list (:func:`owned_members`); any other object is never deleted.

    :returns: The existing member objects of the ``name`` group that a rerun replaces.
    :raises CmdException: Checked in this order: when ``name`` is not letters, digits and
        underscores starting with a non-digit; when it is a reserved word in any case (``all``,
        ``none``, ``sele``, ``enabled``, ``visible``, ``center``, ``origin``), even if an object
        of that name exists; when ``name`` names an existing object that is not a group; when
        PyMOL would rename the group or an object the run would create; or when an object the run
        would create already exists outside the ``name`` group or inside it with another type.
    """
    _check_identifier(name)
    # Checked before the existing-object rule so ``sele`` reports the reserved word even when a
    # selection of that name exists.
    if name.lower() in _RESERVED_WORDS:
        raise CmdException(f"name {name!r} is reserved by PyMOL; choose another name")
    _check_is_group_or_free(cmd, name)
    _check_names_kept(cmd, name)
    # ``_check_is_group_or_free`` has refused any existing object that is not a group.
    is_group = name in cmd.get_names("all")
    groups = _group_of(cmd, _reserved_names(name))
    for obj, group in groups.items():
        if not is_group or group != name:
            raise CmdException(f"object {obj!r} already exists and is not part of group {name!r}; choose another name")
        if not _is_own_output(cmd, name, obj):
            raise CmdException(_foreign_member_message(obj, name))
    return owned_members(cmd, name)


def _index_set(cmd: Any, sel: str) -> set[AtomKey]:  # noqa: ANN401
    return {(obj, int(idx)) for obj, idx in cmd.index(sel)}


def read_structure(  # noqa: PLR0917  # the adapter passes its arguments in this order
    cmd: Any,  # noqa: ANN401
    sel1: str,
    sel2: str,
    classes: Sequence[str],
    state: int,
    hydrogens: str = "auto",
) -> Structure:
    """Read the selections' whole residues around their one-bond extension, and any external waters and metals.

    The read is wider than the one-bond extension so that perception sees the bond graph it
    needs: a selected backbone N's carbonyl O and the rest of an aromatic ring. Sides follow
    the spec: 1 and 2 for the selections (a hydrogen bonded to a selection atom joins it), 3 for
    external waters and metals, 0 for every other atom read. Bonds to a metal are dropped because
    PyMOL creates them from LINK and CONECT records and they would distort the neighbour counts
    that perception uses; the metal detector works from distances. Under ``heavy`` every
    hydrogen is dropped.
    """
    p1, p2 = f"({sel1})", f"({sel2})"
    external = ""
    externals = []
    if "water_bridge" in classes:
        water = f"(solvent and elem O) within {_WATER_RADIUS} of"
        externals.append(f"(({water} {p1}) and ({water} {p2}))")
    if "metal" in classes:
        metal = f"(metals) within {_METAL_RADIUS} of"
        externals.append(f"(({metal} {p1}) and ({metal} {p2}))")
    if externals:
        external = " or ".join(externals)
    extended = f"{p1} extend 1 or {p2} extend 1"
    full = f"(byres ({extended}) or ({external}))" if external else f"(byres ({extended}))"
    set1, set2 = _index_set(cmd, p1), _index_set(cmd, p2)
    protein = _index_set(cmd, f"{full} and polymer.protein")
    waters = _index_set(cmd, f"{full} and solvent")
    external_set = _index_set(cmd, f"({external})") if external else set()

    atoms: list[Atom] = []
    for obj in cmd.get_object_list(full):
        # Restricting inside the byres keeps the string a plain byres selection for one object.
        wanted = f"byres (({extended}) and {obj})" + (f" or (({external}) and {obj})" if external else "")
        model = cmd.get_model(wanted, state)
        block = [
            Atom(
                key=(obj, int(a.index)),
                elem=a.symbol.upper(),
                name=a.name,
                resn=a.resn,
                resi=str(a.resi),
                chain=a.chain,
                segi=getattr(a, "segi", ""),
                alt=getattr(a, "alt", "") or "",
                coord=(float(a.coord[0]), float(a.coord[1]), float(a.coord[2])),
                formal_charge=int(a.formal_charge),
                vdw=float(a.vdw),
                is_water=(obj, int(a.index)) in waters,
                is_protein=(obj, int(a.index)) in protein,
            )
            for a in model.atom
        ]
        for b in model.bond:
            i, j = b.index
            if block[i].elem in METALS or block[j].elem in METALS:
                continue
            block[i].neighbors.append((block[j].key, int(b.order)))
            block[j].neighbors.append((block[i].key, int(b.order)))
        atoms.extend(block)

    if hydrogens == "heavy":
        hydrogen_keys = {a.key for a in atoms if a.elem == "H"}
        atoms = [a for a in atoms if a.key not in hydrogen_keys]
        for a in atoms:
            a.neighbors = [(k, o) for k, o in a.neighbors if k not in hydrogen_keys]
    for a in atoms:
        a.side = _assign_side(a, set1, set2, external_set)
    # Symmetry mates are separate objects with the same chain, residue and atom names, so the
    # labels must say which object an atom is in whenever the selections cover more than one
    # object. Comparing the two sides' object sets is not enough: sides that each span the same
    # two objects can still report cross-object interactions with identical labels.
    side_objects = {a.key[0] for a in atoms if a.side in (1, 2)}
    if len(side_objects) > 1:
        for a in atoms:
            a.label_prefix = a.key[0]
    return Structure(atoms, hydrogens)


def _assign_side(a: Atom, set1: set[AtomKey], set2: set[AtomKey], external: set[AtomKey]) -> int:
    if a.key in set1:
        return 1
    if a.key in set2:
        return 2
    if a.elem == "H":
        for key, _order in a.neighbors:
            if key in set1:
                return 1
            if key in set2:
                return 2
    return 3 if a.key in external else 0


def _color_key(row: Interaction) -> str:
    return f"clash_{row.grade}" if row.kind == "clash" else row.kind


def _object_name(name: str, row: Interaction) -> str | None:
    if row.grade == "ungraded":
        return None
    if row.kind == "clash":
        return f"{name}_clash_{row.grade}"
    return f"{name}_{row.kind}_poor" if row.grade == "poor" else f"{name}_{row.kind}"


def _release_foreign_members(cmd: Any, name: str, owned: Sequence[str]) -> None:  # noqa: ANN401
    """Move every member of the group ``name`` that this command did not create to the top level.

    PyMOL deletes a group's members along with the group, so anything a user put into the
    group must leave it before the group is deleted. A nested group keeps its own members.
    """
    for member in group_members(cmd, name):
        if member in owned:
            continue
        # ``ungroup`` on a group name acts on that group's members, so a nested group is
        # raised instead, which keeps its members inside it.
        if cmd.get_type(member) == "object:group":
            cmd.group(member, action="raise")
        else:
            cmd.ungroup(member)


def _fresh_prefix(cmd: Any) -> str:  # noqa: ANN401
    """Return a prefix ``_hp_<8 hex digits>_`` that no existing object name starts with.

    Every object a run stages or sets aside carries the prefix, so a run never draws into,
    renames onto or deletes an object it did not create.
    """
    names = cmd.get_names("all")
    while True:
        prefix = f"_hp_{secrets.token_hex(4)}_"
        if not any(n.startswith(prefix) for n in names):
            return prefix


def _roll_back(
    cmd: Any,  # noqa: ANN401
    prefix: str,
    error: Exception,
    steps: Sequence[Callable[[], None]],
    *,
    colours: Callable[[], None],
) -> None:
    """Run the undo ``steps`` of a run that failed with ``error``, in order, then restore the colours.

    The colours are restored whether or not a step raised, so a step that cannot be undone does
    not also leave the shared ``hp_*`` colours redefined.

    :param colours: Restores the ``hp_*`` colours the run redefined.
    :raises CmdException: When a step or the colour restore raises. Undoing the steps stops at
        the first failure, since a later step could delete what an earlier one failed to move
        aside, and the message lists every object still named with ``prefix`` so that the user
        can recover them.
    """
    undo_error: Exception | None = None
    colour_error: Exception | None = None
    try:
        for step in steps:
            step()
    except Exception as step_error:  # noqa: BLE001 - reported in the message below
        undo_error = step_error
    finally:
        try:
            colours()
        except Exception as restore_error:  # noqa: BLE001 - reported in the message below
            colour_error = restore_error
    if undo_error is None and colour_error is None:
        return
    left = ", ".join(n for n in cmd.get_names("all") if n.startswith(prefix))
    msg = str(error)
    if undo_error is not None:
        msg += f"; undoing the run failed ({undo_error}), leaving: {left}"
    if colour_error is not None:
        msg += f"; restoring colours failed ({colour_error})"
        if undo_error is None:
            msg += f", leaving: {left or 'nothing'}"
    raise CmdException(msg) from (undo_error or colour_error)


def _delete_staged(cmd: Any, staged: Sequence[str]) -> None:  # noqa: ANN401
    present = set(cmd.get_names("all"))
    for obj in staged:
        if obj in present:
            cmd.delete(obj)


def _restore_colours(cmd: Any, saved: Mapping[str, Sequence[float]]) -> None:  # noqa: ANN401
    for colour, rgb in saved.items():
        cmd.set_color(colour, list(rgb))


def _stage(
    cmd: Any,  # noqa: ANN401
    name: str,
    rows: Sequence[Interaction],
    prefix: str,
    staged: list[str],
    *,
    saved_colours: dict[str, Sequence[float]],
) -> tuple[dict[int, str | None], dict[str, str]]:
    """Draw ``rows`` as objects named ``<prefix>new_<suffix>``, coloured and with Poor ones disabled.

    :param staged: Receives each staged name before the call that creates it, so a call that
        fails part way still has its object deleted.
    :param saved_colours: Receives the RGB each ``hp_*`` colour had before this run first
        redefined it, for colours that already existed. The previous output refers to these
        colours by name, so a failed run restores them.
    :returns: The final object name of each row by position, or ``None`` for a row that is not
        drawn; and the staged name of each final group member, in group order.
    """

    def staged_name(final: str) -> str:
        return f"{prefix}new_{final.removeprefix(name + '_')}"

    def create(final: str) -> str:
        temp = staged_name(final)
        if temp not in staged:
            staged.append(temp)
        return temp

    centroid_object = f"{name}_centroids"
    centroid_names: dict[tuple[str, Vec], str] = {}

    def locate(end: Endpoint) -> str:
        if isinstance(end, Centroid):
            ident = (end.label, end.coord)
            if ident not in centroid_names:
                centroid_names[ident] = f"c{len(centroid_names) + 1}"
                cmd.pseudoatom(create(centroid_object), name=centroid_names[ident], pos=list(end.coord))
            return f"({staged_name(centroid_object)} and name {centroid_names[ident]})"
        return f"({end[0]} and index {end[1]})"

    drawn: dict[int, str | None] = {}
    colour_of: dict[str, str] = {}
    for i, row in enumerate(rows):
        obj = _object_name(name, row)
        drawn[i] = obj
        if obj is None:
            continue
        if row.kind == "water_bridge":
            # A bridge is two dashes, each from a leg end to the water O.
            water = locate(row.side3[0])
            cmd.distance(create(obj), locate(row.end1), water)
            cmd.distance(create(obj), locate(row.end2), water)
        else:
            cmd.distance(create(obj), locate(row.end1), locate(row.end2))
        cmd.hide("labels", staged_name(obj))
        colour_of.setdefault(obj, _color_key(row))
    for obj, key in colour_of.items():
        colour = f"hp_{key}"
        if colour not in saved_colours and cmd.get_color_index(colour) != -1:
            saved_colours[colour] = cmd.get_color_tuple(colour)
        cmd.set_color(colour, list(COLORS[key]))
        cmd.set("dash_color", colour, staged_name(obj))
    members = list(colour_of)
    if centroid_names:
        members.append(centroid_object)
        # Disabling alone is undone when the user enables the whole group.
        cmd.hide("everything", staged_name(centroid_object))
        cmd.disable(staged_name(centroid_object))
    for obj in colour_of:
        if obj.endswith("_poor"):
            cmd.disable(staged_name(obj))
    return drawn, {member: staged_name(member) for member in members}


def _refuse_name_collisions(cmd: Any, name: str, finals: Iterable[str], owned: Sequence[str]) -> None:  # noqa: ANN401
    """Refuse a run that would draw an object under the name of a group member it does not own.

    Moving that member out of the group would leave two objects competing for one name.
    :func:`validate_name` has refused every existing object with a reserved name outside the
    group, so an existing one here is a member.

    :raises CmdException: Naming the first such member.
    """
    present = set(cmd.get_names("all"))
    for obj in finals:
        if obj in present and obj not in owned:
            raise CmdException(_foreign_member_message(obj, name))


def draw(
    cmd: Any,  # noqa: ANN401
    name: str,
    rows: Sequence[Interaction],
    s: Structure,  # noqa: ARG001
    publish: Callable[[], None] | None = None,
) -> dict[int, str | None]:
    """Replace the group ``name`` with one distance object per class and visible grade group.

    The new objects are staged under a fresh prefix, then published by renaming: the previous
    output is renamed aside, the staged objects take their final names and are grouped, the
    session list records them as this run's objects, and only then is the previous output
    deleted. A failure before the list is written is undone, so the previous output stays under
    its own names, the list keeps its previous value and the ``hp_*`` colours the previous output
    uses keep their previous RGB.

    :param publish: Called once the new output is published and the previous output deleted. A
        failure there leaves the new output in place.
    :returns: The object name of each row by position, or ``None`` for a row that is not drawn.
    :raises CmdException: As :func:`validate_name` does; when a group member this command does
        not own has the name of an object the run would draw; or when a PyMOL call fails. When
        undoing that failure fails too, the message lists the objects left under the run's prefix.
    """
    owned = validate_name(cmd, name)
    prefix = _fresh_prefix(cmd)
    staged: list[str] = []
    saved_colours: dict[str, Sequence[float]] = {}
    restore_colours = partial(_restore_colours, cmd, saved_colours)
    try:
        drawn, staged_of = _stage(cmd, name, rows, prefix, staged, saved_colours=saved_colours)
        _refuse_name_collisions(cmd, name, staged_of, owned)
    except Exception as error:
        _roll_back(cmd, prefix, error, [partial(_delete_staged, cmd, staged)], colours=restore_colours)
        raise
    backups = {obj: f"{prefix}old_{obj.removeprefix(name + '_')}" for obj in owned}
    old_group = f"{prefix}old_group"
    had_group = name in cmd.get_names("all")
    undo: list[Callable[[], None]] = []
    grouping = False

    def drop_new_group() -> None:
        # The old group is renamed aside before grouping starts, so a group called ``name`` is
        # this run's. Its members leave it first because deleting a group deletes its members.
        if grouping and name in cmd.get_names("all") and cmd.get_type(name) == "object:group":
            for member in staged_of:
                cmd.ungroup(member)
            cmd.delete(name)

    try:
        if had_group:
            _release_foreign_members(cmd, name, owned)
        for obj, backup in backups.items():
            cmd.set_name(obj, backup)
            undo.append(partial(cmd.set_name, backup, obj))
        if had_group:
            cmd.set_name(name, old_group)
            undo.append(partial(cmd.set_name, old_group, name))
        for final, temp in staged_of.items():
            cmd.set_name(temp, final)
            undo.append(partial(cmd.set_name, final, temp))
        if staged_of:
            grouping = True
            cmd.group(name, " ".join(staged_of))
    except Exception as error:
        _roll_back(
            cmd,
            prefix,
            error,
            [drop_new_group, *reversed(undo), partial(_delete_staged, cmd, staged)],
            colours=restore_colours,
        )
        raise
    # The new output is published from here on, so a failure leaves it in place and propagates.
    _set_drawn_list(cmd, name, sorted(staged_of) or None)
    for backup in backups.values():
        cmd.delete(backup)
    if had_group:
        cmd.delete(old_group)
    if publish is not None:
        publish()
    return drawn


def _backbone_anchor(s: Structure, a: Atom) -> Atom | None:
    """Return the backbone atom whose path covers ``a``, or ``None`` when ``a`` is off the backbone.

    A hydrogen on a backbone N is covered by that N.
    """
    if a.elem == "H":
        return next((n for n in s.heavy_neighbors(a) if n.is_protein and n.name == "N"), None)
    return a if a.is_protein and a.name in _BACKBONE_NAMES else None


def _override_atoms(s: Structure, anchor: Atom) -> list[Atom]:
    """Return ``anchor`` and its path to CA: N, CA and the H on N; O, C and CA; C and CA; CA."""

    def named(atoms: Iterable[Atom], name: str) -> list[Atom]:
        return [a for a in atoms if a.name == name]

    if anchor.name == "N":
        return [anchor, *named(s.heavy_neighbors(anchor), "CA"), *s.hydrogens(anchor)]
    if anchor.name == "O":
        carbons = named(s.heavy_neighbors(anchor), "C")
        return [anchor, *carbons, *(ca for c in carbons for ca in named(s.heavy_neighbors(c), "CA"))]
    if anchor.name == "C":
        return [anchor, *named(s.heavy_neighbors(anchor), "CA")]
    return [anchor]


_HELPER = "cartoon_side_chain_helper"
# The atom properties that record a backbone helper override on the atom itself, so that the
# record moves with the atom, is saved in a .pse, and is gone when the atom is re-created.
_CLAIM_PRIOR = "hp_ix_prior"
_CLAIM_HOLDERS = "hp_ix_holders"
_CLAIM_MARK = "hp_ix_mark"


@dataclass(frozen=True)
class Claim:
    """The record on one atom whose backbone helper the command set to 0.

    :ivar prior: The atom's own value before the first claim, or ``-1`` when it inherited the
        setting. The setting is boolean, so ``-1`` cannot be a real value.
    :ivar holders: The output names whose rows need the atom.
    """

    prior: int
    holders: tuple[str, ...]


def _read_claims(cmd: Any) -> dict[AtomKey, Claim]:  # noqa: ANN401
    """Return the claim of every claimed atom, by its current object and index.

    One ``iterate`` over the marked atoms reads them all. A prior that is not an int reads as
    ``-1``, and holders that are not a str read as none, so a damaged claim is released by the
    next restore of any name.
    """
    found: list[tuple[str, int, object, object]] = []
    cmd.iterate(
        f"p.{_CLAIM_MARK} = 1",
        f"found.append((model, index, p.{_CLAIM_PRIOR}, p.{_CLAIM_HOLDERS}))",
        space={"found": found},
    )
    return {
        (model, index): Claim(
            prior if isinstance(prior, int) else -1,
            tuple(holders.split()) if isinstance(holders, str) else (),
        )
        for model, index, prior, holders in found
    }


def _write_claim(cmd: Any, key: AtomKey, claim: Claim | None) -> None:  # noqa: ANN401
    """Write ``claim`` on the atom ``key``, or remove its claim when ``claim`` is ``None``.

    All three properties are written by one ``alter``, so a failure leaves the claim either as it
    was or as intended, never half-written.
    """
    if claim is None:
        values: dict[str, object] = {"v_prior": None, "v_holders": None, "v_mark": None}
    else:
        values = {"v_prior": claim.prior, "v_holders": " ".join(claim.holders), "v_mark": 1}
    cmd.alter(
        _atom_selection(key),
        f"p.{_CLAIM_PRIOR} = v_prior; p.{_CLAIM_HOLDERS} = v_holders; p.{_CLAIM_MARK} = v_mark",
        space=values,
    )


def _atom_selection(key: AtomKey) -> str:
    return f"({key[0]} and index {key[1]})"


def name_has_claims(cmd: Any, name: str) -> bool:  # noqa: ANN401
    """Return whether any atom's claim names output ``name`` among its holders."""
    return any(name in claim.holders for claim in _read_claims(cmd).values())


def apply_overrides(cmd: Any, name: str, atoms: Sequence[Atom]) -> int:  # noqa: ANN401
    """Set the backbone helper to 0 on ``atoms`` for output ``name`` and claim them.

    The atoms come from the structure this run read, so their indices are current. An unclaimed
    atom has its own value read and its claim written before ``cmd.set``; a claimed atom gains
    ``name`` as a holder. Every atom is set to 0 even when it is already claimed, so a claim left
    by an earlier failure never leaves a needed atom unset. Since the claim comes first, a failed
    ``cmd.set`` leaves a claim whose restore writes back the value the atom already had, and a
    failed claim write leaves the atom unclaimed and unset.

    :returns: The number of atoms this call claimed for the first time.
    """
    claims = _read_claims(cmd)
    unique = {a.key: a for a in atoms}
    claimed = 0
    for key in unique:
        claim = claims.get(key)
        if claim is None:
            own = atom_setting(cmd, _HELPER, key[0], key[1])
            _write_claim(cmd, key, Claim(-1 if own is None else own, (name,)))
        elif name not in claim.holders:
            _write_claim(cmd, key, Claim(claim.prior, (*claim.holders, name)))
        cmd.set(_HELPER, 0, _atom_selection(key))
        if claim is None:
            claimed += 1
    return claimed


def restore_overrides(cmd: Any, name: str, *, keep: Collection[AtomKey] = ()) -> int:  # noqa: ANN401
    """Release output ``name``'s claims, restoring the atoms no other name holds.

    An atom other names also hold only loses ``name``. An atom ``name`` held last, or one whose
    claim names no holder, gets its prior back, and only after that call returns is its claim
    removed. A failed call therefore leaves that atom's claim as it was and the atoms before it
    done. If the removal itself fails, the claim stays with the prior already restored, which the
    next run and restore handle correctly.

    :param keep: Atoms ``name`` still holds, by object and index, which are neither released nor
        restored.
    :returns: The number of atoms whose helper value this call restored.
    """
    restored = 0
    for key, claim in _read_claims(cmd).items():
        if key in keep or (claim.holders and name not in claim.holders):
            continue
        others = tuple(holder for holder in claim.holders if holder != name)
        if others:
            _write_claim(cmd, key, Claim(claim.prior, others))
            continue
        selection = _atom_selection(key)
        if claim.prior == -1:
            cmd.unset(_HELPER, selection)
        else:
            cmd.set(_HELPER, claim.prior, selection)
        restored += 1
        _write_claim(cmd, key, None)
    return restored


def reconcile_overrides(cmd: Any, name: str, atoms: Sequence[Atom]) -> int:  # noqa: ANN401
    """Make output ``name``'s backbone helper overrides those of ``atoms``.

    Every needed atom that is already claimed gains ``name`` before any other PyMOL call, so a
    failure in a later call cannot leave such an atom held only by another name, which clearing
    that name would then restore under the published output (a failure inside this loop leaves
    the atoms after it without ``name``). Then the atoms ``name`` no longer needs are restored,
    and last the needed atoms are set; one needed before and after keeps its value and prior.

    :returns: The number of atoms this call restored or claimed for the first time.
    """
    claims = _read_claims(cmd)
    # A dict, not a set, so that the holder writes run in the atoms' order.
    needed = dict.fromkeys(a.key for a in atoms)
    for key in needed:
        claim = claims.get(key)
        if claim is not None and name not in claim.holders:
            _write_claim(cmd, key, Claim(claim.prior, (*claim.holders, name)))
    return restore_overrides(cmd, name, keep=needed) + apply_overrides(cmd, name, atoms)


def apply_backbone_overrides(
    cmd: Any,  # noqa: ANN401
    name: str,
    rows: Sequence[Interaction],
    s: Structure,
) -> list[str]:
    """Replace output ``name``'s backbone helper overrides with those its new rows need.

    The helper hides a backbone atom's cartoon attachment unless it is told otherwise, so an
    atom in a drawn row, clash rows included, is set to 0 along with its path to CA. The previous
    run's overrides for ``name`` are reconciled with the new ones by :func:`reconcile_overrides`.

    :returns: The labels of the atoms the rows need.
    """
    needed: dict[AtomKey, Atom] = {}
    for row in rows:
        # Every row with one of these grades is drawn; Poor and ungraded rows are hidden or absent.
        if row.grade not in _OVERRIDE_GRADES:
            continue
        for end in (row.end1, row.end2):
            if isinstance(end, Centroid):
                continue
            anchor = _backbone_anchor(s, s.get(end))
            if anchor is not None:
                for a in _override_atoms(s, anchor):
                    needed.setdefault(a.key, a)
    reconcile_overrides(cmd, name, list(needed.values()))
    return [a.label() for a in needed.values()]


def _format_measures(measures: Mapping[str, float]) -> str:
    parts = []
    for key, value in measures.items():
        shown = f"{value:.0f}" if key in _ANGLE_KEYS else f"{value:.2f}"
        parts.append(f"{_MEASURE_LABELS.get(key, key)} {shown}")
    return "  ".join(parts)


def _sort_key(row: Interaction) -> tuple[int, int, float]:
    kind = CLASS_ORDER.index(row.kind) if row.kind in CLASS_ORDER else len(CLASS_ORDER)
    first = next(iter(row.measures.values()), 0.0)
    return (kind, GRADE_ORDER.index(row.grade), first)


def _grades_for(kind: str, present: set[str]) -> list[str]:
    if kind == "clash":
        return ["ugly", "bad"]
    grades = list(_INTERACTION_GRADES)
    return [*grades, "ungraded"] if "ungraded" in present else grades


def format_table(
    rows: Sequence[Interaction],
    drawn: Mapping[int, str | None],
    extras: Sequence[str],
    s: Structure,
) -> str:
    """Render the interaction table, the per-class grade counts and the extra lines.

    :param rows: The detector rows.
    :param drawn: The object name of each row by position, from :func:`draw`.
    :param extras: Lines printed before the hydrogens line, such as the backbone overrides applied.
    :param s: The structure, which labels the external atoms in ``side3``.
    """
    order = sorted(range(len(rows)), key=lambda i: _sort_key(rows[i]))
    table = [("class", "grade", "side 1", "side 2", "measures", "drawn", "note")]
    for i in order:
        row, obj = rows[i], drawn.get(i)
        shown = "no" if obj is None else ("poor" if obj.endswith("_poor") else "yes")
        notes = [row.note] if row.note else []
        if row.side3:
            notes.append("via " + ", ".join(s.get(k).label() for k in row.side3))
        table.append(
            (
                row.kind,
                row.grade,
                ", ".join(row.atoms1),
                ", ".join(row.atoms2),
                _format_measures(row.measures),
                shown,
                "; ".join(notes),
            )
        )
    lines: list[str] = []
    if rows:
        widths = [max(len(line[c]) for line in table) for c in range(6)]
        for line in table:
            cells = [line[c].ljust(widths[c]) for c in range(6)] + [line[6]]
            lines.append("  ".join(cells).rstrip())
        lines.append("")
        lines.extend(_count_lines(rows))
    else:
        lines.append("No interactions found.")
    lines.extend(_closing_lines(rows, extras, s))
    return "\n".join(lines)


def _count_lines(rows: Sequence[Interaction]) -> list[str]:
    lines = []
    for kind in CLASS_ORDER:
        of_kind = [r for r in rows if r.kind == kind]
        if of_kind:
            present = {r.grade for r in of_kind}
            counts = ", ".join(f"{g} {sum(r.grade == g for r in of_kind)}" for g in _grades_for(kind, present))
            lines.append(f"{kind}: {counts}")
    return lines


def _closing_lines(rows: Sequence[Interaction], extras: Sequence[str], s: Structure) -> list[str]:
    """Return the clash radii note, ``extras`` and the hydrogens line, which end the table and the summary."""
    lines = []
    if any(r.kind == "clash" for r in rows):
        lines.append("clash ratios use PyMOL's vdW radii, not Maestro's")
    lines.extend(extras)
    heavy_rows = sum("graded from heavy atoms" in r.note for r in rows)
    virtual_rows = sum("virtual H" in r.note for r in rows)
    lines.append(
        f"hydrogens: {s.hydrogen_mode}; {heavy_rows} rows graded from heavy atoms; {virtual_rows} rows with a virtual H"
    )
    return lines


def _overrides_line(overrides: Sequence[str]) -> str:
    return "Backbone helper overrides: " + (", ".join(overrides) if overrides else "none")


def format_summary(
    rows: Sequence[Interaction],
    drawn: Mapping[int, str | None],
    overrides: Sequence[str],
    s: Structure,
    path: str,
) -> str:
    """Render the lines printed in place of a table that was written to ``path``.

    :param rows: The detector rows.
    :param drawn: The object name of each row by position, from :func:`draw`.
    :param overrides: The labels of the backbone atoms whose helper the run set.
    :param s: The structure the run read.
    :param path: The absolute path of the file that holds the table.
    """
    table = format_table(rows, drawn, [_overrides_line(overrides)], s)
    head = (
        f"Table: {len(rows)} rows, {len(table)} characters, more than this output allows; full table written to {path}"
    )
    tail = [f"Backbone overrides: {len(overrides)} atoms (listed in the file)"]
    return "\n".join([head, *_count_lines(rows), *_closing_lines(rows, tail, s)])


_OUTPUT_LIMIT_VARIABLE = "PYMOL_HP_MAX_OUTPUT_CHARS"
_DEFAULT_OUTPUT_LIMIT = 8000.0
# The echoed command and PyMOL's warnings share the output with the table.
_OUTPUT_HEADROOM = 1000


def output_budget() -> int:
    """Return how many characters of table fit in the output ``do`` returns for one request.

    The limit is read the way the plugin's ``max_output_chars`` reads it, at call time so that a
    change made inside PyMOL counts. The script does not import the plugin, which this PyMOL may
    not have loaded. A non-finite value, which the plugin cannot convert, gives the default.

    :returns: The limit minus the room kept for the rest of the output, floored at 0.
    """
    try:
        limit = float(os.environ.get(_OUTPUT_LIMIT_VARIABLE, "").strip())
    except ValueError:
        limit = _DEFAULT_OUTPUT_LIMIT
    if not math.isfinite(limit):
        limit = _DEFAULT_OUTPUT_LIMIT
    return max(int(limit) - _OUTPUT_HEADROOM, 0)


def _create_exclusive(path: Path, mode: int) -> TextIO:
    """Create ``path`` with ``mode``, less the umask, and open it for writing text.

    :param path: The file to create.
    :param mode: The permission bits passed to ``os.open``; the kernel clears those in the umask.
    :raises FileExistsError: When ``path`` exists.
    """
    # O_BINARY (Windows only) stops the C runtime translating newlines again after the text
    # wrapper has, as open() does.
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags, mode)
    try:
        return os.fdopen(fd, "w", encoding="utf-8")
    except BaseException:
        os.close(fd)
        raise


def _create_private(path: Path) -> TextIO:
    """Create ``path``, readable and writable by its owner only, and open it for writing text.

    ``Path.open("x")`` would create the file with the umask's mode, commonly 0644, and another local
    user could open it while the table is written and keep reading after a later chmod.

    :raises FileExistsError: When ``path`` exists.
    """
    return _create_exclusive(path, 0o600)


def _destination_mode(target: Path, info: os.stat_result | None) -> tuple[str, str]:
    """Return how the table reaches ``target``, an ``out`` path already resolved by ``os.path.realpath``.

    ``replace`` writes a staging file and renames it over the destination. ``in_place`` opens the
    destination itself: renaming over a hard link, another user's file or a special file would
    split the link, change the owner or turn a device or pipe into a regular file. ``refuse``
    writes nothing.

    :param info: The ``os.lstat`` of ``target``, read once by the caller so that the decision and
        the write concern the same file, or ``None`` when ``target`` does not exist.
    :returns: The mode, ``replace``, ``in_place`` or ``refuse``, and the reason for a refusal, or
        ``""`` for the other modes.
    """
    if info is None:
        return "replace", ""
    if stat.S_ISDIR(info.st_mode):
        return "refuse", "Is a directory"
    if not stat.S_ISREG(info.st_mode):
        return "in_place", ""
    if not os.access(target, os.W_OK):
        return "refuse", "Permission denied"
    # Windows has no os.getuid, and no owner a rename could change.
    other_owner = hasattr(os, "getuid") and info.st_uid != os.getuid()
    if info.st_nlink > 1 or other_owner:
        return "in_place", ""
    return "replace", ""


def _write_in_place(table: str, target: Path, expected: os.stat_result) -> None:
    """Write ``table`` into the existing ``target`` itself, which keeps its links, owner and kind.

    The file opened must be the one ``expected`` describes: the path is opened without following a
    symlink where the platform allows and without creating it, and the open descriptor's device and
    inode are compared with ``expected``, so an entry swapped in since the classification is never
    written; a destination not classified as a pipe is opened without blocking, so a pipe swapped
    in with no reader is refused rather than waited on. Only a regular file is truncated; a pipe
    or device is written as it is. A failure partway through can leave the file truncated, the cost
    of not replacing it.

    :param expected: The ``os.stat`` the destination was classified from.
    :raises OSError: When opening or writing fails, or when the destination is no longer the file
        ``expected`` describes (``destination changed before writing``, also for a pipe swapped
        in with no reader; a device with no backing keeps the system's ENXIO error).
    """
    # O_NOFOLLOW is absent on Windows, where the identity check below refuses a swapped-in link.
    # O_BINARY is explained in _create_exclusive.
    flags = os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    # A destination classified as anything but a pipe is opened without blocking: if it has been
    # swapped for a pipe with no reader, a blocking open would hang before the identity check could
    # refuse it. A pipe the user named is opened blocking, as the user meant to write to it.
    nonblocking = 0 if stat.S_ISFIFO(expected.st_mode) else getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(target, flags | nonblocking)
    except OSError as error:
        if error.errno == errno.ENXIO and nonblocking:
            # A pipe with no reader and a device node with no device both fail the open with
            # ENXIO. Only the pipe means the destination changed: the open was non-blocking, so
            # the destination was not classified as a pipe. Anything else keeps the system's error.
            try:
                swapped = stat.S_ISFIFO(os.lstat(target).st_mode)
            except OSError:
                raise error from None
            if swapped:
                raise OSError(errno.ENXIO, "destination changed before writing") from error
        raise
    try:
        opened = os.fstat(fd)
        if (opened.st_dev, opened.st_ino) != (expected.st_dev, expected.st_ino):
            raise OSError("destination changed before writing")  # noqa: TRY301 - inside the guard that closes fd
        if nonblocking:
            # The flag only guarded the open; a device write keeps its normal blocking semantics.
            os.set_blocking(fd, True)
        # O_TRUNC is left out of the flags so that a pipe or device is never truncated.
        if stat.S_ISREG(opened.st_mode):
            os.ftruncate(fd, 0)
        handle = os.fdopen(fd, "w", encoding="utf-8")
    except BaseException:
        os.close(fd)
        raise
    with handle:
        handle.write(table)


def _replace_file(table: str, target: Path, existing: os.stat_result | None) -> None:
    """Replace the file at ``target`` with ``table`` in one step, so that a failed write leaves it intact.

    The table goes to a new file beside the destination, is synced, and is then renamed over it.
    An existing destination's mode is kept; a new destination gets the umask's mode, as a file
    ``open`` creates would. When the directory refuses the new file and the destination exists,
    the table is written in place instead, bound to ``existing``.

    :param target: The destination, already resolved by ``os.path.realpath``.
    :param existing: The ``os.lstat`` of ``target`` the caller classified it from, or ``None`` when
        it did not exist.
    :raises OSError: When any step fails, after the new file is removed.
    :raises ValueError: When ``target`` has no name to build the new file's name from.
    """
    temp = target.with_name(f".{target.name}.{secrets.token_hex(8)}.tmp")
    # A new destination is created with 0666, so that the kernel applies the umask: reading the
    # umask with os.umask would set it process-wide, and briefly give files other PyMOL threads
    # create a world-writable mode. An existing destination's mode is applied only once the table
    # is complete, so the staging file starts owner-only.
    try:
        # Opened before the cleanup guard, so that a name collision never removes another file.
        handle = _create_exclusive(temp, 0o666 if existing is None else 0o600)
    except PermissionError:
        if existing is None:
            raise
        _write_in_place(table, target, existing)
        return
    try:
        with handle:
            handle.write(table)
            handle.flush()
            os.fsync(handle.fileno())
        if existing is not None:
            temp.chmod(stat.S_IMODE(existing.st_mode))
        temp.replace(target)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def _write_table(table: str, path: Path, *, new: bool = False) -> str | None:
    """Write ``table`` to ``path``, which must not exist when ``new``.

    Otherwise a symlink at ``path`` is followed, so the link survives and its target receives the
    table, which then reaches it as :func:`_destination_mode` says. The resolved target is
    lstat-ed once, and that stat serves the classification and binds the write to the same file.

    :returns: The ``could not write`` line when writing failed, otherwise ``None``.
    :raises FileExistsError: When ``new`` and ``path`` exists.
    """
    try:
        if new:
            # The automatic file stays private: it sits in a shared temporary directory.
            with _create_private(path) as handle:
                handle.write(table)
            return None
        target = Path(os.path.realpath(path))
        try:
            # lstat, so that a link swapped in since realpath is classified as the link: where
            # O_NOFOLLOW is absent, the open would follow it and the identity check would match.
            info: os.stat_result | None = os.lstat(target)
        except FileNotFoundError:
            info = None
        mode, reason = _destination_mode(target, info)
        if mode == "refuse":
            return f"could not write {path}: {reason}"
        if mode == "in_place":
            assert info is not None  # noqa: S101 - in_place is only decided from an existing file
            _write_in_place(table, target, info)
        else:
            _replace_file(table, target, info)
    except OSError as error:
        if new and isinstance(error, FileExistsError):
            # Only exclusive creation of ``path`` gets here; the caller picks the next name.
            raise
        return f"could not write {path}: {error.strerror or error}"
    except ValueError as error:
        # A path the OS cannot take, such as one holding a NUL character.
        return f"could not write {path}: {error}"
    return None


def _write_new_table(table: str, name: str) -> tuple[Path, str | None]:
    """Write ``table`` to a new file in the temporary directory, named after ``name`` and the time.

    Exclusive creation, not an existence check, picks the suffix, so two runs never share a file.

    :returns: The path and the ``could not write`` line, or ``None`` when the write succeeded.
    """
    stem = f"pymol-interactions-{name}-{time.strftime('%Y%m%d-%H%M%S', time.localtime())}"
    n = 1
    while True:
        path = Path(tempfile.gettempdir()) / (f"{stem}.txt" if n == 1 else f"{stem}-{n}.txt")
        try:
            return path, _write_table(table, path, new=True)
        except FileExistsError:
            n += 1


def to_dict(row: Interaction, obj: str | None, s: Structure) -> dict[str, Any]:
    """Return the public dict for one row; ``obj`` is its distance object, or ``None`` if undrawn."""
    return {
        "class": row.kind,
        "grade": row.grade,
        "atoms1": list(row.atoms1),
        "atoms2": list(row.atoms2),
        "via": [s.get(k).label() for k in row.side3],
        "measures": dict(row.measures),
        "note": row.note,
        "drawn": obj is not None,
        "object": obj,
    }


def interactions(  # noqa: PLR0917  # the command's positional signature is the public contract
    sel1: str,
    sel2: str,
    classes: str = "default",
    name: str = "interactions",
    heavy: object = 0,
    quiet: object = 0,
    hydrogens: object = "auto",
    out: str | None = "",
) -> list[dict[str, Any]]:
    """Classify, grade and draw the non-covalent interactions between two selections.

    A table longer than the output budget (:func:`output_budget`) is written to a file, and a
    summary naming it is printed in its place.

    :param sel1: The first selection, for example a ligand.
    :param sel2: The second selection, for example its binding site.
    :param classes: A ``+``-separated list of class names, ``default`` or ``all``.
    :param name: The prefix of every object made, and the group that holds them.
    :param heavy: 1 to draw donor dashes from the heavy atom instead of the hydrogen.
    :param quiet: 1 to print nothing; ``out`` is still written, and no automatic file is.
    :param hydrogens: ``auto``, ``explicit`` or ``heavy``; ``heavy`` reads the structure without
        hydrogens, so every class works from heavy atoms.
    :param out: A file to write the table to, relative to the working directory, with ``~``
        expanded to the home directory; empty or ``None`` for none.
        A long table goes here in place of an automatic file in the temporary directory.
    :returns: One dict per interaction, with the keys ``class``, ``grade``, ``atoms1``,
        ``atoms2``, ``via``, ``measures``, ``note``, ``drawn`` and ``object``.
    :raises CmdException: On a bad argument or ``name``, an empty or overlapping selection, or an
        unknown class; and with ``quiet``, after drawing, when ``out`` cannot be written.
    """
    from pymol import cmd

    use_heavy = parse_flag(heavy, "heavy")
    be_quiet = parse_flag(quiet, "quiet")
    mode = parse_hydrogens(hydrogens)
    chosen = parse_classes(classes)
    if out is None:
        out = ""
    elif not isinstance(out, str):
        raise CmdException("out must be a file path")
    _prune_drawn_lists(cmd)
    validate_name(cmd, name)
    validate(cmd, sel1, sel2)
    s = read_structure(cmd, sel1, sel2, chosen, cmd.get_state(), mode)
    grid = Grid([a for a in s.atoms if a.side in (1, 2, 3)])
    rows: list[Interaction] = []
    for cls in chosen:
        detect = DETECTORS[cls]
        rows.extend(detect(s, grid, heavy=use_heavy) if cls in _HEAVY_CLASSES else detect(s, grid))
    changed: list[str] = []
    drawn = draw(cmd, name, rows, s, lambda: changed.extend(apply_backbone_overrides(cmd, name, rows, s)))
    table = format_table(rows, drawn, [_overrides_line(changed)], s)
    # os.path.expanduser leaves an unknown ~user as written, where Path.expanduser would raise
    # after the output is drawn.
    target = Path(os.path.expanduser(out.strip())).absolute() if out.strip() else None  # noqa: PTH111
    # A quiet run prints nothing, so its table never needs an automatic file.
    spill = not be_quiet and len(table) > output_budget()
    path, failure = target, None
    if target is not None:
        failure = _write_table(table, target)
    elif spill:
        path, failure = _write_new_table(table, name)
    if be_quiet:
        if failure is not None:
            # Raised, not printed, so that a quiet caller still learns its file is missing.
            raise CmdException(failure)
    elif failure is not None:
        print(f"{failure}\n{table}")
    elif spill:
        print(format_summary(rows, drawn, changed, s, str(path)))
    else:
        print(table)
    return [to_dict(row, drawn[i], s) for i, row in enumerate(rows)]


def interactions_clear(name: str = "interactions", quiet: object = 0) -> None:
    """Remove what ``interactions`` drew under ``name`` and restore the backbone helper it changed.

    Only the group members :func:`owned_members` names are deleted. Objects outside the group are
    never deleted, and the other members are moved to the top level. The session lists what each
    run drew, and the record of backbone changes is kept on the changed atoms, so both survive a
    .pse save and load, and copies made with ``create`` carry the latter too. An atom removed and
    re-created has no record, and its value is left as it is. The name counts as having a record
    when the list has an entry for it or a claimed atom names it.

    :param name: The ``name`` the output was drawn with.
    :param quiet: 1 to suppress the summary line.
    :raises CmdException: When ``name`` is not letters, digits and underscores starting with a
        non-digit, or names an existing object that is not a group.
    """
    from pymol import cmd

    be_quiet = parse_flag(quiet, "quiet")
    _prune_drawn_lists(cmd)
    _check_name(cmd, name)
    grouped = name in cmd.get_names("all")
    recorded = name in _drawn_lists(cmd) or name_has_claims(cmd, name)
    restored = restore_overrides(cmd, name)
    owned: list[str] = []
    if grouped:
        owned = owned_members(cmd, name)
        _release_foreign_members(cmd, name, owned)
        for obj in owned:
            cmd.delete(obj)
        cmd.delete(name)
    _set_drawn_list(cmd, name, None)
    if be_quiet:
        return
    if not grouped and not recorded:
        print(f"interactions_clear: nothing to clear for {name}")
        return
    done = f"deleted {len(owned)} objects and group {name}" if grouped else f"no group {name}"
    line = f"interactions_clear: restored {restored} backbone atoms; {done}"
    if not recorded:
        line += f"; no record of backbone changes for {name}, so they were left as they are"
    print(line)


try:
    from pymol import cmd as _pymol_cmd
except ImportError:
    pass
else:
    _pymol_cmd.extend("interactions", interactions)
    _pymol_cmd.extend("interactions_clear", interactions_clear)
