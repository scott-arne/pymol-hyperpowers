# The last activity time is the claim file's modification time, set when the claim is written and refreshed with `os.utime` on the held descriptor around each request

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-23-session-usage-claims-design.md (decision 5)
- Recorded: 2026-11-24; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-23-session-usage-claims.md removed at finish

## Decision

**The last activity time is the claim file's modification time, set when the claim is written and refreshed with `os.utime` on the held descriptor around each request.** One system call, nothing rewritten, so a reader never sees a partial record and no throttling is needed. Rejected: a timestamp field rewritten in the record (a reader can catch a partial write, or the rewrite must move the lock to a new file on every request).

## What implementation changed

No change.
