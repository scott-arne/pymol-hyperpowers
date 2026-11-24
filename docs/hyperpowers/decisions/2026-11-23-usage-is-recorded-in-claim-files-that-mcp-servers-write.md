# Usage is recorded in claim files that MCP servers write beside the session registry, locked with `fcntl.flock` for as long as the claim stands; the plugin and the wire protocol are unchanged

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-23-session-usage-claims-design.md (decision 1)
- Recorded: 2026-11-24; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-23-session-usage-claims.md removed at finish

## Decision

**Usage is recorded in claim files that MCP servers write beside the session registry, locked with `fcntl.flock` for as long as the claim stands; the plugin and the wire protocol are unchanged.** Selection already lives in the server, so the server records it, with the same lock-based liveness rule session records use. Works with PyMOL sessions started before the change, with no PyMOL restart. Rejected: plugin-tracked connections reported through `hello` (changes the plugin, the protocol fields and `ClientPool`, every PyMOL must restart to report usage, and the plugin is the most delicate code in the project); leases that expire after an idle interval (an idle conversation that still has the window selected would lose its claim).

## What implementation changed

No change.
