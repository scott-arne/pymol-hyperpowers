"""Shared pytest configuration: opt-in markers, the fake PyMOL, in-process plugin sessions, the live rule."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from pymol_hyperpowers import plugin
from support.fake_pymol import FakeCmd, install_fake_pymol

LIVE_PASSED = pytest.StashKey[int]()
LIVE_SELECTED = pytest.StashKey[bool]()


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--run-network", action="store_true", default=False, help="run tests that contact RCSB")


def pytest_configure(config: pytest.Config) -> None:
    config.stash[LIVE_PASSED] = 0
    config.stash[LIVE_SELECTED] = False


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--run-network"):
        return
    skip = pytest.mark.skip(reason="needs --run-network")
    for item in items:
        if "network" in item.keywords:
            item.add_marker(skip)


def pytest_collection_finish(session: pytest.Session) -> None:
    # Runs after -m/-k deselection, so this reflects what pytest will run however the -m expression is written.
    session.config.stash[LIVE_SELECTED] = any(is_live(item) for item in session.items)


def is_live(item: pytest.Item) -> bool:
    """Whether the item carries the ``live`` marker."""
    return item.get_closest_marker("live") is not None


def live_requested(config: pytest.Config) -> bool:
    """Whether any live test is among the selected tests, as under ``-m live`` and not under the default."""
    return config.stash.get(LIVE_SELECTED, False)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Iterator[None]:
    report = yield
    if report.when == "call" and report.passed and is_live(item):
        item.config.stash[LIVE_PASSED] += 1
    return report


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    # A live run where every test skipped (no PyMOL found, say) proves nothing, so it fails.
    if live_requested(session.config) and session.config.stash[LIVE_PASSED] == 0:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter: Any, exitstatus: int, config: pytest.Config) -> None:
    if live_requested(config) and config.stash[LIVE_PASSED] == 0:
        terminalreporter.write_sep(
            "=", "-m live ran no passing live test; set PYMOL_HP_PYMOL to a PyMOL executable", red=True
        )


@pytest.fixture
def fake_cmd(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeCmd]:
    """A fake ``pymol.cmd`` installed for the plugin, with its fake main thread running."""
    fake = FakeCmd()
    install_fake_pymol(monkeypatch, fake)
    fake.start_main_thread()
    yield fake
    fake.release.set()
    session = getattr(fake, "_pymol_hp_session", None)
    if session is not None:
        session.stop()
    fake.stop_main_thread()


@pytest.fixture
def state_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A private ``PYMOL_HP_STATE_DIR``, seen by the plugin and the server alike."""
    directory = tmp_path / "state"
    monkeypatch.setenv(plugin.STATE_DIR_ENV, str(directory))
    return directory


@pytest.fixture(autouse=True)
def private_state_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every test's registry and claims out of the real state directory."""
    monkeypatch.setenv(plugin.STATE_DIR_ENV, str(tmp_path / "state"))


@pytest.fixture
def start_session(fake_cmd: FakeCmd, state_dir: Path) -> Iterator[Callable[..., plugin.PluginSession]]:
    """Start in-process plugin sessions on the fake PyMOL; each one is stopped afterwards."""
    started: list[plugin.PluginSession] = []

    def start(**kwargs: Any) -> plugin.PluginSession:
        session = plugin.PluginSession(**kwargs)
        assert session.start()
        started.append(session)
        return session

    yield start
    for session in started:
        session.stop()


@pytest.fixture
def plugin_session(start_session: Callable[..., plugin.PluginSession]) -> plugin.PluginSession:
    """One in-process plugin session on the fake PyMOL."""
    return start_session()
