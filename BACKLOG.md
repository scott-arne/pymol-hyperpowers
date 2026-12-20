# 2026-12-20: 1HSG live test may skip the transparent path

The 1HSG reframe live test now follows the coverage rule instead of a fixed outcome, so a framing change can leave the transparent path unexercised. A fixture clearly above the 0.30 limit would pin it.

Source: [docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md](docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md), Task 8 of plan 2026-12-19-styling-backlog

# 2026-12-20: average_rgba empty-input test

No test covers the `ValueError` that `average_rgba` raises on an empty iterable of frames.

Source: [docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md](docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md), Task 8 of plan 2026-12-19-styling-backlog

# 2026-12-20: Unit assert that APBS keeps kT/e

`test_map_source_prints_map_units` checks `(map units)` for `source=map`, but no unit test asserts that `source=apbs` still prints `kT/e`; only the live APBS test covers it.

Source: [docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md](docs/hyperpowers/specs/2026-12-19-styling-backlog-design.md), Task 11 of plan 2026-12-19-styling-backlog

# 2026-12-20: Other sibling test-module imports

Nine imports still reach into sibling test modules: `Lister`, `live` and `sid` from `test_selection` in `tests/unit/test_selection_claims.py:8`; `hbond_pair` from `test_interactions_polar` in `tests/unit/test_interactions_core.py:5`; in `tests/unit/test_interactions_water_clash.py:4-9`, `halogen_pair` from `test_interactions_aromatic`, `_two_hydroxyls` from `test_interactions_hydrogens`, `_site` from `test_interactions_metal`, `_salt_edge_structure` from `test_interactions_polar`, `chalcogen_contact` from `test_interactions_sigma_pi`, and `carbonyl_contact` and `ch_acceptor` from `test_interactions_weak`; and `DATA` and `probe` from `test_live_interactions` in `tests/live/test_live_pymol_api.py:6`. Helpers in `tests/support/` would decouple these modules.

Source: [docs/hyperpowers/plans/2026-12-20-backlog-cleanup.md](docs/hyperpowers/plans/2026-12-20-backlog-cleanup.md), Task 3
