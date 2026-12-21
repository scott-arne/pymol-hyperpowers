"""Load the interaction-classifier script by path and build small synthetic structures for its tests."""

import importlib.util
import math
import sys
import types
from collections.abc import Callable, Sequence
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
    exact: dict[float, tuple[float, float]] = {0: (1.0, 0.0), 90: (0.0, 1.0), 180: (-1.0, 0.0), 270: (0.0, -1.0)}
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

    def place(name: str) -> tuple[float, float, float]:
        x, y = plane_pts[name][0] - gx, plane_pts[name][1] - gy
        return (
            target[0] + x * e1[0] + y * e2[0],
            target[1] + x * e1[1] + y * e2[1],
            target[2] + x * e1[2] + y * e2[2],
        )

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


# Builders for the hydrogen-bond, salt-bridge and metal tests.
Vec = tuple[float, float, float]


def unit_vector(m: Any, v: Vec) -> Vec:
    unit: Vec = m.scale(v, 1.0 / m.norm(v))
    return unit


def tilted_unit(m: Any, direction: Vec, angle: float, ref: Vec) -> Vec:
    """Return the unit vector at ``angle`` degrees from ``direction``, turned toward ``ref``."""
    u = unit_vector(m, direction)
    perpendicular = unit_vector(m, m.sub(ref, m.scale(u, m.dot(ref, u))))
    radians = math.radians(angle)
    tilted: Vec = m.add(m.scale(u, math.cos(radians)), m.scale(perpendicular, math.sin(radians)))
    return tilted


def donor_and_hydrogen(
    m: Any,
    h_pos: Vec,
    a_pos: Vec,
    dha: float,
    *,
    donor: str,
    donor_charge: int,
    side: int,
    first: int,
    length: float = 1.0,
) -> tuple[Atom, Atom]:
    """Return the donor and its hydrogen: the hydrogen at ``h_pos``, the donor ``length`` away at angle ``dha``."""
    d_pos = m.add(h_pos, m.scale(tilted_unit(m, m.sub(a_pos, h_pos), dha, (0.0, 0.0, 1.0)), length))
    d = atom(first, donor, d_pos, side=side, name=donor + "D", resn="DON", charge=donor_charge)
    h = atom(first + 1, "H", h_pos, side=side, name="H", resn="DON")
    bond([d, h], 0, 1)
    return d, h


def hbond_pair(
    *,
    h_a: float = 1.9,
    dha: float = 165.0,
    hax: float = 120.0,
    kind: str = "alcohol",
    oop: float = 0.0,
    donor: str = "O",
    donor_charge: int = 0,
    acceptor_charge: int = 0,
    donor_side: int = 1,
    d_a: float | None = None,
    acceptor: str = "O",
) -> Built:
    """Build a donor and an acceptor O (or ring N) at the origin, with the H on the +x axis.

    Putting the H on the axis makes ``h_a`` exact. ``d_a``, when given, sets the D...A distance
    exactly by choosing the D-H bond length (free in synthetic geometry); otherwise D-H is 1 A.
    ``acceptor`` is the element of a non-ring acceptor. ``kind`` is ``alcohol`` (one neighbour, not
    sp2), ``alcohol3`` (an alcohol on a carbon with three heavy neighbours and no C-H hydrogens),
    ``carbonyl``, ``carboxylate`` or ``pyridine``; ``oop`` tilts the plane of the sp2 kinds.
    Returns the module, the structure, a grid, and the atom list.
    """
    m = load_script()
    acc_side = 3 - donor_side
    a_pos = (0.0, 0.0, 0.0)
    u = (1.0, 0.0, 0.0)
    h_pos = m.scale(u, h_a)
    atoms = [
        atom(
            0,
            "N" if kind == "pyridine" else acceptor,
            a_pos,
            side=acc_side,
            name="A",
            resn="ACC",
            charge=acceptor_charge,
        )
    ]
    c_dir = (math.cos(math.radians(hax)), math.sin(math.radians(hax)), 0.0)
    if kind == "pyridine":
        e = math.radians(oop)
        r_hat = (-math.cos(e), 0.0, -math.sin(e))
        y_hat = (0.0, 1.0, 0.0)
        centre = m.scale(r_hat, 1.39)
        for k in range(1, 6):
            t = math.radians(60.0 * k)
            offset = m.add(m.scale(r_hat, -1.39 * math.cos(t)), m.scale(y_hat, 1.39 * math.sin(t)))
            atoms.append(atom(k, "C", m.add(centre, offset), side=acc_side, name=f"C{k}", resn="ACC"))
        for i, order in enumerate([2, 1, 2, 1, 2, 1]):
            bond(atoms, i, (i + 1) % 6, order)
    else:
        x_pos = m.scale(c_dir, 1.3)
        atoms.append(atom(1, "C", x_pos, side=acc_side, name="X", resn="ACC"))
        bond(atoms, 0, 1, 1 if kind in ("alcohol", "alcohol3") else 2)
        if kind == "alcohol3":
            # An order-2 bond elsewhere in the residue shows that the structure carries bond orders.
            atoms.append(atom(2, "C", m.add(x_pos, (0.0, 0.0, 1.5)), side=acc_side, name="X2", resn="ACC"))
            atoms.append(atom(3, "C", m.add(x_pos, (0.0, 0.0, -1.5)), side=acc_side, name="X3", resn="ACC"))
            bond(atoms, 1, 2)
            bond(atoms, 1, 3)
            bond(atoms, 2, 3, 2)
        if kind not in ("alcohol", "alcohol3"):
            # The plane of the A-C bond and C's other neighbours, tilted so that u is ``oop`` degrees off it.
            sin_hax = math.sin(math.radians(hax))
            a = -math.sin(math.radians(oop)) / sin_hax
            normal = m.add(m.scale((-sin_hax, math.cos(math.radians(hax)), 0.0), a), (0.0, 0.0, math.sqrt(1.0 - a * a)))
            p = m.cross(normal, c_dir)
            if m.dot(p, u) > 0:
                p = m.scale(p, -1.0)
            far = m.add(x_pos, m.scale(m.add(m.scale(c_dir, 0.5), m.scale(p, 0.866)), 1.3))
            near = m.add(x_pos, m.scale(m.sub(m.scale(c_dir, 0.5), m.scale(p, 0.866)), 1.3))
            second = "O" if kind == "carboxylate" else "C"
            atoms.append(atom(2, second, far, side=acc_side, name="X2", resn="ACC"))
            atoms.append(atom(3, "C", near, side=acc_side, name="X3", resn="ACC"))
            bond(atoms, 1, 2)
            bond(atoms, 1, 3)
    length = 1.0
    if d_a is not None:
        # Law of cosines on the D-H...A triangle: d_a^2 = L^2 + h_a^2 - 2 L h_a cos(dha), positive root.
        h_cos = h_a * math.cos(math.radians(dha))
        length = h_cos + math.sqrt(h_cos * h_cos - h_a * h_a + d_a * d_a)
    d, h = donor_and_hydrogen(
        m, h_pos, a_pos, dha, donor=donor, donor_charge=donor_charge, side=donor_side, first=20, length=length
    )
    atoms += [d, h]
    s = m.Structure(atoms, "explicit")
    return m, s, m.Grid(s.side(1) + s.side(2)), atoms


def salt_edge_structure(min_dist: float, cen_dist: float) -> tuple[Any, Any, Any]:
    """Build a guanidinium against a lone alkoxide-like anion with exactly representable *min* and *cen*.

    The cation's atoms are collinear with the anion at the origin: the nearest N sits at ``min_dist``
    and the other three atoms are placed so that their centroid is ``cen_dist`` away. This is
    idealised, since only the distances matter to the rule.
    """
    m = load_script()
    rest = (4.0 * cen_dist - min_dist) / 3.0
    xs = {"NE": min_dist, "CZ": rest, "NH1": rest, "NH2": rest}
    cation = [
        atom(
            i, "C" if name == "CZ" else "N", (x, 0, 0), side=1, name=name, resn="ARG", charge=1 if name == "NH2" else 0
        )
        for i, (name, x) in enumerate((n, xs[n]) for n in ("CZ", "NE", "NH1", "NH2"))
    ]
    for i in (1, 2, 3):
        bond(cation, 0, i)
    anion = atom(10, "O", (0, 0, 0), side=2, name="O", resn="LIG", charge=-1)
    s = m.Structure([*cation, anion])
    return m, s, m.Grid(s.side(1) + s.side(2))


def polar_offset(deg: float, length: float) -> Vec:
    """Return the offset of length ``length`` at ``deg`` degrees from +x in the xy plane."""
    r = math.radians(deg)
    return (length * math.cos(r), length * math.sin(r), 0.0)


def vec_add(a: Sequence[float], b: Sequence[float]) -> Vec:
    x1, y1, z1 = a
    x2, y2, z2 = b
    return (x1 + x2, y1 + y2, z1 + z2)


def two_hydroxyls(donor_angle: float = 109.5, acceptor_angle: float = 109.5, *, swap: bool = False) -> list[Atom]:
    """Return two hydroxyls 2.8 A apart; ``swap`` exchanges which one is on side 1.

    The O-C bond of the first makes ``donor_angle`` with the O..O line and that of the second
    makes ``acceptor_angle``, so the two directions grade the same but measure differently.
    """
    side_a, side_b = (2, 1) if swap else (1, 2)
    atoms = [
        atom(0, "O", (0, 0, 0), side=side_a, name="O1", resn="ONE"),
        atom(1, "C", polar_offset(donor_angle, 1.43), side=side_a, name="C1", resn="ONE"),
        atom(2, "O", (2.8, 0, 0), side=side_b, name="O2", resn="TWO", resi="2"),
        atom(
            3,
            "C",
            vec_add((2.8, 0, 0), polar_offset(180.0 - acceptor_angle, 1.43)),
            side=side_b,
            name="C2",
            resn="TWO",
            resi="2",
        ),
    ]
    bond(atoms, 0, 1)
    bond(atoms, 2, 3)
    return atoms


def metal_donor(kind: str, d: float, side: int, first: int = 10) -> list[Atom]:
    """Return the atoms of a donor group, the donor first, at distance ``d`` from a metal at the origin."""
    x = (d, 0.0, 0.0)
    if kind == "water":
        return [atom(first, "O", x, side=side, name="O", resn="HOH", water=True)]
    if kind == "hydroxyl":
        atoms = [
            atom(first, "O", x, side=side, name="OG", resn="SER", protein=True),
            atom(first + 1, "C", (d + 1.4, 0.0, 0.0), side=side, name="CB", resn="SER", protein=True),
            atom(first + 2, "H", (d + 0.5, 0.9, 0.0), side=side, name="HG", resn="SER", protein=True),
        ]
        bond(atoms, 0, 1)
        bond(atoms, 0, 2)
        return atoms
    if kind in ("carboxylate", "bidentate"):
        # The second O sits 1.3 A beside the first; the metal distance of both is set by the caller.
        atoms = [
            atom(first, "O", x, side=side, name="OD1", resn="ASP", resi="5", protein=True),
            atom(first + 1, "C", (d + 1.25, 0.6, 0.0), side=side, name="CG", resn="ASP", resi="5", protein=True),
            atom(first + 2, "O", (d, 1.3, 0.0), side=side, name="OD2", resn="ASP", resi="5", protein=True),
            atom(first + 3, "C", (d + 2.5, 0.6, 0.0), side=side, name="CB", resn="ASP", resi="5", protein=True),
        ]
        bond(atoms, 0, 1, 2)
        bond(atoms, 1, 2)
        bond(atoms, 1, 3)
        return atoms
    if kind == "phosphate":
        atoms = [
            atom(first, "O", x, side=side, name="O1P", resn="NUC", charge=-1),
            atom(first + 1, "P", (d + 1.5, 0.0, 0.0), side=side, name="P", resn="NUC"),
        ]
        bond(atoms, 0, 1)
        return atoms
    if kind in ("carbonyl", "backbone"):
        atoms = [
            atom(first, "O", x, side=side, name="O", resn="GLY", protein=kind == "backbone"),
            atom(first + 1, "C", (d + 1.2, 0.0, 0.0), side=side, name="C", resn="GLY", protein=True),
            atom(first + 2, "N", (d + 1.9, 1.1, 0.0), side=side, name="N", resn="GLY", protein=True),
        ]
        # A backbone O is typed by its name, so its bond is left single to prove the name is enough.
        bond(atoms, 0, 1, 1 if kind == "backbone" else 2)
        bond(atoms, 1, 2)
        return atoms
    if kind == "ether":
        atoms = [
            atom(first, "O", x, side=side, name="O1", resn="LIG"),
            atom(first + 1, "C", (d + 1.4, 0.0, 0.0), side=side, name="C1", resn="LIG"),
            atom(first + 2, "C", (d + 0.7, 1.2, 0.0), side=side, name="C2", resn="LIG"),
        ]
        bond(atoms, 0, 1)
        bond(atoms, 0, 2)
        return atoms
    if kind == "amine":
        atoms = [
            atom(first, "N", x, side=side, name="N1", resn="LIG"),
            atom(first + 1, "C", (d + 1.5, 0.0, 0.0), side=side, name="C1", resn="LIG"),
            atom(first + 2, "H", (d + 0.5, 0.9, 0.0), side=side, name="H1", resn="LIG"),
        ]
        bond(atoms, 0, 1)
        bond(atoms, 0, 2)
        return atoms
    if kind == "his":
        # A planar hexagon whose first atom is the donor N, so ring perception finds it.
        r = 1.4
        cx = d + r
        atoms = [
            atom(
                first + i,
                "N" if i == 0 else "C",
                (cx - r * math.cos(math.radians(60 * i)), r * math.sin(math.radians(60 * i)), 0.0),
                side=side,
                name="ND1" if i == 0 else f"C{i}",
                resn="HIS",
                resi="7",
                protein=True,
            )
            for i in range(6)
        ]
        for i in range(6):
            bond(atoms, i, (i + 1) % 6)
        return atoms
    if kind == "thiol":
        atoms = [
            atom(first, "S", x, side=side, name="SG", resn="CYS", protein=True),
            atom(first + 1, "C", (d + 1.8, 0.0, 0.0), side=side, name="CB", resn="CYS", protein=True),
        ]
        bond(atoms, 0, 1)
        return atoms
    raise ValueError(kind)


def metal_site(
    metal: str, kind: str, d: float, *, metal_side: int = 1, donor_side: int = 2, extra: Sequence[Atom] = ()
) -> Built:
    """Build a metal at the origin with one donor group ``d`` away; return the module, structure, grid and atoms."""
    m = load_script()
    atoms = [atom(0, metal, (0.0, 0.0, 0.0), side=metal_side, name=metal, resn=metal)]
    atoms += metal_donor(kind, d, donor_side)
    atoms += list(extra)
    return m, m.Structure(atoms), m.Grid(atoms), atoms


BONDI: dict[str, float] = {"CL": 1.75, "BR": 1.85, "I": 1.98, "N": 1.55, "O": 1.52, "S": 1.80}
CH: float = 1.08  # The C-H length the script uses for virtual hydrogens.


def halogen_pair(
    *,
    r: float = 0.9,
    theta1: float = 170.0,
    theta2: float = 120.0,
    halogen: str = "Cl",
    acceptor: str = "O",
    d: float | None = None,
    x_side: int = 1,
    extra_b: float | None = None,
) -> Built:
    """Build C-X...A=B with X at the origin, A on +x, R_XB, the angles at X and A exact by construction.

    ``d`` overrides the X...A distance (otherwise R_XB times the Bondi sum). ``extra_b`` adds a
    second heavy neighbour of the acceptor at that angle. Returns module, structure, grid, atoms
    ordered X, C, A, B[, B2].
    """
    m = load_script()
    a_side = 3 - x_side
    total = BONDI.get(halogen.upper(), 1.47) + BONDI[acceptor.upper()]
    dd = d if d is not None else r * total
    c1, s1 = exact_cos_sin(theta1)
    atoms = [
        atom(0, halogen, (0.0, 0.0, 0.0), side=x_side, name="X", resn="HAL"),
        atom(1, "C", (1.75 * c1, 1.75 * s1, 0.0), side=x_side, name="C", resn="HAL"),
        atom(2, acceptor, (dd, 0.0, 0.0), side=a_side, name="A", resn="ACC"),
    ]
    angles = [theta2] if extra_b is None else [theta2, extra_b]
    for i, t in enumerate(angles):
        c2, s2 = exact_cos_sin(t)
        z = (-1) ** i
        atoms.append(atom(3 + i, "C", (dd - 1.23 * c2, 0.0, z * 1.23 * s2), side=a_side, name=f"B{i}", resn="ACC"))
    bond(atoms, 0, 1)
    for i in range(len(angles)):
        bond(atoms, 2, 3 + i, 2 if i == 0 else 1)
    s = m.Structure(atoms)
    return m, s, m.Grid(s.side(1) + s.side(2)), atoms


def chalcogen_contact(
    *,
    d: float = 3.1,
    csa: float = 160.0,
    via: int = 1,
    ring_n: str = "N",
    s_side: int = 1,
    acceptor_order: int = 2,
    acceptor: str = "O",
    n_substituent: str | None = None,
    n_charge: int = 0,
) -> Built:
    """Build a thiazole S (atom 0) with an acceptor ``d`` from it at C-S...A angle ``csa`` to neighbour ``via``.

    The acceptor leaves the extension of the S-C(via) bond out of the ring plane, so the other C neighbour
    makes the smaller angle. Returns module, structure, grid, atoms ordered ring (S, C, X, C, C), acceptor,
    its carbon.
    """
    m = load_script()
    ring = planar_ring(["S", "C", ring_n, "C", "C"], side=s_side, resn="LIG", radius=1.25)
    ring[2].formal_charge = n_charge
    s_pos, c_pos = ring[0].coord, ring[via].coord
    u = m.sub(s_pos, c_pos)
    u = m.scale(u, 1.0 / m.norm(u))
    cos_a, sin_a = exact_cos_sin(180.0 - csa)
    w = m.add(m.scale(u, cos_a), (0.0, 0.0, sin_a))
    a_pos = m.add(s_pos, m.scale(w, d))
    acc = atom(10, acceptor, a_pos, side=3 - s_side, name=acceptor, resn="ACC")
    carbon = atom(11, "C", m.add(a_pos, m.scale(w, 1.23)), side=0, name="CX", resn="ACC")
    atoms = [*ring, acc, carbon]
    bond(atoms, 5, 6, acceptor_order)
    if n_substituent:
        # Out of the ring plane, on the side away from the acceptor, so it never meets the contact.
        n_pos = ring[2].coord
        sub = atom(12, n_substituent, (n_pos[0] * 1.8, n_pos[1] * 1.8, -1.0), side=s_side, name="SUB", resn="LIG")
        atoms.append(sub)
        bond(atoms, 2, len(atoms) - 1)
    return (m, *structure_and_grid(atoms)[1:], atoms)


def ch_acceptor(
    *,
    h_a: float = 2.4,
    cha: float = 150.0,
    c_a: float | None = None,
    aromatic: bool = True,
    placed: bool = False,
    acceptor_order: int = 2,
    acceptor_side: int = 2,
    mode: str = "auto",
) -> Built:
    """Build an aromatic C0-H with the acceptor O at ``h_a`` from H and the C-H...O angle ``cha``.

    The ring lies in the xy plane with C0 at the origin and its H on +x; the acceptor is placed off the
    ring plane, so no other ring H is near it. ``c_a`` overrides ``h_a`` by solving for the H...A
    distance that gives that C...A distance at this angle. Returns module, structure, grid, atoms
    ordered C0, ..., acceptor O, its carbon (and H when ``placed``).
    """
    m = load_script()
    c_side = 3 - acceptor_side
    if aromatic:
        # Ring carbon k of radius 1.39 round a centre on -x puts C0 at the origin, its H on +x.
        atoms = [
            atom(
                k,
                "C",
                (-1.39 + 1.39 * math.cos(math.radians(60.0 * k)), 1.39 * math.sin(math.radians(60.0 * k)), 0.0),
                side=c_side,
                name=f"C{k}",
                resn="LIG",
            )
            for k in range(6)
        ]
        for k in range(6):
            bond(atoms, k, (k + 1) % 6, 2 if k % 2 == 0 else 1)
    else:
        atoms = [atom(0, "C", (0.0, 0.0, 0.0), side=c_side, name="C0", resn="LIG")]
    h_coord = (CH, 0.0, 0.0)
    cos_t, sin_t = exact_cos_sin(cha)
    if c_a is not None:
        # c_a^2 = CH^2 + h^2 - 2 CH h cos(cha)
        b = -2.0 * CH * cos_t
        h_a = (-b + math.sqrt(b * b - 4.0 * (CH * CH - c_a * c_a))) / 2.0
    a_coord = (h_coord[0] - h_a * cos_t, 0.0, h_a * sin_t)
    base = len(atoms)
    atoms.append(atom(base, "O", a_coord, side=acceptor_side, name="O", resn="ACC"))
    atoms.append(
        atom(base + 1, "C", (a_coord[0] + 1.0, 1.0, a_coord[2] + 0.8), side=acceptor_side, name="CX", resn="ACC")
    )
    bond(atoms, base, base + 1, acceptor_order)
    if placed:
        atoms.append(atom(base + 2, "H", h_coord, side=c_side, name="H0", resn="LIG"))
        bond(atoms, 0, base + 2)
    s = m.Structure(atoms, mode)
    return m, s, m.Grid(s.side(1) + s.side(2)), atoms


def carbonyl_contact(*, d: float = 3.0, angle: float = 90.0, donor: str = "F", donor_side: int = 1) -> Built:
    """Build a carbonyl C=O at the origin (O on +x, side 2) and a C-F (or carbonyl O) at ``d`` and ``angle`` from C.

    The donor F is bonded to a side-0 carbon; for ``donor="O"`` the donor is the carbonyl O of a side-0
    carbon. Returns module, structure, grid, atoms ordered C, O, donor, donor's carbon.
    """
    m = load_script()
    c_side = 3 - donor_side
    cos_a, sin_a = exact_cos_sin(angle)
    pos = (d * cos_a, d * sin_a, 0.0)
    away = (cos_a, sin_a, 0.0)
    atoms = [
        atom(0, "C", (0.0, 0.0, 0.0), side=c_side, name="C", resn="ACC"),
        atom(1, "O", (1.23, 0.0, 0.0), side=c_side, name="O", resn="ACC"),
        atom(2, donor, pos, side=donor_side, name=donor, resn="LIG"),
        atom(3, "C", m.add(pos, m.scale(away, 1.35 if donor == "F" else 1.23)), side=0, name="CD", resn="LIG"),
    ]
    bond(atoms, 0, 1, 2)
    bond(atoms, 2, 3, 1 if donor == "F" else 2)
    s = m.Structure(atoms)
    return m, s, m.Grid(s.side(1) + s.side(2)), atoms
