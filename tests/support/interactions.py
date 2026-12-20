"""Load the interaction-classifier script by path and build small synthetic structures for its tests."""

import importlib.util
import math
import sys
import types
from collections.abc import Callable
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


def exact_cos_sin(deg: float) -> tuple[float, float]:
    """Return (cos, sin) of ``deg``, exact at the multiples of 90 so that 0 and 180 are not blurred."""
    exact = {0: (1.0, 0.0), 90: (0.0, 1.0), 180: (-1.0, 0.0), 270: (0.0, -1.0)}
    if deg in exact:
        return exact[deg]
    r = math.radians(deg)
    return math.cos(r), math.sin(r)


def planar_ring(
    elems: list[str],
    *,
    side: int,
    resn: str,
    kekule: bool = True,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    radius: float = 1.39,
    first: int = 100,
) -> list[Atom]:
    """Return a planar ring in the xy plane (normal +z), Kekule bonded unless ``kekule`` is false.

    ``elems`` gives each vertex's element; bonds alternate 2, 1 round the ring from vertex 0 (six
    atoms), or follow the thiazole pattern for five.
    """
    n = len(elems)
    atoms = [
        atom(
            first + k,
            e,
            (
                center[0] + radius * exact_cos_sin(360.0 * k / n)[0],
                center[1] + radius * exact_cos_sin(360.0 * k / n)[1],
                center[2],
            ),
            side=side,
            name=f"{e}{k}",
            resn=resn,
        )
        for k, e in enumerate(elems)
    ]
    orders = [2 if k % 2 == 0 else 1 for k in range(n)] if n == 6 else [1, 2, 1, 2, 1]
    for k in range(n):
        bond(atoms, k, (k + 1) % n, orders[k] if kekule else 1)
    return atoms


def structure_and_grid(atoms: list[Atom]) -> tuple[types.ModuleType, Any, Any]:
    """Return the script module, a Structure of ``atoms`` and a Grid over its side-1 and side-2 atoms."""
    m = load_script()
    s = m.Structure(atoms)
    return m, s, m.Grid(s.side(1) + s.side(2))


def amide_contact(
    *, perp: float = 3.5, plane: float = 10.0, offset: float = 1.0, amide_side: int = 1, carbonyl_n: bool = True
) -> tuple[Any, ...]:
    """Build a Phe ring at the origin (xy plane, side ``3 - amide_side``) and a C(=O)-N amide over it.

    The amide centroid (O, C, N) is ``perp`` above the ring plane and ``offset`` along x; the amide plane
    is tilted ``plane`` degrees about y. Returns module, structure, grid, atoms ordered ring (6), C, O, N, CA.
    """
    m = load_script()
    ring = planar_ring(["C"] * 6, side=3 - amide_side, resn="PHE")
    cos_t, sin_t = exact_cos_sin(plane)
    e1, e2 = (cos_t, 0.0, -sin_t), (0.0, 1.0, 0.0)
    plane_pts = {"C": (0.0, 0.0), "O": (1.23, 0.0), "N": (-0.665, 1.152), "CA": (-0.76, -1.316)}
    gx = (plane_pts["C"][0] + plane_pts["O"][0] + plane_pts["N"][0]) / 3.0
    gy = (plane_pts["C"][1] + plane_pts["O"][1] + plane_pts["N"][1]) / 3.0
    target = (offset, 0.0, perp)

    def place(name: str) -> tuple[float, ...]:
        x, y = plane_pts[name][0] - gx, plane_pts[name][1] - gy
        return tuple(target[i] + x * e1[i] + y * e2[i] for i in range(3))

    sides = {"C": amide_side, "O": amide_side, "N": amide_side, "CA": 0}
    atoms = [*ring]
    for k, name in enumerate(("C", "O", "N", "CA")):
        atoms.append(atom(20 + k, name[0], place(name), side=sides[name], name=name, resn="GLY", resi="5"))
    bond(atoms, 6, 7, 2)
    bond(atoms, 6, 8, 1)
    bond(atoms, 6, 9, 1)
    if not carbonyl_n:
        atoms[8].elem = "C"
    return (m, *structure_and_grid(atoms)[1:], atoms)


# A builder returns ``(module, structure, grid, atoms)``; a measure reads one value from that, or
# ``None`` when there is nothing to read (a detector that gives no row).
Built = tuple[Any, Any, Any, list[Atom]]
Measure = Callable[[Built], float | None]

# Whole-structure shifts for :func:`on_edge`, the first one none. Each changes how the
# coordinates round, so a value that one placement misses by an ulp lands on the edge in another.
_EDGE_SHIFTS = tuple((0.37 * i, 0.11 * i, 0.23 * i) for i in range(64))
# Floats tried on each side of the edge for the builder's parameter.
_EDGE_STEPS = 4
_ABOVE_STEPS = 64


def _shifted(built: Built, shift: tuple[float, float, float]) -> Built:
    """Move every atom by ``shift`` and rebuild the structure and its side-1 and side-2 grid."""
    m, s, _grid, atoms = built
    if shift == (0.0, 0.0, 0.0):
        return built
    for a in s.atoms:
        a.coord = m.add(a.coord, shift)
    moved = m.Structure(s.atoms, s.hydrogen_mode)
    return m, moved, m.Grid(moved.side(1) + moved.side(2)), atoms


def _floats_around(edge: float, steps: int) -> list[float]:
    values = [edge]
    up = down = edge
    for _ in range(steps):
        up, down = math.nextafter(up, math.inf), math.nextafter(down, -math.inf)
        values += [up, down]
    return values


def on_edge(build: Callable[[float], Built], measure: Measure, edge: float) -> Built:
    """Return a built case whose measured value is exactly ``edge``.

    Only a value exactly on a band edge tells an inclusive edge from an exclusive one, but
    rounding can leave the measured value an ulp or two off it. The builder's parameter is
    therefore tried at the floats next to ``edge``, and the whole structure is shifted by small
    offsets that change how its coordinates round, until the measure reads ``edge`` exactly.

    :param build: Builds the case from the parameter value.
    :param measure: Reads the value to place; it must not depend on where the structure sits.
    :param edge: The value to place.
    :returns: What ``build`` returned, possibly shifted, with a fresh structure and grid.
    :raises AssertionError: When no placement measures exactly ``edge``.
    """
    for shift in _EDGE_SHIFTS:
        for value in _floats_around(edge, _EDGE_STEPS):
            built = _shifted(build(value), shift)
            if measure(built) == edge:
                return built
    raise AssertionError(f"could not place a value exactly on {edge}")


def _above_edge(build: Callable[[float], Built], measure: Measure, edge: float) -> Built:
    value = edge
    for _ in range(_ABOVE_STEPS):
        built = build(value)
        measured = measure(built)
        if measured is not None and measured > edge:
            return built
        value = math.nextafter(value, math.inf)
    raise AssertionError(f"could not place a value just above {edge}")


def place_edge(
    build: Callable[[float], Built], measure: Measure, edge: float, *, exact: bool = True, folded: bool = False
) -> Built:
    """Return a built case measured exactly on ``edge`` (:func:`on_edge`), or just above it.

    The caller chooses, not the outcome of a search, so that a detector that misgrades the edge
    value cannot pass by falling back. ``exact=False`` is for an angle the measure can never equal:
    the case takes the first value above it, the closest a float comes to that edge.

    :param exact: Whether the edge must be placed exactly; ``False`` only for an edge in
        ``UNREACHABLE_ANGLES`` (and, when ``folded``, its supplement too).
    :param folded: Whether the measure folds an angle ``a`` to ``min(a, 180 - a)``. Such a measure
        also equals ``edge`` when the angle is exactly ``180 - edge``, so the guard checks both.
    :raises AssertionError: When the value cannot be placed, or ``exact`` is false for an edge
        that a float angle can equal.
    """
    if exact:
        return on_edge(build, measure, edge)
    assert edge in UNREACHABLE_ANGLES, f"{edge} can be placed exactly"
    assert not folded or 180.0 - edge in UNREACHABLE_ANGLES, f"{edge} can be placed exactly through its supplement"
    return _above_edge(build, measure, edge)


def rows_at_edge(
    build: Callable[[float], Built],
    detect: Callable[[Any, Any], list[Any]],
    key: str,
    edge: float,
    *,
    exact: bool = True,
    folded: bool = False,
) -> tuple[Built, list[Any]]:
    """Place the detector's own ``key`` measure on ``edge`` with :func:`place_edge`; return the case and its rows.

    :param detect: Called as ``detect(structure, grid)``.
    :param exact: As for :func:`place_edge`; when true, the first row must measure exactly ``edge``.
    :param folded: As for :func:`place_edge`.
    """

    def measure(built: Built) -> float | None:
        rows = detect(built[1], built[2])
        return rows[0].measures.get(key) if rows else None

    built = place_edge(build, measure, edge, exact=exact, folded=folded)
    rows = detect(built[1], built[2])
    if exact:
        assert rows[0].measures[key] == edge
    return built, rows


# Angles (degrees) that ``math.degrees(math.acos(c))`` returns for no float ``c``, so no geometry
# measures them exactly as a plain angle; ``test_unreachable_angles_have_no_float_cosine`` checks it.
# A measure derived from another angle (90 minus it, or 180 minus it) may still reach them: a folded
# angle ``min(a, 180 - a)`` equals 20 when ``a`` is exactly 160, which a float angle can be. Pass
# ``folded=True`` to :func:`place_edge` for such a measure so the guard checks the supplement too.
UNREACHABLE_ANGLES = frozenset({20.0, 25.0, 30.0, 40.0, 60.0, 120.0})
