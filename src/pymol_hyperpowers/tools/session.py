"""Session tools: list_sessions, use_session and status."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from pymol_hyperpowers.client import SessionAddress, SessionClient
from pymol_hyperpowers.registry import LiveSession
from pymol_hyperpowers.selection import SelectionError
from pymol_hyperpowers.types import SessionInfo, SessionUser, Status

if TYPE_CHECKING:
    from pymol_hyperpowers.app import ToolContext


def session_info(
    session: LiveSession, selected: SessionAddress | None, usage: dict[str, list[SessionUser]] | None
) -> SessionInfo:
    """A live session as the session tools report it, with the other conversations using it."""
    return SessionInfo(
        name=session.name,
        started_at=session.started_at,
        objects=session.objects,
        busy=session.busy,
        reachable=session.reachable,
        unreachable_reason=session.unreachable_reason,
        compatible=session.compatible,
        incompatible_reason=session.incompatible_reason,
        pymol_version=session.pymol_version,
        plugin_version=session.plugin_version,
        version_note=session.version_note,
        selected=selected is not None and selected.session_id == session.session_id,
        users=None if usage is None else usage.get(session.session_id, []),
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
        users lists the other agent conversations using each session (None when unknown); a
        session another conversation uses is not selected automatically. A session marked
        incompatible speaks another protocol and cannot be selected until the side its reason
        names is restarted. A version_note means the session's plugin version differs from this
        server's; the session still works, and the note says whether PyMOL or the agent session
        needs a restart to pick up the update. A session marked unreachable is running, but this
        server could not connect to it; "Operation not permitted" usually means a sandbox forbids
        the connection.
        """
        selected = ctx.selection.selected
        sessions = ctx.selection.sessions()
        usage = ctx.selection.usage()
        return [session_info(each, selected, usage) for each in sessions]

    @server.tool()
    def use_session(name: str) -> SessionInfo:
        """Select the PyMOL session that later tool calls in this conversation use.

        Works even when other conversations use the session; its users field lists them.

        :param name: The session's name from list_sessions; case does not matter.
        """
        try:
            chosen = ctx.selection.use(name)
        except SelectionError as e:
            raise ToolError(str(e)) from e
        return session_info(chosen, chosen.address, ctx.selection.usage())

    @server.tool()
    def status() -> Status:
        """Snapshot of the selected PyMOL session: its name, objects, named selections, frame and state.

        Selections whose names start with an underscore, which PyMOL keeps for itself, are left out.
        """

        def read(client: SessionClient) -> Status:
            return Status(
                session=client.address.name,
                objects=names(client.call("get_object_list", ["all"])),
                # PyMOL's own selections (_pkbase1 from editing, say) start with an underscore.
                selections=names(client.call("get_names", ["public_selections"])),
                frame=int(client.call("get_frame")),
                state=int(client.call("get_state")),
            )

        return ctx.run(read)
