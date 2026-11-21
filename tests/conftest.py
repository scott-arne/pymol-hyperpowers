"""Shared pytest configuration: the opt-in network marker, the fake PyMOL, and in-process plugin sessions."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from pymol_hyperpowers import plugin
from support.fake_pymol import FakeCmd, install_fake_pymol


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--run-network", action="store_true", default=False, help="run tests that contact RCSB")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--run-network"):
        return
    skip = pytest.mark.skip(reason="needs --run-network")
    for item in items:
        if "network" in item.keywords:
            item.add_marker(skip)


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
