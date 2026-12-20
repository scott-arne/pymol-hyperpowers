# 2026-12-19: Batch bond-level settings

`Transaction` records and applies bond-level settings with one `set_bond` call per bond, which is slow on large selections.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 2 of plan 2026-12-17-styling-skills

# 2026-12-19: copied_atom_records scans every molecule

`copied_atom_records` iterates every molecule object to find `create` copies carrying styling properties, which is slow in sessions with many objects.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 2 of plan 2026-12-17-styling-skills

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
