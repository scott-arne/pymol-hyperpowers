# Ask when the target session is ambiguous

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 2)
- Recorded: 2026-11-21; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**Ask when the target session is ambiguous.** With exactly one session open, a tool call selects it automatically; with two or more open and none selected, the call fails with the list of sessions, newest first, and tells the agent to call `use_session` or ask the user. Rejected: defaulting to the newest session, because acting on the wrong PyMOL window is more costly than one extra round trip per conversation.

## What implementation changed

No change.
