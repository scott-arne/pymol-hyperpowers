import math

import pytest

from support.interactions import atom, bond, load_script, place_edge, rows_at_edge

# The tables of the spec, transcribed band by band (a band is [low, high)).
INF = math.inf
HALOGEN_TABLE = {
    "r_xb": (("poor", 0.0, 0.8), ("good", 0.8, 0.95), ("medium", 0.95, 1.0), ("poor", 1.0, INF)),
    "theta1": (("poor", 140.0, 145.0), ("medium", 145.0, 160.0), ("good", 160.0, 180.0)),
    "theta2": (
        ("poor", 0.0, 90.0),
        ("medium", 90.0, 100.0),
        ("good", 100.0, 140.0),
        ("medium", 140.0, 155.0),
        ("poor", 155.0, 180.0),
    ),
}
PI_PI_TABLE = {
    "parallel_dcc": (("poor", 0.0, 3.6), ("good", 3.6, 4.0), ("medium", 4.0, 4.4), ("poor", 4.4, 5.5)),
    "parallel_offset": (("medium", 0.0, 1.2), ("good", 1.2, 2.0), ("medium", 2.0, 2.5), ("poor", 2.5, 3.5)),
    "parallel_angle": (("good", 0.0, 20.0), ("medium", 20.0, 30.0)),
    "t_dcc": (("poor", 0.0, 4.6), ("good", 4.6, 5.2), ("medium", 5.2, 5.5), ("poor", 5.5, 6.0)),
    "t_angle": (("poor", 50.0, 60.0), ("medium", 60.0, 70.0), ("good", 70.0, 90.0)),
    # The spec grades every band of the T-shaped offset "<=2.0", so it only gates the row.
    "t_offset": (("good", 0.0, 2.0),),
}
CATION_PI_TABLE = {
    "d": (("poor", 0.0, 3.4), ("good", 3.4, 4.2), ("medium", 4.2, 5.0), ("poor", 5.0, 6.0)),
    "angle": (("good", 0.0, 25.0), ("medium", 25.0, 40.0), ("poor", 40.0, 60.0)),
}
BONDI = {"CL": 1.75, "BR": 1.85, "I": 1.98, "N": 1.55, "O": 1.52, "S": 1.80}


def _cs(deg):
    """Return (cos, sin) of ``deg``, exact at the multiples of 90 so that 0 and 180 are not blurred."""
    exact = {0: (1.0, 0.0), 90: (0.0, 1.0), 180: (-1.0, 0.0), 270: (0.0, -1.0)}
    if deg in exact:
        return exact[deg]
    r = math.radians(deg)
    return math.cos(r), math.sin(r)


def _unit(m, v):
    return m.scale(v, 1.0 / m.norm(v))


# ---------------------------------------------------------------- halogen


def halogen_pair(*, r=0.9, theta1=170.0, theta2=120.0, halogen="Cl", acceptor="O", d=None, x_side=1, extra_b=None):
    """Build C-X...A=B with X at the origin, A on +x, R_XB, the angles at X and A exact by construction.

    ``d`` overrides the X...A distance (otherwise R_XB times the Bondi sum). ``extra_b`` adds a
    second heavy neighbour of the acceptor at that angle. Returns module, structure, grid, atoms
    ordered X, C, A, B[, B2].
    """
    m = load_script()
    a_side = 3 - x_side
    total = BONDI.get(halogen.upper(), 1.47) + BONDI[acceptor.upper()]
    dd = d if d is not None else r * total
    c1, s1 = _cs(theta1)
    atoms = [
        atom(0, halogen, (0.0, 0.0, 0.0), side=x_side, name="X", resn="HAL"),
        atom(1, "C", (1.75 * c1, 1.75 * s1, 0.0), side=x_side, name="C", resn="HAL"),
        atom(2, acceptor, (dd, 0.0, 0.0), side=a_side, name="A", resn="ACC"),
    ]
    angles = [theta2] if extra_b is None else [theta2, extra_b]
    for i, t in enumerate(angles):
        c2, s2 = _cs(t)
        z = (-1) ** i
        atoms.append(atom(3 + i, "C", (dd - 1.23 * c2, 0.0, z * 1.23 * s2), side=a_side, name=f"B{i}", resn="ACC"))
    bond(atoms, 0, 1)
    for i in range(len(angles)):
        bond(atoms, 2, 3 + i, 2 if i == 0 else 1)
    s = m.Structure(atoms)
    return m, s, m.Grid(s.side(1) + s.side(2)), atoms


def _halogen_rows(**kwargs):
    m, s, grid, _atoms = halogen_pair(**kwargs)
    return m.detect_halogen(s, grid)


def test_halogen_criteria_table():
    m = load_script()
    assert m.CRITERIA["halogen"] == HALOGEN_TABLE
    assert m.BONDI == BONDI


@pytest.mark.parametrize(
    ("kwargs", "grade"),
    [
        ({"r": 0.90, "theta1": 170.0, "theta2": 120.0}, "good"),
        ({"r": 0.97}, "medium"),
        ({"r": 1.02}, "poor"),
        ({"theta1": 150.0}, "medium"),
        ({"theta1": 142.0}, "poor"),
        ({"theta1": 135.0}, None),
        ({"theta2": 85.0}, "poor"),
        ({"r": 0.78}, "poor"),
    ],
)
def test_halogen_grades(kwargs, grade):
    rows = _halogen_rows(**kwargs)
    assert [r.grade for r in rows] == ([grade] if grade else [])


def test_halogen_row_bond_orders_missing():
    m, s, grid, atoms = halogen_pair()
    # A ligand acceptor whose bonds are all single: its carbonyl O would read as a hydroxyl.
    for a in atoms[2:]:
        a.neighbors = [(k, 1) for k, _o in a.neighbors]
    (row,) = m.detect_halogen(s, grid)
    assert "bond orders missing" in row.note


def test_halogen_row_shape():
    m, s, grid, atoms = halogen_pair()
    (row,) = m.detect_halogen(s, grid)
    assert row.kind == "halogen"
    assert row.atoms1 == (atoms[0].label(),)
    assert row.atoms2 == (atoms[2].label(),)
    assert (row.end1, row.end2) == (atoms[0].key, atoms[2].key)
    assert row.measures["d"] == pytest.approx(0.9 * 3.27)
    assert row.measures["r_xb"] == pytest.approx(0.9)
    assert row.measures["theta1"] == pytest.approx(170.0)
    assert row.measures["theta2"] == pytest.approx(120.0)
    assert row.note == ""


def test_halogen_on_side_two_keeps_side_order():
    m, s, grid, atoms = halogen_pair(x_side=2)
    (row,) = m.detect_halogen(s, grid)
    assert row.atoms1 == (atoms[2].label(),)
    assert row.atoms2 == (atoms[0].label(),)
    assert (row.end1, row.end2) == (atoms[2].key, atoms[0].key)


@pytest.mark.parametrize(("halogen", "acceptor"), [("Br", "N"), ("I", "S"), ("Cl", "S"), ("Br", "O")])
def test_halogen_donor_and_acceptor_elements(halogen, acceptor):
    assert [r.grade for r in _halogen_rows(halogen=halogen, acceptor=acceptor)] == ["good"]


def test_fluorine_not_a_halogen_donor():
    assert _halogen_rows(halogen="F", d=3.0) == []


def test_halogen_worst_theta2_counts():
    (row,) = _halogen_rows(theta2=120.0, extra_b=145.0)
    assert row.grade == "medium"
    assert row.measures["theta2"] == pytest.approx(145.0)
    assert _halogen_rows(theta2=120.0, extra_b=88.0)[0].grade == "poor"


def test_halogen_nitrogen_amide_is_not_an_acceptor():
    m, s, grid, atoms = halogen_pair(acceptor="N")
    atoms[2].formal_charge = 1
    assert m.detect_halogen(s, grid) == []


def test_halogen_side_zero_neighbours_are_geometry_only():
    # The C and B atoms may be extension-only atoms; they must not become participants.
    m, s, _grid, atoms = halogen_pair()
    atoms[1].side = 0
    atoms[3].side = 0
    s = m.Structure(atoms)
    (row,) = m.detect_halogen(s, m.Grid(s.side(1) + s.side(2)))
    assert row.atoms1 == (atoms[0].label(),)
    assert row.atoms2 == (atoms[2].label(),)


def test_halogen_theta1_side_zero_carbon():
    # The halogen's carbon is reached only through the one-bond extension; theta1 is still measured
    # from it, so a Medium C-X...A angle grades the row Medium.
    m, _s, _grid, atoms = halogen_pair(theta1=150.0)
    atoms[1].side = 0
    s = m.Structure(atoms)
    (row,) = m.detect_halogen(s, m.Grid(s.side(1) + s.side(2)))
    assert row.grade == "medium"
    assert row.measures["theta1"] == pytest.approx(150.0)


_HALOGEN_GOOD = {"r": 0.88, "theta1": 170.0, "theta2": 120.0}
# R_XB 0 would put the acceptor on the halogen, so the floor uses a Poor stand-in inside the band.
_HALOGEN_FLOORS = {("r_xb", 0.0): 0.5}


def _halogen_build(key, value):
    arg = {"r_xb": "r"}.get(key, key)
    return halogen_pair(**{**_HALOGEN_GOOD, arg: value})


@pytest.mark.parametrize(
    ("key", "grade", "low"),
    [(key, grade, low) for key, bands in HALOGEN_TABLE.items() for grade, low, _high in bands],
)
def test_halogen_band_edges(key, grade, low):
    stand_in = _HALOGEN_FLOORS.get((key, low))
    if stand_in is not None or low == 0.0:
        # theta2 of 0 is placeable exactly: B lies on the A-X line.
        m, s, grid, _atoms = _halogen_build(key, low if stand_in is None else stand_in)
        rows = m.detect_halogen(s, grid)
    else:
        m = load_script()
        detect = m.detect_halogen
        _built, rows = rows_at_edge(lambda v: _halogen_build(key, v), detect, key, low)
    assert [r.grade for r in rows] == [grade]
    if stand_in is None:
        assert rows[0].measures[key] == low


def test_halogen_just_past_the_outermost_edges():
    # theta1 is inclusive at 140, so the case sits a hair below it.
    assert _halogen_rows(**{**_HALOGEN_GOOD, "theta1": 140.0 - 1e-6}) == []
    # R_XB above 1.0 is Poor only while X...A is at most 4.0: exactly 4.0 stays, a hair more goes.
    assert [r.grade for r in _halogen_rows(**{**_HALOGEN_GOOD, "d": 4.0})] == ["poor"]
    assert _halogen_rows(**{**_HALOGEN_GOOD, "d": 4.0 + 1e-6}) == []


def test_halogen_angle_bands_include_180():
    (row,) = _halogen_rows(**{**_HALOGEN_GOOD, "theta1": 180.0})
    assert (row.grade, row.measures["theta1"]) == ("good", 180.0)
    (row,) = _halogen_rows(**{**_HALOGEN_GOOD, "theta2": 180.0})
    assert (row.grade, row.measures["theta2"]) == ("poor", 180.0)


# ---------------------------------------------------------------- rings


def benzene(first, center, normal, *, side, resn="PHE", resi="1", chain="A"):
    """Return the six aromatic carbons of a benzene ring (radius 1.39) with Kekule bonds."""
    m = load_script()
    ref = (1.0, 0.0, 0.0) if abs(normal[0]) < 0.9 else (0.0, 1.0, 0.0)
    u = _unit(m, m.cross(normal, ref))
    w = m.cross(normal, u)
    atoms = []
    for k in range(6):
        t = math.radians(60.0 * k)
        point = m.add(center, m.add(m.scale(u, 1.39 * math.cos(t)), m.scale(w, 1.39 * math.sin(t))))
        atoms.append(atom(first + k, "C", point, side=side, name=f"C{k}", resn=resn, resi=resi, chain=chain))
    for k in range(6):
        bond(atoms, k, (k + 1) % 6, 2 if k % 2 == 0 else 1)
    return atoms


def indole(first, *, side, resn="TRP"):
    """Return indole in the xy plane: the benzene ring at the origin and the pyrrole ring on its +x side."""
    m = load_script()
    atoms = benzene(first, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), side=side, resn=resn)
    a, b = atoms[0], atoms[1]
    mid = ((a.coord[0] + b.coord[0]) / 2, (a.coord[1] + b.coord[1]) / 2, 0.0)
    out = _unit(m, mid)
    side_len = 1.39
    apothem = side_len / (2.0 * math.tan(math.radians(36.0)))
    c5 = (mid[0] + out[0] * apothem, mid[1] + out[1] * apothem, 0.0)

    def rotated(p, deg):
        c, s_ = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        x, y = p[0] - c5[0], p[1] - c5[1]
        return (c5[0] + c * x - s_ * y, c5[1] + s_ * x + c * y, 0.0)

    # Rotating a by +/-72 degrees reaches b; the other direction gives the three new vertices.
    sign = 1 if math.dist(rotated(a.coord, 72.0), b.coord) < 1e-6 else -1
    ring = [rotated(a.coord, -sign * 72.0 * k) for k in (1, 2, 3)]
    # Pentagon order a, n7, c6, c5', b: n bonded to a, then two carbons ending at b.
    extra = [
        atom(first + 6, "C", ring[2], side=side, name="C6", resn=resn),
        atom(first + 7, "C", ring[1], side=side, name="C7", resn=resn),
        atom(first + 8, "N", ring[0], side=side, name="N8", resn=resn),
    ]
    atoms += extra
    bond(atoms, 1, 6)
    bond(atoms, 6, 7, 2)
    bond(atoms, 7, 8)
    bond(atoms, 8, 0)
    return atoms


def pi_pair(*, dcc=3.9, offset=1.6, plane=0.0, resn2="PHE"):
    """Build two benzenes: ring 1 at the origin with normal z; ring 2 displaced by ``offset`` along x.

    Ring 2 is tilted about the x axis, so its own offset is never smaller than ``offset`` and the
    smaller of the two directions is exactly ``offset``. Returns module, structure, grid, atoms.
    """
    m = load_script()
    vertical = math.sqrt(dcc * dcc - offset * offset)
    c, s_ = _cs(plane)
    atoms = benzene(0, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), side=1, resn="PHE")
    atoms += benzene(10, (offset, 0.0, vertical), (0.0, s_, c), side=2, resn=resn2, resi="2")
    s = m.Structure(atoms)
    return m, s, m.Grid(s.side(1) + s.side(2)), atoms


def _pi_rows(**kwargs):
    m, s, grid, _atoms = pi_pair(**kwargs)
    return m.detect_pi_pi(s, grid)


def test_pi_pi_criteria_table():
    m = load_script()
    assert m.CRITERIA["pi_pi"] == PI_PI_TABLE


@pytest.mark.parametrize(
    ("kwargs", "grade", "note"),
    [
        # Vertical 3.6 and offset 1.6 give dcc sqrt(3.6^2 + 1.6^2).
        ({"dcc": math.hypot(3.6, 1.6), "offset": 1.6}, "good", ""),
        ({"dcc": 3.9, "offset": 0.5}, "medium", "sandwich"),
        ({"dcc": 4.2, "offset": 1.6}, "medium", ""),
        ({"dcc": 5.0, "offset": 1.6}, "poor", ""),
        ({"dcc": 3.9, "offset": 1.6, "plane": 40.0}, None, ""),
        ({"dcc": 3.4, "offset": 1.6}, "poor", "short"),
    ],
)
def test_pi_pi_parallel_grades(kwargs, grade, note):
    rows = _pi_rows(**kwargs)
    assert [r.grade for r in rows] == ([grade] if grade else [])
    if grade:
        assert rows[0].note == note


@pytest.mark.parametrize(
    ("kwargs", "grade", "note"),
    [
        ({"dcc": 5.0, "offset": 0.0, "plane": 90.0}, "good", ""),
        ({"dcc": 5.4, "offset": 0.0, "plane": 90.0}, "medium", ""),
        ({"dcc": 5.0, "offset": 0.0, "plane": 55.0}, "poor", ""),
        ({"dcc": 5.0, "offset": 2.5, "plane": 90.0}, None, ""),
        ({"dcc": 4.2, "offset": 0.0, "plane": 90.0}, "poor", "short"),
    ],
)
def test_pi_pi_t_shaped_grades(kwargs, grade, note):
    rows = _pi_rows(**kwargs)
    assert [r.grade for r in rows] == ([grade] if grade else [])
    if grade:
        assert rows[0].note == note


def test_pi_pi_row_shape():
    m, s, grid, _atoms = pi_pair(dcc=3.9, offset=1.6, plane=10.0)
    (row,) = m.detect_pi_pi(s, grid)
    assert row.kind == "pi_pi"
    assert row.atoms1 == ("A/PHE 1/ring6",)
    assert row.atoms2 == ("A/PHE 2/ring6",)
    assert isinstance(row.end1, m.Centroid)
    assert isinstance(row.end2, m.Centroid)
    assert (row.end1.label, row.end2.label) == ("A/PHE 1/ring6", "A/PHE 2/ring6")
    assert row.end1.coord == pytest.approx((0.0, 0.0, 0.0), abs=1e-9)
    assert row.measures["dcc"] == pytest.approx(3.9)
    assert row.measures["offset"] == pytest.approx(1.6)
    assert row.measures["plane_angle"] == pytest.approx(10.0)


def test_pi_pi_plane_angle_is_folded():
    # A flipped normal (angle 170 between normals) is the same stack as 10 degrees.
    m, s, grid, _atoms = pi_pair(dcc=3.9, offset=1.6, plane=170.0)
    (row,) = m.detect_pi_pi(s, grid)
    assert row.measures["plane_angle"] == pytest.approx(10.0)
    assert row.grade == "good"


def test_pi_pi_offset_takes_the_smaller_direction():
    # Ring 2 sits straight above ring 1 (offset 0 from ring 1's plane) but ring 2's plane is far
    # from ring 1's centroid projection: T-shaped, the smaller direction counts.
    (row,) = _pi_rows(dcc=5.0, offset=0.0, plane=90.0)
    assert row.measures["offset"] == pytest.approx(0.0, abs=1e-9)


def test_indole_stack_rows_per_ring():
    m = load_script()
    atoms = indole(0, side=1)
    atoms += benzene(20, (1.08, 0.0, 3.7), (0.0, 0.0, 1.0), side=2, resn="PHE", resi="2")
    s = m.Structure(atoms)
    rows = m.detect_pi_pi(s, m.Grid(s.side(1) + s.side(2)))
    assert sorted(r.atoms1[0] for r in rows) == ["A/TRP 1/ring5", "A/TRP 1/ring6"]
    assert {r.atoms2 for r in rows} == {("A/PHE 2/ring6",)}
    assert len(rows) == 2


_PARALLEL_GOOD = {"dcc": 3.8, "offset": 1.6, "plane": 10.0}
_T_GOOD = {"dcc": 4.9, "offset": 1.0, "plane": 80.0}
_PI_KEYS = {
    "parallel_dcc": ("dcc", _PARALLEL_GOOD),
    "parallel_offset": ("offset", _PARALLEL_GOOD),
    "parallel_angle": ("plane", _PARALLEL_GOOD),
    "t_dcc": ("dcc", _T_GOOD),
    "t_offset": ("offset", _T_GOOD),
    "t_angle": ("plane", _T_GOOD),
}
# A centroid distance of 0 would put the rings on top of each other, so the two dcc floors use
# an in-band stand-in (still Poor and short); the offsets and angles at 0 place exactly.
_PI_FLOORS = {("parallel_dcc", 0.0): 3.0, ("t_dcc", 0.0): 4.0}
# No float angle is exactly 60 degrees, nor 120, the supplement the folded angle could reach it
# through, so this edge takes the nearest angle above.
_PI_OFF_FLOAT = {("t_angle", 60.0)}


def _pi_build(key, value):
    arg, good = _PI_KEYS[key]
    return pi_pair(**{**good, arg: value})


def _pi_edge_build(key):
    # No float angle is exactly 20 or 30 degrees, but 160 and 150 are, and the detector folds them
    # to 180 minus themselves exactly; so the parallel angle edges tilt ring 2 by the supplement.
    if key == "parallel_angle":
        return lambda v: _pi_build(key, 180.0 - v)
    return lambda v: _pi_build(key, v)


def _pi_measure(arg):
    def measure(built):
        m, s, _grid, _atoms = built
        r1 = m.aromatic_rings(s, 1)[0]
        r2 = m.aromatic_rings(s, 2)[0]
        v = m.sub(r2.center, r1.center)
        if arg == "dcc":
            return m.norm(v)
        if arg == "offset":
            return m.norm(m.sub(v, m.scale(r1.normal, m.dot(v, r1.normal))))
        folded = m.vector_angle(r1.normal, r2.normal)
        return min(folded, 180.0 - folded)

    return measure


@pytest.mark.parametrize(
    ("key", "grade", "low"),
    [(key, grade, low) for key, bands in PI_PI_TABLE.items() for grade, low, _high in bands],
)
def test_pi_pi_band_edges(key, grade, low):
    arg, _good = _PI_KEYS[key]
    stand_in = _PI_FLOORS.get((key, low))
    measure_key = {"plane": "plane_angle"}.get(arg, arg)
    if stand_in is not None or low == 0.0:
        m, s, grid, _atoms = _pi_build(key, low if stand_in is None else stand_in)
        rows = m.detect_pi_pi(s, grid)
    else:
        m = load_script()
        detect = m.detect_pi_pi
        _built, rows = rows_at_edge(
            _pi_edge_build(key),
            detect,
            measure_key,
            low,
            exact=(key, low) not in _PI_OFF_FLOAT,
            folded=arg == "plane",
        )
    assert [r.grade for r in rows] == [grade]
    if stand_in is None:
        assert rows[0].measures[measure_key] == pytest.approx(low, abs=1e-9)


@pytest.mark.parametrize(
    ("key", "edge"),
    [
        ("parallel_dcc", 5.5),
        ("parallel_offset", 3.5),
        ("parallel_angle", 30.0),
        ("t_dcc", 6.0),
        ("t_offset", 2.0),
    ],
)
def test_pi_pi_just_past_the_outermost_edges(key, edge):
    # Upper edges are exclusive, so the edge value itself is already past. The angle case reaches
    # 30 exactly through its supplement, 150.
    arg, _good = _PI_KEYS[key]
    built = place_edge(
        _pi_edge_build(key), _pi_measure(arg), edge, exact=(key, edge) not in _PI_OFF_FLOAT, folded=arg == "plane"
    )
    assert built[0].detect_pi_pi(built[1], built[2]) == []


def test_pi_pi_t_angle_below_50_is_in_the_gap():
    assert _pi_rows(**{**_T_GOOD, "plane": 50.0 - 1e-6}) == []


def test_pi_pi_perpendicular_includes_90():
    # The folded angle ends at 90, so a perfectly perpendicular pair is Good, not outside the band.
    (row,) = _pi_rows(**{**_T_GOOD, "plane": 90.0})
    assert (row.grade, row.measures["plane_angle"]) == ("good", pytest.approx(90.0))


# ---------------------------------------------------------------- cation-pi


def cation_pair(*, d=3.8, angle=10.0, cation_side=1, group="lys", charge=1):
    """Build a cation above a benzene at the origin: ``d`` from the centroid, ``angle`` off the normal.

    The ring normal is z. ``group`` is ``lys`` (NZ with CE) or ``arg`` (a guanidinium whose
    centroid lies on that point). Returns module, structure, grid, atoms (ring first).
    """
    m = load_script()
    ring_side = 3 - cation_side
    c, s_ = _cs(angle)
    pos = (d * s_, 0.0, d * c)
    atoms = benzene(0, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), side=ring_side, resn="PHE", resi="9")
    if group == "lys":
        nz = atom(20, "N", pos, side=cation_side, name="NZ", resn="LYS", resi="1", charge=charge)
        ce = atom(21, "C", m.add(pos, (0.0, 1.5, 0.0)), side=cation_side, name="CE", resn="LYS", resi="1")
        atoms += [nz, ce]
        bond(atoms, 6, 7)
    else:
        cz = atom(20, "C", pos, side=cation_side, name="CZ", resn="ARG", resi="1")
        near = [
            atom(21, "N", m.add(pos, (1.3, 0.0, 0.0)), side=cation_side, name="NE", resn="ARG", resi="1"),
            atom(22, "N", m.add(pos, (-0.65, 1.1, 0.0)), side=cation_side, name="NH1", resn="ARG", resi="1"),
            atom(
                23,
                "N",
                m.add(pos, (-0.65, -1.1, 0.0)),
                side=cation_side,
                name="NH2",
                resn="ARG",
                resi="1",
                charge=charge,
            ),
        ]
        atoms += [cz, *near]
        for i in (7, 8, 9):
            bond(atoms, 6, i)
    s = m.Structure(atoms)
    return m, s, m.Grid(s.side(1) + s.side(2)), atoms


def _cation_rows(**kwargs):
    m, s, grid, _atoms = cation_pair(**kwargs)
    return m.detect_cation_pi(s, grid)


def test_cation_pi_criteria_table():
    m = load_script()
    assert m.CRITERIA["cation_pi"] == CATION_PI_TABLE


@pytest.mark.parametrize(
    ("kwargs", "grade", "note"),
    [
        ({"d": 3.8, "angle": 10.0}, "good", ""),
        ({"d": 4.6, "angle": 10.0}, "medium", ""),
        ({"d": 3.8, "angle": 30.0}, "medium", ""),
        ({"d": 5.5, "angle": 10.0}, "poor", ""),
        ({"d": 3.8, "angle": 65.0}, None, ""),
        ({"d": 3.2, "angle": 10.0}, "poor", "short"),
    ],
)
def test_cation_pi_grades(kwargs, grade, note):
    rows = _cation_rows(**kwargs)
    assert [r.grade for r in rows] == ([grade] if grade else [])
    if grade:
        assert rows[0].note == note


def test_cation_pi_row_shape():
    m, s, grid, atoms = cation_pair(d=3.8, angle=10.0)
    (row,) = m.detect_cation_pi(s, grid)
    assert row.kind == "cation_pi"
    assert row.atoms1 == (atoms[6].label(),)
    assert row.atoms2 == ("A/PHE 9/ring6",)
    assert row.end1 == atoms[6].key
    assert isinstance(row.end2, m.Centroid)
    assert row.end2.label == "A/PHE 9/ring6"
    assert row.measures["d"] == pytest.approx(3.8)
    assert row.measures["angle"] == pytest.approx(10.0)


def test_cation_pi_ends_follow_side_order():
    m, s, grid, atoms = cation_pair(cation_side=2)
    (row,) = m.detect_cation_pi(s, grid)
    assert row.atoms1 == ("A/PHE 9/ring6",)
    assert row.atoms2 == (atoms[6].label(),)
    assert isinstance(row.end1, m.Centroid)
    assert row.end2 == atoms[6].key


def test_cation_pi_arginine_uses_group_atom_labels_and_central_atom():
    m, s, grid, atoms = cation_pair(group="arg")
    (row,) = m.detect_cation_pi(s, grid)
    assert row.atoms1 == tuple(a.label() for a in sorted(atoms[6:], key=lambda a: a.key))
    assert all("/+" not in label for label in row.atoms1)
    # The guanidinium centroid is the carbon-centred point, so CZ is nearest to it.
    assert row.end1 == atoms[6].key
    assert row.measures["d"] == pytest.approx(3.8, abs=0.1)


def test_cation_pi_anionic_group_is_not_a_cation():
    assert _cation_rows(charge=-1) == []


def test_cation_pi_angle_folds_for_a_cation_below_the_ring():
    (row,) = _cation_rows(d=3.8, angle=170.0)
    assert row.measures["angle"] == pytest.approx(10.0)


_CATION_GOOD = {"d": 3.8, "angle": 10.0}
_CATION_FLOORS = {("d", 0.0): 2.0}


def _cation_measure(key):
    def measure(built):
        m, s, _grid, atoms = built
        ring = m.aromatic_rings(s, 2)[0]
        v = m.sub(atoms[6].coord, ring.center)
        if key == "d":
            return m.norm(v)
        folded = m.vector_angle(ring.normal, v)
        return min(folded, 180.0 - folded)

    return measure


@pytest.mark.parametrize(
    ("key", "grade", "low"),
    [(key, grade, low) for key, bands in CATION_PI_TABLE.items() for grade, low, _high in bands],
)
def test_cation_pi_band_edges(key, grade, low):
    stand_in = _CATION_FLOORS.get((key, low))
    # A cation at distance 0 sits in the ring, so only that floor needs a stand-in; angle 0 is exact.
    if stand_in is not None or low == 0.0:
        m, s, grid, _atoms = cation_pair(**{**_CATION_GOOD, key: low if stand_in is None else stand_in})
        rows = m.detect_cation_pi(s, grid)
    else:
        m = load_script()
        detect = m.detect_cation_pi
        _built, rows = rows_at_edge(lambda v: cation_pair(**{**_CATION_GOOD, key: v}), detect, key, low)
    assert [r.grade for r in rows] == [grade]
    if stand_in is None:
        # The ring normal points away from the cation here, so the folded angle is 180 minus the
        # measured one, which reaches 25 and 40 exactly where a plain angle could not.
        assert rows[0].measures[key] == low


@pytest.mark.parametrize(("key", "edge"), [("d", 6.0), ("angle", 60.0)])
def test_cation_pi_just_past_the_outermost_edges(key, edge):
    built = place_edge(
        lambda v: cation_pair(**{**_CATION_GOOD, key: v}),
        _cation_measure(key),
        edge,
        exact=key != "angle",
        folded=key == "angle",
    )
    assert built[0].detect_cation_pi(built[1], built[2]) == []


# ---------------------------------------------------------------- shared


def test_aromatic_detectors_registered():
    m = load_script()
    assert m.DETECTORS["halogen"] is m.detect_halogen
    assert m.DETECTORS["pi_pi"] is m.detect_pi_pi
    assert m.DETECTORS["cation_pi"] is m.detect_cation_pi


def _charge_scene(charge):
    """A Lys-like NZ over a benzene, plus an Arg-like group facing a carboxylate, at Good geometry."""
    m = load_script()
    atoms = benzene(0, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), side=2, resn="PHE", resi="9")
    atoms.append(atom(20, "N", (0.0, 0.0, 3.8), side=1, name="NZ", resn="LYS", resi="1", charge=charge))
    atoms.append(atom(21, "C", (0.0, 1.5, 3.8), side=1, name="CE", resn="LYS", resi="1"))
    bond(atoms, 6, 7)
    base = (20.0, 0.0, 0.0)
    guan = [
        atom(30, "C", base, side=1, name="CZ", resn="ARG", resi="2"),
        atom(31, "N", m.add(base, (1.3, 0.0, 0.0)), side=1, name="NE", resn="ARG", resi="2"),
        atom(32, "N", m.add(base, (-0.65, 1.1, 0.0)), side=1, name="NH1", resn="ARG", resi="2"),
        atom(33, "N", m.add(base, (-0.65, -1.1, 0.0)), side=1, name="NH2", resn="ARG", resi="2", charge=charge),
    ]
    carb_base = m.add(base, (0.0, 0.0, 2.8))
    carb = [
        atom(40, "C", carb_base, side=2, name="CG", resn="ASP", resi="3"),
        atom(41, "O", m.add(carb_base, (1.1, 0.0, 0.7)), side=2, name="OD1", resn="ASP", resi="3"),
        atom(42, "O", m.add(carb_base, (-1.1, 0.0, 0.7)), side=2, name="OD2", resn="ASP", resi="3", charge=-charge),
    ]
    start = len(atoms)
    atoms += guan + carb
    for i in (1, 2, 3):
        bond(atoms, start, start + i)
    for i in (1, 2):
        bond(atoms, start + 4, start + 4 + i)
    s = m.Structure(atoms)
    return m, s, m.Grid(s.side(1) + s.side(2))


def test_charged_scene_gives_cation_pi_and_salt_bridge():
    # Control for the zero-charge test: the same scene with real charges does report both classes.
    m, s, grid = _charge_scene(1)
    kinds = {r.kind for fn in m.DETECTORS.values() for r in fn(s, grid)}
    assert {"cation_pi", "salt_bridge"} <= kinds


def test_zero_charges_default_detectors():
    m, s, grid = _charge_scene(0)
    kinds = set()
    for fn in m.DETECTORS.values():
        kinds |= {r.kind for r in fn(s, grid)}
    assert not kinds & {"salt_bridge", "cation_pi"}


def _halogen_rows_for(m, atoms):
    s = m.Structure(atoms)
    return m.detect_halogen(s, m.Grid(s.side(1) + s.side(2)))


@pytest.mark.parametrize(("partner", "expected_rows"), [("N", 0), ("C", 1)])
def test_halogen_theta1_partner_must_be_carbon(partner, expected_rows):
    m, _s, _grid, atoms = halogen_pair()
    atoms[1].elem = partner
    assert len(_halogen_rows_for(m, atoms)) == expected_rows


def test_halogen_with_a_carbon_among_other_neighbours_is_graded_on_the_carbon_only():
    m, _s, _grid, atoms = halogen_pair()
    # A non-carbon neighbour at a bad angle must not drag the grade down.
    extra = atom(9, "N", (-1.7, 1.0, 0.0), side=1, name="N9", resn="HAL")
    atoms.append(extra)
    bond(atoms, 0, len(atoms) - 1)
    (row,) = _halogen_rows_for(m, atoms)
    assert row.grade == "good"
    assert row.measures["theta1"] == pytest.approx(170.0)


def test_halogen_acceptor_without_heavy_neighbour_is_skipped():
    m, _s, _grid, atoms = halogen_pair()
    atoms[2].neighbors.clear()
    assert _halogen_rows_for(m, atoms[:3]) == []


def test_halogen_acceptor_with_a_bonded_boron_still_counts():
    m, _s, _grid, atoms = halogen_pair()
    atoms[3].elem = "B"
    assert len(_halogen_rows_for(m, atoms)) == 1


@pytest.mark.parametrize("kwargs", [{}, {"extra_b": 145.0}, {"r": 0.97}, {"theta1": 150.0}])
def test_halogen_rows_always_carry_all_four_measures(kwargs):
    rows = _halogen_rows(**kwargs)
    assert rows
    for row in rows:
        assert {"d", "r_xb", "theta1", "theta2"} <= set(row.measures)


# ---------------------------------------------------------------- alternate locations on group labels


def _with_alt(atoms, letter):
    for a in atoms:
        a.alt = letter
    return atoms


def test_pi_pi_rows_for_two_ring_conformers():
    m = load_script()
    atoms = _with_alt(benzene(0, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), side=1), "A")
    atoms += _with_alt(benzene(10, (0.0, 0.0, 20.0), (0.0, 0.0, 1.0), side=1), "B")
    atoms += benzene(20, (1.6, 0.0, 3.8), (0.0, 0.0, 1.0), side=2, resi="2")
    atoms += benzene(30, (1.6, 0.0, 23.8), (0.0, 0.0, 1.0), side=2, resi="3")
    s = m.Structure(atoms)
    rows = m.detect_pi_pi(s, m.Grid(s.side(1) + s.side(2)))
    assert sorted(r.atoms1[0] for r in rows) == ["A/PHE 1/ring6 (alt A)", "A/PHE 1/ring6 (alt B)"]


@pytest.mark.parametrize(
    ("alts", "suffix"),
    [
        (["A"] * 6, " (alt A)"),
        (["A", "A", "A", "", "", ""], " (alt A)"),
        (["A", "A", "A", "B", "B", "B"], ""),
        ([""] * 6, ""),
    ],
    ids=["all-A", "some-A-rest-blank", "mixed", "none"],
)
def test_ring_label_carries_shared_alternate_location(alts, suffix):
    """The ``none`` case is a guard: a ring without altlocs was never suffixed."""
    m = load_script()
    atoms = benzene(0, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), side=1)
    for a, letter in zip(atoms, alts, strict=True):
        a.alt = letter
    (ring,) = m.aromatic_rings(m.Structure(atoms), 1)
    assert ring.label() == f"A/PHE 1/ring6{suffix}"


@pytest.mark.parametrize(
    ("alts", "suffix"),
    [(["B", "B", "B"], " (alt B)"), (["B", "", "B"], " (alt B)"), (["A", "B", "B"], ""), (["", "", ""], "")],
    ids=["all-B", "some-B-rest-blank", "mixed", "none"],
)
def test_charged_group_label_carries_shared_alternate_location(alts, suffix):
    """The ``none`` case is a guard: a group without altlocs was never suffixed."""
    m = load_script()
    atoms = [
        atom(0, "C", (0, 0, 0), side=1, name="CG", resn="ASP", resi="29", chain="B"),
        atom(1, "O", (1.2, 0.5, 0), side=1, charge=-1, name="OD1", resn="ASP", resi="29", chain="B"),
        atom(2, "O", (-1.2, 0.5, 0), side=1, name="OD2", resn="ASP", resi="29", chain="B"),
    ]
    bond(atoms, 0, 1)
    bond(atoms, 0, 2, 2)
    for a, letter in zip(atoms, alts, strict=True):
        a.alt = letter
    (group,) = m.charged_groups(m.Structure(atoms), 1)
    assert group.label() == f"B/ASP 29/-{suffix}"
