# Usage reporting fails open

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-23-session-usage-claims-design.md (decision 6)
- Recorded: 2026-11-24; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-23-session-usage-claims.md removed at finish

## Decision

**Usage reporting fails open.** A claim that cannot be written leaves the selection in place and prints one stderr line per process; a claims directory that cannot be listed reports `users: null` and automatic selection behaves as before the change. Rejected: failing the selection or the tool call (an advisory feature would then be able to stop the core tools).

## What implementation changed

The `pymol-hyperpowers sessions` command in `cli.py` originally printed unknown usage (`users` of `None`) as if the session were free; the final fix wave made it say that usage is unknown, matching the spec's "None means unknown, not free". `list_sessions`, `describe` and the ambiguity message already did so. The fail-open behaviour of claim writes (`ClaimKeeper` and its shared `Diagnostics` stderr budget) is as specified, and a broken stderr stream does not turn a claim failure into an error (`test_a_broken_stderr_does_not_turn_a_claim_failure_into_an_error`).
