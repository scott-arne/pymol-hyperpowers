"""Command line: serve MCP over stdio (the default), manage the ~/.pymolrc.py block, list sessions."""

from __future__ import annotations

import argparse
import ast
import os
import stat
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from pymol_hyperpowers import __version__, claims, registry
from pymol_hyperpowers.app import build_server
from pymol_hyperpowers.selection import NO_SESSIONS, describe

# The block points into one installation, so install-plugin rewrites it on every run instead of
# appending another copy; these markers find it.
BLOCK_START = "# >>> pymol-hyperpowers >>>"
BLOCK_END = "# <<< pymol-hyperpowers <<<"
MODULE_NAME = "pymol_hyperpowers_plugin"
LOAD_CALL = "_pymol_hp_load"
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
        f"def {LOAD_CALL}(path):",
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
        f"{LOAD_CALL}({str(plugin)!r})",
        f"del {LOAD_CALL}",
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
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        temp.chmod(mode)
        temp.replace(target)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def block_span(text: str) -> tuple[int, int] | None:
    """Where the managed block sits in ``text``: its start-marker line through its end-marker line.

    A marker counts only as a whole line, so marker text inside a string or a longer comment is
    ordinary content. The span includes the end-marker line's own ending (``\\n`` or ``\\r\\n``).

    :returns: ``(start, stop)`` offsets, or None when ``text`` has no marker line.
    :raises InstallError: When the marker lines are not exactly one start line followed by one end line.
    """
    starts: list[int] = []
    ends: list[int] = []
    end_lines: list[int] = []
    offset = 0
    for line in text.split("\n"):
        # Offsets are taken before the "\r" is stripped so a CRLF ending stays inside the span.
        stop = offset + len(line) + 1
        content = line.removesuffix("\r")
        if content == BLOCK_START:
            starts.append(offset)
        elif content == BLOCK_END:
            end_lines.append(offset)
            ends.append(min(stop, len(text)))
        offset = stop
    if not starts and not ends:
        return None
    if len(starts) != 1 or len(ends) != 1 or end_lines[0] < starts[0]:
        raise InstallError(
            f"the file needs exactly one {BLOCK_START!r} line followed by one {BLOCK_END!r} line, "
            "and does not have that; fix the file by hand, then re-run."
        )
    return starts[0], ends[0]


def read_rc(rc: Path) -> str:
    """Read ``rc`` without translating line endings, so that rewriting it keeps every byte outside the block.

    :raises InstallError: When the file is not valid UTF-8; no other encoding is guessed.
    :raises OSError: When the file cannot be read.
    """
    try:
        with rc.open(encoding="utf-8", newline="") as handle:
            return handle.read()
    except UnicodeDecodeError as e:
        raise InstallError(f"{rc} is not valid UTF-8 ({e.reason}); nothing was changed.") from e


def install_plugin(rc: Path, plugin: Path) -> str:
    """Write or rewrite the block in ``rc`` so PyMOL loads ``plugin`` at startup.

    :returns: What was done, for the terminal.
    :raises InstallError: When the plugin file is missing, or the rc file's block is malformed or it is not UTF-8.
    :raises OSError: When the rc file cannot be read or written.
    """
    if not plugin.is_file():
        raise InstallError(f"no plugin file at {plugin}; the installation is incomplete.")
    existing = read_rc(rc) if rc.exists() else ""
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


def recorded_plugin(block: str) -> Path | None:
    """The plugin path a block written by :func:`rc_block` loads, or None when the block names none."""
    for line in block.splitlines():
        if line.startswith(f"{LOAD_CALL}(") and line.endswith(")"):
            try:
                value = ast.literal_eval(line[len(LOAD_CALL) + 1 : -1])
            except (ValueError, SyntaxError):
                return None
            return Path(value) if isinstance(value, str) else None
    return None


def repair_plugin_block(rc: Path, plugin: Path) -> str | None:
    """Point the block in ``rc`` at ``plugin`` when the plugin file it loads no longer exists.

    The block names a file inside one installation, and that path includes the Python minor
    version, so reinstalling the tool on another Python leaves PyMOL loading a file that is gone.
    A block whose file still exists is left alone: it may name a checkout on purpose.

    :returns: What was done, for the server's stderr, or None when nothing changed.
    :raises InstallError: When the rc file's block is malformed or it is not UTF-8.
    :raises OSError: When the rc file cannot be read or written.
    """
    if not rc.exists():
        return None
    existing = read_rc(rc)
    span = block_span(existing)
    if span is None:
        return None
    start, stop = span
    recorded = recorded_plugin(existing[start:stop])
    if recorded is None or recorded.exists():
        return None
    write_text_atomically(rc, existing[:start] + rc_block(plugin) + existing[stop:])
    return (
        f"pymol-hyperpowers: the plugin file {rc} loaded is gone ({recorded}); "
        f"it now loads {plugin}. Restart PyMOL to load it."
    )


def repair_default_block() -> None:
    """Repair the default rc file's block at server startup, reporting on stderr and never failing."""
    try:
        message = repair_plugin_block(default_pymolrc(), plugin_path())
    except (InstallError, OSError) as e:
        message = f"pymol-hyperpowers: could not check the plugin block in {default_pymolrc()}: {e}"
    if message:
        print(message, file=sys.stderr)


def uninstall_plugin(rc: Path) -> str:
    """Remove the block from ``rc``, and the blank line install-plugin put before it.

    :returns: What was done, for the terminal.
    :raises InstallError: When the rc file's block is malformed or it is not UTF-8.
    :raises OSError: When the rc file cannot be read or written.
    """
    if not rc.exists():
        return f"Nothing to remove: {rc} does not exist."
    existing = read_rc(rc)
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
    """Print the live sessions, newest first, one per line, with who uses each and their PIDs."""
    sessions = registry.list_sessions()
    if not sessions:
        print(NO_SESSIONS)
    usage = claims.read_users(claims.SERVER_ID)
    for session in sessions:
        users = [] if usage is None else usage.get(session.session_id, [])
        print(describe(session, users, pid=True))
    if usage is None and sessions:
        # None means unknown, not free: the lines above cannot claim a session is unused.
        print("Could not read which conversations use these sessions.")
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
        repair_default_block()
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
