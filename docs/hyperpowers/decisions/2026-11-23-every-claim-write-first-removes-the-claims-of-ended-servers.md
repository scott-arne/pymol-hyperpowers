# Every claim write first removes the claims of ended servers

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-23-session-usage-claims-design.md (decision 8)
- Recorded: 2026-11-24; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-23-session-usage-claims.md removed at finish

## Decision

**Every claim write first removes the claims of ended servers.** With removal also done on every listing and automatic selection, the claims directory holds the live claims (at most one per running server) plus the claims of servers that died since the most recent removal. Rejected: a size cap or periodic sweep (nothing to sweep that the removal on write does not already remove).

## What implementation changed

No change.
