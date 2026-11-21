# Session discovery through a registry directory, with one ephemeral TCP port per session

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 1)
- Recorded: 2026-11-21; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**Session discovery through a registry directory, with one ephemeral TCP port per session.** Each plugin binds `127.0.0.1:0` and claims a scientist name by hard-linking a complete JSON file to `sessions/<Name>.json`; MCP servers read the directory, confirm each entry with an authenticated `hello`, and prune entries that fail. Rejected: scanning a fixed port range (every listing probes the whole range, two PyMOLs starting together can pick the same name, and the token has no natural way to reach the server); a resident local broker (a third process with its own startup, upgrade and crash handling, and every session is unreachable while it is down); Unix domain sockets in a directory (how each of the three clients' sandboxes treats Unix sockets is not established, while loopback TCP is what both reference projects already run in these clients).

## What implementation changed

No change.
