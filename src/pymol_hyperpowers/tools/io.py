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
        :param path: Download directory; empty uses PyMOL's fetch_path setting. A relative path resolves
            against this MCP server's working directory; PyMOL receives the absolute path.
        :returns: The object name PyMOL used, or the names separated by spaces.
        """
        codes = code.split()
        if not codes:
            raise ToolError("code is empty; pass a PDB code such as 1ubq.")
        kwargs: dict[str, Any] = {"async_": 0, "type": type}
        if name:
            kwargs["name"] = name
        if path:
            kwargs["path"] = str(resolve(path))
        if name and len(codes) > 1:
            # What cmd.fetch sets for itself when given several codes and one name: states of one object.
            kwargs["discrete"] = 1

        def action(client: SessionClient) -> str:
            # One call per code, as cmd.fetch does internally: it keeps only the last code's result, which
            # would hide an earlier failure (and a shared name is filled by whichever code loads).
            failed: list[str] = []
            loaded: Any = FETCH_FAILED
            for each in codes:
                loaded = client.call("fetch", [each], kwargs, timeout=slow_timeout())
                used = loaded if isinstance(loaded, str) else name or each
                if loaded == FETCH_FAILED or (holds_atoms(each, type) and atom_count(client, used) == 0):
                    failed.append(each)
            if failed:
                raise ToolError(
                    f"fetch loaded nothing for {', '.join(failed)}: PyMOL could not download or read it. "
                    "Check the code and the type; PyMOL's console shows the reason. "
                    "Codes that loaded stay loaded."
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
