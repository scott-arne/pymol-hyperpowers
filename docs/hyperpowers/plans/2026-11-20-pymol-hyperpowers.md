# pymol-hyperpowers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use hyperpowers:subagent-driven-development (recommended) or hyperpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. A correction added during execution that alters one of the spec's decisions names it: `Correction (<date>), decision <N> (<title>):`.

**Spec:** `docs/hyperpowers/specs/2026-11-20-pymol-hyperpowers-design.md`

**Goal:** Build an MCP server and a single-file PyMOL plugin so agents in Claude Code, Codex and Antigravity can list every open PyMOL session by scientist name, select one, and control it through 31 typed tools.

**Architecture:** Each PyMOL runs `plugin.py` (stdlib only, Python 3.10), which binds an ephemeral loopback port, claims a name by hard-linking a JSON record into `~/.local/state/pymol-hyperpowers/sessions/`, and serves length-prefixed JSON requests. The MCP server (Python 3.12, `mcp` 2.3) reads that directory, confirms each session with an authenticated `hello`, prunes stale records under an `fcntl` lock, keeps one selected session per server process, and maps tools onto the plugin's `call`, `iterate`, `do` and `exec` operations. `do` and `exec` run on PyMOL's main thread through PyMOL's command queue; `call` and `iterate` run on the connection thread under PyMOL's API lock.

**Tech Stack:** Python 3.12 (server), Python 3.10 standard library (plugin), `mcp>=2.3,<2.4` (`mcp.server.mcpserver.MCPServer`), uv with the `uv_build` backend, pytest, ruff, mypy, vrzn.

## Global Constraints

Copied from the spec's Global constraints, plus facts measured while writing this plan.

- Server package: Python >= 3.12, managed with uv (`uv_build` backend, `uv.lock` committed). Runtime dependency: `mcp>=2.3,<2.4` only.
- Plugin file `src/pymol_hyperpowers/plugin.py`: standard library only, Python 3.10 compatible. ruff checks it with `target-version = "py310"` through `per-file-target-version`. A unit test compiles and imports it under the interpreter that `uv python find --no-project 3.10` reports; if none is installed the test fails with the instruction `uv python install 3.10`.
- Lint and format: ruff with `select = ["ALL"]` and the ignore list in Task 1 (copied from endnote-hyperpowers), plus `ruff format`. mypy strict on `src`. Docstrings in reStructuredText field-list style (`:param x:`, `:returns:`, `:raises X:`).
- Tests: pytest. The default run needs neither PyMOL nor network. Live tests are marked `live` and deselected by default (`addopts = "-ra -m 'not live'"`); `pytest -m live` runs them. The fetch live test is also marked `network` and skipped unless `--run-network`.
- Versioning: vrzn manages the version. `vrzn.toml` keeps `pyproject.toml` and the plugin's `PLUGIN_VERSION` constant in step. `PROTOCOL_VERSION = 1`, changed only when the wire format changes.
- macOS is the primary platform; Linux is expected to work; Windows is untested (the registry lock uses `fcntl`).
- Result dataclasses use `@dataclass(frozen=True)` without `slots=True`: in mcp 2.3, slotted dataclasses break output-schema generation (measured).
- Error decorators sit inside `@server.tool()` and use `functools.wraps`; that combination works with `from __future__ import annotations` and `Literal` parameters in mcp 2.3 (measured). Sync tool functions run in worker threads, so parallel tool calls really run in parallel.
- In mcp 2.3 a `ToolError("msg")` reaches the client as an error result whose text is `Error executing tool <name>: msg`. Dataclass results arrive as `structured_content` dicts of their fields; `list`, `int`, `float`, `str` and `None` results arrive as `{"result": value}`; an `Image` result arrives as content of type `image` with `mime_type == "image/png"` and base64 `data` (measured).
- PyMOL 3.1.9 facts (measured headless): `cmd.lock_api` is a `threading.RLock`; `cmd.get_version()[0] == "3.1.9"`; a script run with `-r` has `__name__ == "__main__"`; `cmd.select` returns the atom count; `cmd.get_area(sel, state=-1)` works; `cmd.get_coords` returns `None` for an empty selection; `pymol.parsing.LITERAL == 20` and `cmd.keyword["alter"][4] == 21`; a failed `cmd.fetch(..., async_=0)` returns `-1` without raising and creates no object, and `cmd.count_atoms` on the missing name raises `CmdException` ("Invalid selection name"); headless `cmd.png` with `ray=0` writes an image from the main thread and from another thread; a job queued with `cmd._cmd.do(cmd._COb, "cmd._x()", 0, 0)` runs on the main thread in about 5 ms.
- PyMOL 3.1.9's interrupt flag is sticky (measured): after `cmd.interrupt()`, every later ray trace writes a blank 258-byte PNG until `cmd._cmd.interrupt(cmd._COb, 0)` clears it. The plugin therefore clears the flag when an interrupted request finishes, before it releases the execution lock (Task 8). This keeps the spec's scoped interrupt scoped; it changes no decision.
- The Qt window title: PyMOL's own callback in `window.setting_callbacks[440]` (setting `session_file`) rewrites the title to `PyMOL (<file>)`; a callback appended after it can put the name prefix back. The plugin finds the window through `sys.modules.get("pmg_qt.pymol_qt_gui")` and never imports Qt itself.
- How PyMOL 3.1.9 runs files (read from `pymol/parsing.py`, `pymol/importing.py` and `pymol/invocation.py`, then measured): `~/.pymolrc.py` and any `.py` file named on the command line go through `cmd.load`, which runs them with `run`'s default namespace `global`, the `pymol` package's own `__dict__` (`__name__ == "pymol"`); `-r file` uses namespace `main` (`__name__ == "__main__"`). `quit`, and stdin closing under `-p`, exit through `_cmd.quit` without running Python's `atexit` handlers. `cmd.png` appends `.png` to a filename ending in neither `.png` nor `.ppm`. `get_model` atoms carry `formal_charge` as a float. `cealign` refuses a 12-residue chain.
- Headless PyMOL (`-cqkp`) runs inside Claude Code's Bash sandbox; the sandbox blocks `files.rcsb.org`, so only the `network` live test needs to run outside it.
- Commands that change `.git` may fail inside the Bash sandbox with "Operation not permitted"; retry that command unsandboxed only after it has actually failed.
- Commit messages carry no attribution lines.

- **Merge-expected files:** `tests/support/fake_pymol.py`, `tests/conftest.py`, `src/pymol_hyperpowers/plugin.py`

## Grounding

- `/Users/johnss51/Development/agents/endnote-hyperpowers/pyproject.toml:1-93`: the user's conventions for build backend (`uv_build>=0.13,<0.14`), `mcp>=2.3,<2.4`, ruff `select = ["ALL"]` with its commented ignore list and test per-file ignores, mypy strict on `src`, pytest `testpaths`/`pythonpath`/`timeout`/markers.
- `/Users/johnss51/Development/agents/endnote-hyperpowers/vrzn.toml:1-15`: vrzn `[[locations]]` with `pyproject-version` and a `custom` template.
- `/Users/johnss51/Development/agents/endnote-hyperpowers/src/endnote_hyperpowers/__init__.py:1-5`: `__version__` read from package metadata.
- `/Users/johnss51/Development/agents/endnote-hyperpowers/src/endnote_hyperpowers/server.py:98-105`: `MCPServer(name, instructions=..., version=__version__)` typed as `MCPServer[Any]`, tools registered inside a builder function.
- `/Users/johnss51/Development/agents/endnote-hyperpowers/tests/conftest.py:17-34`: opt-in pytest options and `pytest_collection_modifyitems` skipping marked tests.
- `/Users/johnss51/Development/agents/endnote-hyperpowers/tests/test_e2e_stdio.py:27-44`: an end-to-end test that launches the server over stdio and lists tools.
- Naming: `none: no existing pattern in this repository` (it is empty apart from the spec). Exception classes end in `Error` because ruff's N818 is in `select = ["ALL"]`; wire error types are strings such as `"Cancelled"` and are unaffected.
- Error handling (server): agentic-pymol `src/agentic_pymol/app.py:31-57` (`surface_pymol_error`: re-raise as `ToolError` with stdout and traceback folded in) at `aa6a3b5bf5602d8327129740f0a2cd6e6463fed7`.
- Plugin framing, token check, handlers, serialiser: agentic-pymol `pymol_plugin/__init__.py:66-381` at the same revision.
- Output capture, `do` parsing, main-thread queue, App Nap guard, crash guard: MCPymol `src/mcpymol/plugin.py:300-1240` at `2710357ca25eab8e71b0aea931807c0e0d5bdc0b` (`_problem_lines`, `_truncate`, `_Tap`, `_OutputCapture`, `_do_prefix`, `_literal_command`, `_failure_message`, `_MainThreadJob`, `_queue_job`, `_on_main_thread`, `_new_parser`, `_run_lines`, `_ObjCRuntime`, `_AppNapGuard`, `_refuse_crashing_selection`).
- Test shape: `none: no existing tests in this repository`; tests follow endnote-hyperpowers' plain pytest functions with fixtures from `tests/conftest.py` and helpers under `tests/support/` (`pythonpath = ["tests"]`).

To re-read the references, clone them at the pinned revisions:

```bash
git clone https://github.com/Arcadia-Science/agentic-pymol "$TMPDIR/agentic-pymol" && git -C "$TMPDIR/agentic-pymol" checkout aa6a3b5bf5602d8327129740f0a2cd6e6463fed7
git clone https://github.com/chemrich/MCPymol "$TMPDIR/mcpymol" && git -C "$TMPDIR/mcpymol" checkout 2710357ca25eab8e71b0aea931807c0e0d5bdc0b
```

## File map

```
pyproject.toml, uv.lock, vrzn.toml, README.md, .gitignore
src/pymol_hyperpowers/
  __init__.py      __version__
  protocol.py      frame format, caps, PROTOCOL_VERSION                       Task 1
  plugin.py        the file PyMOL runs; sections added by Tasks 2-9
  client.py        one TCP connection to one session; errors; hello           Task 10
  registry.py      list, hello, prune and sort sessions                       Task 11
  selection.py     selected session per process; ask-when-ambiguous           Task 12
  types.py         result dataclasses                                         Task 13
  app.py           MCPServer, instructions, ToolContext, build_server         Task 13
  tools/__init__.py
  tools/session.py list_sessions, use_session, status                         Task 13
  tools/escape.py  do, run                                                    Task 13
  tools/query.py   iterate ... select                                         Task 14
  tools/geometry.py, tools/align.py, tools/view.py                            Task 14
  tools/io.py      fetch, load, save                                          Task 15
  tools/images.py  render, screenshot                                         Task 15
  cli.py           serve, install-plugin, uninstall-plugin, plugin-path, sessions   Task 16
tests/
  conftest.py      --run-network; fake_cmd and plugin_session fixtures; live rule
  support/         py310.py, fake_pymol.py, raw_server.py, mcp_client.py, live.py
  unit/            one test module per task
  live/            test_live_sessions.py, test_live_tools.py                  Task 17
  data/peptide.pdb                                                            Task 17
```

`plugin.py` grows section by section. Each task appends its section at the end of the file, except Task 9, whose autostart block must stay last. Add each task's new imports to the import block at the top, keeping it sorted (ruff's isort rule will say so if not).

---

### Task 1: Project scaffold and wire framing

**Risk tier:** standard — new package skeleton, tooling configuration and a protocol module other code depends on.

**Depends on:** none

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `README.md`, `src/pymol_hyperpowers/__init__.py`, `src/pymol_hyperpowers/protocol.py`, `tests/conftest.py`, `tests/unit/test_protocol.py`
- Generated: `uv.lock`

**Interfaces:**
- Consumes: nothing.
- Produces: `pymol_hyperpowers.protocol`: `PROTOCOL_VERSION: int = 1`, `MAX_FRAME_BYTES: int = 16 * 1024 * 1024`, `LENGTH_HEADER: struct.Struct` (`">I"`), `class FrameTooLargeError(ValueError)` with attribute `size: int`, `class PeerClosedError(ConnectionError)`, `encode_frame(payload: dict[str, Any]) -> bytes` (raises `FrameTooLargeError`, or `ValueError` for non-finite floats), `recv_exactly(sock: socket.socket, n: int) -> bytes` (raises `PeerClosedError`), `recv_frame(sock) -> dict[str, Any]` (raises `FrameTooLargeError`, `PeerClosedError`, `ValueError`), `send_frame(sock, payload) -> None`. `pymol_hyperpowers.__version__: str`. The pytest option `--run-network`.

**Mirror:** `/Users/johnss51/Development/agents/endnote-hyperpowers/pyproject.toml:1-93` for the configuration; agentic-pymol `pymol_plugin/__init__.py:150-188` for the framing functions.

- [ ] **Step 1: Write the project files**

Create `pyproject.toml`:

```toml
[build-system]
requires = ["uv_build>=0.13,<0.14"]
build-backend = "uv_build"

[project]
name = "pymol-hyperpowers"
version = "0.1.0"
description = "MCP server and PyMOL plugin that let agents control any open PyMOL session."
readme = "README.md"
requires-python = ">=3.12"
dependencies = [
    "mcp>=2.3,<2.4",
]

[project.scripts]
pymol-hyperpowers = "pymol_hyperpowers.cli:main"

[dependency-groups]
dev = [
    "mypy>=1.15",
    "pytest>=8.3",
    "pytest-timeout>=2.3",
    "ruff>=0.11",
]

[tool.ruff]
line-length = 120
target-version = "py312"
src = ["src", "tests"]
extend-exclude = ["docs"]  # the spec and plan are prose; ruff would reformat their code blocks

[tool.ruff.per-file-target-version]
# PyMOL embeds Python 3.10, and the plugin runs inside it.
"src/pymol_hyperpowers/plugin.py" = "py310"

[tool.ruff.lint]
select = ["ALL"]
ignore = [
    "COM812",   # conflicts with ruff format
    "ISC001",   # conflicts with ruff format
    "D",        # reST field-list docstrings are checked in review; pydocstyle has no reST convention
    "FBT",      # MCP tool signatures take boolean flags by design
    "TRY003",
    "EM101",
    "EM102",
    "PLR0913",  # MCP tools mirror PyMOL's argument lists
    "C901",
    "PLR0911",
    "PLR0912",
    "PLR0915",
    "TC",       # runtime-vs-typing import placement adds churn without catching bugs here
    "CPY",      # copyright headers are not used
]

[tool.ruff.lint.per-file-ignores]
"tests/**" = ["S101", "S105", "S106", "S107", "S311", "S603", "S607", "S608", "PLR2004", "ANN", "ARG", "INP001", "SLF001", "T201"]
# The fake mirrors PyMOL's parameter names and signatures.
"tests/support/fake_pymol.py" = ["A002", "PLR0917"]
# The plugin runs inside PyMOL: it executes agent code by design (exec, eval), prints to PyMOL's
# console, reaches PyMOL internals (cmd._cmd, cmd._COb), imports PyMOL and optional modules lazily,
# and must never let one failure stop the listener.
"src/pymol_hyperpowers/plugin.py" = ["S102", "S307", "BLE001", "T201", "SLF001", "ANN401", "PLC0415"]
# Values read off the wire are JSON of any shape; the tools convert them.
"src/pymol_hyperpowers/client.py" = ["ANN401"]
# Tool parameter names (type, format) are agentic-pymol's public contract, and a tool's
# parameters become its named arguments, so PyMOL-sized argument lists stay as they are.
"src/pymol_hyperpowers/tools/*.py" = ["A002", "PLR0917"]
"src/pymol_hyperpowers/cli.py" = ["T201"]

[tool.mypy]
strict = true
python_version = "3.12"
files = ["src"]

[[tool.mypy.overrides]]
# PyMOL, chempy and numpy exist only inside PyMOL; the plugin imports them lazily.
module = ["pymol", "pymol.*", "chempy", "chempy.*", "numpy", "pmg_qt", "pmg_qt.*"]
ignore_missing_imports = true

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["tests"]
addopts = "-ra -m 'not live'"
timeout = 120
markers = [
    "live: starts real headless PyMOL processes; deselected unless -m live",
    "network: contacts RCSB; skipped unless --run-network",
]
```

Create `.gitignore`:

```
__pycache__/
*.py[cod]
.venv/
.pytest_cache/
.mypy_cache/
.ruff_cache/
dist/
build/
```

Create `README.md` (Task 17 replaces it with the full README):

```markdown
# pymol-hyperpowers

An MCP server and PyMOL plugin that let agents in Claude Code, Codex and Antigravity control any open PyMOL session.
```

Create `src/pymol_hyperpowers/__init__.py`:

```python
"""MCP server and PyMOL plugin that let agents control any open PyMOL session."""

from importlib.metadata import version

__version__ = version("pymol-hyperpowers")
```

Create `tests/conftest.py`:

```python
"""Shared pytest configuration: the opt-in network marker."""

from __future__ import annotations

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--run-network", action="store_true", default=False, help="run tests that contact RCSB")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--run-network"):
        return
    skip = pytest.mark.skip(reason="needs --run-network")
    for item in items:
        if "network" in item.keywords:
            item.add_marker(skip)
```

Run: `uv sync`
Expected: creates `.venv` and `uv.lock`, installs the dev group. The `pymol-hyperpowers` console script points at `cli.py`, which Task 16 writes; nothing runs it before then.

- [ ] **Step 2: Write the failing tests**

Create `tests/unit/test_protocol.py`:

```python
import json
import socket
import struct

import pytest

from pymol_hyperpowers import protocol


def test_frame_round_trip_keeps_non_ascii_text():
    left, right = socket.socketpair()
    with left, right:
        protocol.send_frame(left, {"op": "call", "args": ["Ångström"]})
        assert protocol.recv_frame(right) == {"op": "call", "args": ["Ångström"]}


def test_frame_is_big_endian_length_then_compact_utf8_json():
    frame = protocol.encode_frame({"a": "é"})
    body = json.dumps({"a": "é"}, ensure_ascii=False, separators=(",", ":")).encode()
    assert frame == struct.pack(">I", len(body)) + body


def test_encode_refuses_an_oversized_payload(monkeypatch):
    monkeypatch.setattr(protocol, "MAX_FRAME_BYTES", 10)
    with pytest.raises(protocol.FrameTooLargeError) as raised:
        protocol.encode_frame({"data": "x" * 20})
    assert raised.value.size > 10


def test_recv_refuses_an_oversized_header_without_reading_the_body():
    left, right = socket.socketpair()
    with left, right:
        left.sendall(struct.pack(">I", protocol.MAX_FRAME_BYTES + 1))
        with pytest.raises(protocol.FrameTooLargeError):
            protocol.recv_frame(right)


def test_recv_reports_the_peer_closing_mid_frame():
    left, right = socket.socketpair()
    with right:
        left.sendall(struct.pack(">I", 50) + b'{"a":')
        left.close()
        with pytest.raises(protocol.PeerClosedError):
            protocol.recv_frame(right)


def test_recv_rejects_a_payload_that_is_not_an_object():
    left, right = socket.socketpair()
    with left, right:
        body = b"[1,2]"
        left.sendall(struct.pack(">I", len(body)) + body)
        with pytest.raises(ValueError, match="not a JSON object"):
            protocol.recv_frame(right)


def test_encode_rejects_non_finite_floats():
    with pytest.raises(ValueError, match="not JSON compliant"):
        protocol.encode_frame({"x": float("nan")})
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_protocol.py -v`
Expected: FAIL with `ImportError: cannot import name 'protocol'`.

- [ ] **Step 4: Write the protocol module**

Create `src/pymol_hyperpowers/protocol.py`:

```python
"""Wire format shared with the plugin: a 4-byte big-endian length, then UTF-8 JSON.

plugin.py keeps its own copies of these constants and functions, because PyMOL's
interpreter cannot import this package; tests/unit/test_plugin_parity.py keeps them equal.
"""

from __future__ import annotations

import json
import socket
import struct
from typing import Any

PROTOCOL_VERSION = 1
MAX_FRAME_BYTES = 16 * 1024 * 1024
LENGTH_HEADER = struct.Struct(">I")


class FrameTooLargeError(ValueError):
    """A frame's length exceeds ``MAX_FRAME_BYTES``."""

    def __init__(self, size: int) -> None:
        super().__init__(f"frame of {size} bytes exceeds the {MAX_FRAME_BYTES}-byte cap")
        self.size = size


class PeerClosedError(ConnectionError):
    """The other side closed the connection before a whole frame arrived."""


def encode_frame(payload: dict[str, Any]) -> bytes:
    """Encode one frame.

    :param payload: A JSON-serialisable object.
    :returns: The length header followed by the compact UTF-8 JSON body.
    :raises FrameTooLargeError: When the body exceeds ``MAX_FRAME_BYTES``.
    :raises ValueError: When the payload holds a non-finite float.
    """
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if len(body) > MAX_FRAME_BYTES:
        raise FrameTooLargeError(len(body))
    return LENGTH_HEADER.pack(len(body)) + body


def recv_exactly(sock: socket.socket, n: int) -> bytes:
    """Read exactly ``n`` bytes.

    :raises PeerClosedError: When the connection closes first.
    """
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise PeerClosedError("connection closed mid-frame" if buf else "connection closed")
        buf.extend(chunk)
    return bytes(buf)


def recv_frame(sock: socket.socket) -> dict[str, Any]:
    """Read one frame.

    :returns: The decoded JSON object.
    :raises FrameTooLargeError: When the header announces more than ``MAX_FRAME_BYTES``; the body is not read.
    :raises PeerClosedError: When the connection closes mid-frame.
    :raises ValueError: When the body is not a UTF-8 JSON object.
    """
    (length,) = LENGTH_HEADER.unpack(recv_exactly(sock, LENGTH_HEADER.size))
    if length > MAX_FRAME_BYTES:
        raise FrameTooLargeError(length)
    payload = json.loads(recv_exactly(sock, length).decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("frame payload is not a JSON object")  # noqa: TRY004 - callers expect ValueError
    return payload


def send_frame(sock: socket.socket, payload: dict[str, Any]) -> None:
    """Encode ``payload`` and send it whole."""
    sock.sendall(encode_frame(payload))
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_protocol.py -v`
Expected: 7 passed.

- [ ] **Step 6: Lint, format and type-check**

Run: `uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: no findings; `Success: no issues found`.

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml uv.lock .gitignore README.md src/pymol_hyperpowers/__init__.py src/pymol_hyperpowers/protocol.py tests/conftest.py tests/unit/test_protocol.py
git commit -m "Add project scaffold and wire framing"
```

---

### Task 2: Plugin foundation: constants, serialisation, framing, responses

**Risk tier:** standard — a new file with pure functions and the parity and Python 3.10 tests that guard it.

**Depends on:** Task 1

**Files:**
- Create: `src/pymol_hyperpowers/plugin.py`, `vrzn.toml`, `tests/support/__init__.py`, `tests/support/py310.py`, `tests/unit/test_plugin_parity.py`, `tests/unit/test_plugin_basics.py`

**Interfaces:**
- Consumes: `pymol_hyperpowers.protocol` (Task 1) in the parity test.
- Produces, in `pymol_hyperpowers.plugin`: `PLUGIN_VERSION = "0.1.0"`, `PROTOCOL_VERSION`, `MAX_FRAME_BYTES`, `LENGTH_HEADER`, `REPR_LIMIT = 2000`, `ATOM_FIELDS: tuple[str, ...]`, module global `cmd` (PyMOL's `cmd` module, or `None` outside PyMOL; tests replace it), `env_float(name: str, default: float) -> float`, `serialize(value: Any) -> Any`, `_maybe_numpy() -> Any`, `_maybe_chempy_indexed() -> Any`, `class FrameTooLargeError(ValueError)` (`size`), `class PeerClosedError(ConnectionError)`, `encode_frame`, `recv_exactly`, `recv_frame`, `send_frame` (same signatures as in `protocol`), `ok_response(value: Any, stdout: str = "") -> dict[str, Any]`, `error_response(error_type: str, message: str, traceback_text: str = "", stdout: str = "") -> dict[str, Any]`. In tests: `support.py310.python310() -> str` and `support.py310.PLUGIN_PATH: Path`.

**Mirror:** agentic-pymol `pymol_plugin/__init__.py:66-147` (serialiser) and `:150-188` (framing).

- [ ] **Step 1: Write the failing tests**

Create `tests/support/__init__.py`:

```python
"""Helpers shared by the tests."""
```

Create `tests/support/py310.py`:

```python
"""Find a Python 3.10 interpreter, PyMOL's embedded version, for tests that run the plugin under it."""

import subprocess
from pathlib import Path

import pytest

PLUGIN_PATH = Path(__file__).resolve().parents[2] / "src" / "pymol_hyperpowers" / "plugin.py"


def python310() -> str:
    found = subprocess.run(
        ["uv", "python", "find", "--no-project", "3.10"], capture_output=True, text=True, check=False
    )
    path = found.stdout.strip()
    if found.returncode != 0 or not path:
        pytest.fail("No Python 3.10 interpreter found; run `uv python install 3.10`")
    return path
```

Create `tests/unit/test_plugin_parity.py`:

```python
import subprocess
from importlib.metadata import version

from pymol_hyperpowers import plugin, protocol
from support.py310 import PLUGIN_PATH, python310

IMPORT_AS_MODULE = (
    "import importlib.util, sys\n"
    "spec = importlib.util.spec_from_file_location('pymol_hyperpowers.plugin', sys.argv[1])\n"
    "module = importlib.util.module_from_spec(spec)\n"
    "sys.modules[spec.name] = module\n"
    "spec.loader.exec_module(module)\n"
    "print(module.PLUGIN_VERSION)\n"
)


def test_protocol_constants_match_the_server_copy():
    assert plugin.PROTOCOL_VERSION == protocol.PROTOCOL_VERSION
    assert plugin.MAX_FRAME_BYTES == protocol.MAX_FRAME_BYTES
    assert plugin.LENGTH_HEADER.format == protocol.LENGTH_HEADER.format


def test_plugin_version_matches_the_package_version():
    assert version("pymol-hyperpowers") == plugin.PLUGIN_VERSION


def test_plugin_frames_decode_with_the_server_framing_and_back():
    payload = {"ok": True, "value": ["Ångström", 1.5, None], "stdout": ""}
    assert plugin.encode_frame(payload) == protocol.encode_frame(payload)


def test_plugin_compiles_under_python_310():
    interpreter = python310()
    result = subprocess.run(
        [interpreter, "-I", "-m", "py_compile", str(PLUGIN_PATH)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


def test_plugin_imports_under_python_310_without_starting_anything():
    interpreter = python310()
    result = subprocess.run(
        [interpreter, "-I", "-c", IMPORT_AS_MODULE, str(PLUGIN_PATH)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == plugin.PLUGIN_VERSION
```

Create `tests/unit/test_plugin_basics.py`:

```python
import math
import socket
import types

import pytest

from pymol_hyperpowers import plugin


class FakeArray:
    def __init__(self, data):
        self.data = data
        self.shape = (len(data), len(data[0]))
        self.dtype = "float32"

    def tolist(self):
        return self.data


class FakeAtom:
    name = "CA"
    resn = "ALA"
    resi = "1"
    chain = "A"
    b = float("nan")
    index = 7
    coord = (1.0, 2.0, 3.0)


class FakeIndexed:
    def __init__(self, atoms):
        self.atom = atoms


def test_plain_values_pass_through():
    assert plugin.serialize(None) is None
    assert plugin.serialize(True) is True
    assert plugin.serialize(3) == 3
    assert plugin.serialize("x") == "x"
    assert plugin.serialize(1.5) == 1.5


def test_non_finite_floats_become_none_recursively():
    assert plugin.serialize(math.nan) is None
    assert plugin.serialize([math.inf, {"a": -math.inf}]) == [None, {"a": None}]


def test_tuples_become_lists_and_dict_keys_become_strings():
    assert plugin.serialize((1, (2, 3))) == [1, [2, 3]]
    assert plugin.serialize({1: "a", (2, 3): "b"}) == {"1": "a", "(2, 3)": "b"}


def test_ndarrays_carry_shape_dtype_and_data(monkeypatch):
    monkeypatch.setattr(plugin, "_maybe_numpy", lambda: types.SimpleNamespace(ndarray=FakeArray))
    value = plugin.serialize(FakeArray([[1.0, math.nan]]))
    assert value == {"_kind": "ndarray", "shape": [1, 2], "dtype": "float32", "data": [[1.0, None]]}


def test_chempy_models_list_their_atoms(monkeypatch):
    monkeypatch.setattr(plugin, "_maybe_chempy_indexed", lambda: FakeIndexed)
    value = plugin.serialize(FakeIndexed([FakeAtom()]))
    assert value == {
        "_kind": "model",
        "atoms": [
            {"name": "CA", "resn": "ALA", "resi": "1", "chain": "A", "b": None, "index": 7, "coord": [1.0, 2.0, 3.0]}
        ],
        "n_atoms": 1,
    }


def test_other_objects_become_a_clipped_repr():
    class Odd:
        def __repr__(self):
            return "x" * 5000

    value = plugin.serialize(Odd())
    assert value == {"_kind": "repr", "value": "x" * plugin.REPR_LIMIT}


def test_plugin_framing_round_trips():
    left, right = socket.socketpair()
    with left, right:
        plugin.send_frame(left, {"op": "hello", "token": "t"})
        assert plugin.recv_frame(right) == {"op": "hello", "token": "t"}


def test_plugin_framing_reports_oversized_and_closed():
    left, right = socket.socketpair()
    with right:
        left.sendall(plugin.LENGTH_HEADER.pack(plugin.MAX_FRAME_BYTES + 1))
        with pytest.raises(plugin.FrameTooLargeError):
            plugin.recv_frame(right)
        left.close()
        with pytest.raises(plugin.PeerClosedError):
            plugin.recv_exactly(right, 4)


def test_response_shapes():
    assert plugin.ok_response([1], "out") == {"ok": True, "value": [1], "stdout": "out"}
    assert plugin.error_response("BadRequest", "no", "tb", "out") == {
        "ok": False,
        "error": {"type": "BadRequest", "message": "no", "traceback": "tb"},
        "stdout": "out",
    }


def test_env_float_falls_back_on_unset_or_malformed(monkeypatch):
    monkeypatch.delenv("PYMOL_HP_TEST_VALUE", raising=False)
    assert plugin.env_float("PYMOL_HP_TEST_VALUE", 2.5) == 2.5
    monkeypatch.setenv("PYMOL_HP_TEST_VALUE", "nonsense")
    assert plugin.env_float("PYMOL_HP_TEST_VALUE", 2.5) == 2.5
    monkeypatch.setenv("PYMOL_HP_TEST_VALUE", " 7 ")
    assert plugin.env_float("PYMOL_HP_TEST_VALUE", 2.5) == 7.0
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_plugin_parity.py tests/unit/test_plugin_basics.py -v`
Expected: FAIL with `ImportError: cannot import name 'plugin'`. If `python310()` fails with "No Python 3.10 interpreter found", run `uv python install 3.10` first.

- [ ] **Step 3: Write the plugin file and the vrzn configuration**

Create `src/pymol_hyperpowers/plugin.py`:

```python
# pyright: reportMissingImports=false
"""pymol-hyperpowers plugin: lets MCP servers drive this PyMOL session.

PyMOL runs this file at startup, from the block that ``pymol-hyperpowers install-plugin``
writes into ~/.pymolrc.py. The plugin claims a scientist's name in the session registry,
listens on an ephemeral loopback port, and serves length-prefixed JSON requests from the
pymol-hyperpowers MCP server.

It must stay one file that uses only the standard library and runs on Python 3.10, the
interpreter PyMOL embeds. The protocol constants and framing functions below copy
pymol_hyperpowers/protocol.py; tests/unit/test_plugin_parity.py keeps the two equal.

Importing it as ``pymol_hyperpowers.plugin`` (the tests, the server's registry code)
never starts a listener; see the autostart block at the end of the file.
"""

from __future__ import annotations

import json
import math
import os
import socket
import struct
from typing import Any

# ── Versions and wire format ────────────────────────────────────────────────

PLUGIN_VERSION = "0.1.0"
PROTOCOL_VERSION = 1
MAX_FRAME_BYTES = 16 * 1024 * 1024
LENGTH_HEADER = struct.Struct(">I")

# The longest repr() returned for a value that has no JSON form.
REPR_LIMIT = 2000

ATOM_FIELDS = (
    "name",
    "resn",
    "resi",
    "chain",
    "segi",
    "elem",
    "ss",
    "b",
    "q",
    "vdw",
    "partial_charge",
    "formal_charge",
    "index",
    "id",
)

try:
    from pymol import cmd
except ImportError:  # imported by the MCP server or the tests, outside PyMOL
    cmd = None


def env_float(name: str, default: float) -> float:
    """Read a number from the environment.

    :param name: The variable name.
    :param default: Returned when the variable is unset, empty or not a number.
    :returns: The value as a float.
    """
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


# ── Serialisation ───────────────────────────────────────────────────────────


def serialize(value: Any) -> Any:
    """Convert a PyMOL return value into strict JSON types.

    Non-finite floats become ``None`` because strict JSON parsers reject ``NaN``.

    :param value: Anything a ``cmd`` function or agent code returned.
    :returns: ``None``, ``bool``, ``int``, ``float``, ``str``, lists and string-keyed dicts only.
    """
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (list, tuple)):
        return [serialize(item) for item in value]
    if isinstance(value, dict):
        return {str(key): serialize(item) for key, item in value.items()}
    numpy = _maybe_numpy()
    if numpy is not None and isinstance(value, numpy.ndarray):
        return {
            "_kind": "ndarray",
            "shape": list(value.shape),
            "dtype": str(value.dtype),
            "data": serialize(value.tolist()),
        }
    indexed = _maybe_chempy_indexed()
    if indexed is not None and isinstance(value, indexed):
        return {"_kind": "model", "atoms": [_serialize_atom(atom) for atom in value.atom], "n_atoms": len(value.atom)}
    return {"_kind": "repr", "value": repr(value)[:REPR_LIMIT]}


def _serialize_atom(atom: Any) -> dict[str, Any]:
    # Atoms from minimal sources lack some fields, so each is copied only if present.
    out = {field: serialize(getattr(atom, field)) for field in ATOM_FIELDS if hasattr(atom, field)}
    if hasattr(atom, "coord"):
        out["coord"] = serialize(list(atom.coord))
    return out


def _maybe_numpy() -> Any:
    try:
        import numpy as np
    except ImportError:
        return None
    return np


def _maybe_chempy_indexed() -> Any:
    try:
        from chempy.models import Indexed
    except ImportError:
        return None
    return Indexed


# ── Framing (copies pymol_hyperpowers/protocol.py) ──────────────────────────


class FrameTooLargeError(ValueError):
    """A frame's length exceeds ``MAX_FRAME_BYTES``."""

    def __init__(self, size: int) -> None:
        super().__init__(f"frame of {size} bytes exceeds the {MAX_FRAME_BYTES}-byte cap")
        self.size = size


class PeerClosedError(ConnectionError):
    """The other side closed the connection before a whole frame arrived."""


def encode_frame(payload: dict[str, Any]) -> bytes:
    """Encode one frame: the length header, then compact UTF-8 JSON.

    :raises FrameTooLargeError: When the body exceeds ``MAX_FRAME_BYTES``.
    """
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if len(body) > MAX_FRAME_BYTES:
        raise FrameTooLargeError(len(body))
    return LENGTH_HEADER.pack(len(body)) + body


def recv_exactly(sock: socket.socket, n: int) -> bytes:
    """Read exactly ``n`` bytes.

    :raises PeerClosedError: When the connection closes first.
    """
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise PeerClosedError("connection closed mid-frame" if buf else "connection closed")
        buf.extend(chunk)
    return bytes(buf)


def recv_frame(sock: socket.socket) -> dict[str, Any]:
    """Read one frame.

    :raises FrameTooLargeError: When the header announces more than ``MAX_FRAME_BYTES``.
    :raises PeerClosedError: When the connection closes mid-frame.
    :raises ValueError: When the body is not a UTF-8 JSON object.
    """
    (length,) = LENGTH_HEADER.unpack(recv_exactly(sock, LENGTH_HEADER.size))
    if length > MAX_FRAME_BYTES:
        raise FrameTooLargeError(length)
    payload = json.loads(recv_exactly(sock, length).decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("frame payload is not a JSON object")  # noqa: TRY004 - callers expect ValueError
    return payload


def send_frame(sock: socket.socket, payload: dict[str, Any]) -> None:
    """Encode ``payload`` and send it whole."""
    sock.sendall(encode_frame(payload))


# ── Responses ───────────────────────────────────────────────────────────────


def ok_response(value: Any, stdout: str = "") -> dict[str, Any]:
    """A success response; the dispatcher adds ``request_id``."""
    return {"ok": True, "value": value, "stdout": stdout}


def error_response(error_type: str, message: str, traceback_text: str = "", stdout: str = "") -> dict[str, Any]:
    """A failure response; the dispatcher adds ``request_id``."""
    return {
        "ok": False,
        "error": {"type": error_type, "message": message, "traceback": traceback_text},
        "stdout": stdout,
    }
```

Create `vrzn.toml`:

```toml
[[locations]]
file = "pyproject.toml"
type = "pyproject-version"

[[locations]]
file = "src/pymol_hyperpowers/plugin.py"
type = "custom"
label = "plugin version"
template = 'PLUGIN_VERSION = "{version}"'
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_plugin_parity.py tests/unit/test_plugin_basics.py -v`
Expected: 15 passed.

- [ ] **Step 5: Check that vrzn finds both version locations**

Run: `vrzn get`
Expected: both `pyproject.toml` and the plugin version show `0.1.0`.

- [ ] **Step 6: Lint, format and type-check**

Run: `uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: no findings.

- [ ] **Step 7: Commit**

```bash
git add src/pymol_hyperpowers/plugin.py vrzn.toml tests/support/__init__.py tests/support/py310.py tests/unit/test_plugin_parity.py tests/unit/test_plugin_basics.py
git commit -m "Add plugin foundation: serialisation, framing, responses"
```

---
### Task 3: Plugin session registry

**Risk tier:** high — file locking across processes and the code that creates and removes durable session records other processes trust.

**Depends on:** Task 2

**Files:**
- Modify: `src/pymol_hyperpowers/plugin.py` (imports; append the registry section)
- Create: `tests/unit/test_plugin_registry.py`

**Interfaces:**
- Consumes: nothing beyond Task 2's module.
- Produces, in `pymol_hyperpowers.plugin` (the server's `registry.py` imports these too): `STATE_DIR_ENV = "PYMOL_HP_STATE_DIR"`, `LOCK_NAME = ".lock"`, `CLAIM_PREFIX = ".claim-"`, `CLAIM_SUFFIX = ".tmp"`, `TEMP_CLAIM_MAX_AGE_S = 60.0`, `RECORD_FIELDS: dict[str, type]`, `SCIENTIST_NAMES: tuple[str, ...]` (100 names), `state_dir() -> Path`, `sessions_dir() -> Path`, `ensure_sessions_dir(directory: Path) -> None`, `registry_lock(directory: Path)` (context manager), `class FileSnapshot(NamedTuple)` (`dev`, `ino`, `size`, `mtime_ns`), `class RegistryEntry(NamedTuple)` (`path: Path`, `snapshot: FileSnapshot`, `record: dict[str, Any] | None`), `parse_record(data: bytes) -> dict[str, Any] | None`, `read_entry(path: Path) -> RegistryEntry | None`, `record_path(directory: Path, name: str) -> Path`, `remove_if_owned_locked(path: Path, *, session_id: str | None = None, snapshot: FileSnapshot | None = None) -> bool`, `try_claim_locked(directory: Path, name: str, record: dict[str, Any]) -> bool`, `candidate_names(names: Sequence[str], rng: random.Random) -> Iterator[str]`, `claim_name(directory: Path, record: dict[str, Any], names: Sequence[str] = SCIENTIST_NAMES, rng: random.Random | None = None) -> str`, `remove_own_record(directory: Path, name: str, session_id: str) -> bool`, `check_own_record(directory: Path, name: str, session_id: str) -> str` (`"ok"`, `"missing"` or `"taken"`), `is_claim_file(path: Path) -> bool`, `remove_old_claim_locked(path: Path, now: float, max_age: float = TEMP_CLAIM_MAX_AGE_S) -> bool`.

The spec's rules this task implements: the state directory and its 0700 mode; write-temp-then-hard-link claims with mode 0600 records; suffixes `-2`, `-3` once every name is taken; one `fcntl.flock` on `sessions/.lock` around every change; removal only when the session ID still matches or, for an unparsable file, the `(st_dev, st_ino, st_size, st_mtime_ns)` snapshot still matches; `FileNotFoundError` during removal ignored.

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_plugin_registry.py`:

```python
import json
import os
import random
import re
import stat
import subprocess
import sys
import threading
import time

import pytest

from pymol_hyperpowers import plugin
from support.py310 import PLUGIN_PATH, python310


def make_record(session_id="sid-1", **extra):
    record = {
        "session_id": session_id,
        "token": "secret",
        "host": "127.0.0.1",
        "port": 50000,
        "pid": os.getpid(),
        "started_at": "2026-11-20T10:42:07.512Z",
        "protocol": 1,
        "plugin_version": "0.1.0",
        "pymol_version": "3.1.9",
    }
    record.update(extra)
    return record


def test_state_dir_prefers_the_override_then_xdg_then_home(monkeypatch, tmp_path):
    monkeypatch.setenv("PYMOL_HP_STATE_DIR", str(tmp_path / "override"))
    assert plugin.state_dir() == tmp_path / "override"
    monkeypatch.delenv("PYMOL_HP_STATE_DIR")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    assert plugin.sessions_dir() == tmp_path / "xdg" / "pymol-hyperpowers" / "sessions"
    monkeypatch.delenv("XDG_STATE_HOME")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert plugin.state_dir() == tmp_path / "home" / ".local" / "state" / "pymol-hyperpowers"


def test_claim_writes_a_complete_private_record_and_leaves_no_temp_file(tmp_path):
    directory = tmp_path / "sessions"
    assert plugin.claim_name(directory, make_record(), names=("Franklin",)) == "Franklin"
    path = directory / "Franklin.json"
    assert json.loads(path.read_text()) == {**make_record(), "name": "Franklin"}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    assert sorted(p.name for p in directory.iterdir()) == [".lock", "Franklin.json"]


def test_taken_names_fall_through_to_suffixes(tmp_path):
    directory = tmp_path / "sessions"
    names = ("Franklin", "Pauling")
    first = plugin.claim_name(directory, make_record("a"), names=names)
    second = plugin.claim_name(directory, make_record("b"), names=names)
    third = plugin.claim_name(directory, make_record("c"), names=names, rng=random.Random(0))
    assert {first, second} == {"Franklin", "Pauling"}
    assert third in {"Franklin-2", "Pauling-2"}


def test_claim_refuses_an_empty_name_list(tmp_path):
    with pytest.raises(ValueError, match="names"):
        plugin.claim_name(tmp_path / "sessions", make_record(), names=())


def test_concurrent_claims_from_threads_get_distinct_names(tmp_path):
    directory = tmp_path / "sessions"
    names = []
    lock = threading.Lock()

    def claim(i):
        name = plugin.claim_name(directory, make_record(f"sid-{i}"))
        with lock:
            names.append(name)

    threads = [threading.Thread(target=claim, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(set(names)) == 8
    for name in names:
        assert json.loads((directory / f"{name}.json").read_text())["name"] == name


CLAIM_IN_CHILD = (
    "import sys\n"
    "from pathlib import Path\n"
    "from pymol_hyperpowers import plugin\n"
    "record = {'session_id': sys.argv[2], 'token': 't', 'host': '127.0.0.1', 'port': 1, 'pid': 1,\n"
    "          'started_at': '2026-11-20T10:42:07.512Z', 'protocol': 1}\n"
    "print(plugin.claim_name(Path(sys.argv[1]), record, names=('Franklin', 'Pauling', 'Perutz')))\n"
)


def test_concurrent_claims_from_processes_get_distinct_names(tmp_path):
    directory = tmp_path / "sessions"
    children = [
        subprocess.Popen(
            [sys.executable, "-c", CLAIM_IN_CHILD, str(directory), f"sid-{i}"], stdout=subprocess.PIPE, text=True
        )
        for i in range(6)
    ]
    names = [child.communicate(timeout=60)[0].strip() for child in children]
    assert len(set(names)) == 6
    assert sum(name.endswith("-2") for name in names) == 3


def test_scientist_names_are_unique_single_ascii_words():
    names = plugin.SCIENTIST_NAMES
    assert len(names) >= 80
    assert len({name.lower() for name in names}) == len(names)
    assert all(re.fullmatch(r"[A-Z][A-Za-z]+", name) for name in names)


def test_removal_by_session_id_spares_another_sessions_file(tmp_path):
    directory = tmp_path / "sessions"
    plugin.claim_name(directory, make_record("mine"), names=("Franklin",))
    assert not plugin.remove_own_record(directory, "Franklin", "someone-else")
    assert (directory / "Franklin.json").exists()
    assert plugin.remove_own_record(directory, "Franklin", "mine")
    assert not (directory / "Franklin.json").exists()
    assert not plugin.remove_own_record(directory, "Franklin", "mine")


def test_remove_own_record_tolerates_a_missing_directory(tmp_path):
    assert not plugin.remove_own_record(tmp_path / "gone", "Franklin", "mine")


def test_unparsable_file_is_removed_only_while_its_snapshot_matches(tmp_path):
    directory = tmp_path / "sessions"
    plugin.ensure_sessions_dir(directory)
    path = directory / "Broken.json"
    path.write_text("{not json")
    entry = plugin.read_entry(path)
    assert entry is not None
    assert entry.record is None
    # Replaced between the read and the prune: a different file now, so it survives.
    path.unlink()
    path.write_text("{still not json, and longer}")
    with plugin.registry_lock(directory):
        assert not plugin.remove_if_owned_locked(path, snapshot=entry.snapshot)
    assert path.exists()
    fresh = plugin.read_entry(path)
    with plugin.registry_lock(directory):
        assert plugin.remove_if_owned_locked(path, snapshot=fresh.snapshot)
    assert not path.exists()


def test_parsable_record_replaced_by_another_session_survives_a_prune(tmp_path):
    directory = tmp_path / "sessions"
    plugin.claim_name(directory, make_record("old"), names=("Franklin",))
    plugin.remove_own_record(directory, "Franklin", "old")
    plugin.claim_name(directory, make_record("new"), names=("Franklin",))
    with plugin.registry_lock(directory):
        assert not plugin.remove_if_owned_locked(directory / "Franklin.json", session_id="old")
    assert json.loads((directory / "Franklin.json").read_text())["session_id"] == "new"


def test_remove_if_owned_needs_exactly_one_identity(tmp_path):
    with pytest.raises(ValueError, match="exactly one"):
        plugin.remove_if_owned_locked(tmp_path / "x.json")


def test_records_with_missing_or_mistyped_fields_are_unparsable():
    good = {**make_record(), "name": "Franklin"}
    assert plugin.parse_record(json.dumps(good).encode()) == good
    assert plugin.parse_record(json.dumps({**good, "port": "1"}).encode()) is None
    assert plugin.parse_record(json.dumps({**good, "pid": True}).encode()) is None
    missing = dict(good)
    del missing["token"]
    assert plugin.parse_record(json.dumps(missing).encode()) is None
    assert plugin.parse_record(b"\xff") is None
    assert plugin.parse_record(b"[1]") is None


def test_check_own_record_reports_ok_missing_and_taken(tmp_path):
    directory = tmp_path / "sessions"
    plugin.claim_name(directory, make_record("mine"), names=("Franklin",))
    assert plugin.check_own_record(directory, "Franklin", "mine") == "ok"
    assert plugin.check_own_record(directory, "Franklin", "other") == "taken"
    assert plugin.check_own_record(directory, "Pauling", "mine") == "missing"


def test_only_old_claim_files_are_removed(tmp_path):
    directory = tmp_path / "sessions"
    plugin.ensure_sessions_dir(directory)
    old = directory / ".claim-old.tmp"
    new = directory / ".claim-new.tmp"
    old.write_text("{}")
    new.write_text("{}")
    now = time.time()
    os.utime(old, (now - 120, now - 120))
    assert plugin.is_claim_file(old)
    assert not plugin.is_claim_file(directory / "Franklin.json")
    with plugin.registry_lock(directory):
        assert plugin.remove_old_claim_locked(old, now)
        assert not plugin.remove_old_claim_locked(new, now)
    assert not old.exists()
    assert new.exists()


REGISTRY_UNDER_310 = (
    "import importlib.util, sys\n"
    "from pathlib import Path\n"
    "spec = importlib.util.spec_from_file_location('pymol_hyperpowers.plugin', sys.argv[1])\n"
    "module = importlib.util.module_from_spec(spec)\n"
    "sys.modules[spec.name] = module\n"
    "spec.loader.exec_module(module)\n"
    "directory = Path(sys.argv[2])\n"
    "record = {'session_id': 'sid', 'token': 't', 'host': '127.0.0.1', 'port': 1, 'pid': 1,\n"
    "          'started_at': '2026-11-20T10:42:07.512Z', 'protocol': 1}\n"
    "name = module.claim_name(directory, record)\n"
    "assert module.check_own_record(directory, name, 'sid') == 'ok'\n"
    "assert module.remove_own_record(directory, name, 'sid')\n"
    "print('ok')\n"
)


def test_registry_runs_under_python_310(tmp_path):
    result = subprocess.run(
        [python310(), "-I", "-c", REGISTRY_UNDER_310, str(PLUGIN_PATH), str(tmp_path / "sessions")],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_plugin_registry.py -v`
Expected: FAIL with `AttributeError: module 'pymol_hyperpowers.plugin' has no attribute 'state_dir'` (and similar).

- [ ] **Step 3: Write the registry section**

Add imports to `src/pymol_hyperpowers/plugin.py`:

```python
import contextlib
import fcntl
import itertools
import random
import uuid
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import NamedTuple
```

Append to `src/pymol_hyperpowers/plugin.py`:

```python
# ── Session registry ────────────────────────────────────────────────────────
# Every change to the sessions directory holds an exclusive flock on sessions/.lock, and
# every removal re-reads its target under that lock: without it, a claim could land between
# a reader's check and its unlink. Reading takes no lock, because a record appears complete,
# created by hard link. The MCP server imports these functions too.

STATE_DIR_ENV = "PYMOL_HP_STATE_DIR"
LOCK_NAME = ".lock"
CLAIM_PREFIX = ".claim-"
CLAIM_SUFFIX = ".tmp"
TEMP_CLAIM_MAX_AGE_S = 60.0

# The fields a record must hold, with their JSON types; anything less is unparsable.
RECORD_FIELDS: dict[str, type] = {
    "name": str,
    "session_id": str,
    "token": str,
    "host": str,
    "port": int,
    "pid": int,
    "started_at": str,
    "protocol": int,
}

# Mostly crystallographers, structural biologists and chemists. Unique ignoring case,
# because use_session matches names case-insensitively.
SCIENTIST_NAMES: tuple[str, ...] = (
    "Franklin", "Pauling", "Perutz", "Hodgkin", "Lonsdale", "Yonath", "Ramachandran", "Kendrew",
    "Bragg", "Laue", "Crick", "Wilkins", "Klug", "Henderson", "Dubochet", "Kornberg",
    "Steitz", "Ramakrishnan", "Huber", "Deisenhofer", "Kabsch", "Rossmann", "Richardson", "Levitt",
    "Karplus", "Warshel", "Anfinsen", "Sanger", "Corey", "Branson", "Bernal", "Astbury",
    "Phillips", "Fersht", "Hendrickson", "Lipscomb", "Hauptman", "Karle", "Ewald", "Patterson",
    "Harker", "Sayre", "Debye", "Scherrer", "Bijvoet", "Hoppe", "Brunger", "Terwilliger",
    "Emsley", "Cowtan", "Sheldrick", "Wlodawer", "Moult", "Jumper", "Lehn", "Pedersen",
    "Sharpless", "Bertozzi", "Meldal", "Curie", "Woodward", "Fukui", "Mulliken", "Langmuir",
    "Hinshelwood", "Polanyi", "Eyring", "Onsager", "Kohn", "Pople", "Zewail", "Mullis",
    "Doudna", "Charpentier", "Ochoa", "Chargaff", "Avery", "Hershey", "Meselson", "Nirenberg",
    "Khorana", "Holley", "Brenner", "Monod", "Boyer", "Skou", "Agre", "MacKinnon",
    "Lefkowitz", "Kobilka", "Stoddart", "Feringa", "Sauvage", "Betzig", "Moerner", "Shechtman",
    "Shimomura", "Tsien", "Grubbs", "Wuthrich",
)  # fmt: skip


def state_dir() -> Path:
    """The parent of ``sessions/``.

    :returns: ``$PYMOL_HP_STATE_DIR``, else ``$XDG_STATE_HOME/pymol-hyperpowers``, else
        ``~/.local/state/pymol-hyperpowers``.
    """
    override = os.environ.get(STATE_DIR_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_STATE_HOME", "").strip()
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "state"
    return base / "pymol-hyperpowers"


def sessions_dir() -> Path:
    """The registry directory, ``state_dir() / "sessions"``."""
    return state_dir() / "sessions"


def ensure_sessions_dir(directory: Path) -> None:
    """Create ``directory`` and its parents, and make it private (mode 0700).

    :raises OSError: When it cannot be created.
    """
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.chmod(0o700)


@contextlib.contextmanager
def registry_lock(directory: Path) -> Iterator[None]:
    """Hold the exclusive registry lock. The operating system releases it if the holder dies.

    Separate ``open`` calls get separate locks, so this also excludes other threads.
    """
    fd = os.open(directory / LOCK_NAME, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)  # closing the descriptor releases the lock


class FileSnapshot(NamedTuple):
    """What identifies one version of a file that has no session ID to check."""

    dev: int
    ino: int
    size: int
    mtime_ns: int


class RegistryEntry(NamedTuple):
    """One ``*.json`` file in the registry as it was read."""

    path: Path
    snapshot: FileSnapshot
    record: dict[str, Any] | None  # None when the file is unreadable or unparsable


def _snapshot(st: os.stat_result) -> FileSnapshot:
    return FileSnapshot(st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)


def parse_record(data: bytes) -> dict[str, Any] | None:
    """Parse a session record.

    :returns: The record, or None when it is not UTF-8 JSON or lacks a field in ``RECORD_FIELDS``.
    """
    try:
        record = json.loads(data.decode("utf-8"))
    except ValueError:  # UnicodeDecodeError and JSONDecodeError are both ValueErrors
        return None
    if not isinstance(record, dict):
        return None
    for key, kind in RECORD_FIELDS.items():
        value = record.get(key)
        if not isinstance(value, kind) or isinstance(value, bool):
            return None
    return record


def read_entry(path: Path) -> RegistryEntry | None:
    """Read one registry file; its snapshot and contents come from the same open file.

    :returns: The entry, or None when the file does not exist.
    """
    try:
        fd = os.open(path, os.O_RDONLY)
    except FileNotFoundError:
        return None
    except OSError:
        # Unreadable: still an entry, judged stale and removed by its snapshot.
        try:
            return RegistryEntry(path, _snapshot(path.stat()), None)
        except OSError:
            return None
    try:
        st = os.fstat(fd)
        chunks = []
        while chunk := os.read(fd, 65536):
            chunks.append(chunk)
    finally:
        os.close(fd)
    return RegistryEntry(path, _snapshot(st), parse_record(b"".join(chunks)))


def record_path(directory: Path, name: str) -> Path:
    """The file that holds the session named ``name``."""
    return directory / f"{name}.json"


def remove_if_owned_locked(path: Path, *, session_id: str | None = None, snapshot: FileSnapshot | None = None) -> bool:
    """Remove ``path`` only if it is still the file the caller means. The caller holds the registry lock.

    :param session_id: For a parsable record: remove only if it holds this session ID.
    :param snapshot: For an unparsable file: remove only if it still has this snapshot.
    :returns: True if the file was removed.
    :raises ValueError: Unless exactly one of ``session_id`` and ``snapshot`` is given.
    """
    if (session_id is None) == (snapshot is None):
        raise ValueError("pass exactly one of session_id and snapshot")
    entry = read_entry(path)
    if entry is None:
        return False
    if session_id is not None:
        owned = entry.record is not None and entry.record["session_id"] == session_id
    else:
        owned = entry.snapshot == snapshot
    if not owned:
        return False
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True


def try_claim_locked(directory: Path, name: str, record: dict[str, Any]) -> bool:
    """Claim ``name`` by hard-linking a complete record into place. The caller holds the registry lock.

    :param record: The session record; its ``name`` field is set to ``name``.
    :returns: True if the name was free and now holds this record; False if a file already holds it.
    :raises OSError: When the directory cannot be written or does not support hard links.
    """
    data = (json.dumps({**record, "name": name}, indent=2) + "\n").encode("utf-8")
    temp = directory / f"{CLAIM_PREFIX}{uuid.uuid4().hex}{CLAIM_SUFFIX}"
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        record_path(directory, name).hardlink_to(temp)
    except FileExistsError:
        return False
    finally:
        with contextlib.suppress(FileNotFoundError):
            temp.unlink()
    return True


def candidate_names(names: Sequence[str], rng: random.Random) -> Iterator[str]:
    """Yield ``names`` in random order, then ``Name-2``, ``Name-3`` and so on, without end."""
    order = list(names)
    rng.shuffle(order)
    yield from order
    for suffix in itertools.count(2):
        for name in order:
            yield f"{name}-{suffix}"


def claim_name(
    directory: Path,
    record: dict[str, Any],
    names: Sequence[str] = SCIENTIST_NAMES,
    rng: random.Random | None = None,
) -> str:
    """Claim the first free candidate name for ``record``.

    :param directory: The sessions directory; created if missing.
    :param record: The session record without its name.
    :param names: Base names to draw from.
    :param rng: Shuffles the names; defaults to ``random.SystemRandom()``.
    :returns: The claimed name.
    :raises ValueError: When ``names`` is empty.
    :raises OSError: When the directory cannot be created or written.
    """
    if not names:
        raise ValueError("names must not be empty")
    ensure_sessions_dir(directory)
    chooser = rng if rng is not None else random.SystemRandom()
    with registry_lock(directory):
        for name in candidate_names(names, chooser):
            if try_claim_locked(directory, name, record):
                return name
    raise RuntimeError("candidate_names ended")  # it yields without end


def remove_own_record(directory: Path, name: str, session_id: str) -> bool:
    """Remove this session's record, leaving a file another session now owns in place.

    :returns: True if a file was removed.
    """
    if not directory.is_dir():
        return False
    with registry_lock(directory):
        return remove_if_owned_locked(record_path(directory, name), session_id=session_id)


def check_own_record(directory: Path, name: str, session_id: str) -> str:
    """Report whether ``name``'s file still belongs to this session.

    :returns: ``"ok"``, ``"missing"`` (no file), or ``"taken"`` (another record, or unparsable).
    """
    entry = read_entry(record_path(directory, name))
    if entry is None:
        return "missing"
    if entry.record is not None and entry.record["session_id"] == session_id:
        return "ok"
    return "taken"


def is_claim_file(path: Path) -> bool:
    """True for a claim's temporary file, ``.claim-<hex>.tmp``."""
    return path.name.startswith(CLAIM_PREFIX) and path.name.endswith(CLAIM_SUFFIX)


def remove_old_claim_locked(path: Path, now: float, max_age: float = TEMP_CLAIM_MAX_AGE_S) -> bool:
    """Remove a claim's temporary file left behind by a crash. The caller holds the registry lock.

    :param now: The current time, as ``time.time()``.
    :returns: True if the file was older than ``max_age`` seconds and was removed.
    """
    try:
        age = now - path.stat().st_mtime
    except FileNotFoundError:
        return False
    if age <= max_age:
        return False
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_plugin_registry.py -v`
Expected: 16 passed.

- [ ] **Step 5: Lint, format and type-check**

Run: `uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: no findings. `ruff format` leaves `SCIENTIST_NAMES` as written because of `# fmt: skip`.

- [ ] **Step 6: Commit**

```bash
git add src/pymol_hyperpowers/plugin.py tests/unit/test_plugin_registry.py
git commit -m "Add the plugin's session registry"
```

---
### Task 4: Output capture, the `call` and `iterate` handlers, and the fake PyMOL

**Risk tier:** high — `call` is the security boundary that keeps the typed path to public `cmd` attributes, and the crash guard protects the user's PyMOL from aborting.

**Depends on:** Task 3

**Files:**
- Modify: `src/pymol_hyperpowers/plugin.py` (imports; append the capture and typed-operation sections)
- Create: `tests/support/fake_pymol.py` (the whole fake, including the parts Tasks 5-15 use)
- Modify: `tests/conftest.py` (add the `fake_cmd` fixture)
- Create: `tests/unit/test_plugin_handlers.py`

**Interfaces:**
- Consumes: `env_float`, `serialize`, `ok_response`, `error_response` (Task 2).
- Produces, in `pymol_hyperpowers.plugin`: `DEFAULT_MAX_OUTPUT_CHARS = 8000`, `max_output_chars() -> int`, `truncate(text: str, limit: int | None = None) -> str`, `class OutputCapture` (context manager; after exit `.text: str` is C-level text then Python-level text), `run_capturing(thunk: Callable[[], Any]) -> dict[str, Any]`, `ITERATE_ROW_LIMIT = 200_000`, `IDENTIFIER_RE`, `CRASHES_ON_UNRESOLVED_SELECTION: dict[str, tuple[str, ...]]`, `refuse_crashing_selection(fn: str, args: list[Any], kwargs: dict[str, Any]) -> dict[str, Any] | None`, `handle_call(request: dict[str, Any]) -> dict[str, Any]`, `handle_iterate(request: dict[str, Any]) -> dict[str, Any]`. Handler responses carry no `request_id`; the dispatcher (Task 8) adds it.
- Produces, in `tests/support/fake_pymol.py`: `FakeCmd`, `FakeCmdError`, `FakeQueueApi`, `FakeParser`, `PNG_BYTES`, `install_fake_pymol(monkeypatch, fake: FakeCmd) -> None`. The `fake_cmd` fixture yields a `FakeCmd` installed as `plugin.cmd` and as `sys.modules["pymol"].cmd`, with its fake main thread running (`fake.main_thread_ident` set, `fake._pymol.glutThread` equal to it).

**Mirror:** MCPymol `src/mcpymol/plugin.py:318-541` (`_problem_lines` through `_OutputCapture`) and `:1170-1215` (`_refuse_crashing_selection`); agentic-pymol `pymol_plugin/__init__.py:240-300` (`_handle_call`, `_handle_iterate`).

- [ ] **Step 1: Write the fake PyMOL and the fixture**

Create `tests/support/fake_pymol.py`:

```python
"""A stand-in for PyMOL's cmd module, its command queue and its main thread.

The plugin's tests and the server's tests share it. Every API method records its call in
``calls`` so a test can assert what reached "PyMOL" and what did not.
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import time
import types
from pathlib import Path
from typing import Any

from pymol_hyperpowers import plugin

# Not a real image; tests compare the bytes that come back.
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


class FakeCmdError(Exception):
    """Plays PyMOL's CmdException."""


class FakeQueueApi:
    """Plays ``cmd._cmd``: ``do`` puts a line on the fake main thread's queue."""

    def __init__(self) -> None:
        self.lines: queue.Queue[str | None] = queue.Queue()
        self.modal = False
        self.refusals = 0
        self.interrupt_values: list[int] = []

    def do(self, _cob, line, _log, _echo):
        if self.refusals:
            self.refusals -= 1
            raise RuntimeError("APIEnterNotModal")
        self.lines.put(line)

    def get_modal_draw(self, _cob):
        return int(self.modal)

    def interrupt(self, _cob, value):
        self.interrupt_values.append(value)


class FakeKwHash:
    def interpret(self, _name):
        return None


class FakeLayer:
    def __init__(self):
        self.embed_sentinel = None
        self.cont = ""


class FakeParser:
    """Plays ``pymol.parser.Parser`` with a tiny command language.

    A line starting ``bad`` or containing ``bogus`` is rejected; ``warn X`` prints a warning
    and a caret line; ``raise`` makes the parser itself raise; ``cprint`` writes to fd 1 as
    C feedback does; ``python`` opens a block that ``python end`` closes; a trailing
    backslash continues onto the next line. Every other line runs and is recorded in
    ``cmd.ran``.
    """

    def __init__(self, cmd):
        self.cmd = cmd
        self.layer = {1: FakeLayer()}
        cmd._pymol.__script__ = None  # the real Parser resets this too

    def parse(self, line, _secure):
        layer = self.layer[1]
        if layer.embed_sentinel is not None:
            if line.strip() == layer.embed_sentinel:
                layer.embed_sentinel = None
            return 1
        if line.endswith("\\"):
            layer.cont += line[:-1]
            return 1
        full = layer.cont + line
        layer.cont = ""
        stripped = full.strip()
        if stripped == "python":
            layer.embed_sentinel = "python end"
            return 1
        if stripped.startswith("bad") or "bogus" in stripped:
            print(f"Error: unknown command '{stripped.split()[0]}'")
            return 0
        if stripped.startswith("raise"):
            raise RuntimeError("parser blew up")
        if stripped.startswith("warn"):
            target = stripped[4:].strip()
            print(f" Selector-Warning: nothing matched '{target}'")
            print(f"( {target} )<--")
        elif stripped == "cprint":
            os.write(1, b"C-level feedback\n")
        else:
            print(f"ran {full}")
        self.cmd.ran.append(full)
        return 1


class FakeCmd:
    """Plays ``pymol.cmd``."""

    def __init__(self) -> None:
        self.lock_api = threading.RLock()
        self._COb = object()
        self._cmd = FakeQueueApi()
        self._pymol = types.SimpleNamespace(glutThread=None, __script__="outer-script")
        self.keyword = {
            "alter": [None, 0, 0, "", 21],
            "iterate": [None, 0, 0, "", 21],
            "color": [None, 0, 0, "", 11],
        }
        self.kwhash = FakeKwHash()
        self.version_string = "3.1.9"  # a public attribute that is not callable
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.ran: list[str] = []
        self.logged: list[str] = []
        self.settings: dict[str, Any] = {"defer_updates": 0}
        self.setting_history: list[tuple[str, Any]] = []
        self.extended: dict[str, Any] = {}
        self.interrupts = 0
        self.entered = threading.Event()
        self.release = threading.Event()
        self.delay = 0.0
        self.png_bytes = PNG_BYTES
        self.iterate_space: dict[str, Any] = {}  # the namespace the last iterate_state ran in
        self.objects: list[str] = ["1ubq"]
        self.atom_counts: dict[str, int] = {"all": 3, "1ubq": 3, "chain A": 2, "none": 0}
        self.atoms = [
            {"name": "N", "resi": "1", "resn": "MET", "chain": "A", "b": 10.0},
            {"name": "CA", "resi": "1", "resn": "MET", "chain": "A", "b": 20.0},
            {"name": "C", "resi": "1", "resn": "MET", "chain": "B", "b": 30.0},
        ]
        self.main_thread_ident: int | None = None
        self._main: threading.Thread | None = None

    # ── Test helpers ──
    def _record(self, fn, /, *args, **kwargs):
        # Positional-only, so a recorded call may itself take a name= keyword (fetch does).
        self.calls.append((fn, args, kwargs))

    def called(self, name):
        return [call for call in self.calls if call[0] == name]

    def start_main_thread(self) -> None:
        """Run queued lines on a thread that plays PyMOL's main thread, under the API lock."""
        ready = threading.Event()

        def loop():
            self.main_thread_ident = threading.get_ident()
            self._pymol.glutThread = self.main_thread_ident
            ready.set()
            while (line := self._cmd.lines.get()) is not None:
                with self.lock_api:
                    eval(line, {"cmd": self})  # noqa: S307 - plays PyMOL running a queued line

        self._main = threading.Thread(target=loop, daemon=True, name="fake-pymol-main")
        self._main.start()
        ready.wait(5)

    def stop_main_thread(self) -> None:
        if self._main is not None:
            self._cmd.lines.put(None)
            self._main.join(5)
            self._main = None

    # ── PyMOL API ──
    def get_version(self):
        return ("3.1.9", 3.0, 3000000)

    def interrupt(self):
        self.interrupts += 1
        self.release.set()

    def get_setting_int(self, name):
        return int(self.settings.get(name, 0))

    def set(self, name, value, *_args, **_kwargs):
        self.settings[name] = value
        self.setting_history.append((name, value))

    def log(self, text, *_args):
        self.logged.append(text)

    def extend(self, name, function):
        self.extended[name] = function

    def get_names(self, type="objects", enabled_only=0):
        self._record("get_names", type, enabled_only=enabled_only)
        if type == "selections":
            return ["sele"]
        return list(self.objects)

    def get_object_list(self, selection="(all)"):
        self._record("get_object_list", selection)
        return list(self.objects)

    def get_frame(self):
        return 1

    def get_state(self):
        return 1

    def count_atoms(self, selection="all", state=-1, quiet=1):
        self._record("count_atoms", selection, state=state)
        if selection not in self.atom_counts:
            raise FakeCmdError(f' Error: Invalid selection name "{selection}".')
        return self.atom_counts[selection]

    def count_states(self, selection="all"):
        self._record("count_states", selection)
        return 1

    def get_extent(self, selection="all"):
        self._record("get_extent", selection)
        return [[0.0, 0.0, 0.0], [1.0, 2.0, 3.0]]

    def get_chains(self, selection="all"):
        self._record("get_chains", selection)
        return ["A", "B"]

    def get_fastastr(self, selection="all", state=-1):
        self._record("get_fastastr", selection, state=state)
        return ">1ubq_A\nMQIF\n"

    def get_coords(self, selection="all", state=1):
        self._record("get_coords", selection, state=state)
        return None if selection == "none" else [[1.0, 2.0, 3.0]]

    def get_model(self, selection="all", state=1):
        self._record("get_model", selection, state=state)
        # formal_charge arrives as a float, as it does from PyMOL 3.1.
        atom = {"name": "CA", "resn": "ALA", "resi": "1", "chain": "A", "b": 12.5, "formal_charge": 0.0}
        atom["coord"] = [1.0, 2.0, 3.0]
        return {"_kind": "model", "atoms": [atom], "n_atoms": 1}

    def alter(self, selection, expression):
        self._record("alter", selection, expression)
        return 3

    def select(self, name, selection="", enable=1, **_kwargs):
        self._record("select", name, selection, enable=enable)
        return self.atom_counts.get(selection, 0)

    def get_distance(self, atom1, atom2, state=-1):
        self._record("get_distance", atom1, atom2, state=state)
        return 3.8

    def get_angle(self, atom1, atom2, atom3, state=-1):
        self._record("get_angle", atom1, atom2, atom3, state=state)
        return 109.5

    def get_dihedral(self, atom1, atom2, atom3, atom4, state=-1):
        self._record("get_dihedral", atom1, atom2, atom3, atom4, state=state)
        return -60.0

    def get_area(self, selection="(all)", state=1, load_b=0):
        self._record("get_area", selection, state=state)
        return 1234.5

    def align(self, mobile, target, **kwargs):
        self._record("align", mobile, target, **kwargs)
        return [0.5, 100, 3, 0.9, 120, 250.0, 60]

    def super(self, mobile, target, **kwargs):
        self._record("super", mobile, target, **kwargs)
        return [0.6, 90, 4, 1.1, 120, 200.0, 55]

    def cealign(self, target, mobile, **kwargs):
        self._record("cealign", target, mobile, **kwargs)
        return {"RMSD": 1.2, "alignment_length": 64, "rotation_matrix": [1.0] * 16}

    def rms(self, mobile, target, **kwargs):
        self._record("rms", mobile, target, **kwargs)
        return 0.7

    def rms_cur(self, mobile, target, **kwargs):
        self._record("rms_cur", mobile, target, **kwargs)
        return 0.5

    def get_view(self):
        self._record("get_view")
        return tuple(float(i) for i in range(18))

    def set_view(self, view, animate=0, **_kwargs):
        self._record("set_view", view, animate=animate)

    def fetch(self, code, name="", type="cif", async_=-1, path="", **_kwargs):
        # Like PyMOL's _multifetch: each code loads on its own, a failed download returns -1 without
        # raising, and only the last code's result comes back. Maps get a _<type> suffix and no atoms.
        self._record("fetch", code, name=name, type=type, async_=async_, path=path)
        result = -1
        for each in code.split():
            if "zzzz" in each:
                result = -1
                continue
            obj = name or (f"{each}_{type}" if type.endswith("fofc") else each)
            if obj not in self.objects:
                self.objects.append(obj)
            self.atom_counts[obj] = 0 if type.endswith("fofc") else 10
            result = obj
        return result

    def load(self, filename, object="", state=0, format="", **_kwargs):
        time.sleep(self.delay)
        self._record("load", filename, object=object, state=state, format=format)
        self.objects.append(object)

    def save(self, filename, selection="(all)", state=-1, format="", **_kwargs):
        self._record("save", filename, selection=selection, state=state, format=format)

    def png(self, filename, width=0, height=0, dpi=-1.0, ray=0, quiet=1, **_kwargs):
        time.sleep(self.delay)
        self._record("png", filename, width=width, height=height, dpi=dpi, ray=ray)
        Path(filename).write_bytes(self.png_bytes)
        return 1

    def iterate_state(self, state, selection, expression, space=None, **_kwargs):
        self._record("iterate_state", state, selection, expression)
        if selection == "all":
            atoms = self.atoms
        elif selection == "none":
            atoms = []
        else:
            raise FakeCmdError(f' Error: Invalid selection name "{selection}".')
        for atom in atoms:
            eval(expression, space, dict(atom))  # noqa: S307 - plays PyMOL's iterate
        self.iterate_space = space
        return len(atoms)

    # ── Calls that exist only in the fake ──
    def wait_for_release(self):
        """Play a long command: block until the test sets ``release`` or interrupts."""
        self._record("wait_for_release")
        self.entered.set()
        self.release.wait(10)
        return "released"

    def print_both(self):
        print("python text")
        os.write(1, b"C-level text\n")
        return 1

    def fail(self):
        raise FakeCmdError(" Error: something went wrong")


def install_fake_pymol(monkeypatch, fake: FakeCmd) -> None:
    """Make ``fake`` the plugin's ``cmd`` and ``sys.modules["pymol"].cmd``, with fake parser modules."""
    pymol_module = types.ModuleType("pymol")
    parser_module = types.ModuleType("pymol.parser")
    parsing_module = types.ModuleType("pymol.parsing")
    parser_module.Parser = FakeParser
    parsing_module.LITERAL = 20
    pymol_module.cmd = fake
    pymol_module.parser = parser_module
    pymol_module.parsing = parsing_module
    monkeypatch.setitem(sys.modules, "pymol", pymol_module)
    monkeypatch.setitem(sys.modules, "pymol.parser", parser_module)
    monkeypatch.setitem(sys.modules, "pymol.parsing", parsing_module)
    monkeypatch.setattr(plugin, "cmd", fake)
```

Replace `tests/conftest.py` with:

```python
"""Shared pytest configuration: the opt-in network marker and the fake PyMOL fixture."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from support.fake_pymol import FakeCmd, install_fake_pymol


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--run-network", action="store_true", default=False, help="run tests that contact RCSB")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--run-network"):
        return
    skip = pytest.mark.skip(reason="needs --run-network")
    for item in items:
        if "network" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def fake_cmd(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeCmd]:
    """A fake ``pymol.cmd`` installed for the plugin, with its fake main thread running."""
    fake = FakeCmd()
    install_fake_pymol(monkeypatch, fake)
    fake.start_main_thread()
    yield fake
    fake.release.set()
    session = getattr(fake, "_pymol_hp_session", None)
    if session is not None:
        session.stop()
    fake.stop_main_thread()
```

- [ ] **Step 2: Write the failing tests**

Create `tests/unit/test_plugin_handlers.py`:

```python
import os
import sys

import pytest

from pymol_hyperpowers import plugin


def call(fn, *args, **kwargs):
    return plugin.handle_call({"op": "call", "fn": fn, "args": list(args), "kwargs": kwargs})


def iterate(selection="all", properties=("name", "b"), state=-1):
    return plugin.handle_iterate(
        {"op": "iterate", "selection": selection, "properties": list(properties), "state": state}
    )


def test_call_runs_a_public_function_and_serialises_its_value(fake_cmd):
    response = call("get_extent", "1ubq")
    assert response == {"ok": True, "value": [[0.0, 0.0, 0.0], [1.0, 2.0, 3.0]], "stdout": ""}
    assert fake_cmd.called("get_extent") == [("get_extent", ("1ubq",), {})]


def test_call_passes_keyword_arguments(fake_cmd):
    assert call("count_atoms", "chain A", state=2)["value"] == 2
    assert fake_cmd.called("count_atoms")[-1] == ("count_atoms", ("chain A",), {"state": 2})


@pytest.mark.parametrize("fn", ["_cmd", "__class__", "get_extent.__call__", "", "a b", 3])
def test_call_refuses_anything_but_one_public_attribute(fake_cmd, fn):
    response = plugin.handle_call({"op": "call", "fn": fn, "args": [], "kwargs": {}})
    assert response["ok"] is False
    assert response["error"]["type"] == "BadRequest"


def test_call_refuses_missing_and_non_callable_attributes(fake_cmd):
    assert call("no_such_function")["error"]["type"] == "AttributeError"
    assert call("version_string")["error"]["type"] == "AttributeError"


def test_call_validates_args_and_kwargs(fake_cmd):
    bad_args = plugin.handle_call({"fn": "get_extent", "args": "all", "kwargs": {}})
    bad_kwargs = plugin.handle_call({"fn": "get_extent", "args": [], "kwargs": [1]})
    assert bad_args["error"]["type"] == "BadRequest"
    assert bad_kwargs["error"]["type"] == "BadRequest"


def test_call_reports_an_exception_with_its_traceback(fake_cmd):
    response = call("fail")
    assert response["ok"] is False
    assert response["error"]["type"] == "FakeCmdError"
    assert response["error"]["message"] == "Error: something went wrong"
    assert "Traceback" in response["error"]["traceback"]


def test_call_captures_python_and_c_level_output_and_still_shows_it(fake_cmd, capfd):
    response = call("print_both")
    assert "python text" in response["stdout"]
    assert "C-level text" in response["stdout"]
    shown = capfd.readouterr().out
    assert "python text" in shown
    assert "C-level text" in shown


def test_capture_restores_sys_stdout_and_fd_1():
    before_stream = sys.stdout
    before_fd = os.fstat(1)
    with plugin.OutputCapture() as captured:
        print("inside")
    assert sys.stdout is before_stream
    assert os.fstat(1).st_ino == before_fd.st_ino
    assert captured.text == "inside\n"


def test_nested_captures_each_see_their_own_text():
    with plugin.OutputCapture() as outer:
        print("outer")
        with plugin.OutputCapture() as inner:
            os.write(1, b"inner C\n")
    assert inner.text == "inner C\n"
    assert "inner C" in outer.text
    assert "outer" in outer.text


def test_crash_guard_refuses_an_invalid_selection_without_calling_pymol(fake_cmd):
    response = call("rms_cur", "nonsense", "1ubq")
    assert response["error"]["type"] == "InvalidSelection"
    assert "not valid" in response["error"]["message"]
    assert fake_cmd.called("rms_cur") == []


def test_crash_guard_refuses_an_empty_selection(fake_cmd):
    response = call("rms_cur", "1ubq", "none")
    assert response["error"]["type"] == "InvalidSelection"
    assert "matches no atoms" in response["error"]["message"]
    assert fake_cmd.called("rms_cur") == []


def test_crash_guard_checks_keyword_selections_and_lets_valid_ones_run(fake_cmd):
    assert call("rms_cur", mobile="1ubq", target="chain A")["value"] == 0.5
    assert call("rms", "1ubq", target="nonsense")["error"]["type"] == "InvalidSelection"
    assert fake_cmd.called("rms") == []


def test_iterate_returns_one_dict_per_atom(fake_cmd):
    assert iterate()["value"] == [{"name": "N", "b": 10.0}, {"name": "CA", "b": 20.0}, {"name": "C", "b": 30.0}]


@pytest.mark.parametrize(
    "fields",
    [
        {"selection": 1},
        {"properties": "name"},
        {"properties": []},
        {"properties": ["b; import os"]},
        {"state": True},
        {"state": "1"},
    ],
)
def test_iterate_validates_its_fields(fake_cmd, fields):
    request = {"op": "iterate", "selection": "all", "properties": ["name"], "state": -1, **fields}
    assert plugin.handle_iterate(request)["error"]["type"] == "BadRequest"


def test_iterate_caps_its_rows(fake_cmd, monkeypatch):
    monkeypatch.setattr(plugin, "ITERATE_ROW_LIMIT", 2)
    assert iterate()["error"]["type"] == "IterateOverflow"


def test_rows_past_the_cap_are_not_kept(fake_cmd, monkeypatch):
    monkeypatch.setattr(plugin, "ITERATE_ROW_LIMIT", 1)
    fake_cmd.atoms = fake_cmd.atoms * 100
    assert iterate()["error"]["type"] == "IterateOverflow"
    assert len(fake_cmd.iterate_space["_acc"]) == 1
    assert len(fake_cmd.iterate_space["_overflow"]) == 1


def test_iterate_reports_pymol_errors(fake_cmd):
    response = iterate(selection="nonsense")
    assert response["ok"] is False
    assert response["error"]["type"] == "FakeCmdError"


def test_truncate_keeps_head_and_tail():
    text = "".join(f"line {i}\n" for i in range(100))
    short = plugin.truncate(text, limit=40)
    assert short.startswith("line 0\nline 1\n")
    assert short.endswith("line 99\n")
    assert "lines omitted" in short
    assert plugin.truncate("short", limit=40) == "short"
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_plugin_handlers.py -v`
Expected: FAIL with `AttributeError: module 'pymol_hyperpowers.plugin' has no attribute 'handle_call'` (and `OutputCapture`, `handle_iterate`, `truncate`).

- [ ] **Step 4: Write the capture and typed-operation sections**

Add imports to `src/pymol_hyperpowers/plugin.py`:

```python
import io
import re
import sys
import tempfile
import threading
import traceback
from collections.abc import Callable
from typing import IO, ClassVar
```

(`Callable` joins the existing `from collections.abc import ...` line, and `IO`, `ClassVar` join `from typing import ...`.)

Append to `src/pymol_hyperpowers/plugin.py`:

```python
# ── Captured output ─────────────────────────────────────────────────────────
# Adapted from MCPymol's _truncate, _Tap and _OutputCapture (see the spec's References).

DEFAULT_MAX_OUTPUT_CHARS = 8000


def max_output_chars() -> int:
    """``PYMOL_HP_MAX_OUTPUT_CHARS``, default 8000: how much output one request keeps."""
    return int(env_float("PYMOL_HP_MAX_OUTPUT_CHARS", DEFAULT_MAX_OUTPUT_CHARS))


def truncate(text: str, limit: int | None = None) -> str:
    """Cut ``text`` to about ``limit`` characters, keeping its first and last halves.

    :param limit: Defaults to ``max_output_chars()``.
    :returns: ``text`` unchanged when short enough; otherwise its head, a count of what was
        omitted, and its tail.
    """
    limit = max_output_chars() if limit is None else limit
    if len(text) <= limit:
        return text
    keep = max(limit, 0) // 2
    middle = text[keep : len(text) - keep]
    lines = middle.count("\n")
    omitted = f"{lines} lines" if lines else f"{len(middle)} characters"
    return f"{text[:keep]}\n... [{omitted} omitted] ...\n{text[len(text) - keep :]}"


def _write_fd(fd: int, data: bytes) -> None:
    """Write all of ``data``; a short write is legal on a pipe."""
    view = memoryview(data)
    while view:
        try:
            written = os.write(fd, view)
        except OSError:
            return
        view = view[written:]


class _Tap(io.StringIO):
    """Stands in for sys.stdout or sys.stderr during a capture, recording which stream each write was for."""

    def __init__(self, record: list[tuple[str, str]], stream_name: str, original: IO[str]) -> None:
        super().__init__()
        self._record = record
        self._stream_name = stream_name
        self._original = original

    def write(self, s: str) -> int:
        self._record.append((self._stream_name, s))
        return len(s)

    # Code that asks for a file descriptor or an encoding (subprocess, faulthandler) gets the
    # real stream's; fd 1 points at the spool meanwhile, so what is written there is caught.
    def fileno(self) -> int:
        return self._original.fileno()

    @property
    def encoding(self) -> str:  # type: ignore[override]
        return getattr(self._original, "encoding", None) or "utf-8"

    def isatty(self) -> bool:
        return False


class OutputCapture:
    """Capture what PyMOL prints while a command runs, then replay it so the console still shows it.

    Python-level text is caught by swapping ``sys.stdout`` and ``sys.stderr``. PyMOL's C-level
    feedback bypasses Python, so file descriptor 1 points at a spool file meanwhile. One spool
    is reused, because creating a temporary file per capture cost about 1.5 ms; a capture
    nested inside another gets its own. Where fd 1 cannot be duplicated, only Python-level
    text is caught. The spool and its lock are reached through ``type(self)``, so a re-run of
    this file during a capture cannot hand the capture another class's lock.
    """

    _spool: ClassVar[IO[bytes] | None] = None
    _spool_lock: ClassVar[threading.Lock] = threading.Lock()

    def __init__(self) -> None:
        self.c_text = ""
        self.python_text = ""
        self._record: list[tuple[str, str]] = []
        self._streams: dict[str, IO[str]] = {}
        self._saved_fd: int | None = None
        self._spool_file: IO[bytes] | None = None
        self._owns_spool = False

    def __enter__(self) -> OutputCapture:  # noqa: PYI034 - typing.Self needs Python 3.11
        self._streams = {"stdout": sys.stdout, "stderr": sys.stderr}
        # Text already buffered (an echoed command line) belongs before the output it introduces.
        for stream in self._streams.values():
            with contextlib.suppress(Exception):
                stream.flush()
        self._start_fd_capture()
        sys.stdout = _Tap(self._record, "stdout", self._streams["stdout"])
        sys.stderr = _Tap(self._record, "stderr", self._streams["stderr"])
        return self

    def _start_fd_capture(self) -> None:
        cls = type(self)
        try:
            # Duplicate first: if fd 1 were closed, dup2 below would create it pointing at the spool.
            saved = os.dup(1)
        except OSError:
            return
        spool: IO[bytes] | None = None
        try:
            if cls._spool_lock.acquire(blocking=False):
                self._owns_spool = True
                if cls._spool is None:
                    cls._spool = tempfile.TemporaryFile()  # noqa: SIM115 - lives as long as PyMOL
                spool = cls._spool
            else:
                spool = tempfile.TemporaryFile()  # noqa: SIM115 - closed in _release_spool
            fd = spool.fileno()
            os.ftruncate(fd, 0)
            os.lseek(fd, 0, os.SEEK_SET)
            os.dup2(fd, 1)
        except OSError:
            os.close(saved)
            self._spool_file = spool
            self._release_spool()
            return
        self._saved_fd = saved
        self._spool_file = spool

    def _release_spool(self) -> None:
        if self._owns_spool:
            self._owns_spool = False
            type(self)._spool_lock.release()
        elif self._spool_file is not None:
            with contextlib.suppress(OSError):
                self._spool_file.close()
        self._spool_file = None

    def _read_spool(self) -> bytes:
        if self._spool_file is None:
            return b""
        fd = self._spool_file.fileno()
        chunks = []
        with contextlib.suppress(OSError):
            os.lseek(fd, 0, os.SEEK_SET)
            while chunk := os.read(fd, 65536):
                chunks.append(chunk)
        return b"".join(chunks)

    def __exit__(self, *exc_info: object) -> None:
        sys.stdout, sys.stderr = self._streams["stdout"], self._streams["stderr"]
        raw = b""
        if self._saved_fd is not None:
            try:
                os.dup2(self._saved_fd, 1)
            finally:
                os.close(self._saved_fd)
                self._saved_fd = None
            raw = self._read_spool()
            self._release_spool()
            if raw:
                _write_fd(1, raw)
        self.c_text = raw.decode("utf-8", "replace")
        self.python_text = "".join(text for _, text in self._record)
        self._replay()

    def _replay(self) -> None:
        """Write the captured Python-level text to the streams it was meant for."""
        merged: list[list[str]] = []
        for name, text in self._record:
            if merged and merged[-1][0] == name:
                merged[-1][1] += text
            else:
                merged.append([name, text])
        for name, text in merged:
            stream = self._streams[name]
            with contextlib.suppress(Exception):
                stream.write(text)
                # Per chunk: a block-buffered stdout would otherwise land after the stderr that followed it.
                stream.flush()

    @property
    def text(self) -> str:
        """Everything captured: C-level text, then Python-level text."""
        return self.c_text + self.python_text


def run_capturing(thunk: Callable[[], Any]) -> dict[str, Any]:
    """Run ``thunk`` with its output captured.

    :returns: An ok response with the serialised value, or an error response carrying the
        exception's type, message and traceback; both carry the captured output as ``stdout``.
    """
    failure: tuple[str, str, str] | None = None
    value: Any = None
    with OutputCapture() as captured:
        try:
            value = thunk()
        except Exception as e:
            failure = (type(e).__name__, str(e).strip() or repr(e), traceback.format_exc())
    stdout = truncate(captured.text)
    if failure is not None:
        return error_response(*failure, stdout=stdout)
    return ok_response(serialize(value), stdout)


# ── Typed operations: call and iterate ──────────────────────────────────────

ITERATE_ROW_LIMIT = 200_000
IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z_0-9]*$")

# PyMOL 3.1 takes its whole process down when these get a selection it cannot resolve
# (SIGABRT in ExecutiveRMS for rms, rms_cur and fit; SIGSEGV in CmdIntraFit for intra_rms and
# intra_rms_cur; found by MCPymol). The parameters named here are checked before the call.
CRASHES_ON_UNRESOLVED_SELECTION: dict[str, tuple[str, ...]] = {
    "rms": ("mobile", "target"),
    "rms_cur": ("mobile", "target"),
    "fit": ("mobile", "target"),
    "intra_rms": ("selection",),
    "intra_rms_cur": ("selection",),
}


def refuse_crashing_selection(fn: str, args: list[Any], kwargs: dict[str, Any]) -> dict[str, Any] | None:
    """Check the selections of a call that crashes PyMOL when one does not resolve.

    :returns: An ``InvalidSelection`` error response to send instead of running ``fn``, or None to run it.
    """
    params = CRASHES_ON_UNRESOLVED_SELECTION.get(fn)
    if params is None:
        return None
    for position, name in enumerate(params):
        selection = args[position] if position < len(args) else kwargs.get(name)
        if selection is None:
            continue  # PyMOL's own default, which resolves
        try:
            atoms = cmd.count_atoms(str(selection))
        except Exception as e:
            return error_response(
                "InvalidSelection",
                f"{fn} was not run: the {name} selection {selection!r} is not valid ({str(e).strip()}). "
                "It is checked first because PyMOL crashes on an invalid selection here.",
            )
        if atoms == 0:
            # Does not crash, but answers with a meaningless number, such as an RMSD of 1.4e-45.
            return error_response(
                "InvalidSelection", f"{fn} was not run: the {name} selection {selection!r} matches no atoms."
            )
    return None


def handle_call(request: dict[str, Any]) -> dict[str, Any]:
    """Run one public ``cmd`` function: ``{"fn", "args", "kwargs"}``.

    Only a single public attribute of ``cmd`` resolves (no leading underscore, no dotted
    path), which keeps ``call`` to the PyMOL API; arbitrary code goes through ``exec``.
    """
    fn = request.get("fn")
    args = request.get("args", [])
    kwargs = request.get("kwargs", {})
    if not isinstance(fn, str) or not IDENTIFIER_RE.match(fn) or fn.startswith("_"):
        return error_response("BadRequest", f"fn must name one public attribute of cmd, got {fn!r}")
    if not isinstance(args, list):
        return error_response("BadRequest", "args must be a list")
    if not isinstance(kwargs, dict) or not all(isinstance(key, str) for key in kwargs):
        return error_response("BadRequest", "kwargs must be an object with string keys")
    target = getattr(cmd, fn, None)
    if target is None or not callable(target):
        return error_response("AttributeError", f"cmd has no callable attribute {fn!r}")
    refusal = refuse_crashing_selection(fn, args, kwargs)
    if refusal is not None:
        return refusal
    return run_capturing(lambda: target(*args, **kwargs))


def handle_iterate(request: dict[str, Any]) -> dict[str, Any]:
    """Collect atom properties: ``{"selection", "properties", "state"}``.

    :returns: An ok response whose value is one dict per atom, or ``IterateOverflow`` past
        ``ITERATE_ROW_LIMIT`` rows.
    """
    selection = request.get("selection")
    properties = request.get("properties")
    state = request.get("state")
    if not isinstance(selection, str):
        return error_response("BadRequest", "selection must be a string")
    if not isinstance(properties, list) or not properties:
        return error_response("BadRequest", "properties must be a non-empty list of names")
    for prop in properties:
        if not isinstance(prop, str) or not IDENTIFIER_RE.match(prop):
            return error_response("BadRequest", f"invalid property name: {prop!r}")
    if not isinstance(state, int) or isinstance(state, bool):
        return error_response("BadRequest", "state must be an integer")
    payload = "{" + ", ".join(f'"{prop}": {prop}' for prop in properties) + "}"
    # Rows past the cap leave one marker in a set, so memory stays bounded however many atoms follow.
    expression = f"(_acc.append({payload}) if len(_acc) < {ITERATE_ROW_LIMIT} else _overflow.add(1))"
    space: dict[str, Any] = {"_acc": [], "_overflow": set()}
    result = run_capturing(lambda: cmd.iterate_state(state, selection, expression, space=space))
    if not result["ok"]:
        return result
    if space["_overflow"]:
        return error_response(
            "IterateOverflow",
            f"iterate produced more than {ITERATE_ROW_LIMIT} rows; narrow the selection",
            stdout=result["stdout"],
        )
    return ok_response([serialize(row) for row in space["_acc"]], result["stdout"])
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_plugin_handlers.py -v`
Expected: 28 passed.

- [ ] **Step 6: Run the whole suite, lint, format and type-check**

Run: `uv run pytest && uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: all tests pass; no findings.

- [ ] **Step 7: Commit**

```bash
git add src/pymol_hyperpowers/plugin.py tests/support/fake_pymol.py tests/conftest.py tests/unit/test_plugin_handlers.py
git commit -m "Add output capture and the plugin's call and iterate handlers"
```

---
### Task 5: Main-thread jobs through PyMOL's command queue

**Risk tier:** high — cross-thread handoff with events, cancellation races and bounded lock acquisition on PyMOL's API lock.

**Depends on:** Task 4

**Files:**
- Modify: `src/pymol_hyperpowers/plugin.py` (imports; append the main-thread section)
- Create: `tests/unit/test_plugin_mainthread.py`

**Interfaces:**
- Consumes: `env_float` (Task 2); the `fake_cmd` fixture (Task 4).
- Produces, in `pymol_hyperpowers.plugin`: `JOBS_ATTR = "_pymol_hp_jobs"`, `RUNNER_ATTR = "_pymol_hp_run_job"`, `DEFAULT_MAIN_THREAD_START_TIMEOUT_S = 120.0`, `CALL_SOON_TIMEOUT_S = 5.0`, `class MainThreadTimeoutError(Exception)`, `main_thread_start_timeout() -> float`, `_job_registry() -> dict[str, _MainThreadJob]`, `on_pymol_main_thread() -> bool`, `on_main_thread(func: Callable[[], Any], start_timeout: float | None = None) -> Any` (raises `MainThreadTimeoutError`, or whatever `func` raised), `call_soon_on_main(func: Callable[[], Any]) -> bool`.

The spec's steps this task implements (Execution inside PyMOL, main-thread jobs): a job with `started` and `done` events stored under a fresh token in a dict on the `cmd` module, `cmd._pymol_hp_run_job` set to the runner on every call; the line `cmd._pymol_hp_run_job('<token>')` queued with `cmd._cmd.do(cmd._COb, line, 0, 0)` while holding `cmd.lock_api` with a bounded acquire, retried during a modal draw; up to the start timeout (default 120 s) for `started`, then cancellation unless it has just started and an error saying nothing was run; no limit on `done`; a direct call when already on the main thread.

**Mirror:** MCPymol `src/mcpymol/plugin.py:638-800` (`_MainThreadJob`, `_job_registry`, `_run_queued_job`, `_on_pymol_main_thread`, `_modal_draw`, `_queue_job`, `_on_main_thread`). One deliberate difference: `on_pymol_main_thread` checks `cmd._pymol.glutThread` first and falls back to `threading.main_thread()` only when it is unset, so the tests' fake main thread (not Python's main thread) is recognised.

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_plugin_mainthread.py`:

```python
import threading

import pytest

from pymol_hyperpowers import plugin


def run_in_thread(target):
    result = {}

    def runner():
        result["value"] = target()

    thread = threading.Thread(target=runner)
    thread.start()
    thread.join(5)
    return result["value"]


def test_a_job_runs_on_the_main_thread_and_returns_its_value(fake_cmd):
    assert plugin.on_main_thread(threading.get_ident) == fake_cmd.main_thread_ident
    assert fake_cmd.main_thread_ident != threading.get_ident()


def test_a_job_exception_reaches_the_caller(fake_cmd):
    def boom():
        raise KeyError("missing")

    with pytest.raises(KeyError, match="missing"):
        plugin.on_main_thread(boom)


def test_a_main_thread_exit_becomes_a_runtime_error(fake_cmd):
    def leave():
        raise SystemExit(3)

    with pytest.raises(RuntimeError, match="SystemExit"):
        plugin.on_main_thread(leave)


def test_a_job_the_main_thread_never_starts_is_cancelled_and_never_runs(fake_cmd):
    fake_cmd.stop_main_thread()
    ran = []
    with pytest.raises(plugin.MainThreadTimeoutError, match="nothing was run"):
        plugin.on_main_thread(lambda: ran.append(1), start_timeout=0.2)
    fake_cmd.start_main_thread()  # the stale queued line runs now and must do nothing
    plugin.on_main_thread(lambda: None)
    assert ran == []
    assert plugin._job_registry() == {}


def test_an_api_lock_held_past_the_start_timeout_runs_nothing(fake_cmd):
    holding = threading.Event()
    release = threading.Event()

    def hold():
        with fake_cmd.lock_api:
            holding.set()
            release.wait(5)

    holder = threading.Thread(target=hold)
    holder.start()
    holding.wait(5)
    try:
        with pytest.raises(plugin.MainThreadTimeoutError, match="API lock"):
            plugin.on_main_thread(lambda: None, start_timeout=0.2)
    finally:
        release.set()
        holder.join(5)
    assert fake_cmd._cmd.lines.empty()
    assert plugin._job_registry() == {}


def test_a_modal_draw_is_waited_out(fake_cmd):
    fake_cmd._cmd.modal = True
    fake_cmd._cmd.refusals = 2
    assert plugin.on_main_thread(lambda: "done", start_timeout=5) == "done"
    assert fake_cmd._cmd.refusals == 0


def test_a_modal_draw_that_outlasts_the_start_timeout_runs_nothing(fake_cmd):
    fake_cmd._cmd.modal = True
    fake_cmd._cmd.refusals = 1000
    with pytest.raises(plugin.MainThreadTimeoutError, match="movie"):
        plugin.on_main_thread(lambda: None, start_timeout=0.3)


def test_a_refusal_outside_a_modal_draw_propagates(fake_cmd):
    fake_cmd._cmd.refusals = 1
    with pytest.raises(RuntimeError, match="APIEnterNotModal"):
        plugin.on_main_thread(lambda: None)
    assert plugin._job_registry() == {}


def test_on_the_main_thread_a_job_runs_directly(fake_cmd):
    # Queued instead of run directly, the inner call would wait for the thread it runs on.
    assert plugin.on_main_thread(lambda: plugin.on_main_thread(threading.get_ident)) == fake_cmd.main_thread_ident


def test_without_a_gui_thread_the_python_main_thread_counts(fake_cmd, monkeypatch):
    monkeypatch.setattr(fake_cmd._pymol, "glutThread", None)
    assert plugin.on_pymol_main_thread()  # pytest runs tests on Python's main thread
    assert not run_in_thread(plugin.on_pymol_main_thread)


def test_call_soon_queues_without_waiting(fake_cmd):
    done = threading.Event()
    assert plugin.call_soon_on_main(done.set)
    assert done.wait(5)


def test_call_soon_from_the_main_thread_runs_after_the_current_job(fake_cmd):
    done = threading.Event()

    def job():
        queued = plugin.call_soon_on_main(done.set)
        return queued, done.is_set()

    assert plugin.on_main_thread(job) == (True, False)
    assert done.wait(5)


def test_the_start_timeout_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("PYMOL_HP_MAIN_THREAD_START_TIMEOUT", "7")
    assert plugin.main_thread_start_timeout() == 7.0
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_plugin_mainthread.py -v`
Expected: FAIL with `AttributeError: module 'pymol_hyperpowers.plugin' has no attribute 'on_main_thread'` (and similar).

- [ ] **Step 3: Write the main-thread section**

Add imports to `src/pymol_hyperpowers/plugin.py`:

```python
import time
```

Append to `src/pymol_hyperpowers/plugin.py`:

```python
# ── Running work on PyMOL's main thread ─────────────────────────────────────
# Adapted from MCPymol's _MainThreadJob, _queue_job and _on_main_thread. cmd.do from the
# connection thread only queues a line and returns before it runs, so its errors never reach
# the agent, and Qt-touching commands crash PyMOL off the main thread. Instead the job is
# stored on the cmd module and one line, cmd._pymol_hp_run_job('<token>'), goes through
# PyMOL's command queue. PyMOL neither echoes nor logs a "cmd._" line; it runs it on the
# main thread under the API lock, where the job sets the events this thread waits on.

JOBS_ATTR = "_pymol_hp_jobs"
RUNNER_ATTR = "_pymol_hp_run_job"
DEFAULT_MAIN_THREAD_START_TIMEOUT_S = 120.0
CALL_SOON_TIMEOUT_S = 5.0


class MainThreadTimeoutError(Exception):
    """The main thread did not start a job in time; the job will never run."""


def main_thread_start_timeout() -> float:
    """``PYMOL_HP_MAIN_THREAD_START_TIMEOUT``, default 120 s."""
    return env_float("PYMOL_HP_MAIN_THREAD_START_TIMEOUT", DEFAULT_MAIN_THREAD_START_TIMEOUT_S)


class _MainThreadJob:
    """One piece of work for PyMOL's main thread, as the waiting thread sees it."""

    def __init__(self, func: Callable[[], Any]) -> None:
        self._func = func
        self._lock = threading.Lock()
        self.started = threading.Event()
        self.done = threading.Event()
        self.cancelled = False
        self.value: Any = None
        self.error: BaseException | None = None

    def run(self) -> None:
        """Called on the main thread. A cancelled job does nothing: its caller already said nothing ran."""
        with self._lock:
            if self.cancelled:
                return
            self.started.set()
        try:
            self.value = self._func()
        except BaseException as e:  # handed to the waiting thread, which decides what to raise
            self.error = e
        finally:
            self.done.set()

    def cancel_unless_started(self) -> bool:
        """Cancel the job if the main thread has not picked it up.

        :returns: True if cancelled.
        """
        with self._lock:
            if self.started.is_set():
                return False
            self.cancelled = True
            return True


def _job_registry() -> dict[str, _MainThreadJob]:
    """Queued jobs by token, kept on the cmd module so a re-run of this file still finds them."""
    jobs = getattr(cmd, JOBS_ATTR, None)
    if not isinstance(jobs, dict):
        jobs = {}
        setattr(cmd, JOBS_ATTR, jobs)
    return jobs


def _run_queued_job(token: str) -> None:
    """The main-thread end of the line that ``_submit`` queues."""
    job = _job_registry().pop(token, None)
    if job is not None:
        job.run()


def on_pymol_main_thread() -> bool:
    """True on the thread that runs PyMOL's command queue."""
    gui_thread = getattr(getattr(cmd, "_pymol", None), "glutThread", None)
    if isinstance(gui_thread, int):
        return gui_thread == threading.get_ident()
    return threading.current_thread() is threading.main_thread()


def _modal_draw(api: Any) -> bool:
    """True while PyMOL renders frames in a modal draw loop and refuses queued commands."""
    try:
        value = api.get_modal_draw(cmd._COb)
    except Exception:
        return False
    return isinstance(value, int) and bool(value)


def _queue_line(line: str, deadline: float, timeout: float) -> None:
    """Put ``line`` on PyMOL's command queue before ``deadline``.

    This is what cmd.do does for one line, with its two open-ended waits bounded: PyMOL's API
    lock (the main thread holds it for as long as a command runs) and a modal draw (PyMOL
    refuses every line until it ends).

    :raises MainThreadTimeoutError: When the deadline passes first; nothing was queued.
    """
    api = cmd._cmd
    lock = cmd.lock_api
    while True:
        if not lock.acquire(timeout=max(0.0, deadline - time.monotonic())):
            raise MainThreadTimeoutError(
                f"PyMOL's main thread held PyMOL's API lock for {timeout:g} s (a long command, an open "
                "dialog, or a hang), so nothing was run. Check the PyMOL window before re-sending. "
                "PYMOL_HP_MAIN_THREAD_START_TIMEOUT sets this wait."
            )
        modal = False
        try:
            api.do(cmd._COb, line, 0, 0)
        except Exception:
            modal = _modal_draw(api)
            if not modal:
                raise
        finally:
            lock.release()
        if not modal:
            return
        if time.monotonic() >= deadline:
            raise MainThreadTimeoutError(
                f"PyMOL was still rendering a movie (a modal draw loop) after {timeout:g} s and takes no "
                "commands until it finishes, so nothing was run. Re-send once it is done; in the GUI it "
                "renders only while the window is visible. PYMOL_HP_MAIN_THREAD_START_TIMEOUT sets this wait."
            )
        time.sleep(0.1)


def _submit(func: Callable[[], Any], timeout: float) -> tuple[_MainThreadJob, str, float]:
    """Register a job and queue its line.

    :returns: The job, its token, and the deadline for it to start.
    """
    deadline = time.monotonic() + timeout
    job = _MainThreadJob(func)
    token = uuid.uuid4().hex
    jobs = _job_registry()
    jobs[token] = job
    # Set on every call, so a re-run of this file routes jobs to its own code.
    setattr(cmd, RUNNER_ATTR, _run_queued_job)
    try:
        _queue_line(f"cmd.{RUNNER_ATTR}('{token}')", deadline, timeout)
    except BaseException:
        jobs.pop(token, None)
        raise
    return job, token, deadline


def on_main_thread(func: Callable[[], Any], start_timeout: float | None = None) -> Any:
    """Run ``func`` on PyMOL's main thread and return what it returns.

    Waits up to ``start_timeout`` (default ``main_thread_start_timeout()``) for the main thread
    to start it, then as long as it takes to finish. Never holds the API lock while waiting.
    On the main thread already, it calls ``func`` directly.

    :raises MainThreadTimeoutError: When the main thread never started it; it never will.
    :raises RuntimeError: When ``func`` raised a non-``Exception`` such as ``SystemExit``.
    """
    if on_pymol_main_thread():
        return func()
    timeout = main_thread_start_timeout() if start_timeout is None else start_timeout
    job, token, deadline = _submit(func, timeout)
    remaining = max(0.0, deadline - time.monotonic())
    if not job.started.wait(remaining) and job.cancel_unless_started():
        _job_registry().pop(token, None)
        raise MainThreadTimeoutError(
            f"PyMOL's main thread did not start the command within {timeout:g} s, so nothing was run. "
            "It may be busy with a long command, held by an open dialog, or hung; check the PyMOL "
            "window before re-sending. PYMOL_HP_MAIN_THREAD_START_TIMEOUT sets this wait."
        )
    job.done.wait()
    if job.error is not None:
        if isinstance(job.error, Exception):
            raise job.error
        # SystemExit and its kind belong to the main thread, not to this one.
        raise RuntimeError(f"{type(job.error).__name__} on PyMOL's main thread: {job.error}") from job.error
    return job.value


def call_soon_on_main(func: Callable[[], Any]) -> bool:
    """Queue ``func`` for PyMOL's main thread without waiting for it; best effort.

    Unlike ``on_main_thread`` it queues even on the main thread itself, so work started from
    ~/.pymolrc.py runs after PyMOL finishes starting up.

    :returns: True if the job was queued.
    """
    if cmd is None:
        return False
    try:
        _submit(func, CALL_SOON_TIMEOUT_S)
    except Exception:
        return False
    return True
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_plugin_mainthread.py -v`
Expected: 13 passed.

- [ ] **Step 5: Run the whole suite, lint, format and type-check**

Run: `uv run pytest && uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: all tests pass; no findings.

- [ ] **Step 6: Commit**

```bash
git add src/pymol_hyperpowers/plugin.py tests/unit/test_plugin_mainthread.py
git commit -m "Run plugin jobs on PyMOL's main thread through its command queue"
```

---

### Task 6: `do` and `exec` on the main thread

**Risk tier:** high — `exec` runs arbitrary agent code inside PyMOL and `do` runs PyMOL commands on its main thread: the plugin's code-execution surface, built on Task 5's job runner.

**Depends on:** Task 5

**Files:**
- Modify: `src/pymol_hyperpowers/plugin.py` (append the `do` and `exec` sections)
- Create: `tests/unit/test_plugin_do.py`

**Interfaces:**
- Consumes: `OutputCapture`, `truncate`, `serialize`, `ok_response`, `error_response`, `_maybe_numpy` (Tasks 2 and 4); `on_main_thread`, `MainThreadTimeoutError` (Task 5); `FakeParser` through the `fake_cmd` fixture (Task 4).
- Produces, in `pymol_hyperpowers.plugin`: `PROBLEM_LINE_RE`, `CARET_LINE_RE`, `MAX_LISTED = 20`, `MAX_QUOTED_LINE = 300`, `KEYWORD_PARSE_TYPE = 4`, `problem_lines(text: str) -> list[str]`, `listed(problems: list[str]) -> list[str]`, `quoted(line: str) -> str`, `do_prefix(raw: str) -> tuple[str, str | None, bool]`, `literal_command(line: str) -> str | None`, `original_error(exc: BaseException) -> str`, `failure_message(text: str) -> str`, `new_parser() -> Any`, `run_lines(lines: list[str]) -> dict[str, Any]` (keys `output: str`, `warnings: list[str]`, `failure: dict | None` with keys `kind` (`"rejected"` or `"unclosed"`), `line: int`, `command: str`, `message: str`), `do_failure_text(failure: dict[str, Any], total: int) -> str`, `handle_do(request: dict[str, Any]) -> dict[str, Any]` (value `{"output": str, "warnings": list[str]}`; errors `PyMOLCommandError`, `MainThreadTimeout`, `BadRequest`), `run_exec(code: str, return_expr: str | None) -> dict[str, Any]`, `handle_exec(request: dict[str, Any]) -> dict[str, Any]` (value: the serialised return expression or `None`; `stdout`: captured output).

The spec's `do` steps 1-8 and the `exec` paragraph are the contract; the code below follows them in order.

**Mirror:** MCPymol `src/mcpymol/plugin.py:553-616` (`_do_prefix`, `_literal_command`, `_original_error`, `_failure_message`) and `:804-905` (`_new_parser`, `_run_lines`), changed to stop at the first rejected line; agentic-pymol `pymol_plugin/__init__.py:303-337` (`_handle_exec`).

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_plugin_do.py`:

```python
import types

from pymol_hyperpowers import plugin


def do(commands):
    return plugin.handle_do({"op": "do", "commands": commands})


def run(code, return_expr=None):
    return plugin.handle_exec({"op": "exec", "code": code, "return_expr": return_expr})


def test_a_good_line_runs_and_reports_its_output(fake_cmd):
    response = do("fragment ala")
    assert response == {"ok": True, "value": {"output": "ran fragment ala\n", "warnings": []}, "stdout": ""}
    assert fake_cmd.ran == ["fragment ala"]


def test_the_first_rejected_line_stops_the_request_and_is_named(fake_cmd):
    response = do("fragment ala\nbad command\ncolor red")
    assert response["ok"] is False
    assert response["error"]["type"] == "PyMOLCommandError"
    message = response["error"]["message"]
    assert message.startswith("PyMOL rejected line 2 of 3: bad command\n")
    assert "unknown command 'bad'" in message
    assert "The 1 line(s) after it were not run." in message
    assert fake_cmd.ran == ["fragment ala"]
    assert "ran fragment ala" in response["stdout"]


def test_a_single_rejected_command_is_called_the_command(fake_cmd):
    message = do("bad")["error"]["message"]
    assert message.startswith("PyMOL rejected the command: bad\n")
    assert "after it" not in message


def test_warnings_are_collected_with_their_caret_lines(fake_cmd):
    warnings = do("warn chain Z\nfragment ala")["value"]["warnings"]
    assert warnings == ["Selector-Warning: nothing matched 'chain Z' ( chain Z )<--"]


def test_at_most_twenty_distinct_warnings_are_listed(fake_cmd):
    commands = "\n".join(f"warn sel{i}" for i in range(25)) + "\nwarn sel0"
    warnings = do(commands)["value"]["warnings"]
    assert len(warnings) == 21
    assert warnings[-1] == "... and 5 more"


def test_an_unclosed_python_block_is_reported_with_the_line_that_opened_it(fake_cmd):
    message = do("fragment ala\npython\nprint(1)")["error"]["message"]
    assert message.startswith("PyMOL never ran line 2 of 3: python\n")
    assert "python end" in message


def test_a_trailing_continuation_is_reported(fake_cmd):
    assert "continuation" in do("color red, \\")["error"]["message"]


def test_a_closed_python_block_runs(fake_cmd):
    assert do("python\nprint(1)\npython end")["ok"] is True


def test_a_parser_exception_counts_as_a_rejection(fake_cmd):
    assert "RuntimeError: parser blew up" in do("raise now")["error"]["message"]


def test_a_semicolon_in_a_literal_command_gets_a_note(fake_cmd):
    assert "alter takes the rest of the line literally" in do("alter all, bogus; color red")["error"]["message"]


def test_a_multi_line_request_defers_updates_and_restores_them(fake_cmd):
    do("fragment ala\nfragment gly")
    assert fake_cmd.setting_history == [("defer_updates", 1), ("defer_updates", 0)]


def test_lines_are_echoed_and_logged_as_pymol_would(fake_cmd, capfd):
    do("fragment ala\n_ hidden\ncmd._internal")
    shown = capfd.readouterr().out
    assert "PyMOL>fragment ala" in shown
    assert "PyMOL>_ hidden" not in shown
    assert "PyMOL>cmd._internal" not in shown
    assert fake_cmd.logged == ["fragment ala\n", "hidden\n"]


def test_the_scripts_owner_survives_the_private_parser(fake_cmd):
    do("fragment ala")
    assert fake_cmd._pymol.__script__ == "outer-script"


def test_long_output_keeps_head_and_tail(fake_cmd, monkeypatch):
    monkeypatch.setenv("PYMOL_HP_MAX_OUTPUT_CHARS", "60")
    output = do("\n".join(f"fragment residue{i}" for i in range(30)))["value"]["output"]
    assert output.startswith("ran fragment residue0")
    assert output.endswith("ran fragment residue29\n")
    assert "omitted" in output


def test_c_level_output_is_captured(fake_cmd):
    assert do("cprint")["value"]["output"] == "C-level feedback\n"


def test_an_empty_request_runs_nothing(fake_cmd):
    assert do("\n  \n")["value"] == {"output": "", "warnings": []}
    assert fake_cmd.ran == []


def test_do_needs_a_string(fake_cmd):
    assert plugin.handle_do({"commands": ["a"]})["error"]["type"] == "BadRequest"


def test_do_reports_a_main_thread_that_never_starts_it(fake_cmd, monkeypatch):
    monkeypatch.setenv("PYMOL_HP_MAIN_THREAD_START_TIMEOUT", "0.2")
    fake_cmd.stop_main_thread()
    response = do("fragment ala")
    assert response["error"]["type"] == "MainThreadTimeout"
    assert "nothing was run" in response["error"]["message"]


def test_exec_returns_the_value_and_output(fake_cmd):
    response = run("x = cmd.count_atoms('all')\nprint('counted', x)", "x * 2")
    assert response == {"ok": True, "value": 6, "stdout": "counted 3\n"}


def test_exec_runs_on_the_main_thread_with_cmd_and_pymol(fake_cmd):
    response = run("import threading\nident = threading.get_ident()", "[ident, pymol.cmd is cmd]")
    assert response["value"] == [fake_cmd.main_thread_ident, True]


def test_exec_without_a_return_expression_returns_none(fake_cmd):
    assert run("y = 1", "")["value"] is None


def test_exec_reports_exceptions_with_tracebacks_and_output(fake_cmd):
    response = run("print('before')\nraise ValueError('bad value')")
    assert response["ok"] is False
    assert response["error"]["type"] == "ValueError"
    assert response["error"]["message"] == "bad value"
    assert "Traceback" in response["error"]["traceback"]
    assert response["stdout"] == "before\n"


def test_exec_reports_syntax_errors(fake_cmd):
    assert run("def (")["error"]["type"] == "SyntaxError"


def test_exec_validates_its_fields(fake_cmd):
    assert plugin.handle_exec({"code": 1})["error"]["type"] == "BadRequest"
    assert plugin.handle_exec({"code": "x = 1", "return_expr": 2})["error"]["type"] == "BadRequest"


def test_exec_offers_numpy_as_np_when_importable(fake_cmd, monkeypatch):
    monkeypatch.setattr(plugin, "_maybe_numpy", lambda: types.SimpleNamespace(ndarray=bytes, marker="numpy here"))
    assert run("", "np.marker")["value"] == "numpy here"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_plugin_do.py -v`
Expected: FAIL with `AttributeError: module 'pymol_hyperpowers.plugin' has no attribute 'handle_do'` (and `handle_exec`).

- [ ] **Step 3: Write the `do` and `exec` sections**

Append to `src/pymol_hyperpowers/plugin.py`:

```python
# ── do: PyMOL's command language on the main thread ─────────────────────────
# Adapted from MCPymol's _do_prefix, _literal_command, _failure_message, _new_parser and
# _run_lines, changed to stop at the first line PyMOL rejects: the agent cannot tell which
# later lines depended on the failed one.

# "<Module>-Error:", "<Module>-Warning:", " Error:", " Warning:"; not Python's "NameError:".
PROBLEM_LINE_RE = re.compile(r"^\s*(?:[A-Za-z][\w.]*-)?(?:Error|Warning)s?\b")
# A selector error is followed by the offending expression and a caret.
CARET_LINE_RE = re.compile(r"<--\s*$")
MAX_LISTED = 20
MAX_QUOTED_LINE = 300
# Position of the parsing type in a cmd.keyword entry; LITERAL and above take the line whole.
KEYWORD_PARSE_TYPE = 4


def problem_lines(text: str) -> list[str]:
    """The warning and error lines in ``text``, each with a following caret line folded in."""
    found = []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if PROBLEM_LINE_RE.match(line):
            message = line.strip()
            if i + 1 < len(lines) and CARET_LINE_RE.search(lines[i + 1]):
                message += " " + lines[i + 1].strip()
            found.append(message)
    return found


def listed(problems: list[str]) -> list[str]:
    """``problems`` without repeats: at most ``MAX_LISTED`` of them, plus a count of the rest."""
    unique = list(dict.fromkeys(problems))
    if len(unique) <= MAX_LISTED:
        return unique
    return [*unique[:MAX_LISTED], f"... and {len(unique) - MAX_LISTED} more"]


def quoted(line: str) -> str:
    """A command line as an error message quotes it: whole unless longer than ``MAX_QUOTED_LINE``."""
    if len(line) <= MAX_QUOTED_LINE:
        return line
    return f"{line[:MAX_QUOTED_LINE]}... [{len(line) - MAX_QUOTED_LINE} more characters]"


def do_prefix(raw: str) -> tuple[str, str | None, bool]:
    """Read a line as PyMOL's C ``CmdDo`` does.

    ``_ cmd`` runs unechoed but logged; ``_x`` and ``cmd._x`` are internal, neither echoed nor
    logged; a pasted ``PyMOL>`` prompt is stripped before parsing.

    :returns: The line to parse, the text to echo (None for no echo), and whether to log it.
    """
    if raw.startswith("_"):
        if raw[1:2] == " ":
            return raw[2:], None, True
        return raw, None, False
    if raw.startswith("cmd._"):
        return raw, None, False
    line = raw
    if line.startswith("PyMOL>"):
        line = line[7:] if line[6:7] == " " else line[6:]
    return line, raw, True


def literal_command(line: str) -> str | None:
    """The command name if ``line`` starts with one that takes the rest of the line literally
    (alter, iterate, label, ...), so a ``;`` does not split it; otherwise None."""
    word = line.strip().split(" ", 1)[0].split(",", 1)[0]
    try:
        from pymol import parsing

        name = word
        if name not in cmd.keyword:
            expanded = cmd.kwhash.interpret(name)
            if isinstance(expanded, str):
                name = expanded
        entry = cmd.keyword.get(name)
        literal = bool(entry) and len(entry) > KEYWORD_PARSE_TYPE and entry[KEYWORD_PARSE_TYPE] >= parsing.LITERAL
    except Exception:
        return None
    return name if literal else None


def original_error(exc: BaseException) -> str:
    """The error worth reporting when the parser itself raised: the root of the context chain.

    parse() catches what a command raises, so what escapes it is its own error printer failing;
    the error it was printing sits at the root of the chain.
    """
    seen = set()
    while exc.__context__ is not None and id(exc) not in seen:
        seen.add(id(exc))
        exc = exc.__context__
    return f"{type(exc).__name__}: {exc}"


def failure_message(text: str) -> str:
    """PyMOL's account of a rejected line: what it printed, minus echoes; for a traceback,
    only the last frame and the exception."""
    lines = [line for line in text.splitlines() if line.strip() and not line.startswith("PyMOL>")]
    if any(line.startswith("Traceback (most recent call last)") for line in lines):
        frames = [i for i, line in enumerate(lines) if line.startswith("  File ")]
        if frames:
            lines = lines[frames[-1] :]
            lines[0] = lines[0].strip()
    return truncate("\n".join(lines))


def new_parser() -> Any:
    """A private command parser for one request, never the console's ``cmd._parser``.

    The console parser's state (an open python block, a trailing-backslash continuation) is
    shared with whatever the user types, so a request that left one open would swallow the
    user's next command.
    """
    from pymol.parser import Parser

    pymol_module = cmd._pymol
    script = getattr(pymol_module, "__script__", None)
    parser = Parser(cmd)
    if script is not None:
        # Parser() resets this; a script the main thread is in the middle of still owns it.
        pymol_module.__script__ = script
    return parser


def run_lines(lines: list[str]) -> dict[str, Any]:
    """Parse ``lines`` one at a time on the main thread, stopping at the first rejected line.

    Does with each line what C ``CmdDo`` does (echo, log, parse) but keeps the parser's verdict
    (1 ran, 0 rejected) and what the line printed.

    :returns: ``{"output", "warnings", "failure"}``; ``failure`` is None when every line ran.
    """
    parser = new_parser()
    outputs: list[str] = []
    warnings: list[str] = []
    failure: dict[str, Any] | None = None
    block_start: int | None = None  # the line that opened a python/skip block still open
    continued_from: int | None = None  # the line a trailing-backslash continuation began on
    defer: int | None = None
    if len(lines) > 1:
        # As cmd.do does: no redraws between the lines of one request.
        defer = cmd.get_setting_int("defer_updates")
        cmd.set("defer_updates", 1)
    try:
        for number, raw in enumerate(lines, 1):
            line, echo, logged = do_prefix(raw)
            if echo is not None:
                print("PyMOL>" + echo)
            if logged and line.strip().split(" ", 1)[0].lower() != "quit":
                with contextlib.suppress(Exception):
                    cmd.log(line + "\n")
            raised: Exception | None = None
            with OutputCapture() as captured:
                try:
                    status = parser.parse(line, 0)
                except Exception as e:
                    status, raised = 0, e
                    print("Error: " + original_error(e))
            text = captured.text
            outputs.append(text)
            top = getattr(parser, "layer", {}).get(1)
            if getattr(top, "embed_sentinel", None) is None:
                block_start = None
            elif block_start is None:
                block_start = number
            if not getattr(top, "cont", ""):
                continued_from = None
            elif continued_from is None:
                continued_from = number
            if status == 0:
                message = original_error(raised) if raised is not None else failure_message(text)
                literal = literal_command(line)
                if literal and ";" in line:
                    message += (
                        f"\nNote: {literal} takes the rest of the line literally, so ';' does not start "
                        "a new command there. Put each command on its own line."
                    )
                failure = {
                    "kind": "rejected",
                    "line": number,
                    "command": raw,
                    "message": message or "PyMOL gave no reason.",
                }
                break
            warnings.extend(problem_lines(text))
    finally:
        if defer is not None:
            cmd.set("defer_updates", defer)
    if failure is None and block_start is not None:
        sentinel = getattr(getattr(parser, "layer", {}).get(1), "embed_sentinel", None)
        failure = {
            "kind": "unclosed",
            "line": block_start,
            "command": lines[block_start - 1],
            "message": f"This opens a block that is never closed (PyMOL is still waiting for '{sentinel}'), "
            "so nothing from this line on was run.",
        }
    elif failure is None and continued_from is not None:
        failure = {
            "kind": "unclosed",
            "line": continued_from,
            "command": lines[continued_from - 1],
            "message": "The text ends in a '\\' continuation with nothing after it, so this command was never run.",
        }
    return {"output": "".join(outputs), "warnings": warnings, "failure": failure}


def do_failure_text(failure: dict[str, Any], total: int) -> str:
    """The ``PyMOLCommandError`` message for a request of ``total`` lines."""
    where = f"line {failure['line']} of {total}" if total > 1 else "the command"
    verb = "rejected" if failure["kind"] == "rejected" else "never ran"
    text = f"PyMOL {verb} {where}: {quoted(failure['command'])}\n{failure['message']}"
    later = total - failure["line"]
    if failure["kind"] == "rejected" and later > 0:
        text += f"\nThe {later} line(s) after it were not run."
    return text


def handle_do(request: dict[str, Any]) -> dict[str, Any]:
    """Run PyMOL command-language text: ``{"commands"}``.

    :returns: An ok response with ``{"output", "warnings"}``, or ``PyMOLCommandError`` naming
        the first rejected line, with the output so far as ``stdout``.
    """
    commands = request.get("commands")
    if not isinstance(commands, str):
        return error_response("BadRequest", "commands must be a string")
    lines = [line for line in commands.splitlines() if line.strip()]
    if not lines:
        return ok_response({"output": "", "warnings": []})
    try:
        report = on_main_thread(lambda: run_lines(lines))
    except MainThreadTimeoutError as e:
        return error_response("MainThreadTimeout", str(e))
    output = truncate(report["output"])
    failure = report["failure"]
    if failure is None:
        return ok_response({"output": output, "warnings": listed(report["warnings"])})
    return error_response("PyMOLCommandError", do_failure_text(failure, len(lines)), stdout=output)


# ── exec: Python on the main thread ─────────────────────────────────────────


def run_exec(code: str, return_expr: str | None) -> dict[str, Any]:
    """Execute ``code`` with ``cmd``, ``pymol`` and (if importable) ``np`` in its globals.

    Runs on the main thread. Unsandboxed by design; the session token is the only guard.

    :returns: An ok response with the serialised value of ``return_expr`` (None without one),
        or an error response with the traceback; both carry the captured output.
    """
    namespace: dict[str, Any] = {"__name__": "__pymol_hp_run__", "cmd": cmd, "pymol": sys.modules.get("pymol")}
    numpy = _maybe_numpy()
    if numpy is not None:
        namespace["np"] = numpy
    with OutputCapture() as captured:
        try:
            exec(compile(code, "<run>", "exec"), namespace)
            value = eval(return_expr, namespace) if return_expr else None
        except Exception as e:
            response = error_response(type(e).__name__, str(e), traceback.format_exc())
        else:
            response = ok_response(serialize(value))
    response["stdout"] = truncate(captured.text)
    return response


def handle_exec(request: dict[str, Any]) -> dict[str, Any]:
    """Execute Python inside PyMOL: ``{"code", "return_expr"}``."""
    code = request.get("code")
    return_expr = request.get("return_expr")
    if not isinstance(code, str):
        return error_response("BadRequest", "code must be a string")
    if return_expr is not None and not isinstance(return_expr, str):
        return error_response("BadRequest", "return_expr must be a string or null")
    try:
        result: dict[str, Any] = on_main_thread(lambda: run_exec(code, return_expr or None))
    except MainThreadTimeoutError as e:
        return error_response("MainThreadTimeout", str(e))
    return result
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_plugin_do.py -v`
Expected: 25 passed.

- [ ] **Step 5: Run the whole suite, lint, format and type-check**

Run: `uv run pytest && uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: all tests pass; no findings.

- [ ] **Step 6: Commit**

```bash
git add src/pymol_hyperpowers/plugin.py tests/unit/test_plugin_do.py
git commit -m "Add do and exec on PyMOL's main thread"
```

---
### Task 7: macOS App Nap guard

**Risk tier:** high — counts active requests across connection threads under a lock, and calls the Objective-C runtime through ctypes, where a wrong prototype crashes PyMOL.

**Depends on:** Task 6

**Files:**
- Modify: `src/pymol_hyperpowers/plugin.py` (append the App Nap section)
- Create: `tests/unit/test_plugin_app_nap.py`

**Interfaces:**
- Consumes: `env_float` (Task 2); `fake_cmd` fixture (Task 4).
- Produces, in `pymol_hyperpowers.plugin`: `NS_ACTIVITY_NO_APP_NAP = 0x00EFFFFF`, `DEFAULT_APP_NAP_IDLE_S = 900.0`, `APP_NAP_REASON: str`, `app_nap_idle_s() -> float`, `class ObjCRuntime` (`begin_activity(options: int, reason: str) -> int`, `end_activity(token: int) -> None`), `headless() -> bool`, `qt_window() -> Any` (PyMOL's Qt main window or None; Task 9 uses it for the title), `gui_app_nap_state() -> bool | None`, `class AppNapGuard(idle_s: float | None = None, runtime: Any = None, clock: Callable[[], float] | None = None, gui_state: Callable[[], bool | None] | None = None)` with `begin()`, `end()`, `tick()`, `release()`, `held: bool`, `enabled: bool | None`. Task 8's listener calls `begin`/`end` around each request that takes the execution lock, `tick` on its accept poll, and `release` on stop.

The spec's App Nap paragraph is the contract: hold an `NSProcessInfo` activity from the first request until `PYMOL_HP_APP_NAP_IDLE_S` seconds (default 900; 0 disables) after the last one, in a GUI session on macOS; a failure prints one line and is otherwise ignored. One addition to MCPymol's guard: it counts running requests, so a request longer than the idle time keeps the activity.

**Mirror:** MCPymol `src/mcpymol/plugin.py:976-1167` (`_NS_ACTIVITY_NO_APP_NAP`, `_ObjCRuntime`, `_headless`, `_qt_window_exists`, `_AppNapGuard`).

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_plugin_app_nap.py`:

```python
import sys
import types

import pytest

from pymol_hyperpowers import plugin


class FakeRuntime:
    def __init__(self, fail_begin=False, fail_end=False):
        self.begun = []
        self.ended = []
        self.fail_begin = fail_begin
        self.fail_end = fail_end

    def begin_activity(self, options, reason):
        if self.fail_begin:
            raise OSError("no activity")
        self.begun.append((options, reason))
        return 1000 + len(self.begun)

    def end_activity(self, token):
        if self.fail_end:
            raise OSError("cannot end")
        self.ended.append(token)


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def make_guard(runtime=None, idle_s=10.0, gui_state=lambda: True):
    clock = Clock()
    guard = plugin.AppNapGuard(idle_s=idle_s, runtime=runtime or FakeRuntime(), clock=clock, gui_state=gui_state)
    return guard, clock


def test_the_first_request_begins_one_activity_that_still_allows_idle_sleep():
    runtime = FakeRuntime()
    guard, _ = make_guard(runtime)
    guard.begin()
    guard.end()
    guard.begin()
    assert guard.held
    assert len(runtime.begun) == 1
    options, reason = runtime.begun[0]
    assert options == plugin.NS_ACTIVITY_NO_APP_NAP
    assert not options & (1 << 20)  # NSActivityIdleSystemSleepDisabled would keep the Mac awake
    assert "pymol-hyperpowers" in reason


def test_the_activity_ends_once_no_request_has_run_for_the_idle_time():
    runtime = FakeRuntime()
    guard, clock = make_guard(runtime)
    guard.begin()
    guard.end()
    clock.now = 9.0
    guard.tick()
    assert guard.held
    clock.now = 10.5
    guard.tick()
    assert not guard.held
    assert runtime.ended == [1001]


def test_a_request_longer_than_the_idle_time_keeps_the_activity():
    guard, clock = make_guard()
    guard.begin()
    clock.now = 1000.0
    guard.tick()
    assert guard.held


def test_a_request_after_a_release_begins_a_new_activity():
    runtime = FakeRuntime()
    guard, clock = make_guard(runtime)
    guard.begin()
    guard.end()
    clock.now = 20.0
    guard.tick()
    guard.begin()
    assert guard.held
    assert len(runtime.begun) == 2


def test_a_session_that_cannot_nap_is_never_asked_again():
    asked = []

    def gui_state():
        asked.append(1)
        return False

    runtime = FakeRuntime()
    guard, _ = make_guard(runtime, gui_state=gui_state)
    guard.begin()
    guard.begin()
    assert asked == [1]
    assert runtime.begun == []
    assert guard.enabled is False


def test_a_window_that_is_not_up_yet_is_looked_for_again_on_the_next_request():
    answers = iter([None, True])
    guard, _ = make_guard(gui_state=lambda: next(answers))
    guard.begin()
    assert not guard.held
    guard.begin()
    assert guard.held


def test_an_idle_time_of_zero_disables_the_guard():
    runtime = FakeRuntime()
    guard, _ = make_guard(runtime, idle_s=0)
    guard.begin()
    assert runtime.begun == []
    assert guard.enabled is False


def test_a_failure_to_begin_prints_one_line_and_turns_the_guard_off(capsys):
    guard, _ = make_guard(FakeRuntime(fail_begin=True))
    guard.begin()
    guard.begin()
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1
    assert "App Nap guard off" in lines[0]
    assert guard.enabled is False


def test_a_failure_to_end_prints_and_turns_the_guard_off(capsys):
    guard, _ = make_guard(FakeRuntime(fail_end=True))
    guard.begin()
    guard.release()
    assert "App Nap guard off" in capsys.readouterr().out
    assert not guard.held
    assert guard.enabled is False


def test_release_without_an_activity_does_nothing():
    runtime = FakeRuntime()
    guard, _ = make_guard(runtime)
    guard.release()
    assert runtime.ended == []


def test_the_idle_time_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("PYMOL_HP_APP_NAP_IDLE_S", "5")
    assert plugin.AppNapGuard().idle_s == 5.0


def test_only_a_macos_gui_session_can_nap(fake_cmd, monkeypatch):
    monkeypatch.setattr(plugin.sys, "platform", "darwin")
    monkeypatch.delitem(sys.modules, "pmg_qt.pymol_qt_gui", raising=False)
    assert plugin.gui_app_nap_state() is False  # the fake has no invocation options, so it reads as headless
    fake_cmd._pymol.invocation = types.SimpleNamespace(options=types.SimpleNamespace(no_gui=0))
    assert plugin.gui_app_nap_state() is None  # a GUI whose window is not up yet
    monkeypatch.setitem(sys.modules, "pmg_qt.pymol_qt_gui", types.SimpleNamespace(window=object()))
    assert plugin.gui_app_nap_state() is True
    monkeypatch.setattr(plugin.sys, "platform", "linux")
    assert plugin.gui_app_nap_state() is False


@pytest.mark.skipif(sys.platform != "darwin", reason="NSProcessInfo exists only on macOS")
def test_the_objective_c_runtime_begins_and_ends_a_real_activity():
    runtime = plugin.ObjCRuntime()
    token = runtime.begin_activity(plugin.NS_ACTIVITY_NO_APP_NAP, "pymol-hyperpowers test")
    assert token
    runtime.end_activity(token)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_plugin_app_nap.py -v`
Expected: FAIL with `AttributeError: module 'pymol_hyperpowers.plugin' has no attribute 'AppNapGuard'` (and similar).

- [ ] **Step 3: Write the App Nap section**

Append to `src/pymol_hyperpowers/plugin.py`:

```python
# ── macOS App Nap guard ─────────────────────────────────────────────────────
# Adapted from MCPymol's _ObjCRuntime and _AppNapGuard. A GUI PyMOL whose window is in the
# background gets App-Napped: its threads drop to a low priority and the Qt idle timer that
# runs queued commands is throttled. MCPymol measured a 1-second ray trace taking 74 to 349 s.

# NSActivityUserInitiatedAllowingIdleSystemSleep: NSActivityUserInitiated (0x00FFFFFF) without
# NSActivityIdleSystemSleepDisabled (1 << 20), which would keep the Mac awake while PyMOL is open.
NS_ACTIVITY_NO_APP_NAP = 0x00EFFFFF
DEFAULT_APP_NAP_IDLE_S = 900.0
APP_NAP_REASON = "pymol-hyperpowers is serving an agent"


def app_nap_idle_s() -> float:
    """``PYMOL_HP_APP_NAP_IDLE_S``, default 900 s; 0 disables the guard."""
    return env_float("PYMOL_HP_APP_NAP_IDLE_S", DEFAULT_APP_NAP_IDLE_S)


class ObjCRuntime:
    """Just enough of the Objective-C runtime, through ctypes, to begin and end an NSProcessInfo activity."""

    def __init__(self) -> None:
        import ctypes
        import ctypes.util

        path = ctypes.util.find_library("objc")
        if not path:
            raise OSError("libobjc not found")
        objc = ctypes.CDLL(path)
        # NSProcessInfo lives in Foundation. A Qt GUI has loaded it already; loading it here
        # makes that certain.
        ctypes.CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        objc.objc_autoreleasePoolPush.restype = ctypes.c_void_p
        objc.objc_autoreleasePoolPush.argtypes = []
        objc.objc_autoreleasePoolPop.restype = None
        objc.objc_autoreleasePoolPop.argtypes = [ctypes.c_void_p]
        send = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
        if not send:
            raise OSError("objc_msgSend not found")

        def method(restype: Any, *argtypes: Any) -> Any:
            # objc_msgSend must be called through a prototype that matches the method exactly:
            # on arm64, variadic and fixed arguments are passed differently, and a mismatch is a
            # crash that no try/except catches.
            return ctypes.CFUNCTYPE(restype, ctypes.c_void_p, ctypes.c_void_p, *argtypes)(send)

        self._objc = objc
        self._id = method(ctypes.c_void_p)
        self._id_cstr = method(ctypes.c_void_p, ctypes.c_char_p)
        self._id_u64_id = method(ctypes.c_void_p, ctypes.c_uint64, ctypes.c_void_p)
        self._void_id = method(None, ctypes.c_void_p)
        self._void = method(None)

    def _process_info(self) -> Any:
        cls = self._objc.objc_getClass(b"NSProcessInfo")
        return self._id(cls, self._objc.sel_registerName(b"processInfo"))

    def begin_activity(self, options: int, reason: str) -> int:
        """Begin an activity.

        :returns: The token that ``end_activity`` takes.
        :raises OSError: When macOS returns no activity.
        """
        pool = self._objc.objc_autoreleasePoolPush()
        try:
            sel = self._objc.sel_registerName
            text = self._id_cstr(
                self._objc.objc_getClass(b"NSString"), sel(b"stringWithUTF8String:"), reason.encode("utf-8")
            )
            token: int | None = self._id_u64_id(
                self._process_info(), sel(b"beginActivityWithOptions:reason:"), options, text
            )
            if not token:
                raise OSError("beginActivityWithOptions:reason: returned nil")
            self._id(token, sel(b"retain"))  # it is autoreleased, and must outlive the pool
            return token
        finally:
            self._objc.objc_autoreleasePoolPop(pool)

    def end_activity(self, token: int) -> None:
        """End an activity that ``begin_activity`` began."""
        pool = self._objc.objc_autoreleasePoolPush()
        try:
            sel = self._objc.sel_registerName
            self._void_id(self._process_info(), sel(b"endActivity:"), token)
            self._void(token, sel(b"release"))
        finally:
            self._objc.objc_autoreleasePoolPop(pool)


def headless() -> bool:
    """True for ``pymol -c``: no window, so nothing for App Nap to throttle."""
    try:
        return bool(cmd._pymol.invocation.options.no_gui)
    except Exception:
        return True


def qt_window() -> Any:
    """PyMOL's Qt main window, or None.

    Looked up, never imported: importing pmg_qt in a PyMOL without it would load Qt for nothing.
    """
    return getattr(sys.modules.get("pmg_qt.pymol_qt_gui"), "window", None)


def gui_app_nap_state() -> bool | None:
    """Whether macOS can App-Nap this PyMOL.

    :returns: False when it never can (not macOS, or headless); None when it is not known yet
        (the Qt window is not up yet); True when it can.
    """
    if sys.platform != "darwin" or headless():
        return False
    return True if qt_window() is not None else None


class AppNapGuard:
    """Hold off macOS App Nap while an agent is using this PyMOL.

    The activity begins with the first request and ends once no request has run for
    ``idle_s`` seconds, so a PyMOL nobody is driving naps as usual. Taking it per request is
    not enough: MCPymol measured a napped thread taking 2 to 76 s just to reach the call that
    would have un-napped it. Anything going wrong turns the guard off with one printed line;
    it never affects request handling.
    """

    def __init__(
        self,
        idle_s: float | None = None,
        runtime: Any = None,
        clock: Callable[[], float] | None = None,
        gui_state: Callable[[], bool | None] | None = None,
    ) -> None:
        self.idle_s = app_nap_idle_s() if idle_s is None else idle_s
        self._runtime = runtime
        self._clock = clock or time.monotonic
        self._gui_state = gui_state or gui_app_nap_state
        self._lock = threading.Lock()
        self._token: int | None = None
        self._active = 0
        self._last = 0.0
        self.enabled: bool | None = None  # decided on the first request that can decide it

    @property
    def held(self) -> bool:
        """True while an activity is held."""
        return self._token is not None

    def begin(self) -> None:
        """A request started: hold the activity until it ends and the idle time has passed."""
        try:
            with self._lock:
                self._active += 1
                self._last = self._clock()
                self._acquire_locked()
        except Exception as e:  # the guard must never break a request
            self._disable("the guard", e)

    def end(self) -> None:
        """A request finished: the idle time starts now."""
        with self._lock:
            self._active = max(0, self._active - 1)
            self._last = self._clock()

    def tick(self) -> None:
        """Called on the listener's accept poll: release once idle long enough."""
        with self._lock:
            if self._token is not None and self._active == 0 and self._clock() - self._last > self.idle_s:
                self._release_locked()

    def release(self) -> None:
        """End the activity, if one is held."""
        with self._lock:
            self._release_locked()

    def _acquire_locked(self) -> None:
        if self._token is not None or self.enabled is False:
            return
        if self.enabled is None:
            if self.idle_s <= 0:
                self.enabled = False
                return
            state = self._gui_state()
            if state is None:
                return  # look again on the next request
            self.enabled = state
            if not state:
                return
        try:
            if self._runtime is None:
                self._runtime = ObjCRuntime()
            self._token = self._runtime.begin_activity(NS_ACTIVITY_NO_APP_NAP, APP_NAP_REASON)
        except Exception as e:
            self._disable("beginning the activity", e)

    def _release_locked(self) -> None:
        token, self._token = self._token, None
        if token is None or self._runtime is None:
            return
        try:
            self._runtime.end_activity(token)
        except Exception as e:
            self._disable("ending the activity", e)

    def _disable(self, what: str, exc: Exception) -> None:
        self.enabled = False
        self._token = None
        print(f"pymol-hyperpowers: App Nap guard off; {what} failed ({type(exc).__name__}: {exc}).")
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_plugin_app_nap.py -v`
Expected: 13 passed on macOS (12 passed, 1 skipped elsewhere).

- [ ] **Step 5: Run the whole suite, lint, format and type-check**

Run: `uv run pytest && uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: all tests pass; no findings.

- [ ] **Step 6: Commit**

```bash
git add src/pymol_hyperpowers/plugin.py tests/unit/test_plugin_app_nap.py
git commit -m "Add the macOS App Nap guard to the plugin"
```

---

### Task 8: Execution lock, scoped interrupt, dispatch and the listener

**Risk tier:** high — the token check is the security boundary, and the execution lock, cancellation and connection shutdown are concurrency code that `mcp_stop`'s revocation depends on.

**Depends on:** Task 7

**Files:**
- Modify: `src/pymol_hyperpowers/plugin.py` (imports; append the execution-lock and listener sections)
- Create: `tests/unit/test_plugin_listener.py`

**Interfaces:**
- Consumes: `handle_call`, `handle_iterate` (Task 4); `handle_do`, `handle_exec` (Task 6); `AppNapGuard` (Task 7); framing, `ok_response`, `error_response`, `PROTOCOL_VERSION`, `PLUGIN_VERSION`, `MAX_FRAME_BYTES` (Task 2); `fake_cmd` (Task 4: `wait_for_release`, `entered`, `release`, `interrupts`, `_cmd.interrupt_values`).
- Produces, in `pymol_hyperpowers.plugin`: `class ExecutionTracker` (`run(request_id: str, func: Callable[[], dict[str, Any]]) -> dict[str, Any]`, `interrupt(target_request_id: str) -> dict[str, bool]`, `close() -> None`, `is_waiting(request_id: str) -> bool`, `running: str | None`), `clear_pymol_interrupt() -> None`, `LISTEN_HOST = "127.0.0.1"`, `ACCEPT_POLL_S = 0.5`, `HELLO_LOCK_TIMEOUT_S = 0.5`, `op_handler(op: object) -> Callable[[dict[str, Any]], dict[str, Any]] | None`, `run_handler(handler, request) -> dict[str, Any]`, `class Listener(guard: AppNapGuard | None = None)` (binds `127.0.0.1:0` when created; `port: int`, `tracker`, `guard`, `record: dict[str, Any]`, `stopped: bool`, `start(token: str, record: dict[str, Any]) -> None`, `stop() -> None`, `dispatch(request: dict[str, Any]) -> dict[str, Any]`, `hello() -> dict[str, Any]`, `connection_count() -> int`).
- Wire error types this task introduces: `Unauthorized`, `SessionStopped`, `Cancelled`, `RequestTooLarge`, `ResponseTooLarge`, `BadRequest`, `InternalError`. The server's client (Task 10) maps them.

The spec's sections "Wire protocol" (responses, `request_id`, token), "Execution lock and scoped interrupt" and plugin startup step 7 (`mcp_stop`'s revocation order) are the contract. Two details the spec leaves open: a waiting request returns `Cancelled` as soon as it is cancelled rather than when the lock frees (it never runs either way), and `hello` does not count as activity for the App Nap guard, because every server's `list_sessions` sends one to every session.

PyMOL's interrupt flag is sticky (Global Constraints), so `run` clears it when an interrupted request finishes, before the next request can take the lock.

**Mirror:** agentic-pymol `pymol_plugin/__init__.py:228-251` (`dispatch`, `_handle_interrupt`) and `:410-465` (`SocketServer._run`, `_serve_client`).

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_plugin_listener.py`:

```python
import socket
import threading
import time
import uuid

import pytest

from pymol_hyperpowers import plugin

TOKEN = "test-token"
RECORD = {
    "session_id": "6f1c-session",
    "name": "Franklin",
    "started_at": "2026-11-20T10:42:07.512Z",
    "pymol_version": "3.1.9",
}


class RecordingGuard:
    def __init__(self):
        self.events = []

    def begin(self):
        self.events.append("begin")

    def end(self):
        self.events.append("end")

    def tick(self):
        pass

    def release(self):
        self.events.append("release")


def in_background(target):
    result = {}

    def runner():
        result["value"] = target()

    thread = threading.Thread(target=runner, daemon=True)
    thread.start()
    return thread, result


def wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def request(op, token=TOKEN, request_id=None, **fields):
    message = {"op": op, "token": token, **fields}
    if op != "hello":
        message["request_id"] = request_id or uuid.uuid4().hex
    return message


def exchange(sock, message):
    plugin.send_frame(sock, message)
    return plugin.recv_frame(sock)


def connect(listener):
    return socket.create_connection((plugin.LISTEN_HOST, listener.port), timeout=5)


def closed_or_cancelled(sock):
    try:
        response = plugin.recv_frame(sock)
    except (OSError, ValueError):
        return True
    return response["error"]["type"] == "Cancelled"


@pytest.fixture
def listener(fake_cmd):
    listener = plugin.Listener(RecordingGuard())
    listener.start(TOKEN, dict(RECORD))
    yield listener
    fake_cmd.release.set()
    listener.stop()


def run_long(tracker, fake_cmd, request_id="long"):
    thread, result = in_background(
        lambda: tracker.run(request_id, lambda: plugin.ok_response(fake_cmd.wait_for_release()))
    )
    assert fake_cmd.entered.wait(5)
    return thread, result


# ── ExecutionTracker ──


def test_requests_run_one_at_a_time(fake_cmd):
    tracker = plugin.ExecutionTracker()
    first, _ = run_long(tracker, fake_cmd)
    second, result = in_background(lambda: tracker.run("next", lambda: plugin.ok_response("next ran")))
    assert wait_until(lambda: tracker.is_waiting("next"))
    assert "value" not in result
    fake_cmd.release.set()
    second.join(5)
    first.join(5)
    assert result["value"]["value"] == "next ran"


def test_interrupting_the_running_request_interrupts_pymol_then_clears_its_flag(fake_cmd):
    tracker = plugin.ExecutionTracker()
    thread, result = run_long(tracker, fake_cmd)
    assert tracker.running == "long"
    assert tracker.interrupt("long") == {"interrupted": True, "cancelled": False}
    thread.join(5)
    assert result["value"]["value"] == "released"
    assert fake_cmd.interrupts == 1
    assert fake_cmd._cmd.interrupt_values == [0]
    assert tracker.running is None


def test_interrupting_a_waiting_request_cancels_it_without_running_it_or_interrupting_pymol(fake_cmd):
    tracker = plugin.ExecutionTracker()
    first, _ = run_long(tracker, fake_cmd)
    ran = []
    second, result = in_background(lambda: tracker.run("next", lambda: ran.append(1) or plugin.ok_response(None)))
    assert wait_until(lambda: tracker.is_waiting("next"))
    assert tracker.interrupt("next") == {"interrupted": False, "cancelled": True}
    second.join(5)
    assert result["value"]["error"]["type"] == "Cancelled"
    assert "nothing was run" in result["value"]["error"]["message"]
    assert ran == []
    assert fake_cmd.interrupts == 0
    fake_cmd.release.set()
    first.join(5)


def test_interrupting_a_finished_or_unknown_request_does_nothing(fake_cmd):
    tracker = plugin.ExecutionTracker()
    tracker.run("done", lambda: plugin.ok_response(1))
    assert tracker.interrupt("done") == {"interrupted": False, "cancelled": False}
    assert tracker.interrupt("never-sent") == {"interrupted": False, "cancelled": False}
    assert fake_cmd.interrupts == 0
    assert fake_cmd._cmd.interrupt_values == []


def test_an_uninterrupted_request_leaves_pymols_interrupt_flag_alone(fake_cmd):
    plugin.ExecutionTracker().run("plain", lambda: plugin.ok_response(1))
    assert fake_cmd._cmd.interrupt_values == []


def test_a_request_id_already_in_use_is_refused(fake_cmd):
    tracker = plugin.ExecutionTracker()
    first, _ = run_long(tracker, fake_cmd)
    assert tracker.run("long", lambda: plugin.ok_response(1))["error"]["type"] == "BadRequest"
    fake_cmd.release.set()
    first.join(5)


def test_close_cancels_waiting_requests_and_refuses_new_ones_while_the_running_one_finishes(fake_cmd):
    tracker = plugin.ExecutionTracker()
    first, first_result = run_long(tracker, fake_cmd)
    ran = []
    second, result = in_background(lambda: tracker.run("next", lambda: ran.append(1) or plugin.ok_response(None)))
    assert wait_until(lambda: tracker.is_waiting("next"))
    tracker.close()
    second.join(5)
    assert result["value"]["error"]["type"] == "Cancelled"
    assert tracker.run("late", lambda: ran.append(2) or plugin.ok_response(None))["error"]["type"] == "Cancelled"
    assert ran == []
    fake_cmd.release.set()
    first.join(5)
    assert first_result["value"]["value"] == "released"


# ── dispatch ──


def test_a_wrong_or_missing_token_is_refused_and_the_request_id_echoed(listener, fake_cmd):
    wrong = listener.dispatch(request("call", token="nope", request_id="r1", fn="get_extent", args=[], kwargs={}))
    assert wrong["error"]["type"] == "Unauthorized"
    assert wrong["request_id"] == "r1"
    missing = {"op": "call", "request_id": "r2", "fn": "get_extent", "args": [], "kwargs": {}}
    assert listener.dispatch(missing)["error"]["type"] == "Unauthorized"
    assert fake_cmd.called("get_extent") == []


def test_a_non_ascii_token_is_refused_rather_than_crashing(listener):
    assert listener.dispatch(request("hello", token="tökén"))["error"]["type"] == "Unauthorized"


def test_hello_reports_identity_and_objects(listener):
    response = listener.dispatch(request("hello"))
    assert response["ok"] is True
    assert response["request_id"] is None
    assert response["value"] == {
        "session_id": "6f1c-session",
        "name": "Franklin",
        "protocol": plugin.PROTOCOL_VERSION,
        "plugin_version": plugin.PLUGIN_VERSION,
        "pymol_version": "3.1.9",
        "started_at": "2026-11-20T10:42:07.512Z",
        "objects": ["1ubq"],
        "busy": False,
    }


def test_hello_reports_busy_when_pymol_holds_its_api_lock(listener, fake_cmd):
    holding = threading.Event()
    release = threading.Event()

    def hold():
        with fake_cmd.lock_api:
            holding.set()
            release.wait(5)

    holder = threading.Thread(target=hold)
    holder.start()
    holding.wait(5)
    try:
        started = time.monotonic()
        value = listener.dispatch(request("hello"))["value"]
        assert time.monotonic() - started < 2
    finally:
        release.set()
        holder.join(5)
    assert value["objects"] is None
    assert value["busy"] is True
    assert value["name"] == "Franklin"


def test_hello_answers_while_another_request_holds_the_execution_lock(listener, fake_cmd):
    thread, _ = in_background(
        lambda: listener.dispatch(request("call", request_id="long", fn="wait_for_release", args=[], kwargs={}))
    )
    assert fake_cmd.entered.wait(5)
    assert listener.dispatch(request("hello"))["ok"] is True
    fake_cmd.release.set()
    thread.join(5)


def test_a_request_without_a_request_id_is_refused(listener, fake_cmd):
    message = {"op": "call", "token": TOKEN, "fn": "get_extent", "args": [], "kwargs": {}}
    assert listener.dispatch(message)["error"]["type"] == "BadRequest"
    assert fake_cmd.called("get_extent") == []


def test_an_unknown_op_is_refused(listener):
    assert listener.dispatch(request("explode"))["error"]["type"] == "BadRequest"


def test_call_is_routed_and_its_request_id_echoed(listener):
    response = listener.dispatch(request("call", request_id="r9", fn="count_atoms", args=["chain A"], kwargs={}))
    assert response == {"ok": True, "value": 2, "stdout": "", "request_id": "r9"}


def test_do_and_exec_are_routed(listener):
    assert listener.dispatch(request("do", commands="fragment ala"))["value"]["output"] == "ran fragment ala\n"
    assert listener.dispatch(request("exec", code="x = 2", return_expr="x + 1"))["value"] == 3


def test_a_handler_exception_becomes_an_error_response(listener, monkeypatch):
    def broken(_request):
        raise RuntimeError("handler broke")

    monkeypatch.setattr(plugin, "handle_iterate", broken)
    response = listener.dispatch(request("iterate", selection="all", properties=["name"], state=-1))
    assert response["error"]["type"] == "RuntimeError"
    assert response["error"]["message"] == "handler broke"


def test_a_stopped_session_refuses_everything_even_with_the_right_token(listener, fake_cmd):
    listener.stop()
    response = listener.dispatch(request("call", request_id="r1", fn="get_extent", args=[], kwargs={}))
    assert response["error"]["type"] == "SessionStopped"
    assert listener.dispatch(request("hello"))["error"]["type"] == "SessionStopped"
    assert fake_cmd.called("get_extent") == []


def test_requests_count_as_activity_for_the_app_nap_guard_but_hello_does_not(listener):
    listener.dispatch(request("hello"))
    assert listener.guard.events == []
    listener.dispatch(request("call", fn="get_frame", args=[], kwargs={}))
    assert listener.guard.events == ["begin", "end"]


# ── over TCP ──


def test_one_connection_carries_requests_in_turn(listener):
    with connect(listener) as sock:
        first = exchange(sock, request("call", request_id="a", fn="get_extent", args=[], kwargs={}))
        second = exchange(sock, request("call", request_id="b", fn="get_chains", args=[], kwargs={}))
    assert first["request_id"] == "a"
    assert first["value"] == [[0.0, 0.0, 0.0], [1.0, 2.0, 3.0]]
    assert second["request_id"] == "b"
    assert second["value"] == ["A", "B"]


def test_an_oversized_request_is_answered_and_the_connection_closed(listener):
    with connect(listener) as sock:
        sock.sendall(plugin.LENGTH_HEADER.pack(plugin.MAX_FRAME_BYTES + 1))
        response = plugin.recv_frame(sock)
        assert response["error"]["type"] == "RequestTooLarge"
        assert sock.recv(1) == b""


def test_a_frame_that_is_not_a_json_object_is_refused_and_the_connection_kept(listener):
    with connect(listener) as sock:
        body = b"[1, 2]"
        sock.sendall(plugin.LENGTH_HEADER.pack(len(body)) + body)
        assert plugin.recv_frame(sock)["error"]["type"] == "BadRequest"
        assert exchange(sock, request("hello"))["ok"] is True


def test_an_oversized_response_becomes_a_response_too_large_error(listener, monkeypatch):
    monkeypatch.setattr(plugin, "MAX_FRAME_BYTES", 2000)
    with connect(listener) as sock:
        response = exchange(sock, request("exec", request_id="big", code="", return_expr="'x' * 5000"))
    assert response["error"]["type"] == "ResponseTooLarge"
    assert response["request_id"] == "big"


def test_interrupt_from_another_connection_reaches_only_the_request_it_names(listener, fake_cmd):
    with connect(listener) as busy, connect(listener) as other:
        plugin.send_frame(busy, request("call", request_id="long", fn="wait_for_release", args=[], kwargs={}))
        assert fake_cmd.entered.wait(5)
        unrelated = exchange(other, request("interrupt", target_request_id="someone-else"))
        assert unrelated["value"] == {"interrupted": False, "cancelled": False}
        assert fake_cmd.interrupts == 0
        targeted = exchange(other, request("interrupt", target_request_id="long"))
        assert targeted["value"] == {"interrupted": True, "cancelled": False}
        response = plugin.recv_frame(busy)
    assert response["request_id"] == "long"
    assert response["value"] == "released"
    assert fake_cmd._cmd.interrupt_values == [0]


def test_connections_are_counted(listener):
    first = connect(listener)
    second = connect(listener)
    try:
        assert wait_until(lambda: listener.connection_count() == 2)
        first.close()
        assert wait_until(lambda: listener.connection_count() == 1)
    finally:
        first.close()
        second.close()


def test_stop_closes_every_connection_and_the_listening_socket(listener):
    sock = connect(listener)
    assert wait_until(lambda: listener.connection_count() == 1)
    listener.stop()
    with sock:
        assert sock.recv(1) == b""

    def refused():
        try:
            socket.create_connection((plugin.LISTEN_HOST, listener.port), timeout=1).close()
        except OSError:
            return True
        return False

    assert wait_until(refused)


def test_stop_cancels_a_waiting_request_which_never_runs(listener, fake_cmd):
    with connect(listener) as busy, connect(listener) as waiting:
        plugin.send_frame(busy, request("call", request_id="long", fn="wait_for_release", args=[], kwargs={}))
        assert fake_cmd.entered.wait(5)
        plugin.send_frame(waiting, request("call", request_id="queued", fn="get_extent", args=[], kwargs={}))
        assert wait_until(lambda: listener.tracker.is_waiting("queued"))
        listener.stop()
        assert closed_or_cancelled(waiting)
        fake_cmd.release.set()
        assert wait_until(lambda: listener.tracker.running is None)
    assert fake_cmd.called("get_extent") == []
    assert listener.guard.events[-1] == "end"
    assert "release" in listener.guard.events
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_plugin_listener.py -v`
Expected: FAIL with `AttributeError: module 'pymol_hyperpowers.plugin' has no attribute 'ExecutionTracker'` (and `Listener`).

- [ ] **Step 3: Write the execution-lock and listener sections**

Add imports to `src/pymol_hyperpowers/plugin.py`:

```python
import hmac
```

Append to `src/pymol_hyperpowers/plugin.py`:

```python
# ── Execution lock and scoped interrupt ─────────────────────────────────────


class ExecutionTracker:
    """The plugin-wide execution lock, with the IDs of the request that holds it and those waiting.

    ``call``, ``iterate``, ``do`` and ``exec`` run one at a time through ``run``. Knowing which
    request runs and which wait lets ``interrupt`` stop only the request it names, so a timeout
    in one conversation cannot stop another conversation's work. PyMOL serialises ``cmd`` calls
    through its API lock anyway, so this lock adds no waiting PyMOL would not impose.
    """

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._running: str | None = None
        self._interrupted = False
        self._waiting: dict[str, bool] = {}  # request ID -> cancelled
        self._closed = False

    @property
    def running(self) -> str | None:
        """The ID of the request holding the lock, or None."""
        return self._running

    def is_waiting(self, request_id: str) -> bool:
        """True while ``request_id`` waits for the lock."""
        with self._cond:
            return request_id in self._waiting

    def run(self, request_id: str, func: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        """Run ``func`` once the lock is free.

        :returns: ``func``'s response; a ``Cancelled`` error response, without running ``func``,
            as soon as the request is cancelled while it waits (by ``interrupt`` or ``close``);
            or ``BadRequest`` when ``request_id`` is already running or waiting.
        """
        with self._cond:
            if request_id == self._running or request_id in self._waiting:
                return error_response("BadRequest", f"request_id {request_id!r} is already in use")
            self._waiting[request_id] = False
            while self._running is not None and not self._waiting[request_id] and not self._closed:
                self._cond.wait()
            cancelled = self._waiting.pop(request_id) or self._closed
            if cancelled:
                return error_response("Cancelled", "The request was cancelled before it started; nothing was run.")
            self._running = request_id
            self._interrupted = False
        try:
            return func()
        finally:
            with self._cond:
                if self._interrupted:
                    clear_pymol_interrupt()
                self._running = None
                self._interrupted = False
                self._cond.notify_all()

    def interrupt(self, target_request_id: str) -> dict[str, bool]:
        """Interrupt ``target_request_id`` if it runs, cancel it if it waits, otherwise do nothing.

        :returns: ``{"interrupted": bool, "cancelled": bool}``.
        """
        with self._cond:
            if target_request_id == self._running:
                self._interrupted = True
                cmd.interrupt()
                return {"interrupted": True, "cancelled": False}
            if target_request_id in self._waiting:
                self._waiting[target_request_id] = True
                self._cond.notify_all()
                return {"interrupted": False, "cancelled": True}
        return {"interrupted": False, "cancelled": False}

    def close(self) -> None:
        """Cancel every waiting request and refuse new ones. A running request finishes."""
        with self._cond:
            self._closed = True
            for request_id in self._waiting:
                self._waiting[request_id] = True
            self._cond.notify_all()


def clear_pymol_interrupt() -> None:
    """Clear PyMOL's interrupt flag.

    In PyMOL 3.1.9 the flag stays set after ``cmd.interrupt()``, and every later ray trace
    writes a blank image until it is cleared.
    """
    with contextlib.suppress(Exception):
        cmd._cmd.interrupt(cmd._COb, 0)


# ── Listener and dispatch ───────────────────────────────────────────────────
# Adapted from agentic-pymol's SocketServer and dispatch: one thread accepts, and each
# connection gets its own thread that reads a request, answers it, and reads the next.

LISTEN_HOST = "127.0.0.1"
ACCEPT_POLL_S = 0.5
HELLO_LOCK_TIMEOUT_S = 0.5


def op_handler(op: object) -> Callable[[dict[str, Any]], dict[str, Any]] | None:
    """The handler for an op that takes the execution lock, or None for any other op."""
    handlers: dict[object, Callable[[dict[str, Any]], dict[str, Any]]] = {
        "call": handle_call,
        "iterate": handle_iterate,
        "do": handle_do,
        "exec": handle_exec,
    }
    return handlers.get(op)


def run_handler(handler: Callable[[dict[str, Any]], dict[str, Any]], request: dict[str, Any]) -> dict[str, Any]:
    """Run ``handler``; an exception it lets escape becomes an error response, so the connection survives."""
    try:
        return handler(request)
    except Exception as e:
        return error_response(type(e).__name__, str(e), traceback.format_exc())


class Listener:
    """The session's loopback listener.

    It binds when created, so its port can go into the session record before it serves;
    ``start`` begins serving and ``stop`` revokes all access.
    """

    def __init__(self, guard: AppNapGuard | None = None) -> None:
        self.tracker = ExecutionTracker()
        self.guard = guard if guard is not None else AppNapGuard()
        self.record: dict[str, Any] = {}
        self.stopped = False
        self._token: str | None = None
        self._lock = threading.Lock()
        self._connections: set[socket.socket] = set()
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self._server.bind((LISTEN_HOST, 0))
            self._server.listen(16)
            self._server.settimeout(ACCEPT_POLL_S)
        except OSError:
            self._server.close()
            raise
        self.port: int = self._server.getsockname()[1]

    def start(self, token: str, record: dict[str, Any]) -> None:
        """Serve requests that carry ``token``.

        :param record: The session record; ``hello`` reads identity from it, and sees a new
            name when the session is renamed, because it is the same dict.
        """
        self._token = token
        self.record = record
        threading.Thread(target=self._accept_loop, daemon=True, name="pymol-hp-accept").start()

    def connection_count(self) -> int:
        """The number of connected clients."""
        with self._lock:
            return len(self._connections)

    def stop(self) -> None:
        """Revoke all access, in the spec's order.

        Every further request gets ``SessionStopped``; waiting requests are cancelled; the
        listening socket and every connection close; the token is discarded. A running request
        finishes, and its response is dropped with its connection.
        """
        with self._lock:
            self.stopped = True
            connections = list(self._connections)
        self.tracker.close()
        with contextlib.suppress(OSError):
            self._server.close()
        for conn in connections:
            # Shutdown wakes the connection's thread from recv; that thread closes the socket.
            with contextlib.suppress(OSError):
                conn.shutdown(socket.SHUT_RDWR)
        self._token = None
        self.guard.release()

    def _accept_loop(self) -> None:
        while not self.stopped:
            try:
                conn, _ = self._server.accept()
            except TimeoutError:
                self.guard.tick()
                continue
            except OSError:
                if self.stopped:
                    return
                time.sleep(ACCEPT_POLL_S)  # out of file descriptors, say; do not spin
                continue
            with self._lock:
                if self.stopped:
                    conn.close()
                    return
                self._connections.add(conn)
            conn.settimeout(None)
            threading.Thread(target=self._serve, args=(conn,), daemon=True, name="pymol-hp-connection").start()

    def _serve(self, conn: socket.socket) -> None:
        try:
            while not self.stopped:
                try:
                    request = recv_frame(conn)
                except FrameTooLargeError as e:
                    # Its body was not read, so nothing after it on this connection can be framed.
                    self._send(conn, error_response("RequestTooLarge", f"{e}; send less in one request."))
                    return
                except PeerClosedError:
                    return
                except ValueError as e:
                    self._send(conn, error_response("BadRequest", f"the request is not a JSON object: {e}"))
                    continue
                self._send(conn, self.dispatch(request))
        except OSError:
            pass  # the client went away, or stop() shut the connection
        finally:
            with self._lock:
                self._connections.discard(conn)
            with contextlib.suppress(OSError):
                conn.close()

    def _send(self, conn: socket.socket, response: dict[str, Any]) -> None:
        request_id = response.get("request_id")
        try:
            frame = encode_frame(response)
        except FrameTooLargeError as e:
            error = error_response("ResponseTooLarge", f"{e}; ask for less, such as a narrower selection.")
            frame = encode_frame({**error, "request_id": request_id})
        except (TypeError, ValueError) as e:
            error = error_response("InternalError", f"the response could not be encoded as JSON: {e}")
            frame = encode_frame({**error, "request_id": request_id})
        conn.sendall(frame)

    def dispatch(self, request: dict[str, Any]) -> dict[str, Any]:
        """Answer one request. The response echoes its ``request_id``, or carries None without one."""
        raw_id = request.get("request_id")
        request_id = raw_id if isinstance(raw_id, str) and raw_id else None
        try:
            response = self._answer(request, request_id)
        except Exception as e:
            response = error_response("InternalError", f"{type(e).__name__}: {e}", traceback.format_exc())
        response["request_id"] = request_id
        return response

    def _answer(self, request: dict[str, Any], request_id: str | None) -> dict[str, Any]:
        if self.stopped:
            return error_response("SessionStopped", "This PyMOL session was stopped with mcp_stop; nothing was run.")
        token = self._token
        presented = request.get("token")
        if (
            token is None
            or not isinstance(presented, str)
            or not hmac.compare_digest(presented.encode("utf-8"), token.encode("utf-8"))
        ):
            return error_response("Unauthorized", "missing or invalid session token")
        op = request.get("op")
        if op == "hello":
            return ok_response(self.hello())
        if request_id is None:
            return error_response("BadRequest", "request_id must be a non-empty string")
        if op == "interrupt":
            target = request.get("target_request_id")
            if not isinstance(target, str):
                return error_response("BadRequest", "target_request_id must be a string")
            return ok_response(self.tracker.interrupt(target))
        handler = op_handler(op)
        if handler is None:
            return error_response("BadRequest", f"unknown op: {op!r}")
        self.guard.begin()
        try:
            return self.tracker.run(request_id, lambda: run_handler(handler, request))
        finally:
            self.guard.end()

    def hello(self) -> dict[str, Any]:
        """Identity from the record without touching PyMOL, then the object names if PyMOL's
        API lock frees up within ``HELLO_LOCK_TIMEOUT_S``; otherwise ``busy``."""
        objects: list[str] | None = None
        lock = getattr(cmd, "lock_api", None)
        if lock is not None and lock.acquire(timeout=HELLO_LOCK_TIMEOUT_S):
            try:
                objects = [str(name) for name in cmd.get_names("objects") or []]
            except Exception:
                objects = None
            finally:
                lock.release()
        record = self.record
        return {
            "session_id": record.get("session_id"),
            "name": record.get("name"),
            "protocol": PROTOCOL_VERSION,
            "plugin_version": PLUGIN_VERSION,
            "pymol_version": record.get("pymol_version"),
            "started_at": record.get("started_at"),
            "objects": objects,
            "busy": objects is None,
        }
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_plugin_listener.py -v`
Expected: 27 passed.

- [ ] **Step 5: Run the whole suite, lint, format and type-check**

Run: `uv run pytest && uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: all tests pass; no findings.

- [ ] **Step 6: Commit**

```bash
git add src/pymol_hyperpowers/plugin.py tests/unit/test_plugin_listener.py
git commit -m "Add the plugin's execution lock, scoped interrupt, dispatch and listener"
```

---
### Task 9: Session lifecycle, PyMOL commands, window title and autostart

**Risk tier:** high — writes and removes durable registry records under the ownership rule, runs a repair thread that races `mcp_stop`, and implements `mcp_stop`'s revocation.

**Depends on:** Task 8

**Files:**
- Modify: `src/pymol_hyperpowers/plugin.py` (imports; append the lifecycle section and, last in the file, the autostart section)
- Modify: `tests/conftest.py` (replace it whole: adds `state_dir`, `start_session` and `plugin_session`)
- Create: `tests/unit/test_plugin_session.py`

**Interfaces:**
- Consumes: registry functions (Task 3: `sessions_dir`, `claim_name`, `check_own_record`, `try_claim_locked`, `candidate_names`, `ensure_sessions_dir`, `registry_lock`, `remove_if_owned_locked`, `record_path`, `SCIENTIST_NAMES`, `STATE_DIR_ENV`); `call_soon_on_main`, `on_main_thread` (Task 5); `AppNapGuard`, `qt_window` (Task 7); `Listener`, `LISTEN_HOST` (Task 8); `PROTOCOL_VERSION`, `PLUGIN_VERSION` (Task 2).
- Produces, in `pymol_hyperpowers.plugin`: `SESSION_ATTR = "_pymol_hp_session"`, `REPAIR_INTERVAL_S = 30.0`, `TITLE_SETTING_INDEX = 440`, `utc_timestamp() -> str`, `pymol_version() -> str`, `apply_window_title(name: str | None) -> None`, `set_window_title(name: str | None) -> None`, `class PluginSession(directory: Path | None = None, names: Sequence[str] = SCIENTIST_NAMES, rng: random.Random | None = None, guard: AppNapGuard | None = None)` with `start() -> bool`, `stop() -> None`, `remove_record() -> bool`, `repair_once() -> str` (`"ok"`, `"reclaimed"`, `"renamed"`, `"stopped"` or `"failed"`), `status_text() -> str`, and `listener`, `record`, `listening`, `name`, `session_id`, `token`, `port`, `record_file`; `current_session() -> Any`, `mcp_start()`, `mcp_stop()`, `mcp_status()`, `register_commands()`, `main()`.
- Produces, in `tests/conftest.py`: fixtures `state_dir` (a temp `PYMOL_HP_STATE_DIR`, a `Path`), `start_session` (a factory: `start_session(**kwargs) -> PluginSession`, stopped at teardown) and `plugin_session` (one started session). Tasks 10, 11, 13 and 16 use them.

The spec's "Plugin startup" steps 1 to 9, the `PYMOL_HP_AUTOSTART` paragraph and "Session record" are the contract. Two choices the spec leaves open: `mcp_stop` also removes the name from the window title, and the title is set by a job queued for the main thread, which looks the window up when it runs, so a session started from `~/.pymolrc.py` before the window exists still titles it.

**Mirror:** agentic-pymol `pymol_plugin/__init__.py:488-515` (`start_listening`, `stop_listening`); MCPymol `src/mcpymol/cli.py:29-47` (how the rc block reaches the plugin; this task's `main()` is what such a block runs).

- [ ] **Step 1: Replace `tests/conftest.py`**

Replace `tests/conftest.py` with:

```python
"""Shared pytest configuration: the opt-in network marker, the fake PyMOL, and in-process plugin sessions."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from pymol_hyperpowers import plugin
from support.fake_pymol import FakeCmd, install_fake_pymol


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--run-network", action="store_true", default=False, help="run tests that contact RCSB")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--run-network"):
        return
    skip = pytest.mark.skip(reason="needs --run-network")
    for item in items:
        if "network" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def fake_cmd(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeCmd]:
    """A fake ``pymol.cmd`` installed for the plugin, with its fake main thread running."""
    fake = FakeCmd()
    install_fake_pymol(monkeypatch, fake)
    fake.start_main_thread()
    yield fake
    fake.release.set()
    session = getattr(fake, "_pymol_hp_session", None)
    if session is not None:
        session.stop()
    fake.stop_main_thread()


@pytest.fixture
def state_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A private ``PYMOL_HP_STATE_DIR``, seen by the plugin and the server alike."""
    directory = tmp_path / "state"
    monkeypatch.setenv(plugin.STATE_DIR_ENV, str(directory))
    return directory


@pytest.fixture
def start_session(fake_cmd: FakeCmd, state_dir: Path) -> Iterator[Callable[..., plugin.PluginSession]]:
    """Start in-process plugin sessions on the fake PyMOL; each one is stopped afterwards."""
    started: list[plugin.PluginSession] = []

    def start(**kwargs: Any) -> plugin.PluginSession:
        session = plugin.PluginSession(**kwargs)
        assert session.start()
        started.append(session)
        return session

    yield start
    for session in started:
        session.stop()


@pytest.fixture
def plugin_session(start_session: Callable[..., plugin.PluginSession]) -> plugin.PluginSession:
    """One in-process plugin session on the fake PyMOL."""
    return start_session()
```

- [ ] **Step 2: Write the failing tests**

Create `tests/unit/test_plugin_session.py`:

```python
import collections
import json
import os
import re
import runpy
import socket
import stat
import subprocess
import sys
import time
import types
import uuid
from pathlib import Path

from pymol_hyperpowers import plugin
from support.py310 import PLUGIN_PATH, python310

COMMANDS = {"mcp_start", "mcp_stop", "mcp_status"}


def wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def hello(session):
    with socket.create_connection((plugin.LISTEN_HOST, session.port), timeout=5) as sock:
        plugin.send_frame(sock, {"op": "hello", "token": session.token})
        return plugin.recv_frame(sock)


def flush_main_thread():
    """Queued jobs run in order, so every job queued before this one has run when it returns."""
    plugin.on_main_thread(lambda: None)


def owned_by_someone_else(path):
    path.write_text(json.dumps({**json.loads(path.read_text()), "session_id": "someone-else"}))


class FakeWindow:
    """Plays PyMOL's Qt main window, with PyMOL's own title callback for the session_file setting."""

    def __init__(self):
        self.title = "PyMOL"
        self.setting_callbacks = collections.defaultdict(list)
        self.setting_callbacks[440].append(lambda v: self.setWindowTitle("PyMOL (" + Path(v).name + ")"))

    def windowTitle(self):  # noqa: N802 - Qt's method name
        return self.title

    def setWindowTitle(self, title):  # noqa: N802 - Qt's method name
        self.title = title


def test_start_claims_a_private_record_and_prints_the_name_but_never_the_token(start_session, state_dir, capsys):
    session = start_session()
    out = capsys.readouterr().out
    assert f'pymol-hyperpowers: this session is "{session.name}" (127.0.0.1:{session.port})' in out
    assert session.token not in out
    path = state_dir / "sessions" / f"{session.name}.json"
    assert path == session.record_file
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    record = json.loads(path.read_text())
    assert record == {
        "name": session.name,
        "session_id": session.session_id,
        "token": session.token,
        "host": "127.0.0.1",
        "port": session.port,
        "pid": os.getpid(),
        "started_at": record["started_at"],
        "protocol": plugin.PROTOCOL_VERSION,
        "plugin_version": plugin.PLUGIN_VERSION,
        "pymol_version": "3.1.9",
    }
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", record["started_at"])
    assert session.name in plugin.SCIENTIST_NAMES
    uuid.UUID(session.session_id)


def test_the_recorded_port_answers_hello_with_the_recorded_token(plugin_session):
    value = hello(plugin_session)["value"]
    assert value["session_id"] == plugin_session.session_id
    assert value["name"] == plugin_session.name


def test_sessions_in_one_directory_get_distinct_names(start_session):
    assert len({start_session().name for _ in range(5)}) == 5


def test_stop_revokes_a_connected_client_and_nothing_more_runs(plugin_session, fake_cmd, capsys):
    with socket.create_connection((plugin.LISTEN_HOST, plugin_session.port), timeout=5) as sock:
        plugin.send_frame(sock, {"op": "hello", "token": plugin_session.token})
        plugin.recv_frame(sock)
        plugin_session.stop()
        call = {
            "op": "call",
            "token": plugin_session.token,
            "request_id": "r1",
            "fn": "get_extent",
            "args": [],
            "kwargs": {},
        }
        try:
            plugin.send_frame(sock, call)
            response = plugin.recv_frame(sock)
        except OSError:
            response = None
    assert response is None or response["error"]["type"] == "SessionStopped"
    assert fake_cmd.called("get_extent") == []
    assert f'pymol-hyperpowers: session "{plugin_session.name}" stopped' in capsys.readouterr().out
    assert plugin_session.listener.stopped


def test_stop_removes_its_own_record(plugin_session):
    path = plugin_session.record_file
    plugin_session.stop()
    assert not path.exists()


def test_stop_and_the_exit_handler_leave_a_record_another_session_owns(plugin_session):
    path = plugin_session.record_file
    owned_by_someone_else(path)
    assert plugin_session.remove_record() is False
    plugin_session.stop()
    assert json.loads(path.read_text())["session_id"] == "someone-else"


def test_the_exit_handler_is_registered_only_while_listening(start_session, monkeypatch):
    registered = []
    monkeypatch.setattr(plugin.atexit, "register", registered.append)
    monkeypatch.setattr(plugin.atexit, "unregister", registered.remove)
    session = start_session()
    assert registered == [session.remove_record]
    session.stop()
    assert registered == []


def test_repair_leaves_a_record_that_is_still_its_own(plugin_session):
    assert plugin_session.repair_once() == "ok"


def test_repair_reclaims_a_deleted_record_while_listening(plugin_session):
    plugin_session.record_file.unlink()
    assert plugin_session.repair_once() == "reclaimed"
    assert json.loads(plugin_session.record_file.read_text())["session_id"] == plugin_session.session_id


def test_repair_claims_a_new_name_when_another_session_owns_the_old_one(plugin_session, capsys):
    old_path = plugin_session.record_file
    old_name = plugin_session.name
    owned_by_someone_else(old_path)
    capsys.readouterr()
    assert plugin_session.repair_once() == "renamed"
    assert plugin_session.name != old_name
    assert json.loads(old_path.read_text())["session_id"] == "someone-else"
    assert json.loads(plugin_session.record_file.read_text())["session_id"] == plugin_session.session_id
    assert f'this session is "{plugin_session.name}"' in capsys.readouterr().out
    assert hello(plugin_session)["value"]["name"] == plugin_session.name


def test_repair_does_nothing_after_stop(plugin_session):
    path = plugin_session.record_file
    plugin_session.stop()
    assert plugin_session.repair_once() == "stopped"
    assert not path.exists()


def test_the_repair_thread_runs_on_its_own(start_session, monkeypatch):
    monkeypatch.setattr(plugin, "REPAIR_INTERVAL_S", 0.05)
    session = start_session()
    session.record_file.unlink()
    assert wait_until(session.record_file.exists)


def test_an_unwritable_registry_means_no_listener(fake_cmd, tmp_path, capsys):
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("")
    session = plugin.PluginSession(directory=blocker / "sessions")
    assert session.start() is False
    assert "not listening" in capsys.readouterr().out
    assert not session.listening


def test_the_window_title_carries_the_name_and_survives_pymols_own_retitling(start_session, monkeypatch):
    window = FakeWindow()
    monkeypatch.setitem(sys.modules, "pmg_qt.pymol_qt_gui", types.SimpleNamespace(window=window))
    session = start_session()
    flush_main_thread()
    assert window.title == f"{session.name} - PyMOL"
    for callback in window.setting_callbacks[440]:
        callback("/data/1ubq.pse")
    assert window.title == f"{session.name} - PyMOL (1ubq.pse)"
    session.stop()
    flush_main_thread()
    assert window.title == "PyMOL (1ubq.pse)"


def test_the_commands_start_report_and_stop_a_session(fake_cmd, state_dir, capsys):
    plugin.register_commands()
    assert set(fake_cmd.extended) == COMMANDS
    fake_cmd.extended["mcp_status"]()
    assert "not listening" in capsys.readouterr().out
    fake_cmd.extended["mcp_start"]()
    session = fake_cmd._pymol_hp_session
    assert session.listening
    fake_cmd.extended["mcp_start"]()
    assert "already listening" in capsys.readouterr().out
    fake_cmd.extended["mcp_status"]()
    status = capsys.readouterr().out
    assert session.name in status
    assert str(session.port) in status
    assert str(session.record_file) in status
    assert "0 connected client(s)" in status
    fake_cmd.extended["mcp_stop"]()
    assert not session.listening
    fake_cmd.extended["mcp_start"]()
    restarted = fake_cmd._pymol_hp_session
    assert restarted.listening
    assert restarted.session_id != session.session_id
    assert restarted.token != session.token


def test_running_the_file_as_a_script_registers_the_commands_and_listens_once(fake_cmd, state_dir):
    runpy.run_path(str(PLUGIN_PATH), run_name="__main__")
    session = fake_cmd._pymol_hp_session
    assert session.listening
    assert set(fake_cmd.extended) == COMMANDS
    runpy.run_path(str(PLUGIN_PATH), run_name="__main__")
    assert fake_cmd._pymol_hp_session is session
    assert len(list((state_dir / "sessions").glob("*.json"))) == 1


def test_autostart_off_registers_the_commands_without_listening(fake_cmd, state_dir, monkeypatch, capsys):
    monkeypatch.setenv("PYMOL_HP_AUTOSTART", "0")
    runpy.run_path(str(PLUGIN_PATH), run_name="__main__")
    assert set(fake_cmd.extended) == COMMANDS
    assert getattr(fake_cmd, plugin.SESSION_ATTR, None) is None
    assert "PYMOL_HP_AUTOSTART=0" in capsys.readouterr().out


def test_importing_the_file_starts_nothing(fake_cmd, state_dir):
    runpy.run_path(str(PLUGIN_PATH))
    assert getattr(fake_cmd, plugin.SESSION_ATTR, None) is None
    assert fake_cmd.extended == {}
    assert not (state_dir / "sessions").exists()


def test_outside_pymol_the_script_says_so_and_writes_nothing(tmp_path):
    env = {**os.environ, plugin.STATE_DIR_ENV: str(tmp_path / "state")}
    result = subprocess.run(
        [python310(), "-I", str(PLUGIN_PATH)], env=env, capture_output=True, text=True, timeout=60, check=False
    )
    assert result.returncode == 0, result.stderr
    assert "not running inside PyMOL" in result.stdout
    assert not (tmp_path / "state").exists()
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_plugin_session.py -v`
Expected: FAIL; collection errors with `AttributeError: module 'pymol_hyperpowers.plugin' has no attribute 'PluginSession'` from `tests/conftest.py`.

- [ ] **Step 4: Write the lifecycle and autostart sections**

Add imports to `src/pymol_hyperpowers/plugin.py`:

```python
import atexit
import datetime as dt
import secrets
```

Append to `src/pymol_hyperpowers/plugin.py`:

```python
# ── Session lifecycle ───────────────────────────────────────────────────────

SESSION_ATTR = "_pymol_hp_session"
REPAIR_INTERVAL_S = 30.0
# PyMOL's session_file setting; PyMOL's own callback for it rewrites the window title.
TITLE_SETTING_INDEX = 440
TITLE_NAME_ATTR = "_pymol_hp_title_name"
TITLE_HOOK_ATTR = "_pymol_hp_title_hooked"


def utc_timestamp() -> str:
    """The current time in ISO 8601 UTC with milliseconds, such as ``2026-11-20T10:42:07.512Z``."""
    now = dt.datetime.now(dt.timezone.utc)
    return f"{now:%Y-%m-%dT%H:%M:%S}.{now.microsecond // 1000:03d}Z"


def pymol_version() -> str:
    """PyMOL's version, such as ``3.1.9``."""
    try:
        return str(cmd.get_version()[0])
    except Exception:
        return "unknown"


def _retitled(title: str, old: str | None, new: str | None) -> str:
    """``title`` with the ``old`` name prefix replaced by ``new``; None means no prefix."""
    if old and title.startswith(f"{old} - "):
        title = title[len(old) + 3 :]
    return f"{new} - {title}" if new else title


def _reapply_title(window: Any) -> None:
    name = getattr(window, TITLE_NAME_ATTR, None)
    if name:
        window.setWindowTitle(_retitled(window.windowTitle(), name, name))


def apply_window_title(name: str | None) -> None:
    """On the main thread: prefix the Qt window's title with ``name``, or remove the prefix for None."""
    window = qt_window()
    if window is None:
        return
    old = getattr(window, TITLE_NAME_ATTR, None)
    setattr(window, TITLE_NAME_ATTR, name)
    window.setWindowTitle(_retitled(window.windowTitle(), old, name))
    if not getattr(window, TITLE_HOOK_ATTR, False):
        # Runs after PyMOL's callback, which sets "PyMOL (<file>)", and puts the name back.
        window.setting_callbacks[TITLE_SETTING_INDEX].append(lambda _value: _reapply_title(window))
        setattr(window, TITLE_HOOK_ATTR, True)


def set_window_title(name: str | None) -> None:
    """Queue ``apply_window_title`` for the main thread, which owns the window; best effort.

    Queued even from the main thread, so a session started from ~/.pymolrc.py titles the
    window once PyMOL has created it.
    """
    call_soon_on_main(lambda: apply_window_title(name))


class PluginSession:
    """One listening session: its listener, its registry record, and the thread that repairs the record."""

    def __init__(
        self,
        directory: Path | None = None,
        names: Sequence[str] = SCIENTIST_NAMES,
        rng: random.Random | None = None,
        guard: AppNapGuard | None = None,
    ) -> None:
        self.directory = directory if directory is not None else sessions_dir()
        self._names = names
        self._rng = rng if rng is not None else random.SystemRandom()
        self._guard = guard
        self.listener: Listener | None = None
        self.record: dict[str, Any] = {}
        self.listening = False
        self._repair_wake = threading.Event()

    @property
    def name(self) -> str:
        """The claimed name; it changes if another session takes it and this one is renamed."""
        return str(self.record.get("name", ""))

    @property
    def session_id(self) -> str:
        """The session ID (a UUID4 string)."""
        return str(self.record.get("session_id", ""))

    @property
    def token(self) -> str:
        """The token every request must carry."""
        return str(self.record.get("token", ""))

    @property
    def port(self) -> int:
        """The loopback port."""
        return int(self.record.get("port", 0))

    @property
    def record_file(self) -> Path:
        """The file that holds this session's record."""
        return record_path(self.directory, self.name)

    def start(self) -> bool:
        """Listen and claim a name: the spec's plugin startup steps 1 to 6, 8 and 9.

        :returns: False, after printing why, when no loopback port can be opened or the
            registry cannot be written.
        """
        try:
            listener = Listener(self._guard)
        except OSError as e:
            print(f"pymol-hyperpowers: not listening; no loopback port could be opened ({e}).")
            return False
        record: dict[str, Any] = {
            "name": "",
            "session_id": str(uuid.uuid4()),
            "token": secrets.token_urlsafe(32),
            "host": LISTEN_HOST,
            "port": listener.port,
            "pid": os.getpid(),
            "started_at": utc_timestamp(),
            "protocol": PROTOCOL_VERSION,
            "plugin_version": PLUGIN_VERSION,
            "pymol_version": pymol_version(),
        }
        try:
            record["name"] = claim_name(self.directory, record, self._names, self._rng)
        except OSError as e:
            listener.stop()
            print(f"pymol-hyperpowers: not listening; the session registry {self.directory} cannot be written ({e}).")
            return False
        self.record = record
        self.listener = listener
        self.listening = True
        print(f'pymol-hyperpowers: this session is "{self.name}" ({LISTEN_HOST}:{self.port})')
        set_window_title(self.name)
        listener.start(record["token"], record)
        atexit.register(self.remove_record)
        threading.Thread(target=self._repair_loop, daemon=True, name="pymol-hp-repair").start()
        return True

    def stop(self) -> None:
        """Revoke all agent access (``mcp_stop``), in the spec's order; then remove the record and print."""
        if not self.listening or self.listener is None:
            return
        self.listening = False  # the repair thread checks this under the registry lock
        self.listener.stop()
        self._repair_wake.set()
        self.remove_record()
        atexit.unregister(self.remove_record)
        set_window_title(None)
        print(f'pymol-hyperpowers: session "{self.name}" stopped')

    def remove_record(self) -> bool:
        """Remove this session's record if it still holds this session's ID. Also the ``atexit`` handler.

        :returns: True if a file was removed.
        """
        if not self.record:
            return False
        try:
            if not self.directory.is_dir():
                return False
            with registry_lock(self.directory):
                return remove_if_owned_locked(record_path(self.directory, self.name), session_id=self.session_id)
        except OSError:
            return False

    def _repair_loop(self) -> None:
        while not self._repair_wake.wait(REPAIR_INTERVAL_S):
            self.repair_once()

    def repair_once(self) -> str:
        """Re-claim the record if it is missing, or claim a new name if another session owns it.

        Works only while listening, checked under the registry lock, so it never recreates a
        record after ``mcp_stop``; and it only ever creates files, so it never overwrites
        another session's record.

        :returns: ``"ok"``, ``"reclaimed"``, ``"renamed"``, ``"stopped"``, or ``"failed"``
            when the registry cannot be written.
        """
        if not self.listening:
            return "stopped"
        if check_own_record(self.directory, self.name, self.session_id) == "ok":
            return "ok"
        old = self.name
        try:
            ensure_sessions_dir(self.directory)
            with registry_lock(self.directory):
                if not self.listening:
                    return "stopped"
                status = check_own_record(self.directory, old, self.session_id)
                if status == "ok":
                    return "ok"
                if status == "missing" and try_claim_locked(self.directory, old, self.record):
                    return "reclaimed"
                for name in candidate_names(self._names, self._rng):
                    if try_claim_locked(self.directory, name, self.record):
                        self.record["name"] = name  # hello sees it too: the listener shares this dict
                        break
        except OSError:
            return "failed"
        print(f'pymol-hyperpowers: this session is "{self.name}" ({LISTEN_HOST}:{self.port}); "{old}" was taken')
        set_window_title(self.name)
        return "renamed"

    def status_text(self) -> str:
        """What ``mcp_status`` prints."""
        if not self.listening or self.listener is None:
            return "pymol-hyperpowers: not listening; mcp_start starts it."
        return (
            f'pymol-hyperpowers: session "{self.name}" on {LISTEN_HOST}:{self.port}, state file {self.record_file}, '
            f"{self.listener.connection_count()} connected client(s)"
        )


# ── PyMOL commands ──────────────────────────────────────────────────────────


def current_session() -> Any:
    """The session kept on ``cmd``, or None.

    Kept on ``cmd`` so a re-run of this file finds it; typed loosely because a re-run defines
    a new ``PluginSession`` class.
    """
    return getattr(cmd, SESSION_ATTR, None)


def mcp_start() -> None:
    """PyMOL command ``mcp_start``: listen with a new session ID, token and name."""
    session = current_session()
    if session is not None and session.listening:
        print(f'pymol-hyperpowers: already listening as "{session.name}" ({LISTEN_HOST}:{session.port})')
        return
    session = PluginSession()
    if session.start():
        setattr(cmd, SESSION_ATTR, session)


def mcp_stop() -> None:
    """PyMOL command ``mcp_stop``: revoke all agent access to this PyMOL."""
    session = current_session()
    if session is None or not session.listening:
        print("pymol-hyperpowers: not listening.")
        return
    session.stop()


def mcp_status() -> None:
    """PyMOL command ``mcp_status``: print the name, port, state file and connected clients."""
    session = current_session()
    if session is None:
        print("pymol-hyperpowers: not listening; mcp_start starts it.")
        return
    print(session.status_text())


def register_commands() -> None:
    """Add ``mcp_status``, ``mcp_stop`` and ``mcp_start`` to PyMOL's command language."""
    cmd.extend("mcp_status", mcp_status)
    cmd.extend("mcp_stop", mcp_stop)
    cmd.extend("mcp_start", mcp_start)


# ── Autostart ───────────────────────────────────────────────────────────────
# Keep this section last in the file. It runs only when PyMOL executes the file as a script
# (pymol -r, run, or the ~/.pymolrc.py block); importing the module never starts a listener.


def main() -> None:
    """Register the PyMOL commands, then listen unless ``PYMOL_HP_AUTOSTART=0``."""
    if cmd is None:
        print("pymol-hyperpowers: not running inside PyMOL; nothing to do.")
        return
    if sys.version_info < (3, 10):  # noqa: UP036 - PyMOL may embed an older Python than ruff's target
        print(
            f"pymol-hyperpowers: not listening; it needs Python 3.10 or newer, and PyMOL runs {sys.version.split()[0]}."
        )
        return
    register_commands()
    if os.environ.get("PYMOL_HP_AUTOSTART", "1").strip() == "0":
        print("pymol-hyperpowers: loaded without listening (PYMOL_HP_AUTOSTART=0); mcp_start starts it.")
        return
    mcp_start()


if __name__ == "__main__":
    main()
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_plugin_session.py -v`
Expected: 19 passed.

- [ ] **Step 6: Run the whole suite, lint, format and type-check**

Run: `uv run pytest && uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: all tests pass; no findings.

- [ ] **Step 7: Commit**

```bash
git add src/pymol_hyperpowers/plugin.py tests/conftest.py tests/unit/test_plugin_session.py
git commit -m "Add the plugin's session lifecycle, PyMOL commands, window title and autostart"
```

---
### Task 10: The server's session client

**Risk tier:** high — request/response matching, timeouts and interrupt over a shared connection, and the classification that decides when a session is gone and the selection is cleared.

**Depends on:** Task 9

**Files:**
- Create: `src/pymol_hyperpowers/client.py`
- Create: `tests/support/raw_server.py`
- Create: `tests/unit/test_client.py`

**Interfaces:**
- Consumes: `pymol_hyperpowers.protocol` (Task 1: `encode_frame`, `recv_frame`, `send_frame`, `FrameTooLargeError`, `MAX_FRAME_BYTES`, `LENGTH_HEADER`); the `plugin_session` fixture and `fake_cmd` (Tasks 4 and 9).
- Produces, in `pymol_hyperpowers.client`: `DEFAULT_TIMEOUT_S = 60.0`, `DEFAULT_SLOW_TIMEOUT_S = 600.0`, `CONNECT_TIMEOUT_S = 5.0`, `HELLO_TIMEOUT_S = 2.0`, `INTERRUPT_TIMEOUT_S = 5.0`, `default_timeout() -> float`, `slow_timeout() -> float`, `@dataclass(frozen=True) SessionAddress(name: str, session_id: str, host: str, port: int, token: str)` with `from_record(record: Mapping[str, Any]) -> SessionAddress` (the token is left out of its repr), `@dataclass(frozen=True) Reply(value: Any, stdout: str)`, exceptions `PluginError(error_type, message, traceback_text="", stdout="")`, `TransportError`, `SessionGoneError(name, reason)` (subclass of `TransportError`), `ConnectionDroppedError`, `ResponseMismatchError`, `RequestTimeoutError(what, timeout, outcome)` (all three subclasses of `TransportError`), `timeout_message(what: str, timeout: float, outcome: dict[str, bool] | None) -> str`, `hello(address, timeout=HELLO_TIMEOUT_S) -> dict[str, Any]`, `send_interrupt(address, target_request_id, timeout=INTERRUPT_TIMEOUT_S) -> dict[str, bool] | None`, `class SessionClient(address)` with `request(op, fields, timeout=None, label=None) -> Reply`, `call(fn, args=(), kwargs=None, timeout=None) -> Any`, `iterate(selection, properties, state, timeout=None) -> Any`, `do(commands, timeout=None) -> Any`, `run_code(code, return_expr, timeout=None) -> Reply`, `close()`; `class ClientPool` with `get(address) -> SessionClient`, `discard(session_id) -> None`, `close_all() -> None`.
- Produces, in `tests/support/raw_server.py`: `RawServer(handler, close_after_reply=False)` (context manager; `port`, `requests`, `connections`, `address(token="raw-token") -> SessionAddress`), `ok(request, value=None) -> dict`.

How the client reads the plugin's answers: `ok: true` gives a `Reply`; error types `Unauthorized` and `SessionStopped` raise `SessionGoneError` (the spec treats a rejected token and a stopped session as a lost session); every other error type raises `PluginError`. A refused connection raises `SessionGoneError`. Before sending on a kept connection the client checks that the plugin has not closed it while idle and reconnects if it has; nothing has been sent at that point, so this is not a retry. A connection that breaks after sending raises `ConnectionDroppedError` and is not retried, because `alter`, `do` and `run` are not idempotent.

The spec's "Wire protocol", "Timeouts and interrupt (server side)", "Concurrency" and the matching "Error handling" bullets are the contract.

**Mirror:** agentic-pymol `src/agentic_pymol/client.py:1-140` (`PyMOLClient`: lazy connect, close on failure, best-effort interrupt on a side connection).

- [ ] **Step 1: Write the scripted test server**

Create `tests/support/raw_server.py`:

```python
"""A loopback server whose replies a test scripts, for client cases a real plugin never produces."""

from __future__ import annotations

import contextlib
import socket
import threading
from collections.abc import Callable
from typing import Any, Self

from pymol_hyperpowers import protocol
from pymol_hyperpowers.client import SessionAddress

type Reply = dict[str, Any] | bytes | None


def ok(request: dict[str, Any], value: Any = None) -> dict[str, Any]:
    """A success response to ``request``."""
    return {"ok": True, "value": value, "stdout": "", "request_id": request.get("request_id")}


class RawServer:
    """Hands each request to ``handler``: a dict goes back as a frame, bytes go back raw, None closes.

    ``requests`` and ``connections`` record what arrived.
    """

    def __init__(self, handler: Callable[[dict[str, Any]], Reply], *, close_after_reply: bool = False) -> None:
        self.handler = handler
        self.close_after_reply = close_after_reply
        self.requests: list[dict[str, Any]] = []
        self.connections = 0
        self._open: list[socket.socket] = []
        self._server = socket.create_server(("127.0.0.1", 0))
        self.port: int = self._server.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def address(self, token: str = "raw-token") -> SessionAddress:
        return SessionAddress(name="Raw", session_id="raw-session", host="127.0.0.1", port=self.port, token=token)

    def _accept(self) -> None:
        while True:
            try:
                conn, _ = self._server.accept()
            except OSError:
                return
            self.connections += 1
            self._open.append(conn)
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn: socket.socket) -> None:
        with conn:
            while True:
                try:
                    request = protocol.recv_frame(conn)
                except (OSError, ValueError):
                    return
                self.requests.append(request)
                reply = self.handler(request)
                if reply is None:
                    return
                try:
                    if isinstance(reply, bytes):
                        conn.sendall(reply)
                    else:
                        protocol.send_frame(conn, reply)
                except OSError:
                    return
                if self.close_after_reply:
                    return

    def close(self) -> None:
        self._server.close()
        for conn in self._open:
            with contextlib.suppress(OSError):
                conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
```

- [ ] **Step 2: Write the failing tests**

Create `tests/unit/test_client.py`:

```python
import dataclasses
import threading
import time

import pytest

from pymol_hyperpowers import client, protocol
from support.raw_server import RawServer, ok


def wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def address_of(session):
    return client.SessionAddress.from_record(session.record)


def error_reply(request, error_type):
    return {
        "ok": False,
        "error": {"type": error_type, "message": "no", "traceback": ""},
        "stdout": "",
        "request_id": request.get("request_id"),
    }


@pytest.fixture
def session_client(plugin_session):
    session_client = client.SessionClient(address_of(plugin_session))
    yield session_client
    session_client.close()


# ── against an in-process plugin session ──


def test_call_returns_the_value(session_client):
    assert session_client.call("count_atoms", ["chain A"]) == 2


def test_keyword_arguments_reach_pymol(session_client, fake_cmd):
    session_client.call("count_atoms", ["1ubq"], {"state": 2})
    assert fake_cmd.called("count_atoms")[-1] == ("count_atoms", ("1ubq",), {"state": 2})


def test_a_plugin_error_carries_its_type_message_and_traceback(session_client):
    with pytest.raises(client.PluginError) as caught:
        session_client.call("fail")
    assert caught.value.error_type == "FakeCmdError"
    assert caught.value.message == "Error: something went wrong"
    assert "Traceback" in caught.value.traceback_text


def test_do_iterate_and_code_round_trip(session_client):
    assert session_client.do("fragment ala") == {"output": "ran fragment ala\n", "warnings": []}
    assert session_client.iterate("all", ["name"], -1) == [{"name": "N"}, {"name": "CA"}, {"name": "C"}]
    assert session_client.run_code("print('hi')\nx = 4", "x * 2") == client.Reply(value=8, stdout="hi\n")


def test_parallel_calls_on_one_client_each_get_their_own_response(session_client):
    results = {}

    def work(i):
        results[i] = session_client.run_code("", str(i)).value

    threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert results == {i: i for i in range(8)}


def test_hello_reports_the_session(plugin_session):
    value = client.hello(address_of(plugin_session))
    assert value["session_id"] == plugin_session.session_id
    assert value["objects"] == ["1ubq"]


def test_hello_with_a_rejected_token_means_the_session_is_gone(plugin_session):
    wrong = dataclasses.replace(address_of(plugin_session), token="wrong")
    with pytest.raises(client.SessionGoneError):
        client.hello(wrong)


def test_the_token_stays_out_of_the_address_repr(plugin_session):
    assert plugin_session.token not in repr(address_of(plugin_session))


def test_after_stop_requests_fail_and_then_report_the_session_gone(plugin_session, session_client):
    session_client.call("get_frame")  # opens the kept connection
    plugin_session.stop()
    with pytest.raises((client.SessionGoneError, client.ConnectionDroppedError)):
        session_client.call("get_frame")

    def gone():
        try:
            session_client.call("get_frame")
        except client.SessionGoneError:
            return True
        except client.TransportError:
            return False
        return False

    assert wait_until(gone)
    with pytest.raises(client.SessionGoneError):
        client.hello(address_of(plugin_session))


def test_a_timed_out_running_request_is_interrupted_and_the_next_call_reconnects(session_client, fake_cmd):
    with pytest.raises(client.RequestTimeoutError) as caught:
        session_client.call("wait_for_release", timeout=0.5)
    assert caught.value.outcome == {"interrupted": True, "cancelled": False}
    assert "interrupted" in str(caught.value)
    assert fake_cmd.interrupts == 1
    assert session_client.call("count_atoms", ["chain A"]) == 2


def test_a_timed_out_waiting_request_is_cancelled_and_another_connections_request_is_untouched(
    plugin_session, fake_cmd
):
    address = address_of(plugin_session)
    busy = client.SessionClient(address)
    waiting = client.SessionClient(address)
    thread = threading.Thread(target=lambda: busy.call("wait_for_release", timeout=10))
    thread.start()
    try:
        assert fake_cmd.entered.wait(5)
        with pytest.raises(client.RequestTimeoutError) as caught:
            waiting.call("get_extent", timeout=0.5)
        assert caught.value.outcome == {"interrupted": False, "cancelled": True}
        assert "nothing was run" in str(caught.value)
        assert fake_cmd.interrupts == 0
    finally:
        fake_cmd.release.set()
        thread.join(5)
        busy.close()
        waiting.close()
    assert fake_cmd.called("get_extent") == []


def test_a_request_too_large_to_send_is_refused_before_sending(session_client, fake_cmd, monkeypatch):
    monkeypatch.setattr(protocol, "MAX_FRAME_BYTES", 300)
    with pytest.raises(client.PluginError) as caught:
        session_client.do("fragment ala\n" * 50)
    assert caught.value.error_type == "RequestTooLarge"
    assert fake_cmd.ran == []


# ── against a scripted server ──


def test_a_response_for_another_request_closes_the_connection():
    with RawServer(lambda request: {**ok(request), "request_id": "someone-else"}) as server:
        raw_client = client.SessionClient(server.address())
        with pytest.raises(client.ResponseMismatchError):
            raw_client.call("get_frame")
        with pytest.raises(client.ResponseMismatchError):
            raw_client.call("get_frame")
        raw_client.close()
    assert server.connections == 2


def test_an_oversized_response_is_reported_and_the_connection_closed():
    header = protocol.LENGTH_HEADER.pack(protocol.MAX_FRAME_BYTES + 1)
    with RawServer(lambda request: header) as server:
        raw_client = client.SessionClient(server.address())
        for _ in range(2):
            with pytest.raises(client.PluginError) as caught:
                raw_client.call("get_frame")
            assert caught.value.error_type == "ResponseTooLarge"
        raw_client.close()
    assert server.connections == 2


def test_a_connection_dropped_mid_call_is_an_error_and_the_next_call_reconnects():
    replies = iter([None, 7])

    def handler(request):
        value = next(replies)
        return None if value is None else ok(request, value)

    with RawServer(handler) as server:
        raw_client = client.SessionClient(server.address())
        with pytest.raises(client.ConnectionDroppedError, match="may or may not have run"):
            raw_client.call("alter", ["all", "b=0"])
        assert raw_client.call("get_frame") == 7
        raw_client.close()
    assert server.connections == 2
    assert len(server.requests) == 2  # the dropped request was not sent again


@pytest.mark.parametrize("error_type", ["Unauthorized", "SessionStopped"])
def test_a_rejected_token_or_a_stopped_session_means_the_session_is_gone(error_type):
    with RawServer(lambda request: error_reply(request, error_type)) as server:
        raw_client = client.SessionClient(server.address())
        with pytest.raises(client.SessionGoneError, match="Raw"):
            raw_client.call("get_frame")
        raw_client.close()


def test_an_idle_connection_the_session_closed_is_replaced_before_sending():
    with RawServer(lambda request: ok(request, 1), close_after_reply=True) as server:
        raw_client = client.SessionClient(server.address())
        assert raw_client.call("get_frame") == 1
        time.sleep(0.2)  # let the close reach the client
        assert raw_client.call("get_frame") == 1
        raw_client.close()
    assert server.connections == 2


def test_a_refused_connection_means_the_session_is_gone():
    with RawServer(lambda request: None) as server:
        address = server.address()
    with pytest.raises(client.SessionGoneError, match="refused"):
        client.SessionClient(address).call("get_frame")


def test_hello_that_gets_no_reply_is_a_transport_error_not_a_lost_session():
    with RawServer(lambda request: time.sleep(1) or None) as server, pytest.raises(client.TransportError) as caught:
        client.hello(server.address(), timeout=0.2)
    assert not isinstance(caught.value, client.SessionGoneError)


def test_requests_carry_the_token_and_a_fresh_request_id():
    with RawServer(ok) as server:
        raw_client = client.SessionClient(server.address(token="secret"))
        raw_client.call("get_frame")
        raw_client.call("get_frame")
        raw_client.close()
    first, second = server.requests
    assert first["token"] == "secret"
    assert first["request_id"] != second["request_id"]
    assert first == {**first, "op": "call", "fn": "get_frame", "args": [], "kwargs": {}}


# ── helpers ──


def test_the_pool_keeps_one_client_per_session_and_replaces_it_when_the_address_changes():
    pool = client.ClientPool()
    address = client.SessionAddress("Franklin", "sid", "127.0.0.1", 1, "token")
    first = pool.get(address)
    assert pool.get(address) is first
    moved = dataclasses.replace(address, port=2)
    second = pool.get(moved)
    assert second is not first
    pool.discard("sid")
    assert pool.get(moved) is not second
    pool.close_all()


def test_timeouts_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("PYMOL_HP_TIMEOUT", "12")
    monkeypatch.setenv("PYMOL_HP_SLOW_TIMEOUT", "34")
    assert client.default_timeout() == 12.0
    assert client.slow_timeout() == 34.0
    monkeypatch.setenv("PYMOL_HP_TIMEOUT", "soon")
    assert client.default_timeout() == client.DEFAULT_TIMEOUT_S


def test_a_timeout_whose_interrupt_could_not_be_delivered_says_it_may_still_run():
    text = client.timeout_message("render", 600, None)
    assert "may still be running" in text
    assert "PYMOL_HP_SLOW_TIMEOUT" in text


def test_a_timeout_after_the_request_finished_says_the_result_was_lost():
    assert "already finished" in client.timeout_message("do", 60, {"interrupted": False, "cancelled": False})
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_client.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'pymol_hyperpowers.client'` (collection error from `tests/support/raw_server.py`).

- [ ] **Step 4: Write `client.py`**

Create `src/pymol_hyperpowers/client.py`:

```python
"""One TCP connection to one PyMOL session: framing, request IDs, timeouts and interrupt."""

from __future__ import annotations

import contextlib
import os
import select
import socket
import threading
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from pymol_hyperpowers.protocol import FrameTooLargeError, encode_frame, recv_frame, send_frame

DEFAULT_TIMEOUT_S = 60.0
DEFAULT_SLOW_TIMEOUT_S = 600.0
CONNECT_TIMEOUT_S = 5.0
HELLO_TIMEOUT_S = 2.0
INTERRUPT_TIMEOUT_S = 5.0
# Plugin error types that mean the session will not serve this client again.
GONE_ERROR_TYPES = frozenset({"Unauthorized", "SessionStopped"})


def _env_seconds(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    try:
        value = float(raw) if raw else default
    except ValueError:
        return default
    return value if value > 0 else default


def default_timeout() -> float:
    """``PYMOL_HP_TIMEOUT``, default 60 s: how long a call waits for its response."""
    return _env_seconds("PYMOL_HP_TIMEOUT", DEFAULT_TIMEOUT_S)


def slow_timeout() -> float:
    """``PYMOL_HP_SLOW_TIMEOUT``, default 600 s.

    The wait for ``do``, ``run``, ``render``, ``save``, ``fetch``, ``load`` and ray-traced screenshots.
    """
    return _env_seconds("PYMOL_HP_SLOW_TIMEOUT", DEFAULT_SLOW_TIMEOUT_S)


@dataclass(frozen=True)
class SessionAddress:
    """Where a session listens and the token it expects."""

    name: str
    session_id: str
    host: str
    port: int
    token: str = field(repr=False)

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> SessionAddress:
        """The address in a parsed session record."""
        return cls(
            name=str(record["name"]),
            session_id=str(record["session_id"]),
            host=str(record["host"]),
            port=int(record["port"]),
            token=str(record["token"]),
        )


@dataclass(frozen=True)
class Reply:
    """A successful response: the value and what PyMOL printed."""

    value: Any
    stdout: str


class PluginError(Exception):
    """The plugin answered with an error, or a frame was too large to send or receive."""

    def __init__(self, error_type: str, message: str, traceback_text: str = "", stdout: str = "") -> None:
        super().__init__(f"{error_type}: {message}")
        self.error_type = error_type
        self.message = message
        self.traceback_text = traceback_text
        self.stdout = stdout


class TransportError(Exception):
    """Talking to the session failed."""


class SessionGoneError(TransportError):
    """The session refused the connection, rejected the token, or was stopped."""

    def __init__(self, name: str, reason: str) -> None:
        super().__init__(f'PyMOL session "{name}" is gone ({reason}).')
        self.name = name
        self.reason = reason


class ConnectionDroppedError(TransportError):
    """The connection broke after the request was sent; it may or may not have run."""


class ResponseMismatchError(TransportError):
    """A response carried another request's ID; the connection was closed."""


class RequestTimeoutError(TransportError):
    """No response in time. ``outcome`` is the interrupt's reply, or None if it could not be sent."""

    def __init__(self, what: str, timeout: float, outcome: dict[str, bool] | None) -> None:
        super().__init__(timeout_message(what, timeout, outcome))
        self.what = what
        self.timeout = timeout
        self.outcome = outcome


def timeout_message(what: str, timeout: float, outcome: dict[str, bool] | None) -> str:
    """The error text for a timed-out request, from what the interrupt found."""
    head = f"{what} got no response within {timeout:g} s"
    hint = " PYMOL_HP_TIMEOUT and PYMOL_HP_SLOW_TIMEOUT set these waits."
    if outcome is None:
        return (
            f"{head}, and the interrupt could not be delivered. It may still be running in PyMOL; "
            f"check before re-sending.{hint}"
        )
    if outcome["interrupted"]:
        return (
            f"{head}. It was still running, so PyMOL was interrupted: long C-level work such as ray tracing stops, "
            "but a Python loop may keep running. A command typed in the PyMOL window at the same time may have "
            f"been interrupted too.{hint}"
        )
    if outcome["cancelled"]:
        return f"{head} while waiting for another request to finish, so it was cancelled; nothing was run.{hint}"
    return (
        f"{head}, and had already finished when the interrupt arrived, so its result was lost. "
        f"Check PyMOL's state before re-sending.{hint}"
    )


def _error_fields(response: Mapping[str, Any]) -> tuple[str, str, str]:
    error = response.get("error")
    error = error if isinstance(error, dict) else {}
    return str(error.get("type") or "Error"), str(error.get("message") or ""), str(error.get("traceback") or "")


def _one_shot(address: SessionAddress, message: dict[str, Any], timeout: float) -> dict[str, Any]:
    """Send one request on a new connection and read its response."""
    with socket.create_connection((address.host, address.port), timeout=timeout) as sock:
        send_frame(sock, message)
        return recv_frame(sock)


def hello(address: SessionAddress, timeout: float = HELLO_TIMEOUT_S) -> dict[str, Any]:
    """Send ``hello`` on a short-lived connection.

    :returns: The plugin's hello value.
    :raises SessionGoneError: When the connection is refused, or the token rejected or the session stopped.
    :raises TransportError: For anything else, including no reply within ``timeout``.
    """
    try:
        response = _one_shot(address, {"op": "hello", "token": address.token}, timeout)
    except ConnectionRefusedError as e:
        raise SessionGoneError(address.name, "connection refused") from e
    except (OSError, ValueError) as e:
        raise TransportError(f'hello to PyMOL session "{address.name}" failed: {e}') from e
    if response.get("ok") is not True:
        error_type, message, traceback_text = _error_fields(response)
        if error_type in GONE_ERROR_TYPES:
            raise SessionGoneError(address.name, f"{error_type}: {message}")
        raise PluginError(error_type, message, traceback_text)
    value = response.get("value")
    if not isinstance(value, dict):
        raise TransportError(f'hello from PyMOL session "{address.name}" did not return an object')
    return value


def send_interrupt(
    address: SessionAddress, target_request_id: str, timeout: float = INTERRUPT_TIMEOUT_S
) -> dict[str, bool] | None:
    """Ask the session to interrupt or cancel ``target_request_id``, on a short-lived connection; best effort.

    :returns: ``{"interrupted", "cancelled"}`` as the plugin answered, or None if it could not be asked.
    """
    message = {
        "op": "interrupt",
        "token": address.token,
        "request_id": str(uuid.uuid4()),
        "target_request_id": target_request_id,
    }
    try:
        response = _one_shot(address, message, timeout)
    except (OSError, ValueError):
        return None
    value = response.get("value")
    if response.get("ok") is not True or not isinstance(value, dict):
        return None
    return {"interrupted": bool(value.get("interrupted")), "cancelled": bool(value.get("cancelled"))}


def _still_open(sock: socket.socket) -> bool:
    """False when the session closed an idle connection: an idle connection has nothing to read."""
    try:
        readable, _, _ = select.select([sock], [], [], 0)
    except (OSError, ValueError):
        return False
    return not readable


class SessionClient:
    """One kept connection to one session, opened lazily and reopened after a failure.

    A lock covers each whole send-and-receive, so the connection carries one request at a time
    even when tool calls arrive in parallel.
    """

    def __init__(self, address: SessionAddress) -> None:
        self.address = address
        self._lock = threading.Lock()
        self._sock: socket.socket | None = None

    def close(self) -> None:
        """Close the connection; the next request opens a new one."""
        with self._lock:
            self._close_locked()

    def _close_locked(self) -> None:
        if self._sock is not None:
            with contextlib.suppress(OSError):
                self._sock.close()
            self._sock = None

    def _connection_locked(self) -> socket.socket:
        if self._sock is not None and not _still_open(self._sock):
            self._close_locked()  # nothing was sent on it yet, so reconnecting is not a retry
        if self._sock is None:
            try:
                self._sock = socket.create_connection((self.address.host, self.address.port), timeout=CONNECT_TIMEOUT_S)
            except ConnectionRefusedError as e:
                raise SessionGoneError(self.address.name, "connection refused") from e
            except OSError as e:
                where = f"{self.address.host}:{self.address.port}"
                raise TransportError(f'cannot connect to PyMOL session "{self.address.name}" at {where}: {e}') from e
        return self._sock

    def request(
        self, op: str, fields: Mapping[str, Any], timeout: float | None = None, label: str | None = None
    ) -> Reply:
        """Send one request and wait for its response.

        :param timeout: Seconds to wait for the response; defaults to ``default_timeout()``.
        :param label: What error messages call the request; defaults to ``op``.
        :raises PluginError: When the plugin answers with an error, or a frame is too large.
        :raises SessionGoneError: When the session refuses the connection, rejects the token, or was stopped.
        :raises RequestTimeoutError: When no response arrives in time; the request was interrupted or cancelled.
        :raises ConnectionDroppedError: When the connection breaks after sending.
        :raises ResponseMismatchError: When the response carries another request's ID.
        :raises TransportError: When the session cannot be reached for another reason.
        """
        wait = default_timeout() if timeout is None else timeout
        what = label or op
        request_id = str(uuid.uuid4())
        try:
            frame = encode_frame({**fields, "op": op, "token": self.address.token, "request_id": request_id})
        except FrameTooLargeError as e:
            raise PluginError(
                "RequestTooLarge", f"{e}. Send less in one request, for example fewer lines or a narrower selection."
            ) from e
        with self._lock:
            sock = self._connection_locked()
            try:
                sock.settimeout(wait)
                sock.sendall(frame)
                response = recv_frame(sock)
            except TimeoutError:
                self._close_locked()  # a late response would otherwise be read as the next request's
                outcome = send_interrupt(self.address, request_id)
                raise RequestTimeoutError(what, wait, outcome) from None
            except FrameTooLargeError as e:
                self._close_locked()
                raise PluginError(
                    "ResponseTooLarge", f"{e}. Ask for less, for example a narrower selection or fewer properties."
                ) from e
            except (OSError, ValueError) as e:
                self._close_locked()
                raise ConnectionDroppedError(
                    f'the connection to PyMOL session "{self.address.name}" dropped during {what} ({e}); '
                    "it may or may not have run."
                ) from e
            if response.get("request_id") != request_id:
                self._close_locked()
                raise ResponseMismatchError(
                    f'PyMOL session "{self.address.name}" answered a different request during {what}; '
                    "the connection was closed and the result is unknown."
                )
        if response.get("ok") is True:
            return Reply(response.get("value"), str(response.get("stdout") or ""))
        error_type, message, traceback_text = _error_fields(response)
        if error_type in GONE_ERROR_TYPES:
            self.close()
            raise SessionGoneError(self.address.name, f"{error_type}: {message}")
        raise PluginError(error_type, message, traceback_text, str(response.get("stdout") or ""))

    def call(
        self,
        fn: str,
        args: Sequence[Any] = (),
        kwargs: Mapping[str, Any] | None = None,
        timeout: float | None = None,
    ) -> Any:
        """Run one public ``cmd`` function in PyMOL.

        :returns: Its serialised return value.
        """
        return self.request("call", {"fn": fn, "args": list(args), "kwargs": dict(kwargs or {})}, timeout, fn).value

    def iterate(self, selection: str, properties: Sequence[str], state: int, timeout: float | None = None) -> Any:
        """Collect atom properties.

        :returns: One dict per atom.
        """
        fields = {"selection": selection, "properties": list(properties), "state": state}
        return self.request("iterate", fields, timeout).value

    def do(self, commands: str, timeout: float | None = None) -> Any:
        """Run PyMOL command-language text on the main thread.

        :returns: ``{"output", "warnings"}``.
        """
        return self.request("do", {"commands": commands}, slow_timeout() if timeout is None else timeout).value

    def run_code(self, code: str, return_expr: str | None, timeout: float | None = None) -> Reply:
        """Execute Python inside PyMOL on the main thread.

        :returns: The value of ``return_expr`` (None without one) and the captured output.
        """
        fields = {"code": code, "return_expr": return_expr or None}
        return self.request("exec", fields, slow_timeout() if timeout is None else timeout, "run")


class ClientPool:
    """One ``SessionClient`` per session, keyed by session ID."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._clients: dict[str, SessionClient] = {}

    def get(self, address: SessionAddress) -> SessionClient:
        """The client for ``address``, replacing one kept for an older address of the same session."""
        with self._lock:
            existing = self._clients.get(address.session_id)
            if existing is not None and existing.address == address:
                return existing
            if existing is not None:
                existing.close()
            created = SessionClient(address)
            self._clients[address.session_id] = created
            return created

    def discard(self, session_id: str) -> None:
        """Close and forget the client for a session that is gone."""
        with self._lock:
            existing = self._clients.pop(session_id, None)
        if existing is not None:
            existing.close()

    def close_all(self) -> None:
        """Close every client."""
        with self._lock:
            clients = list(self._clients.values())
            self._clients.clear()
        for each in clients:
            each.close()
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_client.py -v`
Expected: 25 passed.

- [ ] **Step 6: Run the whole suite, lint, format and type-check**

Run: `uv run pytest && uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: all tests pass; no findings.

- [ ] **Step 7: Commit**

```bash
git add src/pymol_hyperpowers/client.py tests/support/raw_server.py tests/unit/test_client.py
git commit -m "Add the server's session client with request IDs, timeouts and interrupt"
```

---
### Task 11: The server's registry listing

**Risk tier:** high — prunes durable records written by other processes; a wrong staleness verdict deletes a live session's file.

**Depends on:** Task 10

**Files:**
- Create: `src/pymol_hyperpowers/registry.py`
- Create: `tests/unit/test_registry.py`

**Interfaces:**
- Consumes: from `pymol_hyperpowers.plugin` (Task 3) `sessions_dir`, `read_entry`, `is_claim_file`, `registry_lock`, `remove_if_owned_locked`, `remove_old_claim_locked`, `RegistryEntry`, `PROTOCOL_VERSION` comes from `pymol_hyperpowers.protocol` (Task 1); from `pymol_hyperpowers.client` (Task 10) `SessionAddress`, `hello`, `HELLO_TIMEOUT_S`, `SessionGoneError`, `TransportError`, `PluginError`; fixtures `plugin_session`, `start_session`, `state_dir` (Task 9); `RawServer` (Task 10).
- Produces, in `pymol_hyperpowers.registry`: `MAX_PARALLEL_HELLOS = 16`, `@dataclass(frozen=True) LiveSession(address: SessionAddress, started_at: str, objects: list[str] | None, busy: bool, compatible: bool, incompatible_reason: str | None, pymol_version: str, plugin_version: str)` with properties `name` and `session_id`, `pid_running(pid: int) -> bool`, `incompatibility(protocol: object) -> str | None`, `read_entries(directory: Path) -> tuple[list[RegistryEntry], list[Path]]`, `confirm(entry: RegistryEntry, timeout: float) -> LiveSession | None` (None means stale), `prune(directory: Path, stale: Sequence[RegistryEntry], claims: Sequence[Path], now: float | None = None) -> None`, `started_key(started_at: str) -> datetime`, `list_sessions(directory: Path | None = None, timeout: float = HELLO_TIMEOUT_S) -> list[LiveSession]`.

The spec's "Listing and pruning (server side)" steps 1 to 6 and its protocol-mismatch paragraph are the contract. Two readings: a `hello` that fails without a refused connection or a rejected token (no reply in time, a reset, an unreadable reply) lists the session as busy and keeps its file, because the spec names only refused connections, rejected tokens, dead PIDs, unparsable records and mismatched session IDs as stale; and a session's protocol compatibility comes from its `hello` reply when there is one, otherwise from its record.

The registry imports the plugin module for its registry functions. That import has no side effects: `cmd` is None outside PyMOL and nothing starts (Task 9's tests check this).

**Mirror:** none: no existing listing code in either reference (agentic-pymol has one fixed port; MCPymol has no registry).

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_registry.py`:

```python
import json
import os
import socket
import subprocess
import sys
import time

from pymol_hyperpowers import plugin, registry
from support.raw_server import RawServer


def write_record(directory, name, **fields):
    plugin.ensure_sessions_dir(directory)
    record = {
        "name": name,
        "session_id": f"{name}-sid",
        "token": "token",
        "host": "127.0.0.1",
        "port": 9,
        "pid": os.getpid(),
        "started_at": "2026-11-20T10:00:00.000Z",
        "protocol": plugin.PROTOCOL_VERSION,
        "plugin_version": "0.1.0",
        "pymol_version": "3.1.9",
        **fields,
    }
    path = directory / f"{name}.json"
    path.write_text(json.dumps(record))
    return path


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def dead_pid():
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    return process.pid


def hello_reply(session_id, protocol=plugin.PROTOCOL_VERSION):
    def handler(request):
        value = {
            "session_id": session_id,
            "name": "Raw",
            "protocol": protocol,
            "plugin_version": "9.9.9",
            "pymol_version": "3.1.9",
            "started_at": "2026-11-20T10:00:00.000Z",
            "objects": [],
            "busy": False,
        }
        return {"ok": True, "value": value, "stdout": "", "request_id": request.get("request_id")}

    return handler


def names(sessions):
    return [session.name for session in sessions]


def test_a_missing_directory_lists_nothing(tmp_path):
    assert registry.list_sessions(tmp_path / "missing") == []


def test_a_live_session_is_listed_with_its_objects(plugin_session):
    [live] = registry.list_sessions()
    assert live.name == plugin_session.name
    assert live.session_id == plugin_session.session_id
    assert live.address.port == plugin_session.port
    assert live.objects == ["1ubq"]
    assert live.busy is False
    assert live.compatible is True
    assert live.incompatible_reason is None
    assert live.pymol_version == "3.1.9"
    assert live.plugin_version == plugin.PLUGIN_VERSION
    assert live.started_at == plugin_session.record["started_at"]


def test_sessions_are_listed_newest_first(start_session):
    started = []
    for _ in range(3):
        started.append(start_session())
        time.sleep(0.02)
    assert names(registry.list_sessions()) == [session.name for session in reversed(started)]


def test_a_dead_pid_is_pruned_without_a_hello(state_dir):
    with RawServer(hello_reply("Ghost-sid")) as server:
        path = write_record(state_dir / "sessions", "Ghost", pid=dead_pid(), port=server.port)
        assert registry.list_sessions() == []
    assert server.requests == []
    assert not path.exists()


def test_a_refused_connection_is_pruned(state_dir):
    path = write_record(state_dir / "sessions", "Pauling", port=free_port())
    assert registry.list_sessions() == []
    assert not path.exists()


def test_a_rejected_token_is_pruned_and_the_real_record_kept(plugin_session, state_dir):
    copy = write_record(
        state_dir / "sessions", "Copy", session_id=plugin_session.session_id, port=plugin_session.port, token="wrong"
    )
    assert names(registry.list_sessions()) == [plugin_session.name]
    assert not copy.exists()
    assert plugin_session.record_file.exists()


def test_a_session_id_that_differs_from_the_reply_is_pruned(plugin_session, state_dir):
    imposter = write_record(
        state_dir / "sessions", "Imposter", session_id="other", port=plugin_session.port, token=plugin_session.token
    )
    assert names(registry.list_sessions()) == [plugin_session.name]
    assert not imposter.exists()


def test_an_unparsable_file_is_pruned(state_dir):
    directory = state_dir / "sessions"
    plugin.ensure_sessions_dir(directory)
    junk = directory / "Perutz.json"
    junk.write_text("not json")
    assert registry.list_sessions() == []
    assert not junk.exists()


def test_a_record_replaced_between_reading_and_pruning_survives(state_dir):
    directory = state_dir / "sessions"
    path = write_record(directory, "Franklin", session_id="old", port=free_port())
    entries, _ = registry.read_entries(directory)
    write_record(directory, "Franklin", session_id="new")  # another session claimed the name meanwhile
    registry.prune(directory, entries, [])
    assert json.loads(path.read_text())["session_id"] == "new"


def test_an_unparsable_file_rewritten_before_pruning_survives(state_dir):
    directory = state_dir / "sessions"
    plugin.ensure_sessions_dir(directory)
    junk = directory / "Perutz.json"
    junk.write_text("junk")
    entries, _ = registry.read_entries(directory)
    junk.write_text("different junk")
    registry.prune(directory, entries, [])
    assert junk.exists()


def test_a_hello_timeout_on_a_running_pid_is_listed_busy_and_kept(state_dir):
    with socket.create_server(("127.0.0.1", 0)) as silent:  # connections wait in the backlog, unanswered
        path = write_record(state_dir / "sessions", "Hodgkin", port=silent.getsockname()[1])
        [live] = registry.list_sessions(timeout=0.3)
    assert live.name == "Hodgkin"
    assert live.busy is True
    assert live.objects is None
    assert live.compatible is True
    assert path.exists()


def test_an_incompatible_protocol_is_listed_with_a_reason_and_kept(state_dir):
    with RawServer(hello_reply("Yonath-sid", protocol=plugin.PROTOCOL_VERSION + 1)) as server:
        path = write_record(state_dir / "sessions", "Yonath", port=server.port)
        [live] = registry.list_sessions()
    assert live.compatible is False
    assert f"protocol {plugin.PROTOCOL_VERSION + 1}" in live.incompatible_reason
    assert "restart PyMOL" in live.incompatible_reason
    assert path.exists()


def test_old_claim_files_are_removed_and_young_ones_kept(state_dir):
    directory = state_dir / "sessions"
    plugin.ensure_sessions_dir(directory)
    old = directory / ".claim-old.tmp"
    young = directory / ".claim-young.tmp"
    old.write_text("")
    young.write_text("")
    long_ago = time.time() - 120
    os.utime(old, (long_ago, long_ago))
    registry.list_sessions()
    assert not old.exists()
    assert young.exists()


def test_hellos_run_concurrently(state_dir):
    with socket.create_server(("127.0.0.1", 0)) as first, socket.create_server(("127.0.0.1", 0)) as second:
        write_record(state_dir / "sessions", "Bragg", port=first.getsockname()[1])
        write_record(state_dir / "sessions", "Laue", port=second.getsockname()[1])
        started = time.monotonic()
        listed = registry.list_sessions(timeout=0.5)
        elapsed = time.monotonic() - started
    assert sorted(names(listed)) == ["Bragg", "Laue"]
    assert elapsed < 0.9


def test_pid_running():
    assert registry.pid_running(os.getpid())
    assert not registry.pid_running(dead_pid())
    assert not registry.pid_running(0)


def test_started_key_orders_unreadable_times_last():
    assert registry.started_key("2026-11-20T10:00:00.000Z") > registry.started_key("not a time")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_registry.py -v`
Expected: FAIL with `ImportError: cannot import name 'registry' from 'pymol_hyperpowers'`.

- [ ] **Step 3: Write `registry.py`**

Create `src/pymol_hyperpowers/registry.py`:

```python
"""Read, confirm, prune and sort the PyMOL sessions in the registry directory."""

from __future__ import annotations

import datetime as dt
import os
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from pymol_hyperpowers import plugin
from pymol_hyperpowers.client import (
    HELLO_TIMEOUT_S,
    PluginError,
    SessionAddress,
    SessionGoneError,
    TransportError,
    hello,
)
from pymol_hyperpowers.protocol import PROTOCOL_VERSION

MAX_PARALLEL_HELLOS = 16


@dataclass(frozen=True)
class LiveSession:
    """A session that answered its ``hello``, or is alive but too busy to answer."""

    address: SessionAddress
    started_at: str
    objects: list[str] | None  # None when busy
    busy: bool
    compatible: bool
    incompatible_reason: str | None
    pymol_version: str
    plugin_version: str

    @property
    def name(self) -> str:
        """The session's scientist name."""
        return self.address.name

    @property
    def session_id(self) -> str:
        """The session's ID."""
        return self.address.session_id


def pid_running(pid: int) -> bool:
    """True if a process with ``pid`` exists."""
    if pid <= 0:
        return False  # os.kill(0, ...) would signal this process group
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # it exists, under another user
    return True


def incompatibility(protocol: object) -> str | None:
    """Why a plugin speaking ``protocol`` cannot be used, or None when it can."""
    if protocol == PROTOCOL_VERSION:
        return None
    return (
        f"plugin speaks protocol {protocol}, this server speaks {PROTOCOL_VERSION}; "
        "restart PyMOL so it loads the installed plugin"
    )


def read_entries(directory: Path) -> tuple[list[plugin.RegistryEntry], list[Path]]:
    """Every ``*.json`` entry in ``directory``, and every claim's temporary file. No lock: records appear whole."""
    try:
        paths = sorted(directory.iterdir())
    except OSError:
        return [], []
    entries: list[plugin.RegistryEntry] = []
    claims: list[Path] = []
    for path in paths:
        if plugin.is_claim_file(path):
            claims.append(path)
        elif path.suffix == ".json":
            entry = plugin.read_entry(path)
            if entry is not None:
                entries.append(entry)
    return entries, claims


def confirm(entry: plugin.RegistryEntry, timeout: float) -> LiveSession | None:
    """Judge one entry.

    :returns: The live session, or None when the entry is stale: unparsable, its PID gone, its
        connection refused, its token rejected, or its reply naming another session ID.
    """
    record = entry.record
    if record is None or not pid_running(record["pid"]):
        return None
    address = SessionAddress.from_record(record)
    started_at = str(record["started_at"])
    try:
        reply = hello(address, timeout)
    except SessionGoneError:
        return None
    except (TransportError, PluginError):
        # Alive but not answering in time (a long ray trace, say): listed as busy, file kept.
        reason = incompatibility(record["protocol"])
        return LiveSession(
            address,
            started_at,
            objects=None,
            busy=True,
            compatible=reason is None,
            incompatible_reason=reason,
            pymol_version=str(record.get("pymol_version") or "unknown"),
            plugin_version=str(record.get("plugin_version") or "unknown"),
        )
    if reply.get("session_id") != record["session_id"]:
        return None
    reason = incompatibility(reply.get("protocol"))
    objects = reply.get("objects")
    names = [str(name) for name in objects] if isinstance(objects, list) else None
    return LiveSession(
        address,
        started_at,
        objects=names,
        busy=names is None or bool(reply.get("busy")),
        compatible=reason is None,
        incompatible_reason=reason,
        pymol_version=str(reply.get("pymol_version") or record.get("pymol_version") or "unknown"),
        plugin_version=str(reply.get("plugin_version") or record.get("plugin_version") or "unknown"),
    )


def prune(
    directory: Path, stale: Sequence[plugin.RegistryEntry], claims: Sequence[Path], now: float | None = None
) -> None:
    """Remove stale entries and old claim files, under one registry lock and the ownership rule.

    An entry is removed only if, under the lock, it still holds the session ID read earlier (or,
    unparsable, still has the same stat snapshot); a file replaced meanwhile survives.
    """
    if not stale and not claims:
        return
    moment = time.time() if now is None else now
    try:
        with plugin.registry_lock(directory):
            for entry in stale:
                if entry.record is not None:
                    plugin.remove_if_owned_locked(entry.path, session_id=entry.record["session_id"])
                else:
                    plugin.remove_if_owned_locked(entry.path, snapshot=entry.snapshot)
            for claim in claims:
                plugin.remove_old_claim_locked(claim, moment)
    except OSError:
        pass  # a registry this server cannot write still lists


def started_key(started_at: str) -> dt.datetime:
    """``started_at`` parsed for sorting; an unreadable time sorts as the oldest."""
    try:
        moment = dt.datetime.fromisoformat(started_at)
    except ValueError:
        return dt.datetime.min.replace(tzinfo=dt.UTC)
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=dt.UTC)


def list_sessions(directory: Path | None = None, timeout: float = HELLO_TIMEOUT_S) -> list[LiveSession]:
    """The live sessions, newest first, pruning stale entries on the way.

    :param directory: The sessions directory; defaults to ``plugin.sessions_dir()``.
    :param timeout: How long each ``hello`` waits. Hellos run concurrently.
    """
    where = plugin.sessions_dir() if directory is None else directory
    entries, claims = read_entries(where)
    verdicts: list[LiveSession | None] = []
    if entries:
        with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL_HELLOS, len(entries))) as pool:
            verdicts = list(pool.map(lambda entry: confirm(entry, timeout), entries))
    stale = [entry for entry, verdict in zip(entries, verdicts, strict=True) if verdict is None]
    prune(where, stale, claims)
    live = [verdict for verdict in verdicts if verdict is not None]
    return sorted(live, key=lambda session: started_key(session.started_at), reverse=True)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_registry.py -v`
Expected: 16 passed.

- [ ] **Step 5: Run the whole suite, lint, format and type-check**

Run: `uv run pytest && uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: all tests pass; no findings.

- [ ] **Step 6: Commit**

```bash
git add src/pymol_hyperpowers/registry.py tests/unit/test_registry.py
git commit -m "Add the server's registry listing with concurrent hellos and ownership-checked pruning"
```

---

### Task 12: The selected session and the ask-when-ambiguous rule

**Risk tier:** high — selection state shared by parallel tool calls under one lock; its rules decide which PyMOL an agent acts on.

**Depends on:** Task 11

**Files:**
- Create: `src/pymol_hyperpowers/selection.py`
- Create: `tests/unit/test_selection.py`

**Interfaces:**
- Consumes: `LiveSession`, `list_sessions` (Task 11); `SessionAddress` (Task 10).
- Produces, in `pymol_hyperpowers.selection`: `NO_SESSIONS: str`, `class SelectionError(Exception)`, `started_clock(started_at: str) -> str`, `describe(session: LiveSession) -> str`, `live_list(sessions: Sequence[LiveSession]) -> str`, `ambiguity_message(sessions: Sequence[LiveSession]) -> str`, `class Selection(lister: Callable[[], list[LiveSession]] = list_sessions)` with `selected: SessionAddress | None` (property), `sessions() -> list[LiveSession]`, `use(name: str) -> LiveSession`, `resolve() -> SessionAddress`, `lost(address: SessionAddress, detail: str) -> str`.

The spec's "Selection" subsection is the contract. Each tool call reads `resolve()` once when it starts and uses that address for the whole call (Task 13's `ToolContext.run`), so a concurrent `use_session` affects only later calls. A restarted PyMOL that claimed the same name has a new session ID: the selection still points at the old one, so the next call fails with the lost-session error instead of silently acting on the new PyMOL; after that, the usual rules apply.

**Mirror:** none: neither reference project selects among sessions.

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_selection.py`:

```python
import pytest

from pymol_hyperpowers.client import SessionAddress
from pymol_hyperpowers.registry import LiveSession
from pymol_hyperpowers.selection import (
    NO_SESSIONS,
    Selection,
    SelectionError,
    ambiguity_message,
    describe,
    started_clock,
)

REASON = "plugin speaks protocol 2, this server speaks 1; restart PyMOL so it loads the installed plugin"


def live(
    name, session_id=None, *, compatible=True, objects=("1ubq",), busy=False, started_at="2026-11-20T10:42:07.512Z"
):
    address = SessionAddress(name, session_id or f"{name}-sid", "127.0.0.1", 1000, "token")
    return LiveSession(
        address,
        started_at,
        None if objects is None else list(objects),
        busy,
        compatible,
        None if compatible else REASON,
        "3.1.9",
        "0.1.0",
    )


class Lister:
    def __init__(self, *sessions):
        self.sessions = list(sessions)

    def __call__(self):
        return list(self.sessions)


def test_with_no_sessions_the_error_says_how_to_start_one():
    with pytest.raises(SelectionError) as caught:
        Selection(Lister()).resolve()
    assert str(caught.value) == NO_SESSIONS
    assert "mcp_start" in NO_SESSIONS
    assert "install-plugin" in NO_SESSIONS


def test_one_compatible_session_is_selected_automatically_and_kept():
    lister = Lister(live("Franklin"))
    selection = Selection(lister)
    assert selection.resolve().name == "Franklin"
    lister.sessions.append(live("Pauling"))
    assert selection.resolve().name == "Franklin"
    assert selection.selected.name == "Franklin"


def test_one_incompatible_session_is_an_error_and_nothing_is_selected():
    selection = Selection(Lister(live("Franklin", compatible=False)))
    with pytest.raises(SelectionError, match="restart PyMOL"):
        selection.resolve()
    assert selection.selected is None


def test_two_sessions_and_no_selection_ask_which_one():
    franklin = live("Franklin")
    pauling = live("Pauling", objects=(), compatible=False, started_at="2026-11-20T09:15:00.000Z")
    with pytest.raises(SelectionError) as caught:
        Selection(Lister(franklin, pauling)).resolve()
    assert str(caught.value) == (
        "2 PyMOL sessions are open and none is selected. Call use_session with one of: "
        f"Franklin (started {started_clock(franklin.started_at)}, objects: 1ubq), "
        f"Pauling (started {started_clock(pauling.started_at)}, no objects; incompatible: {REASON}). "
        "Ask the user if it is unclear which one they mean."
    )
    assert str(caught.value) == ambiguity_message([franklin, pauling])


def test_a_busy_session_is_described_as_busy():
    assert "busy" in describe(live("Franklin", objects=None, busy=True))


def test_use_session_matches_names_ignoring_case():
    selection = Selection(Lister(live("Franklin"), live("Pauling")))
    assert selection.use("pAULING").name == "Pauling"
    assert selection.resolve().name == "Pauling"


def test_use_session_with_an_unknown_name_lists_the_sessions_and_keeps_the_selection():
    selection = Selection(Lister(live("Franklin"), live("Pauling")))
    selection.use("Franklin")
    with pytest.raises(SelectionError) as caught:
        selection.use("Hodgkin")
    assert 'No live PyMOL session is named "Hodgkin"' in str(caught.value)
    assert "Franklin (started" in str(caught.value)
    assert selection.selected.name == "Franklin"


def test_use_session_on_an_incompatible_session_gives_its_reason_and_keeps_the_selection():
    selection = Selection(Lister(live("Franklin"), live("Pauling", compatible=False)))
    selection.use("Franklin")
    with pytest.raises(SelectionError, match="restart PyMOL"):
        selection.use("Pauling")
    assert selection.selected.name == "Franklin"


def test_a_lost_session_clears_the_selection_and_lists_the_live_ones():
    lister = Lister(live("Franklin"), live("Pauling"))
    selection = Selection(lister)
    address = selection.use("Franklin").address
    lister.sessions = [live("Pauling")]
    text = selection.lost(address, 'PyMOL session "Franklin" is gone (connection refused).')
    assert text.startswith('PyMOL session "Franklin" is gone (connection refused).')
    assert "Pauling (started" in text
    assert "use_session" in text
    assert selection.selected is None


def test_losing_a_session_that_is_not_selected_keeps_the_selection():
    selection = Selection(Lister(live("Franklin"), live("Pauling")))
    selection.use("Franklin")
    selection.lost(live("Pauling").address, "gone")
    assert selection.selected.name == "Franklin"


def test_a_restarted_session_with_the_same_name_does_not_inherit_the_selection():
    lister = Lister(live("Franklin", "old-sid"))
    selection = Selection(lister)
    old = selection.resolve()
    lister.sessions = [live("Franklin", "new-sid")]
    assert selection.resolve().session_id == "old-sid"  # the next call goes to the old one and fails
    selection.lost(old, "gone")
    assert selection.resolve().session_id == "new-sid"


def test_use_session_during_a_call_leaves_that_calls_address_alone():
    selection = Selection(Lister(live("Franklin"), live("Pauling")))
    selection.use("Franklin")
    in_flight = selection.resolve()
    selection.use("Pauling")
    assert in_flight.name == "Franklin"
    assert selection.resolve().name == "Pauling"


def test_use_session_while_a_call_lists_sessions_leaves_that_calls_session_alone():
    franklin, pauling = live("Franklin"), live("Pauling")
    listings = []

    def lister():
        listings.append(1)
        if len(listings) == 1:
            # The call's listing sees only Franklin; meanwhile another call selects Pauling, just started.
            selection.use("Pauling")
            return [franklin]
        return [pauling, franklin]

    selection = Selection(lister)
    assert selection.resolve() == franklin.address
    assert selection.selected == pauling.address
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_selection.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'pymol_hyperpowers.selection'`.

- [ ] **Step 3: Write `selection.py`**

Create `src/pymol_hyperpowers/selection.py`:

```python
"""The session this server process works with, and the ask-when-ambiguous rule."""

from __future__ import annotations

import datetime as dt
import threading
from collections.abc import Callable, Sequence

from pymol_hyperpowers.client import SessionAddress
from pymol_hyperpowers.registry import LiveSession, list_sessions

NO_SESSIONS = (
    "No PyMOL session is running the pymol-hyperpowers plugin. In PyMOL, run mcp_start; or run "
    "`pymol-hyperpowers install-plugin` once and restart PyMOL."
)


class SelectionError(Exception):
    """No session can be used for this call; the message says what to do."""


def started_clock(started_at: str) -> str:
    """``started_at`` as local ``HH:MM``."""
    try:
        return dt.datetime.fromisoformat(started_at).astimezone().strftime("%H:%M")
    except ValueError:
        return "unknown time"


def describe(session: LiveSession) -> str:
    """One session as error messages list it, such as ``Franklin (started 10:42, objects: 1ubq)``."""
    if session.busy:
        contents = "busy"
    elif session.objects:
        contents = "objects: " + ", ".join(session.objects)
    else:
        contents = "no objects"
    extra = "" if session.compatible else f"; incompatible: {session.incompatible_reason}"
    return f"{session.name} (started {started_clock(session.started_at)}, {contents}{extra})"


def live_list(sessions: Sequence[LiveSession]) -> str:
    """A sentence listing ``sessions``."""
    if not sessions:
        return "No PyMOL session is running the plugin now."
    return "Live sessions: " + ", ".join(describe(session) for session in sessions) + "."


def ambiguity_message(sessions: Sequence[LiveSession]) -> str:
    """The error for several open sessions and no selection."""
    return (
        f"{len(sessions)} PyMOL sessions are open and none is selected. Call use_session with one of: "
        + ", ".join(describe(session) for session in sessions)
        + ". Ask the user if it is unclear which one they mean."
    )


class Selection:
    """At most one selected session per server process, kept by address (and so by session ID)."""

    def __init__(self, lister: Callable[[], list[LiveSession]] = list_sessions) -> None:
        self._lister = lister
        self._lock = threading.Lock()
        self._selected: SessionAddress | None = None

    @property
    def selected(self) -> SessionAddress | None:
        """The selected session's address, or None."""
        with self._lock:
            return self._selected

    def sessions(self) -> list[LiveSession]:
        """The live sessions, newest first."""
        return self._lister()

    def use(self, name: str) -> LiveSession:
        """Select the live session named ``name``, ignoring case.

        :raises SelectionError: When no live session has that name, or it speaks another
            protocol; the selection is left unchanged.
        """
        sessions = self._lister()
        wanted = name.strip().casefold()
        matches = [session for session in sessions if session.name.casefold() == wanted]
        if not matches:
            raise SelectionError(f'No live PyMOL session is named "{name}". {live_list(sessions)}')
        session = matches[0]
        if not session.compatible:
            raise SelectionError(f'PyMOL session "{session.name}" cannot be used: {session.incompatible_reason}.')
        with self._lock:
            self._selected = session.address
        return session

    def resolve(self) -> SessionAddress:
        """The session a tool call works with: the selection, else the only live session.

        The only live session becomes the selection unless another call selected one while this
        call was listing; this call still uses the session it listed.

        :raises SelectionError: With no live session, one incompatible session, or several and none selected.
        """
        with self._lock:
            if self._selected is not None:
                return self._selected
        sessions = self._lister()
        if not sessions:
            raise SelectionError(NO_SESSIONS)
        if len(sessions) > 1:
            raise SelectionError(ambiguity_message(sessions))
        only = sessions[0]
        if not only.compatible:
            raise SelectionError(f'The only PyMOL session, "{only.name}", cannot be used: {only.incompatible_reason}.')
        with self._lock:
            if self._selected is None:
                self._selected = only.address
        return only.address

    def lost(self, address: SessionAddress, detail: str) -> str:
        """Clear the selection if it still points at ``address``.

        :param detail: What happened, such as the ``SessionGoneError`` message.
        :returns: The error text: ``detail``, the live sessions, and what to do next.
        """
        with self._lock:
            if self._selected is not None and self._selected.session_id == address.session_id:
                self._selected = None
        return f"{detail} {live_list(self._lister())} Call use_session to pick another, or ask the user."
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_selection.py -v`
Expected: 13 passed.

- [ ] **Step 5: Run the whole suite, lint, format and type-check**

Run: `uv run pytest && uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: all tests pass; no findings.

- [ ] **Step 6: Commit**

```bash
git add src/pymol_hyperpowers/selection.py tests/unit/test_selection.py
git commit -m "Add the per-process session selection and the ask-when-ambiguous rule"
```

---
### Task 13: Result types, the MCP app, and the session and escape-hatch tools

**Risk tier:** high — publishes the `run` tool, which executes arbitrary Python in PyMOL, and the error translation every tool goes through.

**Depends on:** Task 12

**Files:**
- Create: `src/pymol_hyperpowers/types.py`
- Create: `src/pymol_hyperpowers/app.py`
- Create: `src/pymol_hyperpowers/tools/__init__.py`
- Create: `src/pymol_hyperpowers/tools/session.py`
- Create: `src/pymol_hyperpowers/tools/escape.py`
- Create: `tests/support/mcp_client.py`
- Create: `tests/unit/test_tools_session.py`

**Interfaces:**
- Consumes: `Selection`, `SelectionError` (Task 12); `LiveSession` (Task 11); `ClientPool`, `SessionClient`, `SessionAddress`, `PluginError`, `SessionGoneError`, `TransportError`, `ConnectionDroppedError` (Task 10); `pymol_hyperpowers.__version__` (Task 1); fixtures `state_dir`, `plugin_session`, `start_session` (Task 9).
- Produces, in `pymol_hyperpowers.types`: frozen dataclasses `SessionInfo`, `Status`, `DoResult`, `RunResult`, `Extent`, `Atom`, `Model`, `AlignResult`, `CEAlignResult` with exactly the spec's "Result types" fields (Tasks 14 and 15 use the rest).
- Produces, in `pymol_hyperpowers.app`: `INSTRUCTIONS: str`, `surface_plugin_error(error: PluginError) -> str`, `class ToolContext(selection: Selection | None = None, pool: ClientPool | None = None)` with `selection`, `pool` and `run[T](action: Callable[[SessionClient], T]) -> T`, `build_server(context: ToolContext | None = None) -> MCPServer[Any]`.
- Produces, in `pymol_hyperpowers.tools.session`: `session_info(session: LiveSession, selected: SessionAddress | None) -> SessionInfo`, `names(value: Iterable[object] | None) -> list[str]`, `register(server, ctx) -> None` (tools `list_sessions`, `use_session`, `status`). In `pymol_hyperpowers.tools.escape`: `register(server, ctx) -> None` (tools `do`, `run`). Every later tool module has the same `register(server: MCPServer[Any], ctx: ToolContext) -> None` shape, and `build_server` calls each one.
- Produces, in `tests/support/mcp_client.py`: `call_tool(server, name, arguments=None)` (the SDK's result), `tool_value(server, name, arguments=None)` (asserts success; unwraps `{"result": v}`), `tool_error(server, name, arguments=None) -> str` (asserts failure; the error text), `error_text(result) -> str`, `list_tools(server) -> list`, `instructions(server) -> str | None`.

`ToolContext.run` is how every tool reaches PyMOL: it reads the selection once (`Selection.resolve`), gets that session's client, runs the tool's action, and turns each failure into a `ToolError`: a lost session clears the selection and lists the live ones; a plugin error becomes "type: message", then PyMOL's output, then the traceback (agentic-pymol's `surface_pymol_error`); a timeout or dropped connection keeps the client's message. The spec's "Tools" intro, the rows for `list_sessions`, `use_session`, `status`, `do` and `run`, "Result types", the server-instructions paragraph and "Error handling" are the contract.

The tool modules import `ToolContext` only for type checking, so `app.py` can import them at the top without an import cycle.

**Mirror:** agentic-pymol `src/agentic_pymol/app.py:31-57` (`surface_pymol_error`), `src/agentic_pymol/tools/session.py:1-80` (`status`, `do`, `run`), `src/agentic_pymol/types.py:1-80`; endnote-hyperpowers `src/endnote_hyperpowers/server.py:98-105` (`MCPServer[Any]` built in a function with instructions and version).

- [ ] **Step 1: Write the MCP test client**

Create `tests/support/mcp_client.py`:

```python
"""Call an MCP server's tools in-process through the SDK's client, as an agent's client would."""

from __future__ import annotations

from typing import Any

import anyio
from mcp import Client


async def _call(server: Any, name: str, arguments: dict[str, Any]) -> Any:
    async with Client(server) as client:
        return await client.call_tool(name, arguments)


def call_tool(server: Any, name: str, arguments: dict[str, Any] | None = None) -> Any:
    """Call one tool; returns the SDK's result object."""
    return anyio.run(_call, server, name, arguments or {})


def error_text(result: Any) -> str:
    """The text content of a tool result."""
    return "\n".join(item.text for item in result.content if item.type == "text")


def tool_value(server: Any, name: str, arguments: dict[str, Any] | None = None) -> Any:
    """Call a tool that must succeed; returns its structured value, with ``{"result": v}`` unwrapped."""
    result = call_tool(server, name, arguments)
    assert not result.is_error, error_text(result)
    content = result.structured_content
    if isinstance(content, dict) and set(content) == {"result"}:
        return content["result"]
    return content


def tool_error(server: Any, name: str, arguments: dict[str, Any] | None = None) -> str:
    """Call a tool that must fail; returns its error text."""
    result = call_tool(server, name, arguments)
    assert result.is_error, result.structured_content
    return error_text(result)


def list_tools(server: Any) -> list[Any]:
    """The server's tool definitions."""

    async def fetch() -> list[Any]:
        async with Client(server) as client:
            return list((await client.list_tools()).tools)

    return anyio.run(fetch)


def instructions(server: Any) -> str | None:
    """The instructions the server sends when a client connects."""

    async def fetch() -> str | None:
        async with Client(server) as client:
            return client.instructions

    return anyio.run(fetch)
```

- [ ] **Step 2: Write the failing tests**

Create `tests/unit/test_tools_session.py`:

```python
import threading

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from pymol_hyperpowers import app, plugin
from pymol_hyperpowers.client import ConnectionDroppedError, PluginError
from support.mcp_client import instructions, list_tools, tool_error, tool_value


@pytest.fixture
def context(state_dir):
    context = app.ToolContext()
    yield context
    context.pool.close_all()


@pytest.fixture
def server(context):
    return app.build_server(context)


def test_the_session_and_escape_tools_are_registered(server):
    assert {"list_sessions", "use_session", "status", "do", "run"} <= {tool.name for tool in list_tools(server)}


def test_the_instructions_give_the_session_and_tool_rules(server):
    text = instructions(server)
    for phrase in ("list_sessions", "use_session", "dedicated tool", " do ", " run", "warnings", "Ask the user"):
        assert phrase in text


def test_with_no_sessions_tools_say_how_to_start_one(server):
    assert "mcp_start" in tool_error(server, "status")
    assert tool_value(server, "list_sessions") == []


def test_list_sessions_reports_each_session_and_which_one_is_selected(server, plugin_session):
    [info] = tool_value(server, "list_sessions")
    assert info == {
        "name": plugin_session.name,
        "started_at": plugin_session.record["started_at"],
        "objects": ["1ubq"],
        "busy": False,
        "compatible": True,
        "incompatible_reason": None,
        "pymol_version": "3.1.9",
        "plugin_version": plugin.PLUGIN_VERSION,
        "selected": False,
    }
    chosen = tool_value(server, "use_session", {"name": plugin_session.name.upper()})
    assert chosen["selected"] is True
    assert tool_value(server, "list_sessions")[0]["selected"] is True


def test_use_session_with_an_unknown_name_is_an_error(server, plugin_session):
    assert 'No live PyMOL session is named "Nobody"' in tool_error(server, "use_session", {"name": "Nobody"})


def test_status_selects_the_only_session(server, plugin_session):
    assert tool_value(server, "status") == {
        "session": plugin_session.name,
        "objects": ["1ubq"],
        "selections": ["sele"],
        "frame": 1,
        "state": 1,
    }


def test_with_two_sessions_tools_ask_which_one(server, start_session):
    start_session()
    start_session()
    assert "2 PyMOL sessions are open and none is selected" in tool_error(server, "status")


def test_a_lost_session_clears_the_selection_and_is_named(server, context, start_session):
    first = start_session()
    second = start_session()
    tool_value(server, "use_session", {"name": first.name})
    first.stop()
    text = tool_error(server, "status")
    assert f'PyMOL session "{first.name}" is gone' in text
    assert f"{second.name} (started" in text
    assert context.selection.selected is None


def test_do_returns_output_and_warnings(server, plugin_session):
    value = tool_value(server, "do", {"command": "fragment ala\nwarn chain Z"})
    assert value["output"].startswith("ran fragment ala\n")
    assert value["warnings"] == ["Selector-Warning: nothing matched 'chain Z' ( chain Z )<--"]


def test_a_rejected_do_line_is_a_tool_error_with_pymols_output(server, plugin_session, fake_cmd):
    text = tool_error(server, "do", {"command": "fragment ala\nbad command\ncolor red"})
    assert "PyMOLCommandError: PyMOL rejected line 2 of 3: bad command" in text
    assert "--- PyMOL output ---" in text
    assert "ran fragment ala" in text
    assert fake_cmd.ran == ["fragment ala"]


def test_run_returns_output_and_value(server, plugin_session):
    assert tool_value(server, "run", {"code": "print('hi')\nx = 2", "return_expr": "x + 1"}) == {
        "stdout": "hi\n",
        "value": 3,
    }


def test_a_failing_run_is_a_tool_error_with_the_traceback(server, plugin_session):
    text = tool_error(server, "run", {"code": "raise ValueError('bad value')"})
    assert "ValueError: bad value" in text
    assert "--- traceback ---" in text


def test_surface_plugin_error_gives_type_and_message_then_output_then_traceback():
    error = PluginError("PyMOLCommandError", "rejected", "Traceback (most recent call last): ...", "printed\n")
    assert app.surface_plugin_error(error) == (
        "PyMOLCommandError: rejected\n\n--- PyMOL output ---\nprinted\n\n"
        "--- traceback ---\nTraceback (most recent call last): ..."
    )
    assert app.surface_plugin_error(PluginError("CmdException", "no")) == "CmdException: no"


def test_a_call_keeps_its_session_when_use_session_runs_meanwhile(context, start_session):
    first = start_session()
    second = start_session()
    context.selection.use(first.name)
    entered = threading.Event()
    release = threading.Event()
    seen = {}

    def action(session_client):
        entered.set()
        release.wait(5)
        seen["name"] = session_client.address.name

    thread = threading.Thread(target=context.run, args=(action,))
    thread.start()
    assert entered.wait(5)
    context.selection.use(second.name)
    release.set()
    thread.join(5)
    assert seen["name"] == first.name
    assert context.selection.selected.name == second.name


def test_transport_failures_become_tool_errors_with_the_clients_text(context, plugin_session):
    def action(_session_client):
        raise ConnectionDroppedError("the connection dropped during alter; it may or may not have run.")

    with pytest.raises(ToolError, match="may or may not have run"):
        context.run(action)
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_tools_session.py -v`
Expected: FAIL with `ImportError: cannot import name 'app' from 'pymol_hyperpowers'`.

- [ ] **Step 4: Write the result types**

Create `src/pymol_hyperpowers/types.py`:

```python
"""Result types for the typed tools.

Each tool publishes an output schema derived from its return annotation. Frozen, without
slots: in mcp 2.3 slotted dataclasses break output-schema generation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SessionInfo:
    """One PyMOL session as ``list_sessions`` and ``use_session`` report it."""

    name: str
    started_at: str  # ISO 8601 UTC
    objects: list[str] | None  # None when the session is busy
    busy: bool
    compatible: bool
    incompatible_reason: str | None
    pymol_version: str
    plugin_version: str
    selected: bool


@dataclass(frozen=True)
class Status:
    """A snapshot of the selected session."""

    session: str
    objects: list[str]
    selections: list[str]
    frame: int
    state: int


@dataclass(frozen=True)
class DoResult:
    """What ``do`` printed, and the warning lines in it."""

    output: str
    warnings: list[str]


@dataclass(frozen=True)
class RunResult:
    """What ``run`` printed, and the value of its return expression."""

    stdout: str
    value: Any


@dataclass(frozen=True)
class Extent:
    """The corners of a selection's bounding box."""

    min: list[float]
    max: list[float]


@dataclass(frozen=True)
class Atom:
    """One atom of a ``Model``. Every field may be missing from what PyMOL sends, so all default to None."""

    name: str | None = None
    resn: str | None = None
    resi: str | None = None
    chain: str | None = None
    segi: str | None = None
    elem: str | None = None
    ss: str | None = None
    b: float | None = None
    q: float | None = None
    vdw: float | None = None
    partial_charge: float | None = None
    formal_charge: int | None = None
    index: int | None = None
    id: int | None = None
    coord: list[float] | None = None


@dataclass(frozen=True)
class Model:
    """The atoms of a selection."""

    atoms: list[Atom]
    n_atoms: int


@dataclass(frozen=True)
class AlignResult:
    """``align`` or ``super``'s seven return values, named."""

    rmsd_refined: float
    n_atoms_refined: int
    n_cycles: int
    rmsd_initial: float
    n_atoms_initial: int
    raw_score: float
    n_residues_aligned: int


@dataclass(frozen=True)
class CEAlignResult:
    """``cealign``'s result, with PyMOL's own key names."""

    RMSD: float
    alignment_length: int
    rotation_matrix: list[float]
```

- [ ] **Step 5: Write the app and the two tool modules**

Create `src/pymol_hyperpowers/tools/__init__.py`:

```python
"""MCP tools, one module per group; each module's ``register(server, ctx)`` adds its tools."""
```

Create `src/pymol_hyperpowers/app.py`:

```python
"""The MCP server: its instructions, the tool context, and plugin errors as tool errors."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from pymol_hyperpowers import __version__
from pymol_hyperpowers.client import ClientPool, PluginError, SessionClient, SessionGoneError, TransportError
from pymol_hyperpowers.selection import Selection, SelectionError
from pymol_hyperpowers.tools import escape, session

INSTRUCTIONS = """\
pymol-hyperpowers controls the PyMOL sessions open on this computer. Each session runs the \
pymol-hyperpowers plugin and is named after a scientist, such as Franklin or Pauling.

Choosing a session: with one session open, tools use it. With several open, tools ask you to \
choose: call list_sessions (newest first, with each session's objects) and select one with \
use_session. Ask the user when it is unclear which PyMOL they mean.

Choosing a tool: prefer a dedicated tool, which returns typed data. Use do for anything else in \
PyMOL's command language, including display, colouring, labels, settings, scenes and movies. Use \
run, which executes arbitrary Python inside PyMOL, only when neither works.

Reading results: do stops at the first line PyMOL rejects and names it. Read the warnings do \
returns: PyMOL reports a selection that matched nothing as a warning, not an error.
"""


def surface_plugin_error(error: PluginError) -> str:
    """A plugin error as tool-error text: type and message, then PyMOL's output, then the traceback."""
    parts = [f"{error.error_type}: {error.message}"]
    if error.stdout.strip():
        parts.append(f"--- PyMOL output ---\n{error.stdout.rstrip()}")
    if error.traceback_text.strip():
        parts.append(f"--- traceback ---\n{error.traceback_text.rstrip()}")
    return "\n\n".join(parts)


class ToolContext:
    """What every tool works through: the session selection and one client per session."""

    def __init__(self, selection: Selection | None = None, pool: ClientPool | None = None) -> None:
        self.selection = selection if selection is not None else Selection()
        self.pool = pool if pool is not None else ClientPool()

    def run[T](self, action: Callable[[SessionClient], T]) -> T:
        """Run ``action`` against the session this call works with, read once when the call starts.

        :raises ToolError: For every failure, with text the agent can act on.
        """
        try:
            address = self.selection.resolve()
        except SelectionError as e:
            raise ToolError(str(e)) from e
        client = self.pool.get(address)
        try:
            return action(client)
        except SessionGoneError as e:
            self.pool.discard(address.session_id)
            raise ToolError(self.selection.lost(address, str(e))) from e
        except PluginError as e:
            raise ToolError(surface_plugin_error(e)) from e
        except TransportError as e:
            raise ToolError(str(e)) from e


def build_server(context: ToolContext | None = None) -> MCPServer[Any]:
    """Register every tool on a new server, not yet running.

    :param context: Defaults to a new ``ToolContext`` reading the registry this process sees.
    """
    ctx = context if context is not None else ToolContext()
    server: MCPServer[Any] = MCPServer("pymol", instructions=INSTRUCTIONS, version=__version__)
    for register in (session.register, escape.register):
        register(server, ctx)
    return server
```

Create `src/pymol_hyperpowers/tools/session.py`:

```python
"""Session tools: list_sessions, use_session and status."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from pymol_hyperpowers.client import SessionAddress, SessionClient
from pymol_hyperpowers.registry import LiveSession
from pymol_hyperpowers.selection import SelectionError
from pymol_hyperpowers.types import SessionInfo, Status

if TYPE_CHECKING:
    from pymol_hyperpowers.app import ToolContext


def session_info(session: LiveSession, selected: SessionAddress | None) -> SessionInfo:
    """A live session as the session tools report it."""
    return SessionInfo(
        name=session.name,
        started_at=session.started_at,
        objects=session.objects,
        busy=session.busy,
        compatible=session.compatible,
        incompatible_reason=session.incompatible_reason,
        pymol_version=session.pymol_version,
        plugin_version=session.plugin_version,
        selected=selected is not None and selected.session_id == session.session_id,
    )


def names(value: Iterable[object] | None) -> list[str]:
    """PyMOL names from a call's value; PyMOL answers None where there are none."""
    return [str(name) for name in value or []]


def register(server: MCPServer[Any], ctx: ToolContext) -> None:
    """Add the session tools to ``server``."""

    @server.tool()
    def list_sessions() -> list[SessionInfo]:
        """List the PyMOL sessions running the plugin, newest first, with each session's loaded objects.

        Call it when it is unclear which PyMOL the user means, then select one with use_session.
        A session marked incompatible runs another plugin version and cannot be selected until
        PyMOL is restarted.
        """
        selected = ctx.selection.selected
        return [session_info(each, selected) for each in ctx.selection.sessions()]

    @server.tool()
    def use_session(name: str) -> SessionInfo:
        """Select the PyMOL session that later tool calls in this conversation use.

        :param name: The session's name from list_sessions; case does not matter.
        """
        try:
            chosen = ctx.selection.use(name)
        except SelectionError as e:
            raise ToolError(str(e)) from e
        return session_info(chosen, chosen.address)

    @server.tool()
    def status() -> Status:
        """Snapshot of the selected PyMOL session: its name, objects, named selections, frame and state."""

        def read(client: SessionClient) -> Status:
            return Status(
                session=client.address.name,
                objects=names(client.call("get_object_list", ["all"])),
                selections=names(client.call("get_names", ["selections"])),
                frame=int(client.call("get_frame")),
                state=int(client.call("get_state")),
            )

        return ctx.run(read)
```

Create `src/pymol_hyperpowers/tools/escape.py`:

```python
"""Escape hatches: do (PyMOL's command language) and run (Python inside PyMOL)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from mcp.server.mcpserver import MCPServer

from pymol_hyperpowers.types import DoResult, RunResult

if TYPE_CHECKING:
    from pymol_hyperpowers.app import ToolContext


def register(server: MCPServer[Any], ctx: ToolContext) -> None:
    """Add ``do`` and ``run`` to ``server``."""

    @server.tool()
    def do(command: str) -> DoResult:
        """Run PyMOL command-language text in the selected session, one command per line.

        The route for display, colouring, labels, settings, scenes and movies, and for any PyMOL
        command without a dedicated tool; prefer a dedicated tool when one fits. Lines run in
        order on PyMOL's main thread. The first line PyMOL rejects stops the rest, and the error
        names it. Within a line, ';' separates commands, except after commands that take the
        rest of the line (alter, iterate, label).

        Read warnings: PyMOL reports a selection that matched nothing as a warning, not an error.

        :param command: One or more PyMOL commands, one per line.
        """
        value = ctx.run(lambda client: client.do(command))
        return DoResult(output=str(value.get("output", "")), warnings=[str(w) for w in value.get("warnings", [])])

    @server.tool()
    def run(code: str, return_expr: str = "") -> RunResult:
        """Last resort: execute arbitrary Python inside PyMOL, on its main thread.

        Use it only when neither a dedicated tool nor do works, for example for Python control
        flow or numpy. cmd, pymol and, when installed, np are predefined. It is unsandboxed:
        anything Python can do inside PyMOL's process, it can do.

        :param code: Python statements.
        :param return_expr: An expression evaluated after code; its value is returned.
        """
        reply = ctx.run(lambda client: client.run_code(code, return_expr))
        return RunResult(stdout=reply.stdout, value=reply.value)
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_tools_session.py -v`
Expected: 15 passed.

- [ ] **Step 7: Run the whole suite, lint, format and type-check**

Run: `uv run pytest && uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: all tests pass; no findings.

- [ ] **Step 8: Commit**

```bash
git add src/pymol_hyperpowers/types.py src/pymol_hyperpowers/app.py src/pymol_hyperpowers/tools tests/support/mcp_client.py tests/unit/test_tools_session.py
git commit -m "Add the MCP app with the session and escape-hatch tools"
```

---
### Task 14: Query, geometry, alignment and view tools

**Risk tier:** standard — 21 thin tools over `ToolContext.run`, each converting the plugin's value into the spec's type; every tool has a test that checks both its result and the PyMOL call it made.

**Depends on:** Task 13

**Files:**
- Create: `src/pymol_hyperpowers/tools/query.py`
- Create: `src/pymol_hyperpowers/tools/geometry.py`
- Create: `src/pymol_hyperpowers/tools/align.py`
- Create: `src/pymol_hyperpowers/tools/view.py`
- Modify: `src/pymol_hyperpowers/app.py` (the tools import and the `register` tuple in `build_server`)
- Create: `tests/unit/test_tools_typed.py`

**Interfaces:**
- Consumes: `ToolContext`, `build_server` (Task 13); `names` (Task 13, `tools/session.py`); `Atom`, `Extent`, `Model`, `AlignResult`, `CEAlignResult` (Task 13); fake PyMOL methods `iterate_state`, `alter`, `get_model`, `get_fastastr`, `get_coords`, `get_chains`, `get_names`, `get_object_list`, `count_atoms`, `count_states`, `get_extent`, `select`, `get_distance`, `get_angle`, `get_dihedral`, `get_area`, `align`, `super`, `cealign`, `rms`, `rms_cur`, `get_view`, `set_view` (Task 4).
- Produces: `pymol_hyperpowers.tools.query` (`ATOM_FIELDS: frozenset[str]`, `INT_ATOM_FIELDS: frozenset[str]`, `FLOAT_ATOM_FIELDS: frozenset[str]`, `coords(value: object) -> list[list[float]]`, `atom(raw: dict[str, Any]) -> Atom`, `model(value: object) -> Model`, `register`), `pymol_hyperpowers.tools.geometry` (`register`), `pymol_hyperpowers.tools.align` (`register`), `pymol_hyperpowers.tools.view` (`VIEW_LENGTH = 18`, `register`). After this task `build_server` registers 26 tools.

The spec's tool-table rows for the Query, Geometry, Alignment and View groups are the contract: parameters, defaults, result types and the PyMOL call each makes. The descriptions say what each tool does and never recommend a scientific choice: `align` describes its two methods without saying when to use which, and `get_area` says that PyMOL's `dot_solvent` and `dot_density` settings decide what it measures and that the agent sets them through `do`.

**Mirror:** agentic-pymol `src/agentic_pymol/tools/query.py:10-121`, `tools/data.py:10-66`, `tools/align.py:10-69` (the same tools, their kwargs and their result conversions).

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_tools_typed.py`:

```python
import pytest

from pymol_hyperpowers import app
from support.mcp_client import list_tools, tool_error, tool_value

TYPED_TOOLS = {
    "iterate", "alter", "get_model", "get_fastastr", "get_coords", "get_chains", "get_names",
    "get_object_list", "count_atoms", "count_states", "get_extent", "select",
    "get_distance", "get_angle", "get_dihedral", "get_area",
    "align", "cealign", "rms",
    "get_view", "set_view",
}  # fmt: skip


@pytest.fixture
def server(state_dir, plugin_session):
    context = app.ToolContext()
    yield app.build_server(context)
    context.pool.close_all()


def last_call(fake_cmd, name):
    return fake_cmd.called(name)[-1]


def test_the_typed_tools_are_registered(server):
    missing = TYPED_TOOLS - {tool.name for tool in list_tools(server)}
    assert not missing


def test_iterate_returns_one_dict_per_atom(server):
    assert tool_value(server, "iterate", {"selection": "all", "properties": ["name", "b"]}) == [
        {"name": "N", "b": 10.0},
        {"name": "CA", "b": 20.0},
        {"name": "C", "b": 30.0},
    ]


def test_alter_returns_the_count_and_passes_the_expression(server, fake_cmd):
    assert tool_value(server, "alter", {"selection": "chain A", "expression": "b=0"}) == 3
    assert last_call(fake_cmd, "alter") == ("alter", ("chain A", "b=0"), {})


def test_get_model_returns_typed_atoms(server, fake_cmd):
    value = tool_value(server, "get_model", {"selection": "name CA"})
    assert value["n_atoms"] == 1
    [atom] = value["atoms"]
    assert atom["name"] == "CA"
    assert atom["b"] == 12.5
    assert atom["coord"] == [1.0, 2.0, 3.0]
    assert atom["segi"] is None
    assert type(atom["formal_charge"]) is int  # PyMOL sends 0.0; the schema says int
    assert last_call(fake_cmd, "get_model") == ("get_model", ("name CA",), {"state": 1})


def test_get_fastastr(server, fake_cmd):
    assert tool_value(server, "get_fastastr") == ">1ubq_A\nMQIF\n"
    assert last_call(fake_cmd, "get_fastastr") == ("get_fastastr", ("all",), {"state": -1})


def test_get_coords_and_an_empty_selection(server):
    assert tool_value(server, "get_coords") == [[1.0, 2.0, 3.0]]
    assert tool_value(server, "get_coords", {"selection": "none"}) == []


def test_get_chains_names_and_object_list(server, fake_cmd):
    assert tool_value(server, "get_chains") == ["A", "B"]
    assert tool_value(server, "get_names", {"type": "selections", "enabled_only": True}) == ["sele"]
    assert last_call(fake_cmd, "get_names") == ("get_names", ("selections",), {"enabled_only": 1})
    assert tool_value(server, "get_object_list") == ["1ubq"]
    assert last_call(fake_cmd, "get_object_list") == ("get_object_list", ("(all)",), {})


def test_get_names_refuses_a_type_outside_its_list(server):
    assert tool_error(server, "get_names", {"type": "everything"})


def test_count_atoms_and_states(server, fake_cmd):
    assert tool_value(server, "count_atoms", {"selection": "chain A"}) == 2
    assert last_call(fake_cmd, "count_atoms") == ("count_atoms", ("chain A",), {"state": -1})
    assert tool_value(server, "count_states") == 1


def test_get_extent(server):
    assert tool_value(server, "get_extent") == {"min": [0.0, 0.0, 0.0], "max": [1.0, 2.0, 3.0]}


def test_select_returns_the_atom_count(server, fake_cmd):
    assert tool_value(server, "select", {"name": "site", "selection": "chain A"}) == 2
    assert last_call(fake_cmd, "select") == ("select", ("site", "chain A"), {"enable": 1})
    assert tool_value(server, "select", {"name": "nothing", "selection": "none", "enable": False}) == 0
    assert last_call(fake_cmd, "select")[2] == {"enable": 0}


def test_geometry_tools(server, fake_cmd):
    assert tool_value(server, "get_distance", {"atom1": "a", "atom2": "b"}) == 3.8
    assert last_call(fake_cmd, "get_distance") == ("get_distance", ("a", "b"), {"state": -1})
    assert tool_value(server, "get_angle", {"atom1": "a", "atom2": "b", "atom3": "c"}) == 109.5
    assert last_call(fake_cmd, "get_angle") == ("get_angle", ("a", "b", "c"), {"state": -1})
    dihedral = {"atom1": "a", "atom2": "b", "atom3": "c", "atom4": "d", "state": 2}
    assert tool_value(server, "get_dihedral", dihedral) == -60.0
    assert last_call(fake_cmd, "get_dihedral") == ("get_dihedral", ("a", "b", "c", "d"), {"state": 2})
    assert tool_value(server, "get_area", {"selection": "chain A"}) == 1234.5
    assert last_call(fake_cmd, "get_area") == ("get_area", ("chain A",), {"state": -1})


def test_get_area_says_pymols_settings_choose_the_surface(server):
    [tool] = [tool for tool in list_tools(server) if tool.name == "get_area"]
    assert "dot_solvent" in tool.description
    assert "dot_density" in tool.description


def test_align_names_the_seven_values_and_passes_its_options(server, fake_cmd):
    value = tool_value(server, "align", {"mobile": "m", "target": "t", "object_name": "aln", "transform": False})
    assert value == {
        "rmsd_refined": 0.5,
        "n_atoms_refined": 100,
        "n_cycles": 3,
        "rmsd_initial": 0.9,
        "n_atoms_initial": 120,
        "raw_score": 250.0,
        "n_residues_aligned": 60,
    }
    assert last_call(fake_cmd, "align") == (
        "align",
        ("m", "t"),
        {"cycles": 5, "cutoff": 2.0, "transform": 0, "object": "aln"},
    )


def test_align_with_super(server, fake_cmd):
    assert tool_value(server, "align", {"mobile": "m", "target": "t", "method": "super"})["rmsd_refined"] == 0.6
    assert last_call(fake_cmd, "super") == ("super", ("m", "t"), {"cycles": 5, "cutoff": 2.0, "transform": 1})


def test_cealign_passes_the_target_first(server, fake_cmd):
    assert tool_value(server, "cealign", {"mobile": "m", "target": "t"}) == {
        "RMSD": 1.2,
        "alignment_length": 64,
        "rotation_matrix": [1.0] * 16,
    }
    assert last_call(fake_cmd, "cealign") == ("cealign", ("t", "m"), {"transform": 1})


def test_rms_chooses_rms_cur_or_rms(server, fake_cmd):
    assert tool_value(server, "rms", {"mobile": "1ubq", "target": "chain A"}) == 0.5
    assert last_call(fake_cmd, "rms_cur") == ("rms_cur", ("1ubq", "chain A"), {"matchmaker": 0})
    assert tool_value(server, "rms", {"mobile": "1ubq", "target": "chain A", "fit": True, "matchmaker": 1}) == 0.7
    assert last_call(fake_cmd, "rms") == ("rms", ("1ubq", "chain A"), {"matchmaker": 1})


def test_rms_on_an_invalid_selection_is_refused_before_pymol_sees_it(server, fake_cmd):
    assert "InvalidSelection" in tool_error(server, "rms", {"mobile": "nonsense", "target": "1ubq"})
    assert fake_cmd.called("rms_cur") == []


def test_get_and_set_view(server, fake_cmd):
    view = tool_value(server, "get_view")
    assert view == [float(i) for i in range(18)]
    assert tool_value(server, "set_view", {"view": view, "animate": 1.5}) is None
    assert last_call(fake_cmd, "set_view") == ("set_view", (view,), {"animate": 1.5})


def test_set_view_refuses_a_list_that_is_not_18_values(server, fake_cmd):
    assert "18" in tool_error(server, "set_view", {"view": [1.0, 2.0]})
    assert fake_cmd.called("set_view") == []


def test_a_pymol_error_reaches_the_agent_with_its_type_and_message(server):
    text = tool_error(server, "count_atoms", {"selection": "nonsense"})
    assert "FakeCmdError" in text
    assert "Invalid selection name" in text
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_tools_typed.py -v`
Expected: FAIL; `test_the_typed_tools_are_registered` fails on the missing names, and each tool test fails with an "Unknown tool" error result.

- [ ] **Step 3: Write the four tool modules**

Create `src/pymol_hyperpowers/tools/query.py`:

```python
"""Query tools: iterate, alter, get_model, get_fastastr, get_coords, get_chains, get_names,
get_object_list, count_atoms, count_states, get_extent and select."""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING, Any, Literal

from mcp.server.mcpserver import MCPServer

from pymol_hyperpowers.tools.session import names
from pymol_hyperpowers.types import Atom, Extent, Model

if TYPE_CHECKING:
    from pymol_hyperpowers.app import ToolContext

ATOM_FIELDS = frozenset(field.name for field in dataclasses.fields(Atom))


def coords(value: object) -> list[list[float]]:
    """Rows of ``[x, y, z]`` from get_coords' value.

    PyMOL answers None for an empty selection, and a numpy array arrives as
    ``{"_kind": "ndarray", "data": ...}``.
    """
    if isinstance(value, dict):
        value = value.get("data")
    if not isinstance(value, list):
        return []
    return [[float(x) for x in row] for row in value]


# Atom fields by the type the published schema declares. chempy keeps some integer fields as
# floats (PyMOL 3.1 sends formal_charge as 0.0), so each value is converted to its declared type.
INT_ATOM_FIELDS = frozenset({"formal_charge", "index", "id"})
FLOAT_ATOM_FIELDS = frozenset({"b", "q", "vdw", "partial_charge"})


def atom(raw: dict[str, Any]) -> Atom:
    """An ``Atom`` from one serialised chempy atom, each value converted to its declared type."""
    values: dict[str, Any] = {}
    for key, item in raw.items():
        if key not in ATOM_FIELDS or item is None:
            continue
        if key in INT_ATOM_FIELDS:
            values[key] = int(item)
        elif key in FLOAT_ATOM_FIELDS:
            values[key] = float(item)
        elif key == "coord":
            values[key] = [float(x) for x in item]
        else:
            values[key] = str(item)
    return Atom(**values)


def model(value: object) -> Model:
    """A ``Model`` from get_model's value, ``{"_kind": "model", "atoms": [...], "n_atoms"}``.

    :raises ValueError: When the value has another shape.
    """
    if not isinstance(value, dict):
        raise ValueError(f"get_model returned {value!r}, not a model")  # noqa: TRY004 - a bad reply, not a bad argument
    atoms = [atom(raw) for raw in value.get("atoms") or []]
    return Model(atoms=atoms, n_atoms=int(value.get("n_atoms", len(atoms))))


def register(server: MCPServer[Any], ctx: ToolContext) -> None:
    """Add the query tools to ``server``."""

    @server.tool()
    def iterate(selection: str, properties: list[str], state: int = -1) -> list[dict[str, Any]]:
        """Collect atom properties: one dict per atom in the selection, keyed by property name.

        :param selection: A PyMOL selection.
        :param properties: PyMOL atom property names, such as resi, resn, name, chain, b, x, y, z.
        :param state: -1 for the current state, 1..N for one state, 0 for every state (a row per atom per state).

        At most 200,000 rows; a larger result is an error asking for a narrower selection.
        """
        value = ctx.run(lambda client: client.iterate(selection, properties, state))
        return [dict(row) for row in value]

    @server.tool()
    def alter(selection: str, expression: str) -> int:
        """Change atom properties by running a Python assignment once per atom, such as b=0 or chain='B'.

        :returns: The number of atoms altered.
        """
        return int(ctx.run(lambda client: client.call("alter", [selection, expression])))

    @server.tool()
    def get_model(selection: str = "all", state: int = 1) -> Model:
        """The atoms of a selection: names, residues, chains, elements, B-factors, charges and coordinates.

        For coordinates alone use get_coords; for a chosen set of properties use iterate.
        """
        return model(ctx.run(lambda client: client.call("get_model", [selection], {"state": state})))

    @server.tool()
    def get_fastastr(selection: str = "all", state: int = -1) -> str:
        """The sequence of a selection in FASTA format, one record per object and chain."""
        return str(ctx.run(lambda client: client.call("get_fastastr", [selection], {"state": state})))

    @server.tool()
    def get_coords(selection: str = "all", state: int = 1) -> list[list[float]]:
        """Atom coordinates as [x, y, z] rows in angstroms; [] for an empty selection."""
        return coords(ctx.run(lambda client: client.call("get_coords", [selection], {"state": state})))

    @server.tool()
    def get_chains(selection: str = "all") -> list[str]:
        """The chain identifiers in a selection."""
        return names(ctx.run(lambda client: client.call("get_chains", [selection])))

    @server.tool()
    def get_names(
        type: Literal[
            "objects",
            "selections",
            "all",
            "public_objects",
            "public_selections",
            "public_nongroup_objects",
            "public_objects_all_states",
        ] = "objects",
        enabled_only: bool = False,
    ) -> list[str]:
        """Names by category: objects, named selections, or all; enabled_only keeps the enabled (visible) ones."""
        kwargs = {"enabled_only": int(enabled_only)}
        return names(ctx.run(lambda client: client.call("get_names", [type], kwargs)))

    @server.tool()
    def get_object_list(selection: str = "(all)") -> list[str]:
        """The objects that have atoms in a selection."""
        return names(ctx.run(lambda client: client.call("get_object_list", [selection])))

    @server.tool()
    def count_atoms(selection: str = "all", state: int = -1) -> int:
        """The number of atoms in a selection."""
        return int(ctx.run(lambda client: client.call("count_atoms", [selection], {"state": state})))

    @server.tool()
    def count_states(selection: str = "all") -> int:
        """The number of states (models, frames) in a selection."""
        return int(ctx.run(lambda client: client.call("count_states", [selection])))

    @server.tool()
    def get_extent(selection: str = "all") -> Extent:
        """The corners of a selection's axis-aligned bounding box, in angstroms."""
        low, high = ctx.run(lambda client: client.call("get_extent", [selection]))
        return Extent(min=[float(x) for x in low], max=[float(x) for x in high])

    @server.tool()
    def select(name: str, selection: str, enable: bool = True) -> int:
        """Create or replace the named selection ``name``.

        :returns: The number of atoms it holds, so an empty selection shows at once.
        """
        return int(ctx.run(lambda client: client.call("select", [name, selection], {"enable": int(enable)})))
```

Create `src/pymol_hyperpowers/tools/geometry.py`:

```python
"""Geometry tools: get_distance, get_angle, get_dihedral and get_area."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from mcp.server.mcpserver import MCPServer

if TYPE_CHECKING:
    from pymol_hyperpowers.app import ToolContext


def register(server: MCPServer[Any], ctx: ToolContext) -> None:
    """Add the geometry tools to ``server``."""

    @server.tool()
    def get_distance(atom1: str, atom2: str, state: int = -1) -> float:
        """The distance in angstroms between two selections of one atom each."""
        return float(ctx.run(lambda client: client.call("get_distance", [atom1, atom2], {"state": state})))

    @server.tool()
    def get_angle(atom1: str, atom2: str, atom3: str, state: int = -1) -> float:
        """The angle in degrees at atom2, between three selections of one atom each."""
        return float(ctx.run(lambda client: client.call("get_angle", [atom1, atom2, atom3], {"state": state})))

    @server.tool()
    def get_dihedral(atom1: str, atom2: str, atom3: str, atom4: str, state: int = -1) -> float:
        """The dihedral angle in degrees about the atom2-atom3 bond, between four selections of one atom each."""
        atoms = [atom1, atom2, atom3, atom4]
        return float(ctx.run(lambda client: client.call("get_dihedral", atoms, {"state": state})))

    @server.tool()
    def get_area(selection: str = "all", state: int = -1) -> float:
        """The surface area of a selection in square angstroms.

        PyMOL's settings decide what is measured: dot_solvent chooses the surface (0 for the
        molecular surface, 1 for the solvent-accessible surface) and dot_density its precision
        (1 to 4). Set them with do before calling; this tool uses whatever they are.
        """
        return float(ctx.run(lambda client: client.call("get_area", [selection], {"state": state})))
```

Create `src/pymol_hyperpowers/tools/align.py`:

```python
"""Alignment tools: align, cealign and rms."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from mcp.server.mcpserver import MCPServer

from pymol_hyperpowers.types import AlignResult, CEAlignResult

if TYPE_CHECKING:
    from pymol_hyperpowers.app import ToolContext


def register(server: MCPServer[Any], ctx: ToolContext) -> None:
    """Add the alignment tools to ``server``."""

    @server.tool()
    def align(
        mobile: str,
        target: str,
        method: Literal["align", "super"] = "align",
        cycles: int = 5,
        cutoff: float = 2.0,
        transform: bool = True,
        object_name: str = "",
    ) -> AlignResult:
        """Superpose mobile onto target and report the fit.

        method "align" aligns the sequences first, then refines on structure; "super" aligns on
        structure alone. cealign is the sequence-independent CE algorithm. cycles and cutoff
        control the outlier-rejection refinement. transform=False reports the fit without moving
        mobile. object_name, when given, creates an alignment object.
        """
        kwargs: dict[str, Any] = {"cycles": cycles, "cutoff": cutoff, "transform": int(transform)}
        if object_name:
            kwargs["object"] = object_name
        value = ctx.run(lambda client: client.call(method, [mobile, target], kwargs))
        return AlignResult(
            rmsd_refined=float(value[0]),
            n_atoms_refined=int(value[1]),
            n_cycles=int(value[2]),
            rmsd_initial=float(value[3]),
            n_atoms_initial=int(value[4]),
            raw_score=float(value[5]),
            n_residues_aligned=int(value[6]),
        )

    @server.tool()
    def cealign(mobile: str, target: str, transform: bool = True) -> CEAlignResult:
        """Superpose mobile onto target with the sequence-independent CE algorithm.

        transform=False reports the fit without moving mobile.
        """
        value = ctx.run(lambda client: client.call("cealign", [target, mobile], {"transform": int(transform)}))
        return CEAlignResult(
            RMSD=float(value["RMSD"]),
            alignment_length=int(value["alignment_length"]),
            rotation_matrix=[float(x) for x in value["rotation_matrix"]],
        )

    @server.tool()
    def rms(mobile: str, target: str, fit: bool = False, matchmaker: int = 0) -> float:
        """The RMSD in angstroms between two selections, without moving either.

        fit=False measures the current coordinates (cmd.rms_cur); fit=True fits first and reports
        the fitted RMSD (cmd.rms). matchmaker is PyMOL's rule for pairing atoms: 0 by order, 1 by
        atom identifiers.
        """
        fn = "rms" if fit else "rms_cur"
        return float(ctx.run(lambda client: client.call(fn, [mobile, target], {"matchmaker": matchmaker})))
```

Create `src/pymol_hyperpowers/tools/view.py`:

```python
"""View tools: get_view and set_view."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

if TYPE_CHECKING:
    from pymol_hyperpowers.app import ToolContext

VIEW_LENGTH = 18


def register(server: MCPServer[Any], ctx: ToolContext) -> None:
    """Add the view tools to ``server``."""

    @server.tool()
    def get_view() -> list[float]:
        """The 18-value view matrix: rotation (9), camera position (3), origin (3), and the clipping
        planes and orthoscopic flag (3). set_view restores it."""
        return [float(x) for x in ctx.run(lambda client: client.call("get_view"))]

    @server.tool()
    def set_view(view: list[float], animate: float = 0.0) -> None:
        """Restore a view matrix from get_view; animate > 0 moves there over that many seconds."""
        if len(view) != VIEW_LENGTH:
            raise ToolError(f"view must have {VIEW_LENGTH} values, got {len(view)}")
        ctx.run(lambda client: client.call("set_view", [list(view)], {"animate": animate}))
```

- [ ] **Step 4: Register them in `build_server`**

In `src/pymol_hyperpowers/app.py`, replace the tools import line with:

```python
from pymol_hyperpowers.tools import align, escape, geometry, query, session, view
```

and the `register` loop in `build_server` with:

```python
    for register in (
        session.register,
        escape.register,
        query.register,
        geometry.register,
        align.register,
        view.register,
    ):
        register(server, ctx)
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_tools_typed.py -v`
Expected: 21 passed.

- [ ] **Step 6: Run the whole suite, lint, format and type-check**

Run: `uv run pytest && uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: all tests pass; no findings.

- [ ] **Step 7: Commit**

```bash
git add src/pymol_hyperpowers/tools src/pymol_hyperpowers/app.py tests/unit/test_tools_typed.py
git commit -m "Add the query, geometry, alignment and view tools"
```

---

### Task 15: File and image tools

**Risk tier:** high — writes and reads files at agent-supplied paths and manages the screenshot's private temp directory; also detects PyMOL failures that do not raise.

**Depends on:** Task 14

**Files:**
- Create: `src/pymol_hyperpowers/tools/io.py`
- Create: `src/pymol_hyperpowers/tools/images.py`
- Modify: `src/pymol_hyperpowers/app.py` (the tools import and the `register` tuple in `build_server`)
- Create: `tests/unit/test_tools_io.py`

**Interfaces:**
- Consumes: `ToolContext`, `build_server` (Task 13, extended in Task 14); `SessionClient.call(fn, args, kwargs, timeout)`, `PluginError`, `slow_timeout()` (Task 10); fake PyMOL methods `fetch`, `count_atoms`, `load`, `save`, `png` and the attributes `delay` and `png_bytes` (Task 4).
- Produces: `pymol_hyperpowers.tools.io` (`FETCH_FAILED = -1`, `holds_atoms(code: str, type: str) -> bool`, `atom_count(client: SessionClient, name: str) -> int`, `resolve(filename: str) -> Path`, `register`) and `pymol_hyperpowers.tools.images` (`DEFAULT_MAX_IMAGE_BYTES = 3_500_000`, `max_image_bytes() -> int`, `png_path(filename: str) -> Path`, `register`). After this task `build_server` registers all 31 tools.

The spec's I/O and Images rows are the contract. Three PyMOL behaviours shape the code, all read from PyMOL 3.1's `pymol/importing.py` and `pymol/exporting.py`:

- `cmd.fetch` returns -1 for a failed download instead of raising, and with several codes it returns only the last code's result. So the tool checks the return value and also counts the atoms in each code's object. Maps (types `2fofc` and `fofc`, and EMDB entries) have no atoms, so for them only the return value is checked; PyMOL names a map object `<code>_<type>`, which the tool returns as PyMOL reports it.
- `cmd.png` appends `.png` to a filename that ends in neither `.png` nor `.ppm`, so `render` reports the path PyMOL actually writes.
- `cmd.png` can fail by return code without raising, so `render` checks that the file exists and `screenshot` checks that its temp file exists and is not empty.
- A screenshot whose call times out may still finish later. Each screenshot therefore gets its own directory from `tempfile.mkdtemp` (mode 0700), removed when the call ends, so a late `png` fails instead of leaving an image in the temp directory.

Relative paths resolve against the MCP server's working directory (normally the agent's project directory), and PyMOL always receives an absolute path; the descriptions say so.

**Mirror:** agentic-pymol `src/agentic_pymol/tools/io.py:11-116` (the same five tools, their kwargs, path resolution and the temp-file screenshot).

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_tools_io.py`:

```python
import base64
import tempfile
import time
from pathlib import Path

import pytest

from pymol_hyperpowers import app
from pymol_hyperpowers.tools import images
from pymol_hyperpowers.tools.io import holds_atoms
from support.mcp_client import call_tool, error_text, list_tools, tool_error, tool_value

ALL_TOOLS = {
    "list_sessions", "use_session", "status", "do", "run",
    "iterate", "alter", "get_model", "get_fastastr", "get_coords", "get_chains", "get_names",
    "get_object_list", "count_atoms", "count_states", "get_extent", "select",
    "get_distance", "get_angle", "get_dihedral", "get_area",
    "align", "cealign", "rms", "get_view", "set_view",
    "fetch", "load", "save", "render", "screenshot",
}  # fmt: skip


@pytest.fixture
def server(state_dir, plugin_session):
    context = app.ToolContext()
    yield app.build_server(context)
    context.pool.close_all()


def last_call(fake_cmd, name):
    return fake_cmd.called(name)[-1]


def test_build_server_registers_all_31_tools(server):
    assert len(ALL_TOOLS) == 31
    assert {tool.name for tool in list_tools(server)} == ALL_TOOLS


def test_fetch_waits_for_the_download_and_returns_the_object(server, fake_cmd):
    assert tool_value(server, "fetch", {"code": "1abc"}) == "1abc"
    assert last_call(fake_cmd, "fetch") == ("fetch", ("1abc",), {"name": "", "type": "cif", "async_": 0, "path": ""})
    assert last_call(fake_cmd, "count_atoms")[1] == ("1abc",)


def test_fetch_passes_the_name_and_expands_the_path(server, fake_cmd):
    assert tool_value(server, "fetch", {"code": "1abc", "name": "ub", "path": "~/pdb"}) == "ub"
    _, _, kwargs = last_call(fake_cmd, "fetch")
    assert kwargs["name"] == "ub"
    assert kwargs["path"] == str(Path("~/pdb").expanduser())


def test_fetch_of_several_codes_returns_their_names(server):
    assert tool_value(server, "fetch", {"code": "1abc  2def"}) == "1abc 2def"


def test_a_failed_download_is_an_error_naming_the_code(server):
    assert "zzzz" in tool_error(server, "fetch", {"code": "zzzz"})


def test_a_failed_code_before_a_good_one_is_still_an_error(server):
    # cmd.fetch returns only the last code's result; the atom count finds the first code's failure.
    text = tool_error(server, "fetch", {"code": "zzzz 1abc"})
    assert "zzzz" in text
    assert "1abc" not in text


def test_a_map_fetch_returns_pymols_object_name_without_counting_atoms(server, fake_cmd):
    assert tool_value(server, "fetch", {"code": "1abc", "type": "2fofc"}) == "1abc_2fofc"
    assert fake_cmd.called("count_atoms") == []


def test_a_failed_map_fetch_is_an_error(server):
    assert "zzzz" in tool_error(server, "fetch", {"code": "zzzz", "type": "2fofc"})


def test_an_empty_code_is_refused_before_pymol_sees_it(server, fake_cmd):
    assert "empty" in tool_error(server, "fetch", {"code": "  "})
    assert fake_cmd.called("fetch") == []


@pytest.mark.parametrize(
    ("code", "fetch_type", "expected"),
    [("1ubq", "cif", True), ("1ubq", "pdb", True), ("1ubq", "2fofc", False), ("1ubq", "fofc", False),
     ("3489", "emd", False), ("EMD-3489", "cif", False), ("emd_3489", "cif", False)],
)  # fmt: skip
def test_holds_atoms(code, fetch_type, expected):
    assert holds_atoms(code, fetch_type) is expected


def test_load_resolves_the_path_and_names_the_object_after_the_file(server, fake_cmd, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert tool_value(server, "load", {"filename": "pep.pdb"}) == "pep"
    expected = str((tmp_path / "pep.pdb").resolve())
    assert last_call(fake_cmd, "load") == ("load", (expected,), {"object": "pep", "state": 0, "format": ""})


def test_load_passes_the_object_name_state_and_format(server, fake_cmd, tmp_path):
    target = tmp_path / "model.txt"
    arguments = {"filename": str(target), "object_name": "m", "state": 2, "format": "pdb"}
    assert tool_value(server, "load", arguments) == "m"
    assert last_call(fake_cmd, "load") == (
        "load",
        (str(target.resolve()),),
        {"object": "m", "state": 2, "format": "pdb"},
    )


def test_save_returns_the_absolute_path(server, fake_cmd, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    expected = str((tmp_path / "out.cif").resolve())
    assert tool_value(server, "save", {"filename": "out.cif", "selection": "chain A", "state": 0}) == expected
    assert last_call(fake_cmd, "save") == ("save", (expected,), {"selection": "chain A", "state": 0, "format": ""})


def test_render_writes_the_requested_path(server, fake_cmd, tmp_path):
    target = (tmp_path / "view.png").resolve()
    assert tool_value(server, "render", {"filename": str(target)}) == str(target)
    expected_kwargs = {"width": 1024, "height": 768, "dpi": -1.0, "ray": 1}
    assert last_call(fake_cmd, "png") == ("png", (str(target),), expected_kwargs)
    assert target.read_bytes() == fake_cmd.png_bytes


def test_render_reports_the_png_suffix_pymol_adds(server, tmp_path):
    expected = (tmp_path / "view.png").resolve()
    assert tool_value(server, "render", {"filename": str(tmp_path / "view")}) == str(expected)
    assert expected.is_file()


@pytest.mark.parametrize(
    ("name", "written"), [("a.png", "a.png"), ("a.ppm", "a.ppm"), ("a", "a.png"), ("a.jpg", "a.jpg.png")]
)
def test_png_path_matches_the_name_pymol_writes(tmp_path, name, written):
    assert images.png_path(str(tmp_path / name)) == (tmp_path / written).resolve()


def test_a_render_that_writes_nothing_is_an_error(server, fake_cmd, tmp_path, monkeypatch):
    monkeypatch.setattr(fake_cmd, "png", lambda filename, **kwargs: -1)
    assert "wrote no image" in tool_error(server, "render", {"filename": str(tmp_path / "x.png")})


def test_screenshot_returns_the_png_inline_and_deletes_its_temp_file(server, fake_cmd):
    result = call_tool(server, "screenshot")
    assert not result.is_error, error_text(result)
    [item] = result.content
    assert item.type == "image"
    assert item.mime_type == "image/png"
    assert base64.b64decode(item.data) == fake_cmd.png_bytes
    _, (filename,), kwargs = last_call(fake_cmd, "png")
    assert kwargs == {"width": 800, "height": 600, "dpi": -1.0, "ray": 0}
    assert not Path(filename).parent.exists()


def test_screenshot_publishes_no_output_schema(server):
    [tool] = [t for t in list_tools(server) if t.name == "screenshot"]
    assert tool.output_schema is None


def test_a_screenshot_above_the_limit_is_an_error_suggesting_smaller_dimensions(server, fake_cmd, monkeypatch):
    monkeypatch.setenv("PYMOL_HP_MAX_IMAGE_BYTES", "10")
    text = tool_error(server, "screenshot")
    assert "PYMOL_HP_MAX_IMAGE_BYTES" in text
    assert "smaller width and height" in text
    _, (filename,), _ = last_call(fake_cmd, "png")
    assert not Path(filename).parent.exists()


def test_an_empty_screenshot_is_an_error(server, fake_cmd):
    fake_cmd.png_bytes = b""
    assert "wrote no image" in tool_error(server, "screenshot")


def test_a_screenshot_png_that_writes_no_file_is_an_error(server, fake_cmd, monkeypatch):
    monkeypatch.setattr(fake_cmd, "png", lambda filename, **kwargs: -1)
    assert "wrote no image" in tool_error(server, "screenshot")


@pytest.mark.parametrize("value", ["", "abc", "0", "-5"])
def test_max_image_bytes_falls_back_to_the_default(monkeypatch, value):
    monkeypatch.setenv("PYMOL_HP_MAX_IMAGE_BYTES", value)
    assert images.max_image_bytes() == 3_500_000


def test_max_image_bytes_reads_the_environment(monkeypatch):
    monkeypatch.setenv("PYMOL_HP_MAX_IMAGE_BYTES", "1000")
    assert images.max_image_bytes() == 1000


def test_slow_operations_wait_longer_than_the_default_timeout(server, fake_cmd, tmp_path, monkeypatch):
    # Screenshot directories go under tmp_path, so the check at the end sees what a late png left.
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setenv("PYMOL_HP_TIMEOUT", "0.3")
    fake_cmd.delay = 0.6
    assert tool_value(server, "load", {"filename": str(tmp_path / "a.pdb")}) == "a"
    assert tool_value(server, "render", {"filename": str(tmp_path / "a.png")}) == str((tmp_path / "a.png").resolve())
    ray_traced = call_tool(server, "screenshot", {"ray": True})
    assert not ray_traced.is_error, error_text(ray_traced)
    assert "PYMOL_HP_TIMEOUT" in tool_error(server, "screenshot", {"ray": False})
    time.sleep(fake_cmd.delay)  # the timed-out png finishes now, after its directory was removed
    assert not list(tmp_path.glob("pymol-hp-*"))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_tools_io.py -v`
Expected: FAIL at collection with `ImportError: cannot import name 'images' from 'pymol_hyperpowers.tools'`.

- [ ] **Step 3: Write the file tools**

Create `src/pymol_hyperpowers/tools/io.py`:

```python
"""Files: fetch from the PDB, load and save."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from pymol_hyperpowers.client import PluginError, SessionClient, slow_timeout

if TYPE_CHECKING:
    from pymol_hyperpowers.app import ToolContext

FETCH_FAILED = -1  # what cmd.fetch returns, instead of raising, when a download or load fails


def holds_atoms(code: str, type: str) -> bool:
    """Whether fetching ``code`` as ``type`` makes a molecular object.

    Maps (types 2fofc and fofc, and EMDB entries) have no atoms, so counting atoms says nothing about them.
    """
    return not (type.endswith("fofc") or type == "emd" or code[:4].upper() in {"EMD-", "EMD_"})


def atom_count(client: SessionClient, name: str) -> int:
    """The atoms in object ``name``; 0 when PyMOL has no such object."""
    try:
        return int(client.call("count_atoms", [name]))
    except PluginError:
        return 0


def resolve(filename: str) -> Path:
    """``filename`` as an absolute path; a relative path resolves against this server's working directory."""
    return Path(filename).expanduser().resolve()


def register(server: MCPServer[Any], ctx: ToolContext) -> None:
    """Add ``fetch``, ``load`` and ``save`` to ``server``."""

    @server.tool()
    def fetch(code: str, name: str = "", type: str = "cif", path: str = "") -> str:
        """Download structures from the PDB and load them; returns once they are loaded.

        A code that fails to download or load is an error naming it.

        :param code: A PDB code, or several separated by spaces.
        :param name: Object name; defaults to the code. Several codes with one name load as states of one object.
        :param type: File type: cif (default), pdb, pdb1, mmtf, 2fofc or fofc.
        :param path: Download directory; empty uses PyMOL's fetch_path setting.
        :returns: The object name PyMOL used, or the names separated by spaces.
        """
        codes = code.split()
        if not codes:
            raise ToolError("code is empty; pass a PDB code such as 1ubq.")
        kwargs: dict[str, Any] = {"async_": 0, "type": type}
        if name:
            kwargs["name"] = name
        if path:
            kwargs["path"] = str(Path(path).expanduser())

        def action(client: SessionClient) -> str:
            loaded = client.call("fetch", [code], kwargs, timeout=slow_timeout())
            # With several codes, cmd.fetch returns only the last one's result; the counts check the rest.
            empty = [c for c in codes if holds_atoms(c, type) and atom_count(client, name or c) == 0]
            if loaded == FETCH_FAILED or empty:
                failed = ", ".join(empty) or code
                raise ToolError(
                    f"fetch loaded nothing for {failed}: PyMOL could not download or read it. "
                    "Check the code and the type; PyMOL's console shows the reason."
                )
            if len(codes) == 1 and isinstance(loaded, str):
                return loaded
            return name or " ".join(codes)

        return ctx.run(action)

    @server.tool()
    def load(filename: str, object_name: str = "", state: int = 0, format: str = "") -> str:
        """Load a file PyMOL reads: structures (PDB, mmCIF, MOL2, SDF and more), maps, or a .pse session.

        A relative filename resolves against this MCP server's working directory, normally the agent's
        project directory; PyMOL receives the absolute path. Loading a .pse replaces the current session.

        :param filename: Path to the file.
        :param object_name: Object name; defaults to the file name without its extension.
        :param state: 0 appends a new state; 1 or more replaces that state.
        :param format: File format; empty lets PyMOL choose from the extension.
        :returns: The object name used.
        """
        resolved = resolve(filename)
        used = object_name or resolved.stem
        kwargs: dict[str, Any] = {"object": used, "state": state}
        if format:
            kwargs["format"] = format
        ctx.run(lambda client: client.call("load", [str(resolved)], kwargs, timeout=slow_timeout()))
        return used

    @server.tool()
    def save(filename: str, selection: str = "all", state: int = -1, format: str = "") -> str:
        """Write a selection to a file, or the whole session to a .pse file.

        A relative filename resolves against this MCP server's working directory, normally the agent's
        project directory. The extension chooses the format unless format is given.

        :param filename: Path to write.
        :param selection: Atoms to write.
        :param state: -1 writes the current state; 0 writes every state.
        :param format: File format; empty lets PyMOL choose from the extension.
        :returns: The absolute path written.
        """
        resolved = resolve(filename)
        kwargs: dict[str, Any] = {"selection": selection, "state": state}
        if format:
            kwargs["format"] = format
        ctx.run(lambda client: client.call("save", [str(resolved)], kwargs, timeout=slow_timeout()))
        return str(resolved)
```

- [ ] **Step 4: Write the image tools**

Create `src/pymol_hyperpowers/tools/images.py`:

```python
"""Images: render to a file, or return a screenshot inline."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from pymol_hyperpowers.client import slow_timeout

if TYPE_CHECKING:
    from pymol_hyperpowers.app import ToolContext

DEFAULT_MAX_IMAGE_BYTES = 3_500_000


def max_image_bytes() -> int:
    """``PYMOL_HP_MAX_IMAGE_BYTES``, default 3,500,000: the largest screenshot returned inline."""
    raw = os.environ.get("PYMOL_HP_MAX_IMAGE_BYTES", "").strip()
    try:
        value = int(raw) if raw else DEFAULT_MAX_IMAGE_BYTES
    except ValueError:
        return DEFAULT_MAX_IMAGE_BYTES
    return value if value > 0 else DEFAULT_MAX_IMAGE_BYTES


def png_path(filename: str) -> Path:
    """The absolute path ``cmd.png`` writes for ``filename``: it appends .png unless the name ends in .png or .ppm."""
    resolved = Path(filename).expanduser().resolve()
    if not resolved.name.endswith((".png", ".ppm")):
        resolved = resolved.with_name(resolved.name + ".png")
    return resolved


def register(server: MCPServer[Any], ctx: ToolContext) -> None:
    """Add ``render`` and ``screenshot`` to ``server``."""

    @server.tool()
    def render(filename: str, width: int = 1024, height: int = 768, dpi: float = -1.0, ray: bool = True) -> str:
        """Write the current view to a PNG file.

        A relative filename resolves against this MCP server's working directory, normally the agent's
        project directory. PyMOL adds .png to a name without that extension. To see the view yourself,
        use screenshot.

        :param filename: Path to write.
        :param width: Width in pixels.
        :param height: Height in pixels.
        :param dpi: Resolution recorded in the file; -1 keeps PyMOL's image_dots_per_inch setting.
        :param ray: Ray-trace (slower) instead of capturing the OpenGL view.
        :returns: The absolute path written.
        """
        target = png_path(filename)
        kwargs = {"width": width, "height": height, "dpi": dpi, "ray": int(ray)}
        ctx.run(lambda client: client.call("png", [str(target)], kwargs, timeout=slow_timeout()))
        if not target.is_file():
            raise ToolError(f"PyMOL reported no error but wrote no image at {target}.")
        return str(target)

    @server.tool()
    def screenshot(width: int = 800, height: int = 600, ray: bool = False) -> Image:
        """Capture the current view and return it as a PNG image, to see the result of earlier commands.

        To write an image file, use render.

        :param width: Width in pixels.
        :param height: Height in pixels.
        :param ray: Ray-trace (slower) instead of capturing the OpenGL view.
        """
        # A private directory per screenshot, removed afterwards: a png that finishes after a
        # timeout then has nowhere to write, instead of leaving an image behind.
        directory = Path(tempfile.mkdtemp(prefix="pymol-hp-"))
        path = directory / "screenshot.png"
        kwargs = {"width": width, "height": height, "ray": int(ray)}
        try:
            ctx.run(lambda client: client.call("png", [str(path)], kwargs, timeout=slow_timeout() if ray else None))
            data = path.read_bytes() if path.is_file() else b""
        finally:
            shutil.rmtree(directory, ignore_errors=True)
        if not data:
            raise ToolError("PyMOL reported no error but wrote no image.")
        limit = max_image_bytes()
        if len(data) > limit:
            raise ToolError(
                f"The screenshot is {len(data):,} bytes, above the {limit:,}-byte limit for inline images "
                "(PYMOL_HP_MAX_IMAGE_BYTES). Request a smaller width and height, or write it to a file with render."
            )
        return Image(data=data, format="png")
```

- [ ] **Step 5: Register them in `build_server`**

In `src/pymol_hyperpowers/app.py`, replace the tools import line with:

```python
from pymol_hyperpowers.tools import align, escape, geometry, images, io, query, session, view
```

and the `register` loop in `build_server` with:

```python
    for register in (
        session.register,
        escape.register,
        query.register,
        geometry.register,
        align.register,
        view.register,
        io.register,
        images.register,
    ):
        register(server, ctx)
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_tools_io.py -v`
Expected: 37 passed.

- [ ] **Step 7: Run the whole suite, lint, format and type-check**

Run: `uv run pytest && uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: all tests pass; no findings.

- [ ] **Step 8: Commit**

```bash
git add src/pymol_hyperpowers/tools src/pymol_hyperpowers/app.py tests/unit/test_tools_io.py
git commit -m "Add the fetch, load, save, render and screenshot tools"
```

---

### Task 16: Command line and the stdio end-to-end test

**Risk tier:** high — edits the user's durable `~/.pymolrc.py` (atomic replace, marked block, malformed block refused), and the block it writes runs inside every PyMOL the user starts.

**Depends on:** Task 15

**Files:**
- Create: `src/pymol_hyperpowers/cli.py`
- Create: `tests/unit/test_cli.py`

**Interfaces:**
- Consumes: `build_server` (Task 13, all 31 tools after Task 15); `registry.list_sessions()` (Task 11); `describe(session)` and `NO_SESSIONS` (Task 12); `plugin.main()` and `plugin.STATE_DIR_ENV` (Task 9); the `fake_cmd`, `state_dir`, `start_session` and `plugin_session` fixtures (Task 9).
- Produces: `pymol_hyperpowers.cli` with `BLOCK_START = "# >>> pymol-hyperpowers >>>"`, `BLOCK_END = "# <<< pymol-hyperpowers <<<"`, `MODULE_NAME = "pymol_hyperpowers_plugin"`, `NEW_RC_MODE = 0o644`, `class InstallError(Exception)`, `default_pymolrc() -> Path`, `plugin_path() -> Path`, `rc_block(plugin: Path) -> str`, `write_text_atomically(path: Path, text: str) -> None`, `block_span(text: str) -> tuple[int, int] | None`, `install_plugin(rc: Path, plugin: Path) -> str`, `uninstall_plugin(rc: Path) -> str`, `print_sessions() -> int`, `build_parser() -> argparse.ArgumentParser`, `main(argv: Sequence[str] | None = None) -> int`. The `pymol-hyperpowers` console script (declared in Task 1) calls `main`.

How PyMOL runs the rc file decides the block's shape. PyMOL 3.1 loads `~/.pymolrc.py` with `cmd.load`, which for a `.py` file calls `run` with its default namespace, `global`; `pymol/parsing.py` (`run`, `run_file`) then executes the file inside the `pymol` package's own `__dict__`, where `__name__` is `"pymol"`. MCPymol's block, `cmd.do("run <path>")`, would therefore run the whole plugin inside `pymol`'s namespace, and the plugin's `if __name__ == "__main__"` guard would never fire. The block instead imports `plugin.py` as its own module with `importlib.util.spec_from_file_location`, registers it in `sys.modules` first (dataclasses look their module up there while being defined), and calls `main()`. Everything happens inside one private function that the block deletes afterwards, so only `_pymol_hp_load` touches `pymol`'s namespace, and only briefly. A failure prints the traceback and lets the rest of the user's rc file run. The version check comes first and uses only Python 3.0 syntax, so an older PyMOL says why rather than failing to parse the plugin. (`pymol -r plugin.py` uses namespace `main`, where `__name__` is `"__main__"`; the live tests in Task 17 start PyMOL that way.)

Re-running `install-plugin` rewrites the block where it is. A start marker without an end marker after it is refused with exit status 1 and no write. `uninstall-plugin` removes the block and the blank line `install-plugin` put before it, so installing into a file that ends in a newline and then uninstalling gives back the original bytes. Both take `--pymolrc` so the tests can work on a temp file. Every write goes to a temp file in the same directory, is flushed to disk, and replaces the rc file with `os.replace`, so a crash leaves the old file or the new one, never a truncated one; a symlinked rc file stays a symlink and keeps its permission bits. A read or write failure (permission denied, say) exits 1 with a one-line message.

The stdio test launches the installed `pymol-hyperpowers` script the way an MCP client does. The SDK's stdio client passes the child only a short list of variables (`PATH`, `HOME` and a few more) plus the `env` it is given, so the test passes `PYMOL_HP_STATE_DIR` explicitly.

**Mirror:** MCPymol `src/mcpymol/cli.py:15-110` (the managed block and its install and uninstall; this task differs in how the block loads the plugin and in rewriting the block in place).

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_cli.py`:

```python
import stat
import sys
from pathlib import Path

import anyio
import pytest
from mcp import Client, StdioServerParameters

from pymol_hyperpowers import cli, plugin
from pymol_hyperpowers.selection import NO_SESSIONS

ORIGINAL = "import os\nprint('my settings')\n"


def install(rc, capsys):
    status = cli.main(["install-plugin", "--pymolrc", str(rc)])
    return status, capsys.readouterr()


def uninstall(rc, capsys):
    status = cli.main(["uninstall-plugin", "--pymolrc", str(rc)])
    return status, capsys.readouterr()


def run_block(block, namespace=None):
    """Execute rc-file text the way PyMOL does: in a namespace that is not the plugin's."""
    namespace = {"__name__": "pymol"} if namespace is None else namespace
    exec(compile(block, ".pymolrc.py", "exec"), namespace)  # noqa: S102 - the code under test is rc-file text
    return namespace


def test_plugin_path_is_the_plugin_in_this_installation():
    assert cli.plugin_path() == Path(plugin.__file__).resolve()
    assert cli.plugin_path().is_file()


def test_the_plugin_path_command_prints_it(capsys):
    assert cli.main(["plugin-path"]) == 0
    assert capsys.readouterr().out.strip() == str(cli.plugin_path())


def test_install_writes_the_block_into_a_new_file(tmp_path, capsys):
    rc = tmp_path / "dir" / ".pymolrc.py"
    status, captured = install(rc, capsys)
    assert status == 0
    assert rc.read_text() == cli.rc_block(cli.plugin_path())
    assert "Added" in captured.out
    assert str(cli.plugin_path()) in captured.out


def test_install_then_uninstall_gives_back_the_original_file(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    rc.write_text(ORIGINAL)
    install(rc, capsys)
    text = rc.read_text()
    assert text.startswith(ORIGINAL)
    assert text.count(cli.BLOCK_START) == 1
    status, captured = uninstall(rc, capsys)
    assert status == 0
    assert rc.read_text() == ORIGINAL
    assert "Removed" in captured.out


def test_reinstalling_rewrites_the_block_where_it_is(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    rc.write_text("a = 1\n" + cli.rc_block(Path("/old/install/plugin.py")) + "b = 2\n")
    status, captured = install(rc, capsys)
    assert status == 0
    assert rc.read_text() == "a = 1\n" + cli.rc_block(cli.plugin_path()) + "b = 2\n"
    assert "Rewrote" in captured.out


def test_uninstall_keeps_the_content_on_both_sides(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    rc.write_text("a = 1\n" + cli.rc_block(cli.plugin_path()) + "b = 2\n")
    uninstall(rc, capsys)
    assert rc.read_text() == "a = 1\nb = 2\n"


def test_uninstall_without_a_block_changes_nothing(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    rc.write_text(ORIGINAL)
    status, captured = uninstall(rc, capsys)
    assert status == 0
    assert "Nothing to remove" in captured.out
    assert rc.read_text() == ORIGINAL


def test_uninstall_without_a_file_creates_none(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    status, captured = uninstall(rc, capsys)
    assert status == 0
    assert "does not exist" in captured.out
    assert not rc.exists()


def test_a_block_without_its_end_marker_is_left_alone(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    broken = f"a = 1\n{cli.BLOCK_START}\nsomething\n"
    rc.write_text(broken)
    for command in (install, uninstall):
        status, captured = command(rc, capsys)
        assert status == 1
        assert "by hand" in captured.err
        assert rc.read_text() == broken


def test_install_through_a_symlink_keeps_the_link(tmp_path, capsys):
    target = tmp_path / "dotfiles" / "pymolrc.py"
    target.parent.mkdir()
    target.write_text(ORIGINAL)
    rc = tmp_path / ".pymolrc.py"
    rc.symlink_to(target)
    install(rc, capsys)
    assert rc.is_symlink()
    assert target.read_text() == ORIGINAL + "\n" + cli.rc_block(cli.plugin_path())


def test_install_keeps_the_files_permissions(tmp_path, capsys):
    rc = tmp_path / ".pymolrc.py"
    rc.write_text(ORIGINAL)
    rc.chmod(0o600)
    install(rc, capsys)
    assert stat.S_IMODE(rc.stat().st_mode) == 0o600


def test_a_failed_write_leaves_the_original_file_and_no_temp_file(tmp_path, monkeypatch, capsys):
    rc = tmp_path / ".pymolrc.py"
    rc.write_text(ORIGINAL)

    def fail(self, target):
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", fail)
    status, captured = install(rc, capsys)
    assert status == 1
    assert "disk full" in captured.err
    assert rc.read_text() == ORIGINAL
    assert [path.name for path in tmp_path.iterdir()] == [".pymolrc.py"]


def test_an_end_marker_before_the_start_marker_is_refused():
    with pytest.raises(cli.InstallError, match="by hand"):
        cli.block_span(f"{cli.BLOCK_END}\n{cli.BLOCK_START}\n")


def test_the_block_writes_any_path_as_a_valid_string_literal():
    odd = Path('/srv/it\'s a "dir" with \\ and spaces/plugin.py')
    block = cli.rc_block(odd)
    compile(block, ".pymolrc.py", "exec")
    assert repr(str(odd)) in block


def test_the_block_loads_the_plugin_as_its_own_module_and_starts_it(fake_cmd, state_dir):
    try:
        namespace = run_block(cli.rc_block(cli.plugin_path()))
        module = sys.modules[cli.MODULE_NAME]
        assert module.__file__ == str(cli.plugin_path())
        assert getattr(fake_cmd, plugin.SESSION_ATTR).listening
        assert len(list((state_dir / "sessions").glob("*.json"))) == 1
        assert set(namespace) <= {"__name__", "__builtins__"}
    finally:
        sys.modules.pop(cli.MODULE_NAME, None)


def test_the_block_on_an_older_python_says_why_and_loads_nothing(monkeypatch, capsys):
    monkeypatch.setattr(sys, "version_info", (3, 9, 18))
    run_block(cli.rc_block(cli.plugin_path()))
    assert "needs Python 3.10" in capsys.readouterr().out
    assert cli.MODULE_NAME not in sys.modules


def test_a_plugin_that_fails_to_load_prints_why_and_lets_the_rc_file_go_on(tmp_path, capsys):
    namespace = run_block(cli.rc_block(tmp_path / "missing.py") + "after = True\n")
    captured = capsys.readouterr()
    assert "failed to load" in captured.out
    assert "Traceback" in captured.err
    assert namespace["after"] is True
    assert cli.MODULE_NAME not in sys.modules


def test_sessions_prints_each_live_session(plugin_session, capsys):
    assert cli.main(["sessions"]) == 0
    out = capsys.readouterr().out
    assert out.startswith(plugin_session.name + " (started ")


def test_sessions_with_none_running_says_how_to_start_one(state_dir, capsys):
    assert cli.main(["sessions"]) == 0
    assert capsys.readouterr().out.strip() == NO_SESSIONS


def test_no_command_and_serve_both_run_the_server(monkeypatch):
    ran = []

    class Server:
        def run(self):
            ran.append(True)

    monkeypatch.setattr(cli, "build_server", Server)
    assert cli.main([]) == 0
    assert cli.main(["serve"]) == 0
    assert ran == [True, True]


def test_the_installed_command_serves_mcp_over_stdio(plugin_session, state_dir):
    command = Path(sys.executable).with_name("pymol-hyperpowers")
    assert command.is_file(), "the console script is missing; run uv sync"
    params = StdioServerParameters(command=str(command), env={plugin.STATE_DIR_ENV: str(state_dir)})

    async def talk():
        async with Client(params) as client:
            tools = (await client.list_tools()).tools
            return {tool.name for tool in tools}, await client.call_tool("list_sessions", {})

    names, result = anyio.run(talk)
    assert len(names) == 31
    assert not result.is_error
    [listed] = result.structured_content["result"]
    assert listed["name"] == plugin_session.name
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/test_cli.py -v`
Expected: FAIL at collection with `ImportError: cannot import name 'cli' from 'pymol_hyperpowers'`.

- [ ] **Step 3: Write the command line**

Create `src/pymol_hyperpowers/cli.py`:

```python
"""Command line: serve MCP over stdio (the default), manage the ~/.pymolrc.py block, list sessions."""

from __future__ import annotations

import argparse
import os
import stat
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from pymol_hyperpowers import __version__, registry
from pymol_hyperpowers.app import build_server
from pymol_hyperpowers.selection import NO_SESSIONS, describe

# The block points into one installation, so install-plugin rewrites it on every run instead of
# appending another copy; these markers find it.
BLOCK_START = "# >>> pymol-hyperpowers >>>"
BLOCK_END = "# <<< pymol-hyperpowers <<<"
MODULE_NAME = "pymol_hyperpowers_plugin"
NEW_RC_MODE = 0o644


class InstallError(Exception):
    """install-plugin or uninstall-plugin cannot proceed safely; the message says why."""


def default_pymolrc() -> Path:
    """``~/.pymolrc.py``, which PyMOL runs at startup alongside any other ``~/.pymolrc*`` file."""
    return Path.home() / ".pymolrc.py"


def plugin_path() -> Path:
    """The plugin file PyMOL runs, inside this installation."""
    return Path(__file__).with_name("plugin.py").resolve()


def rc_block(plugin: Path) -> str:
    """The rc-file block that loads ``plugin`` when PyMOL starts.

    PyMOL runs ``~/.pymolrc.py`` inside the ``pymol`` package's namespace, so the block imports the
    plugin as its own module instead of running it there. The module goes into ``sys.modules`` before
    it executes because dataclasses look their module up while being defined. The version check uses
    only old syntax, so an older PyMOL prints why instead of failing to parse the plugin.
    """
    lines = [
        BLOCK_START,
        "# Written by `pymol-hyperpowers install-plugin`, which rewrites this block when re-run.",
        "def _pymol_hp_load(path):",
        "    import sys",
        "    if sys.version_info < (3, 10):",
        "        print('pymol-hyperpowers: not loaded; it needs Python 3.10 or newer, and PyMOL runs '",
        "              + sys.version.split()[0] + '.')",
        "        return",
        "    import importlib.util",
        "    import traceback",
        "    try:",
        f"        spec = importlib.util.spec_from_file_location({MODULE_NAME!r}, path)",
        "        module = importlib.util.module_from_spec(spec)",
        "        sys.modules[spec.name] = module",
        "        spec.loader.exec_module(module)",
        "        module.main()",
        "    except Exception:",
        f"        sys.modules.pop({MODULE_NAME!r}, None)",
        "        traceback.print_exc()",
        "        print('pymol-hyperpowers: the plugin failed to load; the traceback above says why.')",
        # repr: the path becomes a string literal, and a quote or backslash in it must not break the file.
        f"_pymol_hp_load({str(plugin)!r})",
        "del _pymol_hp_load",
        BLOCK_END,
    ]
    return "\n".join(lines) + "\n"


def write_text_atomically(path: Path, text: str) -> None:
    """Replace the contents of ``path`` in one step, so a crash leaves either the old file or the new one.

    A symlinked rc file (from a dotfiles checkout, say) stays a symlink: the file it points to is
    replaced, and keeps its permission bits.
    """
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else NEW_RC_MODE
    handle, temp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    temp = Path(temp_name)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        temp.chmod(mode)
        temp.replace(target)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def block_span(text: str) -> tuple[int, int] | None:
    """Where the managed block sits in ``text``: its start marker up to the end of its end-marker line.

    :returns: ``(start, stop)`` offsets, or None when ``text`` has no block.
    :raises InstallError: When one marker appears without the other after it.
    """
    start = text.find(BLOCK_START)
    end = text.find(BLOCK_END)
    if start == -1 and end == -1:
        return None
    if start == -1 or end < start:
        raise InstallError(
            f"the file has a {BLOCK_START!r} line without a {BLOCK_END!r} line after it, or the reverse; "
            "fix the file by hand, then re-run."
        )
    stop = end + len(BLOCK_END)
    if text.startswith("\n", stop):
        stop += 1
    return start, stop


def install_plugin(rc: Path, plugin: Path) -> str:
    """Write or rewrite the block in ``rc`` so PyMOL loads ``plugin`` at startup.

    :returns: What was done, for the terminal.
    :raises InstallError: When the plugin file is missing or the existing block is malformed.
    :raises OSError: When the rc file cannot be read or written.
    """
    if not plugin.is_file():
        raise InstallError(f"no plugin file at {plugin}; the installation is incomplete.")
    existing = rc.read_text(encoding="utf-8") if rc.exists() else ""
    block = rc_block(plugin)
    span = block_span(existing)
    if span is None:
        if existing and not existing.endswith("\n"):
            existing += "\n"
        text = existing + "\n" + block if existing else block
        verb = "Added"
    else:
        start, stop = span
        text = existing[:start] + block + existing[stop:]
        verb = "Rewrote"
    write_text_atomically(rc, text)
    return (
        f"{verb} the pymol-hyperpowers block in {rc}. At startup PyMOL loads:\n"
        f"  {plugin}\n"
        "Restart PyMOL; its console then names the session, for example:\n"
        '  pymol-hyperpowers: this session is "Franklin" (127.0.0.1:50123)\n'
        "Re-run this command if that path changes, for example after moving the checkout."
    )


def uninstall_plugin(rc: Path) -> str:
    """Remove the block from ``rc``, and the blank line install-plugin put before it.

    :returns: What was done, for the terminal.
    :raises InstallError: When the existing block is malformed.
    :raises OSError: When the rc file cannot be read or written.
    """
    if not rc.exists():
        return f"Nothing to remove: {rc} does not exist."
    existing = rc.read_text(encoding="utf-8")
    span = block_span(existing)
    if span is None:
        return f"Nothing to remove: {rc} has no pymol-hyperpowers block."
    start, stop = span
    before = existing[:start]
    if before.endswith("\n\n"):
        before = before[:-1]
    write_text_atomically(rc, before + existing[stop:])
    return f"Removed the pymol-hyperpowers block from {rc}; the rest of the file is unchanged."


def print_sessions() -> int:
    """Print the live sessions, newest first, one per line."""
    sessions = registry.list_sessions()
    if not sessions:
        print(NO_SESSIONS)
    for session in sessions:
        print(describe(session))
    return 0


def build_parser() -> argparse.ArgumentParser:
    """The argument parser; no command means ``serve``."""
    parser = argparse.ArgumentParser(
        prog="pymol-hyperpowers",
        description="MCP server for PyMOL. With no command it serves MCP over stdio, the way MCP clients start it.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="command")
    commands.add_parser("serve", help="serve MCP over stdio (the default)")
    rc_help = "the rc file to edit (default: ~/.pymolrc.py)"
    install = commands.add_parser("install-plugin", help="load the plugin from ~/.pymolrc.py when PyMOL starts")
    install.add_argument("--pymolrc", type=Path, help=rc_help)
    uninstall = commands.add_parser("uninstall-plugin", help="remove the block install-plugin wrote")
    uninstall.add_argument("--pymolrc", type=Path, help=rc_help)
    commands.add_parser("plugin-path", help="print the path of the plugin file PyMOL runs")
    commands.add_parser("sessions", help="list the PyMOL sessions running the plugin, newest first")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run one command.

    :returns: The process exit status.
    """
    args = build_parser().parse_args(argv)
    command = args.command or "serve"
    if command == "serve":
        build_server().run()
        return 0
    if command == "plugin-path":
        print(plugin_path())
        return 0
    if command == "sessions":
        return print_sessions()
    rc = (args.pymolrc or default_pymolrc()).expanduser()
    try:
        message = install_plugin(rc, plugin_path()) if command == "install-plugin" else uninstall_plugin(rc)
    except (InstallError, OSError) as e:
        print(f"pymol-hyperpowers: {e}", file=sys.stderr)
        return 1
    print(message)
    return 0
```

Nothing in `serve` may print to stdout: stdout carries the MCP messages.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/test_cli.py -v`
Expected: 21 passed. If `test_the_installed_command_serves_mcp_over_stdio` reports the console script missing, run `uv sync` (it creates `.venv/bin/pymol-hyperpowers` from `[project.scripts]`) and re-run.

- [ ] **Step 5: Run the whole suite, lint, format and type-check**

Run: `uv run pytest && uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: all tests pass; no findings.

- [ ] **Step 6: Check the command by hand**

Run: `uv run pymol-hyperpowers --help && uv run pymol-hyperpowers plugin-path && uv run pymol-hyperpowers sessions`
Expected: the help lists `serve`, `install-plugin`, `uninstall-plugin`, `plugin-path` and `sessions`; `plugin-path` prints the absolute path of `src/pymol_hyperpowers/plugin.py`; `sessions` prints the no-sessions message or the sessions of any PyMOL already running the plugin.

- [ ] **Step 7: Commit**

```bash
git add src/pymol_hyperpowers/cli.py tests/unit/test_cli.py
git commit -m "Add the command line: serve, install-plugin, uninstall-plugin, plugin-path, sessions"
```

---

### Task 17: Live tests against real PyMOL, and the README

**Risk tier:** high — adds pytest hooks that change the suite's exit status, which execution trusts as evidence, plus the live tests and the README.

**Depends on:** Task 16

**Files:**
- Create: `tests/data/peptide.pdb`
- Create: `tests/support/live.py`
- Replace: `tests/conftest.py`
- Create: `tests/live/test_live_sessions.py`
- Create: `tests/live/test_live_tools.py`
- Replace: `README.md`

**Interfaces:**
- Consumes: `cli.plugin_path()` (Task 16); `registry.list_sessions(directory, timeout)` and `LiveSession` (Task 11); `app.ToolContext`, `app.build_server` (Task 13); `plugin.STATE_DIR_ENV` (Task 9); `support.mcp_client` helpers (Task 13); the existing fixtures `fake_cmd`, `state_dir`, `start_session`, `plugin_session` (Task 9), which the new conftest keeps unchanged.
- Produces: `support.live` with `DEFAULT_PYMOL: Path`, `STARTUP_TIMEOUT_S = 60.0`, `pymol_executable() -> Path` (skips the test when no PyMOL is found), `class HeadlessPymol(executable: Path, state_dir: Path, log: Path)` with `process`, `log`, `kill()` and `quit()`, and `wait_for_sessions(state_dir: Path, count: int, timeout: float = STARTUP_TIMEOUT_S) -> list[LiveSession]`. In `tests/conftest.py`: `LIVE_PASSED: pytest.StashKey[int]` and `live_requested(config) -> bool`.

Facts established while writing this plan, by running these tests against PyMOL 3.1.9 on macOS:

- `-cqkp` keeps a headless PyMOL running: `-p` reads commands from stdin, so PyMOL runs until stdin closes or reads `quit`. Two sessions start in about 2 s.
- Headless PyMOL runs inside Claude Code's Bash sandbox, so the live tests need no sandbox exception. The `network` test downloads from `files.rcsb.org` (with `files.wwpdb.org` mirrors), which the sandbox blocks; run that one test outside it, or skip it.
- PyMOL's `quit` (and stdin closing under `-p`) exits through `_cmd.quit` without running Python's `atexit` handlers, so the plugin's exit handler does not remove its file then. The next listing finds the PID gone and prunes the file; `test_a_session_that_quit_is_pruned_at_the_next_listing` covers this. A headless script that ends without `quit` does run the exit handler.
- `cealign` refuses the 12-residue peptide ("target selection is too short"), so the alignment test builds a 30-residue helix with `fab`.
- A missing object makes `count_atoms` raise, and a failed download makes `fetch` return -1 (the behaviours Task 15 relies on).

`tests/data/peptide.pdb` was made with `fab ACDEFGHIKLMN, pep, ss=1, chain=A` followed by `remove hydro`: 12 residues, chain A, 94 atoms.

- [ ] **Step 1: Add the test structure**

Create `tests/data/peptide.pdb`:

```text
ATOM      1  N   ALA A   1      -0.677  -1.230  -0.491  1.00  0.00           N  
ATOM      2  CA  ALA A   1      -0.001   0.064  -0.491  1.00  0.00           C  
ATOM      3  C   ALA A   1       1.499  -0.110  -0.491  1.00  0.00           C  
ATOM      4  O   ALA A   1       2.233   0.524  -1.257  1.00  0.00           O  
ATOM      5  CB  ALA A   1      -0.509   0.856   0.727  1.00  0.00           C  
ATOM      6  N   CYS A   2       2.031  -0.947   0.335  1.00  0.00           N  
ATOM      7  CA  CYS A   2       3.482  -1.116   0.336  1.00  0.00           C  
ATOM      8  C   CYS A   2       3.980  -1.517  -1.032  1.00  0.00           C  
ATOM      9  O   CYS A   2       4.956  -0.967  -1.564  1.00  0.00           O  
ATOM     10  CB  CYS A   2       3.855  -2.142   1.423  1.00  0.00           C  
ATOM     11  SG  CYS A   2       5.649  -2.263   1.600  1.00  0.00           S  
ATOM     12  N   ASP A   3       3.373  -2.462  -1.667  1.00  0.00           N  
ATOM     13  CA  ASP A   3       3.855  -2.851  -2.989  1.00  0.00           C  
ATOM     14  C   ASP A   3       3.868  -1.670  -3.930  1.00  0.00           C  
ATOM     15  O   ASP A   3       4.846  -1.413  -4.649  1.00  0.00           O  
ATOM     16  CB  ASP A   3       2.995  -4.010  -3.566  1.00  0.00           C  
ATOM     17  CG  ASP A   3       3.449  -4.557  -4.927  1.00  0.00           C  
ATOM     18  OD1 ASP A   3       4.670  -4.638  -5.173  1.00  0.00           O  
ATOM     19  OD2 ASP A   3       2.579  -4.863  -5.768  1.00  0.00           O1-
ATOM     20  N   GLU A   4       2.831  -0.904  -3.987  1.00  0.00           N  
ATOM     21  CA  GLU A   4       2.844   0.238  -4.896  1.00  0.00           C  
ATOM     22  C   GLU A   4       4.010   1.150  -4.602  1.00  0.00           C  
ATOM     23  O   GLU A   4       4.747   1.585  -5.499  1.00  0.00           O  
ATOM     24  CB  GLU A   4       1.502   1.016  -4.780  1.00  0.00           C  
ATOM     25  CG  GLU A   4       1.346   2.244  -5.735  1.00  0.00           C  
ATOM     26  CD  GLU A   4       0.086   3.084  -5.630  1.00  0.00           C  
ATOM     27  OE1 GLU A   4      -0.814   2.790  -4.819  1.00  0.00           O  
ATOM     28  OE2 GLU A   4       0.014   4.078  -6.382  1.00  0.00           O1-
ATOM     29  N   PHE A   5       4.246   1.489  -3.380  1.00  0.00           N  
ATOM     30  CA  PHE A   5       5.374   2.371  -3.095  1.00  0.00           C  
ATOM     31  C   PHE A   5       6.665   1.785  -3.614  1.00  0.00           C  
ATOM     32  O   PHE A   5       7.490   2.471  -4.280  1.00  0.00           O  
ATOM     33  CB  PHE A   5       5.504   2.593  -1.558  1.00  0.00           C  
ATOM     34  CG  PHE A   5       4.279   3.187  -0.845  1.00  0.00           C  
ATOM     35  CD1 PHE A   5       3.282   2.334  -0.358  1.00  0.00           C  
ATOM     36  CD2 PHE A   5       4.116   4.570  -0.734  1.00  0.00           C  
ATOM     37  CE1 PHE A   5       2.129   2.858   0.217  1.00  0.00           C  
ATOM     38  CE2 PHE A   5       2.966   5.094  -0.149  1.00  0.00           C  
ATOM     39  CZ  PHE A   5       1.973   4.238   0.324  1.00  0.00           C  
ATOM     40  N   GLY A   6       6.934   0.547  -3.370  1.00  0.00           N  
ATOM     41  CA  GLY A   6       8.183  -0.019  -3.872  1.00  0.00           C  
ATOM     42  C   GLY A   6       8.281   0.133  -5.370  1.00  0.00           C  
ATOM     43  O   GLY A   6       9.304   0.553  -5.919  1.00  0.00           O  
ATOM     44  N   HIS A   7       7.266  -0.185  -6.099  1.00  0.00           N  
ATOM     45  CA  HIS A   7       7.360  -0.038  -7.549  1.00  0.00           C  
ATOM     46  C   HIS A   7       7.706   1.382  -7.929  1.00  0.00           C  
ATOM     47  O   HIS A   7       8.592   1.644  -8.756  1.00  0.00           O  
ATOM     48  CB  HIS A   7       5.983  -0.424  -8.114  1.00  0.00           C  
ATOM     49  CG  HIS A   7       6.057  -1.598  -9.044  1.00  0.00           C  
ATOM     50  CD2 HIS A   7       5.915  -2.910  -8.611  1.00  0.00           C  
ATOM     51  ND1 HIS A   7       6.270  -1.538 -10.420  1.00  0.00           N  
ATOM     52  CE1 HIS A   7       6.244  -2.850 -10.716  1.00  0.00           C  
ATOM     53  NE2 HIS A   7       6.036  -3.732  -9.701  1.00  0.00           N  
ATOM     54  N   ILE A   8       7.061   2.352  -7.375  1.00  0.00           N  
ATOM     55  CA  ILE A   8       7.395   3.725  -7.742  1.00  0.00           C  
ATOM     56  C   ILE A   8       8.856   4.011  -7.493  1.00  0.00           C  
ATOM     57  O   ILE A   8       9.569   4.574  -8.337  1.00  0.00           O  
ATOM     58  CB  ILE A   8       6.457   4.764  -7.003  1.00  0.00           C  
ATOM     59  CG1 ILE A   8       4.928   4.484  -7.155  1.00  0.00           C  
ATOM     60  CG2 ILE A   8       6.726   6.238  -7.438  1.00  0.00           C  
ATOM     61  CD1 ILE A   8       4.002   5.267  -6.201  1.00  0.00           C  
ATOM     62  N   LYS A   9       9.379   3.659  -6.367  1.00  0.00           N  
ATOM     63  CA  LYS A   9      10.793   3.935  -6.126  1.00  0.00           C  
ATOM     64  C   LYS A   9      11.657   3.306  -7.193  1.00  0.00           C  
ATOM     65  O   LYS A   9      12.565   3.934  -7.757  1.00  0.00           O  
ATOM     66  CB  LYS A   9      11.187   3.417  -4.716  1.00  0.00           C  
ATOM     67  CG  LYS A   9      12.654   3.732  -4.332  1.00  0.00           C  
ATOM     68  CD  LYS A   9      13.097   3.179  -2.974  1.00  0.00           C  
ATOM     69  CE  LYS A   9      14.582   3.499  -2.758  1.00  0.00           C  
ATOM     70  NZ  LYS A   9      14.970   3.125  -1.387  1.00  0.00           N1+
ATOM     71  N   LEU A  10      11.443   2.079  -7.528  1.00  0.00           N  
ATOM     72  CA  LEU A  10      12.279   1.472  -8.560  1.00  0.00           C  
ATOM     73  C   LEU A  10      12.214   2.265  -9.844  1.00  0.00           C  
ATOM     74  O   LEU A  10      13.234   2.572 -10.479  1.00  0.00           O  
ATOM     75  CB  LEU A  10      11.863  -0.007  -8.800  1.00  0.00           C  
ATOM     76  CG  LEU A  10      11.901  -0.982  -7.591  1.00  0.00           C  
ATOM     77  CD1 LEU A  10      11.567  -2.408  -8.052  1.00  0.00           C  
ATOM     78  CD2 LEU A  10      13.258  -0.976  -6.866  1.00  0.00           C  
ATOM     79  N   MET A  11      11.063   2.634 -10.293  1.00  0.00           N  
ATOM     80  CA  MET A  11      10.999   3.401 -11.534  1.00  0.00           C  
ATOM     81  C   MET A  11      11.821   4.662 -11.434  1.00  0.00           C  
ATOM     82  O   MET A  11      12.610   5.005 -12.329  1.00  0.00           O  
ATOM     83  CB  MET A  11       9.519   3.728 -11.875  1.00  0.00           C  
ATOM     84  CG  MET A  11       8.603   2.514 -12.140  1.00  0.00           C  
ATOM     85  SD  MET A  11       7.024   3.073 -12.798  1.00  0.00           S  
ATOM     86  CE  MET A  11       6.103   1.540 -12.618  1.00  0.00           C  
ATOM     87  N   ASN A  12      11.701   5.407 -10.388  1.00  0.00           N  
ATOM     88  CA  ASN A  12      12.497   6.627 -10.292  1.00  0.00           C  
ATOM     89  C   ASN A  12      13.972   6.321 -10.411  1.00  0.00           C  
ATOM     90  O   ASN A  12      14.389   5.175 -10.566  1.00  0.00           O  
ATOM     91  CB  ASN A  12      12.190   7.343  -8.945  1.00  0.00           C  
ATOM     92  CG  ASN A  12      10.728   7.715  -8.675  1.00  0.00           C  
ATOM     93  ND2 ASN A  12      10.227   8.769  -9.260  1.00  0.00           N  
ATOM     94  OD1 ASN A  12      10.010   7.045  -7.947  1.00  0.00           O  
TER   
END
```

- [ ] **Step 2: Add the headless PyMOL helper**

Create `tests/support/live.py`:

```python
"""Real headless PyMOL processes running the plugin, for the live tests."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

from pymol_hyperpowers import cli, plugin, registry
from pymol_hyperpowers.registry import LiveSession

DEFAULT_PYMOL = Path.home() / "Applications" / "PyMOL.app" / "Contents" / "MacOS" / "MacPyMOL"
STARTUP_TIMEOUT_S = 60.0


def pymol_executable() -> Path:
    """``$PYMOL_HP_PYMOL``, else the default macOS install; skips the test when neither exists."""
    raw = os.environ.get("PYMOL_HP_PYMOL", "").strip()
    path = Path(raw).expanduser() if raw else DEFAULT_PYMOL
    if not path.is_file():
        pytest.skip(f"no PyMOL at {path}; set PYMOL_HP_PYMOL")
    return path


class HeadlessPymol:
    """One headless PyMOL running the plugin.

    ``-p`` makes PyMOL read commands from stdin, so it runs until stdin closes or reads ``quit``;
    ``-r`` runs the plugin in PyMOL's ``__main__`` namespace, which starts it.
    """

    def __init__(self, executable: Path, state_dir: Path, log: Path) -> None:
        env = {**os.environ, plugin.STATE_DIR_ENV: str(state_dir)}
        env.pop("PYMOL_HP_AUTOSTART", None)
        self.log = log
        with log.open("wb") as out:
            # Output goes to a file: an unread pipe would block PyMOL once its buffer filled.
            self.process = subprocess.Popen(
                [str(executable), "-cqkp", "-r", str(cli.plugin_path())],
                stdin=subprocess.PIPE,
                stdout=out,
                stderr=subprocess.STDOUT,
                env=env,
            )

    def kill(self) -> None:
        """End PyMOL at once, as a crash would."""
        self.process.kill()
        self.process.wait(10)

    def quit(self) -> None:
        """Ask PyMOL to quit; kill it if it has not exited within 10 s."""
        if self.process.poll() is not None:
            return
        try:
            assert self.process.stdin is not None
            self.process.stdin.write(b"quit\n")
            self.process.stdin.close()
            self.process.wait(10)
        except (OSError, subprocess.TimeoutExpired):
            self.kill()


def wait_for_sessions(state_dir: Path, count: int, timeout: float = STARTUP_TIMEOUT_S) -> list[LiveSession]:
    """Poll the registry until ``count`` live sessions are listed.

    :returns: The live sessions, newest first.
    """
    deadline = time.monotonic() + timeout
    while True:
        sessions = registry.list_sessions(state_dir / "sessions")
        if len(sessions) >= count:
            return sessions
        if time.monotonic() > deadline:
            names = [session.address.name for session in sessions]
            raise AssertionError(f"{count} sessions did not start within {timeout:.0f} s; listed: {names}")
        time.sleep(0.2)
```

- [ ] **Step 3: Make a live run with no passing live test fail**

Replace `tests/conftest.py` with:

```python
"""Shared pytest configuration: opt-in markers, the fake PyMOL, in-process plugin sessions, the live rule."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from pymol_hyperpowers import plugin
from support.fake_pymol import FakeCmd, install_fake_pymol

LIVE_PASSED = pytest.StashKey[int]()


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--run-network", action="store_true", default=False, help="run tests that contact RCSB")


def pytest_configure(config: pytest.Config) -> None:
    config.stash[LIVE_PASSED] = 0


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--run-network"):
        return
    skip = pytest.mark.skip(reason="needs --run-network")
    for item in items:
        if "network" in item.keywords:
            item.add_marker(skip)


def live_requested(config: pytest.Config) -> bool:
    """Whether the -m expression selects live tests, as ``-m live`` does and the default ``not live`` does not."""
    return re.search(r"(?<!not )\blive\b", config.getoption("markexpr") or "") is not None


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Iterator[None]:
    report = yield
    if report.when == "call" and report.passed and "live" in item.keywords:
        item.config.stash[LIVE_PASSED] += 1
    return report


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    # A live run where every test skipped (no PyMOL found, say) proves nothing, so it fails.
    if live_requested(session.config) and session.config.stash[LIVE_PASSED] == 0:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter: Any, exitstatus: int, config: pytest.Config) -> None:
    if live_requested(config) and config.stash[LIVE_PASSED] == 0:
        terminalreporter.write_sep(
            "=", "-m live ran no passing live test; set PYMOL_HP_PYMOL to a PyMOL executable", red=True
        )


@pytest.fixture
def fake_cmd(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeCmd]:
    """A fake ``pymol.cmd`` installed for the plugin, with its fake main thread running."""
    fake = FakeCmd()
    install_fake_pymol(monkeypatch, fake)
    fake.start_main_thread()
    yield fake
    fake.release.set()
    session = getattr(fake, "_pymol_hp_session", None)
    if session is not None:
        session.stop()
    fake.stop_main_thread()


@pytest.fixture
def state_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A private ``PYMOL_HP_STATE_DIR``, seen by the plugin and the server alike."""
    directory = tmp_path / "state"
    monkeypatch.setenv(plugin.STATE_DIR_ENV, str(directory))
    return directory


@pytest.fixture
def start_session(fake_cmd: FakeCmd, state_dir: Path) -> Iterator[Callable[..., plugin.PluginSession]]:
    """Start in-process plugin sessions on the fake PyMOL; each one is stopped afterwards."""
    started: list[plugin.PluginSession] = []

    def start(**kwargs: Any) -> plugin.PluginSession:
        session = plugin.PluginSession(**kwargs)
        assert session.start()
        started.append(session)
        return session

    yield start
    for session in started:
        session.stop()


@pytest.fixture
def plugin_session(start_session: Callable[..., plugin.PluginSession]) -> plugin.PluginSession:
    """One in-process plugin session on the fake PyMOL."""
    return start_session()
```

- [ ] **Step 4: Check the rule before any live test exists**

Run: `uv run pytest -m live; echo "exit $?"`
Expected: every test deselected (`305 deselected`), the line `-m live ran no passing live test; set PYMOL_HP_PYMOL to a PyMOL executable`, and `exit 1`. Then run `uv run pytest` and expect every unit test to pass with exit status 0: the rule applies only when `-m` selects live tests.

- [ ] **Step 5: Write the live session tests**

Create `tests/live/test_live_sessions.py`:

```python
import pytest

from pymol_hyperpowers import app
from support.live import HeadlessPymol, pymol_executable, wait_for_sessions
from support.mcp_client import tool_error, tool_value

pytestmark = pytest.mark.live


@pytest.fixture
def two_pymols(state_dir, tmp_path):
    executable = pymol_executable()
    pymols = []
    try:
        pymols.append(HeadlessPymol(executable, state_dir, tmp_path / "first.log"))
        [first] = wait_for_sessions(state_dir, 1)
        pymols.append(HeadlessPymol(executable, state_dir, tmp_path / "second.log"))
        yield pymols, first.address.name
    finally:
        for pymol in pymols:
            pymol.quit()


@pytest.fixture
def server():
    context = app.ToolContext()
    yield app.build_server(context)
    context.pool.close_all()


def test_two_sessions_get_distinct_names_and_list_newest_first(two_pymols, state_dir):
    _, first = two_pymols
    sessions = wait_for_sessions(state_dir, 2)
    names = [session.address.name for session in sessions]
    assert len(set(names)) == 2
    assert names[1] == first


def test_an_ambiguous_call_asks_and_use_session_selects(two_pymols, state_dir, server):
    _, first = two_pymols
    second = next(s.address.name for s in wait_for_sessions(state_dir, 2) if s.address.name != first)
    text = tool_error(server, "count_atoms", {})
    assert "2 PyMOL sessions are open" in text
    assert first in text
    assert second in text
    assert tool_value(server, "use_session", {"name": first.lower()})["name"] == first
    tool_value(server, "do", {"command": "fragment ala"})
    assert tool_value(server, "count_atoms", {}) == 10
    tool_value(server, "use_session", {"name": second})
    assert tool_value(server, "count_atoms", {}) == 0


def test_a_killed_session_is_pruned(two_pymols, state_dir):
    pymols, first = two_pymols
    wait_for_sessions(state_dir, 2)
    pymols[0].kill()
    names = [session.address.name for session in wait_for_sessions(state_dir, 1)]
    assert first not in names
    assert not (state_dir / "sessions" / f"{first}.json").exists()


def test_a_session_that_quit_is_pruned_at_the_next_listing(two_pymols, state_dir):
    # PyMOL's quit exits without running Python's atexit handlers, so the plugin cannot remove
    # its own file; the next listing finds the PID gone and prunes it.
    pymols, first = two_pymols
    wait_for_sessions(state_dir, 2)
    pymols[0].quit()
    assert first not in [session.address.name for session in wait_for_sessions(state_dir, 1)]
    assert not (state_dir / "sessions" / f"{first}.json").exists()
```

- [ ] **Step 6: Write the live tool tests (every tool once)**

Create `tests/live/test_live_tools.py`:

```python
import base64
from pathlib import Path

import pytest

from pymol_hyperpowers import app, plugin
from support.live import HeadlessPymol, pymol_executable, wait_for_sessions
from support.mcp_client import call_tool, error_text, tool_error, tool_value

pytestmark = pytest.mark.live

PEPTIDE = Path(__file__).resolve().parents[1] / "data" / "peptide.pdb"  # 12 residues, ACDEFGHIKLMN, chain A, 94 atoms
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """One headless PyMOL for the module, with the peptide loaded, behind an in-process MCP server."""
    executable = pymol_executable()
    root = tmp_path_factory.mktemp("live-tools")
    state = root / "state"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv(plugin.STATE_DIR_ENV, str(state))
        pymol = HeadlessPymol(executable, state, root / "pymol.log")
        context = app.ToolContext()
        try:
            wait_for_sessions(state, 1)
            server = app.build_server(context)
            assert tool_value(server, "load", {"filename": str(PEPTIDE)}) == "peptide"
            yield server
        finally:
            context.pool.close_all()
            pymol.quit()


def test_session_tools(server):
    [listed] = tool_value(server, "list_sessions")
    assert "peptide" in listed["objects"]
    assert tool_value(server, "use_session", {"name": listed["name"]})["selected"] is True
    status = tool_value(server, "status")
    assert status["session"] == listed["name"]
    assert "peptide" in status["objects"]


def test_do_and_run(server):
    result = tool_value(server, "do", {"command": "hide everything\nshow cartoon, peptide\ncolor red, resi 1"})
    assert result["warnings"] == []
    assert "colr" in tool_error(server, "do", {"command": "colr red, peptide"})
    assert tool_value(server, "run", {"code": "n = cmd.count_atoms('peptide')", "return_expr": "n"})["value"] == 94


def test_query_tools(server):
    rows = tool_value(server, "iterate", {"selection": "peptide and name CA", "properties": ["resn", "resi"]})
    assert len(rows) == 12
    assert rows[0] == {"resn": "ALA", "resi": "1"}
    assert tool_value(server, "alter", {"selection": "peptide", "expression": "b=1.0"}) == 94
    model = tool_value(server, "get_model", {"selection": "peptide and resi 1"})
    assert model["n_atoms"] == len(model["atoms"]) == 5
    assert "ACDEFGHIKLMN" in tool_value(server, "get_fastastr", {"selection": "peptide"}).replace("\n", "")
    coords = tool_value(server, "get_coords", {"selection": "peptide and name CA"})
    assert len(coords) == 12
    assert all(len(xyz) == 3 for xyz in coords)
    assert tool_value(server, "get_chains", {"selection": "peptide"}) == ["A"]
    assert "peptide" in tool_value(server, "get_names")
    assert "peptide" in tool_value(server, "get_object_list")
    assert tool_value(server, "count_atoms", {"selection": "peptide"}) == 94
    assert tool_value(server, "count_states", {"selection": "peptide"}) == 1
    extent = tool_value(server, "get_extent", {"selection": "peptide"})
    assert len(extent["min"]) == len(extent["max"]) == 3
    assert tool_value(server, "select", {"name": "cas", "selection": "peptide and name CA"}) == 12


def test_geometry_tools(server):
    n, ca, c = "peptide///1/N", "peptide///1/CA", "peptide///1/C"
    assert 1.3 < tool_value(server, "get_distance", {"atom1": n, "atom2": ca}) < 1.6
    assert 100 < tool_value(server, "get_angle", {"atom1": n, "atom2": ca, "atom3": c}) < 120
    dihedral = tool_value(server, "get_dihedral", {"atom1": n, "atom2": ca, "atom3": c, "atom4": "peptide///2/N"})
    assert -180 <= dihedral <= 180
    assert tool_value(server, "get_area", {"selection": "peptide"}) > 0


def test_alignment_tools(server):
    # CE refuses a chain as short as the 12-residue peptide, so this builds a 30-residue helix.
    build = "fab ACDEFGHIKLMNPQRSTVWYACDEFGHIKL, helix, ss=1\ncreate copy, helix\ntranslate [5, 0, 0], copy"
    tool_value(server, "do", {"command": build})
    aligned = tool_value(server, "align", {"mobile": "copy", "target": "helix"})
    assert aligned["rmsd_refined"] < 0.01
    assert aligned["n_atoms_refined"] > 0
    assert tool_value(server, "cealign", {"target": "helix", "mobile": "copy"})["RMSD"] < 0.01
    assert tool_value(server, "rms", {"mobile": "copy", "target": "helix"}) < 0.01


def test_rms_on_an_empty_selection_is_refused_and_pymol_survives(server):
    empty = "peptide and resn TRP"  # the peptide has no tryptophan
    assert "matches no atoms" in tool_error(server, "rms", {"mobile": empty, "target": "peptide"})
    assert tool_value(server, "count_atoms", {"selection": "peptide"}) == 94


def test_view_tools(server):
    view = tool_value(server, "get_view")
    assert len(view) == 18
    tool_value(server, "set_view", {"view": view})
    assert tool_value(server, "get_view") == pytest.approx(view)


def test_file_tools(server, tmp_path):
    saved = tool_value(server, "save", {"filename": str(tmp_path / "out.pdb"), "selection": "peptide"})
    assert "ATOM" in Path(saved).read_text()
    assert tool_value(server, "load", {"filename": saved, "object_name": "reloaded"}) == "reloaded"
    assert tool_value(server, "count_atoms", {"selection": "reloaded"}) == 94
    session = tool_value(server, "save", {"filename": str(tmp_path / "all.pse")})
    assert Path(session).stat().st_size > 0


def test_image_tools(server, tmp_path):
    written = tool_value(server, "render", {"filename": str(tmp_path / "view"), "width": 200, "height": 150})
    assert written.endswith("view.png")
    assert Path(written).read_bytes().startswith(PNG_MAGIC)
    result = call_tool(server, "screenshot", {"width": 200, "height": 150})
    assert not result.is_error, error_text(result)
    assert base64.b64decode(result.content[0].data).startswith(PNG_MAGIC)


@pytest.mark.network
def test_fetch_from_rcsb(server, tmp_path):
    assert tool_value(server, "fetch", {"code": "1ubq", "path": str(tmp_path)}) == "1ubq"
    assert tool_value(server, "count_atoms", {"selection": "1ubq"}) > 0
```

- [ ] **Step 7: Run the live tests**

Run: `uv run pytest -m live -v`
Expected: 13 passed, 1 skipped (`test_fetch_from_rcsb`, which needs `--run-network`). If PyMOL is not at `~/Applications/PyMOL.app/Contents/MacOS/MacPyMOL`, set `PYMOL_HP_PYMOL` to its executable; every test skipping and the run exiting 1 means PyMOL was not found. Each headless PyMOL's output is in its `.log` file under the test's temp directory.

Then run: `PYMOL_HP_PYMOL=/nonexistent uv run pytest -m live; echo "exit $?"`
Expected: 14 skipped, the no-passing-live-test line, and `exit 1`.

- [ ] **Step 8: Run the network test where RCSB is reachable**

Run: `uv run pytest -m live --run-network -k fetch -v`
Expected: 1 passed. Inside Claude Code's Bash sandbox it fails with "fetch loaded nothing for 1ubq" because the sandbox blocks `files.rcsb.org`; run it outside the sandbox or leave it for a machine with access, and say which in the task report.

- [ ] **Step 9: Write the README**

Replace `README.md` with:

````markdown
# pymol-hyperpowers

An MCP server and PyMOL plugin that let agents in Claude Code, Codex and Antigravity control any open PyMOL session.

Each PyMOL that runs the plugin announces itself under a scientist's name when it starts:

```
pymol-hyperpowers: this session is "Franklin" (127.0.0.1:50123)
```

The window title shows the same name. An agent lists the open sessions (newest first) with `list_sessions` and picks one with `use_session`. With one session open, tools use it without asking; with several open and none chosen, a tool call fails with the list and asks the agent to choose or to ask you.

The package contains no prescriptive science. It gives an agent PyMOL's commands and data, and leaves the science to the agent and to you.

## Install

Requires [uv](https://docs.astral.sh/uv/) and PyMOL 3 (which embeds Python 3.10 or newer).

```bash
uv tool install --editable /path/to/pymol-hyperpowers
pymol-hyperpowers install-plugin
```

`install-plugin` adds a marked block to `~/.pymolrc.py` that loads the plugin from this checkout whenever PyMOL starts; restart PyMOL afterwards. Re-run it if the checkout moves (it rewrites the block in place). `uninstall-plugin` removes the block and leaves the rest of the file alone. Your `~/.pymolrc` is not touched; PyMOL reads every `~/.pymolrc*` file. Both commands take `--pymolrc PATH` to edit another file.

To start the plugin in one PyMOL without the rc block, run `pymol -r "$(pymol-hyperpowers plugin-path)"`.

## Register the server with your agent

```bash
claude mcp add --scope user pymol -- ~/.local/bin/pymol-hyperpowers
codex mcp add pymol -- ~/.local/bin/pymol-hyperpowers
agy mcp add pymol ~/.local/bin/pymol-hyperpowers
```

`pymol-hyperpowers sessions` prints the sessions the server can see, newest first, for checking from a terminal.

### Coexistence with agentic-pymol

The two plugins use different rc files, ports and state directories, so both can run in one PyMOL. They clash only on the MCP server name `pymol`: when switching, remove agentic-pymol's registration first (for example `claude mcp remove pymol`), or register this server under another name, such as `pymol-hp`, while you try it.

## Tools

| Group | Tools |
|---|---|
| Sessions | `list_sessions`, `use_session`, `status` |
| Commands | `do` (PyMOL command language, one command per line), `run` (Python inside PyMOL) |
| Query | `iterate`, `alter`, `get_model`, `get_fastastr`, `get_coords`, `get_chains`, `get_names`, `get_object_list`, `count_atoms`, `count_states`, `get_extent`, `select` |
| Geometry | `get_distance`, `get_angle`, `get_dihedral`, `get_area` |
| Alignment | `align`, `cealign`, `rms` |
| View | `get_view`, `set_view` |
| Files | `fetch`, `load`, `save` |
| Images | `render` (PNG file), `screenshot` (PNG returned to the agent) |

Display work (`show`, `color`, `label`, settings, scenes, movies) goes through `do`. `run` executes arbitrary Python inside PyMOL with your permissions.

## PyMOL commands

- `mcp_status`: the session name, port, state file and connected clients.
- `mcp_stop`: stop listening and revoke every agent's access to this PyMOL.
- `mcp_start`: listen again, under a new name.

The plugin listens on 127.0.0.1 only, and every request must carry the session's token, which is stored in a file only your user can read.

## Configuration

| Variable | Side | Default | Effect |
|---|---|---|---|
| `PYMOL_HP_STATE_DIR` | both | `$XDG_STATE_HOME/pymol-hyperpowers` or `~/.local/state/pymol-hyperpowers` | parent of `sessions/` |
| `PYMOL_HP_AUTOSTART` | plugin | `1` | `0` loads without listening |
| `PYMOL_HP_MAIN_THREAD_START_TIMEOUT` | plugin | `120` s | how long a `do` or `run` waits for the main thread to start it |
| `PYMOL_HP_MAX_OUTPUT_CHARS` | plugin | `8000` | output kept from `do` and `run` |
| `PYMOL_HP_APP_NAP_IDLE_S` | plugin | `900` s | App Nap guard idle release; `0` disables |
| `PYMOL_HP_TIMEOUT` | server | `60` s | default per-call timeout |
| `PYMOL_HP_SLOW_TIMEOUT` | server | `600` s | timeout for `do`, `run`, `render`, `save`, `fetch`, `load` and ray-traced screenshots |
| `PYMOL_HP_MAX_IMAGE_BYTES` | server | `3500000` | largest inline screenshot |
| `PYMOL_HP_PYMOL` | live tests | `~/Applications/PyMOL.app/Contents/MacOS/MacPyMOL` | PyMOL executable for live tests |

## Development

```bash
uv sync
uv python install 3.10                 # a test compiles and runs plugin.py under PyMOL's Python version
uv run pytest                          # unit tests; no PyMOL needed
uv run pytest -m live                  # starts headless PyMOLs; set PYMOL_HP_PYMOL if PyMOL is elsewhere
uv run pytest -m live --run-network    # adds a fetch from RCSB
uv run ruff format src tests && uv run ruff check src tests && uv run mypy
```

`pytest -m live` fails when no live test passed, so a run that found no PyMOL does not look like a pass.

Bump versions with `vrzn bump patch` (or `minor`, `major`); it keeps `pyproject.toml` and the plugin's `PLUGIN_VERSION` in step. Change `PROTOCOL_VERSION` (in both `protocol.py` and `plugin.py`) only when the wire format changes.

### Manual GUI checklist

The live tests run headless PyMOL. Check these by hand in the GUI before a release:

1. The window title shows the session name.
2. From an agent, `do` with a window-touching command (for example `viewport 800, 600`) and `screenshot` with `ray=False` both work while the GUI is open.
3. A ray-traced `render` with PyMOL in the background finishes in roughly the time it takes in the foreground (the App Nap guard).
4. Two GUI PyMOLs started seconds apart get distinct names, and both appear in `list_sessions`.
5. In each of Claude Code, Codex and Antigravity, `list_sessions` shows the open PyMOLs.
````

- [ ] **Step 10: Run the whole suite, lint, format and type-check**

Run: `uv run pytest && uv run ruff format src tests && uv run ruff check src tests && uv run mypy`
Expected: all unit tests pass and the live tests are deselected; no findings.

- [ ] **Step 11: Commit**

```bash
git add tests/data/peptide.pdb tests/support/live.py tests/conftest.py tests/live README.md
git commit -m "Add live tests against headless PyMOL and the README"
```
