# A conversation uses a session from the moment its server selects it until it selects another, the session goes away, or the server exits; the server's claim always matches its stored selection

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-23-session-usage-claims-design.md (decision 2)
- Recorded: 2026-11-24; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-23-session-usage-claims.md removed at finish

## Decision

**A conversation uses a session from the moment its server selects it until it selects another, the session goes away, or the server exits; the server's claim always matches its stored selection.** A conversation that selected a session and has not yet sent a request counts. Rejected: counting the plugin's open connections (`ClientPool` keeps the previous session's connection after a switch, and a selection opens no connection until the first request); recent activity within a time window (needs a threshold and drops idle conversations).

## What implementation changed

No change.
