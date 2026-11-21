# `do` stops at the first line PyMOL rejects

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 8)
- Recorded: 2026-11-21; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**`do` stops at the first line PyMOL rejects.** The error names the line and states that later lines were not run. Rejected: continuing past failures as a PyMOL script does, because the agent cannot tell which later lines depended on the failed one.

## What implementation changed

`plugin.run_lines` does not pass the whole batch to `cmd.do`. It parses each line on the main thread with a private `new_parser()` parser, never the console's `cmd._parser`. This keeps the parser's accept or reject verdict and each line's output. It stops at the first rejected line, and `do_failure_text` names the line and says later lines were not run. It also tracks open python blocks and backslash continuations, so a request cannot leave parser state open for the user's next console command. For batches of more than one line it sets `defer_updates`, as `cmd.do` does. `run_lines` catches `BaseException` around the parse, and `tests/unit/test_plugin_do.py` covers `SystemExit` and `KeyboardInterrupt` from the parser. A pasted `PyMOL> cmd` line is echoed with a doubled prefix, which was deferred.
