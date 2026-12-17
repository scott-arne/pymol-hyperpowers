# Interactions backlog, third round: design

Date: 2026-12-17. Status: approved design, spec under review.

This spec clears `BACKLOG.md` as it stands at commit 706432f (11 entries). It amends three specs, which stay the reference for everything this spec does not change:

- `docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md` (the interactions spec);
- `docs/hyperpowers/specs/2026-12-16-interactions-backlog-design.md` (the first backlog spec);
- `docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md` (the second backlog spec).

A task that changes a rule one of them states adds a dated correction there, `Correction (2026-12-17, backlog 3): ...`, so each spec still describes the classifier as built.

## Goal

Settle every `BACKLOG.md` entry: three behaviour changes (Stage 1), seven test changes (Stage 2), and one entry dropped with no change (Decisions). The last task deletes `BACKLOG.md`.

## Global Constraints

- The classifier script `skills/highlighting-interactions/scripts/pymol_interactions.py` stays a single stdlib-only file that runs on Python 3.10.
- `src/pymol_hyperpowers/` does not change.
- Python code passes `uv run ruff format --check`, `uv run ruff check` and `uv run mypy` on the files it touches.
- Docstrings are reStructuredText. No emojis anywhere.
- Live tests start their own headless PyMOL processes. No test and no task touches a PyMOL session the user has open, and no task calls the pymol MCP tools.
- Unit tests: `uv run pytest tests/unit -q`. Live tests: `uv run pytest -m live -q` (they need an unsandboxed shell).

## Stage 1: Behaviour changes

### 1.1 A run that draws nothing leaves no list entry

Backlog entry "Empty run leaves an empty drawn list". Today a run of `interactions` that draws nothing publishes `{name: []}` into `cmd._pymol.session.hp_interactions`, and the entry stays until a later call prunes it.

After this change, a run that publishes with no drawn objects removes the name's entry (the call that records the list passes `None` when the sorted list is empty), so no run leaves an empty list for its own name. An empty list already in a loaded session is read and pruned as today. A run that draws something records its sorted list as before. Unit test: after a run whose selections give no interactions, `_drawn_lists(cmd)` has no key for the name, including when an earlier run of the same name had recorded a list.

This amends the second backlog spec, section 1.2 ("after each run that publishes, ... maps the name to the sorted list of objects the run drew"), and the matching correction in the interactions spec's `name` parameter.

### 1.2 `name=sele` says the name is reserved

Backlog entry "name=sele message when a sele selection exists". Today `validate_name` runs `_check_name` (identifier pattern, then "existing object that is not a group") before the reserved-word check, so `name=sele` with a selection called `sele` present reports `name 'sele' is an existing object that is not a group`.

After this change, `validate_name` checks, in this order: the identifier pattern; the reserved words (`all`, `none`, `sele`, `enabled`, `visible`, `center`, `origin`, any case), raising `name '<name>' is reserved by PyMOL; choose another name`; then the existing-object-not-a-group rule; then the rest as today. `interactions_clear` is unchanged: it never checked reserved words, and `interactions_clear all` stays a harmless "nothing to clear". Unit tests: with a selection `sele` present, `validate_name(cmd, "sele")` raises the reserved message; `validate_name(cmd, "m")` with a molecule `m` still raises the not-a-group message.

### 1.3 Writing in place is bound to the file that was classified

Backlog entry "Narrow the out destination race". Today `_destination_mode` stats the destination, and `_write_in_place` later opens the path with `open(target, "w")`, which follows a symlink and opens whatever entry is there by then. A process that can write the destination's directory could swap the entry in between, for example to a hard link to another file the PyMOL user can write.

After this change:

- `out` keeps its current resolution: `_write_table` resolves the path with `os.path.realpath`, so a symlink that is already there when the command starts is followed and its target receives the table. What follows concerns the resolved target changing after that.
- `_write_table` reads the resolved target's `os.stat` once (`None` when it does not exist) and passes it to `_destination_mode(target, info)` and, for the in-place mode, to `_write_in_place(table, target, info)`. `_destination_mode` makes its decision from `info` and no longer stats the path itself; its result is still `(mode, reason)`. The stat runs inside `_write_table`'s existing `try`, so an `OSError` or a `ValueError` from it (a path holding a NUL character) is still reported as `could not write <path>: ...`.
- `_write_in_place(table: str, target: Path, expected: os.stat_result) -> None` opens the path with `os.O_WRONLY | O_NOFOLLOW | O_BINARY` and without `O_CREAT` (`O_NOFOLLOW` is `getattr(os, "O_NOFOLLOW", 0)`, so Windows gets 0; `O_BINARY` is `getattr(os, "O_BINARY", 0)`, as in `_create_exclusive`, so the C runtime on Windows does not translate newlines a second time after the text wrapper). It then compares `os.fstat` of the open descriptor with `expected` by `st_dev` and `st_ino`. On a mismatch it closes the descriptor, writes nothing, and raises `OSError("destination changed before writing")`, which `_write_table` reports as `could not write <path>: destination changed before writing`. On a match it truncates the file only when `fstat` says it is a regular file (a FIFO or device is never truncated), then writes the table through the descriptor.
- `_replace_file(table: str, target: Path, existing: os.stat_result | None) -> None` takes the stat `_write_table` read instead of reading its own, and uses it both for the mode it keeps and, when the directory refuses the staging file and `existing` is not `None`, as `expected` for its in-place fallback. So the fallback is bound to the same file the classification saw.
- A symlink swapped in at the resolved target after classification makes the open fail with `ELOOP` where `os.O_NOFOLLOW` exists (macOS, Linux), reported as `could not write <path>: <strerror>`. Where it does not exist (Windows), the open follows the link and the identity check refuses it, since the link's target is a different file. A destination deleted after classification makes it fail with `FileNotFoundError`, reported the same way; nothing is created.
- Correction (2026-12-17, backlog 3, task 2 review): when `expected` is not a FIFO, the open also carries `O_NONBLOCK` (`getattr(os, "O_NONBLOCK", 0)`), so a FIFO with no reader swapped in after classification fails at once with `ENXIO` instead of blocking before the identity check; blocking mode is restored with `os.set_blocking(fd, True)` once the check passes. A destination classified as a FIFO is still opened blocking.
- The atomic replacement path does not change. `rename` replaces the directory entry and never follows a symlink, so an entry swapped in there is replaced, and only an entry the other process just created is lost.

Unit tests, each on a real temporary directory:

- a symlink put at the path after classification is refused, and the symlink's target is unchanged;
- a different file put at the path after classification (a new inode) is refused, and that file is unchanged;
- a `replace` decision followed by a new file swapped in at the path and a staging `PermissionError` (patched on `_create_exclusive`) is refused by the fallback's identity check, and the swapped-in file is unchanged;
- the symlink test runs where `os.O_NOFOLLOW` exists; a second test patches `O_NOFOLLOW` to 0 and checks that the identity check refuses the swapped symlink as well;
- a FIFO destination is opened without truncation: the test checks that `os.ftruncate` is not called for it, by patching `os.ftruncate` (the test first opens a reader with `O_RDONLY | O_NONBLOCK`, so the writer does not block);
- a destination deleted after classification is reported as `could not write` and not re-created;
- with `os.O_BINARY` patched to an unused bit, the flags `_write_in_place` passes to `os.open` include that bit;
- the existing in-place tests (a hard-linked file, `/dev/null`, another owner's file where the platform allows) still pass, now through the descriptor.

This amends the second backlog spec, section 2.2 ("`in_place` opens the destination with `open(target, "w")`"), and the matching `out` correction in the interactions spec and the first backlog spec.

## Stage 2: Test changes

No code under `skills/` changes in this stage.

### 2.1 The re-created hydrogen test tells "left alone" from "restored"

Backlog entry "Re-created H live test does not discriminate". The live test that deletes and re-creates a claimed hydrogen before `interactions_clear` sets the new hydrogen's `cartoon_side_chain_helper` to 1 before the clear and asserts it is still 1 after it. Restoring it to inherit would read differently, so the test fails if the clear touches an atom whose claim was lost.

### 2.2 The large-object restore test counts the atoms it touches

Backlog entry "Loose bound on the large-object restore test". `test_restore_on_a_large_object_is_fast` keeps its 2.0 s bound as a backstop and adds an exact measure. Inside the probe, before the restore, it wraps `cmd.iterate`, `cmd.alter`, `cmd.set` and `cmd.unset` so each call adds `cmd.count_atoms(<its selection>)` to a total before calling the original (the selection is the first argument of `iterate` and `alter`, the second of `unset`, the third of `set`). It asserts the total during `restore_overrides` is at most 5 times the claimed atom count (10 atoms, so at most 50), while the object has at least 100,000 atoms. A restore that walks the whole object fails on the count on any machine.

### 2.3 A NUL in `out`

Backlog entry "Untested NUL path in out". A unit test runs `interactions` with `quiet=1` and `out` containing `"\0"`, and asserts that it raises `CmdException` whose message starts `could not write `, that the output group was drawn before the raise, and that no automatic spill file is written.

### 2.4 The missing-atom path of `atom_setting`

Backlog entry "Missing-atom atom_setting test gaps".

- The unit test's stub returns a concrete name from `get_unused_name("_atom_setting")` (`_atom_setting01`), and its `create` records the name and creates an empty object under it. `test_atom_setting_names_a_missing_atom` asserts that `create` and the one `delete` both name `_atom_setting01`.
- A new live test calls `atom_setting(cmd, "cartoon_side_chain_helper", "hsg", 999999)` on the 1hsg fixture and asserts `CmdException` with the message `no atom with index 999999 in hsg`, and that no object whose name starts with `_atom_setting` remains.

### 2.5 Cationic thiazolium rows are pinned

Backlog entry "Pin the cationic thiazolium chalcogen and anion-pi rows". Two unit tests, each with a control:

- An N-protonated thiazolium ring with a carboxylate O over its centroid inside the anion-pi distance gives no `anion_pi` row; the same geometry with a neutral thiazole (pyridine-type N, no H) gives one. Criteria: only rings with a pyridine-type N (in the ring, two ring neighbours and no H) or at least two F substituents are electron-poor (criteria.md, Anion-pi).
- An N-protonated thiazolium S with an acceptor on its sigma-hole axis inside the chalcogen distance gives no `chalcogen` row; the same geometry with a neutral thiazole gives one (criteria.md requires a pyridine-type N with no H in the ring).

Ring perception takes five- and six-membered rings (`_RING_SIZES = (5, 6)`), so the five-membered pair is the test. If a neutral control gives no row, the fixture or the detector is diagnosed; the pair is never swapped for another ring.

Correction (2026-12-17, backlog 3, plan): the chalcogen bullet is already met by `test_chalcogen_ignores_a_positively_charged_ring_n` in `tests/unit/test_interactions_sigma_pi.py`, which uses the same thiazole fixture with `n_charge=1` and a neutral control, so only the anion-pi test is added.

### 2.6 Style leftovers in the aromatic tests

Backlog entry "Test style leftovers in the aromatic tests". The inline `load_script()` call in `tests/unit/test_interactions_aromatic.py` (at line 253 when this spec was written) uses the module's shared script fixture as the other tests in that module do. In `test_stage_failure_keeps_old_output`, the generator variable that shadows the parameter `n` gets its own name.

### 2.7 The probe's re-raise branches

Backlog entry "Untested probe re-raise branches". These tests must not carry the `live` marker: a mocked test that passes under `-m live` would count toward `LIVE_PASSED` in `tests/conftest.py` and hide a run where PyMOL was never found.

- The body of `probe` and `_printed` moves from `tests/live/test_live_interactions.py` to `tests/support/pymol_script.py` as `probe_script(script: str, tmp_path: Path, timeout: float = 120) -> Any` (it runs the whole script it is given) and a private `_printed(tmp_path)`. The live module keeps `probe(tmp_path, body, timeout=120)` as a one-line call, `probe_script(PRELUDE + body, tmp_path, timeout)`, so its tests do not change.
- A new unit module `tests/unit/test_pymol_script_probe.py` (no `live` marker) monkeypatches `support.pymol_script.run_pymol`:
  - it raises `subprocess.TimeoutExpired` after the test writes `probe.out` in `tmp_path` with known text: `probe_script` raises `AssertionError` whose message contains `timed out` and that text;
  - it returns output whose result line is not valid JSON: `probe_script` raises `AssertionError` whose message contains `is not valid JSON` and the output.

## Stage 3: Backlog

The last task deletes `BACKLOG.md` with `git rm`, since every entry is settled.

Correction (2026-12-17, backlog 3, final review): the 11 entries are settled and that file was deleted; a new `BACKLOG.md` holds only the four Minor items this round's reviews deferred.

## Decisions

- **The earlier build's in-memory registry is not migrated or documented.** Backlog entry "Mid-session upgrade from the earlier build": a PyMOL process that ran the earlier override-registry build and then loads the current script records prior 0 for the atoms the old build changed. That build lived only on `main` between 2026-12-16 and 2026-12-17 and is in no tagged release (v0.3.0 has no interactions skill; v0.4.0 has atom claims), so only a PyMOL session left open since then can reach it, and restarting PyMOL clears it. Rejected: a SKILL.md note (every reader would see advice about a build they never had) and migrating the old registry into claims (code and tests for a case no release can reach).
- **`interactions_clear` keeps not checking reserved words.** Rejected: moving the reserved-word check into the shared `_check_name`, which would make `interactions_clear all` raise where it now reports nothing to clear.
- **Only the in-place write is hardened.** Rejected: re-checking the destination before the atomic rename, which narrows nothing a rename does not already make harmless.
- **The time bound stays beside the atom count.** Rejected: replacing it, which would drop a check that still catches a slow restore for another reason; and a large-versus-small timing ratio, which depends on the machine.

## Out of scope

- Any change to detection, grading or drawing.
- Tagging a release; that is a separate request.
