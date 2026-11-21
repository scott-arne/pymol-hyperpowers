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
