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
