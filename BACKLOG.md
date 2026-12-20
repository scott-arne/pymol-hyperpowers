# 2026-12-19: Batch bond-level settings

`Transaction` records and applies bond-level settings with one `set_bond` call per bond, which is slow on large selections.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 2 of plan 2026-12-17-styling-skills

# 2026-12-19: copied_atom_records scans every molecule

`copied_atom_records` iterates every molecule object to find `create` copies carrying styling properties, which is slow in sessions with many objects.

Source: [docs/hyperpowers/specs/2026-12-17-styling-skills-design.md](docs/hyperpowers/specs/2026-12-17-styling-skills-design.md), Task 2 of plan 2026-12-17-styling-skills
