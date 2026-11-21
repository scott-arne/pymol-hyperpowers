# Name claims use write-temp-then-hard-link

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 11)
- Recorded: 2026-11-21; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**Name claims use write-temp-then-hard-link.** Rejected: exclusive create followed by a write, because readers could see a partially written file.

## What implementation changed

No change.
