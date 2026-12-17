import math

import pytest
from test_interactions_aromatic import halogen_pair
from test_interactions_hydrogens import _two_hydroxyls
from test_interactions_metal import _site
from test_interactions_polar import _salt_edge_structure
from test_interactions_sigma_pi import chalcogen_contact
from test_interactions_weak import carbonyl_contact, ch_acceptor

from support.interactions import atom, bond, load_script

# The spec's water-bridge table (leg distance) and PLIP's theta gate, band by band.
WATER_BRIDGE_TABLE = {
    "leg": (("medium", 2.5, 2.6), ("good", 2.6, 3.0), ("medium", 3.0, 3.3), ("poor", 3.3, 4.1)),
    "theta": (("good", 100.0, 180.0),),
}
CLASH_TABLE = {"ratio": (("ugly", 0.0, 0.75), ("bad", 0.75, 0.89))}


def _grid(m, s):
    return m.Grid(s.side(1) + s.side(2) + s.side(3))


def _water():
    return atom(1, "O", (0.0, 0.0, 0.0), side=3, name="O", resn="HOH", resi="900", water=True)


def _carbonyl(first, d, side, sign):
    """Return a carbonyl C=O whose O is ``d`` from the water at the origin, along ``sign`` times x."""
    o = atom(first, "O", (sign * d, 0.0, 0.0), side=side, name="O", resn=f"AC{side}", resi=str(side))
    c = atom(first + 1, "C", (sign * (d + 1.23), 0.0, 0.0), side=side, name="C", resn=f"AC{side}", resi=str(side))
    atoms = [o, c]
    bond(atoms, 0, 1, 2)
    return atoms


def _h_for_theta(m, o_pos, theta):
    """Return an H 1 A from an O at ``o_pos`` whose O-H...Ow angle (Ow at the origin) is ``theta``.

    The angle falls as the H turns away from the water. The bisection keeps the end of its bracket
    whose angle is not below ``theta``, so rounding never takes a case on the edge below it.
    """
    toward = m.scale(o_pos, -1.0 / m.norm(o_pos))

    def turned(phi):
        r = math.radians(phi)
        return m.add(o_pos, (toward[0] * math.cos(r), math.sin(r), 0.0))

    low, high = 0.0, 180.0
    for _ in range(80):
        phi = (low + high) / 2
        if m.angle(o_pos, turned(phi), (0.0, 0.0, 0.0)) >= theta:
            low = phi
        else:
            high = phi
    return turned(low)


def _hydroxyl(m, first, d, theta, *, side, sign):
    """Return a Ser-like hydroxyl with a placed H whose D-H...Ow is ``theta``; the O is ``d`` from the water."""
    o_pos = (sign * d, 0.0, 0.0)
    o = atom(first, "O", o_pos, side=side, name="OG", resn="SER", resi=str(side), protein=True)
    c = atom(first + 1, "C", (sign * (d + 1.4), 0.0, 0.0), side=side, name="CB", resn="SER", resi=str(side))
    h = atom(first + 2, "H", _h_for_theta(m, o_pos, theta), side=side, name="HG", resn="SER", resi=str(side))
    atoms = [o, c, h]
    bond(atoms, 0, 1)
    bond(atoms, 0, 2)
    return atoms


def _bridge(m, atoms, mode="auto"):
    s = m.Structure(atoms, mode)
    return m.detect_water_bridge(s, _grid(m, s))


def test_water_bridge_criteria_table():
    assert load_script().CRITERIA["water_bridge"] == WATER_BRIDGE_TABLE


def test_clash_criteria_table():
    assert load_script().CRITERIA["clash"] == CLASH_TABLE


@pytest.mark.parametrize(
    ("d1", "d2", "expected"),
    [
        (2.8, 2.9, "good"),
        (2.8, 3.1, "medium"),
        (2.8, 3.6, "poor"),
        (4.2, 2.8, None),
        (2.8, 4.2, None),
    ],
)
def test_water_bridge_grades(d1, d2, expected):
    m = load_script()
    rows = _bridge(m, [_water(), *_carbonyl(10, d1, 1, 1), *_carbonyl(20, d2, 2, -1)])
    assert [r.grade for r in rows] == ([expected] if expected else [])
    if expected:
        row = rows[0]
        assert row.kind == "water_bridge"
        assert row.measures == {"leg1": pytest.approx(d1), "leg2": pytest.approx(d2)}
        assert row.side3 == (("m", 1),)
        assert (row.end1, row.end2) == (("m", 10), ("m", 20))


def test_water_bridge_donor_leg_needs_theta():
    m = load_script()
    atoms = [_water(), *_hydroxyl(m, 10, 2.8, 95.0, side=1, sign=1), *_carbonyl(20, 2.8, 2, -1)]
    assert _bridge(m, atoms, "explicit") == []
    atoms = [_water(), *_hydroxyl(m, 10, 2.8, 105.0, side=1, sign=1), *_carbonyl(20, 2.8, 2, -1)]
    rows = _bridge(m, atoms, "explicit")
    assert [r.grade for r in rows] == ["good"]
    assert rows[0].measures["theta1"] == pytest.approx(105.0, abs=0.01)
    assert rows[0].end1 == ("m", 12)


def test_bridge_heavy_end_of_placed_h_leg():
    # With heavy=1 a leg graded from a placed H is drawn from the donor heavy atom; the H stays a participant.
    m = load_script()
    atoms = [_water(), *_hydroxyl(m, 10, 2.8, 105.0, side=1, sign=1), *_carbonyl(20, 2.8, 2, -1)]
    s = m.Structure(atoms, "explicit")
    (row,) = m.detect_water_bridge(s, _grid(m, s), heavy=True)
    assert row.end1 == ("m", 10)
    assert row.atoms1 == (atoms[1].label(), atoms[3].label())
    assert row.measures["theta1"] == pytest.approx(105.0, abs=0.01)


def test_water_bridge_picks_best_hydrogen():
    m = load_script()
    nz_pos = (2.9, 0.0, 0.0)
    nz = atom(10, "N", nz_pos, side=1, name="NZ", resn="LYS", resi="1", charge=1, protein=True)
    ce = atom(11, "C", (4.3, 0.0, 0.0), side=1, name="CE", resn="LYS", resi="1", protein=True)
    hydrogens = []
    for i, (theta, azimuth) in enumerate([(65.0, 0.0), (170.0, 120.0), (60.0, 240.0)]):
        flat = _h_for_theta(m, nz_pos, theta)
        v = m.sub(flat, nz_pos)
        r = math.radians(azimuth)
        # Turn the H about the N...Ow axis; that keeps its angle to the water.
        h = m.add(nz_pos, (v[0], v[1] * math.cos(r), v[1] * math.sin(r)))
        hydrogens.append(atom(12 + i, "H", h, side=1, name=f"HZ{i + 1}", resn="LYS", resi="1"))
    atoms = [nz, ce, *hydrogens]
    bond(atoms, 0, 1)
    for i in range(3):
        bond(atoms, 0, 2 + i)
    rows = _bridge(m, [_water(), *atoms, *_carbonyl(20, 2.8, 2, -1)], "explicit")
    assert len(rows) == 1
    assert rows[0].measures["theta1"] == pytest.approx(170.0, abs=0.01)
    assert rows[0].end1 == ("m", 13)
    assert rows[0].atoms1 == (nz.label(), hydrogens[1].label())


def test_water_bridge_needs_side3_water():
    m = load_script()
    water = _water()
    water.side = 1
    rows = _bridge(m, [water, *_carbonyl(10, 2.8, 1, 1), *_carbonyl(20, 2.8, 2, -1)])
    assert rows == []


def _backbone_n(m):
    """Return a backbone N with no H whose virtual H points along +x, and the N key."""
    n = atom(10, "N", (0.0, 0.0, 0.0), side=1, name="N", resn="ALA", resi="5", protein=True)
    c = atom(11, "C", (-0.7, 1.2, 0.0), side=0, name="C", resn="ALA", resi="5", protein=True)
    o = atom(12, "O", (-1.5, 2.2, 0.0), side=0, name="O", resn="ALA", resi="5", protein=True)
    ca = atom(13, "C", (-0.7, -1.2, 0.0), side=0, name="CA", resn="ALA", resi="5", protein=True)
    atoms = [n, c, o, ca]
    bond(atoms, 0, 1)
    bond(atoms, 1, 2, 2)
    bond(atoms, 0, 3)
    return atoms


def test_water_bridge_virtual_and_rotatable_legs():
    m = load_script()
    n_atoms = _backbone_n(m)
    water = atom(1, "O", (2.9, 0.0, 0.0), side=3, name="O", resn="HOH", resi="900", water=True)
    acceptor = [
        atom(20, "O", (5.7, 0.0, 0.0), side=2, name="O", resn="AC2", resi="2"),
        atom(21, "C", (6.93, 0.0, 0.0), side=2, name="C", resn="AC2", resi="2"),
    ]
    bond(acceptor, 0, 1, 2)
    s = m.Structure([water, *n_atoms, *acceptor])
    rows = m.detect_water_bridge(s, _grid(m, s))
    assert len(rows) == 1
    assert rows[0].note == "virtual H"
    assert rows[0].measures["theta1"] == pytest.approx(180.0, abs=0.01)
    assert rows[0].end1 == ("m", 10)
    assert rows[0].atoms1 == ("A/ALA 5/N",)

    hydroxyl = [_water(), *_hydroxyl(m, 10, 2.8, 60.0, side=1, sign=1), *_carbonyl(20, 2.8, 2, -1)]
    rows = _bridge(m, hydroxyl, "auto")
    assert [r.grade for r in rows] == ["good"]
    assert "theta1" not in rows[0].measures
    assert rows[0].end1 == ("m", 10)
    assert rows[0].note == ""
    assert _bridge(m, hydroxyl, "explicit") == []


@pytest.mark.parametrize("mode", ["auto", "heavy"])
@pytest.mark.parametrize(("phi", "rows"), [(0.0, 1), (70.0, 0)])
def test_bridge_theta_gate_on_virtual_h_leg(mode, phi, rows):
    # The water sits 2.9 A from the backbone N, phi degrees off its virtual H; at 70 degrees the
    # N-H...Ow angle is near 90, below the gate, though the distance alone would grade Good.
    m = load_script()
    direction = (math.cos(math.radians(phi)), math.sin(math.radians(phi)), 0.0)
    water = atom(1, "O", m.scale(direction, 2.9), side=3, name="O", resn="HOH", resi="900", water=True)
    acceptor = [
        atom(20, "O", m.scale(direction, 5.7), side=2, name="O", resn="AC2", resi="2"),
        atom(21, "C", m.scale(direction, 6.93), side=2, name="C", resn="AC2", resi="2"),
    ]
    bond(acceptor, 0, 1, 2)
    n_atoms = _backbone_n(m)
    s = m.Structure([water, *n_atoms, *acceptor], mode)
    theta = m.angle(n_atoms[0].coord, m.virtual_hydrogens(s, n_atoms[0])[0], water.coord)
    assert (theta >= 100.0) == (rows == 1)
    found = m.detect_water_bridge(s, _grid(m, s))
    assert len(found) == rows
    if found:
        assert found[0].note == "virtual H"


def test_water_bridge_virtual_note_once():
    m = load_script()
    # Two backbone N legs facing one water, from the two sides: the note carries one "virtual H".
    left = _backbone_n(m)
    right = [
        atom(20 + i, a.elem, (5.8 - a.coord[0], a.coord[1], 0.0), side=2 if i == 0 else 0, name=a.name, resn="ALA")
        for i, a in enumerate(left)
    ]
    for a in right:
        a.resi = "6"
    bond(right, 0, 1)
    bond(right, 1, 2, 2)
    bond(right, 0, 3)
    water = atom(1, "O", (2.9, 0.0, 0.0), side=3, name="O", resn="HOH", resi="900", water=True)
    s = m.Structure([water, *left, *right])
    rows = m.detect_water_bridge(s, _grid(m, s))
    assert [r.note for r in rows] == ["virtual H"]
    assert {"theta1", "theta2"} <= set(rows[0].measures)


def test_water_bridge_tautomer_unknown():
    m = load_script()
    radius = 1.15
    center = (-(2.8 + radius), 0.0, 0.0)
    elems = ["N", "C", "N", "C", "C"]
    ring = [
        atom(
            10 + i,
            e,
            (center[0] + radius * math.cos(2 * math.pi * i / 5), radius * math.sin(2 * math.pi * i / 5), 0.0),
            side=1,
            name=f"R{i}",
            resn="HIS",
            resi="1",
            protein=True,
        )
        for i, e in enumerate(elems)
    ]
    for i, order in enumerate([2, 1, 1, 2, 1]):
        bond(ring, i, (i + 1) % 5, order)
    rows = _bridge(m, [_water(), *ring, *_carbonyl(20, 2.8, 2, 1)])
    assert len(rows) == 1
    assert "tautomer unknown" in rows[0].note.split("; ")


@pytest.mark.parametrize(
    ("d", "expected"),
    [
        (2.5, "medium"),
        (2.6, "good"),
        (3.0, "medium"),
        (3.3, "poor"),
        (4.1, None),
        (2.4999, None),
    ],
)
def test_water_bridge_band_edges(d, expected):
    m = load_script()
    # The other leg stays Good; the bridge takes the worse of the two.
    rows = _bridge(m, [_water(), *_carbonyl(10, d, 1, 1), *_carbonyl(20, 2.8, 2, -1)])
    assert [r.grade for r in rows] == ([expected] if expected else [])


@pytest.mark.parametrize(("theta", "expected"), [(100.0, "good"), (180.0, "good"), (99.9, None)])
def test_water_bridge_theta_edges(theta, expected):
    m = load_script()
    atoms = [_water(), *_hydroxyl(m, 10, 2.8, theta, side=1, sign=1), *_carbonyl(20, 2.8, 2, -1)]
    rows = _bridge(m, atoms, "explicit")
    assert [r.grade for r in rows] == ([expected] if expected else [])


@pytest.mark.parametrize("d", [2.8, 2.9])
def test_h_for_theta_at_exactly_100(d):
    # At 2.9 A the last bisection midpoint measures a hair under 100; the helper must not return it.
    m = load_script()
    o_pos = (d, 0.0, 0.0)
    h = _h_for_theta(m, o_pos, 100.0)
    theta = m.angle(o_pos, h, (0.0, 0.0, 0.0))
    assert theta == pytest.approx(100.0, abs=1e-9)
    assert theta >= 100.0
    atoms = [_water(), *_hydroxyl(m, 10, d, 100.0, side=1, sign=1), *_carbonyl(20, 2.8, 2, -1)]
    rows = _bridge(m, atoms, "explicit")
    assert [r.grade for r in rows] == ["good"]
    assert rows[0].measures["theta1"] == theta


def _pair(m, ratio, *, hydrogen_mode="auto", vdw=2.0):
    a = atom(1, "C", (0.0, 0.0, 0.0), side=1, name="CA", resn="LG1", resi="1")
    b = atom(2, "C", (2 * vdw * ratio, 0.0, 0.0), side=2, name="CB", resn="LG2", resi="2")
    a.vdw = b.vdw = vdw
    s = m.Structure([a, b], hydrogen_mode)
    return m.detect_clash(s, m.Grid(s.atoms))


def test_clash_grades():
    m = load_script()
    assert [row.grade for row in _pair(m, 0.70, vdw=1.7)] == ["ugly"]
    assert [row.grade for row in _pair(m, 0.80, vdw=1.7)] == ["bad"]
    assert _pair(m, 0.95, vdw=1.7) == []
    row = _pair(m, 0.80, vdw=1.7)[0]
    assert row.measures == {"d": pytest.approx(2.72), "ratio": pytest.approx(0.80)}
    assert (row.end1, row.end2) == (("m", 1), ("m", 2))


@pytest.mark.parametrize(
    ("ratio", "expected"),
    [(0.0, "ugly"), (0.5, "ugly"), (0.75, "bad"), (0.80, "bad"), (0.89, None), (0.95, None)],
)
def test_clash_band_edges(ratio, expected):
    m = load_script()
    rows = _pair(m, ratio)
    assert [r.grade for r in rows] == ([expected] if expected else [])


def test_clash_rotatable_h_mode():
    m = load_script()

    def hydroxyl(with_h):
        o = atom(1, "O", (-0.96, 0.0, 0.0), side=1, name="OG", resn="SER", resi="1", protein=True)
        c = atom(2, "C", (-2.36, 0.0, 0.0), side=1, name="CB", resn="SER", resi="1")
        other = atom(4, "C", (2.32, 0.0, 0.0), side=2, name="CX", resn="LG2", resi="2")
        atoms = [o, c, other]
        if with_h:
            h = atom(3, "H", (0.0, 0.0, 0.0), side=1, name="HG", resn="SER", resi="1")
            h.vdw = 1.2
            atoms.append(h)
        bond(atoms, 0, 1)
        if with_h:
            bond(atoms, 0, 3)
        return atoms

    def rows(mode, with_h=True):
        s = m.Structure(hydroxyl(with_h), mode)
        return m.detect_clash(s, m.Grid(s.atoms))

    assert rows("auto") == []
    explicit = rows("explicit")
    assert [(r.grade, r.end1) for r in explicit] == [("bad", ("m", 3))]
    assert explicit[0].measures["ratio"] == pytest.approx(0.8, abs=0.001)
    assert rows("heavy", with_h=False) == []


def test_clash_excludes_hbond_and_bonded():
    m = load_script()
    acceptor = [
        atom(1, "O", (0.0, 0.0, 0.0), side=2, name="O", resn="AC2", resi="2"),
        atom(2, "C", (-1.23 * math.cos(math.radians(60)), 1.23 * math.sin(math.radians(60)), 0.0), side=2, name="C"),
    ]
    acceptor[1].resn, acceptor[1].resi = "AC2", "2"
    bond(acceptor, 0, 1, 2)
    h = atom(3, "H", (2.18, 0.0, 0.0), side=1, name="HG", resn="SER", resi="1")
    d = atom(4, "O", (3.14, 0.1, 0.0), side=1, name="OG", resn="SER", resi="1")
    cb = atom(5, "C", (3.8, 1.3, 0.0), side=1, name="CB", resn="SER", resi="1")
    h.vdw = 1.2
    donor = [h, d, cb]
    bond(donor, 0, 1)
    bond(donor, 1, 2)
    s = m.Structure([*acceptor, *donor], "explicit")
    grid = m.Grid(s.atoms)
    assert m.detect_hbond(s, grid), "the pair must be an H-bond for the exclusion to matter"
    ratio = m.dist(h.coord, acceptor[0].coord) / (h.vdw + acceptor[0].vdw)
    assert 0.75 < ratio < 0.89
    assert m.detect_clash(s, grid) == []


def _close_pair(alt1, alt2):
    a = atom(1, "C", (0.0, 0.0, 0.0), side=1, name="CA", resn="MET", resi="70", alt=alt1)
    b = atom(2, "C", (2.4, 0.0, 0.0), side=2, name="CB", resn="LIG", resi="1", alt=alt2)
    return [a, b]


@pytest.mark.parametrize(
    ("alt1", "alt2", "rows"),
    [("A", "B", 0), ("A", "A", 1), ("A", "", 1), ("", "", 1)],
    ids=["different", "same", "one-blank", "none"],
)
def test_clash_skips_different_alternate_locations(alt1, alt2, rows):
    m = load_script()
    s = m.Structure(_close_pair(alt1, alt2))
    assert len(m.detect_clash(s, m.Grid(s.atoms))) == rows


def test_label_names_the_alternate_location():
    plain = atom(1, "S", (0.0, 0.0, 0.0), side=1, name="SD", resn="MET", resi="70", chain="B")
    alternate = atom(2, "S", (0.0, 0.0, 0.0), side=1, name="SD", resn="MET", resi="70", chain="B", alt="A")
    assert plain.label() == "B/MET 70/SD"
    assert alternate.label() == "B/MET 70/SD (alt A)"


def test_clash_excludes_within_three_bonds_only():
    m = load_script()
    coords = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 1, 1)]
    sides = [1, 1, 2, 2, 2]
    atoms = [atom(i + 1, "C", c, side=sd, name=f"C{i}") for i, (c, sd) in enumerate(zip(coords, sides, strict=True))]
    for i in range(4):
        bond(atoms, i, i + 1)
    s = m.Structure(atoms)
    rows = m.detect_clash(s, m.Grid(s.atoms))
    # Atoms 1 and 5 are four bonds apart; every other cross pair is within three.
    assert [(r.end1, r.end2) for r in rows] == [(("m", 1), ("m", 5))]


def test_clash_bond_graph_includes_context_atoms():
    m = load_script()
    atoms = [
        atom(1, "C", (0, 0, 0), side=1, name="C1"),
        atom(2, "C", (1.0, 0, 0), side=0, name="C2"),
        atom(3, "C", (2.0, 0, 0), side=2, name="C3"),
    ]
    bond(atoms, 0, 1)
    bond(atoms, 1, 2)
    s = m.Structure(atoms)
    assert m.detect_clash(s, m.Grid(s.side(1) + s.side(2))) == []


def _ratio(m, a, b):
    return m.dist(a.coord, b.coord) / (a.vdw + b.vdw)


def test_clash_excludes_halogen_bond():
    # The 3EQC case: C-I...O=C at 3.11 A and 177 degrees is a Good halogen bond that is also inside 0.89 of the vdW sum.
    m, s, grid, atoms = halogen_pair(halogen="I", d=3.11, theta1=177.0)
    atoms[0].vdw, atoms[2].vdw = 1.98, 1.52  # PyMOL's radii; the builder's default is 1.7 for every atom
    (halogen,) = m.detect_halogen(s, grid)
    assert halogen.grade == "good"
    assert _ratio(m, atoms[0], atoms[2]) < 0.89
    assert [r.kind for r in m.detect_clash(s, grid)] == []


def test_clash_excludes_metal_coordination():
    m, s, grid, atoms = _site("ZN", "his", 2.03)
    (metal,) = m.detect_metal(s, grid)
    assert metal.grade == "good"
    assert _ratio(m, atoms[0], atoms[1]) < 0.89
    assert (metal.end1, metal.end2) == (atoms[0].key, atoms[1].key)
    # Only the metal and the donor are excluded; the donor's ring neighbours are other pairs.
    pairs = {frozenset((r.end1, r.end2)) for r in m.detect_clash(s, grid)}
    assert frozenset((atoms[0].key, atoms[1].key)) not in pairs


def test_clash_excludes_chalcogen_bond():
    m, s, grid, atoms = chalcogen_contact(d=2.9)
    atoms[0].vdw, atoms[5].vdw = 1.80, 1.52  # PyMOL's radii for S and O
    (chalcogen,) = m.detect_chalcogen(s, grid)
    assert _ratio(m, atoms[0], atoms[5]) < 0.89
    assert (chalcogen.end1, chalcogen.end2) == (atoms[0].key, atoms[5].key)
    pairs = {frozenset((r.end1, r.end2)) for r in m.detect_clash(s, grid)}
    assert frozenset((atoms[0].key, atoms[5].key)) not in pairs


def test_clash_keeps_a_pair_beside_an_excluded_contact():
    # The exclusion is per pair: a second acceptor atom in the same close range still clashes.
    m, s, grid, atoms = halogen_pair(halogen="I", d=3.11, theta1=177.0)
    extra = atom(50, "O", (2.9, 0.5, 0.0), side=2, name="OX", resn="ACC")
    extra.vdw = 1.52
    atoms[0].vdw, atoms[2].vdw = 1.98, 1.52
    s = m.Structure([*atoms, extra])
    grid = m.Grid(s.side(1) + s.side(2))
    keys = {frozenset((r.end1, r.end2)) for r in m.detect_clash(s, grid)}
    assert frozenset((atoms[0].key, extra.key)) in keys
    assert frozenset((atoms[0].key, atoms[2].key)) not in keys


def _clash_pairs(m, s, grid):
    return {frozenset((r.end1, r.end2)): r for r in m.detect_clash(s, grid)}


def test_clash_cf_carbonyl_keeps_acceptor_hydrogen_clash():
    # A C-F...C=O contact hides the F-C pair, but not the F against an aldehydic H on that carbonyl C.
    m, s, grid, atoms = carbonyl_contact(d=3.0, angle=90.0)
    c, _o, f, _cd = atoms
    c.vdw, f.vdw = 2.0, 1.6  # synthetic radii that put the contact pair inside the clash cutoff
    h = atom(9, "H", (0.0, 1.09, 0.0), side=2, name="H1", resn="ACC")
    h.vdw = 1.2
    bond([*atoms, h], 0, 4)
    s = m.Structure([*atoms, h])
    grid = m.Grid(s.side(1) + s.side(2))
    (cf,) = m.detect_cf_carbonyl(s, grid)
    assert (cf.end1, cf.end2) == (f.key, c.key)
    assert 0.0 < _ratio(m, f, c) < 0.89
    assert _ratio(m, f, h) < 0.75
    pairs = _clash_pairs(m, s, grid)
    assert frozenset((f.key, c.key)) not in pairs
    assert pairs[frozenset((f.key, h.key))].grade == "ugly"


def test_clash_excludes_aromatic_hbond_pair():
    m, s, grid, atoms = ch_acceptor(placed=True)
    h, acc = atoms[8], atoms[6]
    h.vdw, acc.vdw = 1.8, 1.52  # synthetic: puts the H...O pair of the contact in the clash band
    (row,) = m.detect_aromatic_hbond(s, grid)
    assert (row.end1, row.end2) == (h.key, acc.key)
    assert 0.0 < _ratio(m, h, acc) < 0.89
    assert frozenset((h.key, acc.key)) not in _clash_pairs(m, s, grid)


def test_clash_excludes_n_pi_star_pair():
    m, s, grid, atoms = carbonyl_contact(donor="O", d=3.0, angle=109.0)
    c, _o, donor_o, _cd = atoms
    c.vdw, donor_o.vdw = 2.1, 1.52
    (row,) = m.detect_n_pi_star(s, grid)
    assert (row.end1, row.end2) == (donor_o.key, c.key)
    assert 0.0 < _ratio(m, donor_o, c) < 0.89
    assert frozenset((donor_o.key, c.key)) not in _clash_pairs(m, s, grid)


def test_clash_keeps_the_acceptor_hydroxyl_hydrogen_beside_an_hbond():
    # The donor H, its O and the acceptor O are one contact; the acceptor's own OH hydrogen is not part of it.
    m = load_script()
    acc_o = atom(1, "O", (0.0, 0.0, 0.0), side=2, name="OA", resn="SER", resi="2")
    acc_c = atom(2, "C", (-1.2, 0.8, 0.0), side=2, name="CA", resn="SER", resi="2")
    acc_h = atom(3, "H", (0.0, 0.96, 0.0), side=2, name="HA", resn="SER", resi="2")
    h = atom(4, "H", (2.18, 0.0, 0.0), side=1, name="HG", resn="SER", resi="1")
    d = atom(5, "O", (3.14, 0.1, 0.0), side=1, name="OG", resn="SER", resi="1")
    cb = atom(6, "C", (3.8, 1.3, 0.0), side=1, name="CB", resn="SER", resi="1")
    acceptor, donor = [acc_o, acc_c, acc_h], [h, d, cb]
    bond(acceptor, 0, 1)
    bond(acceptor, 0, 2)
    bond(donor, 0, 1)
    bond(donor, 1, 2)
    h.vdw = 1.2
    acc_h.vdw = 2.4  # synthetic: puts the acceptor's H against the donor O in the clash band
    s = m.Structure([*acceptor, *donor], "explicit")
    grid = m.Grid(s.atoms)
    hbonds = [r for r in m.detect_hbond(s, grid) if r.kind == "hbond"]
    assert [(r.end1, r.end2) for r in hbonds] == [(acc_o.key, h.key)] or [(r.end1, r.end2) for r in hbonds] == [
        (h.key, acc_o.key)
    ]
    assert 0.0 < _ratio(m, acc_h, d) < 0.89
    pairs = _clash_pairs(m, s, grid)
    assert frozenset((h.key, acc_o.key)) not in pairs
    assert frozenset((d.key, acc_o.key)) not in pairs
    assert frozenset((acc_h.key, d.key)) in pairs


def test_clash_exclusion_follows_the_recorded_donor_not_the_acceptor_kind():
    # Only the first hydroxyl graded as donor; the acceptor hydroxyl's own hydrogen is not part of the contact.
    m = load_script()
    atoms = _two_hydroxyls(80.0, 120.0)
    o1, o2 = atoms[0], atoms[2]
    acceptor_h = atom(9, "H", (2.8, 0.9, 0.0), side=2, name="H2", resn="TWO", resi="2")
    acceptor_h.vdw = 2.4  # synthetic: puts the acceptor's H against the donor O in the clash band
    atoms.append(acceptor_h)
    bond(atoms, 2, 4)
    s = m.Structure(atoms, "explicit")
    grid = m.Grid(s.side(1) + s.side(2))
    (row,) = m.detect_hbond(s, grid)
    assert "either may donate" not in row.note
    assert row.donor == o1.key
    assert 0.0 < _ratio(m, acceptor_h, o1) < 0.89
    pairs = _clash_pairs(m, s, grid)
    assert frozenset((o1.key, o2.key)) not in pairs
    assert frozenset((acceptor_h.key, o1.key)) in pairs


def test_clash_excludes_the_donor_hydrogen_and_keeps_the_acceptor_hydrogen():
    m = load_script()
    atoms = _two_hydroxyls(80.0, 120.0)
    o1, o2 = atoms[0], atoms[2]
    acceptor_h = atom(9, "H", (2.8, 0.9, 0.0), side=2, name="H2", resn="TWO", resi="2")
    donor_h = atom(10, "H", (0.96, 0.0, 0.0), side=1, name="H1", resn="ONE")
    acceptor_h.vdw = donor_h.vdw = 2.4  # synthetic: puts both hydrogens in the clash band of the other O
    atoms += [acceptor_h, donor_h]
    bond(atoms, 2, 4)
    bond(atoms, 0, 5)
    s = m.Structure(atoms, "explicit")
    grid = m.Grid(s.side(1) + s.side(2))
    (row,) = m.detect_hbond(s, grid)
    assert row.donor == o1.key
    assert 0.0 < _ratio(m, donor_h, o2) < 0.89
    assert 0.0 < _ratio(m, acceptor_h, o1) < 0.89
    pairs = _clash_pairs(m, s, grid)
    assert frozenset((donor_h.key, o2.key)) not in pairs
    assert frozenset((acceptor_h.key, o1.key)) in pairs


def test_hbond_donors_follow_the_row_when_the_acceptor_is_also_a_rotatable_donor():
    # Both hydroxyls are rotatable donors, but only the first graded as one. A kind-based fallback returns both
    # ends. The clash path cannot show the difference, since a rotatable O's hydrogens are never reportable.
    m = load_script()
    atoms = _two_hydroxyls(80.0, 120.0)
    s = m.Structure(atoms, "heavy")
    grid = m.Grid(s.side(1) + s.side(2))
    (row,) = m.detect_hbond(s, grid)
    assert "either may donate" not in row.note
    donors = m._hbond_donors(s, row, s.get(row.end1), s.get(row.end2))
    assert [d.key for d in donors] == [atoms[0].key]
    assert frozenset((atoms[2].key, atoms[0].key)) in m._contact_pairs(s, grid)


def test_hbond_donors_virtual_and_either_branches():
    m = load_script()
    # A backbone N donates through its virtual H to a carbonyl O, which cannot donate back.
    n_atoms = _backbone_n(m)
    acceptor = [
        atom(20, "O", (2.9, 0.0, 0.0), side=2, name="O", resn="AC2", resi="2"),
        atom(21, "C", (4.13, 0.0, 0.0), side=2, name="C", resn="AC2", resi="2"),
    ]
    bond(acceptor, 0, 1, 2)
    s = m.Structure([*n_atoms, *acceptor])
    (row,) = m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)))
    assert "virtual H" in row.note
    donors = m._hbond_donors(s, row, s.get(row.end1), s.get(row.end2))
    assert [d.key for d in donors] == [n_atoms[0].key]
    # Two hydroxyls that grade the same both ways: the merged row says either may donate, so both ends are donors.
    atoms = _two_hydroxyls()
    s = m.Structure(atoms)
    (row,) = m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)))
    assert "either may donate" in row.note
    donors = m._hbond_donors(s, row, s.get(row.end1), s.get(row.end2))
    assert sorted(d.key for d in donors) == [atoms[0].key, atoms[2].key]


def test_clash_excludes_salt_bridge_pair():
    # The closest N...O of a salt bridge sits inside the clash band; no H-bond covers it, since the
    # collinear C-N...O angle fails the donor angle.
    m, s, grid = _salt_edge_structure(2.6, 3.5)
    ne, anion = s.get(("m", 1)), s.get(("m", 10))
    (bridge,) = m.detect_salt_bridge(s, grid)
    assert (bridge.end1, bridge.end2) == (ne.key, anion.key)
    assert m.detect_hbond(s, grid) == []
    assert 0.75 < _ratio(m, ne, anion) < 0.89
    assert m.detect_clash(s, grid) == []


def test_clash_filters_untrusted_side2_h():
    # The rotatable hydroxyl of test_clash_rotatable_h_mode, on side 2: its placed H is left out under auto.
    m = load_script()
    o = atom(1, "O", (-0.96, 0.0, 0.0), side=2, name="OG", resn="SER", resi="1", protein=True)
    c = atom(2, "C", (-2.36, 0.0, 0.0), side=2, name="CB", resn="SER", resi="1")
    h = atom(3, "H", (0.0, 0.0, 0.0), side=2, name="HG", resn="SER", resi="1")
    other = atom(4, "C", (2.32, 0.0, 0.0), side=1, name="CX", resn="LG1", resi="2")
    h.vdw = 1.2
    atoms = [o, c, h, other]
    bond(atoms, 0, 1)
    bond(atoms, 0, 2)

    def rows(mode):
        s = m.Structure(atoms, mode)
        return m.detect_clash(s, m.Grid(s.atoms))

    assert rows("auto") == []
    assert [(r.grade, r.end1, r.end2) for r in rows("explicit")] == [("bad", other.key, h.key)]


def test_clash_aromatic_hbond_donor_h_expansion():
    # The row's ends are the aromatic H and the acceptor; its C is excluded against the acceptor too.
    m, s, grid, atoms = ch_acceptor(placed=True)
    c, acc = atoms[0], atoms[6]
    c.vdw, acc.vdw = 2.4, 1.52  # synthetic: puts the C...O pair of the contact in the clash band
    (row,) = m.detect_aromatic_hbond(s, grid)
    assert (row.end1, row.end2) == (atoms[8].key, acc.key)
    assert 0.75 < _ratio(m, c, acc) < 0.89
    assert frozenset((c.key, acc.key)) not in _clash_pairs(m, s, grid)
