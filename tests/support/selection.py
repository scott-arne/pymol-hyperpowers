"""Build live-session fixtures and a session lister for the selection tests."""

import uuid
from collections.abc import Sequence

from pymol_hyperpowers.client import SessionAddress
from pymol_hyperpowers.registry import LiveSession

REASON = "plugin speaks protocol 2, this server speaks 1; restart PyMOL so it loads the installed plugin"


SESSION_IDS: dict[str, str] = {}


def sid(name: str) -> str:
    """A stable UUID4 session ID for ``name`` within the test run, the form the plugin gives."""
    return SESSION_IDS.setdefault(name, str(uuid.uuid4()))


def live(
    name: str,
    session_id: str | None = None,
    *,
    compatible: bool = True,
    objects: Sequence[str] | None = ("1ubq",),
    busy: bool = False,
    unreachable_reason: str | None = None,
    started_at: str = "2026-11-20T10:42:07.512Z",
    version_note: str | None = None,
) -> LiveSession:
    address = SessionAddress(name, session_id or sid(name), "127.0.0.1", 1000, "token")
    return LiveSession(
        address,
        started_at,
        None if objects is None else list(objects),
        busy,
        unreachable_reason is None,
        unreachable_reason,
        compatible,
        None if compatible else REASON,
        "3.1.9",
        "0.1.0",
        version_note,
    )


class Lister:
    def __init__(self, *sessions: LiveSession) -> None:
        self.sessions = list(sessions)

    def __call__(self) -> list[LiveSession]:
        return list(self.sessions)
