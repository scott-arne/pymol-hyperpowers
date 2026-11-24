"""Result types for the typed tools.

Each tool publishes an output schema derived from its return annotation. Frozen, without
slots: in mcp 2.3 slotted dataclasses break output-schema generation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SessionUser:
    """Another agent conversation using a session, from its claim file.

    A claim whose record cannot be read has every field None except, when known, ``last_active_at``.
    """

    client: str | None  # MCP client_info.name, such as "claude-code"
    directory: str | None  # the server's working directory, with the home directory written as ~
    last_active_at: str | None  # ISO 8601 UTC, from the claim file's mtime
    pid: int | None  # the server's process ID


@dataclass(frozen=True)
class SessionInfo:
    """One PyMOL session as ``list_sessions`` and ``use_session`` report it."""

    name: str
    started_at: str  # ISO 8601 UTC
    objects: list[str] | None  # None when the session is busy or unreachable
    busy: bool
    reachable: bool
    unreachable_reason: str | None
    compatible: bool
    incompatible_reason: str | None
    pymol_version: str
    plugin_version: str
    version_note: str | None  # which side to restart when plugin_version differs from the server's
    selected: bool
    users: list[SessionUser] | None  # other conversations using the session; None when unknown


@dataclass(frozen=True)
class Status:
    """A snapshot of the selected session."""

    session: str
    objects: list[str]
    selections: list[str]
    frame: int
    state: int


@dataclass(frozen=True)
class DoResult:
    """What ``do`` printed, and the warning lines in it."""

    output: str
    warnings: list[str]


@dataclass(frozen=True)
class RunResult:
    """What ``run`` printed, and the value of its return expression."""

    stdout: str
    value: Any


@dataclass(frozen=True)
class Extent:
    """The corners of a selection's bounding box."""

    min: list[float]
    max: list[float]


@dataclass(frozen=True)
class Atom:
    """One atom of a ``Model``. Every field may be missing from what PyMOL sends, so all default to None."""

    name: str | None = None
    resn: str | None = None
    resi: str | None = None
    chain: str | None = None
    segi: str | None = None
    elem: str | None = None
    ss: str | None = None
    b: float | None = None
    q: float | None = None
    vdw: float | None = None
    partial_charge: float | None = None
    formal_charge: int | None = None
    index: int | None = None
    id: int | None = None
    coord: list[float] | None = None


@dataclass(frozen=True)
class Model:
    """The atoms of a selection."""

    atoms: list[Atom]
    n_atoms: int


@dataclass(frozen=True)
class AlignResult:
    """``align`` or ``super``'s seven return values, named."""

    rmsd_refined: float
    n_atoms_refined: int
    n_cycles: int
    rmsd_initial: float
    n_atoms_initial: int
    raw_score: float
    n_residues_aligned: int


@dataclass(frozen=True)
class CEAlignResult:
    """``cealign``'s result, with PyMOL's own key names."""

    RMSD: float
    alignment_length: int
    rotation_matrix: list[float]
