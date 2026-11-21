# `do` and `run` execute on PyMOL's main thread through PyMOL's command queue

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 6)
- Recorded: 2026-11-21; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**`do` and `run` execute on PyMOL's main thread through PyMOL's command queue.** The plugin queues a one-line call to a registered job runner and waits on events for the job to start and finish. Rejected: `cmd.do` from the connection thread (it only queues the line and returns before it runs, so errors never reach the agent, and Qt-touching commands crash PyMOL off the main thread); `cmd._call_in_gui_thread` (MCPymol measured it hanging after about 11 requests).

## What implementation changed

Implemented in `plugin._queue_line`, `plugin._submit` and `plugin.on_main_thread`. Queuing a line takes PyMOL's API lock and calls the C-level do with a bounded deadline, instead of the unbounded waits of `cmd.do`. When the deadline passes, the call raises `MainThreadTimeoutError` and nothing is queued. A modal movie-draw loop is detected through `_modal_draw` and waited out within the same deadline. `PYMOL_HP_MAIN_THREAD_START_TIMEOUT` sets the wait, and `cancel_unless_started` stops a job that never started from running late. `call_soon_on_main` is the fire-and-forget form. The reaper for a queued line that PyMOL drops, for example at quit, was deferred, so a registry entry can remain in that case.
