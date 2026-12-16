# 2026-12-16: Intermittent fork-lock test in the plugin registry

`tests/unit/test_plugin_registry.py::test_a_forked_child_does_not_keep_the_records_lock_after_the_session_releases_it` fails intermittently, under full-suite load and sometimes alone (a lock-release race in the Python 3.10 subprocess). Neither the test nor `src/` changed on the highlighting-interactions branch.

Source: [docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md](docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md), docs/hyperpowers/plans/2026-12-15-highlighting-interactions.md (seen from Task 8 on)

# 2026-12-16: Interaction classifier test gaps

Paths in `skills/highlighting-interactions/scripts/pymol_interactions.py` that no test pins, so a mutation there would pass:
- H-bond band edges are tested at `grade_hbond` level, not through `detect_hbond`; the salt-bridge Poor detector case uses min 4.1 / centroid 5.0 instead of 4.4 / 5.0.
- Detector band-edge tests nudge 1e-13 above each edge, so they cannot tell an inclusive lower bound from an exclusive one (the band grader itself is tested exactly).
- No test pins a side-0 theta1 carbon for halogen bonds; a non-ring N is not asserted non-sp2; the `ring5` label is untested.
- `ch_pi` in heavy mode with placed H on a non-methyl C, a CH2 best-H case, and `aromatic_hbond` in heavy mode with placed H.
- Water bridges and clashes: the salt-bridge clash exclusion, the heavy drawn end of a placed-H leg, the theta gate on a virtual-H leg (including under `hydrogens=heavy`), the side-2 untrusted-H filter in clash, the aromatic_hbond donor-H expansion and the `_hbond_donors` virtual and either-may-donate branches; `_h_for_theta` relies on bisection rounding at exactly 100 degrees.
- `test_perception_context_amide_n`'s amide half cannot fail on side handling; `test_3eqc_ligand_site_has_no_metal_row` should also assert the Mg is near the site; the unit-test `StubCmd` accepts any attribute, so a misspelled `cmd` method passes; the swap test builds sided atoms directly rather than through `read_structure`.

Source: [docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md](docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md), docs/hyperpowers/plans/2026-12-15-highlighting-interactions.md (task reviews of Tasks 2-15)

# 2026-12-16: Interaction classifier code tidying

- Duplicate helpers: `_badness` and `_hax_badness`; the best-over-O loops of `cf_carbonyl` and `n_pi_star`.
- Constants outside `CRITERIA`: the ungraded-metal 3.0 Å limit and `_N_PI_SHORT`.
- `worst()` raises `ValueError` on grades outside good/medium/poor; `CH_CLASSES` is unused outside a test; `_override_selection` has an ineffective `path` parameter and a dead branch for CA; `is_sp2_acceptor` reads `s._by_key` privately; `_residue_has_bond_orders` uses an empty cache as its not-built flag.
- `_ring_n_overrides` and `Structure.ring_n_overrides` also hold ring-carbon counts now; the names lag.
- The rerun delete list names `<name>_clash` and `<name>_clash_poor`, which are never created; reserved names such as `all` and `sele` pass `validate_name` (deletes stay guarded); the rerun scan and the collision check serialise objects with `get_session`, which is slow in very large sessions.
- `_hbond_donors` falls back to both ends for a rotatable row without a merge note, which can hide slightly more clashes than needed.
- Live test helpers depend on `cmd.get_session` tuple indices (checked on PyMOL 3.2.0); `test_all_classes_registered` reaches the module through `cmd.keyword` globals; `water_bridge.pdb` places a ligand C 2.19 Å from the water O.

Source: [docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md](docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md), docs/hyperpowers/plans/2026-12-15-highlighting-interactions.md (task reviews of Tasks 1-15)

# 2026-12-16: Interaction classifier spec ambiguities

- Metal donor typing recognises anionic O only on C, P and S centres (a nitro or N-oxide O⁻, or a standalone O⁻, is typed as OH2); deriving anionic-O membership from `charged_groups` would cover them.
- `perception_rings` applies the ring-carbon bond-order rule per residue, where the spec says per molecule.
- Chalcogen bonds qualify an S in any aromatic ring that contains an N, including a pyrrole-type N (the spec's literal wording).
- A terminal alkyne carbon in a residue without bond orders still reads as a methyl for CH–π (no bond orders to tell them apart).
- SKILL.md does not say that clash rows are suppressed for pairs that form a halogen bond or metal contact.

Source: [docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md](docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md), docs/hyperpowers/plans/2026-12-15-highlighting-interactions.md (task reviews of Tasks 5, 8, 10, 11, 15)

# 2026-12-16: Interaction classifier follow-ups from the final review

- Backbone helper overrides persist after a rerun or `delete interactions`: the command does not record or restore each atom's prior setting, so old overrides stay attached after the interactions change. SKILL.md says so.
- A very large table (a chain interface with `classes=all`) can exceed the MCP `do` output limit of 8,000 characters, which keeps the head and tail only. The command has no pagination or structured export.
- A rerun deletes the old group before drawing the new one, so a failure mid-draw loses the prior results and can leave ungrouped reserved objects that make the retry refuse the name. Building under temporary names and swapping on success would make it atomic.
- Ring and charged-group labels carry no alternate location, so A/B ring conformers give two rows with one label.
- The order-4 trigger for charged resonance groups reads any order-4 bond on a terminal, not only the central-to-terminal bond.
- With `heavy=1`, a placed-H row and a virtual row for one pair are drawn as one dash.
- A nitro group with +1 on N but no -1 on an O gives both O one H.
- `_RING_DEGREE` is reused as the minimum terminal count for charged groups.
- A charged group with formal charges but no bond orders now takes the per-atom fallback (carboxylate [0, 1], amidinium [3, 2]) where the floor gave [0, 0] and [2, 2]; those rows already carry `bond orders missing`.

Source: [docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md](docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md), docs/hyperpowers/plans/2026-12-15-highlighting-interactions.md (final review, its re-review and the final Codex gate)
