# pymol-hyperpowers design

**Outcome:** implemented 2026-11-21 (2026-11-20-pymol-hyperpowers.md); 18 decisions under docs/hyperpowers/decisions/.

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
- **All registry changes hold an `fcntl.flock` on `sessions/.lock`, and every removal re-checks ownership under it.** Rejected: lock-free re-read-then-unlink (a claim can land between the re-read and the unlink, and an unparsable file has no session ID to re-check).
- **Each connection carries one request at a time, every request has an ID, and a plugin-wide execution lock scopes `interrupt` to the request that timed out.** Rejected: multiplexing parallel requests over one connection (PyMOL's API lock serialises `cmd` calls anyway, so it would add response routing without adding throughput); a global `cmd.interrupt()` on timeout (one conversation's timeout could stop another conversation's work).
- **A session whose plugin speaks a different protocol is listed but cannot be selected,** explicitly or automatically. Rejected: hiding it (the user would not learn why their PyMOL is missing) and pruning it (it is alive).
- **Install with `uv tool install`, a managed block in `~/.pymolrc.py`, and one `mcp add` command per client.** Rejected: PyMOL's Plugin Manager (it copies the file, so upgrades do not reach PyMOL, and listening must be started by hand); a Claude Code plugin wrapper in v1 (it serves one of the three clients and can be added later).
- **In a macOS GUI session the plugin holds an App Nap activity from the first request until `PYMOL_HP_APP_NAP_IDLE_S` seconds (default 900; 0 disables) after the last one.** The activity is taken through `NSProcessInfo` with `ctypes`; any failure prints one line and turns the guard off without affecting requests. Rejected: taking the activity per request (MCPymol measured a napped thread taking 2 to 76 s just to reach the call that would have un-napped it); holding it for the whole session (a PyMOL nobody is driving would never nap).
- **`do` and `run` capture output at both the Python and the file-descriptor level, then replay it to the console.** Python-level text is caught by swapping `sys.stdout` and `sys.stderr`; PyMOL's C-level feedback by pointing file descriptor 1 at a reused spool file. The console still shows everything, and the response keeps the first and last halves of `PYMOL_HP_MAX_OUTPUT_CHARS` (default 8000) characters. Rejected: Python-level capture alone (PyMOL's C-level feedback bypasses Python, so the agent would not see it); a new temporary file per capture (about 1.5 ms each).
- **`run` executes arbitrary Python inside PyMOL with no sandbox; the per-session token is its only guard.** The code runs on the main thread with `cmd`, `pymol` and, when importable, `np` in its globals, and the tool description says it executes arbitrary Python. A `SystemExit` or `KeyboardInterrupt` the code raises is reported to the agent as an error instead of propagating on the connection thread. Rejected: a sandbox or restricted namespace for `run` (`do` already runs Python through PyMOL's `python` blocks, so restricting `run` alone would not limit what an agent can do).

## Goal and philosophy

- The package lets an agent control PyMOL and read structured data back. It contains no prescriptive science: no presets, structure preparation, assembly heuristics, scoring, or analysis pipelines. Scientific choices stay with the agent and the user.
- Any open PyMOL session can be controlled. Several agent conversations, in any of the three clients, may use the same session or different sessions at the same time.
- Typed results over text, as in agentic-pymol. The order of preference an agent is told to follow is: a dedicated tool, then `do`, then `run`.
- Targets the user's existing PyMOL install. Developed against PyMOL 3.1.9 (Schrodinger Incentive build, embedded Python 3.10.22) on macOS.

## Global constraints

- Server package: Python >= 3.12, managed with uv (`uv_build` backend, `uv.lock` committed). Runtime dependency: the current `mcp` Python SDK release, pinned to its minor range at implementation time. No other runtime dependencies unless the plan justifies one.
- Plugin file (`src/pymol_hyperpowers/plugin.py`): standard library only, Python 3.10 compatible. ruff checks it with `target-version = "py310"` through a per-file override, and a unit test compiles it with `py_compile` under the interpreter `uv python find 3.10` reports. If none is installed the test fails with the instruction `uv python install 3.10`; the README's development setup includes that step.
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

### Registry lock and ownership

Every change to the directory (claiming a name, removing one's own file, pruning a stale file, repairing a missing file) runs while holding an exclusive `fcntl.flock` on `sessions/.lock`. The lock is held only for the file operations themselves, never across network I/O, and the operating system releases it if the holder dies. Reading the directory takes no lock: files appear complete because they are created by hard link.

Every removal re-reads the target under the lock and removes it only if it is still the file the caller means:

- a parsable record must hold the expected session ID;
- an unparsable file must have the same `(st_dev, st_ino, st_size, st_mtime_ns)` as when the caller first read it.

`FileNotFoundError` during removal is ignored. `fcntl` limits the registry to POSIX systems (macOS and Linux), which matches the platform constraint above.

### Session liveness

A plugin holds an exclusive `fcntl.flock` on its own record file for as long as it listens: it locks the claim's temp file before linking it into place, keeps that descriptor open, and closes it after `mcp_stop` removes the record. The kernel releases the lock however the process ends (quit, kill or crash), and a process that later reuses the PID cannot hold it. Records written this way carry `"holds_lock": true`. A record's session has ended when:

- it carries `holds_lock` and a non-blocking shared `flock` on it succeeds (shared, so two checkers probing at once do not mistake each other for the owner); or
- it lacks the field (a plugin that holds no lock wrote it) and its PID is not running (`os.kill(pid, 0)` raises `ProcessLookupError`, or the PID is out of range).

The probe needs only to open the file, so it works in a sandbox that forbids signalling other processes. A child forked from PyMOL without `exec` would share the lock and keep the record looking alive after PyMOL quits, so the plugin registers an `os.register_at_fork` handler that closes, in the child, every descriptor holding or about to hold a record's lock (tracked from the moment `try_claim_locked` opens it); exec'd children never inherit them, since Python opens descriptors close-on-exec. C code that calls `fork()` directly skips the handler, and such a child keeps the record looking alive until it exits; the server's `hello` checks still apply to it.

### Plugin startup

1. Bind a listening socket on `127.0.0.1:0` and read back the assigned port.
2. Generate a session ID (UUID4) and a token (`secrets.token_urlsafe(32)`).
3. Claim a name, under the registry lock. First remove, under the ownership rule, every parsable record whose session has ended (see Session liveness), and every `.claim-*.tmp` file older than 60 seconds (left by a PyMOL killed mid-claim); unparsable files and records of live sessions are left to the server's listing. Without this, the records of sessions that quit (step 8) would pile up while no agent lists sessions. Candidates are drawn in random order from a built-in list of scientists' surnames (at least 80; single capitalised ASCII words; mostly crystallographers, structural biologists and chemists, for example Franklin, Pauling, Perutz, Hodgkin, Lonsdale, Yonath, Ramachandran). For each candidate: write the full session record to a temp file `.claim-<uuid>.tmp` in the directory with mode 0600, take an exclusive `flock` on its descriptor, then `os.link` it to `<Name>.json`; keep the descriptor open while listening. `FileExistsError` means the name is taken (live or stale); try the next candidate. After success, unlink the temp file. If every name is taken, append `-2`, `-3`, and so on to names from the list.
4. Print `pymol-hyperpowers: this session is "Franklin" (127.0.0.1:53817)`. Never print the token.
5. Where a Qt main window exists, prefix the window title with the name (`Franklin - PyMOL`), on the main thread, best effort.
6. Start the accept loop on a daemon thread.
7. Register PyMOL commands: `mcp_status` (prints name, port, state file, number of connected clients), `mcp_stop` (revokes the session as described below), `mcp_start` (starts again with a new session ID and token, claiming a new name).

`mcp_stop` revokes all agent access to this PyMOL, in this order: mark the session stopped, so dispatch answers every further request on any connection with a `SessionStopped` error; mark every request waiting for the execution lock cancelled, so none of them runs when it would acquire the lock; close the listening socket and every accepted connection; discard the token; remove its own session file under the ownership rule, then close the descriptor that holds its lock; print `pymol-hyperpowers: session "Franklin" stopped`. A request already running is not interrupted; it finishes, and its response is dropped because its connection is closed. A client whose request was waiting sees either a `Cancelled` error or a closed connection, depending on timing; in both cases that request did not run. Clients that reconnect find nothing listening, and after `mcp_start` the old token no longer matches.
8. Register an `atexit` handler that removes the session file under the ownership rule. It runs only when Python shuts down normally, as when a headless PyMOL run ends without `-p`. PyMOL's `quit` (the command, closing the GUI window, and the end of stdin under `-p`) exits from C without running `atexit` handlers, so a session that quit leaves its file; the next listing (server side) or the next plugin startup (step 3) removes it.
9. While listening, every 30 seconds, check the session file. If it is missing, re-claim the same name (under the lock, through the same temp-file-and-hard-link step). If that link fails, or the file holds a different session ID, another session owns the name: claim a new name, print the new console line, and update the window title. Either way the new file's descriptor now holds the session's lock, and the old descriptor is closed. The check stops when listening stops, so it never recreates a file after `mcp_stop`, and it never overwrites another session's file.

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
  "plugin_version": "0.2.0",
  "pymol_version": "3.1.9",
  "holds_lock": true
}
```

### Listing and pruning (server side)

`registry.list_sessions()`:

1. Read every `*.json` file in the directory, recording each file's `stat` snapshot. Note `.claim-*.tmp` files older than 60 seconds for removal.
2. For each parsable record, connect to its port and send `hello` with its token, with a 2-second timeout. The reply carries the session ID, protocol version, plugin and PyMOL versions, and the loaded object names. The plugin answers identity fields without touching PyMOL; for the object names it tries `cmd.lock_api` for at most 0.5 s and reports `objects: null, busy: true` if PyMOL holds the lock (a long ray trace, for example).
3. The entry is stale when the record does not parse, the record's session has ended (see Session liveness; no `hello` is sent), the connection is refused, the token is rejected, or the session ID in the reply differs from the record.
4. A `hello` that fails on a live session for any other reason is not stale either, and its file is kept. A timeout lists the session as busy with unknown objects. Any other failure (a sandbox that forbids loopback connections raises `Operation not permitted`, for example) lists it as unreachable, with unknown objects and the error as `unreachable_reason`, because calling it busy would send the user to look at PyMOL.
5. After all hellos finish, take the registry lock once and remove the stale entries and old temp files under the ownership rule.
6. Return live sessions (including busy and unreachable ones) sorted by parsed `started_at`, newest first.

Hellos to different sessions run concurrently so a listing stays fast with several sessions open.

The `hello` request and response shapes are frozen across protocol versions, so a server can always read a plugin's protocol version. A live session whose protocol differs from the server's is listed with `compatible: false` and a reason that names the side to restart: an older protocol gives "plugin speaks protocol 0, this server speaks 1; restart PyMOL so it loads the installed plugin", and a newer one, from a PyMOL started after an update this server predates, says to restart the agent session instead. Such a session is never pruned for that reason.

A session on the same protocol whose plugin version differs from the server's gets a `version_note` saying which side to restart: "runs plugin 0.1.0, older than this server's 0.2.0; restart PyMOL to load the newer plugin", or, for a newer plugin, "restart the agent session to load the newer server". The server's version is the `PLUGIN_VERSION` of the plugin module it imported at startup; with the editable install that module comes from the checkout, while the package metadata keeps the version from install time. Versions compare as dotted integers, and one that cannot be read counts as older. The session stays usable. Error messages that list sessions append the note to compatible sessions; an incompatible session already carries a restart instruction in its reason.

### Selection

Each MCP server process holds at most one selected session in memory: its record (session ID, name, port, token). A lock guards reads and writes of the selection.

- `use_session(name)`: case-insensitive match against live sessions. An unknown name returns an error listing the live sessions. A session with `compatible: false` returns an error carrying its reason. In both cases the existing selection is left unchanged. Otherwise the selection is replaced and the session's details are returned.
- Any other tool, with no selection:
  - no live sessions: error explaining that no PyMOL session is running the plugin and how to start one (`mcp_start`, or `install-plugin` and restart PyMOL);
  - one live session that is compatible: select it and proceed;
  - one live session that is incompatible: error carrying its reason; nothing is selected;
  - two or more live sessions (compatible or not): error of the form "2 PyMOL sessions are open and none is selected. Call use_session with one of: Franklin (started 10:42, objects: 1ubq), Pauling (started 09:15, no objects; incompatible: restart PyMOL). Ask the user if it is unclear which one they mean."
- With a selection: each tool call reads the selected record once when it starts and uses that record for the whole call, so a concurrent `use_session` affects only calls that start after it. A refused connection or a rejected token means the session is gone: clear the selection (only if it still points at that session) and return an error naming the lost session and listing the live ones. A restarted PyMOL that claimed the same name has a new session ID, port and token, so it is not selected automatically.

## Wire protocol

Based on agentic-pymol's protocol (`pymol_plugin/__init__.py` and `src/agentic_pymol/client.py` at the revision in References), with request IDs added:

- One persistent TCP connection per (server process, session), opened lazily and reopened after a failure. The server holds a per-connection lock for each whole send-and-receive, so one connection carries one request at a time even when the agent issues tool calls in parallel. The plugin serves each connection on its own thread.
- Frames: 4-byte big-endian length, then UTF-8 JSON. Cap 16 MiB per frame in each direction.
- Every request carries `token`; the plugin compares it with `hmac.compare_digest`. Every request except `hello` carries a client-generated `request_id` (UUID4 string).
- Responses: `{"ok": true, "value": ..., "stdout": "...", "request_id": "..."}`, or `{"ok": false, "error": {"type", "message", "traceback"}, "stdout": "...", "request_id": "..."}`. A response whose `request_id` differs from the request's is a transport error: the server closes the connection and fails the call.
- Serialisation: `None`, `bool`, `int` and `str` pass through; `float` passes through unless non-finite, which becomes `null`; lists and tuples become lists; dict keys become strings; numpy arrays become `{"_kind": "ndarray", "shape", "dtype", "data"}`; chempy `Indexed` models become `{"_kind": "model", "atoms": [...], "n_atoms"}` with the atom fields listed under `Atom` below; anything else becomes `{"_kind": "repr", "value": <repr clipped to 2000 characters>}`.

Operations:

| op | Fields | Runs on | Value on success |
|---|---|---|---|
| `hello` | none | connection thread | `{session_id, name, protocol, plugin_version, pymol_version, started_at, objects, busy}` |
| `call` | `fn`, `args`, `kwargs` | connection thread | the function's return value |
| `iterate` | `selection`, `properties`, `state` | connection thread | list of property dicts, capped at 200,000 rows (more is an `IterateOverflow` error) |
| `do` | `commands` | main thread | `{output, warnings}` |
| `exec` | `code`, `return_expr` | main thread | the return expression's value, or `null` |
| `interrupt` | `target_request_id` | connection thread | `{interrupted: bool, cancelled: bool}` |

### Execution lock and scoped interrupt

The plugin keeps one execution lock for the whole session. `call`, `iterate`, `do` and `exec` acquire it before running and release it after; for `do` and `exec` it is held from queueing the main-thread job until the job finishes. `hello` and `interrupt` never take it. While a request holds the lock, the plugin records its `request_id` as running; requests waiting for the lock are recorded as waiting.

`interrupt` with `target_request_id`:

- target running: call `cmd.interrupt()`; reply `interrupted: true`;
- target waiting: mark it cancelled; when it would acquire the lock it returns a `Cancelled` error without running; reply `cancelled: true`;
- otherwise (finished or unknown): do nothing.

So a timeout in one conversation can only stop its own request. Commands the user types in the PyMOL window are outside this lock; if one holds PyMOL's API lock while an agent request is running, `cmd.interrupt()` can stop it too, and the timeout error says so. PyMOL already serialises `cmd` calls through its API lock, so the execution lock adds no waiting that PyMOL would not impose.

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

Adapted from MCPymol's `run_do`, `_run_lines`, `_new_parser`, `_do_prefix` and `_OutputCapture` (plugin.py at the revision in References), changed to stop at the first rejected line. The job runs on the main thread:

1. Split the command string on newlines, dropping empty lines. Within a line, PyMOL's parser handles `;` itself (commands such as `alter`, `iterate` and `label` take the rest of the line literally).
2. Create a private parser, `pymol.parser.Parser(cmd)`, never the console's `cmd._parser`, so an unfinished block in a request cannot swallow the user's next typed command. Preserve `cmd._pymol.__script__` across its creation.
3. For a request of more than one line, set `defer_updates` to 1 and restore its previous value afterwards.
4. For each line, as PyMOL's C `CmdDo` would: strip a pasted `PyMOL>` prompt; echo the line as `PyMOL>line` and log it with `cmd.log`, except lines starting with `_` or `cmd._`, which are not echoed. Then call `parser.parse(line, 0)` inside an output capture. The capture swaps `sys.stdout` and `sys.stderr` for recorders and points file descriptor 1 at a spool file (C-level feedback bypasses Python), then replays both to their original destinations so the console still shows everything.
5. A parse result of 0, or an exception escaping the parser, means PyMOL rejected the line. Stop: the error (type `PyMOLCommandError`) gives the line number, the line quoted (clipped to 300 characters), PyMOL's reason (the captured text minus echoes; for a traceback, its last frame and the exception), and states that the lines after it were not run. If the line starts a literal command and contains `;`, the error adds that `;` does not separate commands there. The output captured so far goes in the response's `stdout`.
6. From each line that ran, collect warning lines: lines matching `^\s*(?:[A-Za-z][\w.]*-)?(?:Error|Warning)s?\b`, each with a following caret line (ending in `<--`) folded in.
7. After the last line, if the parser is still inside a `python`/`skip` block or a trailing-backslash continuation, return a `PyMOLCommandError` naming the line that opened it and stating that it was never closed.
8. Otherwise return `{output, warnings}`.

`output` (and `stdout` on error) keeps its first and last halves of `PYMOL_HP_MAX_OUTPUT_CHARS` (default 8000) characters, with a count of the omitted lines between them. At most 20 distinct warnings are listed, plus a count of the rest. Warnings appear only inside the `do` value, never at the top level of the response.

### `exec` (the `run` tool)

Executes the code on the main thread with `cmd`, `pymol` and, when importable, `np` in its globals; then evaluates `return_expr` if given. Stdout is truncated as for `do`. An exception becomes an error carrying the traceback.

### Timeouts and interrupt (server side)

- Default per-call timeout 60 s (`PYMOL_HP_TIMEOUT`); 600 s (`PYMOL_HP_SLOW_TIMEOUT`) for `do`, `run`, `render`, `save`, `fetch`, `load` and `screenshot` with `ray=True`.
- On timeout: close the connection (a late response would otherwise be read as the next request's), send `interrupt` with the timed-out `request_id` on a short-lived second connection (best effort), and return an error that reports the reply: interrupted while running, cancelled before it started, or already finished. Long C-level operations such as ray tracing stop on interrupt; Python loops may not.

### Concurrency

- Within one server process: tool calls may arrive in parallel. Each takes its selection snapshot, then waits for that session's connection lock, so its request and response never interleave with another's.
- Across server processes: each has its own connection; the plugin's execution lock runs their requests one at a time, and `hello` bypasses it so listings work while a long request runs.

### macOS App Nap guard

In a GUI session on macOS, the plugin holds an `NSProcessInfo` activity (`beginActivityWithOptions:reason:` through `ctypes` and the Objective-C runtime) from the first request until `PYMOL_HP_APP_NAP_IDLE_S` seconds (default 900; 0 disables) after the last one. Failure to acquire it prints one line and is otherwise ignored. MCPymol measured a 1-second ray trace taking 74 to 349 seconds with PyMOL in the background and no such activity held.

## Tools

Tools that share a name with agentic-pymol keep its parameters, defaults and return types (`src/agentic_pymol/tools/` and `types.py` at the revision in References); the table below is the complete contract. Return types are frozen dataclasses or plain JSON types, so each tool publishes an output schema, with one exception: `screenshot` returns an MCP image content block (`{"type": "image", "mimeType": "image/png", "data": <base64 PNG>}`), built with the MCP SDK's image helper, and publishes no output schema. `set_view` returns nothing. The "PyMOL call" column names what the tool sends; the plugin's `call` op runs it.

| Group | Tool | Signature and result | PyMOL call |
|---|---|---|---|
| Sessions | `list_sessions` | `() -> list[SessionInfo]`, newest first | registry only |
| | `use_session` | `(name: str) -> SessionInfo` | registry only |
| | `status` | `() -> Status` | `get_object_list("all")`, `get_names("public_selections")`, `get_frame()`, `get_state()` |
| Escape hatches | `do` | `(command: str) -> DoResult` | `do` op |
| | `run` | `(code: str, return_expr: str = "") -> RunResult` | `exec` op |
| Query | `iterate` | `(selection: str, properties: list[str], state: int = -1) -> list[dict[str, Any]]` | `iterate` op |
| | `alter` | `(selection: str, expression: str) -> int` (atoms altered) | `alter` |
| | `get_model` | `(selection: str = "all", state: int = 1) -> Model` | `get_model` |
| | `get_fastastr` | `(selection: str = "all", state: int = -1) -> str` | `get_fastastr` |
| | `get_coords` | `(selection: str = "all", state: int = 1) -> list[list[float]]` (`[]` for an empty selection) | `get_coords` |
| | `get_chains` | `(selection: str = "all") -> list[str]` | `get_chains` |
| | `get_names` | `(type: Literal["objects", "selections", "all", "public", "public_objects", "public_selections", "public_nongroup_objects", "public_group_objects", "nongroup_objects", "group_objects"] = "objects", enabled_only: bool = False) -> list[str]` | `get_names` |
| | `get_object_list` | `(selection: str = "(all)") -> list[str]` | `get_object_list` |
| | `count_atoms` | `(selection: str = "all", state: int = -1) -> int` | `count_atoms` |
| | `count_states` | `(selection: str = "all") -> int` | `count_states` |
| | `get_extent` | `(selection: str = "all") -> Extent` | `get_extent` |
| | `select` | `(name: str, selection: str, enable: bool = True) -> int` (atoms in the new selection) | `select(name, selection, enable=1 or 0)` |
| Geometry | `get_distance` | `(atom1: str, atom2: str, state: int = -1) -> float` (angstroms) | `get_distance` |
| | `get_angle` | `(atom1: str, atom2: str, atom3: str, state: int = -1) -> float` (degrees) | `get_angle` |
| | `get_dihedral` | `(atom1: str, atom2: str, atom3: str, atom4: str, state: int = -1) -> float` (degrees) | `get_dihedral` |
| | `get_area` | `(selection: str = "all", state: int = -1) -> float` (square angstroms) | `get_area(selection, state)` |
| Alignment | `align` | `(mobile: str, target: str, method: Literal["align", "super"] = "align", cycles: int = 5, cutoff: float = 2.0, transform: bool = True, object_name: str = "") -> AlignResult` | `align` or `super` |
| | `cealign` | `(mobile: str, target: str, transform: bool = True) -> CEAlignResult` | `cealign(target, mobile, transform=...)` |
| | `rms` | `(mobile: str, target: str, fit: bool = False, matchmaker: int = 0) -> float` | `rms` if `fit`, else `rms_cur` |
| View | `get_view` | `() -> list[float]` (18 values) | `get_view` |
| | `set_view` | `(view: list[float], animate: float = 0.0) -> None` (rejects a list that is not 18 values) | `set_view` |
| I/O | `fetch` | `(code: str, name: str = "", type: str = "cif", path: str = "") -> str` (object name or names loaded) | `fetch(..., async_=0)`, then `count_atoms` per object |
| | `load` | `(filename: str, object_name: str = "", state: int = 0, format: str = "") -> str` (object name used; defaults to the file stem) | `load` |
| | `save` | `(filename: str, selection: str = "all", state: int = -1, format: str = "") -> str` (absolute path written) | `save` |
| Images | `render` | `(filename: str, width: int = 1024, height: int = 768, dpi: float = -1.0, ray: bool = True) -> str` (absolute path written) | `png` |
| | `screenshot` | `(width: int = 800, height: int = 600, ray: bool = False) -> ImageContent` (PNG returned inline as MCP image content) | `png` to a temp file |

### Result types

| Type | Fields |
|---|---|
| `SessionInfo` | `name: str`, `started_at: str` (ISO 8601 UTC), `objects: list[str] \| None` (None when busy or unreachable), `busy: bool`, `reachable: bool`, `unreachable_reason: str \| None`, `compatible: bool`, `incompatible_reason: str \| None`, `pymol_version: str`, `plugin_version: str`, `version_note: str \| None` (which side to restart when `plugin_version` differs from the server's), `selected: bool` |
| `Status` | `session: str`, `objects: list[str]`, `selections: list[str]`, `frame: int`, `state: int` |
| `DoResult` | `output: str`, `warnings: list[str]` |
| `RunResult` | `stdout: str`, `value: Any` |
| `Extent` | `min: list[float]`, `max: list[float]` |
| `Atom` | every field optional, default None: `name`, `resn`, `resi`, `chain`, `segi`, `elem`, `ss` (str); `b`, `q`, `vdw`, `partial_charge` (float); `formal_charge`, `index`, `id` (int); `coord` (list[float]) |
| `Model` | `atoms: list[Atom]`, `n_atoms: int` |
| `AlignResult` | `rmsd_refined: float`, `n_atoms_refined: int`, `n_cycles: int`, `rmsd_initial: float`, `n_atoms_initial: int`, `raw_score: float`, `n_residues_aligned: int` |
| `CEAlignResult` | `RMSD: float`, `alignment_length: int`, `rotation_matrix: list[float]` |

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
- Protocol mismatch in `hello`: the session is listed with `compatible: false` and cannot be selected, explicitly or automatically (see Selection); the reason tells the user to restart PyMOL, or the agent session when the plugin's protocol is newer. A plugin-version difference with the same protocol is shown in `list_sessions` as a `version_note` and is not an error.
- Response with the wrong `request_id`: transport error; the connection is closed.
- Request cancelled before it started: after a timeout's interrupt, a `Cancelled` error; after `mcp_stop`, a `Cancelled` error or a closed connection. Either way nothing was run.
- Request to a stopped session: `SessionStopped` error, or a closed connection; the server clears the selection if it still points at that session and lists the live ones.
- Oversized frames: the side that detects it answers or raises `RequestTooLarge` or `ResponseTooLarge`, suggesting a narrower selection.
- Registry: unreadable or unparsable session files are stale and pruned; temp files older than 60 s are deleted.
- Plugin startup failures print one explanatory line in PyMOL's console and leave PyMOL otherwise unaffected.

## Testing

### Unit tests (default run, no PyMOL)

- Registry: concurrent name claims from several threads and processes in a temp directory produce distinct names; a stale entry is pruned only when its session ID (or, unparsable, its stat snapshot) still matches under the lock, and a file replaced between read and prune survives; temp-file cleanup; newest-first ordering; a dead PID is pruned; a `hello` timeout on a running PID is listed as busy and not pruned; a `hello` the OS forbids on a running PID is listed as unreachable with the error and not pruned; an incompatible protocol is listed, not pruned, and its reason says to restart PyMOL for an older protocol and the agent session for a newer one; a plugin version older than the server's gets a note to restart PyMOL, a newer one a note to restart the agent session (compared as numbers, an unreadable version counting as older), and the same version no note; a name claim first removes records whose session ended and claim files older than 60 seconds; a record whose lock is free is stale even while its PID runs, a record whose lock is held is kept even if its PID is gone, and a record without `holds_lock` falls back to the PID check; a session holds its record's lock while listening, moves it to a reclaimed or renamed record, and releases it on `mcp_stop`. Under Python 3.10, a child forked while a record is locked does not keep the lock once the session releases it.
- Plugin session-file lifecycle: after `mcp_stop`, a client that was already connected gets `SessionStopped` or a closed connection for its next request and nothing runs; a request that was waiting for the execution lock when `mcp_stop` ran never runs (the fake `cmd` records no call), whichever of `Cancelled` or a closed connection its client sees; `mcp_stop` and the exit handler remove only their own file and leave a file owned by another session in place; the 30-second repair re-claims a deleted file while listening, claims a new name when another session owns its old one, and does nothing after `mcp_stop`.
- Selection: zero, one and several sessions; one incompatible session (error, nothing selected); `use_session` on an incompatible or unknown session leaves the previous selection unchanged; selected session disappearing; restarted session with the same name not inheriting the selection; case-insensitive `use_session`; a `use_session` issued while a call is in flight does not change that call's target.
- Plugin dispatch with a fake `pymol.cmd` installed in `sys.modules`: `call` attribute restrictions, `iterate` validation and row cap, serialisation, crash-guard prechecks, token rejection, `request_id` echoed.
- Execution lock and interrupt: interrupting the running request calls `cmd.interrupt()`; interrupting a waiting request cancels it without running it and without calling `cmd.interrupt()`; interrupting a finished or unknown request does nothing; a timeout on one connection does not interrupt another connection's running request.
- Main-thread jobs against a fake command queue thread: start timeout reports nothing was run; normal completion; exceptions propagate.
- `do` reporting: first rejected line stops execution and is named, and later lines do not run; warnings collected; an unclosed `python` block is reported; truncation keeps head and tail.
- A real TCP round trip between `client.py` and the plugin listener running in-process with the fake `cmd`, including parallel tool calls from one client (responses matched to their requests), interrupt on timeout, a mismatched `request_id`, and oversized frames.
- An MCP stdio test that launches `pymol-hyperpowers`, lists tools, and calls `list_sessions` against an in-process fake session.
- CLI: `install-plugin` and `uninstall-plugin` against a temp rc file, including rewrite in place and preservation of surrounding content.
- `protocol.py` constants equal the copies in `plugin.py`; `plugin.py` compiles under Python 3.10.

### Live tests (`pytest -m live`, opt-in)

- Start two headless PyMOLs (`$PYMOL_HP_PYMOL -cqk` running `plugin.py`) with a temp `PYMOL_HP_STATE_DIR`. Check distinct names, newest-first listing, the ambiguity error, `use_session`, pruning after one PyMOL is killed, a running PyMOL holding its record's lock and a killed one not, and a starting PyMOL removing the file of one that quit, with no listing in between.
- Call every tool once against a real session (fetching from RCSB is replaced by loading a small structure file shipped in `tests/data`; one `fetch` test is additionally marked `network`).
- Requesting `-m live` with no live test passing is a failure, not a run of skips.

### Manual GUI checklist (in the README's development section)

- Window title shows the session name.
- `do` with a window-touching command (for example `viewport 800, 600`) and `screenshot` with `ray=False` work from an agent while the GUI is open.
- A ray-traced `render` with PyMOL in the background finishes in roughly foreground time (App Nap guard).
- Two GUI PyMOLs started seconds apart get distinct names and both appear in `list_sessions`.

## Assumptions

- Assumption: PyMOL's internals used here (`cmd._cmd.do`, `cmd._COb`, `cmd.lock_api`, modal-draw detection, `pymol.parser.Parser` and its `layer[1].embed_sentinel` and `layer[1].cont` state) behave in the 3.1.9 Incentive build as MCPymol measured in open-source PyMOL 3.1, validate via the live tests (headless) and the manual GUI checklist.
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
- Windows (the registry lock uses `fcntl`).

## References

Both reference projects are pinned to the revisions read for this design. Where this spec says "adapted from" or "as in", the named files at these revisions are the source; this spec states the behaviour to implement, so the references are for comparison, not for filling gaps.

- agentic-pymol, `https://github.com/Arcadia-Science/agentic-pymol` at `aa6a3b5bf5602d8327129740f0a2cd6e6463fed7`: `pymol_plugin/__init__.py` (framing, token check, `call`/`iterate`/`exec`/`interrupt` handlers, serialiser), `src/agentic_pymol/client.py`, `src/agentic_pymol/app.py` (`surface_pymol_error`), `src/agentic_pymol/tools/`, `src/agentic_pymol/types.py`.
- MCPymol, `https://github.com/chemrich/MCPymol` at `2710357ca25eab8e71b0aea931807c0e0d5bdc0b`: `src/mcpymol/plugin.py` (`_OutputCapture`, `_Tap`, `_problem_lines`, `_truncate`, `_do_prefix`, `_literal_command`, `_new_parser`, `_run_lines`, `_MainThreadJob`, `_queue_job`, `_on_main_thread`, `_AppNapGuard`, `_refuse_crashing_selection`), `src/mcpymol/cli.py` (managed `.pymolrc.py` block).
