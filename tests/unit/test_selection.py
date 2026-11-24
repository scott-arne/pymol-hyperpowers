import uuid

import pytest

from pymol_hyperpowers.client import SessionAddress
from pymol_hyperpowers.registry import LiveSession
from pymol_hyperpowers.selection import (
    NO_SESSIONS,
    Selection,
    SelectionError,
    ambiguity_message,
    describe,
    started_clock,
)

REASON = "plugin speaks protocol 2, this server speaks 1; restart PyMOL so it loads the installed plugin"


SESSION_IDS: dict[str, str] = {}


def sid(name):
    """A stable UUID4 session ID for ``name`` within the test run, the form the plugin gives."""
    return SESSION_IDS.setdefault(name, str(uuid.uuid4()))


def live(
    name,
    session_id=None,
    *,
    compatible=True,
    objects=("1ubq",),
    busy=False,
    unreachable_reason=None,
    started_at="2026-11-20T10:42:07.512Z",
    version_note=None,
):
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
    def __init__(self, *sessions):
        self.sessions = list(sessions)

    def __call__(self):
        return list(self.sessions)


def test_with_no_sessions_the_error_says_how_to_start_one():
    with pytest.raises(SelectionError) as caught:
        Selection(Lister()).resolve()
    assert str(caught.value) == NO_SESSIONS
    assert "mcp_start" in NO_SESSIONS
    assert "install-plugin" in NO_SESSIONS


def test_one_compatible_session_is_selected_automatically_and_kept():
    lister = Lister(live("Franklin"))
    selection = Selection(lister)
    assert selection.resolve().name == "Franklin"
    lister.sessions.append(live("Pauling"))
    assert selection.resolve().name == "Franklin"
    assert selection.selected.name == "Franklin"


def test_one_incompatible_session_is_an_error_and_nothing_is_selected():
    selection = Selection(Lister(live("Franklin", compatible=False)))
    with pytest.raises(SelectionError, match="restart PyMOL"):
        selection.resolve()
    assert selection.selected is None


def test_two_sessions_and_no_selection_ask_which_one():
    franklin = live("Franklin")
    pauling = live("Pauling", objects=(), compatible=False, started_at="2026-11-20T09:15:00.000Z")
    with pytest.raises(SelectionError) as caught:
        Selection(Lister(franklin, pauling)).resolve()
    assert str(caught.value) == (
        "2 PyMOL sessions are open and none is selected. Call use_session with one of: "
        f"Franklin (started {started_clock(franklin.started_at)}, objects: 1ubq), "
        f"Pauling (started {started_clock(pauling.started_at)}, no objects; incompatible: {REASON}). "
        "Ask the user if it is unclear which one they mean."
    )
    assert str(caught.value) == ambiguity_message([franklin, pauling])


def test_a_busy_session_is_described_as_busy():
    assert "busy" in describe(live("Franklin", objects=None, busy=True))


def test_an_unreachable_session_is_described_with_the_reason():
    franklin = live("Franklin", objects=None, unreachable_reason="[Errno 1] Operation not permitted")
    assert describe(franklin) == (
        f"Franklin (started {started_clock(franklin.started_at)}, unreachable: [Errno 1] Operation not permitted)"
    )


NOTE = "runs plugin 0.1.0, older than this server's 0.2.0; restart PyMOL to load the newer plugin"


def test_a_session_on_another_plugin_version_is_described_with_its_note():
    franklin = live("Franklin", version_note=NOTE)
    assert describe(franklin) == f"Franklin (started {started_clock(franklin.started_at)}, objects: 1ubq; {NOTE})"


def test_an_incompatible_session_is_described_without_a_second_restart_note():
    franklin = live("Franklin", compatible=False, version_note=NOTE)
    assert NOTE not in describe(franklin)
    assert REASON in describe(franklin)


def test_use_session_matches_names_ignoring_case():
    selection = Selection(Lister(live("Franklin"), live("Pauling")))
    assert selection.use("pAULING").name == "Pauling"
    assert selection.resolve().name == "Pauling"


def test_use_session_with_an_unknown_name_lists_the_sessions_and_keeps_the_selection():
    selection = Selection(Lister(live("Franklin"), live("Pauling")))
    selection.use("Franklin")
    with pytest.raises(SelectionError) as caught:
        selection.use("Hodgkin")
    assert 'No live PyMOL session is named "Hodgkin"' in str(caught.value)
    assert "Franklin (started" in str(caught.value)
    assert selection.selected.name == "Franklin"


def test_use_session_on_an_incompatible_session_gives_its_reason_and_keeps_the_selection():
    selection = Selection(Lister(live("Franklin"), live("Pauling", compatible=False)))
    selection.use("Franklin")
    with pytest.raises(SelectionError, match="restart PyMOL"):
        selection.use("Pauling")
    assert selection.selected.name == "Franklin"


def test_a_lost_session_clears_the_selection_and_lists_the_live_ones():
    lister = Lister(live("Franklin"), live("Pauling"))
    selection = Selection(lister)
    address = selection.use("Franklin").address
    lister.sessions = [live("Pauling")]
    text = selection.lost(address, 'PyMOL session "Franklin" is gone (connection refused).')
    assert text.startswith('PyMOL session "Franklin" is gone (connection refused).')
    assert "Pauling (started" in text
    assert "use_session" in text
    assert selection.selected is None


def test_losing_a_session_that_is_not_selected_keeps_the_selection():
    selection = Selection(Lister(live("Franklin"), live("Pauling")))
    selection.use("Franklin")
    selection.lost(live("Pauling").address, "gone")
    assert selection.selected.name == "Franklin"


def test_a_restarted_session_with_the_same_name_does_not_inherit_the_selection():
    old, new = str(uuid.uuid4()), str(uuid.uuid4())
    lister = Lister(live("Franklin", old))
    selection = Selection(lister)
    address = selection.resolve()
    lister.sessions = [live("Franklin", new)]
    assert selection.resolve().session_id == old  # the next call goes to the old one and fails
    selection.lost(address, "gone")
    assert selection.resolve().session_id == new


def test_use_session_during_a_call_leaves_that_calls_address_alone():
    selection = Selection(Lister(live("Franklin"), live("Pauling")))
    selection.use("Franklin")
    in_flight = selection.resolve()
    selection.use("Pauling")
    assert in_flight.name == "Franklin"
    assert selection.resolve().name == "Pauling"


def test_use_session_while_a_call_lists_sessions_leaves_that_calls_session_alone():
    franklin, pauling = live("Franklin"), live("Pauling")
    listings = []

    def lister():
        listings.append(1)
        if len(listings) == 1:
            # The call's listing sees only Franklin; meanwhile another call selects Pauling, just started.
            selection.use("Pauling")
            return [franklin]
        return [pauling, franklin]

    selection = Selection(lister)
    assert selection.resolve() == franklin.address
    assert selection.selected == pauling.address
