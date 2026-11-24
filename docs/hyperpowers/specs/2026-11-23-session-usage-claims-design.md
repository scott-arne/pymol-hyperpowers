# Session usage claims design

**Outcome:** implemented 2026-11-24 (2026-11-23-session-usage-claims.md); 8 decisions under docs/hyperpowers/decisions/.

Date: 2026-11-23
Status: approved design, pending spec review

With several agent conversations open on one machine, an agent choosing a PyMOL session cannot tell whether another conversation is already working in it. This change lets each MCP server record which session it has selected, so `list_sessions`, `use_session`, the ambiguity message and the `sessions` command report the other conversations using each session, and so a conversation's first call does not silently take over a window another conversation is driving.

It builds on `docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md` (the base spec) and changes neither the plugin nor the wire protocol.

## Decisions

- **Usage is recorded in claim files that MCP servers write beside the session registry, locked with `fcntl.flock` for as long as the claim stands; the plugin and the wire protocol are unchanged.** Selection already lives in the server, so the server records it, with the same lock-based liveness rule session records use. Works with PyMOL sessions started before the change, with no PyMOL restart. Rejected: plugin-tracked connections reported through `hello` (changes the plugin, the protocol fields and `ClientPool`, every PyMOL must restart to report usage, and the plugin is the most delicate code in the project); leases that expire after an idle interval (an idle conversation that still has the window selected would lose its claim).
- **A conversation uses a session from the moment its server selects it until it selects another, the session goes away, or the server exits; the server's claim always matches its stored selection.** A conversation that selected a session and has not yet sent a request counts. Rejected: counting the plugin's open connections (`ClientPool` keeps the previous session's connection after a switch, and a selection opens no connection until the first request); recent activity within a time window (needs a threshold and drops idle conversations).
- **Automatic selection skips a session another conversation uses; the call fails and tells the agent to call `use_session` to share it or ask the user.** Explicit `use_session` always succeeds and reports the other users. This extends "Ask when the target session is ambiguous" to the one-session case, for the same reason: acting in a window another conversation is driving costs more than one round trip. Rejected: reporting usage without changing automatic selection (a second conversation would still start working in the first conversation's window when the user meant to open another PyMOL).
- **The report names each other conversation's client and working directory.** For example "claude-code in ~/Development/foo, last active 3 min ago", so the user can tell several conversations apart. Rejected: a count and a time only.
- **The last activity time is the claim file's modification time, set when the claim is written and refreshed with `os.utime` on the held descriptor around each request.** One system call, nothing rewritten, so a reader never sees a partial record and no throttling is needed. Rejected: a timestamp field rewritten in the record (a reader can catch a partial write, or the rewrite must move the lock to a new file on every request).
- **Usage reporting fails open.** A claim that cannot be written leaves the selection in place and prints one stderr line per process; a claims directory that cannot be listed reports `users: null` and automatic selection behaves as before the change. Rejected: failing the selection or the tool call (an advisory feature would then be able to stop the core tools).
- **Automatic selection checks the claims and writes its own while holding the registry lock (`sessions/.lock`).** Two conversations whose first calls race for the only session are serialised, so exactly one gets it. Rejected: writing, re-reading and resolving the race by the earlier claim time (more code for the same outcome); no protection (both conversations would take the window).
- **Every claim write first removes the claims of ended servers.** With removal also done on every listing and automatic selection, the claims directory holds the live claims (at most one per running server) plus the claims of servers that died since the most recent removal. Rejected: a size cap or periodic sweep (nothing to sweep that the removal on write does not already remove).

## Behaviour

### What the agent sees

`SessionInfo` (returned by `list_sessions` and `use_session`) gains a field:

```python
users: list[SessionUser] | None  # None when the claims directory could not be listed
```

`users` lists the other conversations using the session and never includes the caller's own server. It is `[]` when no other conversation uses the session, and for every session when the claims directory does not exist. `None` means unknown, not free.

```python
@dataclass(frozen=True)
class SessionUser:
    client: str | None  # MCP client_info.name, such as "claude-code"; None when unknown or unreadable
    directory: str | None  # the server's working directory, with the home directory written as ~
    last_active_at: str | None  # ISO 8601 UTC, from the claim file's mtime
    pid: int | None  # the server's process ID
```

A live claim whose record cannot be read or validated (see Reading and removal) is reported under the session its filename names, as a `SessionUser` with every field `None` except `last_active_at` (from `fstat` when available); text renders it as "another conversation (details unreadable)". It counts as in use.

### Selection state and its claim

`Selection` holds the selection and the claim together. Every change to either happens while holding `Selection`'s existing thread lock, in the order: release the old claim if the session differs, write the new claim, store the new selection. A failed claim write leaves the new selection stored with no claim. Lock order, where both are held, is the registry lock first, then `Selection`'s lock; `use` and `lost` take only `Selection`'s lock.

### Automatic selection

`Selection.resolve()` keeps its current order: an existing selection is returned; no session is an error; several sessions with none selected are the ambiguity error. With exactly one session listed and compatible:

1. Take the registry lock, then `Selection`'s lock.
2. If a selection was stored while this call was listing (a concurrent `use_session`), release both locks and return the listed session for this call without claiming it or changing the selection, as the base spec already specifies for this race.
3. Otherwise remove ended claims and read the claims for the listed session.
4. If another server's live claim exists, raise `SelectionError`:

   ```
   PyMOL session "Franklin" is in use by claude-code in ~/Development/foo (last active 3 min ago). Call use_session("Franklin") to share it, or ask the user.
   ```

   Several users are joined with "and"; times are relative ("just now" under a minute, then minutes, hours, days); an unreadable claim reads "another conversation".
5. If none exists, or the claims directory cannot be listed, write the claim and store the selection.

### Explicit selection

`Selection.use(name)` lists the sessions as today, then under `Selection`'s lock claims the named session regardless of other users (releasing any claim for a different session first) and stores the selection. It returns the session with its `users`. It does not take the registry lock, so an explicit selection racing another process's automatic selection may end with both conversations sharing the session; the explicit caller chose to share.

### Ambiguity message and `describe`

`describe()` appends usage inside the parentheses: `Franklin (started 10:42, objects: 1ubq, in use by claude-code in ~/Development/foo)`. Sessions with no users are unchanged. The several-sessions rule is unchanged: the call asks, and automatic selection never picks the only free session among several.

### `pymol-hyperpowers sessions`

Each session line gains the same "in use by ..." text, with each user's PID, so a hung server can be found and stopped.

### Server instructions

`INSTRUCTIONS` in `app.py` gains one sentence: a session another conversation uses is not selected automatically; call `use_session` to share it once the user agrees, or pick another session.

### Client name

The MCP Python SDK passes request context to tools only through a `Context`-typed tool parameter, and no tool takes one. Instead, `build_server` uses a small `MCPServer` subclass that overrides `call_tool(name, arguments, context)`: before delegating to `MCPServer.call_tool`, it reads `context.session.client_params.client_info.name` inside a `try` that turns any failure (no request context, `client_params` is None, missing attribute) into None, and records the first non-None value on the `ToolContext`. One stdio server serves one client, so the value is per process. A claim written before any value is recorded carries `client: null`. Tool schemas do not change.

## Claim files

### Location and name

`state_dir() / "claims"`, a sibling of `sessions/`, created with mode 0700 on first use like `sessions/`. Placing it outside `sessions/` keeps it out of older servers' `sessions/*.json` reads. One flat file per claim:

```
claims/<session_id>.<server_id>.json
```

Both IDs are UUID4 strings; `server_id` is generated once per MCP server process. A claim path therefore belongs to one server for its whole life; only that server writes it, and it writes it again only after its file was deleted (see Refreshing). Removal by readers checks that the path still names the inode they probed (see Reading and removal), so the claim rules below work without the registry lock except where stated. The filename is authoritative for which session a claim belongs to, which server owns it, and whether it is the reader's own.

### Record

```json
{
  "session_id": "6f1c...",
  "server_id": "a93e...",
  "client": "claude-code",
  "directory": "/Users/someone/Development/foo",
  "pid": 41233,
  "selected_at": "2026-11-23T16:40:02.118Z"
}
```

Mode 0600. `client` is null when no client name has been recorded. `directory` is `os.getcwd()` stored in full and shortened to `~` only when reported. The last activity time is the file's `st_mtime`.

### Creating a claim

A server holds at most one claim, because it has at most one selection. Under `Selection`'s lock (and, for automatic selection, the registry lock):

1. If the server holds a claim for a different session, release it (see Releasing). Re-selecting the session the server already claims keeps the existing claim and stops here.
2. Remove ended claims (see Reading and removal).
3. Open `claims/.claim-<uuid4>.tmp` (mode 0600) and add its descriptor to the fork-tracked set in the same step (see Forked children), then write the record, take an exclusive `flock` on the descriptor, and `os.rename` it to its final name. Keep the descriptor open. The rename moves the locked inode into place in one step, so a final claim file is never unlocked or partially written while its owner lives.

If any step fails, the server holds no claim, prints the diagnostic (see Diagnostics), removes its temp file if one exists, and the selection is stored anyway.

### Refreshing

`ToolContext.run` refreshes the claim before sending a request to the selected session and again after the reply or failure, so a hung call shows when it started. A refresh first checks the descriptor with `os.fstat`; `st_nlink == 0` means someone deleted the file (for example by clearing the state directory), and the server writes a new claim for the same session through creation steps 2 and 3, then closes the old descriptor. Otherwise it calls `os.utime` on the descriptor. A request to a session other than the stored selection (the race in Automatic selection, step 2) refreshes nothing. Refresh failures print the diagnostic and are retried at the next refresh.

### Releasing

The owner always removes its file before closing the descriptor, so an existing claim file whose lock is free belongs to a server that ended without cleaning up.

- On switching sessions: creation step 1.
- When the selected session is gone (`Selection.lost`): remove and close, under `Selection`'s lock, only if the claim is for that session.
- At normal server exit: an `atexit` handler removes and closes.

### Forked children

A child forked without `exec` would inherit the claim descriptor and keep the lock after the server ends. `claims.py` keeps a set of claim descriptors (the held one and any temp descriptor being claimed) guarded by a module lock. The lock is held from just before a temp file is opened until its descriptor is in the set, and while a descriptor is removed from the set and closed, so no claim descriptor exists outside the set while a fork can happen. `claims.py` registers once:

```python
os.register_at_fork(before=_fork_lock.acquire, after_in_parent=_fork_lock.release, after_in_child=_close_in_child)
```

`_close_in_child` closes every descriptor in the set without removing any file, clears the set and the inherited claim bookkeeping (so the child's exit handler, `lost` and refresh never touch the parent's claim), and replaces the module lock with a new one. Children run with `exec` never inherit claim descriptors, since Python opens descriptors close-on-exec.

### Reading and removal

Readers are `list_sessions`, automatic selection and claim creation. A reader lists `claims/`; a listing failure other than `FileNotFoundError` makes `users` None for every session and stops the read. For each entry:

| Entry | Action |
|---|---|
| Name matches `<uuid>.<uuid>.json` | Probe it (below). |
| Name matches `.claim-<uuid>.tmp` and its mtime is more than 60 seconds old | Probe it; if the lock is free, unlink it. |
| Any other name | Ignore. |

The probe is a context manager in `claims.py`: it opens the file read-only, takes a shared non-blocking `flock`, and yields while holding it, so removal happens under the probe's lock. Shared, so two readers probing at once do not mistake each other for the owner.

- Lock acquired: the owner ended. While holding the probe's lock, `os.stat` the path and compare `(st_dev, st_ino)` with `os.fstat` of the probe's descriptor. If they match, unlink the path. If they differ, the owner re-created its claim at the same path after the probe opened the old file: leave the path alone and probe it again as a new entry, at most once per read.
- `BlockingIOError` (lock held): a live claim. If the filename's `server_id` is this server's, skip it. Otherwise read the record through the open descriptor. The record is valid when it parses as a JSON object whose `session_id` and `server_id` equal the filename's and whose other fields have the types in Record; a valid record becomes a `SessionUser`, anything else becomes the unreadable `SessionUser`. Either is reported under the filename's session.
- Any other error opening or probing: treat the entry as a live claim whose record could not be read, and do not remove it. A filesystem where `flock` does not work never has claims removed by mistake, and no claim is written there either (creation fails at step 3).

`FileNotFoundError` from any step is ignored (another reader removed the file first). Live claims whose session is not in the current listing are not reported and not removed; their owners release them on their next call or exit.

### Bounded growth

Live claims are at most one per running MCP server. Dead claims appear only when a server that holds a claim ends without running its exit handler; every claim write and every listing and automatic selection removes them. The directory therefore holds the live claims plus the claims of servers that died since the most recent removal, and nothing is written while nobody selects a session.

### Diagnostics

All claim failures (creation, refresh, release) share one stderr budget: the first failure in a process prints one line, and later failures print nothing.

```
pymol-hyperpowers: could not record this conversation's use of PyMOL session "Franklin" (<error>); other conversations may not see it
```

## Failure handling

| Failure | Result |
|---|---|
| Server killed, crashed, or its client force-quit | The kernel releases the lock; the next reader removes the claim. No timeout. |
| Server forked a child without `exec` and then ended | The fork handler closed the child's copy of the descriptor, so the lock is free and the claim is removed. |
| Server alive but hung (for example on a call that never returns) | The lock stays held and the claim stays live. The refresh before sending means `last_active_at` shows when the stuck call started. Explicit `use_session` always works. No automatic expiry. |
| PyMOL hung or busy | Claims do not depend on PyMOL; `users` is reported alongside `busy: true`. |
| PyMOL quit | The base spec's listing removes its record; its claims are no longer reported; each owner releases on its next call (`Selection.lost`) or exit. |
| Claim cannot be created (permissions, sandbox, disk full, `flock` unsupported) | The selection is stored with no claim (any previous claim was already released); one diagnostic line per process. The next selection tries again. |
| `claims/` missing | `users: []` for every session. |
| `claims/` exists but cannot be listed | `users: None` for every session; automatic selection behaves as before this change. |
| Live claim whose record is unparsable, has the wrong types, or names IDs that differ from its filename | Reported under the filename's session as "another conversation (details unreadable)"; counts as in use. |
| Same, but its lock is free | Removed. |
| Own claim file deleted by someone else | Re-created at the next refresh (`st_nlink == 0`). |
| Two processes' first calls race for the only session | Serialised by the registry lock; exactly one claims it, the other gets the in-use error. |
| Automatic and explicit selection race in one process | `Selection`'s lock orders them; the claim always matches the stored selection (Automatic selection, step 2). |
| Client exposes no client info | `client: null`; text says "another conversation in ~/Development/foo". |
| Server from before this change | Writes no claims, so a conversation using it is invisible to the others. Recorded limitation. |

## Components

- `src/pymol_hyperpowers/claims.py` (new): claim record, create, refresh, release, the probe context manager, read-and-remove, the fork handler, diagnostics, rendering of users as text. Depends on `plugin.state_dir` and `plugin.registry_lock`.
- `selection.py`: `Selection` owns the server's claim and changes it with the selection under its lock; `use`, `resolve` and `lost` as above; `describe` and the in-use error render users.
- `registry.py` / `tools/session.py`: `list_sessions` attaches `users` to each session; `types.py` gains `SessionUser` and the `users` field.
- `app.py`: the `MCPServer` subclass that records the client name; `ToolContext.run` refreshes the claim around each request; the exit handler is registered once; one sentence is added to `INSTRUCTIONS`.
- `cli.py`: `sessions` prints users with PIDs.
- `plugin.py`: unchanged.

## Testing

Default run, no PyMOL, temp state directories:

- Lifecycle: a claim is created on selection, seen by another reader and not by its owner, removed on switching, on `lost` and by the exit handler; re-selecting the claimed session keeps the claim; after a switch there is never a moment with two claims from one server.
- A failed claim write during a switch leaves no claim for either session and the new selection stored.
- A subprocess that creates a claim and is killed with SIGKILL leaves a file that the next read removes. A server that forks a child without `exec` and then exits leaves a claim whose lock is free while the child still runs; the same holds for a fork made while claim creation is paused between opening the temp file and the rename, and the child's exit removes no claim file.
- Refresh changes the mtime; a deleted claim file is re-created at the next refresh; a refresh failure prints the shared diagnostic once.
- A claim file replaced at the same path between a reader's probe-open and its unlink (the owner re-creating it) is not unlinked, stays reported, and still blocks automatic selection.
- Records: unparsable, wrong types, and `session_id` or `server_id` differing from the filename, each with the lock held, are reported as unreadable under the filename's session; with the lock free they are removed. A `.claim-*.tmp` older than 60 s with its lock free is removed and a younger one is kept.
- Unwritable `claims/`: the selection succeeds, no claim exists, one stderr line across several selections. Unlistable `claims/`: `users` is `None` and automatic selection still selects.
- Automatic selection with another live claim raises the in-use error with the client, directory and relative time; explicit `use_session` succeeds and reports the user; the ambiguity message includes usage.
- Race across processes: two `Selection` instances in separate processes auto-select the only session at once, synchronised by a barrier; exactly one holds a claim and the other raised the in-use error.
- Race in one process: `use` stores a selection while `resolve` is listing; `resolve` returns the listed session without claiming it, and the only claim matches the stored selection.
- Claims for a session not in the listing are neither reported nor removed while their lock is held.
- Client name: the `MCPServer` subclass records `client_info.name` from a context built with the SDK's real `InitializeRequestParams` model, and records None when `client_params` is None or no request context exists.
- Growth: claims of several killed owners are all removed by the next claim write.
- `sessions` command output includes users and PIDs.

Live (marked `live`): two MCP server processes and one headless PyMOL; the first selects automatically, the second's first tool call fails with the in-use error naming the first, and succeeds after `use_session`.

## Assumptions

- Assumption: Claude Code, Codex and Antigravity send `client_info` in the MCP initialize request, so `client_params.client_info.name` is set for tool calls, validate via a `list_sessions` call from each client showing the other's client name; when it is absent, `client` is null.
- Assumption: MCP servers launched by Claude Code, Codex and Antigravity may create and lock files under the state directory, as they already do for registry removal, validate via the live test and a `list_sessions` call from each client.

## Out of scope

- Reporting conversations whose server predates this change.
- Telling the plugin or the PyMOL window which conversations use it.
- Stopping or signalling another conversation's server.
- Selecting the only free session automatically when several are open.
- Investigating long-lived MCP server processes; the reported PID helps find them.
