import math
import subprocess

import pytest
from test_interactions_polar import hbond_pair
from test_interactions_sigma_pi import _ring

from support.interactions import SCRIPT_PATH, UNREACHABLE_ANGLES, atom, bond, load_script, place_edge
from support.py310 import python310

IMPORT_BY_PATH = (
    "import importlib.util, sys\n"
    "spec = importlib.util.spec_from_file_location('pymol_interactions', sys.argv[1])\n"
    "module = importlib.util.module_from_spec(spec)\n"
    "sys.modules[spec.name] = module\n"
    "spec.loader.exec_module(module)\n"
    "print('ok')\n"
)


def test_band_low_end_included_high_end_excluded():
    m = load_script()
    bands = (("good", 1.7, 2.1), ("medium", 2.1, 2.5), ("poor", 2.5, 2.8))
    assert m.grade_value(bands, 1.7) == "good"
    assert m.grade_value(bands, 2.1) == "medium"
    assert m.grade_value(bands, 2.5) == "poor"
    assert m.grade_value(bands, 2.8) is None
    assert m.grade_value(bands, 1.69) is None


def test_angle_band_ending_at_180_includes_180():
    m = load_script()
    assert m.grade_value((("good", 150.0, 180.0),), 180.0) == "good"


def test_open_top_band_is_unbounded():
    m = load_script()
    assert m.grade_value((("poor", 3.0, m.math.inf),), 1.0e6) == "poor"


def test_worst_grade_and_missing_criterion():
    m = load_script()
    assert m.worst(["good", "poor", "medium"]) == "poor"
    assert m.worst(["good", None]) is None


def test_worst_names_an_unknown_grade():
    m = load_script()
    with pytest.raises(ValueError, match="'bad'"):
        m.worst(["good", "bad"])


def test_ring_h_overrides_renamed():
    m = load_script()
    s = m.Structure([])
    assert s.ring_h_overrides is None
    assert not hasattr(s, "ring_n_overrides")


def test_vectors():
    m = load_script()
    assert m.angle((1, 0, 0), (0, 0, 0), (0, 1, 0)) == pytest.approx(90.0)
    assert m.plane_deviation([(0, 0, 0.1), (1, 0, -0.1), (1, 1, 0.1), (0, 1, -0.1)]) == pytest.approx(0.1, abs=1e-6)
    n = m.newell_normal([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)])
    assert abs(n[2]) == pytest.approx(1.0)
    assert m.vector_angle((1, 0, 0), (-1, 0, 0)) == pytest.approx(180.0)
    assert m.centroid([(0, 0, 0), (2, 2, 2)]) == (1.0, 1.0, 1.0)


def test_structure_lookup_and_neighbours():
    m = load_script()
    atoms = [
        atom(1, "C", (0, 0, 0), side=1, name="CA", resn="ASP", resi="29", chain="B"),
        atom(2, "O", (1.2, 0, 0), side=1),
        atom(3, "H", (0, 1, 0), side=1),
        atom(4, "O", (5, 5, 5), side=3, resn="HOH", water=True),
    ]
    bond(atoms, 0, 1, 2)
    bond(atoms, 0, 2)
    s = m.Structure(atoms)
    assert s.get(("m", 1)) is atoms[0]
    assert atoms[0].label() == "B/ASP 29/CA"
    assert [a.key for a in s.bonded(atoms[0])] == [("m", 2), ("m", 3)]
    assert [a.key for a in s.heavy_neighbors(atoms[0])] == [("m", 2)]
    assert [a.key for a in s.hydrogens(atoms[0])] == [("m", 3)]
    assert len(s.side(1)) == 3
    assert s.side(2) == []
    assert [a.key for a in s.side(3)] == [("m", 4)]


def test_non_ring_n_is_not_sp2():
    # An imine N has an order-2 bond but no aromatic ring, so it has no lone-pair plane to check;
    # a pyridine N in its ring has one.
    m, s, _grid, atoms = hbond_pair(acceptor="N", kind="carbonyl")
    assert not m.is_sp2_acceptor(s, atoms[0])
    m, s, _grid, atoms = hbond_pair(kind="pyridine")
    assert m.is_sp2_acceptor(s, atoms[0])


def test_ring5_label():
    m = load_script()
    s = m.Structure(_ring(["S", "C", "N", "C", "C"], side=1, resn="TZL", radius=1.25))
    (ring,) = m.perception_rings(s)
    assert ring.label() == "A/TZL 1/ring5"


def test_unreachable_angles_have_no_float_cosine():
    # The edge helpers place these angles just above their edge, so pin that none can be placed on it:
    # acos falls as the cosine rises, so cosines that bracket the edge cover every one that could hit it.
    for edge in sorted(UNREACHABLE_ANGLES):
        low = high = math.cos(math.radians(edge))
        for _ in range(64):
            low, high = math.nextafter(low, -1.0), math.nextafter(high, 1.0)
        assert math.degrees(math.acos(low)) > edge > math.degrees(math.acos(high))
        cosine = low
        while cosine <= high:
            assert math.degrees(math.acos(cosine)) != edge
            cosine = math.nextafter(cosine, 1.0)


# (class, measure, edge, grade at the edge, grade 1e-6 below it), copied by hand from criteria.md.
# Detection never reaches these edges exactly: the pi-pi t_dcc 6.0 is rejected by _PI_MAX_DCC before
# the bands are read, and the others are angles that acos cannot produce (the exact=False call sites).
SEAM_CASES = [
    # test_interactions_aromatic.py _PI_OFF_FLOAT;
    # criteria.md pi-pi table: T-shaped interplane angle 60-70 Medium, 50-60 Poor.
    ("pi_pi", "t_angle", 60.0, "medium", "poor"),
    # test_interactions_aromatic.py cation-pi angle 60 (just-past test); criteria.md cation-pi angle 40-60 Poor.
    ("cation_pi", "angle", 60.0, None, "poor"),
    # pi-pi t_dcc 6.0, rejected by _PI_MAX_DCC; criteria.md T-shaped centroid distance 5.5-6.0 Poor.
    ("pi_pi", "t_dcc", 6.0, None, "poor"),
    # test_interactions_polar.py:359; criteria.md H-bond D-H...A 120-130 Poor.
    ("hbond", "dha", 120.0, "poor", None),
    # test_interactions_sigma_pi.py:227; criteria.md chalcogen C-S...A 120-135 Poor.
    ("chalcogen", "csa", 120.0, "poor", None),
    # test_interactions_weak.py:226; criteria.md aromatic C-H...O/N C-H...A 120-140 Medium, 90-120 Poor.
    ("aromatic_hbond", "cha", 120.0, "medium", "poor"),
    # test_interactions_weak.py:490; criteria.md CH-pi C-H...centroid 120-135 Poor.
    ("ch_pi", "ch_cen", 120.0, "poor", None),
    # test_interactions_weak.py:608; criteria.md C-F...C=O F...C=O 60-70 Poor.
    ("cf_carbonyl", "f_c_o", 60.0, "poor", None),
]


@pytest.mark.parametrize(("cls", "measure", "edge", "at", "below"), SEAM_CASES, ids=str)
def test_band_edge_at_the_grading_seam(cls, measure, edge, at, below):
    m = load_script()
    bands = m.CRITERIA[cls][measure]
    assert m.grade_value(bands, edge) == at
    assert m.grade_value(bands, edge - 1e-6) == below


def test_place_edge_rejects_an_edge_a_folded_measure_reaches_through_its_supplement():
    # 20 is unreachable as a plain angle, but a folded measure reads 20 from an angle of exactly 160.
    with pytest.raises(AssertionError, match="supplement"):
        place_edge(_unused_build, _unused_measure, 20.0, exact=False, folded=True)


def _unused_build(_value):
    raise AssertionError("the guard must refuse before building")


def _unused_measure(_built):
    raise AssertionError("the guard must refuse before measuring")


def test_script_compiles_under_python_310():
    interpreter = python310()
    result = subprocess.run(
        [interpreter, "-I", "-m", "py_compile", str(SCRIPT_PATH)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


def test_script_imports_under_python_310_without_pymol():
    interpreter = python310()
    result = subprocess.run(
        [interpreter, "-I", "-c", IMPORT_BY_PATH, str(SCRIPT_PATH)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


WATER_DIMER_HBOND = (
    "import importlib.util, sys\n"
    "spec = importlib.util.spec_from_file_location('pymol_interactions', sys.argv[1])\n"
    "m = importlib.util.module_from_spec(spec)\n"
    "sys.modules[spec.name] = m\n"
    "spec.loader.exec_module(m)\n"
    "def atom(key, elem, coord, side, name):\n"
    "    return m.Atom(key=('m', key), elem=elem, name=name, resn='HOH', resi='1', chain='A',\n"
    "                  coord=coord, side=side)\n"
    "def bond(a, b):\n"
    "    a.neighbors.append((b.key, 1))\n"
    "    b.neighbors.append((a.key, 1))\n"
    "acceptor = atom(1, 'O', (0.0, 0.0, 0.0), 2, 'O')\n"
    "acceptor_h = [atom(2, 'H', (-0.3, 0.9, 0.0), 2, 'H1'), atom(3, 'H', (-0.3, -0.9, 0.0), 2, 'H2')]\n"
    "donor = atom(4, 'O', (2.9, 0.0, 0.0), 1, 'O')\n"
    "donor_h = [atom(5, 'H', (1.9, 0.0, 0.0), 1, 'H1'), atom(6, 'H', (3.3, 0.9, 0.0), 1, 'H2')]\n"
    "for h in acceptor_h:\n"
    "    bond(acceptor, h)\n"
    "for h in donor_h:\n"
    "    bond(donor, h)\n"
    "s = m.Structure([acceptor, donor, *acceptor_h, *donor_h])\n"
    "rows = m.detect_hbond(s, m.Grid(s.side(1) + s.side(2)))\n"
    "print(','.join(r.grade for r in rows))\n"
)


def test_script_classifies_an_hbond_under_python_310():
    interpreter = python310()
    result = subprocess.run(
        [interpreter, "-I", "-c", WATER_DIMER_HBOND, str(SCRIPT_PATH)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "good"
