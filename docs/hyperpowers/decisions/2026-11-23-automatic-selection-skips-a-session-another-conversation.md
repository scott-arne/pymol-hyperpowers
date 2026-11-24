# Automatic selection skips a session another conversation uses; the call fails and tells the agent to call `use_session` to share it or ask the user

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-23-session-usage-claims-design.md (decision 3)
- Recorded: 2026-11-24; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-23-session-usage-claims.md removed at finish

## Decision

**Automatic selection skips a session another conversation uses; the call fails and tells the agent to call `use_session` to share it or ask the user.** Explicit `use_session` always succeeds and reports the other users. This extends "Ask when the target session is ambiguous" to the one-session case, for the same reason: acting in a window another conversation is driving costs more than one round trip. Rejected: reporting usage without changing automatic selection (a second conversation would still start working in the first conversation's window when the user meant to open another PyMOL).

## What implementation changed

No change.
