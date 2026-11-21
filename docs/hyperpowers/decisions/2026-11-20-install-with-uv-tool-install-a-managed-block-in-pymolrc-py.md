# Install with `uv tool install`, a managed block in `~/.pymolrc.py`, and one `mcp add` command per client

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 15)
- Recorded: 2026-11-21; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**Install with `uv tool install`, a managed block in `~/.pymolrc.py`, and one `mcp add` command per client.** Rejected: PyMOL's Plugin Manager (it copies the file, so upgrades do not reach PyMOL, and listening must be started by hand); a Claude Code plugin wrapper in v1 (it serves one of the three clients and can be added later).

## What implementation changed

`cli.py` provides `install_plugin` and `uninstall_plugin`, which manage a marked block in the rc file, built by `rc_block` and replaced idempotently through `block_span`. Writes go through `write_text_atomically`. The CLI also has a `print_sessions` command. The rc file is read and written with `newline=""`, so every byte outside the block is kept (CRLF and mixed endings included); a file that is not valid UTF-8 is refused with a one-line exit-1 message. `block_span` counts a marker only as a whole line and refuses duplicate or misordered markers. One deferred minor remains on this path: a marker line with trailing whitespace is not recognised, so install appends a second block instead of replacing a hand-edited one.
