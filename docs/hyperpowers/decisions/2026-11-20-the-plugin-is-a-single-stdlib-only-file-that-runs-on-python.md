# The plugin is a single stdlib-only file that runs on Python 3.10, and the protocol constants are duplicated in it with a test that they match the server's

- Status: accepted
- Spec: docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md (decision 9)
- Recorded: 2026-11-21; notes from the branch diff by a subagent at finish; plan docs/hyperpowers/plans/2026-11-20-pymol-hyperpowers.md removed at finish

## Decision

**The plugin is a single stdlib-only file that runs on Python 3.10, and the protocol constants are duplicated in it with a test that they match the server's.** Rejected: importing a shared module from the server package, because PyMOL's interpreter cannot import the server's dependencies and adding the package to PyMOL's `sys.path` couples the two installs.

## What implementation changed

`src/pymol_hyperpowers/plugin.py` is the single stdlib-only plugin file. It duplicates the protocol constants, the framing (`encode_frame`, `recv_frame`) and `serialize`. `tests/unit/test_plugin_parity.py` checks that the constants match the server copy, that frames decode across both copies, and that the plugin version matches the package version. It also checks that the file compiles and imports under Python 3.10 without starting anything, using `tests/support/py310.py`.
