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
PNG_FAILED = -1  # PyMOL's DEFAULT_ERROR, which cmd.png returns instead of raising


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
        result = ctx.run(lambda client: client.call("png", [str(target)], kwargs, timeout=slow_timeout()))
        # cmd.png reports failure by return code, not by raising; a file already at the target
        # would otherwise pass for the new image.
        if result == PNG_FAILED:
            raise ToolError(f"PyMOL failed to render: png returned {PNG_FAILED} and wrote no image at {target}.")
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
