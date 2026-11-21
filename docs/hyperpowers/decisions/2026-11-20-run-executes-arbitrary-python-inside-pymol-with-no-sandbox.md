# `run` executes arbitrary Python inside PyMOL with no sandbox; the per-session token is its only guard

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 18)
- Recorded: 2026-11-21; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**`run` executes arbitrary Python inside PyMOL with no sandbox; the per-session token is its only guard.** The code runs on the main thread with `cmd`, `pymol` and, when importable, `np` in its globals, and the tool description says it executes arbitrary Python. A `SystemExit` or `KeyboardInterrupt` the code raises is reported to the agent as an error instead of propagating on the connection thread. Rejected: a sandbox or restricted namespace for `run` (`do` already runs Python through PyMOL's `python` blocks, so restricting `run` alone would not limit what an agent can do).

## What implementation changed

Nothing recorded.
