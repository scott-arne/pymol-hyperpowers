# A session whose plugin speaks a different protocol is listed but cannot be selected,

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 14)
- Recorded: 2026-11-21; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**A session whose plugin speaks a different protocol is listed but cannot be selected,** explicitly or automatically. Rejected: hiding it (the user would not learn why their PyMOL is missing) and pruning it (it is alive).

## What implementation changed

`registry.incompatibility` produces the reason text, and `LiveSession.compatible` carries the result. `selection.describe` and `live_list` show incompatible sessions with the reason. `Selection.use` refuses to select one. `Selection.resolve` raises `SelectionError` when the only session is incompatible. It does not count an incompatible session toward automatic selection. Prune keeps these sessions because they are alive.
