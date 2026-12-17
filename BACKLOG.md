# 2026-12-17: Empty run leaves an empty drawn list

A run of `interactions` that draws nothing still writes `{name: []}` to `cmd._pymol.session.hp_interactions`. The entry stays until the next call prunes it (the group is gone). Harmless, but it is a record of nothing.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md), Task 2 of the interactions-backlog-2 plan

# 2026-12-17: Re-created H live test does not discriminate

The live test that re-creates a claimed hydrogen before `interactions_clear` cannot tell "left alone" from "restored to inherit". Set the new H's setting to 1 before the clear so the test fails if the clear touches it.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md), Task 3 of the interactions-backlog-2 plan

# 2026-12-17: Loose bound on the large-object restore test

The large-object restore live test allows 2.0 s (the spec's value). A regression back to one PyMOL call per atom might still pass. A bound measured against a per-atom baseline would catch it.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md), Task 3 of the interactions-backlog-2 plan

# 2026-12-17: Untested NUL path in out

`_write_table` reports a `ValueError` (an `out` path containing a NUL character) as `could not write`, but no test covers that branch.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md), Task 4 of the interactions-backlog-2 plan

# 2026-12-17: Narrow the out destination race

`_destination_mode` stats the destination and the write opens or renames it afterwards, so a process that can write the directory could swap the entry in between. Opening in-place destinations with `O_NOFOLLOW` and re-checking with `fstat` would narrow the window. Not reachable in the supported single-user setup.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md), Task 4 of the interactions-backlog-2 plan

# 2026-12-17: name=sele message when a sele selection exists

With a selection named `sele` present, `interactions ... name=sele` now reports "existing object that is not a group" instead of saying the name is reserved by PyMOL. Both refuse; the reserved-name message would be clearer.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md), Task 5 of the interactions-backlog-2 plan

# 2026-12-17: Missing-atom atom_setting test gaps

`test_atom_setting_names_a_missing_atom` does not check that the object it deletes is the probe, its `StubCmd.create` makes no empty probe object, and no live test covers the missing-index path.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md), Task 5 of the interactions-backlog-2 plan

# 2026-12-17: Pin the cationic thiazolium chalcogen and anion-pi rows

Counting the thiazolium N-H means an N-protonated thiazolium or oxazolium ring no longer counts as electron-poor for anion-pi (now consistent with pyridinium and imidazolium), and its S no longer meets the chalcogen-donor rule (criteria.md requires a pyridine-type N with no H). No regression test pins either row.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md), Task 6 of the interactions-backlog-2 plan

# 2026-12-17: Test style leftovers in the aromatic tests

`tests/unit/test_interactions_aromatic.py:253` still calls `load_script()` inline, and in `test_stage_failure_keeps_old_output` a generator variable shadows the parameter `n`.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md), Task 7 of the interactions-backlog-2 plan

# 2026-12-17: Untested probe re-raise branches

The timeout and malformed-JSON re-raise branches of the `hsg` fixture's probe have no test.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md), Task 8 of the interactions-backlog-2 plan

# 2026-12-17: Mid-session upgrade from the earlier build

If an earlier build of the script set backbone overrides and this build is then loaded with `run` in the same PyMOL process, a re-run records prior 0 for those atoms, so `interactions_clear` leaves them at 0 while reporting them restored. Cosmetic; a one-line SKILL.md note (restart PyMOL or clear before upgrading) would cover it.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md), final review of the interactions-backlog-2 branch
