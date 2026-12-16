import math
import random

import pytest

from support.interactions import atom, bond, load_script


def _ring_atoms(elems, *, radius=1.4, side=1, z=0.0):
    """Return planar polygon atoms with the given elements, in the xy plane."""
    n = len(elems)
    return [
        atom(
            i,
            e,
            (radius * math.cos(2 * math.pi * i / n), radius * math.sin(2 * math.pi * i / n), z),
            side=side,
            name=f"{e}{i}",
            resn="PHE",
            resi="82",
            chain="B",
        )
        for i, e in enumerate(elems)
    ]


def _close_ring(atoms, orders):
    for i, order in enumerate(orders):
        bond(atoms, i, (i + 1) % len(atoms), order)


KEKULE = [2, 1, 2, 1, 2, 1]


def _benzene(**kwargs):
    atoms = _ring_atoms(["C"] * 6, **kwargs)
    _close_ring(atoms, KEKULE)
    return atoms


def test_grid_near_matches_brute_force():
    m = load_script()
    rng = random.Random(7)
    atoms = [atom(i, "C", (rng.uniform(0, 20), rng.uniform(0, 20), rng.uniform(0, 20)), side=1) for i in range(200)]
    grid = m.Grid(atoms)
    for _ in range(20):
        point = (rng.uniform(-2, 22), rng.uniform(-2, 22), rng.uniform(-2, 22))
        expected = {a.key for a in atoms if m.dist(a.coord, point) <= 4.0}
        assert {a.key for a in grid.near(point, 4.0)} == expected


def test_grid_near_radius_limited_to_cell():
    m = load_script()
    grid = m.Grid([atom(0, "C", (0, 0, 0), side=1)])
    assert [a.key[1] for a in grid.near((3.0, 0, 0), grid.cell)] == [0]
    with pytest.raises(ValueError, match="exceeds the grid cell"):
        grid.near((0, 0, 0), grid.cell + 0.1)


def test_benzene_is_one_aromatic_ring():
    m = load_script()
    atoms = _benzene()
    rings = m.aromatic_rings(m.Structure(atoms), 1)
    assert len(rings) == 1
    assert rings[0].label().endswith("ring6")
    assert rings[0].label() == "B/PHE 82/ring6"
    assert abs(m.dot(rings[0].normal, (0.0, 0.0, 1.0))) == pytest.approx(1.0)
    assert rings[0].center == pytest.approx((0.0, 0.0, 0.0), abs=1e-9)


def test_other_side_atoms_are_not_ring_members():
    m = load_script()
    assert m.aromatic_rings(m.Structure(_benzene(side=2)), 1) == []


def test_pyridine_ring_and_n_acceptor():
    m = load_script()
    atoms = _ring_atoms(["N", "C", "C", "C", "C", "C"])
    _close_ring(atoms, KEKULE)
    s = m.Structure(atoms)
    assert len(m.aromatic_rings(s, 1)) == 1
    assert m.is_acceptor(s, atoms[0])
    assert m.is_sp2_acceptor(s, atoms[0])


def test_indole_two_rings_no_envelope():
    m = load_script()
    hexagon = _ring_atoms(["C"] * 6)
    centre = (1.884, 1.088)
    radius = 1.19
    a0, a1 = hexagon[0].coord, hexagon[1].coord
    phase = math.atan2(a0[1] - centre[1], a0[0] - centre[0])
    for step in (2 * math.pi / 5, -2 * math.pi / 5):
        pts = [
            (centre[0] + radius * math.cos(phase + k * step), centre[1] + radius * math.sin(phase + k * step), 0.0)
            for k in range(5)
        ]
        if m.dist(pts[1], a1) < 0.2:
            break
    # Pentagon order: 0 (fusion), 1 (fusion), then three new atoms; place them as 6 (C), 7 (C), 8 (N).
    atoms = list(hexagon)
    atoms[1].coord = pts[1]
    for idx, (elem, p) in enumerate((("C", pts[2]), ("C", pts[3]), ("N", pts[4])), start=6):
        atoms.append(atom(idx, elem, p, side=1, name=f"{elem}{idx}"))
    # Orders: hexagon 1=2, 3=4, 5=0 double; fusion single; pentagon 1-6 single, 6=7, 7-8, 8-0 single.
    for i, j, order in [(0, 1, 1), (1, 2, 2), (2, 3, 1), (3, 4, 2), (4, 5, 1), (5, 0, 2)]:
        bond(atoms, i, j, order)
    for i, j, order in [(1, 6, 1), (6, 7, 2), (7, 8, 1), (8, 0, 1)]:
        bond(atoms, i, j, order)
    rings = m.aromatic_rings(m.Structure(atoms), 1)
    assert sorted(len(r.atoms) for r in rings) == [5, 6]


def test_puckered_five_ring_rejected():
    m = load_script()
    atoms = _ring_atoms(["C"] * 5, radius=1.19)
    atoms[0].coord = (atoms[0].coord[0], atoms[0].coord[1], 0.4)
    _close_ring(atoms, [1] * 5)
    assert m.aromatic_rings(m.Structure(atoms), 1) == []


def test_ring_without_bond_orders_found():
    m = load_script()
    atoms = _ring_atoms(["C"] * 6)
    _close_ring(atoms, [1] * 6)
    assert len(m.aromatic_rings(m.Structure(atoms), 1)) == 1


def test_cyclohexadiene_like_ring_rejected():
    m = load_script()
    atoms = _ring_atoms(["C"] * 6)
    _close_ring(atoms, [2, 1, 2, 1, 1, 1])
    assert m.aromatic_rings(m.Structure(atoms), 1) == []


@pytest.mark.parametrize("coincident", [False, True])
def test_degenerate_ring_rejected(coincident):
    m = load_script()
    atoms = [atom(i, "C", (0.0, 0.0, 0.0) if coincident else (1.4 * i, 0.0, 0.0), side=1) for i in range(6)]
    _close_ring(atoms, KEKULE)
    assert m.aromatic_rings(m.Structure(atoms), 1) == []


def test_amide_n_not_acceptor_hydroxyl_both():
    m = load_script()
    # Amide: C(=O)-N(H)-C, plus a hydroxyl C-O-H.
    atoms = [
        atom(0, "C", (0, 0, 0), side=1),
        atom(1, "O", (1.2, 0, 0), side=1),
        atom(2, "N", (-0.7, 1.1, 0), side=1),
        atom(3, "H", (-0.2, 2.0, 0), side=1),
        atom(4, "C", (-2.1, 1.1, 0), side=1),
        atom(5, "C", (5, 0, 0), side=1),
        atom(6, "O", (6.4, 0, 0), side=1),
        atom(7, "H", (6.8, 0.8, 0), side=1),
        atom(8, "C", (0, -1.5, 0), side=1),
    ]
    bond(atoms, 0, 8)
    bond(atoms, 0, 1, 2)
    bond(atoms, 0, 2)
    bond(atoms, 2, 3)
    bond(atoms, 2, 4)
    bond(atoms, 5, 6)
    bond(atoms, 6, 7)
    s = m.Structure(atoms)
    assert m.is_polar_h(s, atoms[3])
    assert not m.is_polar_h(s, atoms[0])
    assert not m.is_acceptor(s, atoms[2])
    assert m.is_donor(s, atoms[2])
    assert m.is_donor(s, atoms[6])
    assert m.is_acceptor(s, atoms[6])
    assert m.is_acceptor(s, atoms[1])
    assert not m.is_donor(s, atoms[1])
    assert m.is_sp2_acceptor(s, atoms[1])
    assert not m.is_sp2_acceptor(s, atoms[6])


def test_carboxylate_group():
    m = load_script()
    atoms = [
        atom(0, "C", (0, 0, 0), side=1, name="C", resn="ASP", resi="29", chain="B"),
        atom(1, "O", (1.2, 0.5, 0), side=1, charge=-1, name="OD1", resn="ASP", resi="29", chain="B"),
        atom(2, "O", (-1.2, 0.5, 0), side=1, name="OD2", resn="ASP", resi="29", chain="B"),
        atom(3, "C", (0, -1.5, 0), side=1),
    ]
    bond(atoms, 0, 1)
    bond(atoms, 0, 2, 2)
    bond(atoms, 0, 3)
    groups = m.charged_groups(m.Structure(atoms), 1)
    assert len(groups) == 1
    group = groups[0]
    assert group.charge == -1
    assert {a.key[1] for a in group.atoms} == {0, 1, 2}
    assert {a.key[1] for a in group.heteroatoms} == {1, 2}
    assert group.center == pytest.approx(m.centroid([a.coord for a in group.atoms]))
    assert group.label() == "B/ASP 29/-"


@pytest.mark.parametrize("central_side", [0, 2])
def test_charged_group_atoms_stay_on_requested_side(central_side):
    m = load_script()
    atoms = [
        atom(0, "C", (0, 0, 0), side=central_side, name="CG"),
        atom(1, "O", (1.2, 0.5, 0), side=1, charge=-1, name="OD1"),
        atom(2, "O", (-1.2, 0.5, 0), side=1, name="OD2"),
    ]
    bond(atoms, 0, 1)
    bond(atoms, 0, 2, 2)
    groups = m.charged_groups(m.Structure(atoms), 1)
    assert len(groups) == 1
    assert {a.key[1] for a in groups[0].atoms} == {1}
    assert all(a.side == 1 for a in groups[0].atoms)
    assert groups[0].charge == -1


def test_guanidinium_group():
    m = load_script()
    atoms = [
        atom(0, "C", (0, 0, 0), side=1, name="CZ"),
        atom(1, "N", (0, 1.3, 0), side=1, name="NE"),
        atom(2, "N", (1.1, -0.7, 0), side=1, name="NH1"),
        atom(3, "N", (-1.1, -0.7, 0), side=1, charge=1, name="NH2"),
        atom(4, "C", (0, 2.7, 0), side=1, name="CD"),
    ]
    bond(atoms, 0, 1)
    bond(atoms, 0, 2)
    bond(atoms, 0, 3, 2)
    bond(atoms, 1, 4)
    groups = m.charged_groups(m.Structure(atoms), 1)
    assert len(groups) == 1
    assert {a.key[1] for a in groups[0].atoms} == {0, 1, 2, 3}
    assert groups[0].charge == 1
    assert groups[0].label().endswith("/+")


def test_lysine_group():
    m = load_script()
    atoms = [atom(0, "C", (0, 0, 0), side=1, name="CE"), atom(1, "N", (0, 0, 1.5), side=1, charge=1, name="NZ")]
    bond(atoms, 0, 1)
    groups = m.charged_groups(m.Structure(atoms), 1)
    assert len(groups) == 1
    assert [a.key[1] for a in groups[0].atoms] == [1]
    assert groups[0].charge == 1


def test_phosphate_group():
    m = load_script()
    atoms = [
        atom(0, "P", (0, 0, 0), side=1),
        atom(1, "O", (1.5, 0, 0), side=1, charge=-1),
        atom(2, "O", (-1.5, 0, 0), side=1, charge=-1),
        atom(3, "O", (0, 1.5, 0), side=1),
        atom(4, "O", (0, -1.5, 0), side=1),
        atom(5, "C", (0, -2.9, 0), side=1),
    ]
    for j in (1, 2, 3, 4):
        bond(atoms, 0, j)
    bond(atoms, 4, 5)
    groups = m.charged_groups(m.Structure(atoms), 1)
    assert len(groups) == 1
    assert groups[0].charge == -2
    assert {a.key[1] for a in groups[0].atoms} == {0, 1, 2, 3, 4}


def test_no_charges_no_groups():
    m = load_script()
    atoms = [
        atom(0, "C", (0, 0, 0), side=1),
        atom(1, "O", (1.2, 0.5, 0), side=1),
        atom(2, "O", (-1.2, 0.5, 0), side=1),
    ]
    bond(atoms, 0, 1)
    bond(atoms, 0, 2, 2)
    assert m.charged_groups(m.Structure(atoms), 1) == []


def test_metals_constant():
    m = load_script()
    expected = frozenset({"NA", "K", "MG", "CA", "MN", "FE", "CO", "NI", "CU", "ZN"})
    assert expected == m.METALS


def _oxygen_on_carbon(*, o_order, extra_orders=(), o_hydrogen=False, o_charge=0, resn="LIG"):
    """Build a terminal O on a C that has three heavy neighbours and no hydrogens on carbon."""
    atoms = [
        atom(0, "O", (0, 0, 0), side=1, name="O", resn=resn, charge=o_charge),
        atom(1, "C", (1.4, 0, 0), side=1, name="C1", resn=resn),
        atom(2, "C", (2.1, 1.2, 0), side=1, name="C2", resn=resn),
        atom(3, "C", (2.1, -1.2, 0), side=1, name="C3", resn=resn),
    ]
    bond(atoms, 0, 1, o_order)
    bond(atoms, 1, 2)
    bond(atoms, 1, 3)
    if extra_orders:
        bond(atoms, 2, 3, extra_orders[0])
    if o_hydrogen:
        atoms.append(atom(4, "H", (-0.5, 0.8, 0), side=1, name="HO", resn=resn))
        bond(atoms, 0, 4)
    return atoms


def test_hydroxyl_on_sp3_carbon_without_c_h_is_not_sp2():
    m = load_script()
    # An order-2 bond elsewhere in the residue shows that the structure carries bond orders.
    for with_h in (False, True):
        atoms = _oxygen_on_carbon(o_order=1, extra_orders=(2,), o_hydrogen=with_h)
        assert not m.is_sp2_acceptor(m.Structure(atoms), atoms[0])


def test_carbonyl_oxygen_is_sp2():
    m = load_script()
    atoms = _oxygen_on_carbon(o_order=2)
    assert m.is_sp2_acceptor(m.Structure(atoms), atoms[0])


def test_both_carboxylate_oxygens_are_sp2():
    m = load_script()
    atoms = [
        atom(0, "C", (0, 0, 0), side=1, name="CG", resn="ASP"),
        atom(1, "O", (1.1, 0.7, 0), side=1, name="OD1", resn="ASP"),
        atom(2, "O", (1.1, -0.7, 0), side=1, name="OD2", resn="ASP", charge=-1),
        atom(3, "C", (-1.5, 0, 0), side=1, name="CB", resn="ASP"),
    ]
    bond(atoms, 0, 1, 2)
    bond(atoms, 0, 2, 1)
    bond(atoms, 0, 3)
    s = m.Structure(atoms)
    assert m.is_sp2_acceptor(s, atoms[1])
    assert m.is_sp2_acceptor(s, atoms[2])


def test_protonated_carboxylic_oh_is_not_sp2():
    m = load_script()
    atoms = [
        atom(0, "C", (0, 0, 0), side=1, name="CG", resn="ASP"),
        atom(1, "O", (1.1, 0.7, 0), side=1, name="OD1", resn="ASP"),
        atom(2, "O", (1.1, -0.7, 0), side=1, name="OD2", resn="ASP"),
        atom(3, "C", (-1.5, 0, 0), side=1, name="CB", resn="ASP"),
        atom(4, "H", (1.6, -1.4, 0), side=1, name="HD2", resn="ASP"),
    ]
    bond(atoms, 0, 1, 2)
    bond(atoms, 0, 2, 1)
    bond(atoms, 0, 3)
    bond(atoms, 2, 4)
    s = m.Structure(atoms)
    assert m.is_sp2_acceptor(s, atoms[1])
    assert not m.is_sp2_acceptor(s, atoms[2])


def test_residue_without_bond_orders_falls_back_to_neighbour_count():
    m = load_script()
    atoms = _oxygen_on_carbon(o_order=1)
    # The residue has a placed hydrogen (on C2), so the O's count is a placed 0; with none
    # placed, a single-bonded O would read as a hydroxyl and the fallback would not apply.
    atoms.append(atom(5, "H", (2.6, 2.1, 0), side=1, name="H2", resn="LIG"))
    bond(atoms, 2, 4)
    s = m.Structure(atoms)
    assert m.is_sp2_acceptor(s, atoms[0])
    assert not m.is_sp2_acceptor(m.Structure(_oxygen_on_carbon(o_order=1)), atoms[0])
    # The fallback does not apply to an O that carries a hydrogen.
    with_h = _oxygen_on_carbon(o_order=1, o_hydrogen=True)
    assert not m.is_sp2_acceptor(m.Structure(with_h), with_h[0])
