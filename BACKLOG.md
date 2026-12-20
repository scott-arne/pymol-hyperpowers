# 2026-12-20: Real APBS map path is untested

`style_esp source=apbs` reads the map name from the `write pot dx` line of the APBS input that `pdb2pqr30` writes. pdb2pqr30 and apbs were not installed where 0.6.0 was built, so this path has run only against stubs. Install both in a project-local environment and run the live APBS test.

Source: [docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md](docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md), Task 10 of plan 2026-12-19-styling-backlog

# 2026-12-20: ENXIO wording for device nodes

The interactions writer translates ENXIO into "destination changed before writing". A device node with no backing device also raises ENXIO, so that rare case gets a misleading message (`skills/highlighting-interactions/scripts/pymol_interactions.py`, the `errno.ENXIO` branch).

Source: [docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md](docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md), Task 14 of plan 2026-12-19-styling-backlog

# 2026-12-20: Sibling test-module import

`tests/unit/test_interactions_adapter.py` imports `amide_contact` from the sibling test module `test_interactions_sigma_pi`. A shared helper in `tests/support/` would decouple the two modules.

Source: [docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md](docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md), Task 14 of plan 2026-12-19-styling-backlog

# 2026-12-20: Stub selection added by hand in the named-surface ESP test

`test_esp_on_a_named_surface` adds the yrb selection on `pocket_surf` to the stub by hand. A stub-level fallback would serve later named-surface tests.

Source: [docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md](docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md), Task 2 of plan 2026-12-19-styling-backlog

# 2026-12-20: add_atoms on an empty object

`tests/support/styling.py` `add_atoms` raises a bare `ValueError` from `max()` on an object with no atoms, and copies fields from the last existing atom.

Source: [docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md](docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md), Task 6 of plan 2026-12-19-styling-backlog

# 2026-12-20: Tests for notes under quiet and first-touch rollback

No test checks that `style_reset`/`style_clear` notes still print under `quiet=1`, and none checks that the first-touch drop note stays silent when the transaction rolls back.

Source: [docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md](docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md), Task 7 of plan 2026-12-19-styling-backlog

# 2026-12-20: 1HSG live test may skip the transparent path

The 1HSG reframe live test now follows the coverage rule instead of a fixed outcome, so a framing change can leave the transparent path unexercised. A fixture clearly above the 0.30 limit would pin it.

Source: [docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md](docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md), Task 8 of plan 2026-12-19-styling-backlog

# 2026-12-20: average_rgba empty-input test

No test covers the `ValueError` that `average_rgba` raises on an empty iterable of frames.

Source: [docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md](docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md), Task 8 of plan 2026-12-19-styling-backlog

# 2026-12-20: Unit assert that APBS keeps kT/e

`test_map_source_prints_map_units` checks `(map units)` for `source=map`, but no unit test asserts that `source=apbs` still prints `kT/e`; only the live APBS test covers it.

Source: [docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md](docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md), Task 11 of plan 2026-12-19-styling-backlog

# 2026-12-20: Unit case for an unset extra bond under uniform originals

The single-call bond restore is tested with unset recorded originals and an extra bond holding a value, but not with explicit uniform originals and an unset extra bond, where the repair must unset it again. A real-PyMOL check passed; a parametrized unit case would pin it.

Source: [docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md](docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md), Task 16 of plan 2026-12-19-styling-backlog
