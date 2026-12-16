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
        bond(atoms, first + i, first + (i + 1) % n, order)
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
    assert _count(peptide, 0)[2] == 1
    ring = _ring(["C"] * 6, [2, 1, 2, 1, 2, 1], resn="PHE")
    for a in ring[3:]:
        a.side = 0
    s = m.Structure(ring)
    assert m.aromatic_rings(s, 1) == []
    (found,) = m.perception_rings(s)
    assert {a.side for a in found.atoms} == {0, 1}
    assert m.perception_rings(s) is m.perception_rings(s)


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
