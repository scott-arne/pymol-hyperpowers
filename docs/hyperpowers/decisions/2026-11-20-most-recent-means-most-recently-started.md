# "Most recent" means most recently started

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 3)
- Recorded: 2026-11-21; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**"Most recent" means most recently started.** Sessions sort by plugin start time, and the listing shows each session's loaded objects so windows can be told apart. Rejected: most recently used, which needs Qt focus hooks on the GUI thread and means nothing for headless sessions.

## What implementation changed

No change.
