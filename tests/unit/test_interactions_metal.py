import math

import pytest

from support.interactions import atom, bond, load_script

INF = math.inf
# The spec's metal criteria, transcribed band by band (a band is [low, high)).
METAL_TABLE = {
    "delta": (
        ("poor", -INF, -0.25),
        ("medium", -0.25, -0.15),
        ("good", -0.15, 0.15),
        ("medium", 0.15, 0.40),
        ("poor", 0.40, 0.75),
    ),
    "delta_alkali": (
        ("poor", -INF, -0.35),
        ("medium", -0.35, -0.25),
        ("good", -0.25, 0.25),
        ("medium", 0.25, 0.50),
        ("poor", 0.50, 0.75),
    ),
}
# Harding 2006 Table 4, in the spec's column order: OH2, Asp/Glu O, C=O, His N, Cys S.
HARDING_ROWS = {
    "NA": (2.41, 2.41, 2.38, None, None),
    "MG": (2.07, 2.07, 2.26, None, None),
    "K": (2.81, 2.82, 2.74, None, None),
    "CA": (2.39, 2.36, 2.36, None, None),
    "MN": (2.19, 2.15, 2.19, 2.21, 2.35),
    "FE": (2.09, 2.04, 2.04, 2.16, 2.30),
    "CO": (2.09, 2.05, 2.08, 2.14, 2.25),
    "CU": (2.13, 1.99, 2.04, 2.02, 2.15),
    "ZN": (2.09, 1.99, 2.07, 2.03, 2.31),
    "NI": (None, None, None, 2.10, None),
}
DONOR_TYPES = ("OH2", "ASPGLU_O", "CO", "HIS_N", "CYS_S")
METAL_TARGETS_TABLE = {
    metal: {t: v for t, v in zip(DONOR_TYPES, row, strict=True) if v is not None} for metal, row in HARDING_ROWS.items()
}
UNGRADED_MAX = 3.0


def _donor(kind, d, side, first=10):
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


def _site(metal, kind, d, *, metal_side=1, donor_side=2, extra=()):
    """Build a metal at the origin with one donor group ``d`` away; return the module, structure, grid and atoms."""
    m = load_script()
    atoms = [atom(0, metal, (0.0, 0.0, 0.0), side=metal_side, name=metal, resn=metal)]
    atoms += _donor(kind, d, donor_side)
    atoms += list(extra)
    return m, m.Structure(atoms), m.Grid(atoms), atoms


def _rows(metal, kind, d, **kw):
    m, s, grid, _atoms = _site(metal, kind, d, **kw)
    return m.detect_metal(s, grid)


def _grade(metal, kind, d):
    rows = _rows(metal, kind, d)
    assert len(rows) <= 1
    return rows[0].grade if rows else None


def _on_edge(target, edge):
    """Return the smallest distance whose float difference from ``target`` is at least ``edge``.

    ``d - target`` is computed in floating point by the detector, so the distance that lands exactly on a
    band edge is found by stepping to the float where the difference first reaches it.
    """
    d = target + edge
    while d - target < edge:
        d = math.nextafter(d, INF)
    while math.nextafter(d, -INF) - target >= edge:
        d = math.nextafter(d, -INF)
    return d


def test_metal_criteria_table():
    m = load_script()
    assert m.CRITERIA["metal"] == METAL_TABLE


def test_thresholds_hold_moved_constants():
    m = load_script()
    assert m.THRESHOLDS == {"metal_ungraded_max": 3.0, "n_pi_short": 2.6}
    # _METAL_SEARCH_RADIUS unpacks every value of a CRITERIA section as bands.
    for section in m.CRITERIA.values():
        for bands in section.values():
            assert isinstance(bands, tuple)
            for _grade, _low, _high in bands:
                pass


def test_metal_targets_table():
    m = load_script()
    assert m.METAL_TARGETS == METAL_TARGETS_TABLE


def test_zinc_his_grades():
    # Zn to a His ring N, target 2.03.
    assert _grade("ZN", "his", 2.03) == "good"
    assert _grade("ZN", "his", 2.30) == "medium"
    assert _grade("ZN", "his", 2.60) == "poor"
    assert _grade("ZN", "his", 2.85) is None
    assert _grade("ZN", "his", 1.80) == "medium"
    assert _grade("ZN", "his", 1.70) == "poor"


def test_graded_row_contents():
    (row,) = _rows("ZN", "his", 2.30)
    assert row.kind == "metal"
    assert row.atoms1 == ("A/ZN 1/ZN",)
    assert row.atoms2 == ("A/HIS 7/ND1",)
    assert row.end1 == ("m", 0)
    assert row.end2 == ("m", 10)
    assert row.side3 == ()
    assert row.measures == {"d": pytest.approx(2.30), "target": 2.03, "delta": pytest.approx(0.27)}
    # The fixture's residue has no bond above order 1 and the N counts implicitly.
    assert row.note == "bond orders missing"


def test_metal_on_side_two_swaps_the_ends():
    (row,) = _rows("ZN", "his", 2.03, metal_side=2, donor_side=1)
    assert row.atoms1 == ("A/HIS 7/ND1",)
    assert row.atoms2 == ("A/ZN 1/ZN",)
    assert row.end1 == ("m", 10)
    assert row.end2 == ("m", 0)


def test_same_side_pair_gives_no_row():
    assert _rows("ZN", "his", 2.03, metal_side=1, donor_side=1) == []


def test_sodium_wider_bins():
    # Na to a water O, target 2.41.
    assert _grade("NA", "water", 2.61) == "good"
    assert _grade("NA", "water", 2.85) == "medium"


def test_magnesium_nitrogen_ungraded():
    (row,) = _rows("MG", "amine", 2.2)
    assert row.grade == "ungraded"
    assert row.measures == {"d": pytest.approx(2.2)}
    assert _rows("MG", "amine", 3.1) == []


def test_ungraded_limit_edge():
    just_below = math.nextafter(UNGRADED_MAX, 0.0)
    assert [r.grade for r in _rows("MG", "amine", just_below)] == ["ungraded"]
    assert _rows("MG", "amine", UNGRADED_MAX) == []


def test_nickel_has_only_a_histidine_target():
    assert _grade("NI", "his", 2.10) == "good"
    assert _grade("NI", "water", 2.10) == "ungraded"
    assert _grade("NI", "thiol", 2.30) == "ungraded"


def test_external_metal_pairs_with_both_sides():
    m = load_script()
    zn = atom(0, "ZN", (0.0, 0.0, 0.0), side=3, name="ZN", resn="ZN")
    donor1 = atom(1, "S", (2.31, 0.0, 0.0), side=1, name="SG", resn="CYS", protein=True)
    donor2 = atom(2, "S", (-2.31, 0.0, 0.0), side=2, name="S1", resn="LIG")
    atoms = [zn, donor1, donor2]
    rows = m.detect_metal(m.Structure(atoms), m.Grid(atoms))
    assert len(rows) == 2
    assert all(r.side3 == (zn.key,) for r in rows)
    by_end = {r.atoms1 or r.atoms2: r for r in rows}
    row1 = by_end[("A/CYS 1/SG",)]
    row2 = by_end[("A/LIG 1/S1",)]
    assert row1.atoms1 == ("A/CYS 1/SG",)
    assert row1.atoms2 == ()
    assert row2.atoms1 == ()
    assert row2.atoms2 == ("A/LIG 1/S1",)
    assert row1.end1 == donor1.key
    assert row2.end2 == donor2.key
    assert {r.grade for r in rows} == {"good"}


def test_external_metal_skips_side_three_and_side_zero_donors():
    m = load_script()
    atoms = [
        atom(0, "ZN", (0.0, 0.0, 0.0), side=3),
        atom(1, "O", (2.1, 0.0, 0.0), side=3, water=True),
        atom(2, "O", (-2.1, 0.0, 0.0), side=0),
    ]
    assert m.detect_metal(m.Structure(atoms), m.Grid(atoms)) == []


def test_hydroxyl_uses_oh2_target_with_note():
    (row,) = _rows("ZN", "hydroxyl", 2.09)
    assert row.grade == "good"
    assert row.measures["target"] == 2.09
    assert "OH2 target used" in row.note


def test_bidentate_note():
    # Both carboxylate O sit 2.1 A from the metal, within the Poor limit.
    m = load_script()
    zn = atom(0, "ZN", (0.0, 0.0, 0.0), side=1, name="ZN", resn="ZN")
    atoms = [zn, *_donor("carboxylate", 2.1, 2)]
    atoms[3].coord = (2.1 * math.cos(math.radians(30)), 2.1 * math.sin(math.radians(30)), 0.0)
    atoms[1].coord = (2.1 * math.cos(math.radians(30)), -2.1 * math.sin(math.radians(30)), 0.0)
    rows = m.detect_metal(m.Structure(atoms), m.Grid(atoms))
    assert len(rows) == 2
    assert all("bidentate" in r.note for r in rows)


def test_monodentate_carboxylate_has_no_bidentate_note():
    m, s, grid, atoms = _site("ZN", "carboxylate", 2.0)
    atoms[3].coord = (2.5, 2.2, 0.0)  # the second O is too far to coordinate
    (row,) = m.detect_metal(s, grid)
    assert "bidentate" not in row.note


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("water", ("OH2", "")),
        ("hydroxyl", ("OH2", "OH2 target used")),
        ("ether", ("OH2", "OH2 target used")),
        ("carboxylate", ("ASPGLU_O", "")),
        ("phosphate", ("ASPGLU_O", "")),
        ("carbonyl", ("CO", "")),
        ("backbone", ("CO", "")),
        ("his", ("HIS_N", "")),
        ("amine", ("HIS_N", "His N target used")),
        ("thiol", ("CYS_S", "")),
    ],
)
def test_donor_type(kind, expected):
    m, s, _grid, atoms = _site("ZN", kind, 2.1)
    assert m.donor_type(s, atoms[1]) == expected


def test_donor_type_second_carboxylate_oxygen():
    m, s, _grid, atoms = _site("ZN", "carboxylate", 2.1)
    assert m.donor_type(s, atoms[3]) == ("ASPGLU_O", "")


def test_carboxylic_acid_hydroxyl_is_not_carboxylate():
    # A neutral acid's OH has a hydrogen, so it is a hydroxyl, and its C=O is a carbonyl.
    m = load_script()
    atoms = _donor("carboxylate", 2.1, 2)
    h = atom(30, "H", (2.1, 2.2, 0.0), side=2, name="HD2", resn="ASP", resi="5")
    atoms.append(h)
    bond(atoms, 2, 4)
    s = m.Structure(atoms)
    assert m.donor_type(s, atoms[2]) == ("OH2", "OH2 target used")
    assert m.donor_type(s, atoms[0]) == ("CO", "")


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("carboxylate", ("ASPGLU_O", "")),
        ("backbone", ("CO", "")),
        ("carbonyl", ("CO", "")),
        ("his", ("HIS_N", "")),
        ("water", ("OH2", "")),
    ],
)
def test_donor_type_with_explicit_metal_bond(kind, expected):
    # PyMOL bonds the metal to its donors (LINK and CONECT), which must not change the donor's type.
    m, s, _grid, atoms = _site("ZN", kind, 2.1)
    bond(atoms, 0, 1)
    assert m.donor_type(s, atoms[1]) == expected


def test_metal_bonded_carboxylate_row_has_no_fallback_note():
    m, s, grid, atoms = _site("ZN", "carboxylate", 1.99)
    bond(atoms, 0, 1)
    atoms[3].coord = (2.5, 2.2, 0.0)  # the second O does not coordinate
    (row,) = m.detect_metal(s, grid)
    assert row.measures["target"] == m.METAL_TARGETS["ZN"]["ASPGLU_O"]
    assert row.note == ""


def test_bidentate_note_with_explicit_metal_bonds():
    m = load_script()
    zn = atom(0, "ZN", (0.0, 0.0, 0.0), side=1, name="ZN", resn="ZN")
    atoms = [zn, *_donor("carboxylate", 2.1, 2)]
    atoms[3].coord = (2.1 * math.cos(math.radians(30)), 2.1 * math.sin(math.radians(30)), 0.0)
    atoms[1].coord = (2.1 * math.cos(math.radians(30)), -2.1 * math.sin(math.radians(30)), 0.0)
    bond(atoms, 0, 1)
    bond(atoms, 0, 3)
    rows = m.detect_metal(m.Structure(atoms), m.Grid(atoms))
    assert len(rows) == 2
    assert all("bidentate" in r.note for r in rows)
    assert all("OH2 target used" not in r.note for r in rows)


@pytest.mark.parametrize(
    ("kind", "dtype", "note"),
    [("backbone", "CO", "bond orders missing"), ("his", "HIS_N", "bond orders missing"), ("water", "OH2", "")],
)
def test_metal_bonded_donor_rows_have_no_fallback_note(kind, dtype, note):
    m, s, grid, atoms = _site("ZN", kind, 2.05)
    bond(atoms, 0, 1)
    (row,) = m.detect_metal(s, grid)
    assert row.measures["target"] == m.METAL_TARGETS["ZN"][dtype]
    assert row.note == note


# Each band's low end for the 8-metal column and for Na/K, with the target of a water O.
# The lowest band has no finite low end, so a stand-in well inside it is used instead.
EDGE_CASES = [
    # (metal, target, delta, expected grade)
    ("ZN", 2.09, -0.50, "poor"),  # stand-in: the band is (-inf, -0.25)
    ("ZN", 2.09, -0.25, "medium"),
    ("ZN", 2.09, -0.15, "good"),
    ("ZN", 2.09, 0.15, "medium"),
    ("ZN", 2.09, 0.40, "poor"),
    ("ZN", 2.09, 0.75, None),
    ("NA", 2.41, -0.50, "poor"),  # stand-in: the band is (-inf, -0.35)
    ("NA", 2.41, -0.35, "medium"),
    ("NA", 2.41, -0.25, "good"),
    ("NA", 2.41, 0.25, "medium"),
    ("NA", 2.41, 0.50, "poor"),
    ("NA", 2.41, 0.75, None),
]


@pytest.mark.parametrize(("metal", "target", "delta", "expected"), EDGE_CASES)
def test_metal_band_edges(metal, target, delta, expected):
    assert _grade(metal, "water", _on_edge(target, delta)) == expected


@pytest.mark.parametrize(("metal", "target", "delta"), [("ZN", 2.09, 0.75), ("NA", 2.41, 0.75)])
def test_metal_just_inside_the_outer_edge(metal, target, delta):
    d = _on_edge(target, delta)
    assert _grade(metal, "water", math.nextafter(d, 0.0)) == "poor"
    assert _grade(metal, "water", d + 0.01) is None


def test_metal_row_tautomer_unknown():
    m = load_script()
    # A neutral imidazole with Kekule orders and no H: the coordinating N is tautomer unknown.
    cx, r = 2.03 + 1.19, 1.19
    ring = [
        atom(
            10 + i,
            e,
            (cx - r * math.cos(2 * math.pi * i / 5), r * math.sin(2 * math.pi * i / 5), 0.0),
            side=2,
            name=f"{e}{i}",
            resn="HIS",
            resi="7",
            protein=True,
        )
        for i, e in enumerate(["N", "C", "N", "C", "C"])
    ]
    for i, order in enumerate([2, 1, 1, 2, 1]):
        bond(ring, i, (i + 1) % 5, order)
    zinc = atom(0, "ZN", (0.0, 0.0, 0.0), side=1, name="ZN", resn="ZN")
    atoms = [zinc, *ring]
    s = m.Structure(atoms)
    (row,) = m.detect_metal(s, m.Grid(atoms))
    assert "tautomer unknown" in row.note.split("; ")


def _bare(atoms, **kw):
    m = load_script()
    return m, m.Structure(atoms, **kw)


ANIONIC_NOTE = ("ASPGLU_O", "anionic O target used")


def test_phenolate_oxygen_keeps_its_c_centre_behaviour_without_note():
    # The central atom is C, one of the existing anionic centres, so the O types as before with no note.
    atoms = [
        atom(1, "O", (0.0, 0.0, 0.0), side=2, name="O1", resn="LIG", charge=-1),
        atom(2, "C", (1.3, 0.0, 0.0), side=2, name="C1", resn="LIG"),
        atom(3, "C", (2.0, 1.2, 0.0), side=2, name="C2", resn="LIG"),
    ]
    bond(atoms, 0, 1)
    bond(atoms, 1, 2, 2)
    m, s = _bare(atoms)
    assert m.donor_type(s, atoms[0]) == ("ASPGLU_O", "")


def test_n_oxide_oxygen_types_anionic_with_note():
    atoms = [
        atom(1, "O", (0.0, 0.0, 0.0), side=2, name="O1", resn="LIG"),
        atom(2, "N", (1.3, 0.0, 0.0), side=2, name="N1", resn="LIG"),
        atom(3, "C", (2.0, 1.1, 0.0), side=2, name="C1", resn="LIG"),
        atom(4, "C", (2.0, -1.1, 0.0), side=2, name="C2", resn="LIG"),
    ]
    bond(atoms, 0, 1)
    bond(atoms, 1, 2, 2)
    bond(atoms, 1, 3)
    m, s = _bare(atoms)
    assert m.donor_type(s, atoms[0]) == ANIONIC_NOTE


@pytest.mark.parametrize("order", [1, 2], ids=["no-orders", "n-double-o"])
def test_nitro_without_bond_orders_types_anionic_with_note(order):
    # O(0) N(1) O(2) C(3) by a Zn: all single bonds type the same as the bond-order nitro (N=O to the other O).
    atoms = [
        atom(1, "O", (0.0, 0.0, 0.0), side=2, name="O1", resn="LIG"),
        atom(2, "N", (1.2, 0.0, 0.0), side=2, name="N1", resn="LIG"),
        atom(3, "O", (1.8, 1.05, 0.0), side=2, name="O2", resn="LIG"),
        atom(4, "C", (1.95, -1.25, 0.0), side=2, name="C1", resn="LIG"),
        atom(5, "ZN", (-2.0, 0.0, 0.0), side=1, name="ZN", resn="ZN"),
    ]
    bond(atoms, 0, 1)
    bond(atoms, 1, 2, order)
    bond(atoms, 1, 3)
    m, s = _bare(atoms)
    assert m.donor_type(s, atoms[0]) == ANIONIC_NOTE


def test_hydroxide_outside_water_types_anionic_with_note():
    m = load_script()
    lone = atom(1, "O", (0.0, 0.0, 0.0), side=2, name="O", resn="OH", charge=-1)
    assert m.donor_type(m.Structure([lone]), lone) == ANIONIC_NOTE
    water = atom(2, "O", (0.0, 0.0, 0.0), side=2, name="O", resn="HOH", charge=-1, water=True)
    assert m.donor_type(m.Structure([water]), water) == ("OH2", "")


def test_doubly_charged_lone_oxygen_is_not_an_anionic_target():
    m = load_script()
    oxide = atom(1, "O", (0.0, 0.0, 0.0), side=2, name="O", resn="OXD", charge=-2)
    assert m.donor_type(m.Structure([oxide]), oxide) == ("OH2", "OH2 target used")


def test_asp_carboxylate_still_anionic_without_note():
    m, s, _grid, atoms = _site("ZN", "carboxylate", 2.1)
    assert m.donor_type(s, atoms[1]) == ("ASPGLU_O", "")


def test_alcohol_still_water_target():
    m, s, _grid, atoms = _site("ZN", "hydroxyl", 2.1)
    assert m.donor_type(s, atoms[1]) == ("OH2", "OH2 target used")
