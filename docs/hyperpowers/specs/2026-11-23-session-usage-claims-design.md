# Session usage claims design

Date: 2026-11-23
Status: approved design, pending spec review

With several agent conversations open on one machine, an agent choosing a PyMOL session cannot tell whether another conversation is already working in it. This change lets each MCP server record which session it has selected, so `list_sessions`, `use_session`, the ambiguity message and the `sessions` command report the other conversations using each session, and so a conversation's first call does not silently take over a window another conversation is driving.

It builds on `docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md` (the base spec) and changes neither the plugin nor the wire protocol.

## Decisions

- **Usage is recorded in claim files that MCP servers write beside the session registry, locked with `fcntl.flock` for as long as the claim stands; the plugin and the wire protocol are unchanged.** Selection already lives in the server, so the server records it, reusing the lock-based liveness rule session records use. Works with PyMOL sessions started before the change, with no PyMOL restart. Rejected: plugin-tracked connections reported through `hello` (changes the plugin, the protocol fields and `ClientPool`, every PyMOL must restart to report usage, and the plugin is the most delicate code in the project); leases that expire after an idle interval (an idle conversation that still has the window selected would lose its claim).
- **A conversation uses a session from the moment its server selects it until it selects another, the session goes away, or the server exits.** A conversation that selected a session and has not yet sent a request counts. Rejected: counting the plugin's open connections (`ClientPool` keeps the previous session's connection after a switch, and a selection opens no connection until the first request); recent activity within a time window (needs a threshold and drops idle conversations).
- **Automatic selection skips a session another conversation uses; the call fails and tells the agent to call `use_session` to share it or ask the user.** Explicit `use_session` always succeeds and reports the other users. This extends "Ask when the target session is ambiguous" to the one-session case, for the same reason: acting in a window another conversation is driving costs more than one round trip. Rejected: reporting usage without changing automatic selection (a second conversation would still start working in the first conversation's window when the user meant to open another PyMOL).
- **The report names each other conversation's client and working directory.** For example "claude-code in ~/Development/foo, last request 3 min ago", so the user can tell several conversations apart. Rejected: a count and a time only.
- **The last request time is the claim file's modification time, refreshed with `os.utime` on the held descriptor.** One system call, nothing rewritten, so a reader never sees a partial record and no throttling is needed. Rejected: a `last_request_at` field rewritten in the record (a reader can catch a partial write, or the rewrite must move the lock to a new file on every request).
- **Usage reporting fails open.** A claim that cannot be written leaves the selection in place and prints one line to stderr; claims that cannot be read report `users: null` and automatic selection behaves as before the change. Rejected: failing the selection or the tool call (an advisory feature would then be able to stop the core tools).
- **Automatic selection checks the claims and writes its own while holding the registry lock (`sessions/.lock`).** Two conversations whose first calls race for the only session are serialised, so exactly one gets it. Rejected: writing, re-reading and resolving the race by the earlier claim time (more code for the same outcome); no protection (both conversations would take the window).
- **Every claim write first removes the claims of ended servers.** With removal also done on every listing and automatic selection, the claims directory holds the live claims (at most one per running server) plus the claims of servers that died since the most recent removal. Rejected: a size cap or periodic sweep (nothing to sweep that the removal on write does not already remove).

## Behaviour

### What the agent sees

`SessionInfo` (returned by `list_sessions` and `use_session`) gains a field:

```python
users: list[SessionUser] | None  # None when the claims could not be read
```

`users` lists the other conversations using the session and never includes the caller's own server. It is `[]` when no other conversation uses the session, and for a session whose claims directory does not exist. `None` means unknown, not free.

```python
@dataclass(frozen=True)
class SessionUser:
    client: str | None  # MCP clientInfo.name, such as "claude-code"; None when unknown or unreadable
    directory: str | None  # the server's working directory, with the home directory written as ~
    last_request_at: str | None  # ISO 8601 UTC, from the claim file's mtime
    pid: int | None  # the server's process ID
```

A claim whose lock is held but whose record cannot be parsed is reported as a `SessionUser` with every field `None` except `last_request_at`; text renders it as "another conversation (details unreadable)".

### Automatic selection

`Selection.resolve()` keeps its current order: an existing selection is returned; no session is an error; several sessions with none selected are the ambiguity error. With exactly one session open and compatible, it holds the registry lock while it removes ended claims, reads the claims for that session, and either writes its own claim (no other user, or claims unreadable) or raises `SelectionError`:

```
PyMOL session "Franklin" is in use by claude-code in ~/Development/foo (last request 3 min ago). Call use_session("Franklin") to share it, or ask the user.
```

Several users are joined with "and"; times are relative ("just now" under a minute, then minutes, hours, days).

### Explicit selection

`Selection.use(name)` writes a claim for the named session regardless of other users, without the registry lock, and returns the session with its `users`. An explicit selection racing an automatic one may end with both conversations sharing the session, which the explicit caller chose.

### Ambiguity message and `describe`

`describe()` appends usage inside the parentheses: `Franklin (started 10:42, objects: 1ubq, in use by claude-code in ~/Development/foo)`. Sessions with no users are unchanged. The several-sessions rule is unchanged: the call asks, and automatic selection never picks the only free session among several.

### `pymol-hyperpowers sessions`

Each session line gains the same "in use by ..." text, with each user's PID, so a hung server can be found and stopped.

### Server instructions

`INSTRUCTIONS` in `app.py` gains one sentence: a session another conversation uses is not selected automatically; call `use_session` to share it once the user agrees, or pick another session.

## Claim files

### Location and name

`state_dir() / "claims"`, a sibling of `sessions/`, created with mode 0700 on first use like `sessions/`. Placing it outside `sessions/` keeps it out of older servers' `sessions/*.json` reads. One flat file per claim:

```
claims/<session_id>.<server_id>.json
```

`server_id` is a UUID4 generated once per MCP server process. A claim path is therefore never reused, which is what lets the claim rules below work without the registry lock except where stated.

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

Mode 0600. `client` is null when the MCP session exposes no client info. `directory` is stored in full and shortened to `~` only when reported. The last request time is the file's `st_mtime`.

### Creating a claim

A server holds at most one claim, because it has at most one selection. To claim a session:

1. Remove ended claims (see Reading and removal).
2. Write the record to `claims/.claim-<uuid4>.tmp` (mode 0600), take an exclusive `flock` on its descriptor, and `os.rename` it to its final name. Keep the descriptor open. The rename moves the locked inode into place in one step, so a final claim file is never unlocked or partially written while its owner lives.
3. If the server held a claim for another session, remove that file, then close its descriptor.

Re-selecting the session the server already claims keeps the existing claim.

### Refreshing

Before sending each request to the selected session and after its reply (or failure), the server calls `os.utime` on its claim descriptor. Before the refresh, it checks the descriptor with `os.fstat`; `st_nlink == 0` means someone deleted the file (for example by clearing the state directory), and the server writes a new claim for the same session through the creation steps, then closes the old descriptor. Refresh errors are ignored after the first stderr line.

### Releasing

The owner always removes its file before closing the descriptor, so an existing claim file whose lock is free belongs to a server that ended without cleaning up.

- On switching sessions: creation step 3.
- When the selected session is gone (`Selection.lost`): remove and close.
- At normal server exit: an `atexit` handler removes and closes.

### Reading and removal

Readers are `list_sessions`, automatic selection and claim creation. A reader lists `claims/` and, for each entry:

| Entry | Action |
|---|---|
| `<session_id>.<server_id>.json` whose shared non-blocking `flock` probe succeeds | The owner ended: unlink it while holding the probe's lock. |
| Same, probe fails (lock held, or any other error) | A live claim. Skip it if `server_id` is this server's; otherwise parse it and report it under its session. |
| `.claim-*.tmp` older than 60 seconds whose probe succeeds | Left by a server killed mid-claim: unlink it. |
| Any other name | Ignore. |

`FileNotFoundError` from any step is ignored (another reader removed the file first). Live claims whose session is not in the current listing are not reported and not removed; their owners release them on their next call or exit. The probe reuses `plugin.lock_free`, which treats any probe error as "held", so a filesystem where `flock` does not work never has claims removed by mistake; no claim is written there either (see Failure handling).

### Bounded growth

Live claims are at most one per running MCP server. Dead claims appear only when a server that holds a claim ends without running its exit handler; every claim write and every listing and automatic selection removes them. The directory therefore holds the live claims plus the claims of servers that died since the most recent removal, and nothing is written while nobody selects a session.

## Failure handling

| Failure | Result |
|---|---|
| Server killed, crashed, or its client force-quit | The kernel releases the lock; the next reader removes the claim. No timeout. |
| Server alive but hung (for example on a call that never returns) | The lock stays held and the claim stays live. The refresh before sending means `last_request_at` shows when the stuck call started. Explicit `use_session` always works. No automatic expiry. |
| PyMOL hung or busy | Claims do not depend on PyMOL; `users` is reported alongside `busy: true`. |
| PyMOL quit | The base spec's listing removes its record; its claims are no longer reported; each owner releases on its next call (`Selection.lost`) or exit. |
| `claims/` cannot be created or a claim cannot be written (permissions, sandbox, disk full, `flock` unsupported) | The selection stands; the server prints one stderr line per process (`pymol-hyperpowers: could not record that this conversation uses "Franklin": <error>; other conversations will not see it`) and holds no claim. It tries again at the next selection. |
| `claims/` missing | `users: []` for every session. |
| `claims/` exists but cannot be listed | `users: None` for every session; automatic selection behaves as before this change. |
| Claim record unparsable, lock held | Reported as "another conversation (details unreadable)"; counts as in use. |
| Claim record unparsable, lock free | Removed. |
| Own claim file deleted by someone else | Re-created at the next refresh (`st_nlink == 0`). |
| Two conversations' first calls race for the only session | Serialised by the registry lock; exactly one claims it, the other gets the in-use error. |
| Client exposes no client info | `client: null`; text says "another conversation in ~/Development/foo". |
| Server from before this change | Writes no claims, so a conversation using it is invisible to the others. Recorded limitation. |

## Components

- `src/pymol_hyperpowers/claims.py` (new): claim record, create, refresh, release, read-and-remove, rendering of users as text. Depends on `plugin.state_dir`, `plugin.lock_free`, `plugin.registry_lock`.
- `selection.py`: `Selection` owns the server's claim; `use`, `resolve` and `lost` create and release it as above; `describe` and the in-use error render users.
- `registry.py` / `tools/session.py`: `list_sessions` attaches `users` to each session; `types.py` gains `SessionUser` and the `users` field.
- `app.py`: the client name is read from the MCP session's `client_params.clientInfo.name` when the selection first needs it; `ToolContext.run` refreshes the claim around each request; the exit handler is registered once; one sentence is added to `INSTRUCTIONS`.
- `cli.py`: `sessions` prints users with PIDs.
- `plugin.py`: unchanged.

## Testing

Default run, no PyMOL, temp state directories:

- Lifecycle: a claim is created on selection, seen by another reader and not by its owner, removed on switching, on `lost` and by the exit handler; re-selecting the claimed session keeps the claim.
- A subprocess that creates a claim and is killed with SIGKILL leaves a file that the next read removes.
- Refresh changes the mtime; a deleted claim file is re-created at the next refresh.
- Unparsable claim with lock held is reported as unreadable; with lock free it is removed; a `.claim-*.tmp` older than 60 s with lock free is removed and a younger one is kept.
- Unwritable `claims/`: the selection succeeds, no claim exists, one stderr line across several selections. Unlistable `claims/`: `users` is `None` and automatic selection still selects.
- Automatic selection with another live claim raises the in-use error with the client, directory and relative time; explicit `use_session` succeeds and reports the user; the ambiguity message includes usage.
- Race: two `Selection` instances in separate processes auto-select the only session at once, synchronised by a barrier; exactly one holds a claim and the other raised the in-use error.
- Claims for a session not in the listing are neither reported nor removed while their lock is held.
- The client name comes from a fake MCP session's client info, and is `None` without one.
- Growth: claims of several killed owners are all removed by the next claim write.
- `sessions` command output includes users and PIDs.

Live (marked `live`): two MCP server processes and one headless PyMOL; the first selects automatically, the second's first tool call fails with the in-use error naming the first, and succeeds after `use_session`.

## Assumptions

- Assumption: the MCP SDK's server session exposes the client's `clientInfo.name` to tool calls (`ServerSession.client_params`, which can be None under newer protocol revisions), validate via the unit test with a fake session and a call from Claude Code; when it is unavailable, `client` is null.
- Assumption: MCP servers launched by Claude Code, Codex and Antigravity may create and lock files under the state directory, as they already do for registry removal, validate via the live test and a `list_sessions` call from each client.

## Out of scope

- Reporting conversations whose server predates this change.
- Telling the plugin or the PyMOL window which conversations use it.
- Stopping or signalling another conversation's server.
- Selecting the only free session automatically when several are open.
- Investigating long-lived MCP server processes; the reported PID helps find them.
