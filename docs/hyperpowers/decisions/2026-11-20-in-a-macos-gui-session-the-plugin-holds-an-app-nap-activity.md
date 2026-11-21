# In a macOS GUI session the plugin holds an App Nap activity from the first request until `PYMOL_HP_APP_NAP_IDLE_S` seconds (default 900; 0 disables) after the last one

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 16)
- Recorded: 2026-11-21; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**In a macOS GUI session the plugin holds an App Nap activity from the first request until `PYMOL_HP_APP_NAP_IDLE_S` seconds (default 900; 0 disables) after the last one.** The activity is taken through `NSProcessInfo` with `ctypes`; any failure prints one line and turns the guard off without affecting requests. Rejected: taking the activity per request (MCPymol measured a napped thread taking 2 to 76 s just to reach the call that would have un-napped it); holding it for the whole session (a PyMOL nobody is driving would never nap).

## What implementation changed

Nothing recorded.
