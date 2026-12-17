# 2026-12-16: Interaction classifier output file and backbone override registry

Items in `skills/highlighting-interactions/scripts/pymol_interactions.py`:
- `out` is normalised (`out.strip()` in `interactions`) after `draw` has published, so a non-string `out` from a Python caller raises `AttributeError` after the output exists; validate it before drawing.
- `out` does not expand `~`, where PyMOL's own file commands do; the spec says relative to the working directory.
- `out='/'` raises an uncaught `ValueError` from `with_name` in `_replace_file` instead of `could not write`.
- `_replace_file` changes semantics for special destinations: `/dev/null` now fails, a FIFO is replaced, and a read-only file in a writable directory is replaced; an unwritable directory, hard links and ownership are also untested.
- `atom_setting` raises a bare `IndexError` when no atom matches `obj` and `index`; guard it with a message if a stale registry index can reach it.
- The override registry survives `cmd.reinitialize()` and `delete all` (`pymol.session` is kept), so a stale entry can set or unset `cartoon_side_chain_helper` on a same-named object that is loaded afterwards.
- A registry dict created by an earlier build of the script in a running PyMOL lacks the `origin` and `generation` keys and raises `KeyError` until PyMOL restarts (development sessions only).
- `interactions_clear` repeats the name pattern and non-group checks of `validate_name`; a shared `_check_name` helper would stop the messages drifting.
- A failed re-run restores the shared `hp_*` colours last, so a failing earlier undo step leaves the colours redefined (a double failure; the error still lists the leftovers).

Source: [docs/hyperpowers/specs/2026-12-16-interactions-backlog-design.md](docs/hyperpowers/specs/2026-12-16-interactions-backlog-design.md)

# 2026-12-16: Interaction classifier hydrogen count of a cationic five-ring N

The five-ring chalcogen override in `_ring_h_overrides` gives a ring-only N a hydrogen count of 0 even when the ring is positively charged, so an N-protonated thiazolium N is not counted as an H-bond donor. The rule predates the backlog work.

Source: [docs/hyperpowers/specs/2026-12-16-interactions-backlog-design.md](docs/hyperpowers/specs/2026-12-16-interactions-backlog-design.md)

# 2026-12-16: Interaction classifier test gaps, second round

- `tests/unit/test_interactions_adapter.py::test_stage_failure_keeps_old_output`: the `distance` case fails on the first call, so the staged-delete path is empty for it; a `{"distance": 2}` case would exercise it.
- `tests/live/test_live_pymol_api.py::test_distance_keeps_geometry_after_pseudoatom_rename` compares extents only; it does not show that the distance follows the renamed pseudoatom when that moves.
- No live pin test in `tests/live/test_live_pymol_api.py` covers the keyword and the 255-character behaviour of `cmd.get_legal_name`.
- `tests/live/test_live_interactions.py` imports `support.pymol_script` with `# type: ignore[import-not-found]`, which turns unused if mypy ever gets the tests on its path; `mypy_path` is the clean alternative.
- The aromatic tests in `tests/unit/test_interactions_aromatic.py` mix `detect = load_script().detect_x` and `m = load_script()` styles.
- The pi-pi `t_dcc` 6.0 edge test still passes if the band edge is mutated, because the `_PI_MAX_DCC` gate rejects a centroid distance of 6.0 before the bands are read.
- Seven angle band edges cannot be reached through `acos`; a grading-seam test (`grade_value` at exactly the edge) would pin their inclusive bound.
- One unreproduced live failure was seen once in the `hsg` module fixture probe (`AssertionError`, four errors); three reruns passed. Watch for it in full live runs.

Source: [docs/hyperpowers/specs/2026-12-16-interactions-backlog-design.md](docs/hyperpowers/specs/2026-12-16-interactions-backlog-design.md)
