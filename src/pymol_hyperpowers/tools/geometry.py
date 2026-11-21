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
