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

# 2026-12-20: Other sibling test-module imports

Nine imports still reach into sibling test modules: `Lister`, `live` and `sid` from `test_selection` in `tests/unit/test_selection_claims.py:8`; `hbond_pair` from `test_interactions_polar` in `tests/unit/test_interactions_core.py:5`; in `tests/unit/test_interactions_water_clash.py:4-9`, `halogen_pair` from `test_interactions_aromatic`, `_two_hydroxyls` from `test_interactions_hydrogens`, `_site` from `test_interactions_metal`, `_salt_edge_structure` from `test_interactions_polar`, `chalcogen_contact` from `test_interactions_sigma_pi`, and `carbonyl_contact` and `ch_acceptor` from `test_interactions_weak`; and `DATA` and `probe` from `test_live_interactions` in `tests/live/test_live_pymol_api.py:6`. Helpers in `tests/support/` would decouple these modules.

Source: [docs/hyperpowers/plans/2026-12-20-backlog-cleanup.md](docs/hyperpowers/plans/2026-12-20-backlog-cleanup.md), Task 3
