# Sibling Test-Module Imports Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use hyperpowers:subagent-driven-development (recommended) or hyperpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. A correction added during execution that alters one of the spec's decisions names it: `Correction (<date>), decision <N> (<title>):`.

**Spec:** none. The requirement is the single `BACKLOG.md` entry "2026-12-20: Other sibling test-module imports" at commit `0db10db`.

**Goal:** No test module imports from another test module; the shared helpers live in `tests/support/`, and a guard test keeps it that way.

**Architecture:** Each helper moves verbatim, with the private helpers it calls, into a support module. Names that were private become public (the convention from the last cleanup, where `_cs` became `exact_cos_sin` and `_ring` became `planar_ring`). The home module and the consumers import the support names. A new unit test parses every `test_*.py` under `tests/` and compares the sibling imports it finds with a pending set that each task shrinks, so every task has a red and a green step. The set is empty after Task 4.

**Tech Stack:** Python 3.12 tests, pytest (`pythonpath = ["tests"]`, so `support.*` is importable), `ast`, ruff.

## Global Constraints

- Test-only change: nothing under `src/` or `skills/` changes, and the version stays 0.6.1.
- Helper bodies move verbatim. The only edits allowed are renamed calls, the dropped unused `a` parameter of `polar_offset`, and `_cs` replaced by `exact_cos_sin`, which has the same body. Module-level names keep their names unless Interfaces gives a new one.
- Every task ends with the same collected-test count for the modules it touched as before it, plus any tests it adds. No test is renamed or deleted.
- Support-module signatures carry type annotations, as the existing ones in `tests/support/interactions.py` do (`Any` for the script module, structure and grid). Do not annotate nested functions.
- Commit messages are one plain imperative sentence, as in `git log` (e.g. "Move amide_contact and its ring helpers into test support"). No prefix, trailer, or attribution line.
- Before each commit: `git diff --cached | python3 ~/.claude/scripts/realval-scan.py` prints `hits: 0`.
- **Merge-expected files:** `tests/unit/test_test_layout.py`, `tests/support/interactions.py`, `tests/unit/test_interactions_water_clash.py`

## Review Focus

1. A helper that moves with a changed default, atom order, element or side would turn consumer tests silently weaker or red. Each task compares the collected and passing counts before and after for the modules it touches.
2. The guard's detector could miss an import form (`import test_x`, `from unit.test_x import y`, `from unit import test_x`, `from . import test_x`). `test_sibling_imports_finds_every_import_form` (Task 1) pins each form.
3. A support module that computes the repository root from its own depth: `tests/support/live_interactions.py` is as deep as `tests/live/`, so `parents[2]` must still be the root. Task 4's live run proves it.
4. Shared module state: `sid` keeps one ID table per test run. Both selection test modules must reach the same table through `support.selection`, as they did when the claims module imported `test_selection`. Task 1 runs both modules in one process.
5. Imports left unused in home modules after a move (`uuid`, `SessionAddress`, `RESULT_MARK`, `math`). Each task's ruff step flags them.

## Grounding

- Public names for moved helpers: `tests/support/interactions.py:77-84` (`exact_cos_sin`, formerly `_cs`), `tests/support/interactions.py:130-167` (`amide_contact`, moved by `5570f5a`).
- Support module shape (docstring first, then `from __future__ import annotations` where used): `tests/support/live.py:1-12`.
- Consumer import shape (parenthesised, sorted names from one support module): `tests/unit/test_interactions_sigma_pi.py:3-12`.
- ast scan of source files in a unit test: `tests/unit/test_styling_ts.py:91-100` (`top_level_names`).
- `tmp_path` in a unit test: `tests/unit/test_interactions_adapter.py:2841-2850`.
- Live probe plumbing: `tests/support/pymol_script.py:54` (`probe_script`), used by `tests/live/test_live_interactions.py:79-81`.
- Error handling: none needed; these are test builders with no error paths beyond the existing `raise ValueError(kind)` in `_donor` (`tests/unit/test_interactions_metal.py:133`).

---

### Task 1: Guard test and the selection helpers

**Risk tier:** low — test-only: a new test file and a verbatim move of test helpers.

**Depends on:** none

**Files:**
- Create: `tests/unit/test_test_layout.py`
- Create: `tests/support/selection.py`
- Modify: `tests/unit/test_selection.py:1-60` (remove the helper definitions, import them)
- Modify: `tests/unit/test_selection_claims.py:8`

**Interfaces:**
- Produces, in `tests/unit/test_test_layout.py`: `sibling_imports(root: Path) -> set[tuple[str, str]]` and the module constant `PENDING_SIBLING_IMPORTS: set[tuple[str, str]]`. Tasks 2 to 4 remove entries from that constant.
- Produces, in `tests/support/selection.py`: `REASON: str`; `sid(name: str) -> str`; `live(name: str, session_id: str | None = None, *, compatible: bool = True, objects: Sequence[str] | None = ("1ubq",), busy: bool = False, unreachable_reason: str | None = None, started_at: str = "2026-11-20T10:42:07.512Z", version_note: str | None = None) -> LiveSession`; `class Lister` with `__init__(self, *sessions: LiveSession) -> None` and `__call__(self) -> list[LiveSession]` (returns a copy of `.sessions`); and the ID table `SESSION_IDS: dict[str, str]`, under its current name.

**Mirror:** `tests/unit/test_styling_ts.py:91-100` for the ast walk.

- [ ] **Step 1: Record the baseline**

Run: `uv run --locked pytest tests/unit/test_selection.py tests/unit/test_selection_claims.py -q | tail -1`
Note the passed count as N1.

- [ ] **Step 2: Write `tests/unit/test_test_layout.py`**

`sibling_imports(root)` walks `root.rglob("test_*.py")` in sorted order, parses each file with `ast`, and records `(path.relative_to(root).as_posix(), name)` for every imported name whose last dotted component starts with `test_`:
- `ast.Import`: each alias's `name`.
- `ast.ImportFrom`: with `prefix = "." * node.level + (node.module or "")`, the `prefix` itself when `node.module` ends in such a component; otherwise each alias whose `name` starts with `test_`, recorded as `prefix + "." + alias.name` when `node.module` is set and `prefix + alias.name` when it is not.

Module docstring: why test modules must not import each other (a test module is not a library: importing one couples two modules' fixtures and collection, and the helpers belong in `tests/support/`).

```python
def test_sibling_imports_finds_every_import_form(tmp_path):
    (tmp_path / "unit").mkdir()
    (tmp_path / "unit" / "test_fake.py").write_text(
        "import pytest\n"
        "import test_b\n"
        "from test_a import x\n"
        "from unit.test_c import y\n"
        "from unit import test_e\n"
        "from . import test_f\n"
        "from support.interactions import atom\n",
        encoding="utf-8",
    )
    (tmp_path / "unit" / "helper.py").write_text("from test_d import z\n", encoding="utf-8")
    assert sibling_imports(tmp_path) == {
        ("unit/test_fake.py", "test_a"),
        ("unit/test_fake.py", "test_b"),
        ("unit/test_fake.py", "unit.test_c"),
        ("unit/test_fake.py", "unit.test_e"),
        ("unit/test_fake.py", ".test_f"),
    }


def test_no_test_module_imports_a_sibling_test_module():
    assert sibling_imports(Path(__file__).resolve().parents[1]) == PENDING_SIBLING_IMPORTS
```

`PENDING_SIBLING_IMPORTS`, with a comment saying the set only shrinks and is empty once every helper lives in `tests/support/`:

```python
{
    ("unit/test_interactions_core.py", "test_interactions_polar"),
    ("unit/test_interactions_water_clash.py", "test_interactions_aromatic"),
    ("unit/test_interactions_water_clash.py", "test_interactions_hydrogens"),
    ("unit/test_interactions_water_clash.py", "test_interactions_metal"),
    ("unit/test_interactions_water_clash.py", "test_interactions_polar"),
    ("unit/test_interactions_water_clash.py", "test_interactions_sigma_pi"),
    ("unit/test_interactions_water_clash.py", "test_interactions_weak"),
    ("live/test_live_pymol_api.py", "test_live_interactions"),
}
```

- [ ] **Step 3: Run the guard to see it fail**

Run: `uv run --locked pytest tests/unit/test_test_layout.py -q`
Expected: `test_sibling_imports_finds_every_import_form` passes. `test_no_test_module_imports_a_sibling_test_module` fails, with the extra item `('unit/test_selection_claims.py', 'test_selection')`.

- [ ] **Step 4: Create `tests/support/selection.py` and switch both modules to it**

Move `REASON`, `SESSION_IDS`, `sid`, `live` and `Lister` from `tests/unit/test_selection.py:16-59` verbatim, adding the annotated signatures from Interfaces and a one-line module docstring. `tests/unit/test_selection.py` imports `REASON, Lister, live, sid` from `support.selection` and drops the imports it no longer uses. `tests/unit/test_selection_claims.py:8` becomes `from support.selection import Lister, live, sid`.

- [ ] **Step 5: Run the tests to see them pass**

Run: `uv run --locked pytest tests/unit/test_test_layout.py tests/unit/test_selection.py tests/unit/test_selection_claims.py -q | tail -1`
Expected: N1 + 2 passed, 0 failed.
Run: `ruff check tests/unit/test_test_layout.py tests/support/selection.py tests/unit/test_selection.py tests/unit/test_selection_claims.py && ruff format --check tests`
Expected: clean.

- [ ] **Step 6: Commit**

```bash
git add tests/unit/test_test_layout.py tests/support/selection.py tests/unit/test_selection.py tests/unit/test_selection_claims.py
git commit -m "Move the selection test helpers into test support and guard against sibling imports"
```

### Task 2: The hydrogen-bond, salt-bridge and metal builders

**Risk tier:** low — test-only: verbatim moves and renames of test builders.

**Depends on:** Task 1

**Files:**
- Modify: `tests/support/interactions.py` (append a section at the end of the file)
- Modify: `tests/unit/test_interactions_polar.py:19-126,496-516`
- Modify: `tests/unit/test_interactions_hydrogens.py` (definitions at 499-506 and 653-677; `_polar` and `_plus` calls throughout the module). Its own `_tilted` at line 1000 is a separate helper and stays.
- Modify: `tests/unit/test_interactions_metal.py:45-142`
- Modify: `tests/unit/test_interactions_core.py:5`
- Modify: `tests/unit/test_interactions_water_clash.py:4-9`
- Modify: `tests/unit/test_test_layout.py` (`PENDING_SIBLING_IMPORTS`)

**Interfaces:**
- Consumes: `atom`, `bond`, `load_script`, `Built` from `tests/support/interactions.py`; `PENDING_SIBLING_IMPORTS` from Task 1.
- Produces, in `tests/support/interactions.py` (old name in brackets):
  - `unit_vector(m: Any, v: Vec) -> Vec` [`_unit` of the polar module], where `Vec = tuple[float, float, float]`
  - `tilted_unit(m: Any, direction: Vec, angle: float, ref: Vec) -> Vec` [`_tilted`]
  - `donor_and_hydrogen(m: Any, h_pos: Vec, a_pos: Vec, dha: float, *, donor: str, donor_charge: int, side: int, first: int, length: float = 1.0) -> tuple[Atom, Atom]` [`_donor_atoms`]
  - `hbond_pair(*, h_a: float = 1.9, dha: float = 165.0, hax: float = 120.0, kind: str = "alcohol", oop: float = 0.0, donor: str = "O", donor_charge: int = 0, acceptor_charge: int = 0, donor_side: int = 1, d_a: float | None = None, acceptor: str = "O") -> Built`
  - `salt_edge_structure(min_dist: float, cen_dist: float) -> tuple[Any, Any, Any]` [`_salt_edge_structure`]
  - `polar_offset(deg: float, length: float) -> Vec` [`_polar(a, deg, length)`: the first parameter was never read and every call passes `0`, so it is dropped]
  - `vec_add(a: Sequence[float], b: Sequence[float]) -> tuple[float, ...]` [`_plus`]
  - `two_hydroxyls(donor_angle: float = 109.5, acceptor_angle: float = 109.5, *, swap: bool = False) -> list[Atom]` [`_two_hydroxyls`]
  - `metal_donor(kind: str, d: float, side: int, first: int = 10) -> list[Atom]` [`_donor`]
  - `metal_site(metal: str, kind: str, d: float, *, metal_side: int = 1, donor_side: int = 2, extra: Sequence[Atom] = ()) -> Built` [`_site`]

**Mirror:** `tests/support/interactions.py:130-167` (`amide_contact`: a builder moved verbatim with a docstring and annotated signature).

- [ ] **Step 1: Record the baseline**

Run: `uv run --locked pytest tests/unit/test_interactions_polar.py tests/unit/test_interactions_hydrogens.py tests/unit/test_interactions_metal.py tests/unit/test_interactions_core.py tests/unit/test_interactions_water_clash.py -q | tail -1`
Note the passed count as N2.

- [ ] **Step 2: Shrink the guard's pending set**

Remove these four entries from `PENDING_SIBLING_IMPORTS`: `("unit/test_interactions_core.py", "test_interactions_polar")`, and the water_clash entries for `test_interactions_hydrogens`, `test_interactions_metal` and `test_interactions_polar`.

- [ ] **Step 3: Run the guard to see it fail**

Run: `uv run --locked pytest tests/unit/test_test_layout.py -q`
Expected: `test_no_test_module_imports_a_sibling_test_module` fails, listing those four pairs as extra items.

- [ ] **Step 4: Move the builders**

Move each helper in Interfaces into `tests/support/interactions.py` under its new name, verbatim apart from renamed calls, keeping its docstring. Replace every call site in the home modules: `_polar(0, X, Y)` becomes `polar_offset(X, Y)` (28 calls on 24 lines), `_plus` becomes `vec_add` (17 calls), and `_donor` becomes `metal_donor` (also called at `test_interactions_metal.py:293,336,374`). Each home module imports the names it still uses from `support.interactions`. `test_interactions_core.py` imports `hbond_pair` from `support.interactions`. `test_interactions_water_clash.py` imports `metal_site`, `salt_edge_structure` and `two_hydroxyls` from `support.interactions` and renames its calls.

- [ ] **Step 5: Run the tests to see them pass**

Run the Step 1 command with `tests/unit/test_test_layout.py` added.
Expected: N2 + 2 passed, 0 failed.
Run: `ruff check tests && ruff format --check tests`
Expected: clean.
Run: `grep -nE '\b(_polar|_plus|_two_hydroxyls)\b' tests/unit/test_interactions_hydrogens.py; grep -nE '\b(_donor|_site)\b' tests/unit/test_interactions_metal.py; grep -nE '\b(_unit|_tilted|_donor_atoms|_salt_edge_structure)\b' tests/unit/test_interactions_polar.py`
Expected: no output. (`_tilted` stays in `test_interactions_hydrogens.py` and `_unit` in `test_interactions_aromatic.py`; each is that module's own copy.)

- [ ] **Step 6: Commit**

```bash
git add tests/support/interactions.py tests/unit/test_interactions_polar.py tests/unit/test_interactions_hydrogens.py tests/unit/test_interactions_metal.py tests/unit/test_interactions_core.py tests/unit/test_interactions_water_clash.py tests/unit/test_test_layout.py
git commit -m "Move the hydrogen-bond, salt-bridge and metal builders into test support"
```

### Task 3: The halogen, chalcogen and weak-contact builders

**Risk tier:** low — test-only: verbatim moves of test builders and removal of two duplicate `_cs` copies.

**Depends on:** Task 2

**Files:**
- Modify: `tests/support/interactions.py` (append to the Task 2 section)
- Modify: `tests/unit/test_interactions_aromatic.py:33-82` (`BONDI`, `_cs`, `halogen_pair`)
- Modify: `tests/unit/test_interactions_sigma_pi.py:73-110` (`chalcogen_contact`)
- Modify: `tests/unit/test_interactions_weak.py:43-53,75-121,522-540` (`CH`, `_cs`, `ch_acceptor`, `carbonyl_contact`)
- Modify: `tests/unit/test_interactions_water_clash.py:4-9`
- Modify: `tests/unit/test_test_layout.py` (`PENDING_SIBLING_IMPORTS`)

**Interfaces:**
- Consumes: `atom`, `bond`, `load_script`, `exact_cos_sin`, `planar_ring`, `structure_and_grid`, `Built` from `tests/support/interactions.py`; `PENDING_SIBLING_IMPORTS` from Task 1.
- Produces, in `tests/support/interactions.py`:
  - `BONDI: dict[str, float]`, moved from the aromatic module with its values unchanged (`test_halogen_criteria_table` still compares it with the script's `BONDI`)
  - `CH: float = 1.08`, moved from the weak module with its comment
  - `halogen_pair(*, r: float = 0.9, theta1: float = 170.0, theta2: float = 120.0, halogen: str = "Cl", acceptor: str = "O", d: float | None = None, x_side: int = 1, extra_b: float | None = None) -> Built`
  - `chalcogen_contact(*, d: float = 3.1, csa: float = 160.0, via: int = 1, ring_n: str = "N", s_side: int = 1, acceptor_order: int = 2, acceptor: str = "O", n_substituent: str | None = None, n_charge: int = 0) -> Built`
  - `ch_acceptor(*, h_a: float = 2.4, cha: float = 150.0, c_a: float | None = None, aromatic: bool = True, placed: bool = False, acceptor_order: int = 2, acceptor_side: int = 2, mode: str = "auto") -> Built`
  - `carbonyl_contact(*, d: float = 3.0, angle: float = 90.0, donor: str = "F", donor_side: int = 1) -> Built`

**Mirror:** `tests/support/interactions.py:130-167` (`amide_contact`).

- [ ] **Step 1: Record the baseline**

Run: `uv run --locked pytest tests/unit/test_interactions_aromatic.py tests/unit/test_interactions_sigma_pi.py tests/unit/test_interactions_weak.py tests/unit/test_interactions_water_clash.py -q | tail -1`
Note the passed count as N3.

- [ ] **Step 2: Shrink the guard's pending set**

Remove the water_clash entries for `test_interactions_aromatic`, `test_interactions_sigma_pi` and `test_interactions_weak`. One entry is left: `("live/test_live_pymol_api.py", "test_live_interactions")`.

- [ ] **Step 3: Run the guard to see it fail**

Run: `uv run --locked pytest tests/unit/test_test_layout.py -q`
Expected: `test_no_test_module_imports_a_sibling_test_module` fails, listing those three pairs as extra items.

- [ ] **Step 4: Move the builders**

Move `BONDI`, `CH` and the four builders in Interfaces into `tests/support/interactions.py`, verbatim apart from `_cs(...)` becoming `exact_cos_sin(...)`. Delete the `_cs` definitions in `test_interactions_aromatic.py:36-42` and `test_interactions_weak.py:46-52`; their bodies match `exact_cos_sin`. Replace their remaining calls with `exact_cos_sin`. Each home module imports the names it still uses from `support.interactions`. `test_interactions_water_clash.py` imports `carbonyl_contact`, `ch_acceptor`, `chalcogen_contact` and `halogen_pair` from `support.interactions`. After this step it has no import from a sibling test module.

- [ ] **Step 5: Run the tests to see them pass**

Run the Step 1 command with `tests/unit/test_test_layout.py` added.
Expected: N3 + 2 passed, 0 failed.
Run: `ruff check tests && ruff format --check tests`
Expected: clean.
Run: `grep -nE '^def _cs\b|\b_cs\(' tests/unit/test_interactions_aromatic.py tests/unit/test_interactions_weak.py`
Expected: no output.

- [ ] **Step 6: Commit**

```bash
git add tests/support/interactions.py tests/unit/test_interactions_aromatic.py tests/unit/test_interactions_sigma_pi.py tests/unit/test_interactions_weak.py tests/unit/test_interactions_water_clash.py tests/unit/test_test_layout.py
git commit -m "Move the halogen, chalcogen and weak-contact builders into test support"
```

### Task 4: The live interactions probe, the empty guard, and the backlog

**Risk tier:** low — test-only: a verbatim move of live-test plumbing and a backlog entry removal.

**Depends on:** Task 3

**Files:**
- Create: `tests/support/live_interactions.py`
- Modify: `tests/live/test_live_interactions.py:16-81`
- Modify: `tests/live/test_live_pymol_api.py:6`
- Modify: `tests/unit/test_test_layout.py`
- Delete: `BACKLOG.md` (its only entry is this work)

**Interfaces:**
- Consumes: `RESULT_MARK`, `probe_script` from `tests/support/pymol_script.py`; `sibling_imports` from Task 1. Step 2 deletes `PENDING_SIBLING_IMPORTS`.
- Produces, in `tests/support/live_interactions.py`: `ROOT: Path`, `DATA: Path`, `SCRIPT: Path`, `PRELUDE: str`, `probe(tmp_path: Path, body: str, timeout: float = 120) -> Any`.

**Mirror:** `tests/support/live.py:1-12` (support module for the live tests: docstring, `from __future__ import annotations`).

- [ ] **Step 1: Record the baseline**

Run: `uv run --locked pytest -m live tests/live/test_live_interactions.py tests/live/test_live_pymol_api.py -q | tail -1`
Note the passed count as N4. This starts headless PyMOL from `~/Applications/PyMOL.app`. Give it a 600000 ms timeout.

- [ ] **Step 2: Make the guard final**

Delete `PENDING_SIBLING_IMPORTS` and its comment. `test_no_test_module_imports_a_sibling_test_module` asserts `sibling_imports(Path(__file__).resolve().parents[1]) == set()`.

- [ ] **Step 3: Run the guard to see it fail**

Run: `uv run --locked pytest tests/unit/test_test_layout.py -q`
Expected: fails with the one extra item `('live/test_live_pymol_api.py', 'test_live_interactions')`.

- [ ] **Step 4: Move the probe**

Move `ROOT`, `DATA`, `SCRIPT`, `PRELUDE` and `probe` from `tests/live/test_live_interactions.py:16-81` into `tests/support/live_interactions.py` verbatim, including the comment above `PRELUDE`. `ROOT` stays `Path(__file__).resolve().parents[2]`: `tests/support/` is as deep as `tests/live/`. `tests/live/test_live_interactions.py` imports the names it still uses from `support.live_interactions`; `GOOD_OR_MEDIUM` and `pytestmark` stay there. `tests/live/test_live_pymol_api.py:6` becomes `from support.live_interactions import DATA, probe`.

- [ ] **Step 5: Remove the backlog entry**

`git rm BACKLOG.md`. The entry "2026-12-20: Other sibling test-module imports" is the file's only content. The finishing workflow creates the file again when a later finding is deferred.

- [ ] **Step 6: Run the tests to see them pass**

Run: `uv run --locked pytest tests/unit/test_test_layout.py -q`
Expected: 2 passed.
Run the Step 1 command again (600000 ms timeout).
Expected: N4 passed, 0 failed.
Run: `uv run --locked pytest -q | tail -1`
Expected: 1906 passed (1904 before this plan, plus the two guard tests), 0 failed.
Run: `ruff check tests && ruff format --check tests && uv run --locked mypy`
Expected: clean, and mypy reports no issues. (mypy checks `src` and the two skill scripts, per `[tool.mypy] files`; this plan changes neither, so it must stay clean.)

- [ ] **Step 7: Commit**

`git rm` in Step 5 already staged the deletion of `BACKLOG.md`, so it is not named again here.

```bash
git add tests/support/live_interactions.py tests/live/test_live_interactions.py tests/live/test_live_pymol_api.py tests/unit/test_test_layout.py
git commit -m "Move the live interactions probe into test support and close the backlog entry"
```
