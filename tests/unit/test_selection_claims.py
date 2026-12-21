import os
import subprocess
import sys
import textwrap
import uuid

import pytest

from pymol_hyperpowers import claims, plugin
from pymol_hyperpowers.selection import Selection, SelectionError, ambiguity_message
from support.selection import Lister, live, sid


def other_keeper(client="claude-code"):
    keeper = claims.ClaimKeeper(server_id=str(uuid.uuid4()), diagnostics=claims.Diagnostics())
    keeper.client = client
    return keeper


def own_selection(lister):
    return Selection(lister, keeper=claims.ClaimKeeper(server_id=str(uuid.uuid4()), diagnostics=claims.Diagnostics()))


def claim_files():
    return sorted(path.name for path in claims.claims_dir().glob("*.json"))


@pytest.fixture
def keepers():
    made = []
    yield made
    for each in made:
        each.release()


def test_automatic_selection_claims_a_free_session(keepers):
    selection = own_selection(Lister(live("Franklin")))
    keepers.append(selection.keeper)
    assert selection.resolve().name == "Franklin"
    assert selection.keeper.session_id == sid("Franklin")
    assert selection.keeper.holds_claim
    watcher = other_keeper()
    keepers.append(watcher)
    assert list(watcher.users()) == [sid("Franklin")]


def test_automatic_selection_refuses_a_session_another_conversation_uses(keepers):
    other = other_keeper()
    keepers.append(other)
    other.claim(sid("Franklin"), "Franklin")
    selection = own_selection(Lister(live("Franklin")))
    keepers.append(selection.keeper)
    with pytest.raises(SelectionError) as caught:
        selection.resolve()
    text = str(caught.value)
    assert text.startswith('PyMOL session "Franklin" is in use by claude-code in ')
    assert "(last active just now)" in text
    assert text.endswith('Call use_session("Franklin") to share it, or ask the user.')
    assert selection.selected is None
    assert not selection.keeper.holds_claim


def test_explicit_selection_shares_and_reports_the_other_user(keepers):
    other = other_keeper()
    keepers.append(other)
    other.claim(sid("Franklin"), "Franklin")
    selection = own_selection(Lister(live("Franklin")))
    keepers.append(selection.keeper)
    assert selection.use("Franklin").name == "Franklin"
    assert selection.keeper.session_id == sid("Franklin")
    [user] = selection.usage()[sid("Franklin")]
    assert user.client == "claude-code"


def test_switching_sessions_moves_the_claim(keepers):
    selection = own_selection(Lister(live("Franklin"), live("Pauling")))
    keepers.append(selection.keeper)
    selection.use("Franklin")
    selection.use("Pauling")
    watcher = other_keeper()
    keepers.append(watcher)
    assert list(watcher.users()) == [sid("Pauling")]


def test_a_failed_claim_during_a_switch_stores_the_new_selection_with_no_claim(keepers, monkeypatch):
    franklin, pauling = live("Franklin"), live("Pauling")
    selection = own_selection(Lister(franklin, pauling))
    keepers.append(selection.keeper)
    selection.use("Franklin")

    def fail():
        raise OSError("disk full")

    monkeypatch.setattr(claims, "before_rename", fail)
    assert selection.use("Pauling").name == "Pauling"
    assert selection.selected == pauling.address
    assert not selection.keeper.holds_claim
    assert claim_files() == []


def test_a_lost_session_releases_the_claim(keepers):
    lister = Lister(live("Franklin"))
    selection = own_selection(lister)
    keepers.append(selection.keeper)
    address = selection.resolve()
    lister.sessions = []
    selection.lost(address, "gone")
    assert selection.keeper.session_id is None
    assert not selection.keeper.holds_claim


@pytest.mark.skipif(os.geteuid() == 0, reason="root can list any directory")
def test_unreadable_claims_do_not_stop_automatic_selection(keepers):
    directory = claims.claims_dir()
    directory.mkdir(parents=True)
    directory.chmod(0o300)
    try:
        selection = own_selection(Lister(live("Franklin")))
        keepers.append(selection.keeper)
        assert selection.resolve().name == "Franklin"
    finally:
        directory.chmod(0o700)


def test_without_the_registry_lock_automatic_selection_selects_but_writes_no_claim(keepers, monkeypatch, capsys):
    def fail(directory):
        raise PermissionError("no lock")

    monkeypatch.setattr(plugin, "registry_lock", fail)
    franklin = live("Franklin")
    selection = own_selection(Lister(franklin))
    keepers.append(selection.keeper)
    assert selection.resolve() == franklin.address
    assert selection.selected == franklin.address
    assert not selection.keeper.holds_claim
    assert claim_files() == []
    assert '"Franklin"' in capsys.readouterr().err


def test_without_the_registry_lock_a_session_in_use_is_still_refused(keepers, monkeypatch):
    other = other_keeper()
    keepers.append(other)
    other.claim(sid("Franklin"), "Franklin")

    def fail(directory):
        raise PermissionError("no lock")

    monkeypatch.setattr(plugin, "registry_lock", fail)
    selection = own_selection(Lister(live("Franklin")))
    keepers.append(selection.keeper)
    with pytest.raises(SelectionError, match="is in use by claude-code"):
        selection.resolve()


def test_a_live_claim_for_a_session_not_listed_is_neither_reported_nor_removed(keepers):
    other = other_keeper()
    keepers.append(other)
    unlisted = str(uuid.uuid4())
    other.claim(unlisted, "Ghost")
    path = claims.claim_path(claims.claims_dir(), unlisted, other.server_id)
    franklin = live("Franklin")
    selection = own_selection(Lister(franklin))
    keepers.append(selection.keeper)
    assert selection.resolve() == franklin.address
    assert "Ghost" not in ambiguity_message([franklin, live("Pauling")], selection.usage())
    assert path.exists()


def test_the_ambiguity_message_shows_who_uses_each_session(keepers):
    other = other_keeper()
    keepers.append(other)
    other.claim(sid("Franklin"), "Franklin")
    franklin, pauling = live("Franklin"), live("Pauling")
    watcher = other_keeper()
    keepers.append(watcher)
    message = ambiguity_message([franklin, pauling], watcher.users())
    assert "Franklin (started " in message
    assert "objects: 1ubq, in use by claude-code in " in message
    assert "Pauling (started " in message
    with pytest.raises(SelectionError, match="in use by claude-code"):
        own_selection(Lister(franklin, pauling)).resolve()


def test_use_while_a_call_lists_keeps_the_claim_on_the_stored_selection(keepers):
    franklin, pauling = live("Franklin"), live("Pauling")
    listings = []

    def lister():
        listings.append(1)
        if len(listings) == 1:
            selection.use("Pauling")
            return [franklin]
        return [pauling, franklin]

    selection = own_selection(lister)
    keepers.append(selection.keeper)
    assert selection.resolve() == franklin.address
    assert selection.selected == pauling.address
    assert selection.keeper.session_id == sid("Pauling")
    watcher = other_keeper()
    keepers.append(watcher)
    assert list(watcher.users()) == [sid("Pauling")]


def test_touch_refreshes_only_the_selected_session(keepers):
    selection = own_selection(Lister(live("Franklin"), live("Pauling")))
    keepers.append(selection.keeper)
    selection.use("Franklin")
    path = claims.claim_path(claims.claims_dir(), sid("Franklin"), selection.keeper.server_id)
    os.utime(path, (1, 1))
    selection.touch(live("Pauling").address)
    assert path.stat().st_mtime == 1
    selection.touch(live("Franklin").address)
    assert path.stat().st_mtime > 1


def test_set_client_keeps_the_first_name(keepers):
    selection = own_selection(Lister())
    keepers.append(selection.keeper)
    selection.set_client(None)
    selection.set_client("claude-code")
    selection.set_client("codex")
    assert selection.keeper.client == "claude-code"


RACE = """
    import sys, time
    from pathlib import Path
    from pymol_hyperpowers.client import SessionAddress
    from pymol_hyperpowers.registry import LiveSession
    from pymol_hyperpowers.selection import Selection, SelectionError
    go = Path(sys.argv[1])
    address = SessionAddress("Franklin", sys.argv[2], "127.0.0.1", 1000, "token")
    started = "2026-11-20T10:42:07.512Z"
    session = LiveSession(address, started, ["1ubq"], False, True, None, True, None, "3.1.9", "0.1.0")
    selection = Selection(lambda: [session])
    print("ready", flush=True)
    while not go.exists():
        time.sleep(0.001)
    try:
        selection.resolve()
    except SelectionError:
        print("refused", flush=True)
    else:
        print("claimed", flush=True)
    time.sleep(30)
"""


def test_two_processes_racing_for_the_only_session_get_one_claim(tmp_path):
    go = tmp_path / "go"
    session_id = str(uuid.uuid4())
    procs = [
        subprocess.Popen(
            [sys.executable, "-I", "-c", textwrap.dedent(RACE), str(go), session_id],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(2)
    ]
    try:
        for proc in procs:
            assert proc.stdout.readline().strip() == "ready"
        go.touch()
        outcomes = sorted(proc.stdout.readline().strip() for proc in procs)
        assert outcomes == ["claimed", "refused"]
        assert len(claim_files()) == 1
    finally:
        for proc in procs:
            proc.kill()
            proc.wait(timeout=10)
