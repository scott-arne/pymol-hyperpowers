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
