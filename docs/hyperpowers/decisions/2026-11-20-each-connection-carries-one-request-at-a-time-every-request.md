# Each connection carries one request at a time, every request has an ID, and a plugin-wide execution lock scopes `interrupt` to the request that timed out

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 13)
- Recorded: 2026-11-21; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**Each connection carries one request at a time, every request has an ID, and a plugin-wide execution lock scopes `interrupt` to the request that timed out.** Rejected: multiplexing parallel requests over one connection (PyMOL's API lock serialises `cmd` calls anyway, so it would add response routing without adding throughput); a global `cmd.interrupt()` on timeout (one conversation's timeout could stop another conversation's work).

## What implementation changed

`plugin.ExecutionTracker` implements the plugin-wide execution lock. `run` records the running request ID, `is_waiting` reports whether a request still waits, and `interrupt(target_request_id)` acts only if that request is the one running, so it does not stop another conversation's work. The client sends the interrupt over a separate one-shot connection (`_one_shot`) after a timeout, bounded by `INTERRUPT_TIMEOUT_S`. The response-ID check raises `ResponseMismatchError` and closes the connection. Errors raised before dispatch (`RequestTooLarge`, `BadRequest`) omit `request_id`, so the client reports a mismatch instead of the error type. This was deferred.
