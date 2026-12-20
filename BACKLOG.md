# 2026-12-19: Batch bond-level settings

`Transaction` records and applies bond-level settings with one `set_bond` call per bond, which is slow on large selections.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 2 of plan 2026-12-17-styling-skills

# 2026-12-19: copied_atom_records scans every molecule

`copied_atom_records` iterates every molecule object to find `create` copies carrying styling properties, which is slow in sessions with many objects.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 2 of plan 2026-12-17-styling-skills

# 2026-12-19: Palette-order fixture with a ligand-only chain

No fixture checks the chain palette order when one chain holds only a ligand.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 10 of plan 2026-12-17-styling-skills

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

# 2026-12-19: style_clear test for the vdw restore

No unit test checks that `style_clear` restores atom `vdw` values changed by `style_ts`.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 14 of plan 2026-12-17-styling-skills

# 2026-12-19: ts_relabel raises for a deleted atom

`ts_relabel` raises when a recorded pair has a deleted atom instead of skipping it with a note, and no test covers rollback there.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 15 of plan 2026-12-17-styling-skills

# 2026-12-19: Live test for a non-single bond after clear and reset

No live test checks that a double or aromatic bond removed by `ts_bond` comes back at its order after `style_clear` and `style_reset`.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 16 of plan 2026-12-17-styling-skills

# 2026-12-19: Live label test checks only length and z

The live `ts_bond` label test checks the label count and depth, not the text or placement.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 16 of plan 2026-12-17-styling-skills

# 2026-12-19: Test that the shell keeps every hydrogen

No test pins that the vdw shell shows every hydrogen with `hydrogens=key`, as decided at the stage 3 gallery.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 17 of plan 2026-12-17-styling-skills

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
