# Selection is held per MCP server process and keyed by session ID

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 4)
- Recorded: 2026-11-21; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**Selection is held per MCP server process and keyed by session ID.** Rejected: a `session` parameter on every tool (adds a parameter to every tool schema in every conversation); keying by name (a PyMOL that restarts and reuses the name would silently inherit the conversation).

## What implementation changed

No change.
