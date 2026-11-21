# `do` and `run` capture output at both the Python and the file-descriptor level, then replay it to the console

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 17)
- Recorded: 2026-11-21; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**`do` and `run` capture output at both the Python and the file-descriptor level, then replay it to the console.** Python-level text is caught by swapping `sys.stdout` and `sys.stderr`; PyMOL's C-level feedback by pointing file descriptor 1 at a reused spool file. The console still shows everything, and the response keeps the first and last halves of `PYMOL_HP_MAX_OUTPUT_CHARS` (default 8000) characters. Rejected: Python-level capture alone (PyMOL's C-level feedback bypasses Python, so the agent would not see it); a new temporary file per capture (about 1.5 ms each).

## What implementation changed

Nothing recorded.
