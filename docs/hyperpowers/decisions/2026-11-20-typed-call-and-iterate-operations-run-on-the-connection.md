# Typed `call` and `iterate` operations run on the connection thread under PyMOL's API lock,

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 7)
- Recorded: 2026-11-21; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**Typed `call` and `iterate` operations run on the connection thread under PyMOL's API lock,** as agentic-pymol does. Rejected: routing every operation through the main thread (each call would wait on the GUI loop and stall behind any open dialog).

## What implementation changed

No change.
