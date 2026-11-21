"""Shared pytest configuration: the opt-in network marker and the fake PyMOL fixture."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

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
