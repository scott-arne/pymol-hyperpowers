"""Real headless PyMOL processes running the plugin, for the live tests."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

from pymol_hyperpowers import cli, plugin, registry
from pymol_hyperpowers.registry import LiveSession

DEFAULT_PYMOL = Path.home() / "Applications" / "PyMOL.app" / "Contents" / "MacOS" / "MacPyMOL"
STARTUP_TIMEOUT_S = 60.0


def pymol_executable() -> Path:
    """``$PYMOL_HP_PYMOL``, else the default macOS install; skips the test when neither exists."""
    raw = os.environ.get("PYMOL_HP_PYMOL", "").strip()
    path = Path(raw).expanduser() if raw else DEFAULT_PYMOL
    if not path.is_file():
        pytest.skip(f"no PyMOL at {path}; set PYMOL_HP_PYMOL")
    return path


class HeadlessPymol:
    """One headless PyMOL running the plugin.

    ``-p`` makes PyMOL read commands from stdin, so it runs until stdin closes or reads ``quit``;
    ``-r`` runs the plugin in PyMOL's ``__main__`` namespace, which starts it.

    With ``home``, PyMOL starts as a user's does instead: no ``-k -r``, and with ``HOME`` and the working
    directory both at ``home``, so the rc files there are the ones it reads (it looks in the working
    directory first).
    """

    def __init__(self, executable: Path, state_dir: Path, log: Path, *, home: Path | None = None) -> None:
        env = {**os.environ, plugin.STATE_DIR_ENV: str(state_dir)}
        env.pop("PYMOL_HP_AUTOSTART", None)
        if home is None:
            args = ["-cqkp", "-r", str(cli.plugin_path())]
        else:
            env["HOME"] = str(home)
            args = ["-cqp"]
        self.log = log
        with log.open("wb") as out:
            # Output goes to a file: an unread pipe would block PyMOL once its buffer filled.
            self.process = subprocess.Popen(
                [str(executable), *args],
                stdin=subprocess.PIPE,
                stdout=out,
                stderr=subprocess.STDOUT,
                env=env,
                cwd=home,
            )

    def kill(self) -> None:
        """End PyMOL at once, as a crash would."""
        self.process.kill()
        self.process.wait(10)

    def quit(self) -> None:
        """Ask PyMOL to quit; kill it if it has not exited within 10 s."""
        if self.process.poll() is not None:
            return
        try:
            assert self.process.stdin is not None
            self.process.stdin.write(b"quit\n")
            self.process.stdin.close()
            self.process.wait(10)
        except (OSError, subprocess.TimeoutExpired):
            self.kill()


def wait_for_sessions(state_dir: Path, count: int, timeout: float = STARTUP_TIMEOUT_S) -> list[LiveSession]:
    """Poll the registry until ``count`` live sessions are listed.

    :returns: The live sessions, newest first.
    """
    deadline = time.monotonic() + timeout
    while True:
        sessions = registry.list_sessions(state_dir / "sessions")
        if len(sessions) >= count:
            return sessions
        if time.monotonic() > deadline:
            names = [session.address.name for session in sessions]
            raise AssertionError(f"{count} sessions did not start within {timeout:.0f} s; listed: {names}")
        time.sleep(0.2)
