# pymol-hyperpowers design

Date: 2026-11-20
Status: approved design, pending spec review

pymol-hyperpowers is an MCP server and a PyMOL plugin that let agents in Claude Code, Codex and Antigravity control any open PyMOL session. Each PyMOL session announces itself under a scientist's name at startup; an agent lists the open sessions (newest first) and picks one.

## Decisions

- **Session discovery through a registry directory, with one ephemeral TCP port per session.** Each plugin binds `127.0.0.1:0` and claims a scientist name by hard-linking a complete JSON file to `sessions/<Name>.json`; MCP servers read the directory, confirm each entry with an authenticated `hello`, and prune entries that fail. Rejected: scanning a fixed port range (every listing probes the whole range, two PyMOLs starting together can pick the same name, and the token has no natural way to reach the server); a resident local broker (a third process with its own startup, upgrade and crash handling, and every session is unreachable while it is down); Unix domain sockets in a directory (how each of the three clients' sandboxes treats Unix sockets is not established, while loopback TCP is what both reference projects already run in these clients).
- **Ask when the target session is ambiguous.** With exactly one session open, a tool call selects it automatically; with two or more open and none selected, the call fails with the list of sessions, newest first, and tells the agent to call `use_session` or ask the user. Rejected: defaulting to the newest session, because acting on the wrong PyMOL window is more costly than one extra round trip per conversation.
- **"Most recent" means most recently started.** Sessions sort by plugin start time, and the listing shows each session's loaded objects so windows can be told apart. Rejected: most recently used, which needs Qt focus hooks on the GUI thread and means nothing for headless sessions.
- **Selection is held per MCP server process and keyed by session ID.** Rejected: a `session` parameter on every tool (adds a parameter to every tool schema in every conversation); keying by name (a PyMOL that restarts and reuses the name would silently inherit the conversation).
- **Tool surface: agentic-pymol's typed set plus six additions, 31 tools in total.** Additions are `list_sessions`, `use_session`, `select` (returns the atom count), `get_angle`, `get_dihedral` and `get_area`; all display work goes through `do`. Rejected: thin wrappers for display commands such as `show`, `color`, `zoom` (several thousand tokens of tool definitions per conversation in clients that load schemas up front, a second way to do what `do` does, one round trip per command instead of one per batch, and each wrapper must mirror PyMOL's argument binding, which produced real bugs in MCPymol); a minimal set of about six tools (readbacks would return as printed text instead of typed data).
- **`do` and `run` execute on PyMOL's main thread through PyMOL's command queue.** The plugin queues a one-line call to a registered job runner and waits on events for the job to start and finish. Rejected: `cmd.do` from the connection thread (it only queues the line and returns before it runs, so errors never reach the agent, and Qt-touching commands crash PyMOL off the main thread); `cmd._call_in_gui_thread` (MCPymol measured it hanging after about 11 requests).
- **Typed `call` and `iterate` operations run on the connection thread under PyMOL's API lock,** as agentic-pymol does. Rejected: routing every operation through the main thread (each call would wait on the GUI loop and stall behind any open dialog).
- **`do` stops at the first line PyMOL rejects.** The error names the line and states that later lines were not run. Rejected: continuing past failures as a PyMOL script does, because the agent cannot tell which later lines depended on the failed one.
- **The plugin is a single stdlib-only file that runs on Python 3.10, and the protocol constants are duplicated in it with a test that they match the server's.** Rejected: importing a shared module from the server package, because PyMOL's interpreter cannot import the server's dependencies and adding the package to PyMOL's `sys.path` couples the two installs.
- **Each session has its own random token, stored in its 0600 session file.** Rejected: one shared token file as in agentic-pymol (a leaked token would grant every session, and it is one more file to manage).
- **Name claims use write-temp-then-hard-link.** Rejected: exclusive create followed by a write, because readers could see a partially written file.
- **Install with `uv tool install`, a managed block in `~/.pymolrc.py`, and one `mcp add` command per client.** Rejected: PyMOL's Plugin Manager (it copies the file, so upgrades do not reach PyMOL, and listening must be started by hand); a Claude Code plugin wrapper in v1 (it serves one of the three clients and can be added later).

## Goal and philosophy

- The package lets an agent control PyMOL and read structured data back. It contains no prescriptive science: no presets, structure preparation, assembly heuristics, scoring, or analysis pipelines. Scientific choices stay with the agent and the user.
- Any open PyMOL session can be controlled. Several agent conversations, in any of the three clients, may use the same session or different sessions at the same time.
- Typed results over text, as in agentic-pymol. The order of preference an agent is told to follow is: a dedicated tool, then `do`, then `run`.
- Targets the user's existing PyMOL install. Developed against PyMOL 3.1.9 (Schrodinger Incentive build, embedded Python 3.10.22) on macOS.

## Global constraints

- Server package: Python >= 3.12, managed with uv (`uv_build` backend, `uv.lock` committed). Runtime dependency: the current `mcp` Python SDK release, pinned to its minor range at implementation time. No other runtime dependencies unless the plan justifies one.
- Plugin file (`src/pymol_hyperpowers/plugin.py`): standard library only, Python 3.10 compatible. ruff checks it with `target-version = "py310"` through a per-file override, and a test compiles it under Python 3.10.
- Lint and format: ruff with a broad rule selection (`select = ["ALL"]` with a short, commented ignore list, following the user's endnote-hyperpowers project) and `ruff format`. mypy on the server package. Docstrings in reStructuredText field-list style.
- Tests: pytest. The default run needs neither PyMOL nor network. Live tests are marked `live` and deselected by default.
- Versioning: vrzn manages the version. `vrzn.toml` keeps `pyproject.toml` and the plugin's `PLUGIN_VERSION` constant in step. The wire protocol has its own integer `PROTOCOL_VERSION`, changed only when the wire format changes.
- macOS is the primary platform. Linux is expected to work (loopback TCP, hard links, no App Nap). Windows is untested.

## Architecture

Two processes, as in both reference projects:

```
Claude Code / Codex / Antigravity
        | MCP over stdio (one server process per conversation)
        v
pymol-hyperpowers server  --reads-->  ~/.local/state/pymol-hyperpowers/sessions/*.json
        | length-prefixed JSON over loopback TCP, one connection per session in use
        v
plugin.py inside each PyMOL  (Franklin on port 53817, Pauling on port 53902, ...)
```

Layout:

```
pyproject.toml, uv.lock, vrzn.toml, README.md
src/pymol_hyperpowers/
  __init__.py
  cli.py        entry point: serve (default), install-plugin, uninstall-plugin, plugin-path, sessions
  app.py        MCP server instance, server instructions, PyMOL-error-to-tool-error wrapper
  protocol.py   frame format, size caps, PROTOCOL_VERSION (duplicated in plugin.py)
  registry.py   read, hello, prune and sort session files
  client.py     one TCP connection to one session: framing, timeouts, interrupt
  selection.py  per-process selected session and the ask-when-ambiguous rule
  types.py      dataclasses for typed tool results
  tools/        session.py, query.py, geometry.py, align.py, view.py, io.py, images.py, escape.py
  plugin.py     the file PyMOL runs
tests/
  unit/ and live/
```

Importing `pymol_hyperpowers.plugin` as a module (tests, `plugin-path`) must not start a listener. Autostart runs only when PyMOL executes the file as a script, detected through `__name__`, as MCPymol does.

## Session discovery, naming and selection

### State directory

`~/.local/state/pymol-hyperpowers/sessions/`, honouring `$XDG_STATE_HOME`, overridable on both sides with `PYMOL_HP_STATE_DIR`. Created with mode 0700.

### Plugin startup

1. Bind a listening socket on `127.0.0.1:0` and read back the assigned port.
2. Generate a session ID (UUID4) and a token (`secrets.token_urlsafe(32)`).
3. Claim a name. Candidates are drawn in random order from a built-in list of scientists' surnames (at least 80; single capitalised ASCII words; mostly crystallographers, structural biologists and chemists, for example Franklin, Pauling, Perutz, Hodgkin, Lonsdale, Yonath, Ramachandran). For each candidate: write the full session record to a temp file `.claim-<uuid>.tmp` in the directory with mode 0600, then `os.link` it to `<Name>.json`. `FileExistsError` means the name is taken (live or stale); try the next candidate. After success, unlink the temp file. If every name is taken, append `-2`, `-3`, and so on to names from the list.
4. Print `pymol-hyperpowers: this session is "Franklin" (127.0.0.1:53817)`. Never print the token.
5. Where a Qt main window exists, prefix the window title with the name (`Franklin - PyMOL`), on the main thread, best effort.
6. Start the accept loop on a daemon thread.
7. Register PyMOL commands: `mcp_status` (prints name, port, state file, number of connected clients), `mcp_stop` (stops listening and removes the session file), `mcp_start` (starts again, claiming a new name).
8. Register an `atexit` handler that removes the session file.
9. Every 30 seconds, check the session file. If it is missing, re-claim the same name through the same temp-file-and-hard-link step. If that link fails, or the file now holds a different session ID, another session owns the name: claim a new name, print the new console line, and update the window title. This repairs the rare case where an MCP server's pruning races a fresh claim (see below) without ever overwriting another session's file.

`PYMOL_HP_AUTOSTART=0` loads the plugin and registers the commands without listening; `mcp_start` then starts it. If the state directory cannot be created or written, or the interpreter is older than Python 3.10, the plugin prints why and does not listen.

### Session record

```json
{
  "name": "Franklin",
  "session_id": "6f1c...",
  "token": "...",
  "host": "127.0.0.1",
  "port": 53817,
  "pid": 41233,
  "started_at": "2026-11-20T10:42:07.512Z",
  "protocol": 1,
  "plugin_version": "0.1.0",
  "pymol_version": "3.1.9"
}
```

### Listing and pruning (server side)

`registry.list_sessions()`:

1. Read every `*.json` file in the directory. Delete `.claim-*.tmp` files older than 60 seconds.
2. For each record, connect to its port and send `hello` with its token, with a 2-second timeout. The reply carries the session ID, protocol version, plugin and PyMOL versions, and the loaded object names. The plugin answers identity fields without touching PyMOL; for the object names it tries `cmd.lock_api` for at most 0.5 s and reports `objects: null, busy: true` if PyMOL holds the lock (a long ray trace, for example).
3. The entry is stale when the record does not parse, the record's PID is not running (`os.kill(pid, 0)` raises `ProcessLookupError`), the connection is refused, the token is rejected, or the session ID in the reply differs from the record. To prune, re-read the file and delete it only if it still holds the same session ID; ignore `FileNotFoundError`.
4. A `hello` that times out on a running PID is not stale: the session is listed as busy with unknown objects and its file is kept.
5. Return live sessions (including busy ones) sorted by parsed `started_at`, newest first.

Hellos to different sessions run concurrently so a listing stays fast with several sessions open.

### Selection

Each MCP server process holds at most one selected session ID in memory.

- `use_session(name)`: case-insensitive match against live sessions; stores that session's ID; returns its details. An unknown name returns an error listing the live sessions.
- Any other tool, with no selection:
  - no live sessions: error explaining that no PyMOL session is running the plugin and how to start one (`mcp_start`, or `install-plugin` and restart PyMOL);
  - one live session: select it and proceed;
  - two or more: error of the form "2 PyMOL sessions are open and none is selected. Call use_session with one of: Franklin (started 10:42, objects: 1ubq), Pauling (started 09:15, no objects). Ask the user if it is unclear which one they mean."
- With a selection: the server keeps the selected session's record (session ID, port, token) in memory and talks to that port. A refused connection or a rejected token means the session is gone: clear the selection and return an error naming the lost session and listing the live ones. A restarted PyMOL that claimed the same name has a new session ID, port and token, so it is not selected automatically.

## Wire protocol

Same shape as agentic-pymol, so its handlers port directly:

- One persistent TCP connection per (server process, session), opened lazily and reopened after a failure. The plugin serves each connection on its own thread.
- Frames: 4-byte big-endian length, then UTF-8 JSON. Cap 16 MiB per frame in each direction.
- Every request carries `token`; the plugin compares it with `hmac.compare_digest`.
- Responses: `{"ok": true, "value": ..., "stdout": "..."}`, or `{"ok": false, "error": {"type", "message", "traceback"}, "stdout": "..."}`, plus optional `warnings` (list of strings) on success.
- Serialisation follows agentic-pymol: numpy arrays, chempy models, tuples, and non-finite floats (to `null`) are converted; anything else becomes a clipped `repr`.

Operations:

| op | Fields | Runs on | Returns |
|---|---|---|---|
| `hello` | none | connection thread | session ID, name, protocol, plugin and PyMOL versions, object names, started_at |
| `call` | `fn`, `args`, `kwargs` | connection thread | the function's value |
| `iterate` | `selection`, `properties`, `state` | connection thread | list of property dicts, capped at 200,000 rows |
| `do` | `commands` | main thread | output and warnings |
| `exec` | `code`, `return_expr` | main thread | value, stdout |
| `interrupt` | none | connection thread | none; calls `cmd.interrupt()` |

`call` resolves only a single public attribute of `cmd`: an identifier not starting with an underscore, no dotted paths. This keeps `call` to the PyMOL API; arbitrary code goes through `exec`, which the token already guards.

Before `call` runs `rms`, `rms_cur`, `fit`, `intra_rms` or `intra_rms_cur`, the plugin checks that each selection argument is valid and matches at least one atom, and returns an error otherwise. PyMOL crashes on these calls when a selection does not resolve (found by MCPymol).

## Execution inside PyMOL

### Main-thread jobs (`do`, `exec`)

Adapted from MCPymol:

1. Create a job object with `started` and `done` events, store it under a fresh token in a dict kept on the `cmd` module (so a re-run of `plugin.py` still finds pending jobs), and set `cmd._pymol_hp_run_job` to the runner.
2. Queue the line `cmd._pymol_hp_run_job('<token>')` through PyMOL's command queue: acquire `cmd.lock_api` with a bounded timeout, call `cmd._cmd.do(cmd._COb, line, 0, 0)`, release. If PyMOL is in a modal draw loop, retry until the start deadline.
3. Wait for `started` up to the start timeout (default 120 s). If it does not fire, cancel the job unless it has just started, and return an error stating that nothing was run.
4. Once started, wait for `done` without a limit; the server-side socket timeout bounds the agent's wait.
5. If already on the main thread, call the function directly.

### `do`

The job splits the command string into lines (PyMOL's own handling of `;` and of multi-line `python ... python end` blocks is preserved by feeding lines to a private PyMOL parser instance, as MCPymol does). For each line it captures stdout and C-level output, records lines PyMOL prints as `<Module>-Error:`, `<Module>-Warning:`, ` Error:` or ` Warning:` (with any following caret line), and checks the parser's verdict.

- On the first rejected line, stop. Return an error whose message quotes the line (clipped to 300 characters) and PyMOL's reason, states that later lines were not run, and includes the output so far.
- If every line ran, return `{output, warnings}`.
- Output keeps its first and last halves of `PYMOL_HP_MAX_OUTPUT_CHARS` (default 8000) characters, with a count of the omitted lines between them. At most 20 warnings are listed, plus a count of the rest.

### `exec` (the `run` tool)

Executes the code on the main thread with `cmd`, `pymol` and, when importable, `np` in its globals; then evaluates `return_expr` if given. Stdout is truncated as for `do`. An exception becomes an error carrying the traceback.

### Timeouts and interrupt (server side)

- Default per-call timeout 60 s (`PYMOL_HP_TIMEOUT`); 600 s (`PYMOL_HP_SLOW_TIMEOUT`) for `do`, `run`, `render`, `save`, `fetch`, `load` and `screenshot` with `ray=True`.
- On timeout: close the connection, send `interrupt` on a short-lived second connection (best effort), and return an error saying PyMOL may still be running the command and was asked to stop. Long C-level operations such as ray tracing stop on interrupt; Python loops may not.

### Concurrency

Connection threads run concurrently. PyMOL's API lock orders `call` and `iterate`; the command queue orders `do` and `exec`. No further locking is added.

### macOS App Nap guard

In a GUI session on macOS, the plugin holds an `NSProcessInfo` activity (`beginActivityWithOptions:reason:` through `ctypes` and the Objective-C runtime) from the first request until `PYMOL_HP_APP_NAP_IDLE_S` seconds (default 900; 0 disables) after the last one. Failure to acquire it prints one line and is otherwise ignored. MCPymol measured a 1-second ray trace taking 74 to 349 seconds with PyMOL in the background and no such activity held.

## Tools

Tools that share a name with agentic-pymol keep its parameters, defaults and return types. Return types are dataclasses so each tool publishes an output schema.

| Group | Tool | Signature and result |
|---|---|---|
| Sessions | `list_sessions` | `() -> list[SessionInfo]`; name, started_at, objects (null when busy), busy, pymol_version, plugin_version, selected; newest first |
| | `use_session` | `(name: str) -> SessionInfo` |
| | `status` | `() -> Status`; session name, objects, selections, frame, state |
| Escape hatches | `do` | `(command: str) -> DoResult`; output, warnings |
| | `run` | `(code: str, return_expr: str = "") -> RunResult`; stdout, value |
| Query | `iterate` | `(selection: str, properties: list[str], state: int = -1) -> list[dict]` |
| | `alter` | `(selection: str, expression: str) -> int` |
| | `get_model` | `(selection: str = "all", state: int = 1) -> Model` |
| | `get_fastastr` | `(selection: str = "all", state: int = -1) -> str` |
| | `get_coords` | `(selection: str = "all", state: int = 1) -> list[list[float]]` |
| | `get_chains` | `(selection: str = "all") -> list[str]` |
| | `get_names` | `(type: Literal[...] = "objects", enabled_only: bool = False) -> list[str]` |
| | `get_object_list` | `(selection: str = "(all)") -> list[str]` |
| | `count_atoms` | `(selection: str = "all", state: int = -1) -> int` |
| | `count_states` | `(selection: str = "all") -> int` |
| | `get_extent` | `(selection: str = "all") -> Extent` |
| | `select` | `(name: str, selection: str, enable: bool = True) -> int`; atoms in the new selection |
| Geometry | `get_distance` | `(atom1: str, atom2: str, state: int = -1) -> float` |
| | `get_angle` | `(atom1: str, atom2: str, atom3: str, state: int = -1) -> float` |
| | `get_dihedral` | `(atom1: str, atom2: str, atom3: str, atom4: str, state: int = -1) -> float` |
| | `get_area` | `(selection: str = "all", state: int = -1) -> float`; square angstroms |
| Alignment | `align` | `(mobile, target, method: Literal["align", "super"] = "align", cycles=5, cutoff=2.0, transform=True, object_name="") -> AlignResult` |
| | `cealign` | `(mobile, target, transform=True) -> CEAlignResult` |
| | `rms` | `(mobile, target, fit=False, matchmaker=0) -> float` |
| View | `get_view` | `() -> list[float]` (18 values) |
| | `set_view` | `(view: list[float], animate: float = 0.0) -> None` |
| I/O | `fetch` | `(code: str, name: str = "", type: str = "cif", path: str = "") -> str` |
| | `load` | `(filename: str, object_name: str = "", state: int = 0, format: str = "") -> str` |
| | `save` | `(filename: str, selection: str = "all", state: int = -1, format: str = "") -> str` |
| Images | `render` | `(filename: str, width=1024, height=768, dpi=-1.0, ray=True) -> str`; absolute path written |
| | `screenshot` | `(width=800, height=600, ray=False) -> Image`; PNG returned inline |

Behaviour beyond agentic-pymol:

- `fetch` runs synchronously and then counts the atoms in each requested object; an object with no atoms is an error naming the code, because `cmd.fetch` does not raise on a failed download.
- `get_area`'s description states that PyMOL's `dot_solvent` and `dot_density` settings decide between solvent-accessible and molecular surface and its precision, and that the agent sets them through `do`. The tool does not choose for the agent.
- `screenshot` writes to a temp file that the server reads and deletes. Above `PYMOL_HP_MAX_IMAGE_BYTES` (default 3,500,000 bytes) it returns an error suggesting a smaller width and height instead of the image. `render` writes only to the requested path.
- `select` returns the atom count so an empty selection is visible at once.
- `.pse` session files load and save through `load` and `save`.

The `do` description lists it as the route for display, colouring, labels, settings, scenes and movies, and tells the agent to read `warnings`. The `run` description marks it as the last resort and states that it executes arbitrary Python inside PyMOL.

Server instructions (sent through MCP's `instructions` field) summarise: call `list_sessions` when unsure which PyMOL is meant, select with `use_session`, prefer a dedicated tool over `do` and `do` over `run`, and check `do` warnings. The tool descriptions repeat these points for clients that ignore server instructions.

## Install and registration

1. `uv tool install --editable <checkout>` installs `pymol-hyperpowers` into `~/.local/bin`.
2. `pymol-hyperpowers install-plugin [--pymolrc PATH]` writes a block delimited by `# >>> pymol-hyperpowers >>>` and `# <<< pymol-hyperpowers <<<` into `~/.pymolrc.py`. The block checks for Python 3.10 or newer and runs `plugin.py` from the installation by absolute path (the path written with `repr` so unusual characters cannot break the file). Re-running rewrites the block in place; `uninstall-plugin` removes it and leaves the rest of the file alone; `plugin-path` prints the path. The user's existing `~/.pymolrc` is not touched; PyMOL loads every `~/.pymolrc*` file.
3. Register with each client:
   - `claude mcp add --scope user pymol -- ~/.local/bin/pymol-hyperpowers`
   - `codex mcp add pymol -- ~/.local/bin/pymol-hyperpowers`
   - `agy mcp add pymol ~/.local/bin/pymol-hyperpowers`
4. `pymol-hyperpowers sessions` prints the live sessions, newest first, for checking from a terminal.

Coexistence with agentic-pymol: the plugins use different rc files, ports and state directories and can both run in one PyMOL. The MCP server name `pymol` is the only clash; the README tells the user to remove agentic-pymol's registration when switching, or to register this server under another name while trying it.

## Configuration

| Variable | Side | Default | Effect |
|---|---|---|---|
| `PYMOL_HP_STATE_DIR` | both | `$XDG_STATE_HOME/pymol-hyperpowers` or `~/.local/state/pymol-hyperpowers` | parent of `sessions/` |
| `PYMOL_HP_AUTOSTART` | plugin | `1` | `0` loads without listening |
| `PYMOL_HP_MAIN_THREAD_START_TIMEOUT` | plugin | `120` s | how long a `do` or `run` waits for the main thread to start it |
| `PYMOL_HP_MAX_OUTPUT_CHARS` | plugin | `8000` | output kept from `do` and `run` |
| `PYMOL_HP_APP_NAP_IDLE_S` | plugin | `900` s | App Nap guard idle release; `0` disables |
| `PYMOL_HP_TIMEOUT` | server | `60` s | default per-call timeout |
| `PYMOL_HP_SLOW_TIMEOUT` | server | `600` s | timeout for slow operations |
| `PYMOL_HP_MAX_IMAGE_BYTES` | server | `3500000` | largest inline screenshot |
| `PYMOL_HP_PYMOL` | live tests | `~/Applications/PyMOL.app/Contents/MacOS/MacPyMOL` | PyMOL executable for live tests |

## Error handling

- Plugin-reported failures become MCP tool errors whose text holds the error type and message, then PyMOL's printed output, then the traceback (agentic-pymol's `surface_pymol_error` pattern).
- Connection refused on the selected session: clear the selection; error names the lost session and lists live ones.
- Timeout: interrupt as above; error says the command may still be running.
- Connection dropped mid-call: error, no automatic retry, because `alter`, `do` and `run` are not idempotent. The next call reconnects.
- Protocol mismatch in `hello`: the session is listed but cannot be selected; the error tells the user to restart PyMOL so it loads the installed plugin. A plugin-version difference with the same protocol is shown in `list_sessions` and is not an error.
- Oversized frames: the side that detects it answers or raises `RequestTooLarge` or `ResponseTooLarge`, suggesting a narrower selection.
- Registry: unreadable or unparsable session files are stale and pruned; temp files older than 60 s are deleted.
- Plugin startup failures print one explanatory line in PyMOL's console and leave PyMOL otherwise unaffected.

## Testing

### Unit tests (default run, no PyMOL)

- Registry: concurrent name claims from several threads and processes in a temp directory produce distinct names; stale entries are pruned only when the session ID still matches; temp-file cleanup; newest-first ordering; a dead PID is pruned; a `hello` timeout on a running PID is listed as busy and not pruned; the plugin's 30-second repair re-claims a deleted file, and claims a new name when another session owns its old one.
- Selection: zero, one and several sessions; selected session disappearing; restarted session with the same name not inheriting the selection; case-insensitive `use_session`.
- Plugin dispatch with a fake `pymol.cmd` installed in `sys.modules`: `call` attribute restrictions, `iterate` validation and row cap, serialisation, crash-guard prechecks, token rejection.
- Main-thread jobs against a fake command queue thread: start timeout reports nothing was run; normal completion; exceptions propagate.
- `do` reporting: first rejected line stops execution and is named; warnings collected; truncation keeps head and tail.
- A real TCP round trip between `client.py` and the plugin listener running in-process with the fake `cmd`, including interrupt on timeout and oversized frames.
- An MCP stdio test that launches `pymol-hyperpowers`, lists tools, and calls `list_sessions` against an in-process fake session.
- CLI: `install-plugin` and `uninstall-plugin` against a temp rc file, including rewrite in place and preservation of surrounding content.
- `protocol.py` constants equal the copies in `plugin.py`; `plugin.py` compiles under Python 3.10.

### Live tests (`pytest -m live`, opt-in)

- Start two headless PyMOLs (`$PYMOL_HP_PYMOL -cqk` running `plugin.py`) with a temp `PYMOL_HP_STATE_DIR`. Check distinct names, newest-first listing, the ambiguity error, `use_session`, and pruning after one PyMOL is killed.
- Call every tool once against a real session (fetching from RCSB is replaced by loading a small structure file shipped in `tests/data`; one `fetch` test is additionally marked `network`).
- Requesting `-m live` with no live test passing is a failure, not a run of skips.

### Manual GUI checklist (in the README's development section)

- Window title shows the session name.
- `do` with a window-touching command (for example `viewport 800, 600`) and `screenshot` with `ray=False` work from an agent while the GUI is open.
- A ray-traced `render` with PyMOL in the background finishes in roughly foreground time (App Nap guard).
- Two GUI PyMOLs started seconds apart get distinct names and both appear in `list_sessions`.

## Assumptions

- Assumption: PyMOL's command-queue internals (`cmd._cmd.do`, `cmd._COb`, `cmd.lock_api`, modal-draw detection) behave in the 3.1.9 Incentive build as MCPymol measured in open-source PyMOL 3.1, validate via the live tests (headless) and the manual GUI checklist.
- Assumption: `cmd.png` with `ray=0` called from the connection thread works in the GUI as it does for agentic-pymol, validate via the manual GUI checklist; if it fails, route `screenshot` through a main-thread job.
- Assumption: the Qt main window title can be set through PyMOL's GUI module and is not immediately overwritten by PyMOL, validate via the manual GUI checklist; if PyMOL overwrites it, drop the title change and keep the console line.
- Assumption: MCP server processes launched by Claude Code, Codex and Antigravity may connect to loopback TCP and read and write `~/.local/state`, validate via registering the server in each client and calling `list_sessions`.
- Assumption: launching PyMOL for live tests needs the Bash sandbox disabled, validate via the first live-test run.

## Out of scope

- Prescriptive science of any kind (presets, preparation, assembly heuristics, conservation, electrostatics, ensemble metrics, printing).
- Thin wrapper tools for individual display commands.
- Sessions on another machine; the plugin binds loopback only.
- A Claude Code plugin or marketplace wrapper, and a usage skill.
- Installation through PyMOL's Plugin Manager.
- Crash guards for commands sent through `do` or `run`.
- Detection of system sleep during long calls (MCPymol has it; not needed for v1).
