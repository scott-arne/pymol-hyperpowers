# Tool surface: agentic-pymol's typed set plus six additions, 31 tools in total

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 5)
- Recorded: 2026-11-21; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**Tool surface: agentic-pymol's typed set plus six additions, 31 tools in total.** Additions are `list_sessions`, `use_session`, `select` (returns the atom count), `get_angle`, `get_dihedral` and `get_area`; all display work goes through `do`. Rejected: thin wrappers for display commands such as `show`, `color`, `zoom` (several thousand tokens of tool definitions per conversation in clients that load schemas up front, a second way to do what `do` does, one round trip per command instead of one per batch, and each wrapper must mirror PyMOL's argument binding, which produced real bugs in MCPymol); a minimal set of about six tools (readbacks would return as printed text instead of typed data).

## What implementation changed

No change.
