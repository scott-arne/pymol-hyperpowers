# Automatic selection checks the claims and writes its own while holding the registry lock (`sessions/.lock`)

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-23-session-usage-claims-design.md (decision 7)
- Recorded: 2026-11-24; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-23-session-usage-claims.md removed at finish

## Decision

**Automatic selection checks the claims and writes its own while holding the registry lock (`sessions/.lock`).** Two conversations whose first calls race for the only session are serialised, so exactly one gets it. Rejected: writing, re-reading and resolving the race by the earlier claim time (more code for the same outcome); no protection (both conversations would take the window).

## What implementation changed

`ClaimKeeper.exclusive` in `claims.py` takes the registry lock (`sessions/.lock`) around automatic selection, as specified. The spec is silent on a registry lock that cannot be taken. The implementation then still refuses a session another conversation uses, but otherwise stores the selection without writing a claim, after the shared diagnostic line, because an unserialised claim could race another server's check. The tests `test_without_the_registry_lock_automatic_selection_selects_but_writes_no_claim` and `test_without_the_registry_lock_a_session_in_use_is_still_refused` pin this.
