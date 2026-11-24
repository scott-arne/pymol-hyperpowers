"""The session this server process works with, and the ask-when-ambiguous rule."""

from __future__ import annotations

import datetime as dt
import threading
from collections.abc import Callable, Sequence

from pymol_hyperpowers.claims import ClaimKeeper, in_use_message, users_text
from pymol_hyperpowers.client import SessionAddress
from pymol_hyperpowers.registry import LiveSession, list_sessions
from pymol_hyperpowers.types import SessionUser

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


def describe(session: LiveSession, users: Sequence[SessionUser] = (), *, pid: bool = False) -> str:
    """One session as error messages list it, such as ``Franklin (started 10:42, objects: 1ubq)``.

    :param users: Other conversations using the session, added as ``in use by ...``.
    :param pid: Add each user's process ID, for the ``sessions`` command.
    """
    if not session.reachable:
        contents = f"unreachable: {session.unreachable_reason}"
    elif session.busy:
        contents = "busy"
    elif session.objects:
        contents = "objects: " + ", ".join(session.objects)
    else:
        contents = "no objects"
    if users:
        contents += f", in use by {users_text(users, pid=pid)}"
    if not session.compatible:
        extra = f"; incompatible: {session.incompatible_reason}"
    elif session.version_note:
        extra = f"; {session.version_note}"
    else:
        extra = ""
    return f"{session.name} (started {started_clock(session.started_at)}, {contents}{extra})"


def users_of(session: LiveSession, usage: dict[str, list[SessionUser]] | None) -> list[SessionUser]:
    """The other conversations using ``session``; none when usage is unknown."""
    return [] if usage is None else usage.get(session.session_id, [])


def live_list(sessions: Sequence[LiveSession], usage: dict[str, list[SessionUser]] | None = None) -> str:
    """A sentence listing ``sessions``."""
    if not sessions:
        return "No PyMOL session is running the plugin now."
    return "Live sessions: " + ", ".join(describe(s, users_of(s, usage)) for s in sessions) + "."


def ambiguity_message(sessions: Sequence[LiveSession], usage: dict[str, list[SessionUser]] | None = None) -> str:
    """The error for several open sessions and no selection."""
    return (
        f"{len(sessions)} PyMOL sessions are open and none is selected. Call use_session with one of: "
        + ", ".join(describe(s, users_of(s, usage)) for s in sessions)
        + ". Ask the user if it is unclear which one they mean."
    )


class Selection:
    """At most one selected session per server process, kept by address (and so by session ID).

    The selection and the server's claim change together under ``_lock``, so the claim always
    names the stored selection. Lock order where both are held: the registry lock, then ``_lock``.
    """

    def __init__(
        self, lister: Callable[[], list[LiveSession]] = list_sessions, keeper: ClaimKeeper | None = None
    ) -> None:
        self._lister = lister
        self._lock = threading.Lock()
        self._selected: SessionAddress | None = None
        self.keeper = keeper if keeper is not None else ClaimKeeper()

    @property
    def selected(self) -> SessionAddress | None:
        """The selected session's address, or None."""
        with self._lock:
            return self._selected

    def sessions(self) -> list[LiveSession]:
        """The live sessions, newest first."""
        return self._lister()

    def usage(self) -> dict[str, list[SessionUser]] | None:
        """Other conversations' live claims, by session ID; None when the claims cannot be listed."""
        return self.keeper.users()

    def use(self, name: str) -> LiveSession:
        """Select the live session named ``name``, ignoring case, and claim it even if others use it.

        :raises SelectionError: When no live session has that name, or it speaks another
            protocol; the selection is left unchanged.
        """
        sessions = self._lister()
        wanted = name.strip().casefold()
        matches = [session for session in sessions if session.name.casefold() == wanted]
        if not matches:
            raise SelectionError(f'No live PyMOL session is named "{name}". {live_list(sessions, self.usage())}')
        session = matches[0]
        if not session.compatible:
            raise SelectionError(f'PyMOL session "{session.name}" cannot be used: {session.incompatible_reason}.')
        with self._lock:
            self.keeper.claim(session.session_id, session.name)
            self._selected = session.address
        return session

    def resolve(self) -> SessionAddress:
        """The session a tool call works with: the selection, else the only live session.

        The only live session becomes the selection unless another conversation's server claims
        it, or another call selected one while this call was listing; in that last case this call
        still uses the session it listed, without claiming it.

        :raises SelectionError: With no live session, one incompatible session, one session another
            conversation uses, or several and none selected.
        """
        with self._lock:
            if self._selected is not None:
                return self._selected
        sessions = self._lister()
        if not sessions:
            raise SelectionError(NO_SESSIONS)
        if len(sessions) > 1:
            raise SelectionError(ambiguity_message(sessions, self.usage()))
        only = sessions[0]
        if not only.compatible:
            raise SelectionError(f'The only PyMOL session, "{only.name}", cannot be used: {only.incompatible_reason}.')
        with self.keeper.exclusive(only.name) as locked, self._lock:
            if self._selected is not None:
                return only.address
            others = users_of(only, self.keeper.users())
            if others:
                raise SelectionError(in_use_message(only.name, others))
            # Without the registry lock a claim could race another server's check, so the session
            # is selected without one (exclusive() printed the diagnostic).
            if locked:
                self.keeper.claim(only.session_id, only.name)
            self._selected = only.address
        return only.address

    def touch(self, address: SessionAddress) -> None:
        """Refresh the claim's last activity when ``address`` is the stored selection."""
        with self._lock:
            if self._selected is not None and self._selected.session_id == address.session_id:
                self.keeper.refresh()

    def set_client(self, name: str | None) -> None:
        """Record the MCP client's name for claims written from now on; the first name stays."""
        if name is None:
            return
        with self._lock:
            if self.keeper.client is None:
                self.keeper.client = name

    def lost(self, address: SessionAddress, detail: str) -> str:
        """Clear the selection and release the claim if they still point at ``address``.

        :param detail: What happened, such as the ``SessionGoneError`` message.
        :returns: The error text: ``detail``, the live sessions, and what to do next.
        """
        with self._lock:
            if self._selected is not None and self._selected.session_id == address.session_id:
                self._selected = None
            self.keeper.release(address.session_id)
        sessions = self._lister()
        return f"{detail} {live_list(sessions, self.usage())} Call use_session to pick another, or ask the user."
