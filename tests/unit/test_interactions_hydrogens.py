import math

import pytest

from support.interactions import atom, bond, load_script


def _mol(elems, bonds, charges=None, *, side=1, resn="LIG", names=None, **kwargs):
    """Build atoms in a row (geometry is irrelevant to counts) and bond them as ``(i, j, order)``."""
    charges = charges or {}
    atoms = [
        atom(
            i,
            e,
            (1.5 * i, 0.0, 0.0),
            side=side,
            name=(names or {}).get(i, f"{e}{i}"),
            resn=resn,
            charge=charges.get(i, 0),
            **kwargs,
        )
        for i, e in enumerate(elems)
    ]
    for i, j, order in bonds:
        bond(atoms, i, j, order)
    return atoms


def _ring(elems, orders, charges=None, *, radius=None, resn="LIG", side=1, first=0):
    """Return a planar polygon of ``elems`` bonded round with ``orders`` (``orders[i]`` joins i to i+1)."""
    n = len(elems)
    radius = radius or {5: 1.19, 6: 1.4}[n]
    charges = charges or {}
    atoms = [
        atom(
            first + i,
            e,
            (radius * math.cos(2 * math.pi * i / n), radius * math.sin(2 * math.pi * i / n), 0.0),
            side=side,
            name=f"{e}{i}",
            resn=resn,
            charge=charges.get(i, 0),
        )
        for i, e in enumerate(elems)
    ]
    for i, order in enumerate(orders):
        bond(atoms, i, (i + 1) % n, order)
    return atoms


def _count(atoms, index, mode="auto"):
    m = load_script()
    s = m.Structure(atoms, mode)
    return s, atoms[index], m.hydrogen_count(s, atoms[index])


@pytest.mark.parametrize(
    ("elems", "bonds", "charges", "expected"),
    [
        pytest.param(["N", "C"], [(0, 1, 1)], {0: 1}, 3, id="lys-nz"),
        pytest.param(["N", "C", "C", "O"], [(0, 1, 1), (0, 2, 1), (2, 3, 2)], {}, 1, id="backbone-n"),
        pytest.param(["N", "C", "C", "C"], [(0, 1, 1), (0, 2, 1), (0, 3, 1)], {}, 0, id="pro-n"),
        pytest.param(["O", "C"], [(0, 1, 1)], {0: -1}, 0, id="carboxylate-o"),
        pytest.param(["O", "C"], [(0, 1, 2)], {}, 0, id="carbonyl-o"),
        pytest.param(["O", "C"], [(0, 1, 1)], {}, 1, id="hydroxyl-o"),
        pytest.param(["N", "C", "C"], [(0, 1, 1), (0, 2, 2)], {}, 0, id="kekule-n"),
        pytest.param(["N", "C", "C"], [(0, 1, 4), (0, 2, 4)], {}, 0, id="aromatic-n"),
        pytest.param(["S", "C"], [(0, 1, 1)], {}, 1, id="cys-sg"),
        pytest.param(["O"], [], {}, 2, id="bare-water-o"),
    ],
)
def test_implicit_counts(elems, bonds, charges, expected):
    atoms = _mol(elems, bonds, charges)
    assert _count(atoms, 0)[2] == expected


@pytest.mark.parametrize("charged", [2, 3], ids=["nh1-double", "nh2-double"])
def test_arg_counts_both_kekule(charged):
    # CZ(0) NE(1) NH1(2) NH2(3) CD(4): the order-2 bond and the +1 sit on the same N.
    other = 5 - charged
    atoms = _mol(
        ["C", "N", "N", "N", "C"],
        [(0, 1, 1), (0, charged, 2), (0, other, 1), (1, 4, 1)],
        {charged: 1},
        resn="ARG",
    )
    m = load_script()
    s = m.Structure(atoms)
    assert [m.hydrogen_count(s, atoms[i]) for i in (2, 3, 1)] == [2, 2, 1]


def _group_counts(elem, orders, charges, *, central="C", resn="LIG"):
    """Count the two terminals of a group ``R-X(-T1)(-T2)``: central atom 0, terminals 1 and 2, R at 3."""
    atoms = _mol(
        [central, elem, elem, "C"],
        [(0, 1, orders[0]), (0, 2, orders[1]), (0, 3, 1)],
        charges,
        resn=resn,
    )
    m = load_script()
    s = m.Structure(atoms)
    return s, atoms, [m.hydrogen_count(s, atoms[i]) for i in (1, 2)]


@pytest.mark.parametrize(
    ("orders", "charges"),
    [
        pytest.param((1, 2), {1: -1}, id="charge-on-single-bonded-o"),
        pytest.param((1, 2), {2: -1}, id="charge-on-double-bonded-o"),
        pytest.param((4, 4), {1: -1}, id="two-order-4-bonds"),
    ],
)
def test_carboxylate_oxygens_count_zero(orders, charges):
    _s, _atoms, counts = _group_counts("O", orders, charges)
    assert counts == [0, 0]


@pytest.mark.parametrize(
    ("orders", "charges"),
    [
        pytest.param((1, 2), {2: 1}, id="charge-on-double-bonded-n"),
        pytest.param((1, 2), {1: 1}, id="charge-on-single-bonded-n"),
        pytest.param((4, 4), {1: 1}, id="two-order-4-bonds"),
    ],
)
def test_amidinium_nitrogens_count_two_and_do_not_accept(orders, charges):
    m = load_script()
    s, atoms, counts = _group_counts("N", orders, charges)
    assert counts == [2, 2]
    assert not m.is_acceptor(s, atoms[1])
    assert not m.is_acceptor(s, atoms[2])


def test_neutral_carboxylic_acid_keeps_its_hydroxyl():
    _s, _atoms, counts = _group_counts("O", (1, 2), {})
    assert counts == [1, 0]


def _phosphorus_counts(orders, charges, *, ester=False):
    """Count the terminal O of a P centre; with ``ester`` the first O also bonds a C and is not terminal."""
    elems = ["P"] + ["O"] * len(orders) + (["C"] if ester else [])
    bonds = [(0, i + 1, o) for i, o in enumerate(orders)]
    if ester:
        bonds.append((1, len(orders) + 1, 1))
    atoms = _mol(elems, bonds, charges)
    m = load_script()
    s = m.Structure(atoms)
    first = 2 if ester else 1
    return [m.hydrogen_count(s, atoms[i]) for i in range(first, len(orders) + 1)]


def test_phosphate_monoester_monoanion_keeps_one_hydroxyl():
    # Ester O (1), P=O (2), P-O- (3), P-OH (4).
    assert _phosphorus_counts((1, 2, 1, 1), {3: -1}, ester=True) == [0, 0, 1]


def test_hydrogen_phosphate_dianion_has_one_hydroxyl():
    counts = _phosphorus_counts((2, 1, 1, 1), {2: -1, 3: -1})
    assert sorted(counts) == [0, 0, 0, 1]


def test_dihydrogen_phosphate_has_two_hydroxyls():
    counts = _phosphorus_counts((2, 1, 1, 1), {2: -1})
    assert sorted(counts) == [0, 0, 1, 1]


def test_carboxylate_with_placed_hydrogen_keeps_placed_counts():
    atoms = _mol(
        ["C", "O", "O", "C", "H"],
        [(0, 1, 1), (0, 2, 2), (0, 3, 1), (1, 4, 1)],
        {2: -1},
    )
    m = load_script()
    s = m.Structure(atoms)
    assert [m.hydrogen_count(s, atoms[i]) for i in (1, 2)] == [1, 0]


def _indole(bond_order):
    """Return a planar indole (hexagon fused with a pentagon) and the NE1 index.

    Ring bonds are Kekule when ``bond_order`` is ``None``, otherwise all ``bond_order``.
    """
    hexagon = [(1.4 * math.cos(math.radians(60 * i)), 1.4 * math.sin(math.radians(60 * i))) for i in range(6)]
    c5 = (2.1759 * math.cos(math.radians(30)), 2.1759 * math.sin(math.radians(30)))
    penta = [
        (c5[0] + 1.191 * math.cos(math.radians(174 + 72 * k)), c5[1] + 1.191 * math.sin(math.radians(174 + 72 * k)))
        for k in range(5)
    ]
    # hexagon[0] is penta[1] (CD2) and hexagon[1] is penta[0] (CE2); the chain CD2-CG-CD1-NE1-CE2 is 1, 2, 3, 4, 0.
    coords = [*hexagon, penta[2], penta[3], penta[4]]
    elems = ["C"] * 8 + ["N"]
    atoms = [
        atom(i, e, (x, y, 0.0), side=1, name=f"{e}{i}", resn="TRP", resi="9")
        for i, (e, (x, y)) in enumerate(zip(elems, coords, strict=True))
    ]
    pairs = [
        (0, 1, 2),
        (1, 2, 1),
        (2, 3, 2),
        (3, 4, 1),
        (4, 5, 2),
        (5, 0, 1),
        (0, 6, 1),
        (6, 7, 2),
        (7, 8, 1),
        (8, 1, 1),
    ]
    for i, j, order in pairs:
        bond(atoms, i, j, order if bond_order is None else bond_order)
    return atoms, 8


@pytest.mark.parametrize("order", [None, 4], ids=["kekule", "aromatic"])
def test_trp_ne1_counts_one(order):
    atoms, ne1 = _indole(order)
    m = load_script()
    s = m.Structure(atoms)
    assert len(m.perception_rings(s)) == 2
    assert m.hydrogen_count(s, atoms[ne1]) == 1
    assert not m.is_tautomer_unknown(s, atoms[ne1])


def _imidazole(charges=None):
    # Ring order ND1(0) CE1(1) NE2(2) CD2(3) CG(4); Kekule gives ND1 no H by count and NE2 one.
    return _ring(["N", "C", "N", "C", "C"], [2, 1, 1, 2, 1], charges, resn="HIS")


def test_neutral_his_tautomer_unknown():
    m = load_script()
    atoms = _imidazole()
    s = m.Structure(atoms)
    for i in (0, 2):
        assert m.is_tautomer_unknown(s, atoms[i])
        assert m.is_donor(s, atoms[i])
        assert m.is_acceptor(s, atoms[i])
        assert m.hydrogen_count(s, atoms[i]) == 1


def test_charged_his_both_donors():
    m = load_script()
    atoms = _imidazole({0: 1})
    s = m.Structure(atoms)
    for i in (0, 2):
        assert m.hydrogen_count(s, atoms[i]) == 1
        assert not m.is_tautomer_unknown(s, atoms[i])
        assert m.is_donor(s, atoms[i])
        assert not m.is_acceptor(s, atoms[i])


@pytest.mark.parametrize("orders", [[1] * 5, [2, 1, 1, 2, 1]], ids=["no-orders", "kekule"])
def test_oxazole_n_counts_zero(orders):
    # O(0) C(1) N(2) C(3) C(4): the ring O makes the N count 0 whatever the bond orders say.
    atoms = _ring(["O", "C", "N", "C", "C"], orders)
    assert _count(atoms, 2)[2] == 0


@pytest.mark.parametrize(("charges", "count", "donor"), [({2: 1}, 1, True), ({}, 0, False)], ids=["cation", "neutral"])
def test_thiazole_n_counts_one_when_cationic(charges, count, donor):
    # S(0) C(1) N(2) C(3) C(4): an N-protonated thiazolium N carries the H; a neutral thiazole N has none.
    atoms = _ring(["S", "C", "N", "C", "C"], [1, 2, 1, 2, 1], charges)
    m = load_script()
    s = m.Structure(atoms)
    assert m.hydrogen_count(s, atoms[2]) == count
    assert m.is_donor(s, atoms[2]) is donor


def test_n_methylthiazolium_is_unchanged():
    # The methyl gives the ring N a third heavy neighbour, so the ring rule leaves it at 0.
    atoms = _ring(["S", "C", "N", "C", "C"], [1, 2, 1, 2, 1], {2: 1})
    atoms.append(atom(10, "C", (-2.6, 0.0, 0.0), side=1, name="CM"))
    bond(atoms, 2, 5, 1)
    assert _count(atoms, 2)[2] == 0


def test_n_methylimidazole_free_n_is_acceptor():
    m = load_script()
    # 1-methylimidazole: ring N1(0) C2(1) N3(2) C4(3) C5(4), methyl C on N1.
    atoms = _ring(["N", "C", "N", "C", "C"], [1, 2, 1, 2, 1])
    methyl = atom(10, "C", (2.6, 0.0, 0.0), side=1, name="CM")
    atoms.append(methyl)
    bond(atoms, 0, 5, 1)
    s = m.Structure(atoms)
    assert m.hydrogen_count(s, atoms[2]) == 0
    assert not m.is_tautomer_unknown(s, atoms[2])
    assert m.is_acceptor(s, atoms[2])
    assert not m.is_donor(s, atoms[2])
    # The cationic ring (1-methylimidazolium, +1 on N3) puts the H on N3.
    charged = _ring(["N", "C", "N", "C", "C"], [1, 2, 1, 2, 1], {2: 1})
    charged.append(atom(10, "C", (2.6, 0.0, 0.0), side=1, name="CM"))
    bond(charged, 0, 5, 1)
    assert _count(charged, 2)[2] == 1


def test_pyridine_without_orders_counts_zero():
    m = load_script()
    atoms = _ring(["N", "C", "C", "C", "C", "C"], [1] * 6)
    s = m.Structure(atoms)
    assert m.perception_rings(s)
    assert m.hydrogen_count(s, atoms[0]) == 0
    assert m.is_acceptor(s, atoms[0])
    charged = _ring(["N", "C", "C", "C", "C", "C"], [1] * 6, {0: 1})
    assert _count(charged, 0)[2] == 1


def test_pyridone_nh_counts_one():
    m = load_script()
    atoms = _ring(["N", "C", "C", "C", "C", "C"], [1, 1, 2, 1, 2, 1])
    # C2 carries the carbonyl oxygen outside the ring.
    o = atom(10, "O", (2.4 * math.cos(math.radians(60)), 2.4 * math.sin(math.radians(60)), 0.0), side=1, name="O2")
    atoms.append(o)
    bond(atoms, 1, 6, 2)
    s = m.Structure(atoms)
    assert m.perception_rings(s)
    assert m.hydrogen_count(s, atoms[0]) == 1


def _ser_residue(*, with_h=True):
    """CA(0) CB(1) OG(2) [HG(3)] C(4) O(5) OD(6), a Ser-like residue with an extra hydroxyl OD."""
    atoms = _mol(
        ["C", "C", "O", "H", "C", "O", "O"],
        [(0, 1, 1), (1, 2, 1), (2, 3, 1), (0, 4, 1), (4, 5, 2), (4, 6, 1)],
        resn="SER",
        names={0: "CA", 1: "CB", 2: "OG", 3: "HG", 4: "C", 5: "O", 6: "OD"},
    )
    if not with_h:
        return _drop_h(atoms)
    return atoms


def _drop_h(atoms):
    kept = [a for a in atoms if a.elem != "H"]
    hydrogens = {a.key for a in atoms if a.elem == "H"}
    for a in kept:
        a.neighbors = [(k, o) for k, o in a.neighbors if k not in hydrogens]
    return kept


@pytest.mark.parametrize("mode", ["auto", "explicit"])
def test_placed_counts_win_in_protonated_residue(mode):
    m = load_script()
    atoms = _ser_residue()
    s = m.Structure(atoms, mode)
    counts = {a.name: m.hydrogen_count(s, a) for a in atoms}
    assert counts["OG"] == 1
    assert counts["O"] == 0
    # A placed count of zero is final in a protonated residue: OD would read as a hydroxyl otherwise.
    assert counts["OD"] == 0
    assert counts["CB"] == 2


def test_heavy_mode_ignores_placed_h():
    m = load_script()
    atoms = _ser_residue()
    s = m.Structure(atoms, "heavy")
    assert s.hydrogen_mode == "heavy"
    assert {a.name: m.hydrogen_count(s, a) for a in atoms if a.elem == "O"} == {"OG": 1, "O": 0, "OD": 1}
    stripped = _ser_residue(with_h=False)
    s = m.Structure(stripped, "heavy")
    assert {a.name: m.hydrogen_count(s, a) for a in stripped if a.elem == "O"} == {"OG": 1, "O": 0, "OD": 1}


def _segment_ser(first, segi, *, with_h=False, double=False):
    """CA CB OG [HG] of one Ser-like residue in segment ``segi``; ``double`` adds a C=O."""
    elems = ["C", "C", "O"] + (["H"] if with_h else []) + (["C", "O"] if double else [])
    names = ["CA", "CB", "OG"] + (["HG"] if with_h else []) + (["C", "O"] if double else [])
    atoms = [
        atom(first + i, e, (1.5 * i, 0.0, 0.0), side=1, name=n, resn="SER", resi="5", chain="A", segi=segi)
        for i, (e, n) in enumerate(zip(elems, names, strict=True))
    ]
    bond(atoms, 0, 1)
    bond(atoms, 1, 2)
    if with_h:
        bond(atoms, 2, 3)
    if double:
        bond(atoms, 0, len(atoms) - 2)
        bond(atoms, len(atoms) - 2, len(atoms) - 1, 2)
    return atoms


def test_segments_do_not_share_residue_stats():
    m = load_script()
    seg_a = _segment_ser(0, "SA", with_h=True)
    seg_b = _segment_ser(10, "SB")
    s = m.Structure(seg_a + seg_b)
    # Segment B has no placed H, so its OG keeps the implicit count instead of inheriting A's zero.
    assert m.hydrogen_count(s, seg_a[2]) == 1
    assert m.hydrogen_count(s, seg_b[2]) == 1

    with_order = _segment_ser(20, "SA", double=True)
    singles = _segment_ser(30, "SB", double=True)
    for a in singles:
        a.neighbors = [(k, 1) for k, _o in a.neighbors]
    s = m.Structure(with_order + singles)
    assert not m.lacks_bond_orders(s, with_order[0])
    assert m.lacks_bond_orders(s, singles[0])


def test_structure_default_mode_is_auto():
    m = load_script()
    assert m.Structure([]).hydrogen_mode == "auto"
    assert m.HYDROGEN_MODES == ("auto", "explicit", "heavy")


def test_lacks_bond_orders():
    m = load_script()
    singles = _mol(["C", "O"], [(0, 1, 1)])
    assert m.lacks_bond_orders(m.Structure(singles), singles[1])
    carbonyl = _mol(["C", "O"], [(0, 1, 2)])
    assert not m.lacks_bond_orders(m.Structure(carbonyl), carbonyl[1])
    water = _mol(["O", "H", "H"], [(0, 1, 1), (0, 2, 1)], resn="HOH", water=True)
    assert not m.lacks_bond_orders(m.Structure(water), water[0])
    lone = _mol(["O"], [])
    assert not m.lacks_bond_orders(m.Structure(lone), lone[0])


def test_perception_context_amide_n():
    m = load_script()
    # A backbone N on side 1 with its carbonyl neighbour on side 0, and a ring split across sides.
    peptide = _mol(["N", "C", "C", "O"], [(0, 1, 1), (0, 2, 1), (2, 3, 2)], resn="GLY")
    for a in peptide[1:]:
        a.side = 0
    s, n, count = _count(peptide, 0)
    assert count == 1
    # Only the side-0 carbonyl C's C=O makes the N planar; the count above does not read it.
    assert m.is_planar_n(s, n)
    assert len(m.virtual_hydrogens(s, n)) == 1
    ring = _ring(["C"] * 6, [2, 1, 2, 1, 2, 1], resn="PHE")
    for a in ring[3:]:
        a.side = 0
    s = m.Structure(ring)
    assert m.aromatic_rings(s, 1) == []
    (found,) = m.perception_rings(s)
    assert {a.side for a in found.atoms} == {0, 1}
    assert m.perception_rings(s) is m.perception_rings(s)


def test_compose_note_splits_joined_parts():
    m = load_script()
    assert m.compose_note(["graded from heavy atoms; tautomer unknown", "either may donate"]) == (
        "graded from heavy atoms; either may donate; tautomer unknown"
    )
    assert m.compose_note(["shorter than typical; check for a clash", "virtual H"]) == (
        "virtual H; shorter than typical; check for a clash"
    )


def test_compose_note_order():
    m = load_script()
    parts = ["charge-assisted", "bond orders missing", "graded from heavy atoms", "either may donate", ""]
    assert m.compose_note(parts) == "graded from heavy atoms; either may donate; bond orders missing; charge-assisted"
    assert m.compose_note(["a", "tautomer unknown", "a", "virtual H"]) == "virtual H; tautomer unknown; a"
    assert m.compose_note([]) == ""


def test_perception_notes():
    m = load_script()
    imidazole = _imidazole()
    s = m.Structure(imidazole)
    assert m.perception_notes(s, [imidazole[0]]) == ["tautomer unknown"]
    ligand = _mol(["C", "O", "C"], [(0, 1, 1), (0, 2, 1)])
    s = m.Structure(ligand)
    assert m.perception_notes(s, [ligand[1]]) == ["bond orders missing"]
    assert m.perception_notes(s, [ligand[0]]) == []
    backbone = _mol(["N", "C", "C", "O"], [(0, 1, 1), (1, 2, 1), (2, 3, 2)], resn="GLY", protein=True)
    s = m.Structure(backbone)
    assert m.perception_notes(s, [backbone[3]]) == []


def test_hydroxyl_sp2_by_bond_order():
    m = load_script()
    # C(0) with neighbours O(1), C(2), C(3); a C=O elsewhere in the residue gives it bond orders.
    atoms = _mol(
        ["C", "O", "C", "C", "C", "O"],
        [(0, 1, 1), (0, 2, 1), (0, 3, 1), (3, 4, 1), (4, 5, 2)],
    )
    s = m.Structure(atoms)
    assert not m.is_sp2_acceptor(s, atoms[1])
    assert m.is_sp2_acceptor(s, atoms[5])


# --- Virtual-H and heavy-atom hydrogen-bond grading (Task 9) -------------------------------------

# The heavy-atom hydrogen-bond table of the spec, transcribed band by band.
HEAVY_TABLE = {
    "d_a": (("poor", 0.0, 2.5), ("medium", 2.5, 2.6), ("good", 2.6, 3.0), ("medium", 3.0, 3.3), ("poor", 3.3, 3.6)),
    "xda": (
        ("poor", 68.5, 75.5),
        ("medium", 75.5, 89.5),
        ("good", 89.5, 129.5),
        ("medium", 129.5, 143.5),
        ("poor", 143.5, 150.5),
    ),
    "dax": (("medium", 90.0, 110.0), ("good", 110.0, 150.0), ("medium", 150.0, 180.0)),
    "oop": (("good", 0.0, 25.0), ("medium", 25.0, 40.0), ("poor", 40.0, 90.0)),
}
HEAVY_GOOD = {"d_a": 2.8, "xda": [109.5], "dax": [120.0], "oop": 10.0}


def _polar(a, deg, length):
    """Return the offset of length ``length`` at ``deg`` degrees from +x in the xy plane."""
    r = math.radians(deg)
    return (length * math.cos(r), length * math.sin(r), 0.0)


def _plus(a, b):
    return tuple(x + y for x, y in zip(a, b, strict=True))


def _heavy_pair(*, d_a=2.8, xda=109.5, dax=120.0, donor="hydroxyl", acc_charge=0, donor_charge=0):
    """Return a donor with no H at the origin and a carbonyl-type acceptor ``d_a`` away on +x."""
    m = load_script()
    a_pos = (d_a, 0.0, 0.0)
    if donor == "water":
        atoms = [atom(0, "O", (0, 0, 0), side=1, name="OW", resn="HOH", water=True)]
    elif donor == "lysine":
        atoms = [atom(0, "N", (0, 0, 0), side=1, name="NZ", resn="LYS", charge=donor_charge)]
        atoms.append(atom(1, "C", _polar(0, xda, 1.5), side=1, name="CE", resn="LYS"))
        bond(atoms, 0, 1)
    else:
        atoms = [atom(0, "O", (0, 0, 0), side=1, name="OH", resn="DON")]
        atoms.append(atom(1, "C", _polar(0, xda, 1.43), side=1, name="C", resn="DON"))
        bond(atoms, 0, 1)
    first = len(atoms)
    toward_donor = 180.0
    atoms.append(atom(10, "O", a_pos, side=2, name="OA", resn="ACC", resi="2", charge=acc_charge))
    atoms.append(
        atom(11, "C", _plus(a_pos, _polar(0, toward_donor - dax, 1.25)), side=2, name="CA", resn="ACC", resi="2")
    )
    bond(atoms, first, first + 1, 1 if acc_charge else 2)
    if acc_charge:
        # The second carboxylate O makes the anionic group; it points away from the donor.
        atoms.append(
            atom(12, "O", _plus(atoms[first + 1].coord, _polar(0, 20.0, 1.25)), side=2, name="OB", resn="ACC", resi="2")
        )
        bond(atoms, first + 1, first + 2, 2)
    return m, m.Structure(atoms), atoms


def _heavy_rows(**kwargs):
    m, s, _atoms = _heavy_pair(**kwargs)
    return m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)))


def test_hbond_heavy_criteria_table():
    assert load_script().CRITERIA["hbond_heavy"] == HEAVY_TABLE


@pytest.mark.parametrize(
    ("key", "grade", "low"),
    [(key, grade, low) for key, bands in HEAVY_TABLE.items() for grade, low, _high in bands],
)
def test_grade_hbond_heavy_band_edges(key, grade, low):
    m = load_script()
    values = {**HEAVY_GOOD}
    values[key] = [low] if key in ("xda", "dax") else low
    assert m.grade_hbond_heavy(**values) == grade


@pytest.mark.parametrize(
    ("kwargs", "grade"),
    [
        ({"xda": 68.5}, "poor"),
        ({"xda": 75.5}, "medium"),
        ({"xda": 89.5}, "good"),
        ({"xda": 129.5}, "medium"),
        ({"xda": 143.5}, "poor"),
        ({"xda": 150.5}, None),
        ({"xda": 68.4}, None),
        ({"dax": 89.0}, None),
        ({"d_a": 3.6}, None),
    ],
)
def test_hbond_heavy_band_edges(kwargs, grade):
    rows = _heavy_rows(**kwargs)
    assert [r.grade for r in rows] == ([grade] if grade else [])
    if grade:
        assert "graded from heavy atoms" in rows[0].note
        assert rows[0].measures["xda"] == pytest.approx(kwargs.get("xda", 109.5))


def _oop_pair(oop):
    """Return a hydroxyl donor and a carbonyl acceptor whose plane makes ``oop`` degrees with the D...A line.

    The acceptor sits at the origin with its carbonyl C and two further C neighbours in the xy
    plane; the donor is lifted ``oop`` degrees out of that plane. D...A is 2.8 and D...A-X is 120.
    """
    m = load_script()
    lift = math.radians(oop)
    u = (math.cos(lift), 0.0, math.sin(lift))
    phi = math.degrees(math.acos(-0.5 / math.cos(lift)))
    anchor = _polar(0, phi, 1.25)
    donor_pos = tuple(2.8 * c for c in u)
    # The donor's C lies at 109.5 degrees from the D->A direction, tilted towards +y, so X-D...A is exact.
    back = tuple(-c for c in u)
    along, across = math.cos(math.radians(109.5)), math.sin(math.radians(109.5))
    d_c = tuple(p + 1.43 * (along * b + across * v) for p, b, v in zip(donor_pos, back, (0.0, 1.0, 0.0), strict=True))
    atoms = [
        atom(0, "O", donor_pos, side=1, name="OH", resn="DON"),
        atom(1, "C", d_c, side=1, name="C", resn="DON"),
        atom(10, "O", (0.0, 0.0, 0.0), side=2, name="OA", resn="ACC", resi="2"),
        atom(11, "C", anchor, side=2, name="CA", resn="ACC", resi="2"),
        atom(12, "C", _plus(anchor, (1.3, 0.0, 0.0)), side=2, name="CB", resn="ACC", resi="2"),
        atom(13, "C", _plus(anchor, (0.0, -1.3, 0.0)), side=2, name="CC", resn="ACC", resi="2"),
    ]
    bond(atoms, 0, 1)
    bond(atoms, 2, 3, 2)
    bond(atoms, 3, 4)
    bond(atoms, 3, 5)
    return m, m.Structure(atoms)


# Angles sit 1e-6 above the edge because an angle recomputed from coordinates is not exact.
_NUDGE = 1e-6
_DETECTOR_EDGES = [
    ("d_a", 2.4, "poor"),
    ("d_a", 2.5, "medium"),
    ("d_a", 2.6, "good"),
    ("d_a", 3.0, "medium"),
    ("d_a", 3.3, "poor"),
    ("dax", 90.0 + _NUDGE, "medium"),
    ("dax", 110.0 + _NUDGE, "good"),
    ("dax", 150.0 + _NUDGE, "medium"),
    ("oop", 25.0 + _NUDGE, "medium"),
    ("oop", 40.0 + _NUDGE, "poor"),
]


@pytest.mark.parametrize(("key", "value", "grade"), _DETECTOR_EDGES)
def test_detector_heavy_band_edges(key, value, grade):
    if key == "oop":
        m, s = _oop_pair(value)
        rows = m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)))
    else:
        rows = _heavy_rows(**{key: value})
    (row,) = rows
    assert row.grade == grade
    assert row.measures[key] == pytest.approx(value, abs=1e-4)


def test_water_donor_has_no_xda():
    (row,) = _heavy_rows(donor="water")
    assert row.grade == "good"
    assert "xda" not in row.measures
    assert row.measures["d_a"] == pytest.approx(2.8)


def test_heavy_charge_assisted_short():
    (row,) = _heavy_rows(donor="lysine", donor_charge=1, acc_charge=-1, d_a=2.4)
    assert row.grade == "medium"
    assert "short charge-assisted (Steiner strong)" in row.note


def _two_hydroxyls(donor_angle=109.5, acceptor_angle=109.5, *, swap=False):
    """Return two hydroxyls 2.8 A apart; ``swap`` exchanges which one is on side 1.

    The O-C bond of the first makes ``donor_angle`` with the O..O line and that of the second
    makes ``acceptor_angle``, so the two directions grade the same but measure differently.
    """
    side_a, side_b = (2, 1) if swap else (1, 2)
    atoms = [
        atom(0, "O", (0, 0, 0), side=side_a, name="O1", resn="ONE"),
        atom(1, "C", _polar(0, donor_angle, 1.43), side=side_a, name="C1", resn="ONE"),
        atom(2, "O", (2.8, 0, 0), side=side_b, name="O2", resn="TWO", resi="2"),
        atom(
            3,
            "C",
            _plus((2.8, 0, 0), _polar(0, 180.0 - acceptor_angle, 1.43)),
            side=side_b,
            name="C2",
            resn="TWO",
            resi="2",
        ),
    ]
    bond(atoms, 0, 1)
    bond(atoms, 2, 3)
    return atoms


def test_two_hydroxyls_one_row():
    m = load_script()
    atoms = _two_hydroxyls()
    s = m.Structure(atoms)
    (row,) = m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)))
    assert row.atoms1 == (atoms[0].label(),)
    assert row.atoms2 == (atoms[2].label(),)
    assert (row.end1, row.end2) == (atoms[0].key, atoms[2].key)
    assert "either may donate" in row.note
    assert row.note.index("graded from heavy atoms") < row.note.index("either may donate")


def test_two_hydroxyls_swap_symmetric():
    m = load_script()
    rows = []
    for swap in (False, True):
        atoms = _two_hydroxyls(115.0, 125.0, swap=swap)
        s = m.Structure(atoms)
        (row,) = m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)))
        assert row.grade == "good"
        assert {row.end1, row.end2} == {atoms[0].key, atoms[2].key}
        # O1 has the lower key, so it donates in both runs: the worst X-D..A is its 115 degrees.
        assert row.measures["xda"] == pytest.approx(115.0)
        assert row.measures["dax"] == pytest.approx(125.0)
        rows.append(row)
    first, second = rows
    assert set(first.atoms1 + first.atoms2) == set(second.atoms1 + second.atoms2)
    assert first.measures == pytest.approx(second.measures)
    # Only the sides differ, so the drawn ends are mirrored.
    assert (first.end1, first.end2) == (second.end2, second.end1)


_IMIDAZOLE_ORDERS = (1, 2, 1, 2, 1)  # N, C, N, C, C with ring N at index 0 and 2: neutral, tautomer unknown.


def _facing_n3(ring_side, other_side, *, other_ring):
    """Return a neutral imidazole and a partner 2.8 A out along the bisector of its N at index 2.

    The partner is a hydroxyl, or a second imidazole turned to face the first with its own
    index-2 N when ``other_ring`` is true.
    """
    ring = _ring(["N", "C", "N", "C", "C"], _IMIDAZOLE_ORDERS, side=ring_side, resn="HIS")
    nx, ny, _z = ring[2].coord
    norm = math.hypot(nx, ny)
    ux, uy = nx / norm, ny / norm
    target = (nx + 2.8 * ux, ny + 2.8 * uy, 0.0)
    if other_ring:
        partner = _ring(["N", "C", "N", "C", "C"], _IMIDAZOLE_ORDERS, side=other_side, resn="HIS", first=10)
        shift = (2 * nx + 2.8 * ux, 2 * ny + 2.8 * uy)
        for a in partner:
            a.resi = "2"
            a.coord = (shift[0] - a.coord[0], shift[1] - a.coord[1], 0.0)
        return ring + partner
    back = math.degrees(math.atan2(-uy, -ux)) + 109.5
    atoms = [
        atom(10, "O", target, side=other_side, name="OH", resn="OHL", resi="2"),
        atom(11, "C", _plus(target, _polar(0, back, 1.43)), side=other_side, name="CX", resn="OHL", resi="2"),
    ]
    bond(atoms, 0, 1)
    return ring + atoms


def _rows(atoms):
    m = load_script()
    s = m.Structure(atoms)
    return m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)))


@pytest.mark.parametrize("swap", [False, True], ids=["ring-side-1", "ring-side-2"])
def test_hydroxyl_and_neutral_imidazole_give_one_row(swap):
    atoms = _facing_n3(2 if swap else 1, 1 if swap else 2, other_ring=False)
    ring_n = atoms[2]
    pair = [r for r in _rows(atoms) if {r.end1, r.end2} == {ring_n.key, ("m", 10)}]
    assert len(pair) == 1
    assert "either may donate" in pair[0].note


def _misplaced_hydroxyl():
    """Return a hydroxyl whose placed H is at H...A 1.98 and H...A-X 89 degrees, as in 1HSG's MK1."""
    h = (1.98, 0.0, 0.0)
    d = _plus(h, _polar(0, 30.0, 0.97))
    to_h = (h[0] - d[0], h[1] - d[1])
    norm = math.hypot(*to_h)
    turn = math.radians(109.5)
    ux, uy = to_h[0] / norm, to_h[1] / norm
    c = _plus(
        d, (1.43 * (ux * math.cos(turn) - uy * math.sin(turn)), 1.43 * (ux * math.sin(turn) + uy * math.cos(turn)), 0)
    )
    atoms = [
        atom(0, "O", d, side=1, name="O4", resn="MK1"),
        atom(1, "H", h, side=1, name="HO4", resn="MK1"),
        atom(2, "C", c, side=1, name="C4", resn="MK1"),
        atom(10, "O", (0, 0, 0), side=2, name="OD2", resn="ASP", resi="25"),
        atom(11, "C", _polar(0, -89.0, 1.25), side=2, name="CG", resn="ASP", resi="25"),
    ]
    bond(atoms, 0, 1)
    bond(atoms, 0, 2)
    bond(atoms, 3, 4, 2)
    return atoms


def test_auto_finds_misplaced_hydroxyl():
    m = load_script()
    atoms = _misplaced_hydroxyl()
    s = m.Structure(atoms, "auto")
    (row,) = m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)))
    assert "graded from heavy atoms" in row.note
    assert (row.end1, row.end2) == (atoms[0].key, atoms[3].key)
    explicit = m.Structure(_misplaced_hydroxyl(), "explicit")
    assert m.detect_hbond(explicit, m.Grid(explicit.side(1) + explicit.side(2))) == []


def _backbone_nh(*, hydrogen=False, acceptor_distance=2.9):
    """Return a backbone N (with or without its H) and a carbonyl O on its external bisector."""
    atoms = [
        atom(0, "N", (0, 0, 0), side=1, name="N", resn="GLY", resi="2", protein=True),
        atom(1, "C", _polar(0, -58.5, 1.46), side=1, name="CA", resn="GLY", resi="2", protein=True),
        atom(2, "C", _polar(0, 58.5, 1.33), side=0, name="C", resn="GLY", resi="1", protein=True),
        atom(
            3,
            "O",
            _plus(_polar(0, 58.5, 1.33), _polar(0, 0.0, 1.23)),
            side=0,
            name="O",
            resn="GLY",
            resi="1",
            protein=True,
        ),
        atom(
            4,
            "C",
            _plus(_polar(0, -58.5, 1.46), _polar(0, -60.0, 1.52)),
            side=1,
            name="C",
            resn="GLY",
            resi="2",
            protein=True,
        ),
        atom(
            5,
            "O",
            _plus(_plus(_polar(0, -58.5, 1.46), _polar(0, -60.0, 1.52)), _polar(0, 0.0, 1.23)),
            side=1,
            name="O",
            resn="GLY",
            resi="2",
            protein=True,
        ),
        atom(10, "O", (-acceptor_distance, 0, 0), side=2, name="OA", resn="ACC", resi="5"),
        atom(
            11, "C", _plus((-acceptor_distance, 0, 0), _polar(0, 120.0, 1.23)), side=2, name="CA", resn="ACC", resi="5"
        ),
    ]
    bond(atoms, 0, 1)
    bond(atoms, 0, 2)
    bond(atoms, 2, 3, 2)
    bond(atoms, 1, 4)
    bond(atoms, 4, 5, 2)
    bond(atoms, 6, 7, 2)
    if hydrogen:
        atoms.append(atom(20, "H", (-1.01, 0, 0), side=1, name="H", resn="GLY", resi="2", protein=True))
        bond(atoms, 0, len(atoms) - 1)
    return atoms


def test_virtual_backbone_nh():
    m = load_script()
    atoms = _backbone_nh()
    s = m.Structure(atoms)
    (row,) = m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)))
    assert row.grade == "good"
    assert row.note == "virtual H"
    assert row.end1 == atoms[0].key
    assert row.atoms1 == (atoms[0].label(),)
    (h,) = m.virtual_hydrogens(s, atoms[0])
    assert m.dist(h, atoms[0].coord) == pytest.approx(1.01)
    plane = m.cross(m.sub(atoms[2].coord, atoms[0].coord), m.sub(atoms[1].coord, atoms[0].coord))
    assert m.dot(plane, m.sub(h, atoms[0].coord)) == pytest.approx(0.0, abs=1e-9)
    assert m.donor_kind(s, atoms[0]) == "virtual"


def test_placed_nh_used_under_auto():
    m = load_script()
    atoms = _backbone_nh(hydrogen=True)
    s = m.Structure(atoms)
    assert m.donor_kind(s, atoms[0]) == "placed"
    (row,) = m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)))
    assert row.atoms1 == (atoms[0].label(), atoms[-1].label())
    assert row.end1 == atoms[-1].key
    assert row.note == ""


def test_trusted_hydrogens_by_mode():
    m = load_script()
    atoms = _backbone_nh(hydrogen=True)
    for mode, expected in (("auto", 1), ("explicit", 1), ("heavy", 0)):
        s = m.Structure(atoms, mode)
        assert len(m.trusted_hydrogens(s, atoms[0])) == expected
    misplaced = _misplaced_hydroxyl()
    assert m.trusted_hydrogens(m.Structure(misplaced, "auto"), misplaced[0]) == []
    assert len(m.trusted_hydrogens(m.Structure(misplaced, "explicit"), misplaced[0])) == 1


def test_virtual_arg_nh2_pair():
    m = load_script()
    # CZ(0) NE(1) NH1(2) NH2(3) CD(4), in the xy plane.
    atoms = _mol(["C", "N", "N", "N", "C"], [(0, 1, 1), (0, 2, 2), (0, 3, 1), (1, 4, 1)], {2: 1}, resn="ARG")
    for i, deg in ((1, 90.0), (2, 210.0), (3, 330.0)):
        atoms[i].coord = _polar(0, deg, 1.33)
    atoms[0].coord = (0.0, 0.0, 0.0)
    atoms[4].coord = _plus(atoms[1].coord, _polar(0, 150.0, 1.46))
    s = m.Structure(atoms)
    pair = m.virtual_hydrogens(s, atoms[3])
    assert len(pair) == 2 == m.hydrogen_count(s, atoms[3])
    n, cz = atoms[3].coord, atoms[0].coord
    for h in pair:
        assert m.dist(h, n) == pytest.approx(1.01)
        assert m.angle(h, n, cz) == pytest.approx(120.0)
        assert h[2] == pytest.approx(0.0, abs=1e-9)
    assert m.donor_kind(s, atoms[3]) == "virtual"


def _arg_with_acceptor(m, acceptor_deg=20.0):
    """Return an Arg-like guanidinium with its NH2 (index 3) and a carbonyl acceptor on side 2."""
    atoms = _mol(["C", "N", "N", "N", "C"], [(0, 1, 1), (0, 2, 2), (0, 3, 1), (1, 4, 1)], {2: 1}, resn="ARG")
    for i, deg in ((1, 90.0), (2, 210.0), (3, 330.0)):
        atoms[i].coord = _polar(0, deg, 1.33)
    atoms[0].coord = (0.0, 0.0, 0.0)
    atoms[4].coord = _plus(atoms[1].coord, _polar(0, 150.0, 1.46))
    position = _plus(atoms[3].coord, _polar(0, acceptor_deg, 2.9))
    atoms.append(atom(10, "O", position, side=2, name="OA", resn="ACC", resi="2"))
    atoms.append(
        atom(11, "C", _plus(position, _polar(0, acceptor_deg + 60.0, 1.25)), side=2, name="CA", resn="ACC", resi="2")
    )
    bond(atoms, 5, 6, 2)
    return m.Structure(atoms), atoms


def test_virtual_nh2_gives_one_row_per_acceptor(monkeypatch):
    m = load_script()
    s, atoms = _arg_with_acceptor(m)
    first, second = m.virtual_hydrogens(s, atoms[3])
    # A planar NH2 cannot put both H within the D-H..A >= 120 limit of one acceptor, so the
    # two grades are stubbed: the worse H is listed first to show the choice is not first-wins.
    grades = {first: "medium", second: "good"}

    def graded(_s, _donor, point, _acc, *, charge_assisted):
        return grades[point], {"h_a": 1.9, "d_a": 2.9, "dha": 160.0}, ""

    monkeypatch.setattr(m, "_hbond_from_point", graded)
    (row,) = m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)))
    assert row.grade == "good"
    assert (row.end1, row.end2) == (atoms[3].key, atoms[5].key)
    assert row.note == "virtual H"


def test_virtual_nh2_with_one_passing_h_gives_one_row():
    m = load_script()
    s, atoms = _arg_with_acceptor(m)
    (row,) = m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)))
    assert row.end1 == atoms[3].key
    assert row.note == "virtual H"


def test_virtual_aromatic_ch():
    m = load_script()
    atoms = _ring(["C"] * 6, [2, 1, 2, 1, 2, 1])
    s = m.Structure(atoms)
    (h,) = m.virtual_hydrogens(s, atoms[0])
    assert m.dist(h, atoms[0].coord) == pytest.approx(1.08)
    assert h[0] == pytest.approx(1.4 + 1.08)
    assert h[2] == pytest.approx(0.0, abs=1e-9)


def test_virtual_sp3_ch2():
    m = load_script()
    atoms = _mol(["C", "N", "C"], [(0, 1, 1), (0, 2, 1)], resn="GLY")
    atoms[0].coord = (0.0, 0.0, 0.0)
    atoms[1].coord = _polar(0, 35.0, 1.46)
    atoms[2].coord = _polar(0, -35.0, 1.52)
    s = m.Structure(atoms)
    pair = m.virtual_hydrogens(s, atoms[0])
    assert len(pair) == 2
    for h in pair:
        assert m.dist(h, atoms[0].coord) == pytest.approx(1.08)
    assert m.angle(pair[0], atoms[0].coord, pair[1]) == pytest.approx(109.5, abs=1.0)


def test_methyl_has_no_virtual_h():
    m = load_script()
    atoms = _mol(["C", "C"], [(0, 1, 1)])
    s = m.Structure(atoms)
    assert m.virtual_hydrogens(s, atoms[0]) == []
    hydroxyl = _mol(["O", "C"], [(0, 1, 1)])
    assert m.virtual_hydrogens(m.Structure(hydroxyl), hydroxyl[0]) == []


def test_tautomer_unknown_note():
    m = load_script()
    ring = _imidazole()
    for a in ring:
        a.side = 1
    n = ring[0].coord
    outward = m.scale(
        m.sub(n, m.centroid([a.coord for a in ring])), 1.0 / m.norm(m.sub(n, m.centroid([a.coord for a in ring])))
    )
    o_pos = m.add(n, m.scale(outward, 2.9))
    c_dir = _tilted(m, m.scale(outward, -1.0), 120.0, (0.0, 0.0, 1.0))
    atoms = [
        *ring,
        atom(10, "O", o_pos, side=2, name="OA", resn="ACC", resi="2"),
        atom(11, "C", m.add(o_pos, m.scale(c_dir, 1.23)), side=2, name="CA", resn="ACC", resi="2"),
    ]
    bond(atoms, 5, 6, 2)
    s = m.Structure(atoms)
    rows = m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)))
    assert [r.grade for r in rows] == ["good"]
    assert "tautomer unknown" in rows[0].note
    assert "virtual H" in rows[0].note


def _tilted(m, direction, angle, ref):
    u = m.scale(direction, 1.0 / m.norm(direction))
    perpendicular = m.sub(ref, m.scale(u, m.dot(ref, u)))
    perpendicular = m.scale(perpendicular, 1.0 / m.norm(perpendicular))
    radians = math.radians(angle)
    return m.add(m.scale(u, math.cos(radians)), m.scale(perpendicular, math.sin(radians)))


def _benzene_counts(orders, *, toluene=False, mode="auto"):
    m = load_script()
    atoms = _ring(["C"] * 6, orders)
    if toluene:
        atoms.append(atom(10, "C", (2.9, 0.0, 0.0), side=1, name="CM"))
        bond(atoms, 0, 6, 1)
    s = m.Structure(atoms, mode)
    assert m.perception_rings(s)
    return [m.hydrogen_count(s, a) for a in atoms]


@pytest.mark.parametrize("mode", ["auto", "heavy"])
def test_order_less_benzene_carbons_count_one(mode):
    assert _benzene_counts([1] * 6, mode=mode) == [1] * 6


def test_order_less_toluene_ipso_counts_zero():
    counts = _benzene_counts([1] * 6, toluene=True)
    assert counts[0] == 0
    assert counts[1:6] == [1] * 5


def test_order_less_five_ring_carbons_count_one():
    m = load_script()
    atoms = _ring(["N", "C", "C", "C", "C"], [1] * 5)
    s = m.Structure(atoms)
    assert m.perception_rings(s)
    assert [m.hydrogen_count(s, a) for a in atoms[1:]] == [1, 1, 1, 1]


def test_kekule_benzene_carbon_counts_unchanged():
    assert _benzene_counts([2, 1, 2, 1, 2, 1]) == [1] * 6
    assert _benzene_counts([2, 1, 2, 1, 2, 1], toluene=True)[0] == 0


def test_placed_h_on_order_less_ring_carbon_wins():
    m = load_script()
    atoms = _ring(["C"] * 6, [1] * 6)
    atoms.append(atom(10, "H", (2.5, 0.0, 0.0), side=1, name="H0"))
    atoms.append(atom(11, "H", (2.5, 1.0, 0.0), side=1, name="H1"))
    bond(atoms, 0, 6)
    bond(atoms, 0, 7)
    s = m.Structure(atoms)
    # C0 has two placed H, so the placed count wins; C1 has none and takes the ring rule.
    assert m.hydrogen_count(s, atoms[0]) == 2
    assert m.hydrogen_count(s, atoms[1]) == 1


def test_two_neutral_imidazoles_across_sides_give_one_row():
    atoms = _facing_n3(1, 2, other_ring=True)
    pair = [r for r in _rows(atoms) if {r.end1, r.end2} == {("m", 2), ("m", 12)}]
    assert len(pair) == 1
    assert "either may donate" in pair[0].note
    assert "virtual H" in pair[0].note


def test_imidazole_pair_swapping_sides_mirrors_the_single_row():
    first = _facing_n3(1, 2, other_ring=True)
    swapped = _facing_n3(2, 1, other_ring=True)
    (a,) = [r for r in _rows(first) if {r.end1, r.end2} == {("m", 2), ("m", 12)}]
    (b,) = [r for r in _rows(swapped) if {r.end1, r.end2} == {("m", 2), ("m", 12)}]
    assert a.grade == b.grade
    assert a.measures == pytest.approx(b.measures)
    assert (a.end1, a.end2) == (b.end2, b.end1)


@pytest.mark.parametrize(
    "charges",
    [pytest.param({1: 1}, id="n-plus-only"), pytest.param({1: 1, 3: -1}, id="n-plus-o-minus")],
)
def test_nitro_counts_zero_on_both_oxygens(charges):
    # C(0) N(1) O(2) O(3): N=O 2, N-O 1, N-C 1.
    atoms = _mol(["C", "N", "O", "O"], [(0, 1, 1), (1, 2, 2), (1, 3, 1)], charges)
    m = load_script()
    s = m.Structure(atoms)
    assert [m.hydrogen_count(s, atoms[i]) for i in (2, 3)] == [0, 0]


def test_nitro_without_bond_orders_counts_zero():
    # C(0) N(1) O(2) O(3), every bond single: the N has three heavy neighbours, two of them terminal O.
    atoms = _mol(["C", "N", "O", "O"], [(0, 1, 1), (1, 2, 1), (1, 3, 1)])
    m = load_script()
    s = m.Structure(atoms)
    assert [m.hydrogen_count(s, atoms[i]) for i in (2, 3)] == [0, 0]
    assert not any(m.is_donor(s, atoms[i]) for i in (2, 3))


def test_nitrate_without_bond_orders_counts_zero():
    atoms = _mol(["N", "O", "O", "O"], [(0, 1, 1), (0, 2, 1), (0, 3, 1)])
    m = load_script()
    s = m.Structure(atoms)
    assert [m.hydrogen_count(s, atoms[i]) for i in (1, 2, 3)] == [0, 0, 0]


def test_nitrite_ester_o_is_unchanged():
    # C(0) O(1) N(2) O(3), every bond single: the N has two heavy neighbours, so the terminal O keeps its count.
    atoms = _mol(["C", "O", "N", "O"], [(0, 1, 1), (1, 2, 1), (2, 3, 1)])
    assert _count(atoms, 3)[2] == 1


@pytest.mark.parametrize(
    "orders",
    [
        pytest.param((2, 1, 2, 1, 2, 1), id="kekule-a"),
        pytest.param((1, 2, 1, 2, 1, 2), id="kekule-b"),
        pytest.param((4, 4, 4, 4, 4, 4), id="order-4"),
    ],
)
def test_pyridine_n_oxide_oxygen_counts_zero(orders):
    atoms = _ring(["N", "C", "C", "C", "C", "C"], orders)
    oxygen = atom(6, "O", (3.0, 0.0, 0.0), side=1, name="O6", resn="LIG")
    atoms.append(oxygen)
    bond(atoms, 0, 6, 1)
    m = load_script()
    s = m.Structure(atoms)
    assert m.hydrogen_count(s, oxygen) == 0


def test_hydroxylamine_keeps_its_hydroxyl():
    atoms = _mol(["N", "C", "C", "O"], [(0, 1, 1), (0, 2, 1), (0, 3, 1)])
    assert _count(atoms, 3)[2] == 1


def test_order_4_bond_off_the_central_atom_does_not_make_a_group():
    # C(0) =O(1) -O(2) -H(3) -C(4); the malformed order-4 bond joins the hydroxyl O to its H.
    atoms = _mol(["C", "O", "O", "H", "C"], [(0, 1, 2), (0, 2, 1), (2, 3, 4), (0, 4, 1)])
    m = load_script()
    s = m.Structure(atoms, "heavy")
    assert [m.hydrogen_count(s, atoms[i]) for i in (1, 2)] == [0, 1]


def test_order_4_bond_off_the_central_atom_keeps_unequal_terminals_apart():
    # C(0)(-N(1))(#N(2)) -C(3) with a malformed order-4 bond from N(2) to H(4). Read as a group the
    # terminals would share their hydrogens evenly ([1, 1]); the central bonds alone give [2, 0].
    atoms = _mol(["C", "N", "N", "C", "H"], [(0, 1, 1), (0, 2, 3), (0, 3, 1), (2, 4, 4)])
    m = load_script()
    s = m.Structure(atoms, "heavy")
    assert [m.hydrogen_count(s, atoms[i]) for i in (1, 2)] == [2, 0]


@pytest.mark.parametrize(
    ("elem", "charges", "expected"),
    [
        pytest.param("O", {1: -1}, [0, 0], id="carboxylate"),
        pytest.param("N", {1: 1}, [2, 2], id="amidinium"),
    ],
)
def test_charged_groups_without_bond_orders_use_the_floor(elem, charges, expected):
    _s, _atoms, counts = _group_counts(elem, (1, 1), charges)
    assert counts == expected


def test_group_terminal_minimum_is_not_the_ring_degree(monkeypatch):
    m = load_script()
    monkeypatch.setattr(m, "_RING_DEGREE", 3)
    atoms = _mol(
        ["C", "O", "O", "C"],
        [(0, 1, 1), (0, 2, 2), (0, 3, 1)],
        {1: -1},
    )
    s = m.Structure(atoms)
    assert [m.hydrogen_count(s, atoms[i]) for i in (1, 2)] == [0, 0]


@pytest.mark.parametrize(("length", "count", "methyl"), [(1.20, 1, False), (1.52, 3, True)])
def test_terminal_alkyne_carbon_without_bond_orders(length, count, methyl):
    atoms = _mol(["C", "C", "C"], [(0, 1, 1), (1, 2, 1)])
    atoms[0].coord = (0.0, 0.0, 0.0)
    atoms[1].coord = (length, 0.0, 0.0)
    atoms[2].coord = (length + 1.5, 1.0, 0.0)
    m = load_script()
    s = m.Structure(atoms)
    assert m.hydrogen_count(s, atoms[0]) == count
    assert m._is_methyl(s, atoms[0]) is methyl


def _propyne(order, c0_c1=1.20, c1_c2=1.46):
    """Return C(0) C(1) C(2) on the (1, 2, 2) / 3 axis from the origin, C0-C1 at ``order`` and C1-C2 single."""
    axis = (1.0 / 3.0, 2.0 / 3.0, 2.0 / 3.0)
    atoms = _mol(["C", "C", "C"], [(0, 1, order), (1, 2, 1)])
    for a, along in zip(atoms, (0.0, c0_c1, c0_c1 + c1_c2), strict=True):
        a.coord = tuple(along * u for u in axis)
    return atoms


@pytest.mark.parametrize("order", [1, 3], ids=["no-orders", "triple"])
def test_terminal_alkyne_gets_a_virtual_h(order):
    atoms = _propyne(order)
    m = load_script()
    s = m.Structure(atoms)
    (h,) = m.virtual_hydrogens(s, atoms[0])
    assert m.dist(h, atoms[0].coord) == pytest.approx(1.06)
    assert m.angle(atoms[1].coord, atoms[0].coord, h) == pytest.approx(180.0, abs=0.1)
    assert m.donor_kind(s, atoms[0]) == "virtual"


def test_nitrile_carbon_has_no_virtual_h():
    atoms = _mol(["C", "N", "C"], [(0, 1, 3), (0, 2, 1)])
    m = load_script()
    s = m.Structure(atoms)
    assert m.virtual_hydrogens(s, atoms[0]) == []


@pytest.mark.parametrize("length", [1.53, 1.20])
def test_order_one_ch2_is_not_sp(length):
    # C(0) -C(1) =O(2): the residue has bond orders, so the order-1 bond decides, not its length.
    atoms = _mol(["C", "C", "O"], [(0, 1, 1), (1, 2, 2)])
    atoms[0].coord = (0.0, 0.0, 0.0)
    atoms[1].coord = (length, 0.0, 0.0)
    atoms[2].coord = (length + 0.6, 1.0, 0.0)
    m = load_script()
    s = m.Structure(atoms)
    assert m._is_sp_terminal_carbon(s, atoms[0]) is False


def test_heavy_drawn_hydroxyl_pair_still_says_either_may_donate():
    m = load_script()
    atoms = _two_hydroxyls()
    s = m.Structure(atoms, "heavy")
    (row,) = m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)))
    assert "either may donate" in row.note


def test_hydroxyl_pair_row_records_its_donor():
    m = load_script()
    atoms = _two_hydroxyls()
    s = m.Structure(atoms)
    (row,) = m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)))
    assert row.donor == atoms[0].key
    assert m.Interaction("hbond", "good", (), (), {}, "", ("m", 1), ("m", 2)).donor is None
