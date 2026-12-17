import math

import pytest

from support.interactions import atom, bond, load_script, rows_at_edge

# The tables of the spec, transcribed band by band (a band is [low, high)).
AROMATIC_HBOND_TABLE = {
    "h_a": (("good", 0.0, 2.5), ("medium", 2.5, 2.7), ("poor", 2.7, 2.8)),
    "cha": (("poor", 90.0, 120.0), ("medium", 120.0, 140.0), ("good", 140.0, 180.0)),
    # The spec grades every band "<=3.7", so the C...A distance only gates the row.
    "c_a": (("good", 0.0, 3.7),),
}
CH_PI_TABLE = {
    "c_cen": (("good", 0.0, 4.0), ("medium", 4.0, 4.3), ("poor", 4.3, 4.5)),
    "ch_cen": (("poor", 120.0, 135.0), ("medium", 135.0, 150.0), ("good", 150.0, 180.0)),
    "proj": (("good", 0.0, 1.2),),
}
CH_PI_HEAVY_TABLE = {
    "c_cen": (("good", 0.0, 4.0), ("medium", 4.0, 4.3), ("poor", 4.3, 4.5)),
    "c_proj": (("good", 0.0, 2.1),),
}
CF_CARBONYL_TABLE = {
    "f_c": (("good", 2.8, 3.2), ("medium", 3.2, 3.5), ("poor", 3.5, 3.7)),
    "f_c_o": (
        ("poor", 60.0, 70.0),
        ("medium", 70.0, 80.0),
        ("good", 80.0, 100.0),
        ("medium", 100.0, 110.0),
        ("poor", 110.0, 120.0),
    ),
}
N_PI_STAR_TABLE = {
    "o_c": (("good", 0.0, 3.2), ("medium", 3.2, 3.4), ("poor", 3.4, 3.5)),
    "o_c_o": (
        ("poor", 79.0, 89.0),
        ("medium", 89.0, 99.0),
        ("good", 99.0, 119.0),
        ("medium", 119.0, 129.0),
        ("poor", 129.0, 139.0),
    ),
}
CH = 1.08  # The C-H length the script uses for virtual hydrogens.


def _cs(deg):
    """Return (cos, sin) of ``deg``, exact at the multiples of 90 so that 0 and 180 are not blurred."""
    exact = {0: (1.0, 0.0), 90: (0.0, 1.0), 180: (-1.0, 0.0), 270: (0.0, -1.0)}
    if deg in exact:
        return exact[deg]
    r = math.radians(deg)
    return math.cos(r), math.sin(r)


def _benzene(first, center, normal, *, side, resn="PHE", kekule=True):
    """Return the six aromatic carbons of a benzene ring (radius 1.39), Kekule bonded unless ``kekule`` is false."""
    m = load_script()
    ref = (1.0, 0.0, 0.0) if abs(normal[0]) < 0.9 else (0.0, 1.0, 0.0)
    u = m.cross(normal, ref)
    u = m.scale(u, 1.0 / m.norm(u))
    w = m.cross(normal, u)
    atoms = []
    for k in range(6):
        t = math.radians(60.0 * k)
        point = m.add(center, m.add(m.scale(u, 1.39 * math.cos(t)), m.scale(w, 1.39 * math.sin(t))))
        atoms.append(atom(first + k, "C", point, side=side, name=f"C{k}", resn=resn))
    for k in range(6):
        bond(atoms, k, (k + 1) % 6, 2 if kekule and k % 2 == 0 else 1)
    return atoms


# ---------------------------------------------------------------- aromatic C-H...O/N


def ch_acceptor(
    *, h_a=2.4, cha=150.0, c_a=None, aromatic=True, placed=False, acceptor_order=2, acceptor_side=2, mode="auto"
):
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
    cos_t, sin_t = _cs(cha)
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


def _arom_rows(**kwargs):
    m, s, grid, _atoms = ch_acceptor(**kwargs)
    return m.detect_aromatic_hbond(s, grid)


def test_aromatic_hbond_criteria_table():
    assert load_script().CRITERIA["aromatic_hbond"] == AROMATIC_HBOND_TABLE


@pytest.mark.parametrize(
    ("kwargs", "grade"),
    [
        ({"h_a": 2.4, "cha": 150.0}, "good"),
        ({"h_a": 2.6, "cha": 150.0}, "medium"),
        # At H...A 2.75 only angles near 140 keep C...A within 3.7.
        ({"h_a": 2.75, "cha": 140.0}, "poor"),
        ({"c_a": 3.8, "cha": 150.0}, None),
        ({"h_a": 2.4, "cha": 130.0}, "medium"),
        ({"h_a": 2.4, "cha": 100.0}, "poor"),
        ({"aromatic": False}, None),
    ],
)
@pytest.mark.parametrize("placed", [True, False], ids=["placed", "virtual"])
def test_aromatic_hbond_grades(kwargs, grade, placed):
    rows = _arom_rows(placed=placed, **kwargs)
    assert [r.grade for r in rows] == ([grade] if grade else [])


def test_aromatic_hbond_virtual_h():
    m, s, grid, atoms = ch_acceptor(placed=False)
    (row,) = m.detect_aromatic_hbond(s, grid)
    assert row.grade == "good"
    assert row.note == "virtual H"
    assert row.end1 == atoms[0].key
    assert row.end2 == atoms[6].key
    assert row.atoms1 == (atoms[0].label(),)
    assert row.atoms2 == (atoms[6].label(),)


def test_aromatic_hbond_placed_h_row_shape():
    m, s, grid, atoms = ch_acceptor(placed=True)
    (row,) = m.detect_aromatic_hbond(s, grid)
    assert row.kind == "aromatic_hbond"
    assert row.note == ""
    assert row.end1 == atoms[8].key
    assert row.atoms1 == (atoms[0].label(), atoms[8].label())
    assert row.measures["h_a"] == pytest.approx(2.4)
    assert row.measures["cha"] == pytest.approx(150.0)
    assert row.measures["c_a"] == pytest.approx(m.dist(atoms[0].coord, atoms[6].coord))


def test_aromatic_hbond_keeps_side_order():
    m, s, grid, atoms = ch_acceptor(placed=True, acceptor_side=1)
    (row,) = m.detect_aromatic_hbond(s, grid)
    assert row.atoms2 == (atoms[0].label(), atoms[8].label())
    assert (row.end1, row.end2) == (atoms[6].key, atoms[8].key)


def test_aromatic_hbond_bond_orders_missing():
    m, s, grid, _atoms = ch_acceptor(acceptor_order=1)
    (row,) = m.detect_aromatic_hbond(s, grid)
    assert "bond orders missing" in row.note
    assert row.note == "virtual H; bond orders missing"


def test_aromatic_hbond_non_aromatic_c_h_is_ignored():
    assert _arom_rows(aromatic=False, placed=True) == []


def test_aromatic_hbond_heavy_mode_uses_virtual_h():
    m, s, grid, _atoms = ch_acceptor(placed=False, mode="heavy")
    assert [r.note for r in m.detect_aromatic_hbond(s, grid)] == ["virtual H"]


def test_aromatic_hbond_heavy_mode_placed_h():
    # hydrogens=heavy trusts no placed H, so the row comes from the virtual H and is drawn from the C.
    m, s, grid, atoms = ch_acceptor(placed=True, mode="heavy")
    (row,) = m.detect_aromatic_hbond(s, grid)
    assert row.note == "virtual H"
    assert row.end1 == atoms[0].key
    assert row.atoms1 == (atoms[0].label(),)


def _arom_build(key, value):
    if key == "h_a":
        return ch_acceptor(h_a=value, cha=150.0)
    return ch_acceptor(h_a=2.4, cha=value)


@pytest.mark.parametrize(
    ("key", "grade", "low"),
    [(key, grade, low) for key, bands in AROMATIC_HBOND_TABLE.items() if key != "c_a" for grade, low, _h in bands],
)
def test_aromatic_hbond_band_edges(key, grade, low):
    if low == 0.0:
        # An H...A of 0 would put the acceptor on the H, so the floor uses a stand-in inside the band.
        m, s, grid, _atoms = _arom_build(key, 1.5)
        rows = m.detect_aromatic_hbond(s, grid)
    else:
        # No float angle is exactly 120 degrees, so that edge takes the nearest angle above it.
        m = load_script()
        _built, rows = rows_at_edge(
            lambda v: _arom_build(key, v), m.detect_aromatic_hbond, key, low, exact=low != 120.0
        )
    assert [r.grade for r in rows] == [grade]


def test_aromatic_hbond_c_a_gate_and_outer_edges():
    # C...A just inside 3.7 is a row, 3.7 and beyond is none.
    assert len(_arom_rows(c_a=3.7 - 1e-6, cha=150.0)) == 1
    assert _arom_rows(c_a=3.7 + 1e-6, cha=150.0) == []
    # H...A reaches 2.8 only with a bent angle (C...A stays below 3.7 there).
    assert [r.grade for r in _arom_rows(h_a=2.8 - 1e-6, cha=100.0)] == ["poor"]
    assert _arom_rows(h_a=2.8 + 1e-6, cha=100.0) == []
    assert _arom_rows(h_a=2.4, cha=90.0 - 1e-6) == []


def test_aromatic_hbond_angle_includes_180():
    (row,) = _arom_rows(h_a=2.4, cha=180.0)
    assert (row.grade, row.measures["cha"]) == ("good", 180.0)


# ---------------------------------------------------------------- CH-pi


def ch_pi_case(*, c_cen=3.8, theta=160.0, proj=0.5, kind="placed", c_proj=1.0, mode="auto", away_h=False):
    """Build a benzene on side 2 (centroid at the origin, normal z) and a C-H donor on side 1 above it.

    ``kind`` is ``placed`` (a C with three side-0 heavy neighbours and a placed H), ``virtual`` (the
    same without the H) or ``methyl`` (a C with one side-0 neighbour, at ``c_proj`` from the axis
    and ``c_cen`` from the centroid; ``away_h`` adds a placed H pointing away from the ring). For the H cases the H
    lies ``proj`` from the axis, the C-H...centroid angle is ``theta`` and the C...centroid distance is
    ``c_cen``. Returns module, structure, grid, atoms ordered ring (6), C, neighbours, H.
    """
    m = load_script()
    ring = _benzene(0, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), side=2)
    atoms = list(ring)
    if kind == "methyl":
        c_xyz = (c_proj, 0.0, math.sqrt(c_cen * c_cen - c_proj * c_proj))
        atoms.append(atom(6, "C", c_xyz, side=1, name="CM", resn="LIG"))
        out = m.scale(c_xyz, 1.0 / m.norm(c_xyz))
        atoms.append(atom(7, "C", m.add(c_xyz, m.scale(out, 1.5)), side=0, name="CN", resn="LIG"))
        bond(atoms, 6, 7)
        if away_h:
            # Pointing away from the ring and a little sideways, so it is not along the C-C bond.
            unit = (out[0] + 0.3, out[1], out[2])
            length = m.norm(unit)
            atoms.append(atom(8, "H", m.add(c_xyz, m.scale(unit, CH / length)), side=1, name="HM", resn="LIG"))
            bond(atoms, 6, 8)
        s = m.Structure(atoms, mode)
        return m, s, m.Grid(s.side(1) + s.side(2)), atoms
    cos_t = _cs(theta)[0]
    # |H|^2 - 2 CH cos(theta) |H| + CH^2 - c_cen^2 = 0 (law of cosines at H, centroid at the origin).
    h_len = CH * cos_t + math.sqrt(CH * CH * cos_t * cos_t - CH * CH + c_cen * c_cen)
    h_xyz = (proj, 0.0, math.sqrt(h_len * h_len - proj * proj))
    to_origin = m.scale(h_xyz, -1.0 / h_len)
    sin_t = math.sin(math.radians(theta))
    # Rotate H->origin by theta about y so that C is on the +z side of H.
    rx = to_origin[0] * cos_t + to_origin[2] * sin_t
    rz = -to_origin[0] * sin_t + to_origin[2] * cos_t
    if rz < to_origin[2] and rz < 0.0:
        rx = to_origin[0] * cos_t - to_origin[2] * sin_t
        rz = to_origin[0] * sin_t + to_origin[2] * cos_t
    c_xyz = (h_xyz[0] + CH * rx, 0.0, h_xyz[2] + CH * rz)
    atoms.append(atom(6, "C", c_xyz, side=1, name="CH", resn="LIG"))
    axis = m.scale(m.sub(h_xyz, c_xyz), 1.0 / CH)
    # Three neighbours at the tetrahedral angle from the C-H axis, round it.
    ref = (0.0, 1.0, 0.0)
    u = m.cross(axis, ref)
    u = m.scale(u, 1.0 / m.norm(u))
    w = m.cross(axis, u)
    cos_a, sin_a = math.cos(math.radians(109.47)), math.sin(math.radians(109.47))
    for k in range(3):
        phi = math.radians(120.0 * k)
        direction = m.add(
            m.scale(axis, cos_a), m.scale(m.add(m.scale(u, math.cos(phi)), m.scale(w, math.sin(phi))), sin_a)
        )
        atoms.append(atom(7 + k, "C", m.add(c_xyz, m.scale(direction, 1.5)), side=0, name=f"N{k}", resn="LIG"))
        bond(atoms, 6, 7 + k)
    if kind == "placed":
        atoms.append(atom(10, "H", h_xyz, side=1, name="HC", resn="LIG"))
        bond(atoms, 6, 10)
    s = m.Structure(atoms, mode)
    return m, s, m.Grid(s.side(1) + s.side(2)), atoms


def _pi_rows(**kwargs):
    m, s, grid, _atoms = ch_pi_case(**kwargs)
    return m.detect_ch_pi(s, grid)


def test_ch_pi_criteria_table():
    m = load_script()
    assert m.CRITERIA["ch_pi"] == CH_PI_TABLE
    assert m.CRITERIA["ch_pi_heavy"] == CH_PI_HEAVY_TABLE


@pytest.mark.parametrize(
    ("kwargs", "grade"),
    [
        ({"c_cen": 3.8, "theta": 160.0, "proj": 0.5}, "good"),
        ({"c_cen": 4.1}, "medium"),
        ({"c_cen": 4.4}, "poor"),
        ({"proj": 1.5}, None),
        ({"theta": 140.0}, "medium"),
        ({"theta": 125.0}, "poor"),
        ({"theta": 110.0}, None),
    ],
)
@pytest.mark.parametrize("kind", ["placed", "virtual"])
def test_ch_pi_grades(kwargs, grade, kind):
    rows = _pi_rows(kind=kind, **kwargs)
    assert [r.grade for r in rows] == ([grade] if grade else [])


def test_ch_pi_placed_row_shape():
    m, s, grid, atoms = ch_pi_case()
    (row,) = m.detect_ch_pi(s, grid)
    assert row.kind == "ch_pi"
    assert row.note == ""
    assert row.end1 == atoms[10].key
    assert isinstance(row.end2, m.Centroid)
    assert row.end2.label == "A/PHE 1/ring6"
    assert row.atoms1 == (atoms[6].label(), atoms[10].label())
    assert row.atoms2 == ("A/PHE 1/ring6",)
    assert row.measures["c_cen"] == pytest.approx(3.8)
    assert row.measures["ch_cen"] == pytest.approx(160.0)
    assert row.measures["proj"] == pytest.approx(0.5)


def test_ch_pi_virtual_h_drawn_from_the_carbon():
    m, s, grid, atoms = ch_pi_case(kind="virtual")
    (row,) = m.detect_ch_pi(s, grid)
    assert row.note == "virtual H"
    assert row.end1 == atoms[6].key
    assert row.atoms1 == (atoms[6].label(),)
    assert row.measures["ch_cen"] == pytest.approx(160.0, abs=0.5)


def test_ch_pi_ring_on_side_one_keeps_side_order():
    m, _s, _grid, atoms = ch_pi_case()
    for a in atoms:
        if a.side in (1, 2):
            a.side = 3 - a.side
    s = m.Structure(atoms)
    (row,) = m.detect_ch_pi(s, m.Grid(s.side(1) + s.side(2)))
    assert isinstance(row.end1, m.Centroid)
    assert row.end2 == atoms[10].key


def test_ch_pi_methyl_heavy():
    rows = _pi_rows(kind="methyl", c_cen=3.8, c_proj=1.0)
    (row,) = rows
    assert row.grade == "good"
    assert row.note == "graded from heavy atoms"
    assert row.measures["c_cen"] == pytest.approx(3.8)
    assert row.measures["c_proj"] == pytest.approx(1.0)
    assert set(row.measures) == {"c_cen", "c_proj"}
    m, s, grid, atoms = ch_pi_case(kind="methyl")
    (row,) = m.detect_ch_pi(s, grid)
    assert row.end1 == atoms[6].key
    assert row.atoms1 == (atoms[6].label(),)
    assert _pi_rows(kind="methyl", c_cen=3.8, c_proj=2.1) == []
    assert [r.grade for r in _pi_rows(kind="methyl", c_cen=4.4, c_proj=1.0)] == ["poor"]
    assert [r.grade for r in _pi_rows(kind="methyl", c_cen=4.1, c_proj=2.0)] == ["medium"]


def test_ch_pi_nitrile_is_not_methyl():
    m, s, grid, atoms = ch_pi_case(kind="methyl")
    (row,) = m.detect_ch_pi(s, grid)
    assert row.note == "graded from heavy atoms"
    # The same geometry with the C-C bond at order 3 and a terminal N: a nitrile carbon.
    atoms[7] = atom(7, "N", atoms[7].coord, side=0, name="NN", resn="LIG")
    atoms[6].neighbors.clear()
    atoms[7].neighbors.clear()
    bond(atoms, 6, 7, order=3)
    nitrile = m.Structure(atoms, "auto")
    assert m.detect_ch_pi(nitrile, m.Grid(nitrile.side(1) + nitrile.side(2))) == []
    assert m.virtual_hydrogens(nitrile, atoms[6]) == []
    heavy = m.Structure(atoms, "heavy")
    assert m.detect_ch_pi(heavy, m.Grid(heavy.side(1) + heavy.side(2))) == []
    assert [r.note for r in _pi_rows(kind="methyl", mode="heavy")] == ["graded from heavy atoms"]


@pytest.mark.parametrize("order", [1, 3], ids=["no-orders", "triple"])
def test_alkyne_ch_gives_a_ch_pi_row(order):
    # A terminal alkyne C(6) 3.5 A above the benzene centroid, its C#C bond (1.20 A) along the ring normal.
    m = load_script()
    atoms = _benzene(0, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), side=2)
    atoms.append(atom(6, "C", (0.0, 0.0, 3.5), side=1, name="C1", resn="LIG"))
    atoms.append(atom(7, "C", (0.0, 0.0, 4.7), side=0, name="C2", resn="LIG"))
    bond(atoms, 6, 7, order)
    s = m.Structure(atoms)
    (row,) = m.detect_ch_pi(s, m.Grid(s.side(1) + s.side(2)))
    assert row.note == "virtual H"
    assert row.end1 == atoms[6].key
    assert row.measures["c_cen"] == pytest.approx(3.5)
    assert row.measures["ch_cen"] == pytest.approx(180.0)
    assert row.measures["proj"] == pytest.approx(0.0, abs=1e-9)


def test_ch_pi_methyl_placed_h_ignored_under_auto():
    # The placed H points away from the ring: its own geometry would give no row.
    (row,) = _pi_rows(kind="methyl", away_h=True, mode="auto")
    assert (row.grade, row.note) == ("good", "graded from heavy atoms")
    assert _pi_rows(kind="methyl", away_h=True, mode="explicit") == []


def test_ch_pi_methyl_without_h_graded_from_heavy_atoms_under_explicit():
    (row,) = _pi_rows(kind="methyl", mode="explicit")
    assert row.note == "graded from heavy atoms"


def test_ch_pi_heavy_mode_placed_h_non_methyl():
    # hydrogens=heavy trusts no placed H, even on a carbon other than a methyl: the virtual H grades it.
    m, s, grid, atoms = ch_pi_case(kind="placed", mode="heavy")
    (row,) = m.detect_ch_pi(s, grid)
    assert row.note == "virtual H"
    assert row.end1 == atoms[6].key
    assert row.atoms1 == (atoms[6].label(),)


def test_ch_pi_ch2_best_h():
    # Both H of a CH2 face the ring: the first bonded grades Medium, the second Good. The row is the Good one.
    m = load_script()
    ring = _benzene(0, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), side=2)
    c = atom(6, "C", (0.0, 0.0, 3.8), side=1, name="CM", resn="LIG")
    tilt = math.radians(30.0)
    tilted = atom(7, "H", (CH * math.sin(tilt), 0.0, 3.8 - CH * math.cos(tilt)), side=1, name="H1", resn="LIG")
    straight = atom(8, "H", (0.0, 0.0, 3.8 - CH), side=1, name="H2", resn="LIG")
    neighbours = [
        atom(9 + k, "C", (-0.9, sign * 0.9, 3.8 + 0.8), side=0, name=f"N{k}", resn="LIG")
        for k, sign in enumerate((1.0, -1.0))
    ]
    atoms = [*ring, c, tilted, straight, *neighbours]
    for i in (7, 8, 9, 10):
        bond(atoms, 6, i)
    s = m.Structure(atoms)
    assert 135.0 < m.angle(c.coord, tilted.coord, (0.0, 0.0, 0.0)) < 150.0
    (row,) = m.detect_ch_pi(s, m.Grid(s.side(1) + s.side(2)))
    assert row.grade == "good"
    assert row.end1 == straight.key
    assert row.atoms1 == (c.label(), straight.label())
    assert row.measures["ch_cen"] == pytest.approx(180.0)


def _pi_edge_build(key, value):
    if key == "c_cen":
        return ch_pi_case(c_cen=value)
    if key == "ch_cen":
        return ch_pi_case(theta=value)
    return ch_pi_case(proj=value)


@pytest.mark.parametrize(
    ("key", "grade", "low"),
    [(key, grade, low) for key, bands in CH_PI_TABLE.items() for grade, low, _h in bands],
)
def test_ch_pi_band_edges(key, grade, low):
    if low == 0.0:
        # A zero distance or projection is placed directly where the construction allows it.
        m, s, grid, _atoms = ch_pi_case(proj=0.0) if key == "proj" else ch_pi_case(c_cen=2.0)
        rows = m.detect_ch_pi(s, grid)
    else:
        # No float angle is exactly 120 degrees, so that edge takes the nearest angle above it.
        m = load_script()
        _built, rows = rows_at_edge(lambda v: _pi_edge_build(key, v), m.detect_ch_pi, key, low, exact=low != 120.0)
    assert [r.grade for r in rows] == [grade]


def test_ch_pi_just_past_the_outer_edges():
    assert [r.grade for r in _pi_rows(c_cen=4.5 - 1e-6)] == ["poor"]
    assert _pi_rows(c_cen=4.5 + 1e-6) == []
    assert [r.grade for r in _pi_rows(proj=1.2 - 1e-6)] == ["good"]
    assert _pi_rows(proj=1.2 + 1e-6) == []
    assert _pi_rows(theta=120.0 - 1e-6) == []
    assert [r.grade for r in _pi_rows(theta=180.0)] == ["good"]


@pytest.mark.parametrize(
    ("key", "grade", "low"),
    [(key, grade, low) for key, bands in CH_PI_HEAVY_TABLE.items() for grade, low, _h in bands],
)
def test_ch_pi_heavy_band_edges(key, grade, low):
    def build(v):
        return ch_pi_case(kind="methyl", c_cen=v, c_proj=1.0) if key == "c_cen" else ch_pi_case(kind="methyl", c_proj=v)

    if low == 0.0:
        m, s, grid, _atoms = build(1.2 if key == "c_cen" else low)
        rows = m.detect_ch_pi(s, grid)
    else:
        _built, rows = rows_at_edge(build, load_script().detect_ch_pi, key, low)
    assert [r.grade for r in rows] == [grade]


# ---------------------------------------------------------------- C-F...C=O


def carbonyl_contact(*, d=3.0, angle=90.0, donor="F", donor_side=1):
    """Build a carbonyl C=O at the origin (O on +x, side 2) and a C-F (or carbonyl O) at ``d`` and ``angle`` from C.

    The donor F is bonded to a side-0 carbon; for ``donor="O"`` the donor is the carbonyl O of a side-0
    carbon. Returns module, structure, grid, atoms ordered C, O, donor, donor's carbon.
    """
    m = load_script()
    c_side = 3 - donor_side
    cos_a, sin_a = _cs(angle)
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


def _cf_rows(**kwargs):
    m, s, grid, _atoms = carbonyl_contact(**kwargs)
    return m.detect_cf_carbonyl(s, grid)


def test_cf_carbonyl_criteria_table():
    assert load_script().CRITERIA["cf_carbonyl"] == CF_CARBONYL_TABLE


@pytest.mark.parametrize(
    ("kwargs", "grade"),
    [
        ({"d": 3.0, "angle": 90.0}, "good"),
        ({"d": 3.3}, "medium"),
        ({"d": 3.6}, "poor"),
        ({"d": 2.6}, None),
        ({"d": 3.0, "angle": 65.0}, "poor"),
        ({"d": 3.0, "angle": 105.0}, "medium"),
        ({"d": 3.0, "angle": 55.0}, None),
        ({"d": 3.8}, None),
    ],
)
def test_cf_carbonyl_grades(kwargs, grade):
    assert [r.grade for r in _cf_rows(**kwargs)] == ([grade] if grade else [])


def test_cf_carbonyl_row_shape_and_sides():
    m, s, grid, atoms = carbonyl_contact()
    (row,) = m.detect_cf_carbonyl(s, grid)
    assert row.kind == "cf_carbonyl"
    assert (row.end1, row.end2) == (atoms[2].key, atoms[0].key)
    assert row.atoms1 == (atoms[2].label(),)
    assert row.atoms2 == (atoms[0].label(),)
    assert row.measures["f_c"] == pytest.approx(3.0)
    assert row.measures["f_c_o"] == pytest.approx(90.0)
    assert row.note == ""
    m, s, grid, atoms = carbonyl_contact(donor_side=2)
    (row,) = m.detect_cf_carbonyl(s, grid)
    assert (row.end1, row.end2) == (atoms[0].key, atoms[2].key)


def test_cf_carbonyl_needs_carbon_bound_fluorine_and_a_carbonyl():
    m, s, grid, atoms = carbonyl_contact()
    atoms[2].neighbors = []
    assert m.detect_cf_carbonyl(s, grid) == []
    m, s, grid, atoms = carbonyl_contact()
    atoms[0].neighbors = [(k, 1) for k, _o in atoms[0].neighbors]
    atoms[1].neighbors = [(k, 1) for k, _o in atoms[1].neighbors]
    assert m.detect_cf_carbonyl(s, grid) == []
    assert _cf_rows(donor="Cl") == []


def _cf_build(key, value):
    return carbonyl_contact(d=value) if key == "f_c" else carbonyl_contact(angle=value)


@pytest.mark.parametrize(
    ("key", "grade", "low"),
    [(key, grade, low) for key, bands in CF_CARBONYL_TABLE.items() for grade, low, _h in bands],
)
def test_cf_carbonyl_band_edges(key, grade, low):
    # No float angle is exactly 60 degrees, so that edge takes the nearest angle above it.
    detect = load_script().detect_cf_carbonyl
    _built, rows = rows_at_edge(lambda v: _cf_build(key, v), detect, key, low, exact=low != 60.0)
    assert [r.grade for r in rows] == [grade]


def test_cf_carbonyl_just_past_the_outer_edges():
    assert [r.grade for r in _cf_rows(d=3.7 - 1e-6)] == ["poor"]
    assert _cf_rows(d=3.7 + 1e-6) == []
    assert _cf_rows(d=2.8 - 1e-6) == []
    assert [r.grade for r in _cf_rows(angle=120.0 - 1e-6)] == ["poor"]
    assert _cf_rows(angle=120.0 + 1e-6) == []
    assert _cf_rows(angle=60.0 - 1e-6) == []


# ---------------------------------------------------------------- n to pi*


def _npi_rows(**kwargs):
    m, s, grid, _atoms = carbonyl_contact(donor="O", **kwargs)
    return m.detect_n_pi_star(s, grid)


def test_n_pi_star_criteria_table():
    assert load_script().CRITERIA["n_pi_star"] == N_PI_STAR_TABLE


@pytest.mark.parametrize(
    ("kwargs", "grade", "short"),
    [
        ({"d": 3.0, "angle": 109.0}, "good", False),
        ({"d": 3.3, "angle": 109.0}, "medium", False),
        ({"d": 3.45, "angle": 109.0}, "poor", False),
        ({"d": 3.0, "angle": 95.0}, "medium", False),
        ({"d": 2.5, "angle": 109.0}, "good", True),
        ({"d": 3.6, "angle": 109.0}, None, False),
        ({"d": 3.0, "angle": 70.0}, None, False),
    ],
)
def test_n_pi_star_grades(kwargs, grade, short):
    rows = _npi_rows(**kwargs)
    assert [r.grade for r in rows] == ([grade] if grade else [])
    if rows:
        assert rows[0].note == ("short (Bartlett outlier range)" if short else "")


def test_n_pi_star_row_shape_and_sides():
    m, s, grid, atoms = carbonyl_contact(donor="O", d=3.0, angle=109.0)
    (row,) = m.detect_n_pi_star(s, grid)
    assert row.kind == "n_pi_star"
    assert (row.end1, row.end2) == (atoms[2].key, atoms[0].key)
    assert row.atoms1 == (atoms[2].label(),)
    assert row.atoms2 == (atoms[0].label(),)
    assert row.measures["o_c"] == pytest.approx(3.0)
    assert row.measures["o_c_o"] == pytest.approx(109.0)
    m, s, grid, atoms = carbonyl_contact(donor="O", d=3.0, angle=109.0, donor_side=2)
    (row,) = m.detect_n_pi_star(s, grid)
    assert (row.end1, row.end2) == (atoms[0].key, atoms[2].key)


def test_n_pi_star_donor_must_be_a_carbonyl_oxygen():
    m, s, grid, atoms = carbonyl_contact(donor="O", d=3.0, angle=109.0)
    atoms[2].neighbors = [(k, 1) for k, _o in atoms[2].neighbors]
    assert m.detect_n_pi_star(s, grid) == []


def test_n_pi_star_short_boundary():
    assert _npi_rows(d=2.6, angle=109.0)[0].note == ""
    assert _npi_rows(d=2.6 - 1e-6, angle=109.0)[0].note == "short (Bartlett outlier range)"


def _npi_build(key, value):
    return (
        carbonyl_contact(donor="O", d=value, angle=109.0)
        if key == "o_c"
        else carbonyl_contact(donor="O", d=3.0, angle=value)
    )


@pytest.mark.parametrize(
    ("key", "grade", "low"),
    [(key, grade, low) for key, bands in N_PI_STAR_TABLE.items() for grade, low, _h in bands],
)
def test_n_pi_star_band_edges(key, grade, low):
    if low == 0.0:
        m, s, grid, _atoms = _npi_build(key, 2.0)
        rows = m.detect_n_pi_star(s, grid)
        expected = "good"
    else:
        _built, rows = rows_at_edge(lambda v: _npi_build(key, v), load_script().detect_n_pi_star, key, low)
        expected = grade
    assert [r.grade for r in rows] == [expected]


def test_n_pi_star_just_past_the_outer_edges():
    assert [r.grade for r in _npi_rows(d=3.5 - 1e-6, angle=109.0)] == ["poor"]
    assert _npi_rows(d=3.5 + 1e-6, angle=109.0) == []
    assert [r.grade for r in _npi_rows(d=3.0, angle=139.0 - 1e-6)] == ["poor"]
    assert _npi_rows(d=3.0, angle=139.0 + 1e-6) == []
    assert _npi_rows(d=3.0, angle=79.0 - 1e-6) == []


def test_detectors_registered_and_valid():
    m = load_script()
    for name in ("aromatic_hbond", "ch_pi", "cf_carbonyl", "n_pi_star"):
        assert name in m.valid_classes()
        assert name in m.DETECTORS


# ------------------------------------- hydrogen-free rings with every bond order 1


@pytest.mark.parametrize("mode", ["auto", "heavy"])
def test_aromatic_hbond_from_order_less_hydrogen_free_ring(mode):
    m = load_script()
    ring = _benzene(0, (0.0, -1.39, 0.0), (0.0, 0.0, 1.0), side=1, resn="LIG", kekule=False)
    # The ring C0 sits at the origin with its radial (virtual) H on +y; the acceptor lies off the ring plane
    # at a C-H...O angle of 150 degrees.
    acceptor = atom(6, "O", (0.0, CH + 2.4 * math.cos(math.radians(30.0)), 1.2), side=2, name="O", resn="ACC")
    carbon = atom(7, "C", (1.0, CH + 3.0, 2.0), side=2, name="CX", resn="ACC")
    atoms = [*ring, acceptor, carbon]
    bond(atoms, 6, 7, 2)
    s = m.Structure(atoms, mode)
    assert m.hydrogen_count(s, ring[0]) == 1
    rows = m.detect_aromatic_hbond(s, m.Grid(s.side(1) + s.side(2)))
    assert [(r.end1, r.end2) for r in rows] == [(ring[0].key, acceptor.key)]
    assert "virtual H" in rows[0].note


@pytest.mark.parametrize("mode", ["auto", "heavy"])
def test_ch_pi_from_order_less_hydrogen_free_ring(mode):
    m = load_script()
    donor = _benzene(0, (0.0, -1.39, 0.0), (0.0, 0.0, 1.0), side=1, resn="LIG", kekule=False)
    # A second ring face-on to the virtual H of C0, which points along +y from the origin.
    target = _benzene(6, (0.0, 3.7, 0.0), (0.0, 1.0, 0.0), side=2)
    s = m.Structure([*donor, *target], mode)
    rows = m.detect_ch_pi(s, m.Grid(s.side(1) + s.side(2)))
    assert donor[0].key in {r.end1 for r in rows}
    assert {r.kind for r in rows} == {"ch_pi"}
