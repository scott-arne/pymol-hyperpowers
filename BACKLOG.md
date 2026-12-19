# 2026-12-17: Pin that interactions_clear accepts reserved words

`validate_name` now refuses reserved selection words such as `all` before anything else, but `interactions_clear` deliberately keeps not checking them (spec decision 2). No test pins that `interactions_clear all` is still accepted, so a later change could start refusing it unnoticed.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md), Task 1 of plan 2026-12-17-interactions-backlog-3

# 2026-12-17: Clearer message for a FIFO swapped in before an in-place write

When the in-place `out` destination is replaced by a FIFO with no reader after classification, the non-blocking open fails with `ENXIO` and the user sees `could not write <path>: Device not configured` rather than `destination changed before writing`. Nothing is written either way; only the message is unclear.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md), Task 2 of plan 2026-12-17-interactions-backlog-3

# 2026-12-17: A FIFO destination swapped for another readerless FIFO blocks

A destination classified as a FIFO is opened blocking, as writing to a named pipe normally is. If another process swaps it for a different FIFO with no reader, the open blocks until a reader attaches; the identity check still refuses the write once it opens. Opening it non-blocking would need a policy for waiting on the user's own pipe.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md), Task 2 of plan 2026-12-17-interactions-backlog-3

# 2026-12-17: lstat the resolved out target

`_write_table` reads `target.stat()`, which follows links. On Windows, where `O_NOFOLLOW` is absent, a symlink swapped in between `os.path.realpath` and that stat would be followed by both the stat and the open, so the identity check would match it. `os.lstat` would close that window; creating symlinks on Windows needs privilege.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md), final review of plan 2026-12-17-interactions-backlog-3

# 2026-12-19: parse_switch rejects Python bools

`parse_switch` in `skills/styling-core/scripts/pymol_styling.py` accepts only string flags, so a Python caller passing `True` or `False` gets a refusal. Every internal caller passes strings today.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 1 of plan 2026-12-17-styling-skills

# 2026-12-19: Tests for parse_number ranges and parse_choice casing

No unit test covers `parse_number` accepting values inside its range or `parse_choice` matching choices case-insensitively.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 1 of plan 2026-12-17-styling-skills

# 2026-12-19: Transaction rollback test covers four methods

The styling transaction rollback test exercises only four of the `Transaction` recording methods; the others roll back by the same mechanism but are not pinned.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 2 of plan 2026-12-17-styling-skills

# 2026-12-19: Baseline tests for colour space and background

`_colour_space` defines its probe at call time, and no unit test checks that `style_reset` restores the colour space and background baselines.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 2 of plan 2026-12-17-styling-skills

# 2026-12-19: Batch bond-level settings

`Transaction` records and applies bond-level settings with one `set_bond` call per bond, which is slow on large selections.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 2 of plan 2026-12-17-styling-skills

# 2026-12-19: copied_atom_records scans every molecule

`copied_atom_records` iterates every molecule object to find `create` copies carrying styling properties, which is slow in sessions with many objects.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 2 of plan 2026-12-17-styling-skills

# 2026-12-19: set_name that acts then raises escapes undo

If PyMOL's `set_name` renames an object and then raises, the rename is not undone by the transaction rollback.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 3 of plan 2026-12-17-styling-skills

# 2026-12-19: style_clear reports restored with nothing to restore

`style_clear <obj>` prints "restored" for an object that has no record entry, which misleads the reader.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 3 of plan 2026-12-17-styling-skills

# 2026-12-19: First-touch drop skips its note

When a transaction's first touch drops a replaced output's stale entries, the "changed since styling created it" note is not printed.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 3 of plan 2026-12-17-styling-skills

# 2026-12-19: style_chains repeat warning ignores quiet

The repeated-palette warning from `style_chains` prints even with `quiet=1`.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 4 of plan 2026-12-17-styling-skills

# 2026-12-19: StubCmd atom filter handles one filter

The unit-test `StubCmd` `_ATOM_FILTER` supports only one filter expression, which limits what selection tests can model.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 4 of plan 2026-12-17-styling-skills

# 2026-12-19: rotate_xy test is partly circular

The framing `rotate_xy` unit test derives part of its expectation from the code under test.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 5 of plan 2026-12-17-styling-skills

# 2026-12-19: Focal blur averages alpha as a colour channel

`style_blur` averages the alpha channel the same way as colour, which can darken edges of frames with transparent backgrounds.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 6 of plan 2026-12-17-styling-skills

# 2026-12-19: __class__() hack in the complex tests

`tests/unit/test_styling_complex.py` builds a stub variant with a `__class__()` call rather than a named fixture.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 7 of plan 2026-12-17-styling-skills

# 2026-12-19: Tests for note_on_screen owners and style_grid chains=1

No unit test covers `note_on_screen` replacing an owner's colours or `style_grid chains=1`.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 7 of plan 2026-12-17-styling-skills

# 2026-12-19: 1HSG coverage live assertion is close to its limit

The live 1HSG `style_complex` test relies on ligand coverage 0.367 against the 0.30 auto-transparency limit, so a framing change could flip it.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 9 of plan 2026-12-17-styling-skills

# 2026-12-19: Palette-order fixture with a ligand-only chain

No fixture checks the chain palette order when one chain holds only a ligand.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 10 of plan 2026-12-17-styling-skills

# 2026-12-19: run_apbs takes the first .dx file

`run_apbs` picks the first `*.dx` in the APBS output directory instead of the one its input names.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 11 of plan 2026-12-17-styling-skills

# 2026-12-19: Borrowed-map assertion is narrow

The `style_esp source=map` test that the map is borrowed, not consumed, checks only one property of the map.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 11 of plan 2026-12-17-styling-skills

# 2026-12-19: style_esp prints au for source=map

`style_esp source=map` always labels the range in `au`; the skill tells the agent to use the map's own units.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 12 of plan 2026-12-17-styling-skills

# 2026-12-19: Live APBS test timeout above pytest's default

Two live tests pass `timeout=600` to PyMOL while pytest's own timeout is 120 s (`tests/live/test_live_styling.py`).

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 12 of plan 2026-12-17-styling-skills

# 2026-12-19: restore_ramp always disables the ramp

`restore_ramp` disables the ESP ramp even when the user had enabled it before the restore.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 13 of plan 2026-12-17-styling-skills

# 2026-12-19: Unguarded on_commit ramp delete

The ESP ramp deletion runs in an `on_commit` callback without a guard, so a failure there is not reported like other commit work.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 13 of plan 2026-12-17-styling-skills

# 2026-12-19: Wall-clock APBS tests

Some APBS tests depend on wall-clock timing and can be slow or flaky on a loaded machine.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 13 of plan 2026-12-17-styling-skills

# 2026-12-19: Tests for ESP carve and name switch

No test covers `style_esp` with a carve, or rerunning it under another `name=`.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 13 of plan 2026-12-17-styling-skills

# 2026-12-19: Unbounded wait after the APBS output drain

`proc.wait()` after draining APBS output has no timeout, so a hung APBS process blocks the command.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 13 of plan 2026-12-17-styling-skills

# 2026-12-19: style_clear test for the vdw restore

No unit test checks that `style_clear` restores atom `vdw` values changed by `style_ts`.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 14 of plan 2026-12-17-styling-skills

# 2026-12-19: ts_relabel raises for a deleted atom

`ts_relabel` raises when a recorded pair has a deleted atom instead of skipping it with a note, and no test covers rollback there.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 15 of plan 2026-12-17-styling-skills

# 2026-12-19: Namespace guard does not compare shared values

The guard test for names shared by `pymol_styling.py` and `pymol_interactions.py` allow-lists `Vec` and `_PROBE_VALUES` without checking the two definitions are equal (both are `(0, 1)` today).

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 16 of plan 2026-12-17-styling-skills

# 2026-12-19: Live test for a non-single bond after clear and reset

No live test checks that a double or aromatic bond removed by `ts_bond` comes back at its order after `style_clear` and `style_reset`.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 16 of plan 2026-12-17-styling-skills

# 2026-12-19: Live label test checks only length and z

The live `ts_bond` label test checks the label count and depth, not the text or placement.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 16 of plan 2026-12-17-styling-skills

# 2026-12-19: Test that the shell keeps every hydrogen

No test pins that the vdw shell shows every hydrogen with `hydrogens=key`, as decided at the stage 3 gallery.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 17 of plan 2026-12-17-styling-skills

# 2026-12-19: Prefix tests for ring, charged-group and amide labels

No test checks the `<object>:` prefix on ring, charged-group or amide labels in the interactions table across objects.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 18 of plan 2026-12-17-styling-skills

# 2026-12-19: Lattice rerun and rollback tests

No unit test covers rerunning `style_lattice` from interface to cutaway mode, or rollback when the ASU started disabled or the cell shown.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 19 of plan 2026-12-17-styling-skills

# 2026-12-19: Lattice cell rollback and style_clear tests

No unit test covers the unit cell after a failed `style_lattice`, or `style_clear` restoring it.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 21 of plan 2026-12-17-styling-skills

# 2026-12-19: Cutaway-then-interface test starts from interface

`test_cutaway_then_interface_ends_with_the_cell_hidden` begins from an interface run, so it tests interface, cutaway, interface.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 21 of plan 2026-12-17-styling-skills

# 2026-12-19: Test the lattice mate tie rule

No unit test pins that ties in the default interface mate go to the first mate in sorted name order.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 21 of plan 2026-12-17-styling-skills

# 2026-12-19: Adding atoms to a styling output orphans it

Ownership requires every atom of an output to carry its token, so `h_add` run after `style_surface` or `style_lattice` makes the outputs look like user objects and `style_reset` leaves them. Running `using-pymol` first avoids it.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), final review of plan 2026-12-17-styling-skills

# 2026-12-19: Reset and clear do not name deleted outputs

The spec says `style_reset` and `style_clear` print what they restored and deleted; they print one summary counting restored objects only.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), final review of plan 2026-12-17-styling-skills
