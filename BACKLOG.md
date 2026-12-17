# 2026-12-17: Pin that interactions_clear accepts reserved words

`validate_name` now refuses reserved selection words such as `all` before anything else, but `interactions_clear` deliberately keeps not checking them (spec decision 2). No test pins that `interactions_clear all` is still accepted, so a later change could start refusing it unnoticed.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md), Task 1 of plan 2026-12-17-interactions-backlog-3

# 2026-12-17: Clearer message for a FIFO swapped in before an in-place write

When the in-place `out` destination is replaced by a FIFO with no reader after classification, the non-blocking open fails with `ENXIO` and the user sees `could not write <path>: Device not configured` rather than `destination changed before writing`. Nothing is written either way; only the message is unclear.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md), Task 2 of plan 2026-12-17-interactions-backlog-3

# 2026-12-17: A FIFO destination swapped for another readerless FIFO blocks

A destination classified as a FIFO is opened blocking, as writing to a named pipe normally is. If another process swaps it for a different FIFO with no reader, the open blocks until a reader attaches; the identity check still refuses the write once it opens. Opening it non-blocking would need a policy for waiting on the user's own pipe.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md), Task 2 of plan 2026-12-17-interactions-backlog-3

# 2026-12-17: lstat the resolved out target

`_write_table` reads `target.stat()`, which follows links. On Windows, where `O_NOFOLLOW` is absent, a symlink swapped in between `os.path.realpath` and that stat would be followed by both the stat and the open, so the identity check would match it. `os.lstat` would close that window; creating symlinks on Windows needs privilege.

Source: [docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md](docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md), final review of plan 2026-12-17-interactions-backlog-3
