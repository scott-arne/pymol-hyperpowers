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
            "public",
            "public_objects",
            "public_selections",
            "public_nongroup_objects",
            "public_group_objects",
            "nongroup_objects",
            "group_objects",
        ] = "objects",
        enabled_only: bool = False,
    ) -> list[str]:
        """Names by category: objects, named selections, or all; enabled_only keeps the enabled (visible) ones.

        The public types leave out names that start with an underscore, and the group types split group objects from
        the rest.
        """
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
