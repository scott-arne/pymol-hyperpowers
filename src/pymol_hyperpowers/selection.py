"""The session this server process works with, and the ask-when-ambiguous rule."""

from __future__ import annotations

import datetime as dt
import threading
from collections.abc import Callable, Sequence

from pymol_hyperpowers.client import SessionAddress
from pymol_hyperpowers.registry import LiveSession, list_sessions

NO_SESSIONS = (
    "No PyMOL session is running the pymol-hyperpowers plugin. In PyMOL, run mcp_start; or run "
    "`pymol-hyperpowers install-plugin` once and restart PyMOL."
)


class SelectionError(Exception):
    """No session can be used for this call; the message says what to do."""


def started_clock(started_at: str) -> str:
    """``started_at`` as local ``HH:MM``."""
    try:
        return dt.datetime.fromisoformat(started_at).astimezone().strftime("%H:%M")
    except ValueError:
        return "unknown time"


def describe(session: LiveSession) -> str:
    """One session as error messages list it, such as ``Franklin (started 10:42, objects: 1ubq)``."""
    if not session.reachable:
        contents = f"unreachable: {session.unreachable_reason}"
    elif session.busy:
        contents = "busy"
    elif session.objects:
        contents = "objects: " + ", ".join(session.objects)
    else:
        contents = "no objects"
    if not session.compatible:
        extra = f"; incompatible: {session.incompatible_reason}"
    elif session.version_note:
        extra = f"; {session.version_note}"
    else:
        extra = ""
    return f"{session.name} (started {started_clock(session.started_at)}, {contents}{extra})"


def live_list(sessions: Sequence[LiveSession]) -> str:
    """A sentence listing ``sessions``."""
    if not sessions:
        return "No PyMOL session is running the plugin now."
    return "Live sessions: " + ", ".join(describe(session) for session in sessions) + "."


def ambiguity_message(sessions: Sequence[LiveSession]) -> str:
    """The error for several open sessions and no selection."""
    return (
        f"{len(sessions)} PyMOL sessions are open and none is selected. Call use_session with one of: "
        + ", ".join(describe(session) for session in sessions)
        + ". Ask the user if it is unclear which one they mean."
    )


class Selection:
    """At most one selected session per server process, kept by address (and so by session ID)."""

    def __init__(self, lister: Callable[[], list[LiveSession]] = list_sessions) -> None:
        self._lister = lister
        self._lock = threading.Lock()
        self._selected: SessionAddress | None = None

    @property
    def selected(self) -> SessionAddress | None:
        """The selected session's address, or None."""
        with self._lock:
            return self._selected

    def sessions(self) -> list[LiveSession]:
        """The live sessions, newest first."""
        return self._lister()

    def use(self, name: str) -> LiveSession:
        """Select the live session named ``name``, ignoring case.

        :raises SelectionError: When no live session has that name, or it speaks another
            protocol; the selection is left unchanged.
        """
        sessions = self._lister()
        wanted = name.strip().casefold()
        matches = [session for session in sessions if session.name.casefold() == wanted]
        if not matches:
            raise SelectionError(f'No live PyMOL session is named "{name}". {live_list(sessions)}')
        session = matches[0]
        if not session.compatible:
            raise SelectionError(f'PyMOL session "{session.name}" cannot be used: {session.incompatible_reason}.')
        with self._lock:
            self._selected = session.address
        return session

    def resolve(self) -> SessionAddress:
        """The session a tool call works with: the selection, else the only live session.

        The only live session becomes the selection unless another call selected one while this
        call was listing; this call still uses the session it listed.

        :raises SelectionError: With no live session, one incompatible session, or several and none selected.
        """
        with self._lock:
            if self._selected is not None:
                return self._selected
        sessions = self._lister()
        if not sessions:
            raise SelectionError(NO_SESSIONS)
        if len(sessions) > 1:
            raise SelectionError(ambiguity_message(sessions))
        only = sessions[0]
        if not only.compatible:
            raise SelectionError(f'The only PyMOL session, "{only.name}", cannot be used: {only.incompatible_reason}.')
        with self._lock:
            if self._selected is None:
                self._selected = only.address
        return only.address

    def lost(self, address: SessionAddress, detail: str) -> str:
        """Clear the selection if it still points at ``address``.

        :param detail: What happened, such as the ``SessionGoneError`` message.
        :returns: The error text: ``detail``, the live sessions, and what to do next.
        """
        with self._lock:
            if self._selected is not None and self._selected.session_id == address.session_id:
                self._selected = None
        return f"{detail} {live_list(self._lister())} Call use_session to pick another, or ask the user."
