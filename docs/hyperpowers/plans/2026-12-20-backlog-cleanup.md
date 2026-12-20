# Backlog Cleanup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use hyperpowers:subagent-driven-development (recommended) or hyperpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. A correction added during execution that alters one of the spec's decisions names it: `Correction (<date>), decision <N> (<title>):`.

**Spec:** none. The requirements are the ten entries of `BACKLOG.md` at commit `0fc7f2a`, all dated 2026-12-20 and traced to `docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md`. Each task quotes the entry it resolves.

**Goal:** Resolve every entry in `BACKLOG.md`: one message fix in the interactions writer, one real-tool check of the APBS path, and eight test gaps or test-helper cleanups.

**Architecture:** Only one change touches shipped behaviour: `_write_in_place` in `pymol_interactions.py` stops calling every ENXIO a changed destination. Everything else is in tests and test support: a real pdb2pqr30 input as a unit fixture, a shared `amide_contact` helper, two `StubCmd` fixes, and new unit and live tests that pin behaviour the code already has.

**Tech Stack:** Python 3.10 standard library (the two skill scripts), PyMOL 3 headless for live tests (it bundles `pdb2pqr30` 3.8.0 and `apbs` 3.4.1), pytest, ruff, mypy, uv, vrzn.

## Global Constraints

- `skills/styling-core/scripts/pymol_styling.py` and `skills/highlighting-interactions/scripts/pymol_interactions.py` stay single files, standard library only, running on Python 3.10 and PyMOL's bundled Python.
- Checks for each task: the task's own test command, then `uv run --locked pytest -q`. Task 8 adds `uv run --frozen ruff format --check src tests skills`, `uv run --frozen ruff check src tests skills`, `uv run --frozen mypy` and the live suite `uv run --locked pytest -m live -q`. If a live run fails with a sandbox denial, rerun it outside the sandbox.
- A test that pins behaviour the code already has is expected to PASS on its first run. Prove it can fail with the mutation the task names: apply the mutation, watch the test fail, then revert it with an editor undo or by re-applying the original text. Never use `git checkout --`. If a pinning test fails without the mutation, you have found a real bug: stop, use hyperpowers:systematic-debugging, and report it. Do not weaken the assertion.
- A backlog entry is removed from `BACKLOG.md` in the commit that resolves it. After Task 7, `BACKLOG.md` holds only the "Other sibling test-module imports" entry that Task 3 adds, plus any entries this plan's own reviews add.
- Commit messages carry no attribution or `Co-Authored-By` lines. Before each commit run `git diff --cached | python3 ~/.claude/scripts/realval-scan.py` and expect `hits: 0`.
- Version: 0.6.1, set in Task 8 with `vrzn bump patch -y`. The ENXIO message is a user-visible change in a shipped script.
- **Merge-expected files:** `BACKLOG.md`

## Review Focus

1. The destination disappears between the ENXIO and the check that follows it. `_write_in_place` must re-raise the original ENXIO error, not a `FileNotFoundError` from the check. Pinned in Task 2 (`test_in_place_keeps_enxio_when_the_destination_is_gone`).
2. A test that registers its own polar-carbon selection for a surface must still get exactly that list once the stub has a computed fallback: explicit entries win. Pinned in Task 4 (`test_stub_prefers_an_explicit_polar_selection`).
3. `add_atoms` on an object whose atoms are not in index order in `stub.atoms` must copy from the highest-index atom and number on from the highest index and ID. Pinned in Task 4 (`test_stub_add_atoms_copies_the_highest_index_atom`).
4. After the transparent path, `style_reset` must return the cartoon transparency to its value before `style_complex`. Pinned in Task 7 (`test_complex_turns_the_cartoon_transparent_above_the_coverage_limit`).
5. The real pdb2pqr30 input names the map with a dotted stem (`write pot dx esp.pqr`), and APBS writes `esp.pqr.dx`. `apbs_map_path` must append `.dx` and must not replace the stem's suffix. Pinned in Task 1 (`test_apbs_map_path_reads_a_real_pdb2pqr_input`).

## Grounding

- Error naming in the interactions writer: `skills/highlighting-interactions/scripts/pymol_interactions.py:3678-3707` (`_write_in_place`, the ENXIO branch raising `OSError(errno.ENXIO, "destination changed before writing")`).
- Writer tests that patch `os` through the module: `tests/unit/test_interactions_adapter.py:2955-2977` (`monkeypatch.setattr(m.os, "open", ...)`), and the readerless-FIFO test `:2930-2952`.
- Interactions test-support helpers (typed, public names): `tests/support/interactions.py:21-88` (`load_script`, `atom`, `bond`).
- The helpers being moved: `tests/unit/test_interactions_sigma_pi.py:28-68` (`_cs`, `_ring`, `_structure`) and `:243-271` (`amide_contact`); the sibling import is `tests/unit/test_interactions_adapter.py:14`, used at `:3173`.
- Stub selection resolution: `tests/support/styling.py:202-240` (`StubCmd._resolve`: explicit `selections` first, then `all`, object names, `_INDEX_FILTER`, `_ATOM_FILTER`, ` or `); the docstring table of what it resolves is at `:130-134`.
- Stub `add_atoms`: `tests/support/styling.py:733-740`; its callers `tests/unit/test_styling_names.py:88-93` and `tests/unit/test_styling_lattice.py:280-286`.
- Stub self-test shape: `tests/unit/test_styling_scene.py:225-232` (`test_stub_combines_two_filters`).
- Styling unit-test shape: `tests/unit/test_styling_surfaces.py:19-73` (`_atom`, `surface_stub`), `:344-349` (`test_map_source_prints_map_units`), `:642-648` (the hand-added selection), `:721-728` (`_WRITES_ESP_MAP`, `_fake_tools`), `:900-912` (`apbs_map_path` tests).
- State tests: `tests/unit/test_styling_state.py:11-15` (`fail_inside_transaction`), `:564-576` (`surface_output_stub`), `:609-628` (quiet and first-touch tests), `:333-349` (`styled_chain_with_own_bonds`).
- Bond repair under test: `skills/styling-core/scripts/pymol_styling.py:694-744` (`_apply_bond_value_at_once`, the `for bond in others` repair loop).
- Notes printing: `skills/styling-core/scripts/pymol_styling.py:1577-1659` (`style_reset` and `style_clear` print `notes` outside `if not silent`), `:879-890` (`Transaction._object` defers the drop note to `on_commit`).
- `average_rgba`: `skills/styling-core/scripts/pymol_styling.py:310-337`. Render unit tests import from `support.styling`: `tests/unit/test_styling_render.py:1-8`.
- APBS path: `skills/styling-core/scripts/pymol_styling.py:2880-2890` (`find_tool`: next to PyMOL's Python first, then `PATH`) and `:2974-3025` (`apbs_map_path`, `run_apbs`).
- Live test shape: `tests/live/test_live_styling.py:28-63` (`PRELUDE`, `prep`, `G` is the script's globals), `:112-114` (`probe`), `:515-586` (`BODY_REFRAME`, `test_reframe_for_a_square_render_after_complex`).
- README developer section: `README.md:146-155`.
- Test data layout: `tests/data/` holds fixtures directly, with a subdirectory per area (`tests/data/interactions`).

---

### Task 1: Pin the real pdb2pqr30 input in the unit suite

**Risk tier:** low — a test fixture, a unit test and one README line; no shipped code changes

**Depends on:** none

Backlog entry: "Real APBS map path is untested. `style_esp source=apbs` reads the map name from the `write pot dx` line of the APBS input that `pdb2pqr30` writes. pdb2pqr30 and apbs were not installed where 0.6.0 was built, so this path has run only against stubs. Install both in a project-local environment and run the live APBS test."

Planning found that no separate environment is needed. PyMOL 3 ships `pdb2pqr30` 3.8.0 and `apbs` 3.4.1 in `~/Applications/PyMOL.app/Contents/bin`, next to its `sys.executable`, which is where `find_tool` looks first. On 2026-12-20, `uv run --locked pytest -m live -k test_apbs_on_1m17 -q` passed (1 passed, 12 s). This task keeps that result in the unit suite, which runs everywhere.

**Files:**
- Create: `tests/data/apbs/esp.in`
- Modify: `tests/unit/test_styling_surfaces.py` (beside `test_apbs_map_path_reads_the_write_line`, ~900)
- Modify: `README.md` (developer section, ~150-155)
- Modify: `BACKLOG.md` (remove the "Real APBS map path is untested" entry)

**Interfaces:**
- Consumes: `apbs_map_path(apbs_input: Path) -> Path` as it stands.
- Produces: the fixture `tests/data/apbs/esp.in`, a real pdb2pqr30 3.8.0 output whose write line is `    write pot dx esp.pqr`.

**Mirror:** `tests/unit/test_styling_surfaces.py:900-905`, the shape of an `apbs_map_path` test

- [ ] **Step 1: Generate the fixture with the bundled pdb2pqr30**

Copy `tests/data/peptide.pdb` to `esp.pdb` in a fresh directory under `$TMPDIR`. From inside that directory, run `~/Applications/PyMOL.app/Contents/bin/pdb2pqr30 --ff=AMBER --apbs-input esp.in --keep-chain esp.pdb esp.pqr`. The arguments are relative on purpose, so the input names `esp.pqr` and no machine path. Expected: exit 0, and `esp.in` contains `mol pqr esp.pqr` and `write pot dx esp.pqr`. Then run `~/Applications/PyMOL.app/Contents/bin/apbs esp.in` in the same directory. Expected: exit 0, and the directory now holds `esp.pqr.dx`. Run `mkdir -p tests/data/apbs` from the repository root, then copy only `esp.in` to `tests/data/apbs/esp.in`, unedited.

- [ ] **Step 2: Write the test**

```python
APBS_DATA = Path(__file__).resolve().parents[1] / "data" / "apbs"

def test_apbs_map_path_reads_a_real_pdb2pqr_input(monkeypatch):
    m, _stub = surface_stub(monkeypatch)
    # pdb2pqr30 3.8.0 names the map after the PQR file; APBS appends .dx to that stem.
    assert m.apbs_map_path(APBS_DATA / "esp.in") == APBS_DATA / "esp.pqr.dx"
```

- [ ] **Step 3: Run it**

Run: `uv run --locked pytest tests/unit/test_styling_surfaces.py -k real_pdb2pqr -q`
Expected: PASS. Mutation: in `apbs_map_path`, temporarily build the path with `Path(found.group(1)).with_suffix(".dx")`. The test must fail, because the result is `esp.dx`. Revert.

- [ ] **Step 4: Rerun the live APBS test**

Run: `uv run --locked pytest -m live -k test_apbs_on_1m17 -q`
Expected: `1 passed`.

- [ ] **Step 5: Add one README line**

Under the test commands in `README.md` (after the `pytest -m live` note, ~155), add one sentence. It says that the live APBS test runs the `pdb2pqr30` and `apbs` that PyMOL 3 bundles next to its Python, or the ones found on `PATH`, and that it fails with `style_esp: pdb2pqr30 not found` when neither has them.

- [ ] **Step 6: Remove the entry and commit**

```bash
git add tests/data/apbs/esp.in tests/unit/test_styling_surfaces.py README.md BACKLOG.md
git commit -m "Pin the APBS input pdb2pqr30 really writes in a unit test"
```

---

### Task 2: Translate ENXIO only for a swapped-in pipe

**Risk tier:** high — changes the race handling of a shipped writer that writes into, and can truncate, the user's existing files

**Depends on:** none

Backlog entry: "ENXIO wording for device nodes. The interactions writer translates ENXIO into 'destination changed before writing'. A device node with no backing device also raises ENXIO, so that rare case gets a misleading message."

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py:3700-3707` (the ENXIO branch of `_write_in_place`), plus its docstring's `:raises OSError:` line
- Test: `tests/unit/test_interactions_adapter.py` (after `test_in_place_refuses_a_readerless_fifo_swapped_in_after_classification`, ~2952)
- Modify: `BACKLOG.md` (remove the "ENXIO wording for device nodes" entry)

**Interfaces:**
- Produces: `_write_in_place(table: str, target: Path, expected: os.stat_result) -> None`, signature unchanged. New invariant: an ENXIO from `os.open` becomes `OSError(errno.ENXIO, "destination changed before writing")` only when the open was non-blocking (`expected` is not a FIFO) and `os.lstat(target)` now reports a FIFO. In every other case, including when `os.lstat` raises, the original ENXIO error propagates unchanged. Through `_write_table`, the user then sees the system's text, for example `could not write <path>: Device not configured` on macOS.

**Mirror:** `tests/unit/test_interactions_adapter.py:2955-2977`, patching `m.os.open` with monkeypatch

- [ ] **Step 1: Write the failing tests**

```python
def _enxio_open(target, before=lambda: None):
    def fake_open(path, flags, *args):
        before()
        raise OSError(errno.ENXIO, os.strerror(errno.ENXIO), str(target))
    return fake_open

def test_in_place_keeps_enxio_from_a_device_without_backing(monkeypatch, tmp_path):
    m = load_script()
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")
    info = target.stat()
    monkeypatch.setattr(m.os, "open", _enxio_open(target))
    with pytest.raises(OSError) as raised:
        m._write_in_place("table", target, info)
    assert raised.value.errno == errno.ENXIO
    assert raised.value.strerror == os.strerror(errno.ENXIO)
    assert "destination changed" not in str(raised.value)

def test_in_place_keeps_enxio_when_the_destination_is_gone(monkeypatch, tmp_path):
    m = load_script()
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")
    info = target.stat()
    monkeypatch.setattr(m.os, "open", _enxio_open(target, before=target.unlink))
    with pytest.raises(OSError) as raised:
        m._write_in_place("table", target, info)
    assert raised.value.errno == errno.ENXIO
    assert not isinstance(raised.value, FileNotFoundError)
    assert "destination changed" not in str(raised.value)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run --locked pytest tests/unit/test_interactions_adapter.py -k "enxio" -q`
Expected: both FAIL. Each error says "destination changed before writing".

- [ ] **Step 3: Narrow the ENXIO branch in `_write_in_place`**

Keep the translation only under the invariant above. Put `os.lstat(target)` in a nested `try`/`except OSError` whose handler runs `raise error`, re-raising the saved `os.open` exception. Do not use a bare `raise` there, because inside the nested handler it would re-raise the `lstat` error, the `FileNotFoundError` that the second test rules out. Update the block comment to say why: a readerless FIFO and a device node with no device both raise ENXIO, and only the FIFO means the destination changed. Update the docstring's `:raises OSError:` line to match.

- [ ] **Step 4: Run the writer tests**

Run: `uv run --locked pytest tests/unit/test_interactions_adapter.py -k "in_place or enxio or fifo" -q`
Expected: PASS, including the existing `test_in_place_refuses_a_readerless_fifo_swapped_in_after_classification`.

- [ ] **Step 5: Remove the entry and commit**

```bash
git add skills/highlighting-interactions/scripts/pymol_interactions.py tests/unit/test_interactions_adapter.py BACKLOG.md
git commit -m "Report ENXIO from a device node as the system's error, not a changed destination"
```

---

### Task 3: Move `amide_contact` into test support

**Risk tier:** low — a test-only move and rename

**Depends on:** Task 2

Backlog entry: "Sibling test-module import. `tests/unit/test_interactions_adapter.py` imports `amide_contact` from the sibling test module `test_interactions_sigma_pi`. A shared helper in `tests/support/` would decouple the two modules."

Scope: the entry names one import, and `_ring` has a second importer, `tests/unit/test_interactions_core.py:6`, which must move with it. Seven other sibling-test imports exist, and this task leaves them alone: `test_selection_claims.py:8`, `test_interactions_water_clash.py:4-9` (six imports, including `chalcogen_contact` from `test_interactions_sigma_pi`) and `tests/live/test_live_pymol_api.py:6`. Migrating all of them would move about a dozen helpers across six modules. This task records them as one new `BACKLOG.md` entry instead.

**Files:**
- Modify: `tests/support/interactions.py` (add the four helpers after `bond`, ~88)
- Modify: `tests/unit/test_interactions_sigma_pi.py` (delete `_cs`, `_ring`, `_structure`, `amide_contact`; import the support versions; rename the call sites)
- Modify: `tests/unit/test_interactions_adapter.py:14-16` (import from `support.interactions`)
- Modify: `tests/unit/test_interactions_core.py:6,102` (import `planar_ring` from `support.interactions` and call it in place of `_ring`)
- Modify: `BACKLOG.md` (remove the "Sibling test-module import" entry; add the new entry described in Step 4)

**Interfaces:**
- Produces, in `tests/support/interactions.py`, with type hints in that module's style and the same behaviour and defaults as the code they replace:
  - `exact_cos_sin(deg: float) -> tuple[float, float]` (was `_cs`)
  - `planar_ring(elems: list[str], *, side: int, resn: str, kekule: bool = True, center: tuple[float, float, float] = (0.0, 0.0, 0.0), radius: float = 1.39, first: int = 100) -> list[Atom]` (was `_ring`)
  - `structure_and_grid(atoms: list[Atom]) -> tuple[types.ModuleType, Any, Any]` (was `_structure`)
  - `amide_contact(*, perp: float = 3.5, plane: float = 10.0, offset: float = 1.0, amide_side: int = 1, carbonyl_n: bool = True) -> tuple[Any, ...]` (unchanged name and return: module, structure, grid, atoms)

**Mirror:** `tests/support/interactions.py:35-88`, typed public helpers with reST docstrings

- [ ] **Step 1: Record the baseline**

Run: `uv run --locked pytest tests/unit/test_interactions_sigma_pi.py tests/unit/test_interactions_adapter.py tests/unit/test_interactions_core.py -q`
Expected: PASS. Write down the passed count.

- [ ] **Step 2: Move the helpers**

Move the four functions as they are, with their docstrings. Rename the three private ones as above. In `test_interactions_sigma_pi.py`, import them from `support.interactions` and replace every `_cs(`, `_ring(` and `_structure(` call. Leave the other private helpers where they are (`_poor`, `_amide_rows` and the rest). In `test_interactions_adapter.py`, replace `from test_interactions_sigma_pi import amide_contact` with `amide_contact` in the existing `from support.interactions import ...` line. In `test_interactions_core.py`, replace `from test_interactions_sigma_pi import _ring` with `planar_ring` from `support.interactions`, and rename its call.

- [ ] **Step 3: Verify the moved helpers have no sibling importers left**

Run: `grep -rnE "from test_interactions_sigma_pi import .*(amide_contact|_ring|_cs|_structure)" tests/`
Expected: no output. (`test_interactions_water_clash.py` still imports `chalcogen_contact` from that module; Step 4 records it.)

- [ ] **Step 4: Run the affected tests and update the backlog**

Run: `uv run --locked pytest tests/unit/test_interactions_sigma_pi.py tests/unit/test_interactions_adapter.py tests/unit/test_interactions_core.py -q`
Expected: PASS, with the passed count from Step 1.

Remove the "Sibling test-module import" entry. Add one entry in the file's existing format: a `# <date>: Other sibling test-module imports` heading, then a paragraph naming the seven imports from the Scope note above (file and imported names) and saying that helpers in `tests/support/` would decouple them. End it with a `Source:` line naming this plan, Task 3.

- [ ] **Step 5: Commit**

```bash
git add tests/support/interactions.py tests/unit/test_interactions_sigma_pi.py tests/unit/test_interactions_adapter.py tests/unit/test_interactions_core.py BACKLOG.md
git commit -m "Move amide_contact and its ring helpers into test support"
```

---

### Task 4: Styling stub: computed polar carbons and `add_atoms` on an empty object

**Risk tier:** low — test-support changes only

**Depends on:** Task 1

Backlog entries:
- "Stub selection added by hand in the named-surface ESP test. `test_esp_on_a_named_surface` adds the yrb selection on `pocket_surf` to the stub by hand. A stub-level fallback would serve later named-surface tests."
- "add_atoms on an empty object. `tests/support/styling.py` `add_atoms` raises a bare `ValueError` from `max()` on an object with no atoms, and copies fields from the last existing atom."

**Files:**
- Modify: `tests/support/styling.py` (a `_POLAR_CARBONS` pattern beside `_ATOM_FILTER` ~91; `StubCmd._resolve` ~202; the class docstring's `selections` paragraph ~130-134; `add_atoms` ~733-740)
- Modify: `tests/unit/test_styling_surfaces.py` (delete the hand-added line at ~644 and the `for copy_name in ...` loop in `surface_stub` at ~70-71; add two stub tests)
- Modify: `tests/unit/test_styling_names.py` (two `add_atoms` tests beside `test_h_add_on_a_surface_copy_keeps_it_owned`, ~88)
- Modify: `BACKLOG.md` (remove both entries)

**Interfaces:**
- Produces: `_POLAR_CARBONS = re.compile(r"^\((?P<obj>[^()]+)\) and elem C and neighbor \(\((?P=obj)\) and elem N\+O\)$")`, the exact text the script builds at `pymol_styling.py:2754`. `_resolve` checks it right after the explicit `selections` lookup, before `_INDEX_FILTER`; `_ATOM_FILTER` would otherwise take the text and raise. It returns, in `stub.atoms` order, the `(model, index)` of each carbon of `obj` that shares a bond in `stub.bonds` (`(model, ID1, ID2, order)`) with an N or O atom of the same object. With no such bonds it returns `[]`.
- Produces: `StubCmd.add_atoms(self, obj: str, n: int) -> None`. It raises `ValueError(f"add_atoms: {obj} has no atoms to attach hydrogens to")` when `obj` has no atoms. Otherwise it copies every field except `p` from the atom of `obj` with the highest `index`. Indices continue from that highest index and IDs from the object's highest `ID`, with `elem="H"`, `name=f"H{index}"` and a fresh `AtomProperties()`. The docstring says which atom it copies.

**Mirror:** `tests/unit/test_styling_scene.py:225-232`, a stub self-test

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_styling_surfaces.py
POLAR_S = "(s) and elem C and neighbor ((s) and elem N+O)"

def _polar_stub(monkeypatch):
    atoms = [_atom("s", 1, "C", "C1", "LIG"), _atom("s", 2, "O", "O2", "LIG"), _atom("s", 3, "C", "C3", "LIG"),
             _atom("s", 4, "N", "N4", "LIG"), _atom("s", 5, "C", "C5", "LIG")]
    bonds = {("s", 1, 2, 1), ("s", 3, 5, 1), ("s", 4, 5, 1)}
    return setup(monkeypatch, objects={"s": "object:molecule"}, atoms=atoms, bonds=bonds)

def test_stub_finds_polar_carbons_from_bonds(monkeypatch):
    _m, stub = _polar_stub(monkeypatch)
    assert stub.index(POLAR_S) == [("s", 1), ("s", 5)]

def test_stub_prefers_an_explicit_polar_selection(monkeypatch):
    _m, stub = _polar_stub(monkeypatch)
    stub.selections[POLAR_S] = [("s", 3)]
    assert stub.index(POLAR_S) == [("s", 3)]

# tests/unit/test_styling_names.py
def test_stub_add_atoms_on_an_empty_object_says_so(monkeypatch):
    _m, stub = setup(monkeypatch, objects={"e": "object:molecule"})
    with pytest.raises(ValueError, match="add_atoms: e has no atoms to attach hydrogens to"):
        stub.add_atoms("e", 2)

def test_stub_add_atoms_copies_the_highest_index_atom(monkeypatch):
    first, second = two_atoms("m")
    # IDs apart from indices, so that numbering from the wrong maximum shows.
    first, second = {**first, "ID": 10}, {**second, "ID": 20, "resi": "2"}
    _m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=[second, first])  # out of index order
    stub.add_atoms("m", 2)
    added = [a for a in stub.atoms if a["model"] == "m" and a["elem"] == "H"]
    assert [(a["index"], a["ID"], a["name"]) for a in added] == [(3, 21, "H3"), (4, 22, "H4")]
    assert {a["resi"] for a in added} == {"2"}
    assert all(not a["p"].all for a in added)
```

Import `setup` and `two_atoms` from `support.styling` where a file does not import them yet.

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run --locked pytest tests/unit/test_styling_surfaces.py tests/unit/test_styling_names.py -k "stub" -q`
Expected: `test_stub_finds_polar_carbons_from_bonds` fails with "Invalid selection", and `test_stub_add_atoms_on_an_empty_object_says_so` fails with `max()`'s message. `test_stub_add_atoms_copies_the_highest_index_atom` fails because the H atoms get `resi` "1", copied from the last atom in the list. `test_stub_prefers_an_explicit_polar_selection` passes already.

- [ ] **Step 3: Implement the fallback and the `add_atoms` fix in `tests/support/styling.py`**

Follow the Interfaces block. Add the fallback to the `selections` paragraph of the `StubCmd` docstring.

- [ ] **Step 4: Remove the hand-added selections**

Delete the `stub.selections[...] = []` line in `test_esp_on_a_named_surface`, and the loop in `surface_stub` that registers empty polar selections for `f"{n}_surf"` and `shared_surf`. Those surfaces have no bonds, so the fallback returns the same `[]`.

- [ ] **Step 5: Run the styling unit tests**

Run: `uv run --locked pytest tests/unit/test_styling_surfaces.py tests/unit/test_styling_names.py tests/unit/test_styling_lattice.py tests/unit/test_styling_scene.py -q`
Expected: PASS.

- [ ] **Step 6: Remove both entries and commit**

```bash
git add tests/support/styling.py tests/unit/test_styling_surfaces.py tests/unit/test_styling_names.py BACKLOG.md
git commit -m "Compute polar carbons in the styling stub and refuse add_atoms on an empty object"
```

---

### Task 5: State tests for quiet notes, a rolled-back first touch, and an unset extra bond

**Risk tier:** low — test-only; pins behaviour the code already has

**Depends on:** none

Backlog entries:
- "Tests for notes under quiet and first-touch rollback. No test checks that `style_reset`/`style_clear` notes still print under `quiet=1`, and none checks that the first-touch drop note stays silent when the transaction rolls back."
- "Unit case for an unset extra bond under uniform originals. The single-call bond restore is tested with unset recorded originals and an extra bond holding a value, but not with explicit uniform originals and an unset extra bond, where the repair must unset it again."

**Files:**
- Test: `tests/unit/test_styling_state.py` (notes tests after `test_first_touch_drop_prints_its_note` ~628; the bond test after `test_failed_unrecorded_bond_repair_still_restores_the_rest` ~378)
- Modify: `BACKLOG.md` (remove both entries)

**Interfaces:**
- Consumes: `surface_output_stub(monkeypatch)`, `fail_inside_transaction(m, stub, body)` and `styled_chain_with_own_bonds(monkeypatch, own_bonds)`, all in `test_styling_state.py`.
- Produces: `_replace_surface_with_user_object(stub) -> None`, a module-level helper in `test_styling_state.py` that gives every `m_surf` atom a fresh `AtomProperties()`, as `test_first_touch_drop_prints_its_note` does inline. Switch that test to the helper.

**Mirror:** `tests/unit/test_styling_state.py:609-628`

- [ ] **Step 1: Write the tests**

```python
REPLACED_NOTE = "m_surf: changed since styling created it, left in place"

@pytest.mark.parametrize("run", [lambda m: m.style_reset(quiet="1"), lambda m: m.style_clear("m", quiet="1")])
def test_quiet_reset_and_clear_still_print_notes(monkeypatch, capsys, run):
    m, stub = surface_output_stub(monkeypatch)
    _replace_surface_with_user_object(stub)
    run(m)
    assert capsys.readouterr().out.splitlines() == [REPLACED_NOTE]

def test_quiet_reset_still_reports_a_missing_output(monkeypatch, capsys):
    m, stub = surface_output_stub(monkeypatch)
    stub.delete("m_surf")
    m.style_reset(quiet="1")
    assert capsys.readouterr().out.splitlines() == ["m_surf: no longer exists, dropped"]

def test_first_touch_drop_stays_silent_when_rolled_back(monkeypatch, capsys):
    m, stub = surface_output_stub(monkeypatch)
    _replace_surface_with_user_object(stub)
    with pytest.raises(RuntimeError, match="boom"):
        fail_inside_transaction(m, stub, lambda tx: tx.set_object("stick_radius", 0.3, "m_surf"))
    assert capsys.readouterr().out == ""
    assert "m_surf" in m.read_record(stub)["owned"]

@pytest.mark.parametrize("extra", [None, 0.4])
def test_uniform_restore_gives_an_extra_bond_its_own_value_back(monkeypatch, extra):
    # Uniform recorded originals (0.2) restore with one call, which reaches bond 1-5 too.
    m, stub, expected = styled_chain_with_own_bonds(monkeypatch, {(1, 5): extra})
    m.style_reset(quiet="1")
    assert stub.bond_settings == expected
```

- [ ] **Step 2: Run them**

Run: `uv run --locked pytest tests/unit/test_styling_state.py -k "quiet or first_touch or extra_bond" -q`
Expected: PASS. Mutations, each reverted after its check:
  - In `style_reset`, move `_print_lines(notes)` under `if not silent:`. The reset cases fail. Do the same in `style_clear`, and its case fails.
  - In `Transaction._object`, call `_print_lines(notes)` at once instead of through `self.on_commit`. The rollback test fails.
  - In `_apply_bond_value_at_once`, comment out the `for bond in others:` repair loop. The `extra=None` case fails, because bond 1-5 is left at 0.2.

- [ ] **Step 3: Remove both entries and commit**

```bash
git add tests/unit/test_styling_state.py BACKLOG.md
git commit -m "Test quiet notes, a rolled-back first touch and an unset extra bond"
```

---

### Task 6: Unit tests for `average_rgba` with no frames and for `kT/e` under APBS

**Risk tier:** low — test-only; pins behaviour the code already has

**Depends on:** Task 4

Backlog entries:
- "average_rgba empty-input test. No test covers the `ValueError` that `average_rgba` raises on an empty iterable of frames."
- "Unit assert that APBS keeps kT/e. `test_map_source_prints_map_units` checks `(map units)` for `source=map`, but no unit test asserts that `source=apbs` still prints `kT/e`; only the live APBS test covers it."

**Files:**
- Test: `tests/unit/test_styling_render.py` (near the blur tests, ~114)
- Test: `tests/unit/test_styling_surfaces.py` (after `test_map_source_prints_map_units`, ~349)
- Modify: `BACKLOG.md` (remove both entries)

**Interfaces:**
- Consumes: `average_rgba(np, stack)`, which raises `ValueError("average_rgba needs at least one frame")` before touching `np`, so the unit test passes `None` for numpy, which only exists inside PyMOL. Also `_fake_tools(tmp_path, body)` and `_WRITES_ESP_MAP` in `test_styling_surfaces.py`.

**Mirror:** `tests/unit/test_styling_surfaces.py:344-349` and `:597-602` (`find_tool` patched to a fake tool)

- [ ] **Step 1: Write the tests**

```python
# tests/unit/test_styling_render.py
def test_average_rgba_refuses_no_frames():
    with pytest.raises(ValueError, match="average_rgba needs at least one frame"):
        load_script().average_rgba(None, iter(()))

# tests/unit/test_styling_surfaces.py
def test_apbs_source_prints_kt_per_e(monkeypatch, capsys, tmp_path):
    m, _stub = surface_stub(monkeypatch)
    tool = _fake_tools(tmp_path, _WRITES_ESP_MAP)
    monkeypatch.setattr(m, "find_tool", lambda n: tool)
    m.style_esp("m", range="2")
    out = capsys.readouterr().out
    assert "style_esp: range ±2 kT/e" in out
    assert "(map units)" not in out
```

- [ ] **Step 2: Run them**

Run: `uv run --locked pytest tests/unit/test_styling_render.py tests/unit/test_styling_surfaces.py -k "no_frames or kt_per_e" -q`
Expected: PASS. Mutations, each reverted: in `average_rgba`, return `None` instead of raising when no frame came, and the first test fails. In `style_esp`, set `units = "(map units)"` for both sources, and the second test fails.

- [ ] **Step 3: Remove both entries and commit**

```bash
git add tests/unit/test_styling_render.py tests/unit/test_styling_surfaces.py BACKLOG.md
git commit -m "Test average_rgba with no frames and the kT/e units of an APBS run"
```

---

### Task 7: A live test that always takes the transparent path

**Risk tier:** low — a new live test; no shipped code changes

**Depends on:** none

Backlog entry: "1HSG live test may skip the transparent path. The 1HSG reframe live test now follows the coverage rule instead of a fixed outcome, so a framing change can leave the transparent path unexercised. A fixture clearly above the 0.30 limit would pin it."

This task departs from the entry's suggested fix, and the reason comes from measurement. On 2026-12-20, `style_complex` measured these coverages: 1HSG/MK1 0.40, 3PTB/BEN 0.22, 3EQC/AGS 0.23, 3EQC/3BM 0.0, 1M17/AQ4 0.0, 5T35/759 0.05. Buried side chains of 1UBQ, used as ligands, gave 0.0 to 0.5 in coarse steps. `style_frame` picks views that keep the ligand clear, so no real fixture holds a dependable margin over 0.30. The new test replaces `ligand_coverage` in the script's namespace with a fixed 0.9 (`G["ligand_coverage"] = ...`, which `style_complex` looks up at call time). That makes the transparent path run in real PyMOL whatever the framing does. The existing 1HSG test still checks that the measured coverage matches its recomputation, and it is left unchanged.

**Files:**
- Test: `tests/live/test_live_styling.py` (after `test_reframe_for_a_square_render_after_complex`, ~586)
- Modify: `BACKLOG.md` (remove the entry)

**Interfaces:**
- Consumes: `PRELUDE` names `prep`, `style_scene`, `style_complex`, `style_frame`, `style_reset`, `G` and `emit`, and `probe(tmp_path, body, timeout)`.

**Mirror:** `tests/live/test_live_styling.py:515-586`

- [ ] **Step 1: Write the test**

```python
BODY_FORCED_COVER = """
cmd.load(HSG, "hsg")
prep("MK1")
cmd.viewport(900, 600)
style_scene(quiet="1")
before = float(cmd.get("cartoon_transparency", "hsg"))
# Coverage well above the 0.30 limit whatever the framing, so the transparent path always runs.
G["ligand_coverage"] = lambda cmd, ligand: 0.9
result = style_complex("lig", quiet="1")
chosen = float(cmd.get("cartoon_transparency", "hsg"))
style_frame("lig", "site", width="1200", height="1200", quiet="1")
after_frame = float(cmd.get("cartoon_transparency", "hsg"))
style_reset(quiet="1")
emit({
    "covered": result["covered"],
    "transparency": result["transparency"],
    "before": before,
    "chosen": chosen,
    "after_frame": after_frame,
    "after_reset": float(cmd.get("cartoon_transparency", "hsg")),
})
"""


def test_complex_turns_the_cartoon_transparent_above_the_coverage_limit(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_FORCED_COVER, timeout=300)
    assert r["covered"] == pytest.approx(0.9), r
    assert r["transparency"] == pytest.approx(0.35), r
    assert r["chosen"] == pytest.approx(0.35), r
    assert r["after_frame"] == pytest.approx(0.35), r
    assert r["after_reset"] == pytest.approx(r["before"]), r
```

- [ ] **Step 2: Run it**

Run: `uv run --locked pytest -m live -k "transparent_above_the_coverage_limit or reframe_for_a_square" -q`
Expected: `2 passed`. Mutation, reverted afterwards: set `AUTO_COVERED_LIMIT = 0.95` in the script, and the new test fails on `transparency`.

- [ ] **Step 3: Remove the entry and commit**

```bash
git add tests/live/test_live_styling.py BACKLOG.md
git commit -m "Pin the transparent path of style_complex in a live test"
```

---

### Task 8: Full verification and release 0.6.1

**Risk tier:** low — runs checks and a mechanical version bump

**Depends on:** Task 1, Task 2, Task 3, Task 4, Task 5, Task 6, Task 7

**Files:**
- Modify: `pyproject.toml`, `src/pymol_hyperpowers/plugin.py` (through vrzn), `uv.lock`

- [ ] **Step 1: Check the backlog**

Run: `grep "^# " BACKLOG.md`
Expected: none of the ten original entry titles appears. What remains is the "Other sibling test-module imports" heading from Task 3 and any entries this plan's reviews added.

- [ ] **Step 2: Bump the version**

Run: `vrzn bump patch -y` (or `/Users/johnss51/Applications/micromamba/envs/main/bin/vrzn bump patch -y` when `vrzn` is not on `PATH`), then `uv lock`.
Expected: `pyproject.toml` and `PLUGIN_VERSION` in `plugin.py` read `0.6.1`, and `uv.lock` shows the new version.

- [ ] **Step 3: Run every check on the bumped tree**

Run, each as its own command:
`uv run --locked pytest -q`
`uv run --frozen ruff format --check src tests skills`
`uv run --frozen ruff check src tests skills`
`uv run --frozen mypy`
`uv run --locked pytest -m live -q`
Expected: all pass, including `tests/unit/test_plugin_parity.py`, which compares the two version strings. The live run reports no failures and at least one pass.

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml src/pymol_hyperpowers/plugin.py uv.lock
git commit -m "Release 0.6.1"
```
