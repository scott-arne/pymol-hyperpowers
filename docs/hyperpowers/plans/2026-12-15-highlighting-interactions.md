# Highlighting Interactions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use hyperpowers:subagent-driven-development (recommended) or hyperpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. A correction added during execution that alters one of the spec's decisions names it: `Correction (<date>), decision <N> (<title>):`.

**Spec:** `docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md`

**Goal:** Add a `highlighting-interactions` skill whose classifier script finds and grades the non-covalent interactions between two PyMOL selections. Each interaction is drawn in Maestro's colors, and every grade is printed in a table.

**Architecture:** The script is one file, `skills/highlighting-interactions/scripts/pymol_interactions.py`, which runs on Python 3.10 with only the standard library.
- A pure core (vectors, perception, band grading, one detector per class) works on plain atom records and is unit-tested without PyMOL.
- A thin adapter reads atoms through `cmd.get_model`, draws distance objects and pseudoatoms, and registers the `interactions` command.
- The skill files (`SKILL.md`, `criteria.md`) sit beside the script, outside the Python package.

**Tech Stack:** Python 3.10 (PyMOL's embedded interpreter) and the PyMOL 3.2 API. The tests use pytest in the repository's uv virtualenv, with headless PyMOL for the live tests.

## Global Constraints

- **The spec's tables are binding.** Every band, target distance, colour RGB and class name comes from the spec's "Classes and criteria" section. Copy each value verbatim; do not re-derive one or round it.
- **One boundary rule** (spec, Classes and criteria, first paragraph):
  - a band "a–b" is the half-open interval [a, b);
  - "≤x" and "<x" mean [0, x);
  - "≥x" and ">x" mean [x, ∞) for distances and [x, 180] for angles;
  - an angle band that ends at 180 includes 180.
- The script uses only the standard library and the PyMOL API. There are two guarded module-level imports and no others: `CmdException` (Task 1) and the `cmd.extend` registration (Task 6), each inside `try/except ImportError`. Every other PyMOL import happens lazily, inside adapter functions, so the module imports with no PyMOL present.
- The script must run on Python 3.10, so it uses no 3.11+ syntax or stdlib (no `typing.Self`, no `ExceptionGroup`, no `tomllib`).
- The Python package under `src/` does not change. Neither does the PyMOL plugin `src/pymol_hyperpowers/plugin.py` or the wire protocol.
- Docstrings are reStructuredText. No emojis anywhere.
- Before every commit run `uv run ruff format --check src tests skills`, `uv run ruff check src tests skills`, `uv run mypy` and `uv run pytest`, and read their output. Then run the leak scan `git diff --cached | python3 ~/.claude/scripts/realval-scan.py`, which must print `hits: 0`.
- Commits carry no `Co-Authored-By` line and no AI attribution. Nothing is pushed.
- The interaction grades are `good`, `medium` and `poor`; clashes use `bad` and `ugly`, and metal contacts with no target use `ungraded`. The table's sort order is good, medium, poor, ugly, bad, ungraded.
- Class names, in table order:
  - `hbond`, `salt_bridge`, `halogen`, `pi_pi`, `cation_pi`, `metal` (the defaults);
  - then `aromatic_hbond`, `ch_pi`, `cf_carbonyl`, `chalcogen`, `amide_pi`, `sulfur_pi`, `anion_pi`, `n_pi_star`, `water_bridge`, `clash` (opt-in).
- **Band-edge tests in every detector task.** Each detector task adds `test_<class>_criteria_table`, which asserts that `CRITERIA["<class>"]` equals a literal transcribed from the spec's table for that class. The task reviewer checks that literal against the spec. Each task also adds `test_<class>_band_edges`, parametrized over every band's low end for every criterion. It places the geometry so that the criterion sits exactly on that low end, with every other criterion at Good, and asserts that the detector returns that band's grade. It adds one case just past the outermost edge (no row), and covers the 180° inclusion and the short-distance overrides where the class has them. Rule-graded classes (`salt_bridge`, `metal`) test the edges of their rules the same way.
- **Merge-expected files:** `skills/highlighting-interactions/scripts/pymol_interactions.py`, `tests/support/interactions.py`

## Review Focus

- **A ligand whose formal charges are all 0** (a common mmCIF case). It must give no salt bridge and no cation–π, and no crash. Pinned in Task 3 (`test_no_charges_no_salt_bridge`) and Task 4 (`test_zero_charges_default_detectors`).
- **A selection that contains its own hydrogens, called with `sel1` and `sel2` swapped.** The rows must be the same set with the sides swapped. Pinned in Task 6: `test_swapped_sides_give_mirrored_rows`.
- **An H-bond donor with two acceptors in range (bifurcated).** Both rows must be reported, not just one. Pinned in Task 3: `test_bifurcated_donor_reports_both`.
- **A fused ring system (indole, naphthalene) stacked over a benzene.** It must give one row per ring pair that passes, labeled `ring5` or `ring6`, and no row for the 9- or 10-atom envelope. Pinned in Task 2 (`test_indole_two_rings_no_envelope`) and Task 4 (`test_indole_stack_rows_per_ring`).
- **Selection names that need parentheses**, such as `resn MK1 or resn HOH` or `chain A and not hetatm`. The adapter wraps every user selection in parentheses before combining it. Pinned in Task 6: `test_selection_text_is_parenthesized`.

## Grounding

- **Loading a script by path in a test:** `tests/unit/test_plugin_parity.py:7-14` builds `IMPORT_AS_MODULE` with `importlib.util.spec_from_file_location`.
- **Compiling and importing under Python 3.10:** `tests/unit/test_plugin_parity.py:33-51` and `tests/support/py310.py:11-18` (`python310()`).
- **Live-test marker and PyMOL discovery:**
  - `tests/live/test_live_tools.py:10` sets `pytestmark = pytest.mark.live`;
  - `tests/support/live.py:19-25` (`pymol_executable()`) skips when no PyMOL is found;
  - `tests/support/live.py:46-62` runs the PyMOL subprocess with output to a file.
- **Per-file ruff target and ignores for code that runs inside PyMOL:** `pyproject.toml:32-34`, and the plugin ignores at `pyproject.toml:60`.
- **mypy configuration:** `pyproject.toml:70-78`, with `files = ["src"]` and the lazily imported PyMOL modules ignored.
- **Docstring style:** reST field lists, as in `tests/support/live.py:20` and throughout `src/pymol_hyperpowers/plugin.py`.
- **Skill file shape:** `skills/using-pymol/SKILL.md:1-12` (frontmatter, Overview, override sentence) and `skills/using-pymol/SKILL.md:78-89` (Common mistakes table).
- **Test data:** `tests/data/peptide.pdb`, referenced as `Path(__file__).resolve().parents[1] / "data" / ...` at `tests/live/test_live_tools.py:12`.
- **Error type inside PyMOL:** `none: no existing script raises pymol.CmdException`. This plan defines the fallback in Task 1.
- **Geometry and chemistry code:** `none: no existing geometry or chemistry code in the repository`.

---

## Stage 1: Core and default classes

### Task 1: Script skeleton, band grading and repository wiring

**Risk tier:** standard — new script plus lint and type configuration that every later task relies on.

**Depends on:** none

**Files:**
- Create: `skills/highlighting-interactions/scripts/pymol_interactions.py`
- Create: `tests/support/interactions.py`
- Create: `tests/unit/test_interactions_core.py`
- Modify: `pyproject.toml` (the `[tool.ruff.per-file-target-version]`, `[tool.ruff.lint.per-file-ignores]` and `[tool.mypy]` tables)

**Interfaces:**
- Produces, in `pymol_interactions.py`:
  - `Vec = tuple[float, float, float]`
  - `sub(a: Vec, b: Vec) -> Vec`, `add(a: Vec, b: Vec) -> Vec`, `scale(a: Vec, k: float) -> Vec`, `dot(a: Vec, b: Vec) -> float`, `cross(a: Vec, b: Vec) -> Vec`, `norm(a: Vec) -> float`, `dist(a: Vec, b: Vec) -> float`
  - `angle(a: Vec, b: Vec, c: Vec) -> float`: the angle at `b`, in degrees.
  - `centroid(points: Sequence[Vec]) -> Vec`
  - `newell_normal(points: Sequence[Vec]) -> Vec`: a unit vector.
  - `plane_deviation(points: Sequence[Vec]) -> float`: the largest distance from the Newell plane through the centroid.
  - `vector_angle(u: Vec, v: Vec) -> float`: degrees, 0–180.
  - `AtomKey = tuple[str, int]`: the object name and PyMOL's `index`.
  - `@dataclass class Atom` with:
    - `key: AtomKey`, `elem: str`, `name: str`, `resn: str`, `resi: str`, `chain: str`, `coord: Vec`;
    - `formal_charge: int = 0`, `vdw: float = 1.7`;
    - `side: int = 0`, which is 0, 1, 2 or 3 as defined in the spec's Core section;
    - `is_water: bool = False`, `is_protein: bool = False`;
    - `neighbors: list[tuple[AtomKey, int]] = field(default_factory=list)`, holding (neighbour key, bond order).
  - `Atom.label() -> str`: for example `"B/ASP 29/N"`, as `chain/resn resi/name`.
  - `class Structure`:
    - `__init__(self, atoms: Iterable[Atom])`;
    - `atoms: list[Atom]`;
    - `get(key: AtomKey) -> Atom`;
    - `bonded(atom: Atom) -> list[Atom]`;
    - `heavy_neighbors(atom: Atom) -> list[Atom]`;
    - `hydrogens(atom: Atom) -> list[Atom]`;
    - `side(n: int) -> list[Atom]`.
  - `Bands = tuple[tuple[str, float, float], ...]`, holding (grade, low, high) with `math.inf` for an open top.
  - `grade_value(bands: Bands, value: float) -> str | None`: applies the boundary rule; `value == high == 180.0` is inside.
  - `GRADE_ORDER: tuple[str, ...] = ("good", "medium", "poor", "ugly", "bad", "ungraded")`
  - `worst(grades: Iterable[str | None]) -> str | None`: returns `None` if any grade is `None`; otherwise the grade latest in `("good", "medium", "poor")`.
  - `class CmdException(Exception)`: aliased to `pymol.CmdException` when `pymol` imports, defined locally otherwise.
- Produces, in `tests/support/interactions.py`:
  - `SCRIPT_PATH: Path`
  - `load_script() -> types.ModuleType`: imports by path once and caches the module.
  - `atom(key: int, elem: str, coord: Vec, *, side: int, name: str = "", resn: str = "LIG", resi: str = "1", chain: str = "A", charge: int = 0, water: bool = False, protein: bool = False) -> Atom`: the object name is `"m"`.
  - `bond(structure_atoms: list[Atom], i: int, j: int, order: int = 1) -> None`: adds the bond to both atoms' `neighbors`.

**Mirror:** `tests/unit/test_plugin_parity.py:7-14,33-51` for loading by path and the Python 3.10 checks.

- [ ] **Step 1: Write the failing tests in `tests/unit/test_interactions_core.py`**

```python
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

def test_worst_grade_and_missing_criterion():
    m = load_script()
    assert m.worst(["good", "poor", "medium"]) == "poor"
    assert m.worst(["good", None]) is None

def test_vectors():
    m = load_script()
    assert m.angle((1, 0, 0), (0, 0, 0), (0, 1, 0)) == pytest.approx(90.0)
    assert m.plane_deviation([(0, 0, 0.1), (1, 0, -0.1), (1, 1, 0.1), (0, 1, -0.1)]) == pytest.approx(0.1, abs=1e-6)
    n = m.newell_normal([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)])
    assert abs(n[2]) == pytest.approx(1.0)

def test_script_compiles_under_python_310():  # py_compile under python310(), returncode 0
def test_script_imports_under_python_310_without_pymol():  # -I import by path prints "ok"
```

- [ ] **Step 2: Run `uv run pytest tests/unit/test_interactions_core.py -v`.** Expected: FAIL, because the script file does not exist.

- [ ] **Step 3: Create the script with the Interfaces above.** Give it a module docstring saying how to load it: `run <path>/pymol_interactions.py`.

- [ ] **Step 4: Wire `pyproject.toml`.**
  - Add `"skills/highlighting-interactions/scripts/pymol_interactions.py" = "py310"` under per-file-target-version.
  - Add per-file ignores for the script: `["T201", "PLC0415", "INP001"]`, with a comment giving the reason for each (it prints the table, imports PyMOL lazily, and is a standalone script).
  - Set mypy `files = ["src", "skills/highlighting-interactions/scripts/pymol_interactions.py"]`.

- [ ] **Step 5: Run the four checks from Global Constraints.** Expected: the new tests pass, ruff and mypy are clean, and the full suite passes.

- [ ] **Step 6: Commit.** Message: `Add the interactions script skeleton and band grading`.

### Task 2: Neighbour grid and chemical perception

**Risk tier:** standard — perception decides every detector's candidates.

**Depends on:** Task 1

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py`
- Test: `tests/unit/test_interactions_perception.py`

**Interfaces:**
- Consumes: `Atom`, `Structure`, the vector helpers, and `newell_normal` and `plane_deviation` (Task 1).
- Produces:
  - `class Grid`:
    - `__init__(self, atoms: Iterable[Atom], cell: float = 6.0)`;
    - `near(point: Vec, radius: float) -> list[Atom]`, which returns the atoms within `radius` (radius ≤ cell).
  - `METALS: frozenset[str] = frozenset({"NA", "K", "MG", "CA", "MN", "FE", "CO", "NI", "CU", "ZN"})`, compared against `elem.upper()`.
  - `is_polar_h(s: Structure, a: Atom) -> bool`, `is_donor(s, a) -> bool`, `is_acceptor(s, a) -> bool` and `is_sp2_acceptor(s, a) -> bool`, with the definitions in the spec (Core, Perception).
  - `@dataclass class Ring` with `atoms: tuple[Atom, ...]`, `center: Vec` and `normal: Vec`, plus `label() -> str` such as `"B/PHE 82/ring6"`, taken from the first atom's residue and the ring size.
  - `aromatic_rings(s: Structure, side: int) -> list[Ring]`: 5- and 6-membered cycles only, planar within 0.15 Å. Every ring carbon needs a bond of order 2 or 4, unless no bond of order above 1 exists among that side's atoms.
  - `@dataclass class ChargedGroup` with `atoms: tuple[Atom, ...]`, `charge: int` (the net formal charge, nonzero; detectors use its sign), `center: Vec`, `heteroatoms: tuple[Atom, ...]` (the group's N and O), and `label() -> str`.
  - `charged_groups(s: Structure, side: int) -> list[ChargedGroup]`: the resonance-partner rule from the spec; two charged atoms that share a central atom form one group.

- [ ] **Step 1: Write the failing tests.** They build molecules with `atom` and `bond` from `tests/support/interactions.py` using ideal coordinates. Use these names and assertions:
  - `test_grid_near_matches_brute_force`: 200 random atoms (seeded), 20 query points, radius 4.0; the result sets equal a brute-force search.
  - `test_benzene_is_one_aromatic_ring`: one ring of 6 atoms; `label()` ends with `ring6`; `|normal · z| == approx(1)` for a benzene in the xy plane.
  - `test_pyridine_ring_and_n_acceptor`: one ring; the ring N `is_acceptor` and `is_sp2_acceptor`.
  - `test_indole_two_rings_no_envelope`: exactly two rings, sizes {5, 6}.
  - `test_puckered_five_ring_rejected`: one ring atom 0.4 Å out of plane gives no ring.
  - `test_ring_without_bond_orders_found`: benzene with all bonds of order 1, and no multiple bonds in the molecule, still gives one ring.
  - `test_cyclohexadiene_like_ring_rejected`: a planar ring with one carbon that has no multiple bond, in a molecule that has multiple bonds elsewhere, gives no ring.
  - `test_amide_n_not_acceptor_hydroxyl_both`: an amide N with one H is not an acceptor and is a donor; a hydroxyl O is both.
  - `test_carboxylate_group`: an acetate with charge −1 on one O gives one group with `charge == -1`, the atoms {C, O1, O2}, and heteroatoms both O.
  - `test_guanidinium_group`: an Arg-like group with +1 on NH2 gives one group of {CZ, NE, NH1, NH2} with `charge == 1`.
  - `test_lysine_group`: an NZ with +1 gives the group {NZ}.
  - `test_phosphate_group`: a phosphate with −1 on two O gives one group with `charge == -2` containing P and its four O.
  - `test_no_charges_no_groups`: a carboxylate with all charges 0 gives `[]`.

- [ ] **Step 2: Run `uv run pytest tests/unit/test_interactions_perception.py -v`.** Expected: FAIL, because the names are not defined.

- [ ] **Step 3: Implement.** The approach is not fixed by the tests in two places:
  - **Cycle finding:** a BFS from each bond that looks for the shortest path back, capped at ring size 6. Rings are deduplicated by their frozenset of atom keys.
  - **The no-envelope rule** holds because only rings of size 5 and 6 are searched.

- [ ] **Step 4: Run the tests.** Expected: PASS.

- [ ] **Step 5: Run the checks and commit.** Message: `Add neighbour grid and chemical perception`.

### Task 3: Hydrogen-bond and salt-bridge detectors

**Risk tier:** standard — the two most-used classes, with the spec's notes and overrides.

**Depends on:** Task 2

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py`
- Test: `tests/unit/test_interactions_polar.py`

**Interfaces:**
- Consumes: `Grid`, the perception functions, `ChargedGroup`, `grade_value` and `worst` (Tasks 1 and 2).
- Produces:
  - `@dataclass class Centroid` with `label: str` and `coord: Vec`.
  - `Endpoint = AtomKey | Centroid` (written as `Union[AtomKey, Centroid]` for Python 3.10 runtime safety in aliases).
  - `@dataclass class Interaction` with:
    - `kind: str`, `grade: str`;
    - `atoms1: tuple[str, ...]` and `atoms2: tuple[str, ...]`, the labels of side-1 and side-2 participants. Donor-side H-bond participants are `(donor label, H label)`.
    - `measures: dict[str, float]`;
    - `note: str`;
    - `end1: Endpoint`, `end2: Endpoint`.
    - `side3: tuple[AtomKey, ...] = ()`, the keys of external participants (a water or metal). They are keys, not labels, so the adapter can draw to them; labels come from `Structure.get(key).label()`.
  - `CRITERIA: dict[str, dict[str, Bands]]`, with keys from the spec tables. This task fills `"hbond"` with the keys `"h_a"`, `"d_a"`, `"dha"`, `"hax"` and `"oop"`, and `"salt_bridge"`, graded by rule rather than by bands (see Step 3).
  - `detect_hbond(s: Structure, grid: Grid, heavy: bool = False) -> list[Interaction]`: one row per (polar H, acceptor) pair across sides 1 and 2. `end1` and `end2` are the H and the acceptor (or the donor heavy atom and the acceptor when `heavy`), in side order.
  - `detect_salt_bridge(s: Structure, grid: Grid) -> list[Interaction]`: one row per pair of oppositely charged groups. The ends are the closest heteroatom pair. The measures are `"min"` and `"cen"`.
  - `DETECTORS: dict[str, Callable[..., list[Interaction]]]`: filled with `"hbond"` and `"salt_bridge"` here. Later tasks add their own entries.

- [ ] **Step 1: Write the failing tests.** Geometry is built about a fixed acceptor; a helper in the test module places the H at a given H···A distance and D–H···A angle.
  - `test_hbond_grades`, parametrized:
    - H···A 1.9, D–H···A 165, H···A–X 120 → `good`;
    - H···A 2.3, D–H···A 165 → `medium`;
    - H···A 2.6 → `poor`;
    - H···A 2.85 → no row;
    - D–H···A 125 → `poor`;
    - D–H···A 115 → no row;
    - H···A–X 85 → no row.
  - `test_hbond_exact_edge_is_next_band`: H···A exactly 2.5 → `poor`.
  - `test_hbond_out_of_plane_carbonyl`: a carbonyl acceptor with H 30° out of the C=O plane → `medium`, 45° → `poor`.
  - `test_hbond_ring_n_plane`: a pyridine N acceptor, H in the ring plane → `good`, 30° out of plane → `medium`.
  - `test_hbond_fused_ring_n_uses_its_own_ring`: purine N7, which is in the 5-ring only. The H is placed in the 5-ring's plane but 30° out of the 6-ring's plane (built by tilting the 6-ring about the fusion bond), and the row grades `good`. The spec's "smaller ring when it is in two" rule never has two candidates for an acceptor: an acceptor ring N has at most two bonded atoms, so it lies in exactly one 5- or 6-membered ring. The implementation picks the ring that contains the N, and the smallest such ring if a malformed input ever gives two.
  - `test_charge_assisted_note`: donor in a +1 group and acceptor in a −1 group → `"charge-assisted"` in the note. With D···A 2.4, the row grades `medium` and its note contains `"short charge-assisted (Steiner strong)"`.
  - `test_short_neutral_note`: a neutral pair with H···A 1.5 → `poor`, and the note contains `"shorter than typical; check for a clash"`.
  - `test_bifurcated_donor_reports_both`: one H, two acceptors both in Good geometry → two rows.
  - `test_heavy_ends_at_donor`: with `heavy=True`, `end1` is the donor heavy atom's key.
  - `test_salt_bridge_grades`: guanidinium against carboxylate.
    - min 2.9 and cen 3.8 → `good`;
    - min 3.5 → `medium`;
    - min 3.0 with cen 4.3 → `medium`;
    - min 4.4 with cen 5.0 → `poor`;
    - cen 5.6 → no row.
  - `test_salt_bridge_and_hbond_both_reported`: one pair that is both gives a row in each detector.
  - `test_no_charges_no_salt_bridge`: the same geometry with charges 0 → no salt-bridge rows.

- [ ] **Step 2: Run the tests.** Expected: FAIL.

- [ ] **Step 3: Implement.**
  - **Salt bridge:** the grades follow the spec's rule table:
    - Good when min < 3.2 and cen < 4.0, as half-open edges;
    - Medium when min is in [3.2, 4.0), or min < 3.2 with cen ≥ 4.0;
    - Poor when min ≥ 4.0 and cen < 5.5.
  - **H-bond notes and overrides:**
    - the Medium override for D···A < 2.5 applies only to charge-assisted pairs;
    - the out-of-plane criterion applies only to sp2 acceptors;
    - `hax` is the worst over the acceptor's heavy neighbours.

- [ ] **Step 4: Run the tests.** Expected: PASS.

- [ ] **Step 5: Add `test_script_classifies_an_hbond_under_python_310`** to `tests/unit/test_interactions_core.py`. It runs a short snippet under `python310()`: load by path, build a water dimer at Good geometry, run `detect_hbond`, and print the grade. Expected stdout: `good`. Run it; expect PASS.

- [ ] **Step 6: Run the checks and commit.** Message: `Add hydrogen-bond and salt-bridge detectors`.

### Task 4: Halogen-bond, π–π and cation–π detectors

**Risk tier:** standard — geometry-heavy classes with derived quantities (θ1, θ2, offset, interplane angle).

**Depends on:** Task 3

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py`
- Test: `tests/unit/test_interactions_aromatic.py`

**Interfaces:**
- Consumes: `Ring`, `aromatic_rings`, `ChargedGroup`, `Interaction`, `Centroid`, `CRITERIA` and `DETECTORS` (Tasks 2 and 3).
- Produces:
  - `BONDI: dict[str, float] = {"CL": 1.75, "BR": 1.85, "I": 1.98, "N": 1.55, "O": 1.52, "S": 1.80}`
  - `detect_halogen(s, grid) -> list[Interaction]`, with the measures `"d"`, `"r_xb"`, `"theta1"` and `"theta2"`.
  - `detect_pi_pi(s, grid) -> list[Interaction]`, with the measures `"dcc"`, `"offset"` and `"plane_angle"`. The ends are two `Centroid`s labeled with `Ring.label()`.
  - `detect_cation_pi(s, grid) -> list[Interaction]`, with the measures `"d"` and `"angle"`. `end1` or `end2` on the cation side is the group atom nearest the group centroid; the ring side is a `Centroid`.
  - The `DETECTORS` entries for these three.

- [ ] **Step 1: Write the failing tests.**
  - `test_halogen_grades`: C–Cl···O=C with the O placed by R_XB, θ1 and θ2.
    - R 0.90, θ1 170, θ2 120 → `good`;
    - R 0.97 → `medium`;
    - R 1.02 with d < 4.0 → `poor`;
    - θ1 150 → `medium`;
    - θ1 142 → `poor`;
    - θ1 135 → no row;
    - θ2 85 → `poor`;
    - R 0.78 → `poor`.
  - `test_fluorine_not_a_halogen_donor`: C–F at Good geometry → no row.
  - `test_pi_pi_parallel_grades`, benzene dimer:
    - parallel, vertical 3.6, offset 1.6 → `good`;
    - offset 0.5 (sandwich) → `medium` with note `"sandwich"`;
    - dcc 4.2 → `medium`;
    - dcc 5.0 → `poor`;
    - plane angle 40 → no row.
  - `test_pi_pi_t_shaped_grades`:
    - perpendicular, dcc 5.0, offset 0 → `good`;
    - dcc 5.4 → `medium`;
    - plane angle 55 → `poor`;
    - offset 2.5 → no row.
  - `test_indole_stack_rows_per_ring`: an indole stacked over benzene so that both indole rings are within the Poor limits → two rows, labels ending `ring5` and `ring6`.
  - `test_cation_pi_grades`: a Lys NZ (+1) over a benzene.
    - d 3.8, angle 10 → `good`;
    - d 4.6 → `medium`;
    - angle 30 → `medium`;
    - d 5.5 → `poor`;
    - angle 65 → no row;
    - d 3.2 → `poor` with note `"short"`.
  - `test_zero_charges_default_detectors`: a Lys-like NZ over a benzene and an Arg-like group against a carboxylate, at Good geometry, with every formal charge 0. Every detector in `DETECTORS` runs without raising, and no row has kind `salt_bridge` or `cation_pi`.

- [ ] **Step 2: Run the tests.** Expected: FAIL.

- [ ] **Step 3: Implement.**
  - **Interplane angle:** fold `vector_angle(n1, n2)` into 0–90.
  - **Offset:** the minimum over both directions, as the spec defines it.
  - **Geometry choice:** parallel when the angle is < 30, T-shaped when ≥ 50, and no row in between.
  - **θ2:** the worst over the acceptor's heavy neighbours.

- [ ] **Step 4: Run the tests.** Expected: PASS.

- [ ] **Step 5: Run the checks and commit.** Message: `Add halogen-bond, pi-pi and cation-pi detectors`.

### Task 5: Metal-coordination detector

**Risk tier:** standard — a target table, donor typing, and the side-3 and ungraded paths.

**Depends on:** Task 3

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py`
- Test: `tests/unit/test_interactions_metal.py`

**Interfaces:**
- Consumes: `METALS`, `charged_groups`, `Interaction`, `CRITERIA` and `DETECTORS`.
- Produces:
  - `METAL_TARGETS: dict[str, dict[str, float]]`: the spec's Harding Table 4 values, keyed by metal (upper case) and then by donor type, one of `"OH2"`, `"ASPGLU_O"`, `"CO"`, `"HIS_N"` and `"CYS_S"`. Ni has only `"HIS_N": 2.10`.
  - `donor_type(s: Structure, a: Atom) -> tuple[str, str]`: (type, note), using the spec's mapping, including the `OH2 target used` and `His N target used` notes.
  - `detect_metal(s, grid) -> list[Interaction]`. Pairs are a metal and a donor on sides 1 and 2, or a side-3 metal with a donor on side 1 or 2. Graded rows have the measures `"d"`, `"target"` and `"delta"`; an `ungraded` row has only `"d"`. An external metal's key goes in `side3`.

- [ ] **Step 1: Write the failing tests.**
  - `test_zinc_his_grades`: Zn to a His ring N.
    - d 2.03 → `good`;
    - d 2.30 → `medium`;
    - d 2.60 → `poor`;
    - d 2.85 → no row;
    - d 1.80 (Δ −0.23) → `medium`;
    - d 1.70 → `poor`.
  - `test_sodium_wider_bins`: Na to a water O. d 2.61 (Δ 0.20) → `good`, and d 2.85 (Δ 0.44) → `medium`.
  - `test_magnesium_nitrogen_ungraded`: Mg to an N at 2.2 → grade `ungraded` and `measures == {"d": approx(2.2)}`. With N at 3.1 → no row.
  - `test_external_metal_pairs_with_both_sides`: a side-3 Zn with one side-1 donor and one side-2 donor → two rows, each with the Zn's key in `side3`.
  - `test_hydroxyl_uses_oh2_target_with_note`: the note contains `"OH2 target used"`.
  - `test_bidentate_note`: both O of one carboxylate within the Poor limit → each row's note contains `"bidentate"`.

- [ ] **Step 2: Run the tests.** Expected: FAIL.

- [ ] **Step 3: Implement.** The Δ bands are taken from the spec's metal table, as half-open intervals: the Na and K columns for those metals, and the other column for the rest.

- [ ] **Step 4: Run the tests.** Expected: PASS.

- [ ] **Step 5: Run the checks and commit.** Message: `Add the metal-coordination detector`.

### Task 6: PyMOL adapter, drawing and the printed table

**Risk tier:** standard — mutates the PyMOL scene (objects, settings, h_add) and defines the public command.

**Depends on:** Task 4, Task 5

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py`
- Test: `tests/unit/test_interactions_adapter.py`

**Interfaces:**
- Consumes: `DETECTORS`, `Interaction`, `Centroid`, `Structure` and `Atom`.
- Produces:
  - `CLASS_ORDER: tuple[str, ...]`: all 16 names in the Global Constraints order. `DEFAULT_CLASSES: tuple[str, ...]`: the six defaults.
  - `valid_classes() -> list[str]`: the names in `CLASS_ORDER` that have a `DETECTORS` entry. After Stage 1 that is the six defaults; Tasks 8–10 extend it by registering their detectors. No opt-in name is accepted before its detector exists.
  - `CH_CLASSES = frozenset({"aromatic_hbond", "ch_pi"})`
  - `COLORS: dict[str, Vec]`: the RGB values on a 0–255 scale from the spec's class table. Keys are class names, except that `clash` is replaced by `"clash_bad"` and `"clash_ugly"`.
  - `parse_classes(text: str) -> list[str]`: split on `+`, then expand `default` (to `DEFAULT_CLASSES`) and `all` (to `valid_classes()`), deduplicate keeping `CLASS_ORDER` order, and raise `CmdException` listing `valid_classes()` on any name not in it.
  - `parse_flag(value: object, name: str) -> bool`: accepts 0, 1, "0" and "1"; anything else raises `CmdException(f"{name} must be 0 or 1")`.
  - `validate(cmd: Any, sel1: str, sel2: str) -> None`. It raises `CmdException` with one of these messages:
    - `"sel1 matched no atoms"`;
    - `"sel2 matched no atoms"`;
    - `"sel1 and sel2 overlap"`;
    - `"no polar hydrogens; add them as in the using-pymol skill"`.

    It needs only `cmd.count_atoms(sel)`.
  - `read_structure(cmd: Any, sel1: str, sel2: str, classes: Sequence[str], state: int) -> Structure`: `interactions` passes `cmd.get_state()`, PyMOL's current state, and `read_structure` passes it to `cmd.get_model`. It builds the external selection (waters for `water_bridge`, metals for `metal`) and assigns sides as in the spec's adapter step 4.
  - `ensure_ch_hydrogens(cmd: Any, sel1: str, sel2: str) -> bool`: returns whether hydrogens were added.
  - `draw(cmd: Any, name: str, rows: Sequence[Interaction], s: Structure) -> dict[int, str | None]`: maps each row's position to its object name, or `None` for `ungraded`.
  - `apply_backbone_overrides(cmd: Any, rows: Sequence[Interaction], drawn: Mapping[int, str | None], s: Structure) -> list[str]`: returns the atom labels it changed.
  - `format_table(rows: Sequence[Interaction], drawn: Mapping[int, str | None], extras: Sequence[str], s: Structure) -> str`: the structure supplies the labels of `side3` keys.
  - `to_dict(row: Interaction, obj: str | None, s: Structure) -> dict[str, Any]`: the keys are `class`, `grade`, `atoms1`, `atoms2`, `via`, `measures`, `note`, `drawn` and `object`. `via` is the labels of `row.side3`, the external water or metal atoms; it is always present and is an empty list when there are none.
  - `interactions(sel1: str, sel2: str, classes: str = "default", name: str = "interactions", heavy: object = 0, quiet: object = 0) -> list[dict[str, Any]]`
  - At module end: `cmd.extend("interactions", interactions)`, inside `try: from pymol import cmd` so that importing without PyMOL does nothing.

**Mirror:** none for drawing. The probe that confirmed repeated `cmd.distance` calls append to one object, and that `dash_color` can be set per object, is recorded in the spec under Objects.

- [ ] **Step 1: Write the failing unit tests.** They use a small stub `cmd` defined in the test module, which records calls and answers `count_atoms` from a dict.
  - `test_parse_classes`:
    - `"default"` → the six defaults in order;
    - `"hbond+hbond"` → `["hbond"]`;
    - `"all"` → `valid_classes()`, and every name in it has a `DETECTORS` entry;
    - a name in `CLASS_ORDER` that has no detector registered (simulate one by removing a `DETECTORS` entry with `monkeypatch.delitem`) raises `CmdException`;
    - `"hbnd"` raises `CmdException` whose message contains `"hbond"`.
  - `test_parse_flag`: `"0"` → False, `"1"` → True, `1` → True; `"2"` and `"yes"` raise.
  - `test_validate_errors`: each of the four messages, from stub counts.
  - `test_selection_text_is_parenthesized`: with `sel1 = "resn MK1 or resn HOH"` and `sel2 = "chain A and not hetatm"`, `validate` records:
    - a query exactly `"(resn MK1 or resn HOH)"`;
    - a query exactly `"(chain A and not hetatm)"`;
    - an overlap query that contains both parenthesized strings;
    - in every recorded query, each occurrence of either raw selection text immediately preceded by `"("`.

    The same occurrence check applies to the selection strings `read_structure` passes to the stub's `get_model` and `count_atoms`.
  - `test_read_structure_uses_current_state`: a stub whose `get_state()` returns 2 → `get_model` is called with state 2. A second variant goes through `interactions`, with the stub's `get_state` returning 3 → `get_model` receives 3.
  - `test_format_table_sorts_and_counts`: rows given out of order come back as hbond good (H···A 1.8), hbond good (H···A 2.0), hbond poor, salt_bridge medium. The two good rows are given in reverse distance order, so the first-distance tie-breaker is tested. A per-class counts line such as `hbond: good 1, medium 0, poor 1` is printed. Drawn is shown as `yes` or `poor`.
  - `test_to_dict_keys`: exactly the documented keys. An `ungraded` row has `drawn` False and `object` None.
  - `test_swapped_sides_give_mirrored_rows`: run all default detectors on a structure that has one row of each default class, then on the same structure with sides 1 and 2 swapped. Normalise each row to `(kind, grade, atoms1, atoms2, end1, end2, side3, rounded measures)`. Each swapped row equals an original row with `atoms1`/`atoms2` exchanged and `end1`/`end2` exchanged, and the counts match one to one.

- [ ] **Step 2: Run the tests.** Expected: FAIL.

- [ ] **Step 3: Implement the adapter, following the spec's numbered adapter steps 1–10.** Points the tests do not fix:
  - **User selections:** every one is wrapped in parentheses before it is combined.
  - **Atom selection for drawing:** `f"({obj} and index {idx})"`.
  - **Centroid pseudoatoms:** named `c1`, `c2`, … in `<name>_centroids`, which is hidden. One pseudoatom per distinct centroid label.
  - **Labels:** `cmd.hide("labels", obj)` after each distance object is filled.
  - **Colours:** `cmd.set_color(f"hp_{key}", list(rgb))` once per colour used, then `cmd.set("dash_color", f"hp_{key}", obj)`.
  - **Poor objects:** `<name>_<class>_poor`, disabled after creation.
  - **Clash objects:** `<name>_clash_bad` and `<name>_clash_ugly`.
  - **Group:** everything goes into `cmd.group(name, ...)`. The previous group and its members are deleted first, with `cmd.delete(f"{name}_*")` and `cmd.delete(name)`.
  - **Backbone override paths:**
    - N: the N, CA and the H on N;
    - O: the O, C and CA;
    - C: the C and CA;
    - CA: the CA.
    
    A hydrogen on a backbone N takes the N path. Apply with `cmd.set("cartoon_side_chain_helper", 0, sel)`. Overrides apply only to drawn Good and Medium rows on `is_protein` atoms named N, C, O or CA.
  - **Return value:** the rows' dicts, also when `quiet` is set.

- [ ] **Step 4: Run the tests.** Expected: PASS.

- [ ] **Step 5: Run the checks and commit.** Message: `Add the PyMOL adapter, drawing and table`.

### Task 7: Live tests for Stage 1 (1HSG, a second entry, the adapter contract)

**Risk tier:** low — test-only and test data; no script behaviour changes unless a test exposes a bug, which then goes back through the owning task's reviewer.

**Depends on:** Task 6

**Files:**
- Create: `tests/support/pymol_script.py`
- Create: `tests/data/1hsg.cif`, copied from `/private/tmp/claude-502/pymolprobe/1hsg.cif` if that file still exists; otherwise fetched from RCSB (see Step 1).
- Create: `tests/data/interactions/` with hand-built PDB files (Step 3).
- Create: `tests/data/<second entry>_site.pdb`
- Create: `tests/live/test_live_interactions.py`

**Interfaces:**
- Consumes: `interactions(...)` and the object naming from Task 6, plus `pymol_executable()` from `tests/support/live.py:19-25`.
- Produces, in `tests/support/pymol_script.py`:
  - `run_pymol(script: str, tmp_path: Path, timeout: float = 120) -> str`. It writes `script` to `tmp_path / "probe.py"`, runs `[pymol, "-cqk", path]` with output to a file (as in `tests/support/live.py:46-62`), and returns the output text. It raises `AssertionError` with the output when the exit status is nonzero.
  - `RESULT_MARK = "@@RESULT@@"` and `result_json(output: str) -> Any`, which parses the JSON printed after the mark. Live scripts end with `print(RESULT_MARK + json.dumps(...))`.

**Mirror:** `tests/live/test_live_tools.py:1-15` (marker, data paths) and `tests/support/live.py:19-25,46-62`.

- [ ] **Step 1: Get 1HSG.** Copy it from the scratch path above. If the scratch copy is gone, fetch `https://files.rcsb.org/download/1HSG.cif`. The sandbox blocks RCSB, so the controller runs that fetch outside the sandbox. Commit the whole file.

- [ ] **Step 2: Choose the second entry.** Assumption: a PDB entry under about 300 residues has a ligand with a halogen bond, a salt bridge and an aromatic stack. Validate it before this task's Step 5:
  - The controller fetches up to five candidates outside the sandbox. Halogenated ligands from Auffinger 2004 or Wilcken 2013 complexes are good choices.
  - For each candidate, prepare it as in `using-pymol` (charges, polar H) and run `interactions ligand, site`.
  - Keep the first candidate whose table has all three classes at Good or Medium.
  - Trim it to the ligand plus residues within 8 Å and save it as `tests/data/<id>_site.pdb`.
  - If no candidate has all three, use two entries that cover them between them, and say so in the commit message.
  - If none of the five works, stop and report this to the human partner rather than guessing.

- [ ] **Step 3: Build the adapter-contract structures.** These are hand-built PDB files in `tests/data/interactions/`, with exact coordinates, CONECT records for the bonds, and formal charges in columns 79–80:
  - `hbond_pair.pdb`: an acetamide ligand (resn LIG, chain L) H-bonded at Good geometry to an N-methylacetamide "protein" residue (resn GLY with backbone names N, CA, C, O, chain A, ATOM records). It contains one backbone N–H donor and one backbone O acceptor, with the H atoms present.
  - `zinc_site.pdb`: a Zn (resn ZN, HETATM, chain Z) with one His-like ring (chain A) at 2.03 Å and one ligand carboxylate O (chain L) at 2.00 Å, plus a separate Mg with an N at 2.2 Å for the ungraded case.
  - `stack.pdb`: a benzene ligand over a Phe-like ring at parallel-displaced Good geometry, and a Lys-like NZ (+1) over the ligand ring at Good cation–π geometry.

- [ ] **Step 4: Write the failing live tests** (`pytestmark = pytest.mark.live`). Each runs a script through `run_pymol` that loads the data, runs the skill script with `run`, calls `interactions` as typed command text through `cmd.do(...)` where noted, and prints the result JSON.
  - `test_1hsg_hbonds`: with MK1 against the `byres` site, prepared with the charges and polar-H commands from `skills/using-pymol/SKILL.md:31-36`, the `hbond` rows include:
    - a donor H on MK1 with acceptor `A/ASP 25/OD2`;
    - `B/ARG 8` donor to MK1 `N5`;
    - an MK1 H to `B/GLY 27/O`;
    - the `B/ASP 29/N` H to MK1 `O4`.

    Each of these is `good` or `medium`.
  - `test_1hsg_backbone_overrides`: after the call, `cartoon_side_chain_helper` reads 0 on the atoms `B/GLY 27` C, O and CA and on `B/ASP 29` N, CA and its H. It reads 1 (the global value) on `B/GLY 27/N`.
  - `test_1hsg_poor_objects_disabled`: every object whose name ends `_poor` is in the group and not in `cmd.get_names("objects", enabled_only=1)`. Every non-Poor distance object is enabled.
  - `test_1hsg_chain_timing`: `interactions chain A and polymer.protein, chain B and polymer.protein` finishes in under 30 s, measured inside PyMOL with `time.perf_counter`. Assumption from the spec: these times hold on the user's laptop. This test validates it; if it fails, report it to the human partner rather than raising the limit.
  - `test_second_entry_classes`: the table has a `halogen`, a `salt_bridge` and a `pi_pi` row at Good or Medium. When two entries are used, this becomes one test per entry.
  - `test_typed_command_and_rerun`: `cmd.do("interactions lig, site")` twice on `hbond_pair.pdb` leaves exactly one `interactions` group and one `interactions_hbond`. The return of `interactions(..., quiet=1)` has the documented keys, and with `quiet=1` the output has no table header line.
  - `test_heavy_flag_typed`: on `hbond_pair.pdb`, `cmd.do("interactions lig, site, heavy=0")` draws from the H. `cmd.do("interactions lig, site, heavy=1")` draws from the donor N. Check each with `cmd.get_raw_distances("interactions_hbond")`, which returns the endpoint atoms as `(object, index)` pairs: the donor-side endpoint is an atom with `elem H` for `heavy=0` and `elem N` for `heavy=1`.
  - `test_labels_hidden_and_centroids_hidden`: on `stack.pdb`, `interactions_centroids` exists and has no visible representation, and the labels of `interactions_pi_pi` are hidden.
  - `test_external_zinc_and_ungraded_magnesium`: on `zinc_site.pdb` with `lig` against the His chain, the Zn is in neither selection. The rows are a `metal` row to the His N and one to the carboxylate O, both with the Zn label in `via`, plus an `ungraded` Mg row with `drawn` false and `object` None.
  - `test_current_state_used`: on `hbond_pair.pdb`, `cmd.create("pair", "all", 1, 2)` makes state 2, then `cmd.translate([10, 0, 0], "pair and chain L", state=2)`. With `cmd.frame(1)`, `interactions` gives an `hbond` row; with `cmd.frame(2)` it gives none.
  - `test_unknown_class_error_reported`: `cmd.do("interactions lig, site, classes=hbnd")` prints an error naming the valid classes, and no `interactions` group is created.

- [ ] **Step 5: Run `uv run pytest -m live tests/live/test_live_interactions.py -v`.** Expected: these tests fail before Steps 3–4 are complete and pass once they are. A failure that points to a script bug goes back to the task that owns the code, as a fix with its own unit test.

- [ ] **Step 6: Stage 1 verification.** Run the four checks and `uv run pytest -m live`. Expected: all pass, and the live run reports more than 0 passed.

- [ ] **Step 7: Commit.** Message: `Add live tests for the interactions classifier`.

### Task 8: Hydrogen counts, perception context and the `hydrogens` parameter

**Risk tier:** standard — changes the perception every detector relies on, and the public command.

**Depends on:** Task 7

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py`
- Test: `tests/unit/test_interactions_hydrogens.py` (new), `tests/unit/test_interactions_adapter.py`, `tests/unit/test_interactions_perception.py`, `tests/unit/test_interactions_aromatic.py`, `tests/unit/test_interactions_metal.py`

**Interfaces:**
- Consumes: `Atom`, `Structure`, `aromatic_rings`, `charged_groups`, `is_donor`, `is_acceptor`, `is_sp2_acceptor`, `donor_type`, `validate`, `read_structure`, `ensure_ch_hydrogens` and `interactions` (Tasks 1–7).
- Produces:
  - `HYDROGEN_MODES: tuple[str, ...] = ("auto", "explicit", "heavy")`.
  - `Structure.__init__(self, atoms: Iterable[Atom], hydrogen_mode: str = "auto")`, storing `self.hydrogen_mode`. The name avoids the existing `Structure.hydrogens(atom)` method, which keeps its meaning (placed hydrogens bonded to an atom). Existing callers keep working unchanged.
  - `parse_hydrogens(value: object) -> str`: strips and lowercases; anything not in `HYDROGEN_MODES` raises `CmdException("hydrogens must be one of auto, explicit, heavy")`.
  - `perception_rings(s: Structure) -> list[Ring]`: aromatic rings over every atom in the structure, whatever its side, cached on the structure. `aromatic_rings(s, side)` is unchanged and still serves the π classes.
  - `hydrogen_count(s: Structure, a: Atom) -> int` for N, O, S and C, following the spec's Hydrogen handling rules (placed count when the residue has placed H and the mode is not `heavy`; otherwise implicit from the target valence, formal charge and bond orders, order 4 counting 1.5, rounded down, floored at 0; the five-membered-ring override; carbons use their own placed H when they have any).
  - `is_tautomer_unknown(s: Structure, a: Atom) -> bool`.
  - `lacks_bond_orders(s: Structure, a: Atom) -> bool`: the atom's residue has two or more heavy atoms, is not water, and has no bond above order 1.
  - `is_donor`, `is_acceptor`, `is_sp2_acceptor` and `donor_type` use `hydrogen_count` wherever they counted hydrogens on N, O or S. A tautomer-unknown N is both a donor and an acceptor. Ring membership in `is_sp2_acceptor` and `_plane_normal` uses `perception_rings`.
  - `validate(cmd, sel1, sel2)` no longer raises the polar-hydrogen error.
  - `read_structure(cmd, sel1, sel2, classes, state, hydrogens: str = "auto") -> Structure`: reads `byres ((sel1) extend 1 or (sel2) extend 1) or <external>`; sides are assigned exactly as before; under `heavy` it drops every hydrogen; it returns `Structure(atoms, hydrogens)`.
  - `interactions(sel1, sel2, classes="default", name="interactions", heavy=0, quiet=0, hydrogens="auto")`: `hydrogens` parsed with `parse_hydrogens` before any scene change.
  - `ensure_ch_hydrogens` is deleted, with its unit test; nothing calls it after this task (spec decision: C–H without `h_add`).
  - `compose_note(parts: Iterable[str]) -> str`: orders and joins notes per the spec's "Notes on one row", dropping empties and duplicates.
  - `perception_notes(s: Structure, atoms: Iterable[Atom]) -> list[str]`: for the N, O and S atoms among `atoms` (a row's donor and acceptor atoms, or a metal row's donor atom), returns `"tautomer unknown"` when any is tautomer unknown and `"bond orders missing"` when any has an implicit count and `lacks_bond_orders`. Every detector whose rows depend on donor or acceptor perception passes its participants through it and builds its note with `compose_note`: this task retrofits `detect_halogen` (the acceptor) and `detect_metal` (the donor), and Tasks 9–12 use it for theirs.

Correction (2026-12-16), decision 8 (The classifier needs polar hydrogens), superseded by decision 14 (Hydrogen handling); decision 9 (The script reads each selection extended by one bond) keeps its side assignment but the read widens to whole residues. Both are recorded in the spec.

**Mirror:** `parse_flag` for `parse_hydrogens`; the existing perception tests in `tests/unit/test_interactions_perception.py` for test shape.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_interactions_hydrogens.py`, building molecules with `atom` and `bond` from `tests/support/interactions.py`. Each implicit-count case builds the residue with no hydrogens:
  - `test_implicit_counts`, parametrized: Lys NZ with charge +1 and one C neighbour → 3; a backbone N (bonded to CA and to C, where C=O has order 2) → 1; a Pro-like N with three heavy neighbours → 0; carboxylate O with charge −1 → 0; carbonyl O (order 2) → 0; hydroxyl O (order 1) → 1; pyridine N with Kekulé orders → 0 and with two order-4 bonds → 0; a Cys-like SG with one C neighbour → 1.
  - `test_arg_counts_both_kekule`, parametrized over the two assignments (order-2 bond and +1 charge on NH1, or on NH2): NH1 and NH2 each count 2 in both, and NE counts 1.
  - `test_trp_ne1_counts_one`: an indole built with Kekulé orders, and again with order-4 ring bonds; NE1 → 1 both times.
  - `test_neutral_his_tautomer_unknown`: an imidazole ring (Kekulé orders, no charges): `is_tautomer_unknown` is true for both ring N, each `is_donor` and `is_acceptor`, and `hydrogen_count` is 1.
  - `test_charged_his_both_donors`: the same ring with +1 on one N: both N count 1, neither is tautomer unknown, and neither is an acceptor.
  - `test_oxazole_n_counts_zero`.
  - `test_pyridine_without_orders_counts_zero`: a pyridine with all ring bonds order 1 → the N counts 0 and is an acceptor; with charge +1 → 1. A 2-pyridone with bond orders → its N counts 1.
  - `test_placed_counts_win_in_protonated_residue`: a Ser-like residue with one placed H on OG: OG counts 1 under `auto` and `explicit`; a carbonyl O in the same residue counts 0; a bare CB in it gets its implicit count (2 for a CH2 with two heavy neighbours).
  - `test_heavy_mode_ignores_placed_h`: the same residue in `Structure(atoms, "heavy")` with the H removed by the test (as `read_structure` would) gives the implicit counts.
  - `test_lacks_bond_orders`: a ligand with only order-1 bonds → true; one with a C=O of order 2 → false; a water → false.
  - `test_perception_context_amide_n`: a backbone N on side 1 whose carbonyl O is on side 0 is planar input for later tasks: its residue's N counts 1, and `perception_rings` finds a ring whose atoms are split across sides 1 and 0.
  - `test_compose_note_order`: `compose_note(["charge-assisted", "bond orders missing", "graded from heavy atoms", "either may donate", ""])` → `"graded from heavy atoms; either may donate; bond orders missing; charge-assisted"`.
  - `test_perception_notes`: a neutral imidazole N → `["tautomer unknown"]`; a carbonyl O in a ligand with no bond orders → `["bond orders missing"]`; a protein backbone O → `[]`.
  - `test_halogen_row_bond_orders_missing` (in `tests/unit/test_interactions_aromatic.py`): a Good C–Cl···O halogen bond whose acceptor O is in a ligand residue with no bond above order 1 → the row's note contains `bond orders missing`.
  - `test_metal_row_tautomer_unknown` (in `tests/unit/test_interactions_metal.py`): a Zn at 2.03 Å from a neutral imidazole N with no H → the metal row's note contains `tautomer unknown`.
  - `test_hydroxyl_sp2_by_bond_order`: under an all-implicit residue that has bond orders, an O with an order-1 bond to a carbon with three heavy neighbours is not sp2; a C=O oxygen is.
  - In `tests/unit/test_interactions_adapter.py`: `test_parse_hydrogens` ("auto", " Heavy ", "explicit" accepted and normalised; "none" and 1 raise the message above); replace the polar-hydrogen error case with `test_no_hydrogens_is_not_an_error` (the stub reports zero polar H and `validate` returns); `test_read_structure_selection_text` asserts the `get_model` selection string starts with `byres ((` and keeps both user selections parenthesised; `test_heavy_mode_drops_hydrogens` (a stub model with H returns a structure with none and `hydrogen_mode == "heavy"`).

- [ ] **Step 2: Run `uv run pytest tests/unit/test_interactions_hydrogens.py tests/unit/test_interactions_adapter.py -v`.** Expected: FAIL (names not defined; the old error still raised).

- [ ] **Step 3: Implement.** The approach is not fixed by the tests in one place: the five-membered-ring override is applied inside `hydrogen_count` after the bond-order count, using `perception_rings`, so a ring found without bond orders still gets the override.

- [ ] **Step 4: Run all unit tests**, `uv run pytest tests/unit -q`. Expected: PASS. Existing detector tests must still pass unchanged: their structures carry placed hydrogens, so the counts match the old behaviour. A test that fails only because it relied on the removed error or on `ensure_ch_hydrogens` is updated in this task; any other failure is a bug here.

- [ ] **Step 5: Run the live file**, `uv run pytest -m live tests/live/test_live_interactions.py -q`. Expected: PASS (behaviour with placed hydrogens is unchanged except for the wider read).

- [ ] **Step 6: Run the checks and commit.** Message: `Count hydrogens from bond orders and add the hydrogens parameter`.

### Task 9: Virtual-H and heavy-atom H-bond grading, with live tests

**Risk tier:** standard — the default class's grading changes for rotatable donors.

**Depends on:** Task 8

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py`
- Modify: `tests/live/test_live_interactions.py`
- Test: `tests/unit/test_interactions_hydrogens.py`, `tests/unit/test_interactions_polar.py`, `tests/unit/test_interactions_adapter.py`

**Interfaces:**
- Consumes: `hydrogen_count`, `is_tautomer_unknown`, `lacks_bond_orders`, `perception_rings`, `compose_note`, `perception_notes`, `Structure.hydrogen_mode` and `parse_hydrogens` (Task 8); `grade_hbond`, `detect_hbond` and `format_table` (Tasks 3 and 6).
- Produces:
  - `is_planar_n(s: Structure, a: Atom) -> bool`, per the spec.
  - `virtual_hydrogens(s: Structure, a: Atom) -> list[Vec]`: the virtual H positions for a planar N with a fixed pattern (N–H 1.01 Å) and for a carbon whose H positions are fixed (C–H 1.08 Å: sp2 with one or two heavy neighbours, sp3 with two or three), in the spec's constructions; `[]` for anything else, including a methyl carbon and every O and S. The count returned equals `hydrogen_count` for the patterns it covers.
  - `donor_kind(s: Structure, a: Atom) -> str`: `"placed"`, `"virtual"` or `"rotatable"`, per the spec's "How a donor is graded".
  - `trusted_hydrogens(s: Structure, a: Atom) -> list[Atom]`: the placed H of `a` that the mode trusts (empty under `heavy`, and under `auto` for anything but a planar N or a non-methyl carbon). Tasks 10 and 12 use it.
  - `CRITERIA["hbond_heavy"]` with the keys `"d_a"`, `"xda"`, `"dax"` and `"oop"`, transcribed from the spec's heavy-atom table.
  - `grade_hbond_heavy(d_a: float, xda: Sequence[float], dax: Sequence[float], *, oop: float | None, charge_assisted: bool = False) -> str | None`.
  - `detect_hbond(s, grid, heavy=False)`: placed rows as before (from trusted H only); virtual rows from each virtual H (donor labels `(donor label,)`, drawn from the donor heavy atom, note `virtual H`); rotatable rows graded by `grade_hbond_heavy`, one per donor–acceptor pair, with the both-directions rule; `tautomer unknown` and `bond orders missing` from `perception_notes`; every note through `compose_note`. Under `heavy` mode, `heavy` is treated as true.
  - `format_table` adds one footer line: `hydrogens: <mode>; <n> rows graded from heavy atoms; <m> rows with a virtual H`. `interactions` passes the mode.

- [ ] **Step 1: Write the failing unit tests.**
  - `test_hbond_heavy_criteria_table`: `CRITERIA["hbond_heavy"]` equals the literal from the spec's heavy-atom table.
  - `test_hbond_heavy_band_edges`, parametrized over every band's low end of `xda` (68.5, 75.5, 89.5, 129.5, 143.5) and `d_a`, plus 150.5 (no row) and 68.4 (no row), with the other criteria at Good, on a hydroxyl donor with no H.
  - `test_water_donor_has_no_xda`: a water O donor (no heavy neighbour) to a carbonyl O at D···A 2.8 → `good`, and the measures have no `"xda"`.
  - `test_heavy_charge_assisted_short`: a Lys NZ (+1, no H) to a carboxylate O (−1) at 2.4 → `medium`, with `short charge-assisted (Steiner strong)` in the note.
  - `test_two_hydroxyls_one_row`: two hydroxyl O, no H, 2.8 apart with both X–D···A near 109.5 → exactly one row, whose donor is the side-1 O, with `either may donate`.
  - `test_auto_finds_misplaced_hydroxyl`: the 1HSG MK1 case: a hydroxyl with a placed H at H···A 1.98 Å and H···A–X 89° to a carboxylate O. Under `auto` → one row with `graded from heavy atoms`; under `explicit` → no row.
  - `test_virtual_backbone_nh`: a backbone N with no H, acceptor on the external bisector at N···O 2.9 → `good`, note `virtual H`, `end1` is the N's key; the virtual H is 1.01 Å from N and in the C–N–CA plane.
  - `test_virtual_arg_nh2_pair`: `virtual_hydrogens` of an Arg NH2 returns two positions, each 1.01 Å from N, at 120° to N→CZ, coplanar with the guanidinium.
  - `test_virtual_aromatic_ch` and `test_virtual_sp3_ch2`: positions at 1.08 Å; the CH2 pair makes H–C–H ≈ 109.5° (±1).
  - `test_methyl_has_no_virtual_h`: `virtual_hydrogens` of a methyl C → `[]`.
  - `test_placed_nh_used_under_auto`: a backbone N–H with a placed H → a placed row (donor labels include the H; `end1` is the H).
  - `test_tautomer_unknown_note`: a neutral imidazole N to a carbonyl O at Good geometry along the bisector → a row whose note contains `tautomer unknown`.
  - `test_footer_counts`: `format_table` on one virtual row and two heavy rows prints `hydrogens: auto; 2 rows graded from heavy atoms; 1 rows with a virtual H`.

- [ ] **Step 2: Run them.** Expected: FAIL.

- [ ] **Step 3: Implement.** Existing H-bond unit tests carry placed H on their donors; those whose donor is an O (water dimer, hydroxyl) are now rotatable under the default `auto`, so give those tests `Structure(atoms, "explicit")` to keep testing the placed-H table. Record each such change in the report.

- [ ] **Step 4: Run all unit tests.** Expected: PASS.

- [ ] **Step 5: Write the live tests** in `tests/live/test_live_interactions.py` (spec, Testing, Hydrogen handling 1HSG checks and adapter contract):
  - `test_1hsg_auto_finds_asp25_from_heavy_atoms`: prepared as before; an `hbond` row between an MK1 hydroxyl O and an Asp25 carboxylate O (chain A or B), grade `good` or `medium`, note containing `graded from heavy atoms`.
  - `test_1hsg_without_hydrogens`: 1HSG loaded with charges set and no `h_add`; `interactions` raises nothing, and the B/ASP 29 N to MK1 O4 row exists with `virtual H` in its note.
  - `test_1hsg_heavy_mode_draws_no_hydrogen`: on the protonated model, `hydrogens=heavy` gives no distance endpoint with `elem H` in any `interactions_*` object. Find endpoints with the same method as `test_heavy_flag_typed`.
  - `test_hydrogens_typed_and_error`: on `hbond_pair.pdb`, `cmd.do("interactions lig, site, hydrogens=explicit")` and `hydrogens=heavy` succeed; `hydrogens=none` prints the error naming the three modes and creates no group.
  - `test_atom_limited_selection_same_row`: on `hbond_pair.pdb`, selecting only the GLY N and its H as `sel2` gives the same `hbond` grade and note as selecting the whole residue, under `auto` and under `hydrogens=heavy`.

  Assumption from the spec: the three 1HSG rows appear as stated. If one does not, report it to the human partner with the observed rows rather than loosening the test.

- [ ] **Step 6: Run `uv run pytest -m live tests/live/test_live_interactions.py -v`.** Expected: PASS. Update earlier 1HSG expectations only where a row's note or grade changed because its donor is now rotatable, and list each change in the report.

- [ ] **Step 7: Run the checks and commit.** Message: `Grade rotatable donors from heavy atoms and planar NH from virtual hydrogens`.

## Stage 2: Opt-in classes

### Task 10: C–H and carbonyl classes (aromatic C–H···O/N, CH–π, C–F···C=O, n→π*)

**Risk tier:** standard — four detectors, and the virtual-H and methyl paths.

**Depends on:** Task 9

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py`
- Test: `tests/unit/test_interactions_weak.py`

**Interfaces:**
- Consumes: `aromatic_rings`, `is_acceptor`, `Interaction`, `CRITERIA`, `DETECTORS`, `CH_CLASSES`, from Task 9 `trusted_hydrogens` and `virtual_hydrogens`, and from Task 8 `compose_note` and `perception_notes`, through which every row's acceptor (`aromatic_hbond`) passes.
- Correction (2026-12-16), decision 10 (Classes that need C–H hydrogens add them when they are missing), superseded by decision 15 (C–H without `h_add`): these detectors take each C–H from `trusted_hydrogens` or, failing that, `virtual_hydrogens`; a methyl carbon without a trusted H is graded by the heavy-atom CH–π rule. Nothing is added to the model. Rows from a virtual H or a methyl are drawn from the C.
- Produces `DETECTORS` entries with these measures:

  | Detector | Measures | Ends |
  |---|---|---|
  | `detect_aromatic_hbond` | `"h_a"`, `"cha"`, `"c_a"` | H and acceptor |
  | `detect_ch_pi` | `"c_cen"`, `"ch_cen"`, `"proj"`; for a methyl graded from heavy atoms `"c_cen"` and `"c_proj"` | H (or the C) and ring centroid |
  | `detect_cf_carbonyl` | `"f_c"`, `"f_c_o"` | F and carbonyl C |
  | `detect_n_pi_star` | `"o_c"`, `"o_c_o"` | O and carbonyl C |

- [ ] **Step 1: Write the failing tests.** Each class gets a Good, a Medium, a Poor and a miss case, using the spec's values:
  - `test_aromatic_hbond_grades`: H···A 2.4 and C–H···A 150 → good; 2.6 → medium; 2.75 → poor; C···A 3.8 → no row. A non-aromatic C–H at Good geometry → no row.
  - `test_ch_pi_grades`: C···centroid 3.8, angle 160, projection 0.5 → good; 4.1 → medium; 4.4 → poor; projection 1.5 → no row.
  - `test_aromatic_hbond_bond_orders_missing`: the Good geometry with the acceptor O in a ligand with no bond above order 1 → the note contains `bond orders missing`.
  - `test_aromatic_hbond_virtual_h`: the Good geometry with the ring's H removed → `good`, note `virtual H`, `end1` is the C's key.
  - `test_ch_pi_methyl_heavy`: a methyl with no H over a benzene, C···centroid 3.8 and C projection 1.0 → `good` with `graded from heavy atoms`; C projection exactly 2.1 → no row; C···centroid 4.4 → `poor`. `CRITERIA["ch_pi_heavy"]` equals the literal from the spec's methyl table.
  - `test_ch_pi_methyl_placed_h_ignored_under_auto`: the same methyl with placed H pointing away from the ring → still the heavy-atom row under `auto`; under `explicit` the placed H decide (no row).
  - `test_cf_carbonyl_grades`: F···C 3.0 and F···C=O 90 → good; 3.3 → medium; 3.6 → poor; 2.6 → no row; angle 65 → poor.
  - `test_n_pi_star_grades`: O···C 3.0 and angle 109 → good; 3.3 → medium; 3.45 → poor; angle 95 → medium; O···C 2.5 → good, with the note containing `"short (Bartlett outlier range)"`.

- [ ] **Step 2: Run the tests.** Expected: FAIL.

- [ ] **Step 3: Implement.** No adapter change: the hydrogen-adding step was removed in Task 8.

- [ ] **Step 4: Run the tests and the checks. Commit** with the message `Add C-H, C-F and n-to-pi-star detectors`.

### Task 11: Chalcogen, amide–π, sulfur–π and anion–π

**Risk tier:** standard — four detectors with their own perception rules (electron-poor rings, amide planes, σ-hole S).

**Depends on:** Task 8

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py`
- Test: `tests/unit/test_interactions_sigma_pi.py`

**Interfaces:**
- Consumes: `aromatic_rings`, `charged_groups`, `is_acceptor`, `Interaction`, `CRITERIA` and `DETECTORS`, and from Task 8 `compose_note` and `perception_notes`. `detect_chalcogen` passes its acceptor through `perception_notes`.
- Produces:
  - `is_electron_poor(s: Structure, ring: Ring) -> bool`: the spec's rule is a pyridine-type N in the ring, or at least two F substituents.
  - `DETECTORS` entries with these measures:

    | Detector | Measures |
    |---|---|
    | `detect_chalcogen` | `"s_a"`, `"csa"` |
    | `detect_amide_pi` | `"perp"`, `"plane_angle"`, `"offset"` |
    | `detect_sulfur_pi` | `"s_cen"`, `"angle"` |
    | `detect_anion_pi` | `"d"`, `"angle"` |

- [ ] **Step 1: Write the failing tests.**
  - `test_chalcogen_bond_orders_missing`: a Good S···O contact whose acceptor O is in a ligand with no bond above order 1 → the note contains `bond orders missing`.
  - `test_chalcogen_grades`: S in a thiazole. S···O 3.1 with C–S···O 160 → good; 3.25 → medium; 3.4 → poor; C–S···O 115 → no row. A thiophene S (no ring N) → no row.
  - `test_amide_pi_grades`: perpendicular 3.5, plane angle 10, offset 1.0 → good; perpendicular 3.8 → medium; offset 2.5 → poor; plane angle 35 → no row.
  - `test_sulfur_pi_grades`: a Cys S. 3.8 at 10° → good; 4.5 at 30° → medium; 5.2 at 85° → poor; 6.2 → no row. A Met-like thioether S → no row.
  - `test_anion_pi_grades`: a carboxylate over a pyridine. 3.8 at 20° → good; 4.2 → medium; 4.7 → poor; angle 35 → no row. The same carboxylate over benzene → no row.

- [ ] **Step 2: Run the tests.** Expected: FAIL.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run the tests and the checks. Commit** with the message `Add chalcogen, amide-pi, sulfur-pi and anion-pi detectors`.

### Task 12: Water bridges and clashes

**Risk tier:** standard — external waters, and clash exclusions that depend on the other detectors' results.

**Depends on:** Task 9

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py`
- Test: `tests/unit/test_interactions_water_clash.py`

**Interfaces:**
- Consumes: `is_donor`, `is_acceptor`, `Structure.bonded`, `detect_hbond`, `detect_salt_bridge`, `Interaction` and `DETECTORS`, from Task 9 `donor_kind`, `trusted_hydrogens` and `virtual_hydrogens`, and from Task 8 `compose_note` and `perception_notes`, through which each leg's atom passes.
- Hydrogen handling (spec, amended 2026-12-16): the θ check and the H drawn end use the donor's trusted H, or its virtual H when it has none. A rotatable donor, and every donor under `hydrogens=heavy`, has no H to check: its leg is graded by distance alone and drawn from the donor heavy atom. A bridge with a leg that used a virtual H carries `virtual H` once. `detect_clash` leaves out placed hydrogens that `trusted_hydrogens` does not return under `auto` (those on rotatable donors).
- Produces:
  - `detect_water_bridge(s, grid, heavy: bool = False) -> list[Interaction]`: one row per (side-1 atom, water, side-2 atom). The measures are `"leg1"` and `"leg2"`, plus `"theta1"` and `"theta2"` when the leg's atom is a donor with H. For such a donor the leg uses the bonded hydrogen with the largest D–H···Ow angle, both for θ and as the drawn end. `end1` and `end2` are the two leg ends on sides 1 and 2. The water's key goes in `side3`, and the adapter draws two dashes, each from the leg end to the water O.
  - `detect_clash(s, grid) -> list[Interaction]`: grades `ugly` (ratio < 0.75) and `bad` (ratio < 0.89) under the boundary rule. The measures are `"d"` and `"ratio"`. Pairs within three bonds are excluded, and so are pairs that appear in `detect_hbond` or `detect_salt_bridge` results.

- [ ] **Step 1: Write the failing tests.**
  - `test_water_bridge_grades`: legs 2.8 and 2.9 → good; 2.8 and 3.1 → medium; 2.8 and 3.6 → poor; one leg at 4.2 → no row; a donor leg with D–H···Ow 95 → no row.
  - `test_water_bridge_picks_best_hydrogen`, on `Structure(atoms, "explicit")` (under `auto` an NZ is rotatable): a Lys-like NZ with three H, one of which points at the water (D–H···Ow 170) while the other two are at 60–70° → one row with `theta` ≈ 170, and its drawn end is that hydrogen's key.
  - `test_water_bridge_needs_side3_water`: the same geometry with the water on side 1 → no water-bridge row.
  - `test_water_bridge_virtual_and_rotatable_legs`: a backbone N with no H whose virtual H points at the water → a row with `virtual H` and `theta` from the virtual H, drawn from the N; a hydroxyl O whose placed H points away (D–H···Ow 60) → under `auto` the leg is graded by distance alone and a row is reported; under `explicit` → no row.
  - `test_water_bridge_tautomer_unknown`: a neutral imidazole N leg at 2.8 Å from the water → the bridge's note contains `tautomer unknown`.
  - `test_clash_rotatable_h_mode`: a placed hydroxyl H at ratio 0.80 to a side-2 carbon → no clash row under `auto`, a `bad` row under `explicit`; under `heavy` (structure without H) → no row.
  - `test_clash_grades`: ratio 0.70 → `ugly`; 0.80 → `bad`; 0.95 → no row.
  - `test_clash_excludes_hbond_and_bonded`: an H-bonded pair at a ratio of 0.8 → no clash row. A covalently bonded cross-side pair (a covalent ligand) and its 1-3 and 1-4 partners → no clash rows.

- [ ] **Step 2: Run the tests.** Expected: FAIL.

- [ ] **Step 3: Implement.** In `draw`, the `water_bridge` rows use two `cmd.distance` calls each. The clash rows go to `<name>_clash_bad` and `<name>_clash_ugly`.

- [ ] **Step 4: Run the tests and the checks. Commit** with the message `Add water-bridge and clash detectors`.

### Task 13: Live tests for Stage 2

**Risk tier:** low — test-only and test data.

**Depends on:** Task 9, Task 10, Task 11, Task 12

**Files:**
- Create: `tests/data/interactions/water_bridge.pdb`, `tests/data/interactions/clash.pdb`, `tests/data/interactions/ch_pi.pdb`, `tests/data/interactions/n_pi_star.pdb`
- Modify: `tests/live/test_live_interactions.py`

**Interfaces:**
- Consumes: `run_pymol` and `result_json` (Task 7), and `interactions(...)`.

- [ ] **Step 1: Build the four structures.** They are hand-built and exact, as in Task 7 Step 3:
  - `water_bridge.pdb`: a ligand O and a protein N–H, both 2.8 Å from a water (resn HOH, chain W). The water is outside both selections.
  - `clash.pdb`: one ugly pair (ratio 0.70) and one bad pair (ratio 0.80) between ligand and protein carbons.
  - `ch_pi.pdb`: a ligand methyl over a Phe-like ring at Good CH–π geometry, with no C–H hydrogens in the file.
  - `n_pi_star.pdb`: a ligand carbonyl O at 3.0 Å and 109° to a backbone carbonyl C of a protein residue.

- [ ] **Step 2: Write the failing live tests.**
  - `test_water_bridge_class_and_object`: `interactions lig, site, classes=default+water_bridge` → one `water_bridge` row with the water label in `via`, and the object `interactions_water_bridge` exists. Without `water_bridge` in `classes`, that object is absent.
  - `test_clash_objects_and_colors`: `classes=clash` → `interactions_clash_bad` and `interactions_clash_ugly` both exist and are enabled. Their `dash_color` settings are `hp_clash_bad` and `hp_clash_ugly`, whose colours read with `cmd.get_color_tuple` (0.0–1.0 scale) equal approx `(1.0, 136 / 255, 0.0)` and `(1.0, 0.0, 0.0)`.
  - `test_ch_pi_without_hydrogens`: `classes=ch_pi` → one `ch_pi` row whose note contains `graded from heavy atoms`, and `cmd.count_atoms("all")` is the same before and after the call (spec amendment 2026-12-16: nothing is added). Correction (2026-12-16, Task 13): the drawn ring centroid is a pseudoatom in `interactions_centroids`, so the test counts the atoms of the loaded object, before and after, and asserts it has no hydrogens.
  - `test_all_classes_registered`: inside PyMOL, `parse_classes("all")` returns all 16 names in `CLASS_ORDER`, and `interactions lig, site, classes=all` on `hbond_pair.pdb` completes without error.
  - `test_n_pi_star_backbone_c_override`: `classes=n_pi_star` → `cartoon_side_chain_helper` is 0 on the backbone C and its CA, and 1 on that residue's N.

- [ ] **Step 3: Run `uv run pytest -m live tests/live/test_live_interactions.py -v`.** Expected: PASS. A script bug goes back to its owning task.

- [ ] **Step 4: Stage 2 verification.** Run the four checks and `uv run pytest -m live`. Expected: all pass.

- [ ] **Step 5: Commit.** Message: `Add live tests for the opt-in interaction classes`.

## Stage 3: Skill and repository

### Task 14: Skill baseline (RED)

**Risk tier:** low — no repository change. It records how agents behave without the skill.

**Depends on:** Task 13

**Files:** none in the repository. Evidence goes to the SDD workspace.

**Executor:** the controller, because the scenarios dispatch subagents with the Agent tool. Each scenario runs against a headless PyMOL started by the controller, or the user's GUI session if one is open, and each subagent gets the pymol MCP tools.

- [ ] **Step 1: Run three scenarios without the new skill** (with `using-pymol` available, as a user would have it):
  - "Highlight and assess the interactions between the ligand and the protein in 1HSG."
  - "Show me the halogen bonds and stacking in `<second entry>`, and tell me which are good."
  - "What does the ligand interact with in `<second entry>`? Make it look like Maestro."
- [ ] **Step 2: Record what each agent did, verbatim, in the evidence file:**
  - which classes it found;
  - which colours it used;
  - whether it graded;
  - whether its dashes start at hydrogens;
  - whether it set charges;
  - any rationalisation it gave.

### Task 15: SKILL.md and criteria.md (GREEN, REFACTOR)

**Risk tier:** standard — skill text that sets behaviour rules.

**Depends on:** Task 14

**Files:**
- Create: `skills/highlighting-interactions/SKILL.md`
- Create: `skills/highlighting-interactions/criteria.md`

**Executor:** an implementer writes both files; the controller runs the GREEN and REFACTOR scenarios.

- [ ] **Step 1: Resolve the DOIs.**
  - Resolve every DOI in the spec's Citations list through `https://doi.org/<doi>`.
  - Record the result for each (resolves, or fails) in the evidence file.
  - Drop any DOI that fails; keep the author, year and journal.
  - Assumption from the spec: the DOIs are correct. This step validates it.
- [ ] **Step 2: Write `criteria.md`.** It contains the spec's class table, each class's band table with its "follows" note and sources, the tool-differences table, and the citations with the DOIs that resolved. It is reference text for an agent and has no workflow.
- [ ] **Step 3: Write `SKILL.md`** as the spec's SKILL.md section describes it:
  - the frontmatter description, which states triggers only;
  - the prerequisite on `using-pymol`, saying that charges matter here, including the ligand's: a salt bridge to a ligand needs the ligand's formal charges, which the `using-pymol` preparation does not set (found in Task 7: 3TCT and 2ROX gave no salt bridge until the ligand's carboxylate and amine were charged); hydrogens are optional, and mmCIF is preferred because PDB-format ligands lack bond orders;
  - the three `hydrogens` modes and when to choose each, and that rows noted `tautomer unknown` or `bond orders missing` are reported with that caveat;
  - load, call, read the table, Poor only when asked, check;
  - the colour legend and the class names;
  - `delete interactions*`;
  - the Common mistakes table;
  - when to read `criteria.md`.

  The script path is given relative to the skill directory. Address each failure recorded in Task 14.
- [ ] **Step 4: GREEN.** The controller reruns the three Task 14 scenarios with the skill. Pass means that in each one, the agent:
  - loads the script;
  - calls `interactions`;
  - reports grades from the table;
  - leaves the Poor objects disabled;
  - draws H-bond dashes that start at hydrogens, except on rows noted as graded from heavy atoms or a virtual H.
- [ ] **Step 5: REFACTOR.** The controller runs one pressure scenario: the user wants it quick and the structure has no charges set. Pass: the agent sets charges before calling. Close any gap found, and rerun only the failing scenario.
- [ ] **Step 6: Run the checks and the leak scan. Commit.** Message: `Add the highlighting-interactions skill`.

### Task 16: using-pymol pointer, README and plugin manifest

**Risk tier:** low — documentation, plus a one-line skill pointer with its own RED and GREEN runs.

**Depends on:** Task 15

**Files:**
- Modify: `skills/using-pymol/SKILL.md:24` (step 7)
- Modify: `README.md:48-57` (the skill section) and `README.md:124` (the ruff command)
- Modify: `.claude-plugin/plugin.json` (`description`)

- [ ] **Step 1: RED.** The controller asks one agent, with only `using-pymol` loaded, to "grade the interactions between the ligand and the protein" on 1HSG. Record whether it finds and uses the new skill.
- [ ] **Step 2: Add the pointer.** Append one sentence to `using-pymol` step 7: to classify, grade or colour interactions beyond polar contacts, use the `highlighting-interactions` skill.
- [ ] **Step 3: GREEN.** Rerun the Step 1 scenario. Pass: the agent loads `highlighting-interactions` and calls `interactions`.
- [ ] **Step 4: Update the README.**
  - Add a short paragraph, "The highlighting-interactions skill", after the using-pymol paragraph. It says what the skill does (finds, grades and draws interactions in Maestro's colours, Poor ones hidden) and gives `ln -s /path/to/pymol-hyperpowers/skills/highlighting-interactions ~/.agents/skills/highlighting-interactions`.
  - Change the Development lint line to `uv run ruff format src tests skills && uv run ruff check src tests skills && uv run mypy`.
- [ ] **Step 5: Update the plugin manifest.** Add interaction grading to the description, for example: "... and interactions drawn from hydrogens, plus a classifier that finds, grades and draws interactions in Maestro's colours."
- [ ] **Step 6: Run the checks and the leak scan. Commit.** Message: `Point to the interactions skill from using-pymol and the README`.

### Task 17: Stage 3 verification

**Risk tier:** low — verification only.

**Depends on:** Task 16

- [ ] **Step 1: Run the full suite.** Run `uv run ruff format --check src tests skills`, `uv run ruff check src tests skills`, `uv run mypy`, `uv run pytest` and `uv run pytest -m live`. Expected: all pass, and the live run reports more than 0 passed.
- [ ] **Step 2: Confirm that `uv build` leaves the skill out of the wheel.** Run `uv build --wheel --out-dir "$TMPDIR/wheel"` and list the wheel with `python3 -m zipfile -l "$TMPDIR"/wheel/*.whl`. Expected: no path containing `skills/`.
- [ ] **Step 3: Confirm the Out of scope items are untouched.** `git diff <the branch's base commit, recorded by SDD at the start> --stat -- src/` is empty, since the plugin, protocol and package are unchanged.
