"""The MCP server: its instructions, the tool context, and plugin errors as tool errors."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import CallToolResult, InputRequiredResult

from pymol_hyperpowers import __version__
from pymol_hyperpowers.client import ClientPool, PluginError, SessionClient, SessionGoneError, TransportError
from pymol_hyperpowers.selection import Selection, SelectionError
from pymol_hyperpowers.tools import align, escape, geometry, images, io, query, session, view

INSTRUCTIONS = """\
pymol-hyperpowers controls the PyMOL sessions open on this computer. Each session runs the \
pymol-hyperpowers plugin and is named after a scientist, such as Franklin or Pauling.

Choosing a session: with one session open, tools use it. With several open, tools ask you to \
choose: call list_sessions (newest first, with each session's objects and the other conversations \
using it) and select one with use_session. A session another conversation is using is not \
selected automatically: call use_session to share it once the user agrees, or pick another \
session. Ask the user when it is unclear which PyMOL they mean.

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


def client_name(context: object) -> str | None:
    """The MCP client's name (``client_info.name``) from a tool call's context, or None.

    The SDK passes request context to tools only through a Context parameter, which no tool takes,
    so the server reads it here; any missing piece means unknown.
    """
    try:
        name = context.session.client_params.client_info.name  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001 - no request context, no client params, or another SDK shape
        return None
    return name if isinstance(name, str) and name else None


class ToolContext:
    """What every tool works through: the session selection and one client per session."""

    def __init__(self, selection: Selection | None = None, pool: ClientPool | None = None) -> None:
        self.selection = selection if selection is not None else Selection()
        self.pool = pool if pool is not None else ClientPool()

    def record_client(self, name: str | None) -> None:
        """Record the MCP client's name for this server's claims; the first name stays."""
        self.selection.set_client(name)

    def run[T](self, action: Callable[[SessionClient], T]) -> T:
        """Run ``action`` against the session this call works with, read once when the call starts.

        The claim's last activity is refreshed before and after, so a call that hangs shows when it began.

        :raises ToolError: For every failure, with text the agent can act on.
        """
        try:
            address = self.selection.resolve()
        except SelectionError as e:
            raise ToolError(str(e)) from e
        client = self.pool.get(address)
        self.selection.touch(address)
        try:
            return action(client)
        except SessionGoneError as e:
            self.pool.discard(address.session_id)
            raise ToolError(self.selection.lost(address, str(e))) from e
        except PluginError as e:
            raise ToolError(surface_plugin_error(e)) from e
        except TransportError as e:
            raise ToolError(str(e)) from e
        finally:
            self.selection.touch(address)


class PymolServer(MCPServer[Any]):
    """The MCP server, recording the client's name from each tool call before running the tool."""

    def __init__(self, ctx: ToolContext, *args: Any, **kwargs: Any) -> None:  # noqa: ANN401 - MCPServer's own signature
        super().__init__(*args, **kwargs)
        self._ctx = ctx

    async def call_tool(
        self, name: str, arguments: dict[str, Any], context: Context[Any, Any] | None = None
    ) -> CallToolResult | InputRequiredResult:
        """Record the client's name, then call the tool as ``MCPServer`` does."""
        self._ctx.record_client(client_name(context))
        return await super().call_tool(name, arguments, context)


def build_server(context: ToolContext | None = None) -> MCPServer[Any]:
    """Register every tool on a new server, not yet running.

    :param context: Defaults to a new ``ToolContext`` reading the registry this process sees.
    """
    ctx = context if context is not None else ToolContext()
    server: MCPServer[Any] = PymolServer(ctx, "pymol", instructions=INSTRUCTIONS, version=__version__)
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
    return server
