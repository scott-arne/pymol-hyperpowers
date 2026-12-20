# Name-keyed reruns and the styling backlog

Approved by the user 2026-12-19 in brainstorming. This spec changes one rule of [2026-12-17-styling-skills-design.md](2026-12-17-styling-skills-design.md) (the re-run rule under "Owned output and names") and clears every entry in `BACKLOG.md`: 39 from the styling plan and 4 from the interactions plans. Everything else in the styling spec stands.

## Global constraints

- `skills/styling-core/scripts/pymol_styling.py` and `skills/highlighting-interactions/scripts/pymol_interactions.py` stay single files, standard library only, running on Python 3.10 and PyMOL's bundled Python.
- Checks that must pass at the end of every stage: `uv run --locked pytest -q`, `uv run --frozen ruff format --check src tests skills`, `uv run --frozen ruff check src tests skills`, `uv run --frozen mypy`. Stages that touch PyMOL behaviour also run the live suite outside the sandbox: `uv run --locked pytest -m live -q`.
- Version: 0.6.0, set with `vrzn bump minor -y`, because `name=` changes behaviour.
- A backlog entry is removed from `BACKLOG.md` in the commit that resolves it. At the end `BACKLOG.md` holds only entries added by this plan's own reviews.

## Stages

The plan runs these stages in order. Each ends with the global checks passing; stages 1 to 4 and 6 also run the live suite.

1. Reruns keyed by `name=`: all of Part 1, including the record upgrade, framing, `ts_relabel`, the skills text and the backlog entry "Tests for ESP carve and name switch".
2. Core correctness: the "Core correctness" entries below.
3. Surfaces and ESP: the "Surfaces and ESP" entries.
4. Transition states and lattices: the "Transition states and lattices" entries.
5. Interactions: the "Interactions" entries.
6. Performance: the benchmark, then the conditional fix.
7. Release: `vrzn bump minor -y` to 0.6.0, `uv lock --offline`, the README's styling section updated for name-keyed reruns, and a check that `BACKLOG.md` holds no entry from before this plan. It runs after every other stage.

Stage 1 comes first because stages 2 to 4 touch the same functions (`claim`, `replace_outputs`, `style_esp`, `ts_bond`, `style_lattice`) and their tests should be written against the new keys. Stages 2 to 6 do not depend on each other.

## Part 1: reruns keyed by `name=`

### The rule

The styling record files each owned output under its target object and a command key. Today the key is the command (`style_surface`, `style_esp`, `style_esp_ramp`, `style_ts`, `style_lattice`, `ts_bond:<low>-<high>`, and the `ts_bond` group key), so a rerun on the same object replaces the previous output whatever `name=` says.

From now on the key carries the base name when it differs from the target:

- `key = command` when `name=` is empty or equals the target object's name;
- `key = f"{command}@{base}"` otherwise, where `base` is the stripped `name=` value.

A rerun replaces only the outputs filed under the same key. So `style_surface 1m17` then `style_surface 1m17, name=pocket` leaves both `1m17_surf` and `pocket_surf`; rerunning either replaces only that one. One helper computes the key, and every creating command calls it before `claim` and `replace_outputs`.

### Upgrading 0.5.0 records

Version 0.5.0 already accepted `name=` but filed those outputs under the plain key, so after the change a rerun under the same name would find its own earlier output filed under another key and `claim` would refuse it. The record is therefore upgraded once, when it is read:

- `RECORD_VERSION` becomes 2. `read_record` upgrades a record whose version is 1 or missing before returning it.
- For each owned entry, the base is inferred from the output name with `^(?P<base>.+)_(?:surf|carve|esp_map|esp_ramp|esp_iso|vdw|ts|ts_\d+|mates|iface_asu|iface_mate|m\d{2}(?:00|01|-1){3})$`, whose last alternative is the lattice mate code `_MATE_CODE` (`<base>_m0300-1-1`). When the name matches and the base differs from the entry's target, the entry's command becomes `f"{command}@{base}"`. When the base equals the target, or the name matches no suffix, the entry keeps its plain key.
- The `ts_pairs` metadata needs no change: it maps output names to atom ids, and the names stay the same.

Tests: a version-1 record holding `1m17_surf` and `pocket_surf`, both under `style_surface`, upgrades to `style_surface` and `style_surface@pocket`; a rerun of `style_surface 1m17, name=pocket` then replaces `pocket_surf` and leaves `1m17_surf`; a rerun without `name=` replaces `1m17_surf` and leaves `pocket_surf`. The same for one `ts_bond` pair (`x_ts_1` with base `x`) and one named lattice set (the group `p_mates` with members `p_m0300-1-1` and `p_m02000000`, base `p`): after the upgrade a rerun of `style_lattice` with `name=p` replaces the group and both members and leaves an unnamed lattice set of the same object in place.

### Per command

- `style_surface`: the surface copy and the carve selection use the key.
- `style_esp`: the map, the isosurface and the ramp use the key (`style_esp@<base>`, `style_esp_ramp@<base>`). The surface it colours is `<base>_surf`, created as today when missing. The cleanup of old ramps considers only ramps under the same key, so two surfaces can carry different ESP ranges at once.
- `ts_bond`: the pair key becomes `ts_bond:<low>-<high>@<base>` and the group key gains `@<base>` the same way. Drawing a pair under a new `name=` adds a second distance object in the `<base>_ts` group and leaves the first one where it was. `_ts_pair_name` looks up the pair under its own key only. When `ts_bond` updates the object's `ts_pairs` metadata, it removes only the entry for the output it replaced, not every entry for the same atom pair.
- `ts_relabel`: a recorded pair is kept and relabelled when its owned entry's key is `ts_bond:<id1>-<id2>`, with or without an `@<base>` suffix; today only the plain key is accepted, so named pairs would be forgotten.
- `style_ts` and `style_lattice`: the same rule, for all their owned outputs (`<base>_vdw`; `<base>_mates` and its members, `<base>_iface_asu`, `<base>_iface_mate`).
- Framing: `carved_surface(cmd, obj)` returns every carved `style_surface` output of `obj` under any key, as a list of `(surface, carve, cutoff)`, and `_clear_carved_surfaces` moves the front clip plane in front of all of them. A surface that fails its ownership check is skipped, not a reason to return nothing.

### What stays shared

Changes to the target object itself are not outputs and are not keyed. The last run wins for: atom colours, `vdw` and representation masks (`style_ts`), object-level settings, the unit cell shown or hidden (`style_lattice`) and the target's enabled flag. Their originals are still recorded once, on first change, so `style_clear` and `style_reset` restore them as before.

`style_clear <obj>` and `style_reset` delete every owned output of the object under every key.

### Skills

- `styling-surfaces`: the sentence saying an earlier surface is replaced and to use `create` for a second one is replaced by the rule above, with the `name=pocket` example. It also says that a `style_esp` rerun under the same key replaces the earlier map, ramp and isosurface (the late item left from the styling finish).
- `styling-core`: where it describes reruns and `name=`, the same rule in one sentence, and the shared-state list above in one sentence.
- `styling-transition-states` and `styling-lattices`: one sentence each on drawing a second set under another `name=`.

### Tests

Unit tests in the existing styling test files:

- `style_surface` twice with different `name=` leaves both surfaces, both owned; a third run with the first name replaces only the first.
- `style_surface` with and without `name=` equal to the object's name files under the same key.
- `style_esp` on two names leaves two ramps with different ranges; rerunning one leaves the other's ramp and map in place; `style_esp` colours a surface that `style_surface` made with `carve=` and keeps the carve (backlog: "Tests for ESP carve and name switch").
- `ts_bond` on one pair under two names leaves two distance objects in two groups, both in `ts_pairs`; rerunning under the first name replaces only its object and its metadata entry; `ts_relabel` relabels both.
- `style_ts` under two names leaves `<obj>_vdw` and `<name>_vdw`; rerunning one name replaces only its shell, and rerunning it with `vdw_shell=0` removes only that name's shell.
- `style_lattice` under two names leaves both sets of mates; rerunning one name replaces only that name's mates and interface objects.
- Framing with two carved named surfaces of one object clears the front clip plane for both.
- `style_clear` and `style_reset` delete outputs under every key.

One live test: two named surfaces of one object exist after both runs and both go after `style_reset`.

## Part 2: the backlog

Each entry below names its `BACKLOG.md` heading and the required result.

### Core correctness (`pymol_styling.py`)

- **Adding atoms to a styling output orphans it.** A molecule output is owned when at least one of its atoms carries its token and no atom carries a different token. Atoms with no token (added by `h_add`) no longer make it foreign. Tests: `h_add` on an owned surface copy keeps it owned and `style_reset` deletes it; an object whose atoms carry two different tokens is foreign.
- **set_name that acts then raises escapes undo.** When `set_name` raises, the code checks which of the old and new names exist and records the rename for undo if it happened. Test: a stub `set_name` that renames and then raises leaves the original name after rollback.
- **style_clear reports restored with nothing to restore.** With no record entry and no owned output, `style_clear <obj>` prints `style_clear: nothing recorded for <obj>`.
- **First-touch drop skips its note.** The "changed since styling created it, left in place" note is printed on the first-touch drop path too.
- **style_chains repeat warning ignores quiet.** The repeated-palette warning is suppressed by `quiet=1`.
- **Reset and clear do not name deleted outputs.** `style_reset` and `style_clear` print the names of the objects they restored and the outputs they deleted, after the existing summary line, one line each: `restored: a, b` and `deleted: a_surf, a_carve`. A line with nothing to list is left out.
- **parse_switch rejects Python bools.** `parse_switch` accepts `True` and `False`.
- **Focal blur averages alpha as a colour channel.** `style_blur` averages colour weighted by alpha (premultiplied) and averages alpha on its own; a pixel transparent in every frame stays transparent. Test on synthetic frames with a transparent border.
- **Tests for parse_number ranges and parse_choice casing**, **Transaction rollback test covers four methods** (every recording method of `Transaction` gets a rollback case), **Baseline tests for colour space and background**, **StubCmd atom filter handles one filter** (the stub accepts a list of filters combined with `and`), **rotate_xy test is partly circular** (expected values computed by hand in the test), **\_\_class\_\_() hack in the complex tests** (a named fixture), **Tests for note_on_screen owners and style_grid chains=1**, **Palette-order fixture with a ligand-only chain**, **Namespace guard does not compare shared values** (the guard asserts the shared names are equal in both scripts): add or fix the tests as the heading says.
- **1HSG coverage live assertion is close to its limit.** The live test asserts that the transparency decision matches the coverage the command reports, instead of a fixed outcome at 0.367 against a 0.30 limit.

### Surfaces and ESP

- **run_apbs takes the first .dx file.** `run_apbs` reads the `write pot dx <stem>` line from the APBS input that `pdb2pqr30` wrote and returns `<stem>.dx`; a missing file is an error naming it.
- **Unbounded wait after the APBS output drain.** The `proc.wait()` after closing the pipes takes a timeout of `_DRAIN_SECONDS`; when it expires, the command reports the process id it could not reap and continues.
- **style_esp prints au for source=map.** For `source=map` the printed range carries no unit, followed by `(map units)`. `source=apbs` keeps `kT/e`.
- **restore_ramp always disables the ramp.** The ramp's enabled flag is recorded before the change and restored as it was.
- **Unguarded on_commit ramp delete.** Moot once reruns are keyed by `name=`: each target and key has one ramp name, so no old ramp is left to delete, and the unreachable delete was removed.
- **Live APBS test timeout above pytest's default.** The two live tests that pass `timeout=600` carry `@pytest.mark.timeout(660)`.
- **Wall-clock APBS tests.** The tests use an injected clock or fake process instead of real sleeps.
- **Borrowed-map assertion is narrow.** The `source=map` test checks the borrowed map's name, type, extent and that it is not on the owned list after the run and after `style_reset`.

### Transition states and lattices

- **ts_relabel raises for a deleted atom.** A recorded pair with a missing atom is skipped with `ts_relabel: <pair> skipped, atom <id> no longer exists`; the other pairs are relabelled. Test includes rollback when a later pair fails.
- **style_clear test for the vdw restore**, **Live test for a non-single bond after clear and reset**, **Live label test checks only length and z** (also checks the label text equals the distance to two decimals, and its position is off the bond axis), **Test that the shell keeps every hydrogen**: add the tests.
- **Lattice rerun and rollback tests**, **Lattice cell rollback and style_clear tests**, **Test the lattice mate tie rule**: add the tests.
- **Cutaway-then-interface test starts from interface.** The test starts from a fresh cutaway run.

### Interactions (`pymol_interactions.py`)

- **Pin that interactions_clear accepts reserved words.** Test that `interactions_clear all` is accepted.
- **Clearer message for a FIFO swapped in before an in-place write.** `ENXIO` from the non-blocking open of a destination classified as a regular file reports `destination changed before writing`.
- **lstat the resolved out target.** `_write_table` uses `os.lstat` on the resolved target for the identity check.
- **Prefix tests for ring, charged-group and amide labels.** Add the tests.
- **A FIFO destination swapped for another readerless FIFO blocks.** Closed with no code change: the entry is removed, and `docs/hyperpowers/decisions/2026-12-19-a-readerless-fifo-table-destination-is-opened-blocking.md`, committed with this spec, explains why.

### Performance

- **Batch bond-level settings** and **copied_atom_records scans every molecule.** A benchmark script, `tests/perf/bench_styling.py` (not collected by pytest, whose files start with `test_`), runs in headless PyMOL with `pymol -cqk tests/perf/bench_styling.py` and prints one line per measurement: `<name>: median <s> s over 5 runs`. Each measurement makes one warm-up run, then five timed runs with `time.perf_counter`, and reports the median.
  - `set_bonds`: load `tests/data/5t35.cif.gz`, then time one `Transaction` that calls `tx.set_bonds("stick_radius", 0.15, "polymer")` and commits, followed by `style_reset`; the line also prints the bond count.
  - `copied_atom_records`: load `tests/data/1ubq.cif.gz`, run `style_chains 1ubq` so its atoms carry styling properties, make 200 `create` copies, then time `copied_atom_records` alone.
  - Assumption: both medians are at most 1.0 s, validate via that script. A median over 1.0 s brings in the matching fix: one `set_bond` per selection pair when the values are uniform, or a scan limited to objects carrying `p.hp_st_*` properties. Either way, the script's output goes in the commit message of the commit that closes or fixes the entries, and the script stays in the repository.

## Decisions

1. **Reruns are keyed by name=.** A rerun replaces only outputs under the same target, command and base name, for all five creating commands. Rejected: keying only the surface commands (the commands would disagree about `name=`) and a `keep=1` flag (a new argument on five commands, and a second output still needs a different name).
2. **0.5.0 records are upgraded once, on read.** Named outputs from 0.5.0 sit under the plain key, so without an upgrade a rerun under the same name is refused. The base is inferred from the output name's known suffix. Rejected: no migration (breaks named reruns in old sessions) and asking users to run `style_reset` after upgrading (loses their styling).
3. **Object-level state is shared between named runs, last run wins.** Keying it would mean two recorded originals for one setting. Rejected: per-name copies of object settings, which PyMOL cannot show at once anyway.
4. **Ownership tolerates untokened atoms.** An output stays owned when atoms without a token are added, and becomes foreign only when an atom carries another output's token. Rejected: re-tokening on every command (misses `h_add` run between commands) and documenting the order only (the backlog entry's status quo).
5. **Readerless FIFO swap stays blocking.** Rejected: a non-blocking open with a retry window, which turns a late-starting reader into an error to defend against a hostile local process that can write nothing anyway.
6. **Performance fixes need a measurement.** Rejected: fixing both on sight (changes rollback code with no evidence) and closing both unmeasured.
