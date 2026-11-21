# All registry changes hold an `fcntl.flock` on `sessions/.lock`, and every removal re-checks ownership under it

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 12)
- Recorded: 2026-11-21; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**All registry changes hold an `fcntl.flock` on `sessions/.lock`, and every removal re-checks ownership under it.** Rejected: lock-free re-read-then-unlink (a claim can land between the re-read and the unlink, and an unparsable file has no session ID to re-check).

## What implementation changed

No change.
