# Name-Keyed Reruns and Styling Backlog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use hyperpowers:subagent-driven-development (recommended) or hyperpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. A correction added during execution that alters one of the spec's decisions names it: `Correction (<date>), decision <N> (<title>):`.

**Spec:** docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md

**Goal:** Let a rerun of a styling command under a different `name=` keep the earlier output, and resolve every entry in `BACKLOG.md`.

**Architecture:** One helper, `output_key`, turns today's command key into a name-aware key, and every creating command, ownership lookup and framing reader uses it. The session record moves to version 2 and old records are upgraded once, on read. The backlog fixes are local changes to `pymol_styling.py`, `pymol_interactions.py` and their tests, grouped by area.

**Tech Stack:** Python 3.10 standard library, PyMOL (headless for live tests), pytest, ruff, mypy, uv, vrzn.

## Global Constraints

- `skills/styling-core/scripts/pymol_styling.py` and `skills/highlighting-interactions/scripts/pymol_interactions.py` stay single files, standard library only, running on Python 3.10 and PyMOL's bundled Python.
- Checks at the end of every stage: `uv run --locked pytest -q`, `uv run --frozen ruff format --check src tests skills`, `uv run --frozen ruff check src tests skills`, `uv run --frozen mypy`. Stages 1 to 4 and 6 also run the live suite outside the sandbox: `uv run --locked pytest -m live -q`.
- Version: 0.6.0, set with `vrzn bump minor -y`.
- A backlog entry is removed from `BACKLOG.md` in the commit that resolves it. At the end `BACKLOG.md` holds only entries added by this plan's own reviews.
- Commit messages carry no attribution or `Co-Authored-By` lines. Before each commit run `git diff --cached | python3 ~/.claude/scripts/realval-scan.py` and expect `hits: 0`.
- **Merge-expected files:** `BACKLOG.md`, `skills/styling-core/scripts/pymol_styling.py`, `tests/live/test_live_styling.py`

## Review Focus

1. A session saved by 0.5.0 holding both an unnamed and a named surface of one object: after loading, `style_reset` must still delete both and print no "changed since styling created it" note. Pinned in Task 1 (`test_upgraded_record_resets_cleanly`).
2. `name=` given with surrounding spaces (`name=" pocket "`) must file under `@pocket`, the same key as `name=pocket`. Pinned in Task 1 (`test_key_strips_the_name`).
3. `style_clear <obj>` after two named runs of different commands must delete all of them and leave no `_hp_st_` temporaries or backups. Pinned in Task 2 (`test_clear_deletes_esp_outputs_under_every_key`).
4. `h_add` on a lattice mate (a molecule output made by `symexp`) must leave it owned, as for a surface copy. Pinned in Task 6 (`test_h_add_on_a_mate_keeps_it_owned`).
5. `ts_relabel` on an object whose only recorded pairs all have deleted atoms must skip them all, return 0 and leave the record without them. Pinned in Task 12 (`test_relabel_with_only_deleted_atoms_returns_zero`).

## Grounding

- Naming of outputs: `skills/styling-core/scripts/pymol_styling.py:1088-1112` (`derived_name`, base replaces target).
- Ownership and refusal messages: `skills/styling-core/scripts/pymol_styling.py:1138-1200` (`is_owned`, `owned_by`, `claim`, `CmdException` texts).
- Replacement flow: `skills/styling-core/scripts/pymol_styling.py:1250-1350` (`replace_outputs`).
- Record versioning: `skills/styling-core/scripts/pymol_styling.py:353-385` (`RECORD_VERSION`, `read_record` upgrading older records).
- Transaction first-touch: `skills/styling-core/scripts/pymol_styling.py:758-767` (`Transaction._object`).
- Notes printing: `skills/styling-core/scripts/pymol_styling.py:1353-1366` (`_drop_replaced`) and `1401` (`_print_lines`).
- Unit test shape (stub, monkeypatch, plain asserts): `tests/unit/test_styling_surfaces.py:41` (`surface_stub`) and `:204-223`.
- Stub command module: `tests/support/styling.py:91-230` (`_ATOM_FILTER`, `StubCmd`), `:745-787` (`install_stub`, `setup`, `two_atoms`).
- Live test shape (a PyMOL body string run headless, JSON result): `tests/live/test_live_styling.py:112-118` (`probe`) and `:717-776` (`BODY_CARVE`, `test_carved_surface_draws`).
- Record-version tests: `tests/unit/test_styling_state.py:94-102` and `:275-290`.
- Interactions file writing: `skills/highlighting-interactions/scripts/pymol_interactions.py:3680-3720` (`_write_in_place`) and `:3758-3780` (`_write_table`); its tests `tests/unit/test_interactions_adapter.py:2929-2951`.
- Benchmark scripts: none: no existing performance script in the repository.

---

## Stage 1: Reruns keyed by `name=`

### Task 1: Key helper, record upgrade, `style_surface` and framing

**Risk tier:** high — changes the session record's format and its upgrade path, a durable-record writer

**Depends on:** none

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py` (record version and `read_record` ~353-385; new `output_key` and `_LEGACY_OUTPUT` beside `derived_name` ~1088; `carved_surface` and `_clear_carved_surfaces` ~1709-1760; `style_surface` ~2584-2670)
- Test: `tests/unit/test_styling_names.py`, `tests/unit/test_styling_state.py`, `tests/unit/test_styling_surfaces.py`, `tests/unit/test_styling_framing.py`

**Interfaces:**
- Produces: `derived_name(cmd, target, suffix, base)` strips `base` before using it (`f"{base.strip() or target}_{suffix}"`), so every creating command builds `pocket_surf` from `name=" pocket "`, matching its key.
- Produces: `output_key(command: str, target: str, base: str) -> str`. Returns `command` when `base.strip()` is empty or equals `target`, otherwise `f"{command}@{base.strip()}"`.
- Produces: `RECORD_VERSION = 2`; `upgrade_record_keys(record: dict[str, Any]) -> None`, called by `read_record` when the stored version is missing or below 2. That covers version 1, which 0.5.0 wrote, and the version-0 record the existing `test_record_version` builds. It uses `_LEGACY_OUTPUT = re.compile(r"^(?P<base>.+)_(?:surf|carve|esp_map|esp_ramp|esp_iso|vdw|ts|ts_\d+|mates|iface_asu|iface_mate|m\d{2}(?:00|01|-1){3})$")`. For each owned entry whose name matches, and whose base differs from `entry["target"]`, the command becomes `f"{command}@{base}"`. Every other entry is left as it is.
- Produces: `carved_surface(cmd: Any, obj: str) -> list[tuple[str, str, float]]`. The name stays as the spec gives it, and the return type changes from one optional tuple to a list. It returns every carved `style_surface` output of `obj` under any key, meaning any owned entry whose command is `style_surface` or starts with `style_surface@`, and skips any surface or carve that fails its ownership check.

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_styling_names.py
def test_output_key():
    m = load_script()
    assert m.output_key("style_surface", "m", "") == "style_surface"
    assert m.output_key("style_surface", "m", "m") == "style_surface"
    assert m.output_key("style_surface", "m", "pocket") == "style_surface@pocket"

def test_key_strips_the_name():
    m = load_script()
    assert m.output_key("style_surface", "m", " pocket ") == "style_surface@pocket"

# tests/unit/test_styling_surfaces.py
def test_spaced_name_builds_the_stripped_output(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    assert m.style_surface("m", name=" pocket ") == "pocket_surf"
    assert m.read_record(stub)["owned"]["pocket_surf"]["command"] == "style_surface@pocket"

# tests/unit/test_styling_state.py
def test_record_version(monkeypatch):            # updated: 3 is newer, 0 and 1 upgrade
    ...stub._pymol.session.hp_styling = {"version": 3}  -> raises "update pymol_styling.py"
def test_reinitialized_record_is_empty(...)      # the existing dict at ~282 now has "version": 2
def test_version_1_record_upgrades_named_keys(monkeypatch):
    # version-1 record, every entry with target "1m17": 1m17_surf and pocket_surf under
    # "style_surface", x_ts_1 under "ts_bond:1-2", p_mates, p_m0300-1-1 and p_m02000000 under "style_lattice"
    rec = m.read_record(stub)
    assert rec["version"] == 2
    assert rec["owned"]["1m17_surf"]["command"] == "style_surface"
    assert rec["owned"]["pocket_surf"]["command"] == "style_surface@pocket"
    assert rec["owned"]["x_ts_1"]["command"] == "ts_bond:1-2@x"
    assert rec["owned"]["p_mates"]["command"] == "style_lattice@p"
    assert rec["owned"]["p_m0300-1-1"]["command"] == "style_lattice@p"
    assert rec["owned"]["p_m02000000"]["command"] == "style_lattice@p"
def test_unmatched_legacy_name_keeps_its_key(monkeypatch):
    # an owned "odd_name" under "style_surface" keeps "style_surface"

# tests/unit/test_styling_surfaces.py
def test_two_names_keep_two_surfaces(monkeypatch):
    m.style_surface("m"); m.style_surface("m", name="pocket")
    assert {"m_surf", "pocket_surf"} <= set(stub.objects)
    assert m.read_record(stub)["owned"]["pocket_surf"]["command"] == "style_surface@pocket"
    m.style_surface("m", scheme="plain")             # replaces only m_surf
    assert "pocket_surf" in stub.objects
    assert [n for n in stub.objects if n.startswith("_hp_st_")] == []
def test_name_equal_to_the_object_uses_the_plain_key(monkeypatch):
    m.style_surface("m", name="m"); m.style_surface("m")
    assert m.read_record(stub)["owned"]["m_surf"]["command"] == "style_surface"
def test_upgraded_record_reruns_by_name(monkeypatch):
    # a version-1 record with m_surf and pocket_surf under "style_surface", both objects present
    m.style_surface("m", name="pocket")   # replaces pocket_surf, leaves m_surf
    m.style_surface("m")                  # replaces m_surf, leaves pocket_surf
    assert {"m_surf", "pocket_surf"} <= set(stub.objects)
def test_upgraded_record_resets_cleanly(monkeypatch, capsys):
    # same version-1 record; style_reset deletes both and prints no "changed since" note
def test_reset_and_clear_delete_surfaces_under_every_key(monkeypatch):
    m.style_surface("m"); m.style_surface("m", name="pocket"); m.style_clear("m", quiet="1")
    assert "m_surf" not in stub.objects and "pocket_surf" not in stub.objects
    # repeat with style_reset

# tests/unit/test_styling_framing.py
def test_site_front_clip_clears_two_named_carved_surfaces(monkeypatch):
    # two carved surfaces of one object, the nearer one under name="pocket": the front plane
    # ends in front of the nearer surface's atoms within its cutoff, as for one surface today
```

- [ ] **Step 2: Run the tests and see them fail**

Run: `uv run --locked pytest -q tests/unit/test_styling_names.py tests/unit/test_styling_state.py tests/unit/test_styling_surfaces.py tests/unit/test_styling_framing.py`
Expected: FAIL. `output_key` and the upgrade don't exist yet, `carved_surface` returns one surface, and the `name=` reruns still replace.

- [ ] **Step 3: Implement**

Add `output_key`, `_LEGACY_OUTPUT` and `upgrade_record_keys`, set `RECORD_VERSION = 2`, and have `read_record` call the upgrade before it sets the version. `style_surface` passes `output_key("style_surface", target, name)` to `replace_outputs`. Change `carved_surface` to return the list, and have `_clear_carved_surfaces` loop over every entry in it. The existing test `test_surface_is_replaced_on_a_second_call` stays as written: both of its runs use no name.

- [ ] **Step 4: Run the tests and see them pass**

Run the Step 2 command, then `uv run --locked pytest -q`.
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/unit/test_styling_names.py tests/unit/test_styling_state.py tests/unit/test_styling_surfaces.py tests/unit/test_styling_framing.py
git commit -m "Key style_surface reruns by name= and upgrade version-1 records"
```

### Task 2: `style_esp` keyed by name

**Risk tier:** high — changes the owned-entry keys written to the session record

**Depends on:** Task 1

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py` (`style_esp` ~2821-2995)
- Modify: `BACKLOG.md` (remove "Tests for ESP carve and name switch")
- Test: `tests/unit/test_styling_surfaces.py`

**Interfaces:**
- Consumes: `output_key(command, target, base)` from Task 1.
- Produces: the ESP outputs are filed under `output_key("style_esp", target, name)`, and the ramp under `output_key(_ESP_RAMP, target, name)`. When `style_esp` claims or creates the surface `<base>_surf`, it uses `output_key("style_surface", target, name)`, the key Task 1 gives that surface. The old-ramp list (`old_ramps`) is limited to entries whose command equals this run's ramp key.

- [ ] **Step 1: Write the failing tests**

```python
def test_esp_on_two_names_keeps_two_ramps(monkeypatch):
    # source=map on a loaded map, range=5 without name, range=2 with name="pocket"
    assert {"m_esp_ramp", "pocket_esp_ramp"} <= set(stub.objects)
    assert ramp levels of m_esp_ramp == [-5.0, 0.0, 5.0]
    assert ramp levels of pocket_esp_ramp == [-2.0, 0.0, 2.0]
def test_esp_rerun_under_one_name_leaves_the_other(monkeypatch):
    # after the two runs above, rerun name="pocket" with range=3: m_esp_ramp keeps [-5, 0, 5]
def test_esp_colours_a_carved_surface_and_keeps_the_carve(monkeypatch):
    m.style_surface("m", carve="lig"); m.style_esp("m", source="map", map="pot")
    assert object setting surface_carve_selection of "m_surf" == "m_carve"
    assert "m_carve" in stub.objects
def test_esp_on_a_named_surface(monkeypatch):
    m.style_surface("m", name="pocket"); m.style_esp("m", source="map", map="pot", name="pocket")
    assert "pocket_esp_ramp" in stub.objects
    assert m.read_record(stub)["owned"]["pocket_surf"]["command"] == "style_surface@pocket"
def test_clear_deletes_esp_outputs_under_every_key(monkeypatch):
    # both runs above, then style_clear("m"): no m_/pocket_ esp or surf outputs,
    # no names starting with "_hp_st_"
```

- [ ] **Step 2: Run the tests and see them fail**

Run: `uv run --locked pytest -q tests/unit/test_styling_surfaces.py -k esp`
Expected: FAIL. The second ESP run replaces the first.

- [ ] **Step 3: Implement**

Pass the keyed commands to `claim`, to `replace_outputs` and to the owned ramp entry. Restrict `old_ramps` to the same key. Remove the backlog entry.

- [ ] **Step 4: Run the tests and see them pass**

Run: `uv run --locked pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/unit/test_styling_surfaces.py BACKLOG.md
git commit -m "Key style_esp outputs and ramps by name="
```

### Task 3: `ts_bond`, `ts_relabel` and `style_ts` keyed by name

**Risk tier:** high — changes owned-entry keys and `ts_pairs` metadata in the session record

**Depends on:** Task 1

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py` (`style_ts` ~3041-3135, `_ts_pair_name` ~3240, `ts_bond` ~3293-3383, `ts_relabel` ~3385-3415)
- Test: `tests/unit/test_styling_ts.py`

**Interfaces:**
- Consumes: `output_key` from Task 1.
- Produces: the pair key is `output_key(f"ts_bond:{low}-{high}", obj, name)`, the group key is `output_key(f"{_TS_GROUP}:{group}", obj, name)`, and the `style_ts` key is `output_key("style_ts", target, name)`. `ts_bond` deletes only the `ts_pairs` entry of the output it replaced. `ts_relabel` keeps a pair whose owned command is `f"ts_bond:{id1}-{id2}"` or starts with `f"ts_bond:{id1}-{id2}@"`.

- [ ] **Step 1: Write the failing tests**

```python
def test_one_pair_under_two_names_keeps_two_objects(monkeypatch):
    first = m.ts_bond(a1, a2); second = m.ts_bond(a1, a2, name="alt")
    assert first == "ts_ts_1" and second == "alt_ts_1"
    pairs = m.read_record(stub)["objects"]["ts"]["ts_pairs"]
    assert set(pairs) == {"ts_ts_1", "alt_ts_1"}
def test_rerun_under_one_name_replaces_only_its_pair(monkeypatch):
    # after both: ts_bond(a1, a2, kind="breaking") keeps alt_ts_1 and its ts_pairs entry
def test_relabel_relabels_named_pairs(monkeypatch):
    # after both runs, ts_relabel("ts") == 2 and both entries stay in ts_pairs
def test_style_ts_shells_under_two_names(monkeypatch):
    m.style_ts("ts", vdw_shell="1"); m.style_ts("ts", vdw_shell="1", name="alt")
    assert {"ts_vdw", "alt_vdw"} <= set(stub.objects)
    m.style_ts("ts", vdw_shell="0", name="alt")
    assert "ts_vdw" in stub.objects and "alt_vdw" not in stub.objects
```

(`ts` is the object `ts_stub` loads; `a1` and `a2` are the two atom selections the existing `ts_bond` tests use.)

- [ ] **Step 2: Run the tests and see them fail**

Run: `uv run --locked pytest -q tests/unit/test_styling_ts.py`
Expected: FAIL. The second name moves the pair instead of adding one.

- [ ] **Step 3: Implement** the keys above, in `_ts_pair_name`, `ts_bond`, `ts_relabel` and `style_ts`.

- [ ] **Step 4: Run the tests and see them pass**

Run: `uv run --locked pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/unit/test_styling_ts.py
git commit -m "Key ts_bond, ts_relabel and style_ts by name="
```

### Task 4: `style_lattice` keyed by name

**Risk tier:** high — changes the owned-entry keys written to the session record

**Depends on:** Task 1

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py` (`style_lattice` ~3466-3615)
- Test: `tests/unit/test_styling_lattice.py`

**Interfaces:**
- Consumes: `output_key` from Task 1; `upgrade_record_keys` from Task 1 (for the upgrade test).
- Produces: every lattice output is filed under `output_key("style_lattice", target, name)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_two_names_keep_two_lattices(monkeypatch):
    m.style_lattice("p"); m.style_lattice("p", name="alt")
    assert {"p_mates", "alt_mates"} <= set(stub.objects)
def test_rerun_under_one_name_replaces_only_its_mates(monkeypatch):
    # after both, style_lattice("p", mode="interface", name="alt"): p_mates and its members stay;
    # alt_iface_asu and alt_iface_mate exist; no "_hp_st_" names
def test_upgraded_named_lattice_reruns_by_name(monkeypatch):
    # version-1 record: p_mates, p_m0300-1-1, p_m02000000 under "style_lattice" with target "q",
    # plus q_mates and its members; style_lattice("q", name="p") replaces the p_ set and keeps q_mates
```

- [ ] **Step 2: Run the tests and see them fail**

Run: `uv run --locked pytest -q tests/unit/test_styling_lattice.py`
Expected: FAIL.

- [ ] **Step 3: Implement** the key in `style_lattice`'s `claim` and `replace_outputs` calls.

- [ ] **Step 4: Run the tests and see them pass**

Run: `uv run --locked pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/unit/test_styling_lattice.py
git commit -m "Key style_lattice by name="
```

### Task 5: Skills text, live test and Stage 1 verification

**Risk tier:** standard — skill text that changes a behaviour rule

**Depends on:** Task 2, Task 3, Task 4

**Files:**
- Modify: `skills/styling-surfaces/SKILL.md`, `skills/styling-core/SKILL.md`, `skills/styling-transition-states/SKILL.md`, `skills/styling-lattices/SKILL.md`
- Test: `tests/live/test_live_styling.py`

- [ ] **Step 1: Write the failing live test**

`test_two_named_surfaces_coexist_and_reset` with body `BODY_TWO_SURFACES`. Load 1M17, run `style_surface("1m17")` and `style_surface("1m17", carve="resn AQ4", name="pocket")`, and print JSON of `cmd.get_names("all")` before and after `style_reset(quiet="1")`. Assert that both `1m17_surf` and `pocket_surf` are present before the reset and absent after, and that `pocket_carve` is also gone after. (`AQ4` is the ligand `BODY_CARVE` already uses.)

- [ ] **Step 2: Run it outside the sandbox and see it pass**

Run: `uv run --locked pytest -m live -q tests/live/test_live_styling.py -k two_named`
Expected: PASS. Tasks 1 to 4 already implement the behaviour; this test pins it in real PyMOL. If it fails, the bug is in Tasks 1 to 4. Report it rather than patching around it here.

- [ ] **Step 3: Update the skills**

- `styling-surfaces`: replace the sentence that says an earlier surface is replaced and to use `create` for a second one. The new text says a rerun replaces only the outputs made under the same `name=`, and gives the example `style_surface 1m17` then `style_surface 1m17, name=pocket`, which leaves both. Add one sentence saying that a `style_esp` rerun under the same name replaces that name's map, ramp and isosurface.
- `styling-core`: one sentence with the rule, and one listing what stays shared between named runs (atom colours and radii, object settings, the unit cell, the enabled flag), where the last run wins.
- `styling-transition-states` and `styling-lattices`: one sentence each, saying a second set is drawn by passing another `name=`.

- [ ] **Step 4: Stage verification**

Run the four global checks and the live suite (Global Constraints).
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add skills/*/SKILL.md tests/live/test_live_styling.py
git commit -m "Document name-keyed reruns and test two surfaces live"
```

## Stage 2: Core correctness

### Task 6: Ownership with untokened atoms, and a `set_name` that raises after renaming

**Risk tier:** high — the ownership check decides what `style_reset` deletes

**Depends on:** Task 5

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py` (`is_owned` ~1138-1158; the `set_name` calls in `replace_outputs` ~1320-1350)
- Modify: `BACKLOG.md` (remove "Adding atoms to a styling output orphans it", "set_name that acts then raises escapes undo")
- Test: `tests/unit/test_styling_names.py`, `tests/unit/test_styling_lattice.py`

**Interfaces:**
- Produces: a molecule output is owned when `_owner_tokens(cmd, name) - {None, ""} == {marker["token"]}` and at least one atom carries the token. Atoms with no token are ignored.
- Produces: in `replace_outputs`, each rename is registered for undo before `set_name` is called: `backups[backup] = name` before renaming a previous output, and `finals.append(final)` before renaming a temporary. If `set_name` then raises, `undo()` already skips names that do not exist. It renames back a backup only if the backup exists, and deletes a final only if the final exists. So a rename that took effect before the error is undone, and one that did not take effect is ignored. Add no new helper.

- [ ] **Step 1: Write the failing tests**

```python
def test_h_add_on_a_surface_copy_keeps_it_owned(monkeypatch):
    m.style_surface("m"); stub.add_atoms("m_surf", 2)   # new atoms carry no p.hp_st_owner
    assert m.is_owned(stub, m.read_record(stub), "m_surf")
    m.style_reset(quiet="1"); assert "m_surf" not in stub.objects
def test_atoms_with_another_token_make_an_output_foreign(monkeypatch):
    # set one atom of m_surf to a different token: is_owned is False; style_reset leaves m_surf
def test_h_add_on_a_mate_keeps_it_owned(monkeypatch):           # test_styling_lattice.py
    # after style_lattice("p"), add untokened atoms to one mate: still owned, reset deletes it
def test_set_name_that_renames_then_raises_is_undone(monkeypatch):
    # stub.set_name renames, then raises on the first backup rename during a rerun
    with pytest.raises(m.CmdException): m.style_surface("m", scheme="plain")
    assert "m_surf" in stub.objects
    assert [n for n in stub.objects if n.startswith("_hp_st_")] == []
```

If `StubCmd` has no way to add atoms to an object, add `add_atoms(obj: str, n: int) -> None` to `tests/support/styling.py`, appending atoms with empty properties.

- [ ] **Step 2: Run the tests and see them fail**

Run: `uv run --locked pytest -q tests/unit/test_styling_names.py tests/unit/test_styling_lattice.py`
Expected: FAIL.

- [ ] **Step 3: Implement** the ownership rule and the register-before-rename order, then remove the two backlog entries.

- [ ] **Step 4: Run the tests and see them pass**

Run: `uv run --locked pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests BACKLOG.md
git commit -m "Keep outputs owned after h_add and undo a rename that raised"
```

### Task 7: What reset, clear and chains print

**Risk tier:** standard — user-visible messages across several commands

**Depends on:** Task 6

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py` (`Transaction._object` ~758-767, `delete_owned` ~1369-1398, `style_reset` ~1406-1442, `style_clear` ~1445-1475, `style_chains` ~2292-2325)
- Modify: `BACKLOG.md` (remove "style_clear reports restored with nothing to restore", "First-touch drop skips its note", "style_chains repeat warning ignores quiet", "Reset and clear do not name deleted outputs")
- Test: `tests/unit/test_styling_state.py`, `tests/unit/test_styling_scene.py`

**Interfaces:**
- Produces: `delete_owned` returns `tuple[list[str], list[str]]`, the notes and the names it deleted. Update its callers.
- Produces, as exact printed text:
  - `style_clear: nothing recorded for <obj>` when there is no record entry and no owned output.
  - `style_clear: restored <obj>` only when an object record was restored.
  - `deleted: <a>, <b>` after the summary line, for `style_clear` and `style_reset`, in the order deleted, left out when nothing was deleted.
  - `restored: <a>, <b>` after `style_reset`'s summary line, listing the objects present whose records were restored, left out when empty.
  - All of these are suppressed by `quiet=1`. Notes are always printed, as today.
- Produces: `Transaction._object` registers the `_drop_replaced` notes with `self.on_commit`, so they print only when the transaction commits.
- Produces: `style_chains` prints its repeated-palette warning only when `quiet` is 0.

- [ ] **Step 1: Write the failing tests**

```python
def test_clear_with_only_outputs_names_them_and_restores_nothing(monkeypatch, capsys):
    m.style_surface("m"); rec = m.read_record(stub); rec["objects"].pop("m", None); m.write_record(stub, rec)
    m.style_clear("m")
    out = capsys.readouterr().out
    assert "style_clear: restored m" not in out and "deleted: m_surf" in out
def test_clear_with_nothing_names_the_object(monkeypatch, capsys):
    m.style_clear("zzz"); assert capsys.readouterr().out == "style_clear: nothing recorded for zzz\n"
def test_reset_lists_restored_and_deleted(monkeypatch, capsys):
    m.style_chains("m", quiet="1"); m.style_surface("m"); m.style_reset()
    lines = capsys.readouterr().out.splitlines()
    assert "restored: m" in lines and "deleted: m_surf" in lines
def test_quiet_reset_prints_no_lists(monkeypatch, capsys):
    # same setup, style_reset(quiet="1"): no line starts with "restored:" or "deleted:"
def test_first_touch_drop_prints_its_note(monkeypatch, capsys):
    # m_surf replaced by a user object of the same name (token removed), then a command that
    # sets an object setting on m_surf: output contains "m_surf: changed since styling created it, left in place"
def test_chains_repeat_warning_respects_quiet(monkeypatch, capsys):     # test_styling_scene.py
    # an object with more chains than the palette: style_chains(obj, quiet="1") prints nothing
```

- [ ] **Step 2: Run the tests and see them fail**

Run: `uv run --locked pytest -q tests/unit/test_styling_state.py tests/unit/test_styling_scene.py`
Expected: FAIL.

- [ ] **Step 3: Implement** the messages, then remove the four backlog entries. Update any existing test that asserts the old `style_clear: nothing recorded` text.

- [ ] **Step 4: Run the tests and see them pass**

Run: `uv run --locked pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests BACKLOG.md
git commit -m "Name restored and deleted objects in reset and clear output"
```

### Task 8: `parse_switch` bools, alpha-weighted blur, and the 1HSG coverage test

**Risk tier:** standard — changes the rendered blur output

**Depends on:** Task 6

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py` (`parse_switch` ~294-305; `style_blur` averaging ~2166-2175)
- Modify: `BACKLOG.md` (remove "parse_switch rejects Python bools", "Focal blur averages alpha as a colour channel", "1HSG coverage live assertion is close to its limit")
- Test: `tests/unit/test_styling_colours.py`, `tests/live/test_live_styling.py`

**Interfaces:**
- Produces: `parse_switch(value: object, name: str) -> bool` accepts `True` and `False` as well as `0`, `1`, `"0"` and `"1"`. Check for `bool` before `str()`, since `str(True)` is `"True"`.
- Produces: `average_rgba(np: Any, stack: Any) -> Any`, a module-level function. It takes the numpy module and an `(n, h, w, 4)` float array, and returns the `(h, w, 4)` uint8 image. Colour is `sum(rgb * a) / sum(a)` per pixel, with 0 where `sum(a) == 0`, and alpha is `mean(a)`, both rounded with `np.rint`. `style_blur` stacks its frames and calls it. numpy is passed in because the test environment has no numpy.

- [ ] **Step 1: Write the failing tests**

```python
def test_parse_switch_accepts_bools():                       # test_styling_colours.py
    m = load_script()
    assert m.parse_switch(True, "x") is True and m.parse_switch(False, "x") is False
```

Add a live test, `test_average_rgba_weights_colour_by_alpha`. Its body imports numpy inside PyMOL and builds two 1x2 frames:
- Pixel 0 is red at alpha 255 in frame 1 and black at alpha 0 in frame 2.
- Pixel 1 is transparent (alpha 0) in both frames.

Assert that pixel 0 comes out as `[255, 0, 0, 128]` (alpha is `rint(127.5)`, which is 128) and pixel 1 as `[0, 0, 0, 0]`.

Rewrite the 1HSG assertion at `tests/live/test_live_styling.py:575-577` so the body also returns `result["covered"]`. Assert `r["complex_transparency"] == (0.35 if r["covered"] > 0.30 else 0.0)` instead of a fixed `0.35`.

- [ ] **Step 2: Run the tests and see them fail**

Run: `uv run --locked pytest -q tests/unit/test_styling_colours.py`, then outside the sandbox `uv run --locked pytest -m live -q tests/live/test_live_styling.py -k "average_rgba or reframe"`
Expected: the unit test and the `average_rgba` live test FAIL. The rewritten coverage test passes.

- [ ] **Step 3: Implement** `parse_switch` and `average_rgba`, then remove the three backlog entries.

- [ ] **Step 4: Run the tests and see them pass**

Run the Step 2 commands, then `uv run --locked pytest -q`.
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests BACKLOG.md
git commit -m "Accept bool switches and weight blur colour by alpha"
```

### Task 9: Test-only backlog entries for the core, and Stage 2 verification

**Risk tier:** low — tests and test support only, no change to shipped code

**Depends on:** Task 7, Task 8

**Files:**
- Modify: `tests/support/styling.py` (`_ATOM_FILTER` ~91 and its use ~220)
- Test: `tests/unit/test_styling_colours.py`, `tests/unit/test_styling_state.py`, `tests/unit/test_styling_framing.py`, `tests/unit/test_styling_complex.py`, `tests/unit/test_styling_ts.py`
- Modify: `BACKLOG.md` (remove the nine entries named below)

- [ ] **Step 1: Add or fix the tests, one per entry**

- "Tests for parse_number ranges and parse_choice casing": `test_parse_number_inside_range` asserts `parse_number("0.5", "x", 0, 1) == 0.5` and that both bounds, 0 and 1, are accepted. `test_parse_choice_ignores_case` asserts `parse_choice("YRB", "scheme", ("yrb", "plain")) == "yrb"`.
- "Transaction rollback test covers four methods": one parametrized test, `test_every_recording_method_rolls_back`, with one case per recording method of `Transaction`: `set_global`, `set_object`, `unset_object`, `set_atoms`, `set_bonds`, `save_atoms`, `set_enabled`, `save_cell`, `show_cell` and `record_bond`. Each case raises inside the `with` block and asserts that the stub's state equals what it was before.
- "Baseline tests for colour space and background": `test_reset_restores_space_and_background` sets `space` to `cmyk` and `bg_color` to `black` on the stub, runs `style_scene()` and then `style_reset(quiet="1")`, and asserts both are back.
- "StubCmd atom filter handles one filter": make `_ATOM_FILTER` handling accept any number of trailing `and chain X` and `and elem Y` clauses, combined with and. `test_stub_combines_two_filters` asserts `stub.count_atoms("m and chain A and elem C")` counts only chain A carbons.
- "rotate_xy test is partly circular": in `test_rotate_xy_matches_the_turn_convention`, replace the expectation computed by the code with hand-worked values: `rotate_xy([(1, 0, 0)], 0, 90)` is `(0, 0, -1)` and `rotate_xy([(0, 1, 0)], 90, 0)` is `(0, 0, 1)`, to 1e-9. First confirm the sign convention against the current implementation, and keep the convention the existing test asserts.
- "\_\_class\_\_() hack in the complex tests": replace `stub.atoms[0]["p"].__class__()` at `tests/unit/test_styling_complex.py:169` with `AtomProperties()` imported from `tests/support/styling.py`.
- "Tests for note_on_screen owners and style_grid chains=1": `test_note_on_screen_replaces_an_owner` calls `note_on_screen(rec, ["a"], "o")`, then `note_on_screen(rec, ["b"], "o")`, and asserts that `"o"` maps only to `["b"]`. `test_grid_with_chains_colours_by_chain` runs `style_grid("m n", chains="1")` and asserts each object's chain A carbons get the first Light colour.
- "Palette-order fixture with a ligand-only chain": `test_ligand_only_chain_takes_no_palette_slot` uses an object with chains A (protein), L (ligand only) and B (protein). It asserts `style_chains` gives A the first Light colour and B the second. If the current code gives L a slot, stop and report it as a plan conflict instead of changing the test to match.
- "Namespace guard does not compare shared values": in `tests/unit/test_styling_ts.py:~100-106`, also assert that `styling.Vec == interactions.Vec` and `styling._PROBE_VALUES == interactions._PROBE_VALUES`.

- [ ] **Step 2: Run the tests**

Run: `uv run --locked pytest -q tests/unit`
Expected: all pass. A test that fails has found a bug: report it, and do not change shipped code in this task.

- [ ] **Step 3: Remove the nine entries from `BACKLOG.md`**

- [ ] **Step 4: Stage verification**

Run the four global checks and the live suite.
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add tests BACKLOG.md
git commit -m "Add the missing core styling tests"
```

## Stage 3: Surfaces and ESP

### Task 10: APBS map choice, bounded wait and faster process tests

**Risk tier:** standard — subprocess handling

**Depends on:** Task 5

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py` (the drain at ~2736-2749, `run_apbs` ~2783-2813)
- Modify: `BACKLOG.md` (remove "run_apbs takes the first .dx file", "Unbounded wait after the APBS output drain", "Wall-clock APBS tests")
- Test: `tests/unit/test_styling_surfaces.py`

**Interfaces:**
- Produces: `apbs_map_path(apbs_input: Path) -> Path`. It reads the first line of the input matching `^\s*write\s+pot\s+dx\s+(\S+)` (case-insensitive) and returns `apbs_input.parent / f"{stem}.dx"`. `run_apbs` returns that path, or raises `CmdException("style_esp: apbs wrote no map at <path>")` when the file is missing. If no line matches, it raises `CmdException("style_esp: no 'write pot dx' line in <input>")`.
- Produces: `_stop_tool(name: str, proc: subprocess.Popen[str]) -> tuple[str, str]`, which gains the tool's name; update both call sites in `_run_tool`. The `proc.wait()` after closing the pipes becomes `proc.wait(timeout=_DRAIN_SECONDS)`. On `subprocess.TimeoutExpired` it appends `f"{name}: process {proc.pid} could not be reaped"` to the stderr text it returns, and does not raise.

- [ ] **Step 1: Write the failing tests**

```python
def test_apbs_map_path_reads_the_write_line(tmp_path):
    (tmp_path / "esp.in").write_text("elec\n  write pot dx esp_pot\nend\n")
    (tmp_path / "aaa.dx").write_text(""); (tmp_path / "esp_pot.dx").write_text("")
    assert m.apbs_map_path(tmp_path / "esp.in") == tmp_path / "esp_pot.dx"
def test_apbs_map_path_without_a_write_line(tmp_path):
    # raises CmdException matching "no 'write pot dx' line"
def test_run_apbs_returns_the_named_map(monkeypatch, tmp_path):
    # find_tool returns a path; _run_tool is monkeypatched so the "pdb2pqr30" call writes esp.in
    # with "write pot dx esp_pot" and the "apbs" call writes aaa.dx and esp_pot.dx
    assert m.run_apbs(stub, "m", tmp_path) == tmp_path / "esp_pot.dx"
def test_run_apbs_reports_a_missing_named_map(monkeypatch, tmp_path):
    # same, but apbs writes only aaa.dx: raises CmdException matching "apbs wrote no map at .*esp_pot.dx"
def test_unreapable_process_is_reported_not_waited_on(monkeypatch):
    # a FakePopen whose communicate raises TimeoutExpired and whose wait(timeout=...) raises
    # TimeoutExpired: _stop_tool("pdb2pqr30", proc) returns, its stderr contains
    # "pdb2pqr30: process <pid> could not be reaped", and wait was called with timeout=_DRAIN_SECONDS
```

Replace the three tests that drive real sleeping subprocesses, `test_apbs_timeout_reports_the_last_twenty_lines`, `test_apbs_timeout_stops_the_processes_the_tool_started` and `test_apbs_timeout_after_the_tool_exits_with_a_detached_child_holding_its_pipes`, with tests on a `FakePopen` class defined in the test file. Monkeypatch `subprocess.Popen` in the script's module with it. `FakePopen` records its constructor arguments. Its `communicate(timeout=...)` follows a script per test (raise `subprocess.TimeoutExpired` carrying partial output, or return output), and it records `kill`, `wait` and pipe `close` calls. `os.killpg` is monkeypatched to record its arguments. None of these tests sleeps, starts a process or measures elapsed time. They assert the same outcomes as the tests they replace:
- `test_apbs_timeout_reports_the_last_twenty_lines`: the header `style_esp: pdb2pqr30 timed out`, the last 20 output lines, the objects and record unchanged, and the work directory removed.
- `test_apbs_timeout_kills_the_tool_group`: `Popen` was called with `start_new_session=True`, and `os.killpg` was called with `(proc.pid, signal.SIGKILL)`.
- `test_apbs_drain_gives_up_on_held_pipes`: the second `communicate` raises `TimeoutExpired`, both pipes are closed, the timeout message still wins, and it holds with `killpg` and `kill` raising `ProcessLookupError` too (the existing `kills-raise` parametrization).

`test_apbs_nonzero_exit_reports_the_last_twenty_lines` uses a fast real tool and no sleep, so it stays as it is.

- [ ] **Step 2: Run the tests and see them fail**

Run: `uv run --locked pytest -q tests/unit/test_styling_surfaces.py --durations=10`
Expected: the new tests for the map path, the missing map and the reap FAIL.

- [ ] **Step 3: Implement**, then remove the three backlog entries.

- [ ] **Step 4: Run the tests and see them pass**

Run the Step 2 command. Expected: all pass. `grep -n "time.sleep\|time.monotonic" tests/unit/test_styling_surfaces.py` prints nothing.

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/unit/test_styling_surfaces.py BACKLOG.md
git commit -m "Read the APBS map name from its input and bound the reap"
```

### Task 11: ESP units, ramp enabled flag, commit guard and test markers, with Stage 3 verification

**Risk tier:** standard — rollback behaviour of the ramp

**Depends on:** Task 10

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py` (`style_esp` units ~2873, `restore_ramp` ~2933-2942, the commit callback that deletes old ramps)
- Modify: `BACKLOG.md` (remove "style_esp prints au for source=map", "restore_ramp always disables the ramp", "Unguarded on_commit ramp delete", "Live APBS test timeout above pytest's default", "Borrowed-map assertion is narrow")
- Test: `tests/unit/test_styling_surfaces.py`, `tests/live/test_live_styling.py`

**Interfaces:**
- Produces: for `source=map`, the range is printed as `±<range> (map units)`. For `source=apbs` it keeps `kT/e`. Every other part of the line stays as it is.
- Produces: `restore_ramp` records whether the ramp was enabled (`ramp_name in cmd.get_names("public_objects", enabled_only=1)`, or the stub's equivalent) before the change, and restores that state.
- Produces: the old-ramp delete in the commit callback catches `Exception` and prints `f"{name}: old ramp not deleted ({error})"` through `_print_lines`.

- [ ] **Step 1: Write the failing tests**

```python
def test_map_source_prints_map_units(monkeypatch, capsys):
    m.style_esp("m", source="map", map="pot", range="2")
    out = capsys.readouterr().out
    assert "(map units)" in out and " au" not in out
def test_restore_keeps_an_enabled_ramp_enabled(monkeypatch):
    # first run, user enables m_esp_ramp, a rerun fails after replace_outputs: m_esp_ramp is enabled again
def test_failed_old_ramp_delete_is_a_note(monkeypatch, capsys):
    # stub.delete raises for the old ramp during commit: the command returns, output has "old ramp not deleted"
```

Widen `test_borrowed_maps_are_untouched_through_rerun_and_reset`. After each run and after `style_reset`, assert that the borrowed map still exists with the same type (`object:map`) and extent, and that its name is not in `read_record(stub)["owned"]`. Add `@pytest.mark.timeout(660)` to the two live tests that call `probe(..., timeout=600)` (~864 and ~936).

- [ ] **Step 2: Run the tests and see them fail**

Run: `uv run --locked pytest -q tests/unit/test_styling_surfaces.py`
Expected: the three new tests FAIL.

- [ ] **Step 3: Implement**, then remove the five backlog entries.

- [ ] **Step 4: Stage verification**

Run the four global checks and the live suite.
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests BACKLOG.md
git commit -m "Label map units, keep the ramp's enabled state and guard its delete"
```

## Stage 4: Transition states and lattices

### Task 12: `ts_relabel` skips deleted atoms; TS tests

**Risk tier:** high — `ts_relabel` writes `ts_pairs` metadata in the session record

**Depends on:** Task 5

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py` (`ts_relabel` ~3385-3415)
- Modify: `BACKLOG.md` (remove "ts_relabel raises for a deleted atom", "style_clear test for the vdw restore", "Live test for a non-single bond after clear and reset", "Live label test checks only length and z", "Test that the shell keeps every hydrogen")
- Test: `tests/unit/test_styling_ts.py`, `tests/live/test_live_styling.py`

**Interfaces:**
- Produces: in `ts_relabel`, a pair whose atom id is missing (`count_atoms(f"({target}) and id {i}") == 0`) is skipped. It prints `ts_relabel: <pair> skipped, atom <id> no longer exists`, is deleted from `ts_pairs` inside the transaction (as a pair whose object is gone already is), and is not counted. The docstring's `:raises` line drops "or a pair's atom is gone".

- [ ] **Step 1: Write the failing tests**

```python
def test_relabel_skips_a_pair_with_a_deleted_atom(monkeypatch, capsys):
    # two pairs; delete one atom of the first: ts_relabel returns 1, output names the skipped pair,
    # and only the second pair is left in ts_pairs
def test_relabel_with_only_deleted_atoms_returns_zero(monkeypatch):
    # one pair, both atoms deleted: returns 0, nothing raised, and the object's ts_pairs is empty
def test_relabel_rolls_back_when_a_later_pair_fails(monkeypatch):
    # second pair's set raises: first pair's label_position is back to its earlier value
def test_clear_restores_vdw_changed_by_style_ts(monkeypatch):
    # record every atom's vdw, style_ts, style_clear: every vdw equal to before
def test_shell_keeps_every_hydrogen_with_key_hydrogens(monkeypatch):
    # style_ts(obj, hydrogens="key", keep=<one H>, vdw_shell="1"): every hydrogen of obj is in ts_vdw
```

Add two live tests:
- `test_ts_bond_restores_a_double_bond_after_clear_and_reset`: XYZ files carry no bond orders, so the body makes one. Load `da_ts.xyz`, take the first carbon-carbon bond from `cmd.get_model(...).bond`, and set its order to 2 with `cmd.unbond` then `cmd.bond(a1, a2, 2)`. Assert the order reads 2 before going on. Then run `ts_bond` on those two atoms, `style_clear`, and assert the bond is back with order 2. Repeat with `style_reset` in place of `style_clear`.
- `test_label_text_and_offset`: extend the existing label test so it also asserts the label text equals the distance formatted to two decimals, and that the label position is not on the bond axis (the perpendicular offset is greater than 0.1 Å).

- [ ] **Step 2: Run the tests and see them fail**

Run: `uv run --locked pytest -q tests/unit/test_styling_ts.py`
Expected: the deleted-atom tests FAIL.

- [ ] **Step 3: Implement**, then remove the five backlog entries.

- [ ] **Step 4: Run the tests and see them pass**

Run: `uv run --locked pytest -q`, then outside the sandbox `uv run --locked pytest -m live -q -k "ts_ or label"`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests BACKLOG.md
git commit -m "Skip deleted atoms in ts_relabel and add the missing TS tests"
```

### Task 13: Lattice tests, and Stage 4 verification

**Risk tier:** low — tests only

**Depends on:** Task 12

**Files:**
- Test: `tests/unit/test_styling_lattice.py`
- Modify: `BACKLOG.md` (remove "Lattice rerun and rollback tests", "Lattice cell rollback and style_clear tests", "Cutaway-then-interface test starts from interface", "Test the lattice mate tie rule")

- [ ] **Step 1: Add the tests**

```python
def test_interface_then_cutaway_rerun(monkeypatch):
    # interface run, then cutaway on the same name: iface selections gone, mates present, cell shown
def test_rollback_restores_a_disabled_asu(monkeypatch):
    # ASU disabled before; a failure after symexp: ASU disabled again
def test_rollback_restores_a_shown_cell(monkeypatch):
    # cell shown before; failure after symexp: cell shown, owned list unchanged
def test_clear_restores_the_cell(monkeypatch):
    # cell hidden before; cutaway shows it; style_clear hides it again
def test_mate_ties_go_to_the_first_name(monkeypatch):
    # two mates with equal polymer counts: the interface mate is the one first in sorted name order
```

Rewrite `test_cutaway_then_interface_ends_with_the_cell_hidden` so it starts from a fresh cutaway run, then runs interface and asserts the cell is hidden.

- [ ] **Step 2: Run the tests**

Run: `uv run --locked pytest -q tests/unit/test_styling_lattice.py`
Expected: all pass. A failure is a bug to report: do not change shipped code in this task.

- [ ] **Step 3: Remove the four entries from `BACKLOG.md`**

- [ ] **Step 4: Stage verification**

Run the four global checks and the live suite.
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add tests/unit/test_styling_lattice.py BACKLOG.md
git commit -m "Add the missing lattice tests"
```

## Stage 5: Interactions

### Task 14: Interactions backlog, and Stage 5 verification

**Risk tier:** high — the table writer's identity check guards against writing to a swapped path

**Depends on:** none

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py` (`_write_in_place` ~3680-3720, `_write_table` ~3758-3780)
- Modify: `BACKLOG.md` (remove "Pin that interactions_clear accepts reserved words", "Clearer message for a FIFO swapped in before an in-place write", "lstat the resolved out target", "Prefix tests for ring, charged-group and amide labels", "A FIFO destination swapped for another readerless FIFO blocks")
- Test: `tests/unit/test_interactions_adapter.py`

**Interfaces:**
- Produces: in `_write_in_place`, an `OSError` with `errno.ENXIO` from the non-blocking `os.open` is re-raised as `OSError(errno.ENXIO, "destination changed before writing")`.
- Produces: `_write_table` classifies the resolved target with `os.lstat(target)` instead of `target.stat()`.

- [ ] **Step 1: Write the failing tests**

```python
def test_interactions_clear_accepts_all(monkeypatch):
    # interactions_clear("all") does not raise and prints the usual nothing-to-clear line
# extend test_in_place_refuses_a_readerless_fifo_swapped_in_after_classification:
    assert "destination changed before writing" in str(outcome[0])
def test_write_table_classifies_with_lstat(monkeypatch, tmp_path):
    # monkeypatch os.lstat to record its argument: _write_table calls it with the resolved target
def test_prefixes_on_ring_charged_group_and_amide_labels(...):
    # two objects in one table: ring, charged-group and amide labels start with "<object>:"
```

For the prefix test, copy the setup of the existing object-prefix test for atom labels in `test_interactions_adapter.py` (search for `_object_prefix`).

- [ ] **Step 2: Run the tests and see them fail**

Run: `uv run --locked pytest -q tests/unit/test_interactions_adapter.py`
Expected: the FIFO message and lstat tests FAIL. The reserved-word and prefix tests may already pass, since they pin current behaviour.

- [ ] **Step 3: Implement**, then remove the five backlog entries. The FIFO entry is closed by the decision record committed with the spec.

- [ ] **Step 4: Stage verification**

Run the four global checks.
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add skills/highlighting-interactions/scripts/pymol_interactions.py tests/unit/test_interactions_adapter.py BACKLOG.md
git commit -m "Clarify the swapped-FIFO message and lstat the table target"
```

## Stage 6: Performance

### Task 15: Benchmark bond settings and the copy scan

**Risk tier:** standard — new script

**Depends on:** Task 5

**Files:**
- Create: `tests/perf/bench_styling.py`

**Interfaces:**
- Produces: running `pymol -cqk tests/perf/bench_styling.py` from the repository root prints exactly two lines, `set_bonds: median <s> s over 5 runs (<n> bonds)` and `copied_atom_records: median <s> s over 5 runs (200 copies)`, with `<s>` to three decimals.

Assumption: both medians are at most 1.0 s. This task validates it, before Task 16.

- [ ] **Step 1: Write the script**

The script loads `skills/styling-core/scripts/pymol_styling.py` with `cmd.run`. Each measurement makes one warm-up run, then five runs timed with `time.perf_counter`, and reports `statistics.median`.
- `set_bonds`: `cmd.load("tests/data/5t35.cif.gz", "big")`, then time `with Transaction(cmd) as tx: tx.set_bonds("stick_radius", 0.15, "big and polymer")` followed by `style_reset(quiet="1")`. Count bonds with `len(cmd.get_model("big and polymer").bond)`.
- `copied_atom_records`: `cmd.load("tests/data/1ubq.cif.gz", "u")`, `style_chains("u", quiet="1")`, then 200 times `cmd.create(f"c{i}", "u")`. Time `copied_atom_records(cmd, read_record(cmd))` alone.

Name the file without a `test_` prefix so pytest does not collect it.

- [ ] **Step 2: Run it outside the sandbox**

Run: `/Users/johnss51/Applications/PyMOL.app/Contents/bin/pymol -cqk tests/perf/bench_styling.py`
Expected: the two lines.

- [ ] **Step 3: Decide**

- If both medians are at most 1.000 s, remove "Batch bond-level settings" and "copied_atom_records scans every molecule" from `BACKLOG.md`. In the commit message body, include the script's two output lines and the words "no fix needed". Task 16 then has nothing to do.
- If either median is over 1.000 s, keep its entry. Name it in the commit message body, with the output lines, so Task 16 picks it up.

- [ ] **Step 4: Commit**

```bash
git add tests/perf/bench_styling.py BACKLOG.md
git commit -m "Benchmark bond settings and the copy scan"   # body: the two output lines and the decision
```

### Task 16: Fix each slow measurement, and Stage 6 verification

**Risk tier:** high — `set_bonds` recording is part of rollback

**Depends on:** Task 15, Task 9

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py` (`Transaction.set_bonds` ~843 and the bond helpers ~607-640; `copied_atom_records` ~977)
- Modify: `BACKLOG.md`
- Test: `tests/unit/test_styling_state.py`

Read Task 15's commit message first (`git log -1 --format=%B -- tests/perf/bench_styling.py`). If it says "no fix needed", run the Stage verification step, commit nothing, and report DONE with "no fix needed". Otherwise, fix every measurement it names as over 1.0 s. That is one or both of the two items below, each with its own test.

**Interfaces:**
- Produces, when `set_bonds` was slow: `Transaction.set_bonds` reads the current value of every bond in the selection once. If all of them hold the same original value, it records that value once, applies the new value with one `set_bond(name, value, selection, selection)`, and restores with one call on rollback. If the originals differ, recording and restoring stay per bond, as today, and only the apply step uses the single call (the new value is uniform). `set_bond` with the selection given twice reaches only bonds with both atoms in the selection, which are the bonds the per-bond loop reaches today.
- Produces, when `copied_atom_records` was slow: it skips objects that have no atom with a `p.hp_st_` property, checked with one `iterate` per object over the property names already used in `copied_atom_records`, and stops at the first hit.

- [ ] **Step 1: Write the failing test for each slow item**

```python
def test_uniform_set_bonds_uses_one_call(monkeypatch):           # set_bonds slow
    # stub with 50 bonds all at the default: count stub.set_bond calls inside tx.set_bonds == 1;
    # after a rollback every bond reads its original value
def test_mixed_set_bonds_restores_each_bond(monkeypatch):         # set_bonds slow
    # 10 bonds, half at 0.2 and half at default, then a rollback: each bond reads its own original
def test_copy_scan_skips_unstyled_objects(monkeypatch):           # copied_atom_records slow
    # 10 plain objects and 1 styled copy: the result names only the copy, and the per-object
    # property read runs on the copy and stops early on each plain object
```

- [ ] **Step 2: Run them and see them fail**

Run: `uv run --locked pytest -q tests/unit/test_styling_state.py`

- [ ] **Step 3: Implement**, rerun the benchmark, and confirm each fixed median is now at most 1.0 s. Remove each fixed entry from `BACKLOG.md`.

- [ ] **Step 4: Stage verification**

Run the four global checks, the live suite, and the benchmark.
Expected: all pass, and both medians are at most 1.0 s.

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/unit/test_styling_state.py BACKLOG.md
git commit -m "Speed up the styling operations the benchmark found slow"   # body: before and after benchmark lines
```

## Stage 7: Release

### Task 17: Version 0.6.0, README and final checks

**Risk tier:** low — version bump and documentation

**Depends on:** Task 11, Task 13, Task 14, Task 16

**Files:**
- Modify: files `vrzn` changes (`pyproject.toml`, `src/pymol_hyperpowers/plugin.py`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`), `uv.lock`, `README.md`

- [ ] **Step 1: Bump the version**

Run: `vrzn bump minor -y` (or `/Users/johnss51/Applications/micromamba/envs/main/bin/vrzn bump minor -y` when `vrzn` is not on `PATH`), then `uv lock --offline`.
Expected: every version string reads 0.6.0, including `uv.lock`'s entry for the project.

- [ ] **Step 2: Update the README**

In the "The styling skills" section, add one sentence: a rerun under a different `name=` keeps the earlier output, so one object can carry two surfaces.

- [ ] **Step 3: Check the backlog**

Run: `grep -q '^# 2026-12-1[79]' BACKLOG.md && echo "entries left" || echo "backlog clear"`
Expected: `backlog clear`. Anything still listed is a missed entry: report it.

- [ ] **Step 4: Final verification**

Run the four global checks and the live suite.
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add -u
git commit -m "Release 0.6.0"
```
