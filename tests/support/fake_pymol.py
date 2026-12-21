"""A stand-in for PyMOL's cmd module, its command queue and its main thread.

The plugin's tests and the server's tests share it. Every API method records its call in
``calls`` so a test can assert what reached "PyMOL" and what did not.
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import time
import types
from pathlib import Path
from typing import Any, NoReturn

import pytest

from pymol_hyperpowers import plugin

# Not a real image; tests compare the bytes that come back.
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


class FakeCmdError(Exception):
    """Plays PyMOL's CmdException."""


class FakeQueueApi:
    """Plays ``cmd._cmd``: ``do`` puts a line on the fake main thread's queue."""

    def __init__(self) -> None:
        self.lines: queue.Queue[str | None] = queue.Queue()
        self.modal = False
        self.refusals = 0
        self.interrupt_values: list[int] = []

    def do(self, _cob: Any, line: str, _log: Any, _echo: Any) -> None:
        if self.refusals:
            self.refusals -= 1
            raise RuntimeError("APIEnterNotModal")
        self.lines.put(line)

    def get_modal_draw(self, _cob: Any) -> int:
        return int(self.modal)

    def interrupt(self, _cob: Any, value: int) -> None:
        self.interrupt_values.append(value)


class FakeKwHash:
    def interpret(self, _name: str) -> None:
        return None


class FakeLayer:
    def __init__(self) -> None:
        self.embed_sentinel: str | None = None
        self.cont = ""


class FakeParser:
    """Plays ``pymol.parser.Parser`` with a tiny command language.

    A line starting ``bad`` or containing ``bogus`` is rejected; ``warn X`` prints a warning
    and a caret line; ``raise`` makes the parser itself raise; ``cprint`` writes to fd 1 as
    C feedback does; ``python`` opens a block that ``python end`` closes; a trailing
    backslash continues onto the next line. Every other line runs and is recorded in
    ``cmd.ran``.
    """

    def __init__(self, cmd: FakeCmd) -> None:
        self.cmd = cmd
        self.layer = {1: FakeLayer()}
        cmd._pymol.__script__ = None  # the real Parser resets this too

    def parse(self, line: str, _secure: Any) -> int:
        layer = self.layer[1]
        if layer.embed_sentinel is not None:
            if line.strip() == layer.embed_sentinel:
                layer.embed_sentinel = None
            return 1
        if line.endswith("\\"):
            layer.cont += line[:-1]
            return 1
        full = layer.cont + line
        layer.cont = ""
        stripped = full.strip()
        if stripped == "python":
            layer.embed_sentinel = "python end"
            return 1
        if stripped.startswith("bad") or "bogus" in stripped:
            print(f"Error: unknown command '{stripped.split()[0]}'")
            return 0
        if stripped.startswith("raise"):
            raise RuntimeError("parser blew up")
        if stripped.startswith("warn"):
            target = stripped[4:].strip()
            print(f" Selector-Warning: nothing matched '{target}'")
            print(f"( {target} )<--")
        elif stripped == "cprint":
            os.write(1, b"C-level feedback\n")
        else:
            print(f"ran {full}")
        self.cmd.ran.append(full)
        return 1


class FakeCmd:
    """Plays ``pymol.cmd``."""

    def __init__(self) -> None:
        self.lock_api = threading.RLock()
        self._COb = object()
        self._cmd = FakeQueueApi()
        self._pymol = types.SimpleNamespace(glutThread=None, __script__="outer-script")
        self.keyword = {
            "alter": [None, 0, 0, "", 21],
            "iterate": [None, 0, 0, "", 21],
            "color": [None, 0, 0, "", 11],
        }
        self.kwhash = FakeKwHash()
        self.version_string = "3.1.9"  # a public attribute that is not callable
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.ran: list[str] = []
        self.logged: list[str] = []
        self.settings: dict[str, Any] = {"defer_updates": 0}
        self.setting_history: list[tuple[str, Any]] = []
        self.extended: dict[str, Any] = {}
        self.interrupts = 0
        self.entered = threading.Event()
        self.release = threading.Event()
        self.delay = 0.0
        self.png_bytes = PNG_BYTES
        self.iterate_space: dict[str, Any] = {}  # the namespace the last iterate_state ran in
        self.objects: list[str] = ["1ubq"]
        self.atom_counts: dict[str, int] = {"all": 3, "1ubq": 3, "chain A": 2, "none": 0}
        self.atoms = [
            {"name": "N", "resi": "1", "resn": "MET", "chain": "A", "b": 10.0},
            {"name": "CA", "resi": "1", "resn": "MET", "chain": "A", "b": 20.0},
            {"name": "C", "resi": "1", "resn": "MET", "chain": "B", "b": 30.0},
        ]
        self.main_thread_ident: int | None = None
        self._main: threading.Thread | None = None

    # ── Test helpers ──
    def _record(self, fn: str, /, *args: Any, **kwargs: Any) -> None:
        # Positional-only, so a recorded call may itself take a name= keyword (fetch does).
        self.calls.append((fn, args, kwargs))

    def called(self, name: str) -> list[tuple[str, tuple[Any, ...], dict[str, Any]]]:
        return [call for call in self.calls if call[0] == name]

    def start_main_thread(self) -> None:
        """Run queued lines on a thread that plays PyMOL's main thread, under the API lock."""
        ready = threading.Event()

        def loop() -> None:
            self.main_thread_ident = threading.get_ident()
            self._pymol.glutThread = self.main_thread_ident
            ready.set()
            while (line := self._cmd.lines.get()) is not None:
                with self.lock_api:
                    eval(line, {"cmd": self})  # noqa: S307 - plays PyMOL running a queued line

        self._main = threading.Thread(target=loop, daemon=True, name="fake-pymol-main")
        self._main.start()
        ready.wait(5)

    def stop_main_thread(self) -> None:
        if self._main is not None:
            self._cmd.lines.put(None)
            self._main.join(5)
            self._main = None

    # ── PyMOL API ──
    def get_version(self) -> tuple[str, float, int]:
        return ("3.1.9", 3.0, 3000000)

    def interrupt(self) -> None:
        self.interrupts += 1
        self.release.set()

    def get_setting_int(self, name: str) -> int:
        return int(self.settings.get(name, 0))

    def set(self, name: str, value: Any, *_args: Any, **_kwargs: Any) -> None:
        self.settings[name] = value
        self.setting_history.append((name, value))

    def log(self, text: str, *_args: Any) -> None:
        self.logged.append(text)

    def extend(self, name: str, function: Any) -> None:
        self.extended[name] = function

    def get_names(self, type: str = "objects", enabled_only: int = 0) -> list[str]:
        self._record("get_names", type, enabled_only=enabled_only)
        if type in ("selections", "public_selections"):
            return ["sele"]
        return list(self.objects)

    def get_object_list(self, selection: str = "(all)") -> list[str]:
        self._record("get_object_list", selection)
        return list(self.objects)

    def get_frame(self) -> int:
        return 1

    def get_state(self) -> int:
        return 1

    def count_atoms(self, selection: str = "all", state: int = -1, quiet: int = 1) -> int:
        self._record("count_atoms", selection, state=state)
        if selection not in self.atom_counts:
            raise FakeCmdError(f' Error: Invalid selection name "{selection}".')
        return self.atom_counts[selection]

    def count_states(self, selection: str = "all") -> int:
        self._record("count_states", selection)
        return 1

    def get_extent(self, selection: str = "all") -> list[list[float]]:
        self._record("get_extent", selection)
        return [[0.0, 0.0, 0.0], [1.0, 2.0, 3.0]]

    def get_chains(self, selection: str = "all") -> list[str]:
        self._record("get_chains", selection)
        return ["A", "B"]

    def get_fastastr(self, selection: str = "all", state: int = -1) -> str:
        self._record("get_fastastr", selection, state=state)
        return ">1ubq_A\nMQIF\n"

    def get_coords(self, selection: str = "all", state: int = 1) -> list[list[float]] | None:
        self._record("get_coords", selection, state=state)
        return None if selection == "none" else [[1.0, 2.0, 3.0]]

    def get_model(self, selection: str = "all", state: int = 1) -> dict[str, Any]:
        self._record("get_model", selection, state=state)
        # formal_charge arrives as a float, as it does from PyMOL 3.1.
        atom = {"name": "CA", "resn": "ALA", "resi": "1", "chain": "A", "b": 12.5, "formal_charge": 0.0}
        atom["coord"] = [1.0, 2.0, 3.0]
        return {"_kind": "model", "atoms": [atom], "n_atoms": 1}

    def alter(self, selection: str, expression: str) -> int:
        self._record("alter", selection, expression)
        return 3

    def select(self, name: str, selection: str = "", enable: int = 1, **_kwargs: Any) -> int:
        self._record("select", name, selection, enable=enable)
        return self.atom_counts.get(selection, 0)

    def get_distance(self, atom1: str, atom2: str, state: int = -1) -> float:
        self._record("get_distance", atom1, atom2, state=state)
        return 3.8

    def get_angle(self, atom1: str, atom2: str, atom3: str, state: int = -1) -> float:
        self._record("get_angle", atom1, atom2, atom3, state=state)
        return 109.5

    def get_dihedral(self, atom1: str, atom2: str, atom3: str, atom4: str, state: int = -1) -> float:
        self._record("get_dihedral", atom1, atom2, atom3, atom4, state=state)
        return -60.0

    def get_area(self, selection: str = "(all)", state: int = 1, load_b: int = 0) -> float:
        self._record("get_area", selection, state=state)
        return 1234.5

    def align(self, mobile: str, target: str, **kwargs: Any) -> list[float]:
        self._record("align", mobile, target, **kwargs)
        return [0.5, 100, 3, 0.9, 120, 250.0, 60]

    def super(self, mobile: str, target: str, **kwargs: Any) -> list[float]:
        self._record("super", mobile, target, **kwargs)
        return [0.6, 90, 4, 1.1, 120, 200.0, 55]

    def cealign(self, target: str, mobile: str, **kwargs: Any) -> dict[str, Any]:
        self._record("cealign", target, mobile, **kwargs)
        return {"RMSD": 1.2, "alignment_length": 64, "rotation_matrix": [1.0] * 16}

    def rms(self, mobile: str, target: str, **kwargs: Any) -> float:
        self._record("rms", mobile, target, **kwargs)
        return 0.7

    def rms_cur(self, mobile: str, target: str, **kwargs: Any) -> float:
        self._record("rms_cur", mobile, target, **kwargs)
        return 0.5

    def get_view(self) -> tuple[float, ...]:
        self._record("get_view")
        return tuple(float(i) for i in range(18))

    def set_view(self, view: Any, animate: int = 0, **_kwargs: Any) -> None:
        self._record("set_view", view, animate=animate)

    def fetch(
        self, code: str, name: str = "", type: str = "cif", async_: int = -1, path: str = "", **_kwargs: Any
    ) -> int | str:
        # Like PyMOL's _multifetch: each code loads on its own, a failed download returns -1 without
        # raising, and only the last code's result comes back. Maps get a _<type> suffix and no atoms.
        self._record("fetch", code, name=name, type=type, async_=async_, path=path, **_kwargs)
        result: int | str = -1
        for each in code.split():
            if "zzzz" in each:
                result = -1
                continue
            obj = name or (f"{each}_{type}" if type.endswith("fofc") else each)
            if obj not in self.objects:
                self.objects.append(obj)
            self.atom_counts[obj] = 0 if type.endswith("fofc") else 10
            result = obj
        return result

    def load(self, filename: str, object: str = "", state: int = 0, format: str = "", **_kwargs: Any) -> None:
        time.sleep(self.delay)
        self._record("load", filename, object=object, state=state, format=format)
        self.objects.append(object)

    def save(self, filename: str, selection: str = "(all)", state: int = -1, format: str = "", **_kwargs: Any) -> None:
        self._record("save", filename, selection=selection, state=state, format=format)

    def png(
        self,
        filename: str,
        width: int = 0,
        height: int = 0,
        dpi: float = -1.0,
        ray: int = 0,
        quiet: int = 1,
        **_kwargs: Any,
    ) -> int:
        time.sleep(self.delay)
        self._record("png", filename, width=width, height=height, dpi=dpi, ray=ray)
        Path(filename).write_bytes(self.png_bytes)
        return 1

    def iterate_state(self, state: int, selection: str, expression: str, space: Any = None, **_kwargs: Any) -> int:
        self._record("iterate_state", state, selection, expression)
        if selection == "all":
            atoms = self.atoms
        elif selection == "none":
            atoms = []
        else:
            raise FakeCmdError(f' Error: Invalid selection name "{selection}".')
        for atom in atoms:
            eval(expression, space, dict(atom))  # noqa: S307 - plays PyMOL's iterate
        self.iterate_space = space
        return len(atoms)

    # ── Calls that exist only in the fake ──
    def wait_for_release(self) -> str:
        """Play a long command: block until the test sets ``release`` or interrupts."""
        self._record("wait_for_release")
        self.entered.set()
        self.release.wait(10)
        return "released"

    def print_both(self) -> int:
        print("python text")
        os.write(1, b"C-level text\n")
        return 1

    def fail(self) -> NoReturn:
        raise FakeCmdError(" Error: something went wrong")


def install_fake_pymol(monkeypatch: pytest.MonkeyPatch, fake: FakeCmd) -> None:
    """Make ``fake`` the plugin's ``cmd`` and ``sys.modules["pymol"].cmd``, with fake parser modules."""
    pymol_module: Any = types.ModuleType("pymol")
    parser_module: Any = types.ModuleType("pymol.parser")
    parsing_module: Any = types.ModuleType("pymol.parsing")
    parser_module.Parser = FakeParser
    parsing_module.LITERAL = 20
    pymol_module.cmd = fake
    pymol_module.parser = parser_module
    pymol_module.parsing = parsing_module
    monkeypatch.setitem(sys.modules, "pymol", pymol_module)
    monkeypatch.setitem(sys.modules, "pymol.parser", parser_module)
    monkeypatch.setitem(sys.modules, "pymol.parsing", parsing_module)
    monkeypatch.setattr(plugin, "cmd", fake)
