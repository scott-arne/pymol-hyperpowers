# Interactions Backlog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use hyperpowers:subagent-driven-development (recommended) or hyperpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. A correction added during execution that alters one of the spec's decisions names it: `Correction (<date>), decision <N> (<title>):`.

**Spec:** docs/hyperpowers/specs/2026-12-16-interactions-backlog-design.md

**Goal:** Clear every item in `BACKLOG.md`: the registry test race, nine classifier rules, atomic re-runs, undoable backbone overrides with `interactions_clear`, tables that spill to a file, and the listed tidying and test gaps.

**Architecture:** All classifier work lands in the single script `skills/highlighting-interactions/scripts/pymol_interactions.py`, with unit tests against a stub `cmd` and live tests in headless PyMOL. Three PyMOL behaviours the adapter relies on are pinned first by live tests (Task 5), each behind a small helper in the script, before the tasks that use them. Every rule this plan changes also gets a dated correction in the interactions spec (`docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md`), written `Correction (2026-12-16, backlog): ...`.

**Tech Stack:** Python 3.10 standard library, PyMOL 3.x `cmd` API, pytest (`-m live` for headless PyMOL), ruff, mypy, uv.

## Global Constraints

- The classifier script stays a single stdlib-only file that runs on Python 3.10.
- `src/pymol_hyperpowers/` does not change.
- Python code passes `uv run ruff format --check`, `uv run ruff check` and `uv run mypy` on the files it touches.
- Docstrings are reStructuredText. No emojis anywhere.
- Live tests start their own headless PyMOL processes; nothing touches a PyMOL session the user has open.
- Unit tests: `uv run pytest tests/unit -q`. Live tests: `uv run pytest -m live -q` (unsandboxed shell).
- Every rule change adds `Correction (2026-12-16, backlog): ...` at the rule's place in `docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md`.
- **Merge-expected files:** `skills/highlighting-interactions/scripts/pymol_interactions.py`, `docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md`, `skills/highlighting-interactions/criteria.md`

## Review Focus

1. `interactions_clear` when a user object with a reserved name (`interactions_hbond`) sits outside the group: the object survives. Test in Task 7.
2. `interactions_clear` after a manual `delete interactions`: the record still exists, the atoms are restored, and the line says there was no group. Exact text and test in Task 7.
3. `out` naming a directory or a path in a missing directory: the write-failure path runs (warning plus table, or `CmdException` under `quiet=1`). Test in Task 8.
4. `PYMOL_HP_MAX_OUTPUT_CHARS` changed after the script was loaded: the budget is read at each call, not at import. Test in Task 8.
5. Two output names whose rows share a backbone atom, run in either order and cleared in either order: the atom stays 0 until the last name is cleared. Unit test in Task 7, live in Task 9.

## Grounding

- Hydrogen-count unit tests: `tests/unit/test_interactions_hydrogens.py:95-140` (`_group_counts`, parametrized carboxylate and amidinium cases through `hydrogen_count`).
- Test structures: `tests/support/interactions.py:19-75` (`load_script`, `atom`, `bond`).
- Stub `cmd` for adapter tests: `tests/unit/test_interactions_adapter.py:13-120` (`StubCmd` records `calls`, answers `get_names`, `get_type`, `get_session`).
- Adapter error handling: `skills/highlighting-interactions/scripts/pymol_interactions.py:2545-2575` (`validate_name` raises `CmdException` with the offending name).
- Drawing and rerun: `skills/highlighting-interactions/scripts/pymol_interactions.py:2680-2760` (`_release_foreign_members`, `draw`).
- Backbone overrides: `skills/highlighting-interactions/scripts/pymol_interactions.py:2774-2830` (`_override_selection`, `apply_backbone_overrides`).
- Live tests: `tests/live/test_live_interactions.py:30-110` (`prep`, `group_of`, `probe` running a body in headless PyMOL and returning what it passed to `emit`; the 1HSG fixture reads `s.cartoon_side_chain_helper` per atom).
- Registry fork test: `tests/unit/test_plugin_registry.py:369-406` (`FORK_UNDER_310` run under Python 3.10).
- H-bond merge: `skills/highlighting-interactions/scripts/pymol_interactions.py:1268-1327` (`_merge_directions`, `detect_hbond`).
- Metal donor typing: `skills/highlighting-interactions/scripts/pymol_interactions.py:1581-1615` (`donor_type`).
- Charged groups: `skills/highlighting-interactions/scripts/pymol_interactions.py:324-358` (`_resonance_group_count`, `_implicit_count`).
- Naming: private helpers `_lower_snake`, public detectors and adapter entry points without underscore, constants `_UPPER` (`_OVERRIDE_GRADES`, `_METAL_UNGRADED_MAX`).

---

## Stage 1: Registry test race

### Task 1: Synchronise the fork test

**Risk tier:** high — changes synchronisation around a forked process and a record lock (test-only; the plugin is not touched)

**Depends on:** none

**Files:**
- Modify: `tests/unit/test_plugin_registry.py:369-406`

**Mirror:** `tests/unit/test_plugin_registry.py:369-394`, the existing `os.pipe()` handshake that keeps the child alive.

- [ ] **Step 1: Show the race.** Run `uv run pytest tests/unit/test_plugin_registry.py::test_a_forked_child_does_not_keep_the_records_lock_after_the_session_releases_it -q --count 20` if `pytest-repeat` is installed, otherwise a shell loop of 20 runs with exit status checked each time; record how many fail.
- [ ] **Step 2: Add the ready pipe to `FORK_UNDER_310`.** Open a second pipe `(ready_r, ready_w)` before `os.fork()`. The child closes `ready_r`, writes one byte to `ready_w` and closes it as its first actions, then waits on `release` as now. The parent closes `ready_w` and reads one byte from `ready_r` before computing `held_with_child`. Assertions stay `result.returncode == 0` and `result.stdout.split() == ["True", "True"]`.
- [ ] **Step 3: Run it 20 times again** with the same command; expected 20 passes.
- [ ] **Step 4: Confirm `git diff --stat -- src/` is empty.**
- [ ] **Step 5: Commit** `tests/unit/test_plugin_registry.py`: "Wait for the forked child before probing the record lock".

---

## Stage 2: Classifier chemistry

### Task 2: Hydrogen counts of charged groups and saturated-N oxygens

**Risk tier:** standard — changes classifier rules that every detector reads

**Depends on:** Task 1

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py:300-360`
- Modify: `docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md` (Hydrogen handling, around the charged-resonance-group paragraph)
- Modify: `skills/highlighting-interactions/criteria.md` (where it states hydrogen counts of charged groups)
- Test: `tests/unit/test_interactions_hydrogens.py`

**Interfaces:**
- Consumes: `hydrogen_count(s: Structure, a: Atom) -> int`, `_resonance_group_count`, `_residue_has_bond_orders(s, a) -> bool`.
- Produces: `_MIN_GROUP_TERMINALS: int = 2`; `_on_saturated_n(s: Structure, a: Atom) -> bool` (True for a terminal O whose single covalent heavy neighbour is an N with bond-order sum at least 4, order 4 counting 1.5); Task 3 uses `_on_saturated_n`.

**Mirror:** `tests/unit/test_interactions_hydrogens.py:95-140`.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_interactions_hydrogens.py`, building structures with `atom` and `bond`:
  - `test_nitro_counts_zero_on_both_oxygens` parametrized over charges `{N: +1}` and `{N: +1, O_single: -1}`, orders N=O 2, N–O 1, N–C 1: both O have `hydrogen_count == 0`.
  - `test_pyridine_n_oxide_oxygen_counts_zero` parametrized over Kekulé ring orders and order-4 ring bonds, N–O order 1, no charges: O count 0.
  - `test_hydroxylamine_keeps_its_hydroxyl`: (CH3)2N–OH heavy atoms, all order 1: O count 1.
  - `test_order_4_bond_off_the_central_atom_does_not_make_a_group`: carboxylic acid C(=O)O with orders 2 and 1 and the hydroxyl O bonded to an H atom with order 4: counts `[0, 1]`.
  - `test_charged_groups_without_bond_orders_use_the_floor`: carboxylate orders (1, 1) with `{1: -1}` gives `[0, 0]`; amidinium orders (1, 1) with `{1: +1}` gives `[2, 2]` (use `_group_counts`).
  - `test_group_terminal_minimum_is_not_the_ring_degree`: with `monkeypatch.setattr(m, "_RING_DEGREE", 3)`, a carboxylate with orders (1, 2) and `{1: -1}` still gives `[0, 0]`.
- [ ] **Step 2: Run them:** `uv run pytest tests/unit/test_interactions_hydrogens.py -q`. Expected: the six new tests fail; the rest pass.
- [ ] **Step 3: Implement** in the script: `_on_saturated_n` checked first in `_implicit_count` (a match returns 0); `_resonance_group_count` uses `_MIN_GROUP_TERMINALS`, reads the order-4 trigger only from bonds whose other end is the central atom, and in a residue where `_residue_has_bond_orders` is False returns `max(0, floor((T - B) / n))` without the divisibility test.
- [ ] **Step 4: Run** `uv run pytest tests/unit -q -k interactions`. Expected: all pass.
- [ ] **Step 5: Write the interactions-spec corrections** for 2.1, 2.2 and 2.3 at the charged-resonance-group paragraph, and update criteria.md where it states these counts.
- [ ] **Step 6: Commit** the script, test, spec and criteria.md: "Count no H on oxygens of saturated N, read the order-4 trigger from the central bond, and floor charged groups without bond orders".

### Task 3: Metal anionic O, chalcogen ring N and terminal alkyne carbon

**Risk tier:** standard — changes three detector rules

**Depends on:** Task 2

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py` (`donor_type` ~1581-1615, the chalcogen donor test, `_is_methyl` ~1129 and the carbon hydrogen count)
- Modify: `docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md` (Metal coordination, Chalcogen, Hydrogen count of a C, and the Task 10 ring-carbon correction for 2.7)
- Modify: `skills/highlighting-interactions/criteria.md` (metal targets note, chalcogen donor, CH–π donor)
- Test: `tests/unit/test_interactions_metal.py`, `tests/unit/test_interactions_sigma_pi.py`, `tests/unit/test_interactions_weak.py`, `tests/unit/test_interactions_hydrogens.py`

**Interfaces:**
- Consumes: `_on_saturated_n(s, a) -> bool` from Task 2; `donor_type(s, a) -> tuple[str, str]`; `hydrogen_count`.
- Produces: `_is_pyridine_type_n(s: Structure, a: Atom) -> bool`; `_is_sp_terminal_carbon(s: Structure, a: Atom) -> bool` (residue without bond orders, one covalent heavy neighbour, a C at most 1.25 Å away).

**Mirror:** `tests/unit/test_interactions_metal.py:180-200` (graded Zn rows), `tests/unit/test_interactions_sigma_pi.py:166-180` (chalcogen cases).

- [ ] **Step 1: Write the failing tests:**
  - `test_phenolate_oxygen_keeps_its_c_centre_behaviour_without_note`: `donor_type` of a phenolate O (charge −1, bonded to an aromatic C) returns `("ASPGLU_O", "")`. Correction (2026-12-16): spec 2.4 keeps C, P and S centres without the note; the earlier wording here expected the note.
  - `test_n_oxide_oxygen_types_anionic_with_note`: pyridine N-oxide O without charges returns `("ASPGLU_O", "anionic O target used")`.
  - `test_hydroxide_outside_water_types_anionic_with_note`: an O with charge −1 and no heavy neighbour in a non-water residue returns `("ASPGLU_O", "anionic O target used")`; the same atom in resn HOH returns `("OH2", "")`.
  - `test_asp_carboxylate_still_anionic_without_note`: returns `("ASPGLU_O", "")`; `test_alcohol_still_water_target`: returns `("OH2", "OH2 target used")`.
  - `test_chalcogen_needs_pyridine_type_n`: a thiazole S with an acceptor at 3.0 Å on the C–S axis gives one `chalcogen` row; the same ring with the N bonded to an H (or a methyl) gives none.
  - `test_terminal_alkyne_carbon_without_bond_orders`: residue all order 1, terminal C 1.20 Å from its C neighbour: `hydrogen_count == 1` and `_is_methyl` False; a terminal C 1.52 Å away: count 3 and `_is_methyl` True.
- [ ] **Step 2: Run** the four test files; expected only the new tests fail.
- [ ] **Step 3: Implement** the three rules exactly as spec 2.4, 2.5 and 2.6 state them; the existing C, P and S anionic cases keep no note.
- [ ] **Step 4: Run** `uv run pytest tests/unit -q -k interactions`; expected all pass. Run the live 3EQC tests (`uv run pytest -m live -q -k 3eqc`); expected pass.
- [ ] **Step 5: Write the interactions-spec corrections** for 2.4, 2.5, 2.6 and the per-residue correction 2.7, and update criteria.md.
- [ ] **Step 6: Commit**: "Type anionic O of any centre for metals, require a pyridine-type N for chalcogen donors, and read terminal alkyne carbons by bond length".

### Task 4: Alternate-location group labels and one row per heavy-drawn pair

**Risk tier:** standard — changes rows the table prints and the merge rule

**Depends on:** Task 3

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py` (ring label ~571, charged-group label ~693, `Interaction` ~763, `_merge_directions` and `detect_hbond` ~1268-1327, `_hbond_donors` ~2214)
- Modify: `docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md` (Output atom labels correction; Both directions)
- Test: `tests/unit/test_interactions_polar.py`, `tests/unit/test_interactions_water_clash.py`, `tests/unit/test_interactions_aromatic.py`

**Interfaces:**
- Produces: `Interaction.donor: AtomKey | None = None` (last field), set on every `hbond` row to the donor heavy atom's key; `_hbond_donors(s, row, a1, a2)` reads it and no longer falls back to both ends for a rotatable row.

**Mirror:** `tests/unit/test_interactions_water_clash.py:341-360` (alternate-location labels), `tests/unit/test_interactions_polar.py:274` (heavy ends).

- [ ] **Step 1: Write the failing tests:**
  - `test_pi_pi_rows_for_two_ring_conformers`: a Phe with ring conformers A and B, each stacked over a side-2 ring, gives two `pi_pi` rows whose side-1 labels are `.../ring6 (alt A)` and `.../ring6 (alt B)`.
  - `test_ring_label_carries_shared_alternate_location`: a Phe ring whose atoms all carry alt `A` labels `.../ring6 (alt A)`; mixed `A`/`B` gives no suffix; no altlocs gives no suffix.
  - `test_charged_group_label_carries_shared_alternate_location`: an Asp carboxylate with alt `B` on both O and the C.
  - `test_heavy_drawing_merges_two_placed_h_of_one_nh2`: with `heavy=True`, an NH2 whose two placed H both pass to one acceptor gives exactly one `hbond` row whose note lacks `either may donate`; with `heavy=False` it gives two rows.
  - `test_heavy_drawn_hydroxyl_pair_still_says_either_may_donate`: two hydroxyls under `hydrogens=heavy` give one row noted `either may donate`.
  - `test_hbond_rows_record_their_donor`: every `hbond` row has `donor` equal to the donor heavy atom key; `test_clash_exclusion_uses_the_recorded_donor`: a rotatable row without a merge note excludes only the donor's hydrogens from clash.
- [ ] **Step 2: Run** the three files; expected only the new tests fail.
- [ ] **Step 3: Implement** the label suffix rule of spec 2.8, the merge rule of spec 2.9 (placed rows join `heavy_drawn` when `draw_heavy`; `either may donate` only when candidates have different donor keys; tie broken by grade then H key), and the `donor` field.
- [ ] **Step 4: Run** `uv run pytest tests/unit -q -k interactions` and `uv run pytest -m live -q -k interactions`; expected all pass.
- [ ] **Step 5: Write the interactions-spec corrections** for 2.8 and 2.9.
- [ ] **Step 6: Commit**: "Label rings and charged groups with a shared alternate location, merge heavy-drawn rows per pair, and record each H-bond's donor".

---

## Stage 3: Adapter

### Task 5: Pin the PyMOL behaviours the adapter relies on

**Risk tier:** standard — adds two adapter helpers whose correctness the next tasks depend on

**Depends on:** Task 4

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py` (adapter section, near `_group_of` ~2514)
- Create: `tests/live/test_live_pymol_api.py`
- Test: `tests/unit/test_interactions_adapter.py`

**Interfaces:**
- Produces:
  - `atom_setting(cmd: Any, setting: str, obj: str, index: int) -> int | None`: the atom's own value of `setting`, or `None` when the atom has none and inherits it.
  - `group_members(cmd: Any, group: str) -> list[str]`: the direct members of `group`, without serialising objects that are not members.

Validates the spec's three assumptions. Assumption: `cmd.set_name` on a pseudoatom object keeps the geometry of distance objects measured to it, validate via `test_distance_keeps_geometry_after_pseudoatom_rename`, before Task 6. Assumption: an atom's own `cartoon_side_chain_helper` is readable, validate via `test_atom_setting_tells_own_from_inherited`, before Task 7. Assumption: group membership is listable without serialising every object, validate via `test_group_members_lists_direct_members`, before Task 11. A failing rename or atom-setting probe is reported BLOCKED to the user with what was tried; no fallback is written. A failing membership probe does not block: `group_members` is not added, Task 11 leaves `_release_foreign_members` as it is, and Task 14 keeps that BACKLOG item with the probe results (spec 4.1 as corrected on 2026-12-16).

**Mirror:** `tests/live/test_live_interactions.py:30-110` (`probe`, `emit`).

- [ ] **Step 1: Write the live tests** in `tests/live/test_live_pymol_api.py` (each body loads 1HSG through `probe`):
  - `test_distance_keeps_geometry_after_pseudoatom_rename`: make pseudoatom object `p` at a ring centroid, `cmd.distance("d", "p", <an atom>)`, record `cmd.get_extent("d")`, `cmd.set_name("p", "q")`; the extent is unchanged and `"d"` still exists.
  - `test_atom_setting_tells_own_from_inherited`: with global `cartoon_side_chain_helper` 1, set it to 0 on B/Gly27 N and to 1 on B/Gly27 CA; `atom_setting` returns 0, 1 and `None` (for B/Gly27 C).
  - `test_group_members_lists_direct_members`: a group holding a distance object, a pseudoatom object and a nested group with one member returns the first three names only.
- [ ] **Step 2: Run** `uv run pytest -m live -q tests/live/test_live_pymol_api.py`; expected the rename test passes or fails on PyMOL's behaviour, and the other two fail with `AttributeError` for the missing helpers.
- [ ] **Step 3: Probe and implement.** In a headless PyMOL, try the candidate APIs named in spec 3.2 and 4.1 (`iterate` with `s.`, `cmd.get_setting_tuple`, `cmd.get` with an atom selection; `cmd.get_names` with a selection argument, `cmd.get_object_list`, a `get_session` call on the group name alone). Implement each helper with the first API that passes its live test, and record what each candidate returned in the commit message body.
- [ ] **Step 4: Write unit tests** in `tests/unit/test_interactions_adapter.py`: `test_group_members_does_not_serialise_non_members` asserts no `get_session` query names an object outside the group (extend `StubCmd` with what the chosen API needs).
- [ ] **Step 5: Run** the live file and `uv run pytest tests/unit -q -k interactions`; expected all pass.
- [ ] **Step 6: Commit**: "Pin the PyMOL behaviours behind atom settings, group membership and pseudoatom renames".

### Task 6: Atomic re-run

**Risk tier:** standard — rewrites how the command replaces its output

**Depends on:** Task 5

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py` (`draw` ~2701-2760, `interactions` ~2920)
- Modify: `docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md` (Adapter steps 6-9)
- Test: `tests/unit/test_interactions_adapter.py`

**Interfaces:**
- Consumes: `validate_name(cmd, name) -> list[str]`, `_release_foreign_members(cmd, name, owned)` as it stands.
- Produces: `draw(cmd, name, rows, s, publish: Callable[[], None] | None = None) -> dict[int, str | None]` (existing four-argument calls keep working; `publish` runs as commit step 4, and Task 7 passes the override restore-and-apply); new `_fresh_prefix(cmd: Any) -> str` returning `_hp_<8 hex>_` with no existing object name starting with it.

**Mirror:** `tests/unit/test_interactions_adapter.py:393-520` (draw tests on `StubCmd`).

- [ ] **Step 1: Extend `StubCmd`** with `set_name`, `ungroup` and a `fail` mapping `{method: n}` that makes the n-th call of that method raise `CmdException` (a `group` failure variant performs the grouping first, then raises).
- [ ] **Step 2: Write the failing tests** (each starts from a session holding a previous run's group `interactions` with `interactions_hbond` and `interactions_centroids`):
  - `test_stage_failure_keeps_old_output` parametrized over `distance`, `pseudoatom`, `set_color`, `disable`: the old group and members keep their names, no object name starts with `_hp_`, and a second `draw` succeeds.
  - `test_commit_failure_rolls_back` parametrized over the first and a later `set_name` of commit step 1, of step 2, and `group` raising before and after grouping: same assertions.
  - `test_failure_after_publish_keeps_new_output`: a failing `delete` of a backup leaves the new objects grouped under `interactions` and re-raises.
  - `test_prefix_avoids_existing_names`: with an object `_hp_00000000_x` present and the random source patched to give `00000000` then `11111111`, staged names start with `_hp_11111111_`.
  - `test_rerun_ends_with_only_new_objects`: a successful re-run with different rows leaves exactly the new members and no `_hp_` names.
- [ ] **Step 3: Run** `uv run pytest tests/unit/test_interactions_adapter.py -q`; expected only the new tests fail.
- [ ] **Step 4: Implement** the stage and commit protocol of spec 3.1 exactly, including the rollback order and the error that lists leftover `_hp_` objects when an undo fails.
- [ ] **Step 5: Run** unit tests and `uv run pytest -m live -q -k interactions`; expected all pass.
- [ ] **Step 6: Write the interactions-spec correction** at Adapter steps 6-9.
- [ ] **Step 7: Commit**: "Stage re-runs under a fresh prefix and publish through an undoable rename commit".

### Task 7: Override registry and `interactions_clear`

**Risk tier:** standard — new command and shared state in the PyMOL process

**Depends on:** Task 6

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py` (`apply_backbone_overrides` ~2785, new registry and command, registration ~2971)
- Modify: `docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md` (Adapter step 9; Parameters)
- Test: `tests/unit/test_interactions_adapter.py`

**Interfaces:**
- Consumes: `atom_setting` (Task 5); `draw(..., publish=...)` (Task 6).
- Produces:
  - `_override_registry() -> dict[str, Any]`, kept in `sys.modules["pymol_interactions_state"]`, holding `entries: dict[tuple[str, int], OverrideEntry]` and `ran: set[str]`.
  - `OverrideEntry` dataclass: `prior: int | None` (None means unset), `names: set[str]`.
  - `apply_overrides(cmd: Any, name: str, atoms: Sequence[tuple[str, int]]) -> int` and `restore_overrides(cmd: Any, name: str) -> int`, each returning the number of atoms whose PyMOL value it changed.
  - `interactions_clear(name: str = "interactions", quiet: object = 0) -> None`, registered as `interactions_clear`.

**Mirror:** `tests/unit/test_interactions_adapter.py:706-760` (override tests).

- [ ] **Step 1: Write the failing unit tests:**
  - `test_shared_atom_restored_by_last_name`: names `a` and `b` share one atom with prior `None`; after `restore_overrides(a)` the atom has no `unset` call and stays 0; after `restore_overrides(b)` one `unset` on that atom.
  - `test_prior_value_comes_back`: prior 1 gives `set(..., 1, atom)` on restore.
  - `test_failed_apply_leaves_entry_unchanged` parametrized over a raising `set` on the first and on the second of two new atoms: the failing atom has no entry, an atom processed before it has its committed entry, the error propagates.
  - `test_failed_restore_after_shared_entry` parametrized over the failing last-name atom's prior `None` (raising `unset`) and prior 1 (raising `set`): name `a` holds atom X shared with `b` (processed first) and atom Y alone (processed second); after the error, X's entry has names `{b}` (committed), Y's entry still has names `{a}` and its prior, and the error propagates.
  - `test_failed_restore_after_committed_restore` parametrized over the prior forms of two last-name atoms P and Q under name `a` (`None`/`None`, `1`/`None`, `None`/`1`) and over which call raises (P's, the first; or Q's, the second): when Q's call raises, P's `unset` or `set` was called and P's entry is dropped, while Q's entry is unchanged; when P's call raises, both entries are unchanged and no call was made for Q; the error propagates in both.
  - `test_clear_deletes_owned_and_releases_foreign`: group `interactions` with `interactions_hbond` and a user object `mine`; outside the group `interactions_old` and a user `interactions_hbond`-named object are absent from the group's ownership. After `interactions_clear()`: owned members and the group are deleted, `mine` is at the top level, `interactions_old` exists. Separately, a user molecule named `interactions_hbond` outside any group survives.
  - `test_clear_messages`: exact lines `interactions_clear: restored 3 backbone atoms; deleted 2 objects and group interactions`; `interactions_clear: nothing to clear for interactions`; with a group but `interactions` not in `ran`, the first line ending `; no record of backbone changes for interactions, so they were left as they are`; with a record but no group, `interactions_clear: restored 3 backbone atoms; no group interactions`.
  - `test_clear_refuses_a_non_group_name`: an existing molecule named `interactions` raises `CmdException` and nothing is deleted.
  - `test_registry_survives_reloading_the_script`: entries written, `load_script()` called again, entries still present.
- [ ] **Step 2: Run** the adapter tests; expected only the new tests fail.
- [ ] **Step 3: Implement** spec 3.2 and 3.3: `apply_backbone_overrides` computes the atoms and hands them to `apply_overrides` inside the `publish` hook after `restore_overrides(name)`; `ran` gains the name on every successful run.
- [ ] **Step 4: Run** unit tests and `uv run pytest -m live -q -k interactions`; expected all pass.
- [ ] **Step 5: Write the interactions-spec corrections** (Adapter step 9 restores and records; the new command).
- [ ] **Step 6: Commit**: "Record backbone overrides per output name, restore them on re-run, and add interactions_clear".

### Task 8: Tables that spill to a file, and the `out` parameter

**Risk tier:** high — writes files that hold the complete table when the printed output is cut, and changes the command's signature

**Depends on:** Task 7

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py` (`format_table` ~2847, `interactions` ~2920-2970)
- Modify: `docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md` (Parameters; Output)
- Test: `tests/unit/test_interactions_adapter.py`

**Interfaces:**
- Produces: `interactions(sel1, sel2, classes="default", name="interactions", heavy=0, quiet=0, hydrogens="auto", out="")`; `output_budget() -> int` (the table budget of spec 3.4); `format_summary(rows, drawn, overrides, s, path: str) -> str` (the spill summary).

**Mirror:** `tests/unit/test_interactions_adapter.py:339-351` and `:867-871` (format_table assertions).

- [ ] **Step 1: Write the failing tests:**
  - `test_output_budget` parametrized: unset 7000, `"2000.5"` 1000, `"0"` 0, `"-5"` 0, `"inf"` 7000, `"nan"` 7000, `"abc"` 7000, `" 3000 "` 2000.
  - `test_budget_read_at_call_time`: set the variable after `load_script()`; `output_budget()` reflects it.
  - `test_long_table_spills`: limit `"2000"`, rows giving a 3000-character table; printed text starts `Table: <n> rows, <c> characters, more than this output allows; full table written to ` followed by an absolute path, contains the count lines and `Backbone overrides: <k> atoms (listed in the file)` and the hydrogens footer, and the file's text equals `format_table(...)`.
  - `test_temp_file_name_and_suffix`: two spills in the same second with the default path give names `pymol-interactions-interactions-<stamp>.txt` and `...-<stamp>-2.txt` under `tempfile.gettempdir()` (patch the clock).
  - `test_short_table_prints_and_writes_no_file`; `test_out_writes_short_table` (relative `out` resolved against `os.getcwd()`, printed absolute when spilled); `test_quiet_with_out_prints_nothing_and_writes`; `test_quiet_without_out_writes_nothing` (long table, no file created).
  - `test_unwritable_out` parametrized over a directory path and a path inside a missing directory: prints `could not write <path>: ` then the full table; under `quiet=1` raises `CmdException` starting `could not write`, after the draw calls ran.
  - `test_out_is_the_eighth_positional_argument`: `interactions("a", "b", "default", "interactions", 0, 1, "auto", str(path))` writes `path`.
- [ ] **Step 2: Run** the adapter tests; expected only the new tests fail.
- [ ] **Step 3: Implement** spec 3.4.
- [ ] **Step 4: Run** `uv run pytest tests/unit -q -k interactions`; expected all pass.
- [ ] **Step 5: Write the interactions-spec corrections** (Parameters gains `out`; Output gains the spill).
- [ ] **Step 6: Commit**: "Spill tables longer than the output limit to a file, and add the out parameter".

### Task 9: Skill text and live tests for the adapter

**Risk tier:** standard — skill text that changes a behaviour rule

**Depends on:** Task 8

**Files:**
- Modify: `skills/highlighting-interactions/SKILL.md`
- Modify: `skills/highlighting-interactions/criteria.md`
- Modify: `tests/live/test_live_interactions.py`

**Interfaces:**
- Consumes: `interactions_clear`, the `out` parameter and the spill summary line from Tasks 7 and 8.

- [ ] **Step 1: Write the live tests** in `tests/live/test_live_interactions.py`:
  - `test_1hsg_clear_restores_backbone_helper`: global helper 1, B/Gly27 CA given its own value 1 before the run; after `interactions lig, site` the N path atoms read 0 (via `atom_setting`); after `interactions_clear` they read `None` and CA reads 1; no object name starts with `interactions` or `_hp_`.
  - `test_1hsg_rerun_restores_atoms_no_longer_needed`: a run with `classes=all`, then `classes=hbond`; an atom only the first run overrode reads `None` again; no `_hp_` object remains.
  - `test_1hsg_two_names_share_an_atom`: `name=a` and `name=b` on the same selections; clearing `a` leaves the shared atom 0; clearing `b` restores it.
  - `test_1hsg_interface_spills_to_file`: inside PyMOL set `os.environ["PYMOL_HP_MAX_OUTPUT_CHARS"] = "2000"`, run `interactions chain A, chain B, classes=all`; the printed text has the `Table:` line, and the file's row lines (excluding counts and footer) number `len(rows)`.
  - Replace every `cmd.delete("interactions*")` with `interactions_clear` calls for the names the test used.
- [ ] **Step 2: Run** `uv run pytest -m live -q -k interactions`; expected all pass.
- [ ] **Step 3: Update SKILL.md** per spec 3.5: removal is `interactions_clear` (with `name=`) in the workflow and the quick reference, saying it restores the backbone helper; a step "when the output says the table was written to a file, Read that file and report from it"; `out` in the parameter list; the clash-suppression sentence with the eight classes. Update criteria.md's removal and clash wording to match.
- [ ] **Step 4: Check the skill text with a fresh subagent.** Give a general-purpose subagent (model sonnet) the new SKILL.md and two questions with no PyMOL: "How do you remove what the interactions command drew, including the backbone changes?" and "The command printed `Table: 412 rows, 31877 characters, more than this output allows; full table written to /tmp/x.txt`. What do you do next?". Pass when the answers are `interactions_clear` and reading `/tmp/x.txt`; record both answers in the task report.
- [ ] **Step 5: Commit**: "Teach the skill interactions_clear, spilled tables and clash suppression, and test them live".

---

## Stage 4: Tidying and test gaps

### Task 10: Core tidying

**Risk tier:** standard — refactors detector helpers with behaviour held fixed

**Depends on:** Task 9

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py`
- Test: `tests/unit/test_interactions_core.py`, `tests/unit/test_interactions_weak.py`, `tests/unit/test_interactions_metal.py`

**Interfaces:**
- Produces: `THRESHOLDS: dict[str, float] = {"metal_ungraded_max": 3.0, "n_pi_short": 2.6}` beside `CRITERIA` (replacing `_METAL_UNGRADED_MAX` and `_N_PI_SHORT`; `CRITERIA` keeps its `dict[str, dict[str, Bands]]` type); `_ring_h_overrides` and `Structure.ring_h_overrides` (renamed from `_ring_n_overrides` and `ring_n_overrides`).

- [ ] **Step 1: Write the failing tests:**
  - `test_worst_names_an_unknown_grade`: `worst(["good", "bad"])` raises `ValueError` whose message contains `'bad'`.
  - `test_thresholds_hold_moved_constants`: `THRESHOLDS == {"metal_ungraded_max": 3.0, "n_pi_short": 2.6}`, and every value of every `CRITERIA` section is a tuple of bands (iterating them as `_METAL_SEARCH_RADIUS` does raises nothing).
  - `test_ring_h_overrides_renamed`: `Structure.ring_h_overrides` exists and `ring_n_overrides` does not.
- [ ] **Step 2: Run** them; expected fail.
- [ ] **Step 3: Implement:** merge `_badness` and `_hax_badness` into one helper; share the best-over-O loop of `cf_carbonyl` and `n_pi_star`; `THRESHOLDS`; the `worst()` message; remove `CH_CLASSES` and its test use; a public `Structure` accessor in place of `s._by_key.get`; an explicit not-built sentinel in `_residue_has_bond_orders`; the rename.
- [ ] **Step 4: Run** `uv run pytest tests/unit -q -k interactions`; expected all pass.
- [ ] **Step 5: Commit**: "Tidy the detector helpers and move scalar thresholds out of CRITERIA".

### Task 11: Adapter tidying, live-test helpers and fixture geometry

**Risk tier:** standard — changes name validation and group handling in the adapter

**Depends on:** Task 10

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py` (adapter section)
- Modify: `tests/live/test_live_interactions.py`, `tests/data/interactions/water_bridge.pdb`
- Test: `tests/unit/test_interactions_adapter.py`

**Interfaces:**
- Consumes: `group_members(cmd, group) -> list[str]` from Task 5, when its probe passed.

- [ ] **Step 1: Write the failing tests:**
  - `test_validate_name_rejects_reserved_words` parametrized over `all`, `NONE`, `sele`, `enabled`, `visible`, `center`, `origin`: `CmdException`.
  - `test_reserved_names_match_what_draw_creates`: `_reserved_names("x")` equals the set of names `draw` can create (every class object and Poor object, `x_clash_bad`, `x_clash_ugly`, `x_centroids`) and has no `x_clash` or `x_clash_poor`.
  - `test_override_selection_follows_path`: for N, O, C and CA anchors the selection names exactly the atoms of the interactions spec's Adapter step 9 path.
  - `test_release_foreign_members_uses_group_members` (only when `group_members` exists): no `get_session` query names a non-member molecule.
- [ ] **Step 2: Run** them; expected fail.
- [ ] **Step 3: Implement:** `_override_selection` builds from `path` without the unreachable CA branch; `_reserved_names` and the re-run delete list name only objects `draw` creates; the reserved words; `_release_foreign_members` through `group_members` when it exists; one documented live-test helper for group membership; `test_all_classes_registered` loads the script by path; the ligand C in `water_bridge.pdb` that sits 2.19 Å from the water O moves to at least 3.3 Å.
- [ ] **Step 4: Run** `uv run pytest tests/unit -q -k interactions` and `uv run pytest -m live -q -k interactions`; expected all pass, with the water-bridge test's expected rows unchanged.
- [ ] **Step 5: Commit**: "Tidy name validation, reserved names and group handling, and fix the water-bridge fixture".

### Task 12: Detector test gaps

**Risk tier:** low — test-only changes

**Depends on:** Task 11

**Files:**
- Modify: `tests/unit/test_interactions_polar.py`, `tests/unit/test_interactions_core.py`, `tests/unit/test_interactions_weak.py`, `tests/unit/test_interactions_water_clash.py`

Each test below must fail when its path is mutated; for each, the task report names the mutation tried and shows the failure.

- [ ] **Step 1: H-bond and salt-bridge edges.** `test_detect_hbond_band_edges` through `detect_hbond` at each H···A and D–H···A edge value exactly; `test_salt_bridge_poor_detector_case` at min 4.4 Å / centroid 5.0 Å gives `poor`.
- [ ] **Step 2: Inclusive bounds.** Replace the 1e-13 nudges in the detector band-edge tests with exact edge values asserting the grade of the band that includes its lower bound.
- [ ] **Step 3: Perception.** `test_halogen_theta1_side_zero_carbon` (θ1 uses a side-0 C); `test_non_ring_n_is_not_sp2`; `test_ring5_label`.
- [ ] **Step 4: Weak classes.** `test_ch_pi_heavy_mode_placed_h_non_methyl`; `test_ch_pi_ch2_best_h`; `test_aromatic_hbond_heavy_mode_placed_h`.
- [ ] **Step 5: Water bridges and clashes.** `test_clash_excludes_salt_bridge_pair`; `test_bridge_heavy_end_of_placed_h_leg`; `test_bridge_theta_gate_on_virtual_h_leg` (also under `hydrogens=heavy`); `test_clash_filters_untrusted_side2_h`; `test_clash_aromatic_hbond_donor_h_expansion`; `test_hbond_donors_virtual_and_either_branches`; `test_h_for_theta_at_exactly_100` (the H position gives θ = 100° within 1e-9 and the leg passes).
- [ ] **Step 6: Run** `uv run pytest tests/unit -q -k interactions`; expected all pass.
- [ ] **Step 7: Commit**: "Close the detector test gaps".

### Task 13: Test-quality gaps

**Risk tier:** low — test-only changes

**Depends on:** Task 12

**Files:**
- Modify: `tests/unit/test_interactions_adapter.py` (`StubCmd`), `tests/unit/test_interactions_perception.py`, `tests/unit/test_interactions_polar.py`, `tests/live/test_live_interactions.py`

- [ ] **Step 1:** `test_perception_context_amide_n` gains an amide half that fails when side handling breaks (report the mutation).
- [ ] **Step 2:** `test_3eqc_ligand_site_has_no_metal_row` also asserts the Mg lies within 6 Å of the site.
- [ ] **Step 3:** `StubCmd` raises `AttributeError` for any attribute outside an allowlist of the `cmd` methods the script calls; `test_stub_cmd_rejects_unknown_methods` asserts `StubCmd().not_a_cmd_method` raises.
- [ ] **Step 4:** the swap test builds sided atoms through `read_structure`.
- [ ] **Step 5: Run** `uv run pytest tests/unit -q` and `uv run pytest -m live -q -k interactions`; expected all pass.
- [ ] **Step 6: Commit**: "Close the test-quality gaps".

### Task 14: Verification and backlog cleanup

**Risk tier:** low — verification and a documentation edit

**Depends on:** Task 13

**Files:**
- Modify: `BACKLOG.md`

- [ ] **Step 1: Run** `uv run ruff format --check skills tests`, `uv run ruff check skills tests`, `uv run mypy skills/highlighting-interactions/scripts/pymol_interactions.py`; expected clean.
- [ ] **Step 2: Run** `uv run pytest tests/unit -q` and `uv run pytest -m live -q`; expected all pass, the registry test included.
- [ ] **Step 3: Confirm** `git diff main --stat -- src/` is empty.
- [ ] **Step 4: Edit BACKLOG.md:** remove each entry whose items are all done; an item not done stays with a line saying why (the membership item with Task 5's probe results, if that probe failed).
- [ ] **Step 5: Commit** `BACKLOG.md`: "Clear the finished backlog entries".
