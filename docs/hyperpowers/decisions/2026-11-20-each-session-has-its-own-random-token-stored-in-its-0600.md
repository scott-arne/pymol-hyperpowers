# Each session has its own random token, stored in its 0600 session file

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 10)
- Recorded: 2026-11-21; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**Each session has its own random token, stored in its 0600 session file.** Rejected: one shared token file as in agentic-pymol (a leaked token would grant every session, and it is one more file to manage).

## What implementation changed

No change.
