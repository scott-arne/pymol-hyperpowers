import math

import pytest

from support.interactions import (
    atom,
    bond,
    donor_and_hydrogen,
    hbond_pair,
    load_script,
    on_edge,
    rows_at_edge,
    salt_edge_structure,
    tilted_unit,
)

# The hydrogen-bond table of the spec, transcribed band by band.
HBOND_TABLE = {
    "h_a": (("poor", 0.0, 1.6), ("medium", 1.6, 1.7), ("good", 1.7, 2.1), ("medium", 2.1, 2.5), ("poor", 2.5, 2.8)),
    "d_a": (("poor", 0.0, 2.5), ("medium", 2.5, 2.6), ("good", 2.6, 3.0), ("medium", 3.0, 3.3), ("poor", 3.3, 3.6)),
    "dha": (("poor", 120.0, 130.0), ("medium", 130.0, 150.0), ("good", 150.0, 180.0)),
    "hax": (("medium", 90.0, 110.0), ("good", 110.0, 150.0), ("medium", 150.0, 180.0)),
    "oop": (("good", 0.0, 25.0), ("medium", 25.0, 40.0), ("poor", 40.0, 90.0)),
}
# Every criterion at its Good band, for the edge tests that move one criterion at a time.
GOOD = {"h_a": 1.9, "d_a": 2.8, "dha": 165.0, "hax": [120.0], "oop": 10.0}


def _placed(rows):
    """Keep the rows graded from a placed H.

    A synthetic acceptor with no H is a hydroxyl by valence, so it also donates from heavy atoms.
    """
    return [r for r in rows if len(r.atoms1) == 2 or len(r.atoms2) == 2]


def _hbond_rows(**kwargs):
    m, s, grid, _atoms = hbond_pair(**{k: v for k, v in kwargs.items() if k != "heavy"})
    return _placed(m.detect_hbond(s, grid, heavy=kwargs.get("heavy", False)))


def test_hbond_criteria_table():
    m = load_script()
    assert m.CRITERIA["hbond"] == HBOND_TABLE


@pytest.mark.parametrize(
    ("kwargs", "grade"),
    [
        ({"h_a": 1.9, "dha": 165.0, "hax": 120.0}, "good"),
        ({"h_a": 2.3, "dha": 165.0}, "medium"),
        ({"h_a": 2.6, "dha": 165.0}, "poor"),
        ({"h_a": 2.85}, None),
        ({"dha": 125.0}, "poor"),
        ({"dha": 115.0}, None),
        ({"hax": 85.0}, None),
    ],
)
def test_hbond_grades(kwargs, grade):
    rows = _hbond_rows(**kwargs)
    assert [r.grade for r in rows] == ([grade] if grade else [])


def test_hbond_exact_edge_is_next_band():
    rows = _hbond_rows(h_a=2.5, dha=170.0)
    assert [r.grade for r in rows] == ["poor"]
    assert rows[0].measures["h_a"] == 2.5


def test_hbond_hydroxyl_on_three_neighbour_carbon_has_no_oop():
    rows = _hbond_rows(kind="alcohol3", h_a=2.3, dha=165.0, hax=120.0)
    assert [r.grade for r in rows] == ["medium"]
    assert "oop" not in rows[0].measures


@pytest.mark.parametrize(("oop", "grade"), [(0.0, "good"), (30.0, "medium"), (45.0, "poor")])
def test_hbond_out_of_plane_carbonyl(oop, grade):
    rows = _hbond_rows(kind="carbonyl", hax=130.0, oop=oop)
    assert [r.grade for r in rows] == [grade]
    assert rows[0].measures["oop"] == pytest.approx(oop, abs=1e-6)


def test_hbond_out_of_plane_ignored_for_sp3_acceptor():
    rows = _hbond_rows(kind="alcohol")
    assert "oop" not in rows[0].measures


@pytest.mark.parametrize(("oop", "grade"), [(0.0, "good"), (30.0, "medium")])
def test_hbond_ring_n_plane(oop, grade):
    rows = _hbond_rows(kind="pyridine", oop=oop)
    assert [r.grade for r in rows] == [grade]
    assert rows[0].measures["oop"] == pytest.approx(oop, abs=1e-6)


def test_hbond_fused_ring_n_uses_its_own_ring():
    m = load_script()
    # Purine: a 5-ring (C4 C5 N7 C8 N9) fused to a 6-ring (C4 C5 C6 N1 C2 N3) along the x axis.
    centre5 = (0.0, 0.9635, 0.0)
    five = {
        name: m.add(centre5, (1.191 * math.cos(math.radians(a)), 1.191 * math.sin(math.radians(a)), 0.0))
        for name, a in (("C4", 234.0), ("C5", 306.0), ("N7", 18.0), ("C8", 90.0), ("N9", 162.0))
    }
    six = {}
    for name, a in (("C6", 0.0), ("N1", -60.0), ("C2", -120.0), ("N3", 180.0)):
        # Turn the 6-ring a quarter turn about the shared C4-C5 bond: its y offsets become z offsets.
        six[name] = (1.4 * math.cos(math.radians(a)), 0.0, -1.2124 + 1.4 * math.sin(math.radians(a)))
    names = ["C4", "C5", "N7", "C8", "N9", "C6", "N1", "C2", "N3"]
    coords = {**five, **six}
    atoms = [atom(i, name[0], coords[name], side=2, name=name, resn="PUR", resi="9") for i, name in enumerate(names)]
    for a, b in [(0, 1), (1, 2), (2, 3), (3, 4), (4, 0), (1, 5), (5, 6), (6, 7), (7, 8), (8, 0)]:
        bond(atoms, a, b, 4)
    n7 = atoms[2]
    # In the 5-ring plane, 10 degrees past the radial direction (18 degrees), which keeps both H...N7-C angles Good.
    direction = (math.cos(math.radians(28.0)), math.sin(math.radians(28.0)), 0.0)
    h_pos = m.add(n7.coord, m.scale(direction, 1.9))
    d, h = donor_and_hydrogen(m, h_pos, n7.coord, 165.0, donor="O", donor_charge=0, side=1, first=20)
    s = m.Structure([*atoms, d, h], "explicit")
    rings = {len(r.atoms): r for r in m.aromatic_rings(s, 2)}
    assert set(rings) == {5, 6}
    # Precondition: the H is far out of the 6-ring plane, so using that ring would give Medium.
    six_angle = abs(90.0 - m.vector_angle(direction, rings[6].normal))
    assert 25.0 < six_angle < 40.0
    rows = _placed(m.detect_hbond(s, m.Grid(s.side(1) + s.side(2))))
    assert [r.grade for r in rows] == ["good"]
    assert rows[0].measures["oop"] == pytest.approx(0.0, abs=1e-6)


def test_charge_assisted_note():
    rows = _hbond_rows(kind="carboxylate", donor="N", donor_charge=1, acceptor_charge=-1)
    assert [r.grade for r in rows] == ["good"]
    assert "charge-assisted" in rows[0].note


def test_short_charge_assisted_override():
    # D...A 2.4 is below 2.5, so the neutral grade would be Poor; a charge-assisted pair is Medium.
    h_a = 1.6
    dha = math.degrees(math.acos((1.0 + h_a * h_a - 2.4 * 2.4) / (2.0 * h_a)))
    rows = _hbond_rows(kind="carboxylate", donor="N", donor_charge=1, acceptor_charge=-1, h_a=h_a, dha=dha)
    assert [r.grade for r in rows] == ["medium"]
    assert rows[0].measures["d_a"] == pytest.approx(2.4)
    assert "short charge-assisted (Steiner strong)" in rows[0].note
    neutral = _hbond_rows(kind="carboxylate", h_a=h_a, dha=dha)
    assert [r.grade for r in neutral] == ["poor"]
    assert "charge-assisted" not in neutral[0].note


def test_short_neutral_note():
    rows = _hbond_rows(h_a=1.5)
    assert [r.grade for r in rows] == ["poor"]
    assert "shorter than typical; check for a clash" in rows[0].note


def test_bifurcated_donor_reports_both():
    m = load_script()
    h = atom(1, "H", (0, 0, 0), side=1, name="H")
    d = atom(0, "O", (-1.0, 0, 0), side=1, name="D")
    atoms = [d, h]
    bond(atoms, 0, 1)
    for i, sign in ((10, 1.0), (20, -1.0)):
        direction = (math.cos(math.radians(25.0)), sign * math.sin(math.radians(25.0)), 0.0)
        a_pos = m.scale(direction, 1.95)
        acceptor = atom(i, "O", a_pos, side=2, name=f"A{i}", resn="ACC")
        x_dir = tilted_unit(m, m.sub(h.coord, a_pos), 120.0, (0.0, 0.0, 1.0))
        x = atom(i + 1, "C", m.add(a_pos, m.scale(x_dir, 1.4)), side=2, name=f"X{i}", resn="ACC")
        atoms += [acceptor, x]
        bond(atoms, len(atoms) - 2, len(atoms) - 1)
    s = m.Structure(atoms, "explicit")
    rows = _placed(m.detect_hbond(s, m.Grid(s.side(1) + s.side(2))))
    assert [r.grade for r in rows] == ["good", "good"]
    assert {r.atoms2 for r in rows} == {("A/ACC 1/A10",), ("A/ACC 1/A20",)}


def test_heavy_ends_at_donor():
    # A carbonyl acceptor: a hydroxyl one would also donate and join the merged row of the pair.
    m, s, grid, atoms = hbond_pair(kind="carbonyl")
    donor, hydrogen, acceptor = atoms[-2], atoms[-1], atoms[0]
    (row,) = _placed(m.detect_hbond(s, grid))
    assert (row.end1, row.end2) == (hydrogen.key, acceptor.key)
    (heavy_row,) = _placed(m.detect_hbond(s, grid, heavy=True))
    assert (heavy_row.end1, heavy_row.end2) == (donor.key, acceptor.key)
    assert row.atoms1 == (donor.label(), hydrogen.label())
    assert row.atoms2 == (acceptor.label(),)


def test_ends_follow_side_order_when_donor_is_on_side_two():
    m, s, grid, atoms = hbond_pair(donor_side=2, kind="carbonyl")
    donor, hydrogen, acceptor = atoms[-2], atoms[-1], atoms[0]
    (row,) = _placed(m.detect_hbond(s, grid, heavy=True))
    assert (row.end1, row.end2) == (acceptor.key, donor.key)
    assert row.atoms1 == (acceptor.label(),)
    assert row.atoms2 == (donor.label(), hydrogen.label())


@pytest.mark.parametrize(
    ("key", "grade", "low"),
    [(key, grade, low) for key, bands in HBOND_TABLE.items() for grade, low, _high in bands],
)
def test_grade_hbond_band_edges(key, grade, low):
    m = load_script()
    values = {**GOOD, "hax": list(GOOD["hax"])}
    values[key] = [low] if key == "hax" else low
    assert m.grade_hbond(**values) == grade


def _edge_kwargs(key, value):
    """Return ``hbond_pair`` arguments with ``key`` at ``value`` and every other criterion Good.

    D...A must exceed H...A for a Good D-H...A angle, so it rises with a long H...A.
    """
    kwargs = {"kind": "carbonyl", "h_a": 1.9, "d_a": 2.8, "dha": 165.0, "hax": 120.0, "oop": 10.0}
    if key == "h_a":
        kwargs["d_a"] = max(2.8, value + 0.1)
    kwargs[key] = value
    return kwargs


def _measured(m, s, atoms, key):
    """Measure criterion ``key`` of the pair from the coordinates, independently of the detector."""
    acceptor, anchor, donor, hydrogen = atoms[0], atoms[1], atoms[-2], atoms[-1]
    if key == "h_a":
        return m.dist(hydrogen.coord, acceptor.coord)
    if key == "d_a":
        return m.dist(donor.coord, acceptor.coord)
    if key == "dha":
        return m.angle(donor.coord, hydrogen.coord, acceptor.coord)
    if key == "hax":
        return m.angle(hydrogen.coord, acceptor.coord, anchor.coord)
    normal = m._plane_normal(s, acceptor)
    return abs(90.0 - m.vector_angle(m.sub(hydrogen.coord, acceptor.coord), normal))


def _edge_build(key):
    return lambda value: hbond_pair(**_edge_kwargs(key, value))


def _placed_hbonds(s, grid):
    return _placed(load_script().detect_hbond(s, grid))


# The two floors that cannot be placed exactly with every other criterion Good: H...A of 0 puts
# the H on the acceptor, and D...A below the H...A of the Good band breaks the triangle for a
# Good D-H...A angle. Each uses the nearest placeable stand-in inside the same band.
_FLOOR_STAND_INS = {("h_a", 0.0): 1e-6, ("d_a", 0.0): 2.0}


@pytest.mark.parametrize(
    ("key", "grade", "low"),
    [(key, grade, low) for key, bands in HBOND_TABLE.items() for grade, low, _high in bands],
)
def test_detect_hbond_band_edges(key, grade, low):
    # Each edge is placed exactly, so the row shows that a band includes its lower edge. No float
    # angle is exactly 120 degrees, so that D-H...A edge takes the nearest angle above it.
    stand_in = _FLOOR_STAND_INS.get((key, low))
    if stand_in is not None:
        m, s, grid, _atoms = hbond_pair(**_edge_kwargs(key, stand_in))
        rows = _placed(m.detect_hbond(s, grid))
    else:
        _built, rows = rows_at_edge(_edge_build(key), _placed_hbonds, key, low, exact=(key, low) != ("dha", 120.0))
    assert [r.grade for r in rows] == [grade]


@pytest.mark.parametrize(
    ("key", "edge", "above"),
    [("h_a", 2.8, True), ("d_a", 3.6, True), ("dha", 120.0, False), ("hax", 90.0, False)],
)
def test_hbond_just_past_the_outermost_edges(key, edge, above):
    # The upper edges are exclusive, so the edge value itself, placed exactly, is already past; the
    # lower edges are inclusive, so those cases sit a hair below. The out-of-plane angle cannot pass 90.
    if above:
        m, s, grid, _atoms = on_edge(_edge_build(key), lambda built: _measured(built[0], built[1], built[3], key), edge)
    else:
        m, s, grid, _atoms = hbond_pair(**_edge_kwargs(key, edge - 1e-6))
    assert _placed(m.detect_hbond(s, grid)) == []


def test_sulfur_is_not_a_hbond_acceptor():
    m, s, grid, atoms = hbond_pair(acceptor="S")
    # A thiolate: with no charge a one-neighbour S counts one hydrogen and is a thiol.
    atoms[0].formal_charge = -1
    assert m.is_acceptor(s, atoms[0])
    assert _placed(m.detect_hbond(s, grid)) == []
    assert [r.grade for r in _hbond_rows(acceptor="O")] == ["good"]
    # An imine N (order-2 bond) counts one hydrogen and keeps a free lone pair; a single-bonded
    # one is an amine NH2, which the hydrogen count now excludes.
    assert [r.grade for r in _hbond_rows(acceptor="N", kind="carbonyl")] == ["good"]
    assert _hbond_rows(acceptor="N") == []


def test_hbond_angle_bands_include_180():
    m = load_script()
    assert m.grade_hbond(**{**GOOD, "dha": 180.0}) == "good"
    assert m.grade_hbond(**{**GOOD, "hax": [180.0]}) == "medium"
    assert [r.grade for r in _hbond_rows(dha=180.0)] == ["good"]


def test_hbond_worst_hax_counts():
    m = load_script()
    assert m.grade_hbond(**{**GOOD, "hax": [120.0, 100.0]}) == "medium"
    assert m.grade_hbond(**{**GOOD, "hax": [120.0, 85.0]}) is None
    assert m.grade_hbond(**{**GOOD, "hax": []}) == "good"


def test_hbond_short_charge_assisted_override_edges():
    m = load_script()
    below = {**GOOD, "d_a": 2.4999}
    assert m.grade_hbond(**below) == "poor"
    assert m.grade_hbond(**below, charge_assisted=True) == "medium"
    # At 2.5 the band itself is Medium, so the override changes nothing.
    assert m.grade_hbond(**{**GOOD, "d_a": 2.5}, charge_assisted=True) == "medium"
    # The override lifts only the D...A criterion; other Poor criteria still win.
    assert m.grade_hbond(**{**below, "dha": 125.0}, charge_assisted=True) == "poor"


def test_oop_omitted_for_sp3_acceptor_in_grading():
    m = load_script()
    assert m.grade_hbond(**{**GOOD, "oop": None}) == "good"


def test_salt_bridge_criteria_are_rule_graded():
    m = load_script()
    assert m.CRITERIA["salt_bridge"] == {}


def _salt_pair(phi, min_target, *, charged=True):
    """Place a guanidinium against a carboxylate so that their closest N...O distance is ``min_target``.

    ``phi`` turns the guanidinium about its normal; it sets how far the centroid distance exceeds *min*.
    """
    m = load_script()

    def build(t):
        guan = [("CZ", "C", (-t, 0.0))]
        for name, a in (("NE", 90.0), ("NH1", 210.0), ("NH2", 330.0)):
            angle = math.radians(a + phi)
            guan.append((name, "N", (1.33 * math.cos(angle) - t, 1.33 * math.sin(angle))))
        atoms = [
            atom(i, elem, (x, y, 0.0), side=1, name=name, resn="ARG", charge=1 if charged and name == "NH2" else 0)
            for i, (name, elem, (x, y)) in enumerate(guan)
        ]
        for i in (1, 2, 3):
            bond(atoms, 0, i)
        carb = [("C", "C", (0.0, 0.0)), ("OD1", "O", (-0.625, 1.083)), ("OD2", "O", (-0.625, -1.083))]
        acid = [
            atom(
                10 + i, elem, (x, y, 0.0), side=2, name=name, resn="ASP", charge=-1 if charged and name == "OD1" else 0
            )
            for i, (name, elem, (x, y)) in enumerate(carb)
        ]
        bond(acid, 0, 1)
        bond(acid, 0, 2)
        return m.Structure([*atoms, *acid])

    def closest(t):
        s = build(t)
        return min(m.dist(a.coord, b.coord) for a in s.side(1) if a.elem == "N" for b in s.side(2) if b.elem == "O")

    low, high = 1.5, 9.0
    for _ in range(60):
        mid = (low + high) / 2.0
        low, high = (mid, high) if closest(mid) < min_target else (low, mid)
    s = build((low + high) / 2.0)
    return m, s, m.Grid(s.side(1) + s.side(2))


@pytest.mark.parametrize(
    ("phi", "min_target", "grade", "cen"),
    [
        (90.0, 2.9, "good", 3.8),
        (90.0, 3.5, "medium", 4.4),
        (0.0, 3.0, "medium", 4.3),
        (90.0, 4.1, "poor", 5.0),
        (90.0, 4.8, None, 5.7),
    ],
)
def test_salt_bridge_grades(phi, min_target, grade, cen):
    m, s, grid = _salt_pair(phi, min_target)
    rows = m.detect_salt_bridge(s, grid)
    assert [r.grade for r in rows] == ([grade] if grade else [])
    if rows:
        assert rows[0].measures["min"] == pytest.approx(min_target, abs=1e-6)
        assert rows[0].measures["cen"] == pytest.approx(cen, abs=0.1)
        # The participants are the atoms of each charged group, in key order.
        assert rows[0].atoms1 == ("A/ARG 1/CZ", "A/ARG 1/NE", "A/ARG 1/NH1", "A/ARG 1/NH2")
        assert rows[0].atoms2 == ("A/ASP 1/C", "A/ASP 1/OD1", "A/ASP 1/OD2")


def test_salt_bridge_ends_are_the_closest_heteroatoms():
    m, s, grid = _salt_pair(90.0, 2.9)
    (row,) = m.detect_salt_bridge(s, grid)
    assert m.dist(s.get(row.end1).coord, s.get(row.end2).coord) == pytest.approx(row.measures["min"])
    assert s.get(row.end1).side == 1
    assert s.get(row.end2).side == 2


@pytest.mark.parametrize(
    ("min_dist", "cen_dist", "grade"),
    [
        (3.2, 3.5, "medium"),
        (3.19, 3.5, "good"),
        (2.5, 4.0, "medium"),
        (2.5, 3.99, "good"),
        (4.0, 4.5, "poor"),
        (3.99, 4.5, "medium"),
        (4.0, 5.5, None),
        (4.0, 5.49, "poor"),
    ],
)
def test_salt_bridge_band_edges(min_dist, cen_dist, grade):
    m, s, grid = salt_edge_structure(min_dist, cen_dist)
    rows = m.detect_salt_bridge(s, grid)
    assert [r.grade for r in rows] == ([grade] if grade else [])
    if rows:
        assert rows[0].measures["min"] == min_dist


def test_salt_bridge_poor_detector_case():
    # min 4.4 is past the Medium limit of 4.0 and the centroids are within 5.5, so the bridge is Poor.
    m, s, grid = salt_edge_structure(4.4, 5.0)
    (row,) = m.detect_salt_bridge(s, grid)
    assert row.grade == "poor"
    assert row.measures["min"] == 4.4
    assert row.measures["cen"] == pytest.approx(5.0)


def test_salt_bridge_and_hbond_both_reported():
    m, s, grid, _atoms = hbond_pair(kind="carboxylate", donor="N", donor_charge=1, acceptor_charge=-1)
    assert len(_placed(m.detect_hbond(s, grid))) == 1
    assert len(m.detect_salt_bridge(s, grid)) == 1


def test_no_charges_no_salt_bridge():
    m, s, grid, _atoms = hbond_pair(kind="carboxylate", donor="N")
    assert len(_placed(m.detect_hbond(s, grid))) == 1
    assert m.detect_salt_bridge(s, grid) == []


def test_same_charge_groups_are_not_a_salt_bridge():
    m, s, grid, _atoms = hbond_pair(kind="carboxylate", donor="N", donor_charge=-1, acceptor_charge=-1)
    assert m.detect_salt_bridge(s, grid) == []


def test_detectors_registry():
    m = load_script()
    assert m.DETECTORS["hbond"] is m.detect_hbond
    assert m.DETECTORS["salt_bridge"] is m.detect_salt_bridge


def _nh2_with_two_placed_h():
    """Return a planar-ish NH2 whose two placed H both sit in range of one carbonyl O on side 2."""
    atoms = [
        atom(0, "O", (0.0, 0.0, 0.0), side=2, name="OX", resn="ACC", resi="2"),
        atom(1, "C", (-0.7, 1.1, 0.0), side=2, name="CX", resn="ACC", resi="2"),
        atom(2, "C", (-0.7, 2.6, 0.0), side=2, name="CY", resn="ACC", resi="2"),
        atom(3, "N", (2.9, 0.0, 0.0), side=1, name="ND", resn="DON"),
        atom(4, "C", (4.3, 0.0, 0.0), side=1, name="CD", resn="DON"),
        atom(5, "H", (1.95, 0.31, 0.0), side=1, name="H1", resn="DON"),
        atom(6, "H", (1.95, -0.31, 0.0), side=1, name="H2", resn="DON"),
    ]
    bond(atoms, 0, 1, 2)
    bond(atoms, 1, 2)
    bond(atoms, 3, 4)
    bond(atoms, 3, 5)
    bond(atoms, 3, 6)
    return atoms


def _nh2_rows(mode, *, heavy):
    m = load_script()
    s = m.Structure(_nh2_with_two_placed_h(), mode)
    return m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)), heavy=heavy)


def test_heavy_drawing_merges_two_placed_h_of_one_nh2():
    (row,) = _nh2_rows("explicit", heavy=True)
    assert "either may donate" not in row.note
    assert row.end1 == ("m", 3)
    # The tie in grade goes to the lower H key, H1.
    assert row.atoms1[1].endswith("/H1")
    assert len(_nh2_rows("explicit", heavy=False)) == 2


def test_hbond_rows_record_their_donor():
    m, s, grid, atoms = hbond_pair(kind="carbonyl")
    donor = atoms[-2]
    for heavy in (False, True):
        rows = [r for r in m.detect_hbond(s, grid, heavy=heavy) if len(r.atoms1) == 2]
        assert [r.donor for r in rows] == [donor.key]
