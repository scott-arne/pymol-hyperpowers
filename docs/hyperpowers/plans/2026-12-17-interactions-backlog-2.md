# Interactions Backlog, Second Round, Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use hyperpowers:subagent-driven-development (recommended) or hyperpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. A correction added during execution that alters one of the spec's decisions names it: `Correction (<date>), decision <N> (<title>):`.

**Spec:** docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md

**Goal:** Clear every item in `BACKLOG.md`. The two main changes: the `interactions` command keeps its backbone-override record as atom properties, and lists the objects it drew in PyMOL's session storage.

**Architecture:**
- **One script.** All behaviour lives in the single stdlib-only script `skills/highlighting-interactions/scripts/pymol_interactions.py`.
- **Atom claims.** Three atom properties (`p.hp_ix_prior`, `p.hp_ix_holders`, `p.hp_ix_mark`) replace the in-process override registry. Each is written with one `cmd.alter` per atom.
- **Object list.** The dict `cmd._pymol.session.hp_interactions` maps each run name to the objects that run drew. It decides which group members a re-run or `interactions_clear` may delete.
- **The rest:** `out` file handling, chemistry rules and tests are local changes to existing functions.

**Tech Stack:** Python 3.10+ stdlib, PyMOL 3.2 `cmd` API, pytest, ruff, mypy.

## Global Constraints

- The classifier script `skills/highlighting-interactions/scripts/pymol_interactions.py` stays a single stdlib-only file that runs on Python 3.10.
- `src/pymol_hyperpowers/` does not change.
- Python code passes `uv run ruff format --check`, `uv run ruff check` and `uv run mypy` on the files it touches.
- Docstrings are reStructuredText. No emojis anywhere.
- Live tests start their own headless PyMOL processes. No test and no task touches a PyMOL session the user has open, and no task calls the pymol MCP tools.
- Unit tests: `uv run pytest tests/unit -q`. Live tests: `uv run pytest -m live -q` (they need an unsandboxed shell).
- Never use `git stash`, `git reset` or `git checkout -- <file>`.
- Every rule change the interactions spec (`docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md`) or the first backlog spec (`docs/hyperpowers/specs/2026-12-16-interactions-backlog-design.md`) states gets a dated correction there: `Correction (2026-12-17, backlog 2): ...`.
- PyMOL facts this plan rests on, probed in headless PyMOL 3.2.0 on 2026-12-17:
  - `cmd.alter(sel, "p.a = va; p.b = vb; p.c = vc", space={...})` sets several atom properties in one call, and values of `None` remove them;
  - `iterate` reads `p.<key>` (giving `None` when it is unset);
  - the selection `p.hp_ix_mark = 1` matches marked atoms;
  - atom properties and `cmd._pymol.session` attributes survive `.pse` save and load.
- **Merge-expected files:** `skills/highlighting-interactions/scripts/pymol_interactions.py`, `tests/unit/test_interactions_adapter.py`

## Review Focus

1. **One run name is a prefix of another** (`a` and `a_b`, or `interactions` and `interactions_2`). Restoring `a` must leave `a_b`'s holders and values alone. Task 1 pins this with `test_restore_keeps_a_name_that_extends_another`.
2. **The list names an object the user has since deleted.** A re-run and `interactions_clear` must proceed without error. Task 2 pins this with `test_list_entry_naming_a_deleted_object_is_harmless`.
3. **`out` is a symlink to `/dev/null`, or uses `~`.** The mode is decided on the resolved path, and the symlink survives. Task 4 pins this with `test_out_symlink_to_dev_null`.
4. **A session loaded with claims for a name but no list entry** (a merge load). Clear restores the claimed atoms and falls back to the older ownership rule. Task 2 pins this with `test_clear_with_claims_but_no_list_entry`.
5. **A claimed atom's object was deleted before clear.** Nothing is restored, and no error is raised. Task 1 pins this with `test_restore_ignores_atoms_that_are_gone`.

## Grounding

- **Test double for `cmd`:** `tests/unit/test_interactions_adapter.py:19-229`, `StubCmd`. It records calls; `fail` and `fail_after` inject errors; `CMD_METHODS` whitelists methods; `_pymol.session` is a `SimpleNamespace`.
- **Failure-injection test shape:** `tests/unit/test_interactions_adapter.py:970-999` (`test_stage_failure_keeps_old_output`, `test_commit_failure_rolls_back`).
- **Registry tests being replaced:** `tests/unit/test_interactions_adapter.py:1240-1700`, from `fresh_override_registry` through `test_rerun_after_a_session_load_applies_with_fresh_priors`.
- **Clear tests:** `tests/unit/test_interactions_adapter.py:1546-1633`.
- **`out` and umask tests:** `tests/unit/test_interactions_adapter.py:2140-2230`, which includes the `umask` fixture at 2171.
- **Live probe shape:** `tests/live/test_live_interactions.py:79-120` (`probe`, the `HSG_BODY` module fixture) and `tests/live/test_live_interactions.py:281-302` (`test_1hsg_clear_restores_backbone_helper`).
- **Live PyMOL API pins:** `tests/live/test_live_pymol_api.py:22-40`.
- **Chemistry unit tests:**
  - `tests/unit/test_interactions_hydrogens.py:1055-1088` (nitro, hydroxylamine);
  - `tests/unit/test_interactions_hydrogens.py:1132-1141` (terminal alkyne);
  - `tests/unit/test_interactions_hydrogens.py:250-254` (oxazole N);
  - `tests/unit/test_interactions_metal.py:475-486` (N-oxide anionic metal typing).
- **Naming:** module constants are `_UPPER`, private helpers `_lower`, and public adapter functions are unprefixed (`apply_overrides`, `restore_overrides`, `group_members`), as in `pymol_interactions.py:3106-3300`.
- **Errors:** user-facing failures raise `CmdException` with a sentence naming the object (`pymol_interactions.py:2741-2757`), and file failures return `could not write <path>: <reason>` (`pymol_interactions.py:3502-3518`).
- **Rollback:** `_roll_back` at `pymol_interactions.py:2898-2911`.
- **Grading:** `grade_value` at `pymol_interactions.py:216-226`.

---

## Stage 1: What the command records

### Task 1: Backbone overrides become atom claims

**Risk tier:** high — durable-record writer: claims are saved into user `.pse` files

**Depends on:** none

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py:3104-3300`. Replace the registry block from `_STATE_MODULE` through `reconcile_overrides`, and the `ran` bookkeeping in `apply_backbone_overrides`.
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py` `interactions_clear` (~3627-3665). Replace its whole registry block: delete `registry = _session_registry(cmd)` and `registry["ran"].discard(name)`, compute `recorded = name_has_claims(cmd, name)` before calling `restore_overrides(cmd, name)`, and leave the rest of the function as it is. Task 2 adds the list.
- Test: `tests/unit/test_interactions_adapter.py`. Extend `StubCmd`, and rewrite the registry tests at 1240-1700.

**Interfaces:**
- Produces:
  - constants `_CLAIM_PRIOR = "hp_ix_prior"`, `_CLAIM_HOLDERS = "hp_ix_holders"` and `_CLAIM_MARK = "hp_ix_mark"`;
  - `@dataclass(frozen=True) class Claim: prior: int; holders: tuple[str, ...]`, where `prior` is `-1` when the atom inherited the setting;
  - `_read_claims(cmd) -> dict[AtomKey, Claim]`: one `cmd.iterate("p.hp_ix_mark = 1", ...)` that reads `model`, `index`, `p.hp_ix_prior` and `p.hp_ix_holders`, normalized as spec 1.1 "Reading a claim" says;
  - `_write_claim(cmd, key: AtomKey, claim: Claim | None) -> None`: exactly one `cmd.alter(_atom_selection(key), "p.hp_ix_prior = v_prior; p.hp_ix_holders = v_holders; p.hp_ix_mark = v_mark", space={...})`, with holders joined by single spaces, mark `1`, and every value `None` when `claim is None`;
  - `apply_overrides(cmd, name: str, atoms: Sequence[Atom]) -> int`;
  - `restore_overrides(cmd, name: str, *, keep: Collection[AtomKey] = ()) -> int`;
  - `reconcile_overrides(cmd, name: str, atoms: Sequence[Atom]) -> int`;
  - `name_has_claims(cmd, name: str) -> bool`.
- Removes: `_STATE_MODULE`, `_GENERATION_ATTR`, `_override_registry`, `_session_registry`, `OverrideEntry`, `AtomIdentity`, `_atom_identity` and `_object_indices`.

**Mirror:** `tests/unit/test_interactions_adapter.py:1420-1470` for failure-injection tests over overrides.

- [ ] **Step 1: Extend `StubCmd` with atom properties.**
  - Each atom dict gains `"p"`, an object whose missing attributes read `None`.
  - `alter(selection, expression, space=None)` handles the selection `(<obj> and index <n>)` and runs `expression` with `exec(expression, space, {"p": atom["p"]})`.
  - `iterate` also accepts the selection `p.hp_ix_mark = 1`, which matches atoms whose `p.hp_ix_mark == 1`. The expression sees `p` and the other atom fields.
  - Add `alter` to `CMD_METHODS`.
  - A stub helper `remove_atom(model, index)` and `add_atom(...)` model `remove` and `h_add`. A re-created atom has fresh, empty properties.

- [ ] **Step 2: Rewrite the registry tests as claim tests.**
  - Delete every test that reads `_override_registry`, `_session_registry`, `OverrideEntry` or `STATE_MODULE`.
  - Keep the behaviour tests that only look at `cmd.set` and `cmd.unset` calls, changing only how they read state: through the atoms' `p` values.
  - New or rewritten tests in `tests/unit/test_interactions_adapter.py`:

```python
def test_shared_atom_restored_by_last_name():
    # apply "a" and "b" to the same atom (prior -1)
    # restore "a": atom p.hp_ix_holders == "b", no unset call
    # restore "b": cmd.unset called once on it; all three p values are None

def test_prior_value_comes_back(monkeypatch):
    # atom_setting -> 1: after apply, p.hp_ix_prior == 1; restore calls cmd.set(helper, 1, sel)
    # atom_setting -> None: p.hp_ix_prior == -1; restore calls cmd.unset(helper, sel)

def test_apply_sets_every_needed_atom_even_when_claimed():
    # atom already claimed by "a": apply "b" calls cmd.set(helper, 0, sel) for it; holders == "a b"

def test_failed_claim_write_skips_set():
    # StubCmd(fail={"alter": 1}): apply raises; atom unmarked; no cmd.set for it

def test_failed_set_after_claim_restores_original_value(monkeypatch):
    # fail={"set": 1}, atom_setting -> 1: apply raises; claim prior 1; restore calls cmd.set(helper, 1, sel)

def test_failed_holder_update_leaves_holders(monkeypatch):
    # claimed by "a"; fail the alter that adds "b": holders still "a"

def test_failed_claim_removal_is_repaired_by_the_next_run(monkeypatch):
    # restore "a" with the removing alter failing: unset was called, claim still marked
    # next apply "a" calls cmd.set(helper, 0, sel); next restore calls unset again and removes the claim

def test_failed_restore_call_keeps_the_claim():
    # fail={"unset": 1} on the second of two last-holder atoms: first atom restored and unclaimed,
    # second keeps its claim unchanged

def test_malformed_claim_is_released():
    # atom p.hp_ix_mark = 1, p.hp_ix_prior = "x", p.hp_ix_holders = 5:
    # restore "any" calls cmd.unset on it and removes the claim

def test_recreated_atom_is_unclaimed(monkeypatch):
    # claim atom (index 5), stub.remove_atom then add_atom with the same identity (new index 9):
    # restore "a" makes no call for index 9; apply "a" again reads a fresh prior for index 9

def test_atoms_sharing_an_identity_are_claimed_separately():
    # two atoms, same segi/chain/resi/name/alt, indices 3 and 4: both claimed; restore unsets both

def test_restore_keeps_a_name_that_extends_another():
    # atom held by "a" and "a_b": restore "a" leaves holders == "a_b" and no set/unset call

def test_restore_ignores_atoms_that_are_gone():
    # claim atoms of object "m", then stub drops all of m's atoms: restore "a" returns 0, no call

def test_clear_restores_claims_and_reports_the_record(monkeypatch, capsys):
    # atoms claimed by "interactions", group present: interactions_clear unsets them, removes the claims,
    # and its line starts "interactions_clear: restored 2 backbone atoms" with no "no record" tail;
    # a second clear on the same name prints "interactions_clear: nothing to clear for interactions"
    # after the group is gone

def test_reconcile_keeps_atoms_both_runs_need():
    # run 1 claims atoms 1,2 for "a"; reconcile "a" with atoms 2,3: atom 1 restored, 2 kept
    # (prior unchanged), 3 claimed
```

- [ ] **Step 3: Run them and see them fail.** Run `uv run pytest tests/unit/test_interactions_adapter.py -q -k "claim or restore or reconcile or shared or prior"`. Expected: failures such as `AttributeError: module has no attribute '_read_claims'` or wrong call lists.

- [ ] **Step 4: Implement the claims** in `pymol_interactions.py` to the Interfaces block and spec 1.1:
  - Apply, for an unmarked atom: `atom_setting`, then `_write_claim`, then `cmd.set` to 0.
  - Apply, for a marked atom: `_write_claim` with the name added (only when it is missing), then `cmd.set` to 0.
  - Restore: `_read_claims`, skip atoms in `keep`. For a shared atom, `_write_claim` without this name. For the last holder (or no holders), `cmd.unset` or `cmd.set`, then `_write_claim(cmd, key, None)`.
  - Return values: the number of atoms newly set (apply) or restored (restore).
  - Remove the `ran` bookkeeping from `apply_backbone_overrides`.
  - Update every docstring that mentions the registry.

- [ ] **Step 5: Run the adapter tests.** Run `uv run pytest tests/unit/test_interactions_adapter.py -q`, then `uv run pytest tests/unit -q`. Expected: all pass.

- [ ] **Step 6: Lint and types.** Run `uv run ruff format --check skills tests && uv run ruff check skills tests && uv run mypy`. Expected: clean.

- [ ] **Step 7: Commit.** Run `git add skills/highlighting-interactions/scripts/pymol_interactions.py tests/unit/test_interactions_adapter.py`, then `git commit -m "Record backbone overrides as atom claims"`.

### Task 2: List the drawn objects in the session

**Risk tier:** high — durable-record writer (session storage), and it decides which objects are deleted

**Depends on:** Task 1

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py`:
  - `validate_name` (~2726-2760) returns owned members by the list rule;
  - `draw` (~3001-3075) checks for name collisions after staging, and writes the list after commit step 2;
  - `interactions` (~3555) prunes the list;
  - `interactions_clear` (~3627-3665) prunes, uses the record condition and owned members, and removes the entry.
- Test: `tests/unit/test_interactions_adapter.py`.

**Interfaces:**
- Consumes: `name_has_claims(cmd, name) -> bool` and `restore_overrides` (Task 1).
- Produces:
  - `_LIST_ATTR = "hp_interactions"`;
  - `_drawn_lists(cmd) -> dict[str, list[str]]`: reads `cmd._pymol.session.hp_interactions`, normalized per spec 1.2, and never raises;
  - `_set_drawn_list(cmd, name: str, objects: Sequence[str] | None) -> None`: builds a new dict and assigns the attribute once; `None` removes the entry;
  - `_prune_drawn_lists(cmd) -> None`: drops the entries whose group is not in `cmd.get_names("all")`, writing only when something changed;
  - `owned_members(cmd, name: str) -> list[str]`: the members of group `name` that the command owns.
    - With an entry: members on the list that pass `_is_own_output`.
    - Without one: members with a reserved name that pass `_is_own_output`.

**Mirror:** `tests/unit/test_interactions_adapter.py:1546-1633` (clear tests) and `:970-999` (re-run failure tests).

- [ ] **Step 1: Write the failing tests:**

```python
def test_list_after_a_run_equals_the_drawn_objects():
    # after draw on a fresh stub: stub._pymol.session.hp_interactions == {"interactions": sorted(drawn objects)}

def test_user_reserved_name_object_not_on_the_list_is_moved_out(monkeypatch):
    # list {"interactions": ["interactions_hbond", "interactions_centroids"]}; the user's
    # measurement "interactions_halogen" in group "interactions"; a re-run drawing no halogen rows:
    # stub.objects still has "interactions_halogen", stub.groups.get("interactions_halogen", "") == ""
    # and the same for interactions_clear

def test_without_a_list_entry_the_older_rule_deletes_it(monkeypatch):
    # same group, no list entry: interactions_clear deletes "interactions_halogen"

def test_rerun_refuses_a_foreign_object_with_a_name_it_would_draw():
    # list lacks "interactions_hbond"; the user's measurement "interactions_hbond" in the group;
    # draw with hbond rows raises CmdException matching
    # "object 'interactions_hbond' in group 'interactions' was not created by this command; choose another name"
    # old output and the user object as before; no "_hp_" object left

def test_clear_removes_the_entry(monkeypatch):
    # after interactions_clear: "interactions" not in stub._pymol.session.hp_interactions

def test_entry_whose_group_is_gone_is_dropped(monkeypatch):
    # list {"gone": ["gone_hbond"]}, no "gone" object; any interactions or interactions_clear call
    # leaves "gone" out of the list

@pytest.mark.parametrize("value", [None, "junk", {"interactions": "x"}, {1: ["a"]}, {"interactions": [1]}])
def test_malformed_list_reads_as_no_entry(value):
    # setattr(stub._pymol.session, "hp_interactions", value) (None meaning no attribute):
    # _drawn_lists(stub) has no "interactions" key and does not raise

def test_failed_list_write_keeps_the_new_output():
    # stub._pymol.session whose __setattr__ raises for "hp_interactions": draw raises that error,
    # the new output is published (as _assert_new_output_published), the old list object is unchanged

@pytest.mark.parametrize("fail", [{"distance": 1}, {"set_name": 1}, {"set_name": 4}])
def test_failed_run_keeps_the_previous_list(fail):
    # previous list value unchanged after draw raises

def test_list_entry_naming_a_deleted_object_is_harmless(monkeypatch):
    # list names "interactions_pi_pi", which no longer exists: a re-run and interactions_clear succeed

def test_clear_with_claims_but_no_list_entry(monkeypatch, capsys):
    # atoms claimed by "interactions", no list entry, group present: clear restores the atoms,
    # deletes reserved members by the older rule, and its line has no "no record of backbone changes"

NO_RECORD = "; no record of backbone changes for interactions, so they were left as they are"
@pytest.mark.parametrize(("listed", "claimed", "has_tail"), [(True, False, False), (False, True, False), (True, True, False), (False, False, True)])
def test_clear_record_condition(monkeypatch, capsys, listed, claimed, has_tail):
    # group "interactions" present; "listed": a list entry exists; "claimed": an atom's holders name it.
    # The printed line ends with NO_RECORD exactly when has_tail"
```

- [ ] **Step 2: Run them and see them fail.** Run `uv run pytest tests/unit/test_interactions_adapter.py -q -k "list or reserved_name or record or foreign"`. Expected: failures.

- [ ] **Step 3: Implement the list** to the Interfaces block and spec 1.2-1.3:
  - `validate_name` keeps its other checks, but no longer raises for a reserved-name member that passes the type check and is not on the list. It returns `owned_members(cmd, name)`.
  - `draw` adds two steps:
    - **After `_stage` returns:** a non-owned group member whose name is in `staged_of` makes the run delete the staged objects, restore the colours, and raise the collision message.
    - **After the `try` that renames and groups succeeds, and before the backups are deleted:** `_set_drawn_list(cmd, name, sorted(staged_of))`.
  - `interactions` and `interactions_clear` call `_prune_drawn_lists(cmd)` first.
  - `interactions_clear` computes the record as `name in _drawn_lists(cmd) or name_has_claims(cmd, name)`, using the list before removing the entry. It deletes `owned_members` and calls `_set_drawn_list(cmd, name, None)` at the end.

- [ ] **Step 4: Run the unit tests.** Run `uv run pytest tests/unit -q`. Expected: all pass.

- [ ] **Step 5: Lint and types.** Same command as Task 1 Step 6.

- [ ] **Step 6: Commit.** Run `git add skills/highlighting-interactions/scripts/pymol_interactions.py tests/unit/test_interactions_adapter.py`, then `git commit -m "List the drawn objects in the session and delete only those"`.

### Task 3: Live tests for the record

**Risk tier:** low — test-only change against behaviour Tasks 1-2 deliver

**Depends on:** Task 2

**Files:**
- Test: `tests/live/test_live_interactions.py`

**Mirror:** `tests/live/test_live_interactions.py:281-302` (`test_1hsg_clear_restores_backbone_helper`, its `own_helper` and `_leftovers` helpers).

- [ ] **Step 1: Write the live tests:**

```python
def test_1hsg_clear_after_session_load_restores(tmp_path: Path) -> None:
    # run, cmd.save(<tmp>/s.pse), cmd.reinitialize(), cmd.load(s.pse), run the script file again,
    # interactions_clear: the six path atoms read their pre-run values
    # (expected dict as in test_1hsg_clear_restores_backbone_helper); no leftovers

def test_1hsg_recreated_hydrogen_is_left_alone(tmp_path: Path) -> None:
    # run; remove hydro; h_add; the B/29 N-H is re-created; interactions_clear:
    # the re-created H reads None (own value) and has p.hp_ix_mark None; the N and CA read their pre-run values

def test_1hsg_user_halogen_measurement_survives_clear(tmp_path: Path) -> None:
    # run; save/load .pse; cmd.distance("interactions_halogen", two hsg atoms); cmd.group("interactions", "interactions_halogen");
    # interactions_clear: "interactions_halogen" exists and is ungrouped; no other "interactions" object left

def test_restore_on_a_large_object_is_fast(tmp_path: Path) -> None:
    # 60 copies of hsg with distinct segi combined by cmd.create into "big" (>= 1e5 atoms);
    # claim 10 atoms through apply_overrides; time restore_overrides: elapsed < 2.0 s
```

- [ ] **Step 2: Run them.** Run `uv run pytest -m live tests/live/test_live_interactions.py -q -k "session_load or recreated or halogen_measurement or large_object"`, unsandboxed. Expected: 4 passed.

- [ ] **Step 3: Lint and types.** Run `uv run ruff check tests && uv run mypy tests/live/test_live_interactions.py`. Expected: clean.

- [ ] **Step 4: Commit.** Run `git add tests/live/test_live_interactions.py`, then `git commit -m "Pin the session-persistent record in live tests"`.

## Stage 2: Output file and adapter tidying

### Task 4: `out` checks, destination modes and umask

**Risk tier:** high — file creation modes and permissions (security surface)

**Depends on:** none

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py`:
  - `_create_private` (~3440);
  - `_replace_file` (~3467-3499);
  - `_write_table` (~3502-3518);
  - `interactions` (~3555-3625), so that `out` is checked before `validate_name`.
- Test: `tests/unit/test_interactions_adapter.py`, around 2140-2230.

**Interfaces:**
- Produces:
  - `_destination_mode(target: Path) -> tuple[str, str]`: returns `(mode, reason)`, where mode is `"replace"`, `"in_place"` or `"refuse"`, and reason is `"Is a directory"` or `"Permission denied"` for refuse and `""` otherwise. It follows the table in spec 2.2, reading `os.stat` and `os.access` on the already-resolved target.
  - `_create_exclusive(path: Path, mode: int) -> TextIO`: the body of `_create_private` with the mode as a parameter. `_create_private(path)` becomes `_create_exclusive(path, 0o600)`.
  - `_write_in_place(table: str, target: Path) -> None`.

**Mirror:** `tests/unit/test_interactions_adapter.py:2140-2230`.

- [ ] **Step 1: Write the failing tests, and update the two umask tests that now change:**

```python
def test_out_must_be_a_path_or_none(monkeypatch):
    # interactions(..., out=5) raises CmdException("out must be a file path");
    # the stub has no distance, pseudoatom or set_name call

def test_out_none_means_no_file(monkeypatch, capsys, temp_dir):
    # out=None behaves exactly as out="" (same printed output, no file written)

@pytest.mark.parametrize(("case", "expected"), [
    ("missing", ("replace", "")), ("dir", ("refuse", "Is a directory")),
    ("fifo", ("in_place", "")), ("readonly", ("refuse", "Permission denied")),
    ("hardlink", ("in_place", "")), ("other_owner", ("in_place", "")), ("plain", ("replace", "")),
])
def test_destination_mode(monkeypatch, case, expected):
    # fake os.stat / os.access results per case; _destination_mode(Path("/x")) == expected

@pytest.mark.parametrize("out", ["/", "<tmp dir>"])
def test_out_directory_is_refused(monkeypatch, capsys, out):
    # printed "could not write <path>: Is a directory", then the table

def test_out_dev_null_reports_no_failure(monkeypatch, capsys):
    # out="/dev/null": no "could not write" in the output

def test_out_symlink_to_dev_null(monkeypatch, capsys, temp_dir):
    # out="link" where link -> /dev/null: no failure, link is still a symlink to /dev/null

def test_out_fifo_receives_the_table(monkeypatch, capsys, temp_dir):
    # os.mkfifo; a reader thread collects; after the run the text equals the table and
    # stat.S_ISFIFO(os.stat(path).st_mode)

@pytest.mark.skipif(os.geteuid() == 0, reason="root can write a 0444 file")
def test_out_read_only_file_is_refused(monkeypatch, capsys, temp_dir):
    # file 0444 with "old": "could not write ...: Permission denied"; content still "old"

def test_out_through_a_hard_link(monkeypatch, capsys, temp_dir):
    # a and b hard-linked; out="a": both read the table; os.stat(a).st_ino == os.stat(b).st_ino

def test_out_file_in_read_only_directory(monkeypatch, capsys, temp_dir):
    # dir 0555 holding a writable file: the file reads the table afterwards (restore 0755 in finally)

@pytest.mark.parametrize(("mask", "mode"), [(0o022, 0o644), (0o077, 0o600)])
def test_new_out_file_follows_the_umask(monkeypatch, capsys, temp_dir, mask, mode):
    # set umask in the test (restore in finally); new out file mode == mode; spill file stays 0o600
```

  - Change `test_new_out_file_is_private` (2185) into the umask test above.
  - In `test_out_staging_file_is_private_while_written` (2212), expect `modes == [0o644]` for a new destination under umask 0o022, and `[0o600]` for an existing one.
  - Keep `test_out_write_never_touches_the_umask`.

- [ ] **Step 2: Run them and see them fail.** Run `uv run pytest tests/unit/test_interactions_adapter.py -q -k "out or umask or destination"`. Expected: the new tests fail.

- [ ] **Step 3: Implement** to spec 2.1-2.3:
  - `interactions` takes `out: str | None = ""`, with its docstring saying `None` means no file. It checks `out` (a `str` or `None`; `None` becomes `""`) before `validate_name`.
  - `_write_table(new=False)` resolves the target with `os.path.realpath` and dispatches on `_destination_mode`.
  - On `replace`, a `PermissionError` from creating the staging file on an existing destination falls back to `_write_in_place`.
  - A `ValueError` becomes `could not write <path>: <error>`.
  - `_replace_file` creates the staging file with `_create_exclusive(temp, 0o666)` when the destination does not exist, and with `0o600` plus the chmod when it does.
  - Update the docstrings that say a new destination stays owner-only.

- [ ] **Step 4: Run the unit tests.** Run `uv run pytest tests/unit -q`. Expected: all pass.

- [ ] **Step 5: Lint and types.** Same command as Task 1 Step 6.

- [ ] **Step 6: Commit.** Run `git add skills/highlighting-interactions/scripts/pymol_interactions.py tests/unit/test_interactions_adapter.py`, then `git commit -m "Write out files by destination kind and follow the umask for new ones"`.

### Task 5: `atom_setting` message, one name check, colour restore

**Risk tier:** standard — rollback behaviour in the atomic re-run

**Depends on:** Task 2, Task 4

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py`:
  - `atom_setting` (~2660-2684);
  - `validate_name` and `interactions_clear` (the name checks);
  - `_roll_back` (~2898-2911) and its callers in `draw`.
- Test: `tests/unit/test_interactions_adapter.py`

**Interfaces:**
- Produces:
  - `_check_name(cmd, name: str) -> None`: the pattern check, and the existing-non-group check (`name {name!r} is an existing object that is not a group`), with today's message text;
  - `_roll_back(cmd, prefix: str, error: Exception, steps: Sequence[Callable[[], None]], *, colours: Callable[[], None]) -> None`.

**Mirror:** `tests/unit/test_interactions_adapter.py:985-999` (`test_commit_failure_rolls_back`).

- [ ] **Step 1: Write the failing tests:**

```python
def test_atom_setting_names_a_missing_atom():
    # stub whose iterate on the probe yields nothing: atom_setting(stub, helper, "m", 7) raises
    # CmdException("no atom with index 7 in m"); the probe object was deleted (a delete call recorded)

@pytest.mark.parametrize("name", ["1bad", "a-b"])
def test_name_messages_match_between_commands(monkeypatch, name):
    # the messages raised by validate_name and interactions_clear for the same bad name are equal;
    # and for a non-group object called "m"

def test_failed_undo_step_still_restores_colours():
    # fail a set_name undo step during rollback: stub.colors equals the colours before the run, and
    # the message lists the leftover _hp_ objects

def test_failed_colour_restore_is_reported():
    # object steps succeed, set_color fails during restore: the message contains "restoring colours failed ("
```

- [ ] **Step 2: Run them and see them fail.** Run `uv run pytest tests/unit/test_interactions_adapter.py -q -k "atom_setting_names or messages_match or colour"`. Expected: failures.

- [ ] **Step 3: Implement** to spec 2.4-2.6. `_roll_back` runs `steps` in order. On the first exception it stops the object steps, as now. Then, in a `finally`, it calls `colours()`, adding `; restoring colours failed (<error>)` to the message when that raises. When only the colours failed, the error raised says so and lists the leftover `<prefix>` objects.

- [ ] **Step 4: Run the unit tests.** Run `uv run pytest tests/unit -q`. Expected: all pass.

- [ ] **Step 5: Lint and types.** Same command as Task 1 Step 6.

- [ ] **Step 6: Commit.** Run `git add skills/highlighting-interactions/scripts/pymol_interactions.py tests/unit/test_interactions_adapter.py`, then `git commit -m "Name a missing atom, share the name check, always restore colours"`.

## Stage 3: Chemistry

### Task 6: Thiazolium N, nitro O and alkyne C-H

**Risk tier:** standard — classifier rules that change rows users see

**Depends on:** none

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py`:
  - `_ring_h_overrides` (~431-475), the chalcogen branch;
  - `_on_saturated_n` (~380-395);
  - `_is_sp_terminal_carbon` (~399-408);
  - `virtual_hydrogens` (~1184-1205), plus the new constant `_SP_CH_LENGTH = 1.06`.
- Modify: `skills/highlighting-interactions/criteria.md`:
  - the hydrogen-count paragraph under Hydrogen handling (~387);
  - the Asp/Glu O metal donor bullet (~201);
  - the **Virtual** bullet (~384).
- Modify: `docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md`: dated corrections for the three rules.
- Test: `tests/unit/test_interactions_hydrogens.py`, `tests/unit/test_interactions_metal.py`, `tests/unit/test_interactions_weak.py`

**Mirror:** `tests/unit/test_interactions_hydrogens.py:1055-1088` and `:1132-1141`; `tests/unit/test_interactions_metal.py:475-486`.

- [ ] **Step 1: Write the failing tests:**

```python
# test_interactions_hydrogens.py
@pytest.mark.parametrize(("charges", "count", "donor"), [({2: 1}, 1, True), ({}, 0, False)])
def test_thiazole_n_counts_one_when_cationic(charges, count, donor):
    # _ring(["S", "C", "N", "C", "C"], [1, 2, 1, 2, 1], charges): hydrogen_count of atom 2 == count; is_donor == donor

def test_n_methylthiazolium_is_unchanged():
    # ring S C N C C with methyl on N(2), N charge +1: the N's count stays at 0

def test_nitro_without_bond_orders_counts_zero():
    # C N O O all single: both O count 0, neither is_donor

def test_nitrate_without_bond_orders_counts_zero():
    # N with three O, all single: each O counts 0

def test_nitrite_ester_o_is_unchanged():
    # C O N O (N with two heavy neighbours), all single: the terminal O count equals today's (1)

@pytest.mark.parametrize("order", [1, 3], ids=["no-orders", "triple"])
def test_terminal_alkyne_gets_a_virtual_h(order):
    # C(0) C(1) C(2) with C0-C1 1.20 A. "no-orders": every bond order 1, so the residue has no bond
    # orders and the length decides. "triple": C0-C1 order 3, which gives the residue bond orders.
    # virtual_hydrogens(s, atoms[0]) is one point 1.06 A from C0, angle C1-C0-H within 0.1 deg of 180;
    # donor_kind == "virtual"

def test_nitrile_carbon_has_no_virtual_h():
    # C#N: virtual_hydrogens(s, c) == []

def test_order_one_ch2_is_not_sp():
    # residue with bond orders, terminal C bonded by order 1 to a C at 1.53 A: _is_sp_terminal_carbon is False

# test_interactions_metal.py
def test_nitro_without_bond_orders_types_anionic_with_note():
    # nitro, all single bonds: donor_type(s, O) == ANIONIC_NOTE (as the bond-order nitro)

# test_interactions_weak.py
def test_alkyne_ch_gives_a_ch_pi_row():
    # terminal alkyne whose C-H axis points at a benzene centroid 3.5 A beyond C: detect_ch_pi gives one row
```

- [ ] **Step 2: Run them and see them fail.** Run `uv run pytest tests/unit/test_interactions_hydrogens.py tests/unit/test_interactions_metal.py tests/unit/test_interactions_weak.py -q -k "thiaz or nitro or nitrate or nitrite or alkyne or nitrile or ch2"`. Expected: the new rule tests fail; the unchanged-behaviour tests pass.

- [ ] **Step 3: Implement** to spec 3.1-3.3:
  - the chalcogen branch returns `(1 if positive else 0, False)`;
  - `_on_saturated_n` adds the three-heavy-neighbour, two-terminal-O test;
  - `_is_sp_terminal_carbon` accepts an order-3 bond when the residue has bond orders;
  - `virtual_hydrogens` returns `[a.coord + 1.06 * unit(a.coord - neighbour.coord)]` for a terminal sp carbon with one H.

  Update the docstrings, `criteria.md`, and the interactions spec corrections.

- [ ] **Step 4: Run the unit tests.** Run `uv run pytest tests/unit -q`. Expected: all pass.

- [ ] **Step 5: Lint and types.** Same command as Task 1 Step 6.

- [ ] **Step 6: Commit.** Run `git status --short`, then `git add skills/highlighting-interactions/scripts/pymol_interactions.py skills/highlighting-interactions/criteria.md docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md tests/unit/test_interactions_hydrogens.py tests/unit/test_interactions_metal.py tests/unit/test_interactions_weak.py`. Check `git diff --cached --stat`, then `git commit -m "Count thiazolium N-H and nitro O without bond orders; place the alkyne H"`.

## Stage 4: Test gaps

### Task 7: Adapter and live test gaps, and band-edge seam tests

**Risk tier:** low — test and test-config changes only

**Depends on:** Task 3, Task 5

**Files:**
- Modify: `tests/unit/test_interactions_adapter.py` (`test_stage_failure_keeps_old_output`, ~970)
- Modify: `tests/live/test_live_pymol_api.py`
- Modify: `tests/live/test_live_interactions.py` (the `support.pymol_script` import)
- Modify: `pyproject.toml` (`[tool.mypy]`)
- Modify: `tests/unit/test_interactions_aromatic.py`
- Test: `tests/unit/test_interactions_core.py`

**Mirror:** `tests/unit/test_interactions_core.py:104-126` (the `UNREACHABLE_ANGLES` tests) and `tests/live/test_live_pymol_api.py:22-40`.

Correction (2026-12-17): the Step 1 probe failed. In headless PyMOL 3.2.0 a distance object's extent stays put after its endpoint moves, renamed or not, through `cmd.translate`, `alter_state` or `load_coords`, even after `rebuild`, `refresh` or `draw`; `get_distance` sees the new position. A headless test therefore cannot show that the distance follows the renamed pseudoatom. Drop the translate extension of `test_distance_keeps_geometry_after_pseudoatom_rename` and do the rest of the task; the report records the probe output, and the backlog item closes as not testable headless.

- [ ] **Step 1: Probe the assumption.** Assumption: with PyMOL's default `dynamic_measures` on, a distance object follows an endpoint moved by `cmd.translate(..., camera=0)`. Validate it via a probe in a headless PyMOL before Step 3; this task does the probe. Write a throwaway script under `$TMPDIR`:
  1. `cmd.fab("AG", "pep")` and `cmd.pseudoatom("p", pos=[10, 10, 10])`;
  2. `cmd.distance("d", "p", "pep and name CA and resi 1")`, then `cmd.set_name("p", "pq")`;
  3. `cmd.translate([1, 0, 0], "pq", camera=0)`;
  4. compare `cmd.get_extent("d")` before and after.

  If the extent does not move, stop and report BLOCKED with the probe output.

- [ ] **Step 2: Write the tests:**

```python
# test_interactions_adapter.py: change the parametrize to (method, n) and add ("distance", 2)
@pytest.mark.parametrize(("method", "n"), [("distance", 1), ("distance", 2), ("pseudoatom", 1), ("set_color", 1), ("disable", 1)])
def test_stage_failure_keeps_old_output(method, n): ...

# test_live_pymol_api.py: extend test_distance_keeps_geometry_after_pseudoatom_rename
#   after the rename: cmd.translate([1, 0, 0], "pq", camera=0); the end of "d"'s extent at the
#   pseudoatom moved by 1.0 in x (abs difference < 1e-3) and the other end did not

def test_get_legal_name_rules(tmp_path):
    # cmd.get_legal_name("b") == "b_"; len(cmd.get_legal_name("a" * 256)) == 255

# test_interactions_core.py
SEAM_CASES = [  # (class, measure, edge, grade at edge, grade 1e-6 below), copied from criteria.md
    ("pi_pi", "t_dcc", 6.0, None, "poor"),
    ("hbond", "dha", 120.0, "poor", None),
    # Remaining rows: one per edge placed by the call sites listed below; the task report lists every row.
]
@pytest.mark.parametrize(("cls", "measure", "edge", "at", "below"), SEAM_CASES, ids=lambda v: str(v))
def test_band_edge_at_the_grading_seam(cls, measure, edge, at, below):
    m = load_script()
    bands = m.CRITERIA[cls][measure]
    assert m.grade_value(bands, edge) == at
    assert m.grade_value(bands, edge - 1e-6) == below
```

  - Copy the grades in `SEAM_CASES` from `criteria.md` by hand. Never compute them from `CRITERIA`.
  - Collect the rows from the `exact=False` (or computed `exact=`) call sites:
    - `tests/unit/test_interactions_polar.py:359`;
    - `tests/unit/test_interactions_sigma_pi.py:227`;
    - `tests/unit/test_interactions_weak.py:226`, `:473`, `:591`;
    - `tests/unit/test_interactions_aromatic.py:446`, `:469`, `:637`.

- [ ] **Step 3: Apply the non-test edits.**
  - `pyproject.toml` `[tool.mypy]` gains `mypy_path = "tests"`.
  - Remove `# type: ignore[import-not-found]` from the `support.pymol_script` import in `tests/live/test_live_interactions.py`.
  - Convert `tests/unit/test_interactions_aromatic.py` to `m = load_script()` throughout, replacing every `detect = load_script().detect_x` form.

- [ ] **Step 4: Run the checks.**
  - `uv run pytest tests/unit -q`: all pass.
  - `uv run pytest -m live tests/live/test_live_pymol_api.py -q`, unsandboxed: all pass.
  - `uv run mypy && uv run mypy tests/live/test_live_interactions.py`: clean.
  - Mutation check: change one seam bound in `CRITERIA` by 0.5 in a scratch edit, confirm exactly one seam row fails, then revert that scratch edit by hand.

- [ ] **Step 5: Commit.** Run `git status --short`, then `git add pyproject.toml tests/unit/test_interactions_adapter.py tests/unit/test_interactions_core.py tests/unit/test_interactions_aromatic.py tests/live/test_live_pymol_api.py tests/live/test_live_interactions.py`. Check `git diff --cached --stat`, then `git commit -m "Close the adapter, live and band-edge test gaps"`.

### Task 8: The `hsg` fixture failure seen once

**Risk tier:** standard — may lead to a fix in the script or the fixture

**Depends on:** Task 3, Task 7

**Files:**
- Modify: `tests/live/test_live_interactions.py` (the `hsg` fixture and `probe`, ~79-120)
- Possibly modify: the file the cause is in, per spec 4.3

**Mirror:** `tests/live/test_live_interactions.py:79-120`.

- [ ] **Step 1: Instrument the fixture.** Make the `hsg` fixture's probe assertion carry the probe's full printed output in its failure message. If `probe` raises `AssertionError` from `result_json` or `run_pymol`, the message already has the output, so only add it where an assertion in the fixture path lacks it.

- [ ] **Step 2: Run the module 30 times as a tracked job.** Write a loop script under `$TMPDIR` that:
  - runs `uv run pytest -m live tests/live/test_live_interactions.py -q` 30 times;
  - writes each exit status and, for a failing run, its full output to a log file;
  - stops after 30 runs.

  The controller starts it through the harness's background option, unsandboxed, and waits on its exit file.

- [ ] **Step 3: Act on the outcome** exactly as spec 4.3 lists it:
  - A cause in the test, fixture or script code: fix it with a test that fails without the fix.
  - An external or unfindable cause: record the failing output and what was ruled out in the task report.
  - A fix that needs a design decision or a change in `src/`: report BLOCKED.
  - All 30 runs passing: the instrumentation is the resolution.

- [ ] **Step 4: Run the checks.**
  - Any new regression test, alone: it passes (and it failed before the fix).
  - `uv run pytest tests/unit -q`: all pass.
  - `uv run pytest -m live tests/live/test_live_interactions.py -q`, unsandboxed: all pass.
  - `uv run ruff format --check skills tests && uv run ruff check skills tests && uv run mypy && uv run mypy tests/live/test_live_interactions.py`: clean.

- [ ] **Step 5: Commit.** Run `git status --short` and stage only `tests/live/test_live_interactions.py` and the files the fix changed, each named. Check `git diff --cached --stat`, then `git commit -m "Make the hsg fixture report its probe output"`.

## Stage 5: Text and backlog

### Task 9: Skill text, spec corrections and the backlog

**Risk tier:** standard — skill text that states behaviour rules users rely on

**Depends on:** Task 1, Task 2, Task 3, Task 4, Task 5, Task 6, Task 7, Task 8

**Files:**
- Modify: `skills/highlighting-interactions/SKILL.md`
- Modify: `docs/hyperpowers/specs/2026-12-16-interactions-backlog-design.md`
- Modify: `docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md` (adapter corrections not made in Task 6)
- Delete: `BACKLOG.md`

- [ ] **Step 1: Update `SKILL.md`** per spec Stage 5:
  - claims survive `.pse` save and load, and clear works after a session load;
  - the ownership rule, the name-collision refusal, and the two limits (a re-created same-name measurement; a merge load replaces the list);
  - copies made with `cmd.create` carry claims;
  - new `out` files follow the umask, with the `in_place` and `refuse` cases.

  Remove any sentence that says the record is lost on restart or session load.

- [ ] **Step 2: Add the dated corrections** to the first backlog spec:
  - 3.2: atom claims replace the registry;
  - 3.3: list-based ownership, the record condition and the collision refusal;
  - 3.4: destination modes and the umask;
  - Decision 2: the record is no longer lost on session load;
  - Out of scope: persisting the record is now done.

  Add the matching adapter corrections to the interactions spec.

- [ ] **Step 3: Check the backlog.** Confirm every `BACKLOG.md` item is done by name against Tasks 1-8, then `git rm BACKLOG.md`. An item not done stays, with a line saying why, and the file stays.

- [ ] **Step 4: Run the checks.** Run `uv run pytest tests/unit -q && uv run ruff check skills tests`. Expected: all pass and clean. Then `grep -n "lost on restart\|no record of backbone changes" skills/highlighting-interactions/SKILL.md`. Expected: no line saying the record is lost on a session load.

- [ ] **Step 5: Commit.** Run `git status --short`, then `git add skills/highlighting-interactions/SKILL.md docs/hyperpowers/specs/2026-12-16-interactions-backlog-design.md docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md` (the `git rm` of `BACKLOG.md` is already staged). Check `git diff --cached --stat`, then `git commit -m "Describe the session-persistent record and clear the backlog"`.
