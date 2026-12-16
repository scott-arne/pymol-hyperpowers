import math

import pytest

from support.interactions import atom, bond, load_script

# The tables of the spec, transcribed band by band (a band is [low, high)).
CHALCOGEN_TABLE = {
    "s_a": (("good", 0.0, 3.2), ("medium", 3.2, 3.32), ("poor", 3.32, 3.6)),
    "csa": (("poor", 120.0, 135.0), ("medium", 135.0, 150.0), ("good", 150.0, 180.0)),
}
AMIDE_PI_TABLE = {
    "perp": (("good", 3.2, 3.7), ("medium", 3.7, 4.0), ("poor", 4.0, 4.5)),
    "plane_angle": (("good", 0.0, 20.0), ("medium", 20.0, 30.0)),
    "offset": (("good", 0.0, 1.5), ("medium", 1.5, 2.0), ("poor", 2.0, 3.0)),
}
SULFUR_PI_TABLE = {
    "s_cen": (("good", 3.5, 4.0), ("medium", 4.0, 5.0), ("poor", 5.0, 6.0)),
    "angle": (("good", 0.0, 20.0), ("medium", 20.0, 40.0), ("poor", 40.0, 90.0)),
}
ANION_PI_TABLE = {
    "d": (("good", 0.0, 4.0), ("medium", 4.0, 4.5), ("poor", 4.5, 5.0)),
    # The spec grades every band "<=30", so the angle only gates the row.
    "angle": (("good", 0.0, 30.0),),
}


def _cs(deg):
    """Return (cos, sin) of ``deg``, exact at the multiples of 90 so that 0 and 180 are not blurred."""
    exact = {0: (1.0, 0.0), 90: (0.0, 1.0), 180: (-1.0, 0.0), 270: (0.0, -1.0)}
    if deg in exact:
        return exact[deg]
    r = math.radians(deg)
    return math.cos(r), math.sin(r)


def _nudged(build, measure, edge):
    """Build with the parameter on ``edge``, nudged by tiny steps until the measured value is not below it."""
    target = edge
    for step in range(1, 200):
        built = build(target)
        if measure(built) >= edge:
            return built
        target += step * 1e-13
    raise AssertionError(f"could not place a value on {edge}")


def _ring(elems, *, side, resn, kekule=True, center=(0.0, 0.0, 0.0), radius=1.39, first=100):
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
                center[0] + radius * _cs(360.0 * k / n)[0],
                center[1] + radius * _cs(360.0 * k / n)[1],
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


def _structure(atoms):
    m = load_script()
    s = m.Structure(atoms)
    return m, s, m.Grid(s.side(1) + s.side(2))


# ---------------------------------------------------------------- electron-poor rings


def _poor(atoms):
    m = load_script()
    s = m.Structure(atoms)
    (ring,) = m.perception_rings(s)
    return m.is_electron_poor(s, ring)


def test_is_electron_poor_by_pyridine_n_and_fluorines():
    assert _poor(_ring(["N", "C", "C", "C", "C", "C"], side=2, resn="LIG"))
    assert not _poor(_ring(["C"] * 6, side=2, resn="PHE"))
    # An order-less pyridine counts the same: the N carries no H.
    assert _poor(_ring(["N", "C", "C", "C", "C", "C"], side=2, resn="LIG", kekule=False))
    for count, expected in ((1, False), (2, True)):
        ring = _ring(["C"] * 6, side=2, resn="LIG")
        extra = []
        for k in range(count):
            f = atom(200 + k, "F", (3.0 * (k + 1), 0.0, 0.0), side=2, name=f"F{k}", resn="LIG")
            extra.append(f)
        atoms = [*ring, *extra]
        for k in range(count):
            bond(atoms, k + 1, 6 + k)  # ring carbons 1 and 2
        assert _poor(atoms) is expected


def test_is_electron_poor_excludes_a_pyrrole_type_n():
    # A ring N that carries a third (heavy) neighbour is not pyridine-type.
    atoms = _ring(["N", "C", "C", "C", "C", "C"], side=2, resn="LIG")
    atoms.append(atom(300, "C", (-2.6, 0.0, 0.0), side=2, name="CM", resn="LIG"))
    bond(atoms, 0, 6)
    assert not _poor(atoms)


# ---------------------------------------------------------------- chalcogen


def chalcogen_contact(
    *, d=3.1, csa=160.0, via=1, ring_n="N", s_side=1, acceptor_order=2, acceptor="O", n_substituent=None, n_charge=0
):
    """Build a thiazole S (atom 0) with an acceptor ``d`` from it at C-S...A angle ``csa`` to neighbour ``via``.

    The acceptor leaves the extension of the S-C(via) bond out of the ring plane, so the other C neighbour
    makes the smaller angle. Returns module, structure, grid, atoms ordered ring (S, C, X, C, C), acceptor,
    its carbon.
    """
    m = load_script()
    ring = _ring(["S", "C", ring_n, "C", "C"], side=s_side, resn="LIG", radius=1.25)
    ring[2].formal_charge = n_charge
    s_pos, c_pos = ring[0].coord, ring[via].coord
    u = m.sub(s_pos, c_pos)
    u = m.scale(u, 1.0 / m.norm(u))
    cos_a, sin_a = _cs(180.0 - csa)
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
    return (m, *_structure(atoms)[1:], atoms)


def _chal_rows(**kwargs):
    m, s, grid, _atoms = chalcogen_contact(**kwargs)
    return m.detect_chalcogen(s, grid)


def test_chalcogen_criteria_table():
    assert load_script().CRITERIA["chalcogen"] == CHALCOGEN_TABLE


@pytest.mark.parametrize(
    ("kwargs", "grade"),
    [
        ({"d": 3.1, "csa": 160.0}, "good"),
        ({"d": 3.25, "csa": 160.0}, "medium"),
        ({"d": 3.4, "csa": 160.0}, "poor"),
        ({"d": 3.1, "csa": 115.0}, None),
        ({"d": 3.1, "csa": 140.0}, "medium"),
        ({"d": 3.1, "csa": 125.0}, "poor"),
        ({"d": 3.7, "csa": 160.0}, None),
        # The larger of the two C-S...A angles counts, whichever C it is made with.
        ({"d": 3.1, "csa": 160.0, "via": 4}, "good"),
        ({"d": 3.1, "csa": 160.0, "ring_n": "C"}, None),
    ],
)
def test_chalcogen_grades(kwargs, grade):
    assert [r.grade for r in _chal_rows(**kwargs)] == ([grade] if grade else [])


def test_chalcogen_accepts_an_n_acceptor_and_not_a_carbon():
    assert [r.grade for r in _chal_rows(acceptor="N")] == ["good"]
    assert _chal_rows(acceptor="C") == []


@pytest.mark.parametrize(("substituent", "rows"), [(None, 1), ("H", 0), ("C", 0)])
def test_chalcogen_needs_pyridine_type_n(substituent, rows):
    assert len(_chal_rows(n_substituent=substituent)) == rows


def test_chalcogen_ignores_a_metal_bonded_to_the_ring_n():
    # Explicit LINK/CONECT metal bonds must not count as a covalent neighbour of the azole N.
    assert len(_chal_rows(n_substituent="Zn")) == 1


def test_chalcogen_ignores_a_positively_charged_ring_n():
    # A pyridinium-type N has an implicit H, so it is not pyridine-type even when none is placed.
    assert len(_chal_rows(n_charge=1)) == 0
    assert len(_chal_rows()) == 1


def test_chalcogen_row_shape_and_sides():
    m, s, grid, atoms = chalcogen_contact()
    (row,) = m.detect_chalcogen(s, grid)
    assert row.kind == "chalcogen"
    assert (row.end1, row.end2) == (atoms[0].key, atoms[5].key)
    assert row.atoms1 == (atoms[0].label(),)
    assert row.atoms2 == (atoms[5].label(),)
    assert row.measures["s_a"] == pytest.approx(3.1)
    assert row.measures["csa"] == pytest.approx(160.0)
    assert row.note == ""
    m, s, grid, atoms = chalcogen_contact(s_side=2)
    (row,) = m.detect_chalcogen(s, grid)
    assert (row.end1, row.end2) == (atoms[5].key, atoms[0].key)
    assert row.atoms1 == (atoms[5].label(),)


def test_chalcogen_bond_orders_missing():
    (row,) = _chal_rows(acceptor_order=1)
    assert "bond orders missing" in row.note
    assert _chal_rows()[0].note == ""


def _chal_build(key, value):
    return chalcogen_contact(d=value, csa=160.0) if key == "s_a" else chalcogen_contact(d=3.1, csa=value)


def _chal_measure(key):
    def measure(built):
        m, _s, _grid, atoms = built
        s_atom, acc = atoms[0], atoms[5]
        if key == "s_a":
            return m.dist(s_atom.coord, acc.coord)
        return max(m.angle(atoms[i].coord, s_atom.coord, acc.coord) for i in (1, 4))

    return measure


@pytest.mark.parametrize(
    ("key", "grade", "low"),
    [(key, grade, low) for key, bands in CHALCOGEN_TABLE.items() for grade, low, _h in bands],
)
def test_chalcogen_band_edges(key, grade, low):
    if low == 0.0:
        m, s, grid, _atoms = _chal_build(key, 2.5)
        expected = "good"
    else:
        m, s, grid, _atoms = _nudged(lambda v: _chal_build(key, v), _chal_measure(key), low)
        expected = grade
    assert [r.grade for r in m.detect_chalcogen(s, grid)] == [expected]


def test_chalcogen_just_past_the_outer_edges_and_the_180_inclusion():
    assert [r.grade for r in _chal_rows(d=3.6 - 1e-6)] == ["poor"]
    assert _chal_rows(d=3.6 + 1e-6) == []
    assert [r.grade for r in _chal_rows(csa=120.0 + 1e-6)] == ["poor"]
    assert _chal_rows(csa=120.0 - 1e-6) == []
    assert [r.grade for r in _chal_rows(csa=180.0)] == ["good"]


# ---------------------------------------------------------------- amide-pi


def amide_contact(*, perp=3.5, plane=10.0, offset=1.0, amide_side=1, carbonyl_n=True):
    """Build a Phe ring at the origin (xy plane, side ``3 - amide_side``) and a C(=O)-N amide over it.

    The amide centroid (O, C, N) is ``perp`` above the ring plane and ``offset`` along x; the amide plane
    is tilted ``plane`` degrees about y. Returns module, structure, grid, atoms ordered ring (6), C, O, N, CA.
    """
    m = load_script()
    ring = _ring(["C"] * 6, side=3 - amide_side, resn="PHE")
    cos_t, sin_t = _cs(plane)
    e1, e2 = (cos_t, 0.0, -sin_t), (0.0, 1.0, 0.0)
    plane_pts = {"C": (0.0, 0.0), "O": (1.23, 0.0), "N": (-0.665, 1.152), "CA": (-0.76, -1.316)}
    gx = (plane_pts["C"][0] + plane_pts["O"][0] + plane_pts["N"][0]) / 3.0
    gy = (plane_pts["C"][1] + plane_pts["O"][1] + plane_pts["N"][1]) / 3.0
    target = (offset, 0.0, perp)

    def place(name):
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
    return (m, *_structure(atoms)[1:], atoms)


def _amide_rows(**kwargs):
    m, s, grid, _atoms = amide_contact(**kwargs)
    return m.detect_amide_pi(s, grid)


def test_amide_pi_criteria_table():
    assert load_script().CRITERIA["amide_pi"] == AMIDE_PI_TABLE


@pytest.mark.parametrize(
    ("kwargs", "grade"),
    [
        ({"perp": 3.5, "plane": 10.0, "offset": 1.0}, "good"),
        ({"perp": 3.8}, "medium"),
        ({"offset": 2.5}, "poor"),
        ({"plane": 35.0}, None),
        ({"plane": 25.0}, "medium"),
        ({"perp": 4.2}, "poor"),
        ({"perp": 3.0}, None),
        ({"perp": 4.7}, None),
        ({"offset": 3.2}, None),
        ({"carbonyl_n": False}, None),
    ],
)
def test_amide_pi_grades(kwargs, grade):
    assert [r.grade for r in _amide_rows(**kwargs)] == ([grade] if grade else [])


def test_amide_pi_row_shape_and_sides():
    m, s, grid, atoms = amide_contact()
    (row,) = m.detect_amide_pi(s, grid)
    assert row.kind == "amide_pi"
    assert row.atoms1 == tuple(atoms[i].label() for i in (7, 6, 8))
    assert row.atoms2 == (m.Ring(tuple(atoms[:6]), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)).label(),)
    assert row.measures["perp"] == pytest.approx(3.5)
    assert row.measures["offset"] == pytest.approx(1.0)
    assert row.measures["plane_angle"] == pytest.approx(10.0)
    assert isinstance(row.end1, m.Centroid)
    assert isinstance(row.end2, m.Centroid)
    assert row.end2.coord == pytest.approx((0.0, 0.0, 0.0), abs=1e-9)
    assert row.note == ""
    m, s, grid, atoms = amide_contact(amide_side=2)
    (row,) = m.detect_amide_pi(s, grid)
    assert row.atoms2 == tuple(atoms[i].label() for i in (7, 6, 8))
    assert row.end2.label.endswith("/amide")


def _amide_build(key, value):
    if key == "perp":
        return amide_contact(perp=value)
    if key == "plane_angle":
        return amide_contact(plane=value)
    return amide_contact(offset=value)


def _amide_measure(key):
    def measure(built):
        m, _s, _grid, atoms = built
        ring = m.Structure(atoms)
        (r,) = m.aromatic_rings(ring, atoms[0].side)
        amide_atoms = [atoms[7], atoms[6], atoms[8], atoms[9]]
        center = m.centroid([a.coord for a in amide_atoms[:3]])
        v = m.sub(center, r.center)
        if key == "perp":
            return abs(m.dot(v, r.normal))
        if key == "offset":
            return m.norm(m.sub(v, m.scale(r.normal, m.dot(v, r.normal))))
        n = m.newell_normal([a.coord for a in amide_atoms])
        a = m.vector_angle(n, r.normal)
        return min(a, 180.0 - a)

    return measure


@pytest.mark.parametrize(
    ("key", "grade", "low"),
    [(key, grade, low) for key, bands in AMIDE_PI_TABLE.items() for grade, low, _h in bands],
)
def test_amide_pi_band_edges(key, grade, low):
    m, s, grid, _atoms = _nudged(lambda v: _amide_build(key, v), _amide_measure(key), low)
    assert [r.grade for r in m.detect_amide_pi(s, grid)] == [grade]


def test_amide_pi_just_past_the_outer_edges():
    assert [r.grade for r in _amide_rows(perp=4.5 - 1e-6)] == ["poor"]
    assert _amide_rows(perp=4.5 + 1e-6) == []
    assert _amide_rows(perp=3.2 - 1e-6) == []
    assert [r.grade for r in _amide_rows(plane=30.0 - 1e-6)] == ["medium"]
    assert _amide_rows(plane=30.0 + 1e-6) == []
    assert [r.grade for r in _amide_rows(offset=3.0 - 1e-6)] == ["poor"]
    assert _amide_rows(offset=3.0 + 1e-6) == []


# ---------------------------------------------------------------- sulfur-pi


def sulfur_contact(*, d=3.8, angle=10.0, thioether=False, s_side=1):
    """Build a Phe ring at the origin (normal +z) and a Cys SG (or a Met SD) at ``d`` and ``angle`` from the normal."""
    m = load_script()
    ring = _ring(["C"] * 6, side=3 - s_side, resn="PHE")
    cos_a, sin_a = _cs(angle)
    out = (sin_a, 0.0, cos_a)
    s_pos = m.scale(out, d)
    name = "SD" if thioether else "SG"
    atoms = [
        *ring,
        atom(20, "S", s_pos, side=s_side, name=name, resn="MET" if thioether else "CYS", resi="9"),
        atom(21, "C", m.add(s_pos, m.scale(out, 1.8)), side=s_side, name="CB", resn="CYS", resi="9"),
    ]
    bond(atoms, 6, 7)
    if thioether:
        atoms.append(
            atom(22, "C", m.add(s_pos, m.scale((0.0, 1.0, 0.0), 1.8)), side=s_side, name="CE", resn="MET", resi="9")
        )
        bond(atoms, 6, 8)
    return (m, *_structure(atoms)[1:], atoms)


def _sulfur_rows(**kwargs):
    m, s, grid, _atoms = sulfur_contact(**kwargs)
    return m.detect_sulfur_pi(s, grid)


def test_sulfur_pi_criteria_table():
    assert load_script().CRITERIA["sulfur_pi"] == SULFUR_PI_TABLE


@pytest.mark.parametrize(
    ("kwargs", "grade"),
    [
        ({"d": 3.8, "angle": 10.0}, "good"),
        ({"d": 4.5, "angle": 30.0}, "medium"),
        ({"d": 5.2, "angle": 85.0}, "poor"),
        ({"d": 6.2, "angle": 10.0}, None),
        ({"d": 3.8, "angle": 10.0, "thioether": True}, None),
        ({"d": 5.2, "angle": 90.0}, "poor"),
        ({"d": 3.3, "angle": 10.0}, None),
    ],
)
def test_sulfur_pi_grades(kwargs, grade):
    assert [r.grade for r in _sulfur_rows(**kwargs)] == ([grade] if grade else [])


def test_sulfur_pi_row_shape_and_sides():
    m, s, grid, atoms = sulfur_contact()
    (row,) = m.detect_sulfur_pi(s, grid)
    assert row.kind == "sulfur_pi"
    assert row.end1 == atoms[6].key
    assert isinstance(row.end2, m.Centroid)
    assert row.atoms1 == (atoms[6].label(),)
    assert row.atoms2 == (row.end2.label,)
    assert row.measures["s_cen"] == pytest.approx(3.8)
    assert row.measures["angle"] == pytest.approx(10.0)
    assert row.note == ""
    m, s, grid, atoms = sulfur_contact(s_side=2)
    (row,) = m.detect_sulfur_pi(s, grid)
    assert row.end2 == atoms[6].key
    assert row.atoms2 == (atoms[6].label(),)


def _sulfur_build(key, value):
    return sulfur_contact(d=value, angle=10.0) if key == "s_cen" else sulfur_contact(d=3.8, angle=value)


def _sulfur_measure(key):
    def measure(built):
        m, _s, _grid, atoms = built
        if key == "s_cen":
            return m.norm(atoms[6].coord)
        return m.vector_angle(atoms[6].coord, (0.0, 0.0, 1.0))

    return measure


@pytest.mark.parametrize(
    ("key", "grade", "low"),
    [(key, grade, low) for key, bands in SULFUR_PI_TABLE.items() for grade, low, _h in bands],
)
def test_sulfur_pi_band_edges(key, grade, low):
    m, s, grid, _atoms = _nudged(lambda v: _sulfur_build(key, v), _sulfur_measure(key), low)
    # _sulfur_build holds the other criterion at Good, so only the measured one sets the grade.
    assert [r.grade for r in m.detect_sulfur_pi(s, grid)] == [grade]


def test_sulfur_pi_just_past_the_outer_edges_and_the_90_inclusion():
    assert [r.grade for r in _sulfur_rows(d=6.0 - 1e-6, angle=10.0)] == ["poor"]
    assert _sulfur_rows(d=6.0 + 1e-6, angle=10.0) == []
    assert _sulfur_rows(d=3.5 - 1e-6, angle=10.0) == []
    assert [r.grade for r in _sulfur_rows(d=3.8, angle=90.0)] == ["poor"]


# ---------------------------------------------------------------- anion-pi


def anion_contact(*, d=3.8, angle=20.0, ring_elems=("N", "C", "C", "C", "C", "C"), anion_side=1, charged=True):
    """Build a ring at the origin (normal +z) and a carboxylate whose centroid is ``d`` away at ``angle``.

    Returns module, structure, grid, atoms ordered ring (6), carboxylate C, O (charged), O, CB.
    """
    m = load_script()
    ring = _ring(list(ring_elems), side=3 - anion_side, resn="LIG")
    cos_a, sin_a = _cs(angle)
    t = (d * sin_a, 0.0, d * cos_a)
    parts = [
        ("C", (0.0, 0.7, 0.0), 0),
        ("O", (0.0, -0.35, 1.1), -1 if charged else 0),
        ("O", (0.0, -0.35, -1.1), 0),
    ]
    atoms = [*ring]
    for k, (e, off, chg) in enumerate(parts):
        atoms.append(
            atom(
                20 + k, e, m.add(t, off), side=anion_side, name=("C", "OD1", "OD2")[k], resn="ASP", resi="7", charge=chg
            )
        )
    atoms.append(atom(23, "C", m.add(t, (0.0, 2.2, 0.0)), side=anion_side, name="CB", resn="ASP", resi="7"))
    bond(atoms, 6, 7, 1)
    bond(atoms, 6, 8, 2)
    bond(atoms, 6, 9)
    return (m, *_structure(atoms)[1:], atoms)


def _anion_rows(**kwargs):
    m, s, grid, _atoms = anion_contact(**kwargs)
    return m.detect_anion_pi(s, grid)


def test_anion_pi_criteria_table():
    assert load_script().CRITERIA["anion_pi"] == ANION_PI_TABLE


@pytest.mark.parametrize(
    ("kwargs", "grade"),
    [
        ({"d": 3.8, "angle": 20.0}, "good"),
        ({"d": 4.2}, "medium"),
        ({"d": 4.7}, "poor"),
        ({"d": 3.8, "angle": 35.0}, None),
        ({"d": 5.2}, None),
        ({"ring_elems": ("C",) * 6}, None),
        # A carboxylate with no formal charge has no anionic group, so there is no row and no error.
        ({"charged": False}, None),
    ],
)
def test_anion_pi_grades(kwargs, grade):
    assert [r.grade for r in _anion_rows(**kwargs)] == ([grade] if grade else [])


def test_anion_pi_row_shape_and_sides():
    m, s, grid, atoms = anion_contact()
    (row,) = m.detect_anion_pi(s, grid)
    assert row.kind == "anion_pi"
    assert row.atoms1 == tuple(atoms[i].label() for i in (6, 7, 8))
    assert isinstance(row.end2, m.Centroid)
    assert row.atoms2 == (row.end2.label,)
    # The carbon sits at the centroid's own offset, so the oxygens are farther than the carbon.
    assert row.end1 == atoms[6].key
    assert row.measures["d"] == pytest.approx(3.8)
    assert row.measures["angle"] == pytest.approx(20.0)
    m, s, grid, atoms = anion_contact(anion_side=2)
    (row,) = m.detect_anion_pi(s, grid)
    assert row.end2 == atoms[6].key
    assert isinstance(row.end1, m.Centroid)


def test_anion_pi_over_a_difluorobenzene_and_an_orderless_pyridine():
    m, _s, _grid, atoms = anion_contact(ring_elems=("C",) * 6)
    for k, i in enumerate((1, 2)):
        f = atom(60 + k, "F", (3.0 + k, 3.0, 0.0), side=2, name=f"F{k}", resn="LIG")
        atoms.append(f)
        bond(atoms, i, len(atoms) - 1)
    s = m.Structure(atoms)
    assert [r.grade for r in m.detect_anion_pi(s, m.Grid(s.side(1) + s.side(2)))] == ["good"]
    m, _s, _grid, atoms = anion_contact()
    for a in atoms[:6]:
        a.neighbors = [(k, 1) for k, _o in a.neighbors]
    s = m.Structure(atoms)
    assert [r.grade for r in m.detect_anion_pi(s, m.Grid(s.side(1) + s.side(2)))] == ["good"]


def _anion_build(key, value):
    return anion_contact(d=value, angle=10.0) if key == "d" else anion_contact(d=3.0, angle=value)


def _anion_measure(key):
    def measure(built):
        m, _s, _grid, atoms = built
        center = m.centroid([atoms[i].coord for i in (6, 7, 8)])
        if key == "d":
            return m.norm(center)
        return m.vector_angle(center, (0.0, 0.0, 1.0))

    return measure


@pytest.mark.parametrize(
    ("key", "grade", "low"),
    [(key, grade, low) for key, bands in ANION_PI_TABLE.items() for grade, low, _h in bands],
)
def test_anion_pi_band_edges(key, grade, low):
    if low == 0.0 and key == "d":
        m, s, grid, _atoms = _anion_build(key, 2.0)
        expected = "good"
    else:
        m, s, grid, _atoms = _nudged(lambda v: _anion_build(key, v), _anion_measure(key), low)
        expected = grade
    assert [r.grade for r in m.detect_anion_pi(s, grid)] == [expected]


def test_anion_pi_just_past_the_outer_edges():
    assert [r.grade for r in _anion_rows(d=5.0 - 1e-6, angle=10.0)] == ["poor"]
    assert _anion_rows(d=5.0 + 1e-6, angle=10.0) == []
    assert [r.grade for r in _anion_rows(d=3.0, angle=30.0 - 1e-6)] == ["good"]
    assert _anion_rows(d=3.0, angle=30.0 + 1e-6) == []


def test_detectors_registered_and_valid():
    m = load_script()
    for name in ("chalcogen", "amide_pi", "sulfur_pi", "anion_pi"):
        assert name in m.valid_classes()
        assert name in m.DETECTORS
